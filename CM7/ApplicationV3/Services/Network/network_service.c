#include "network_service.h"
#include "network_frames.h"
#include "../../Core/app_messages.h"
#include "../../Tasks/service_tasks.h"
#include "eth_execution.h"
#include "eth_http.h"
#include "eth_memory.h"
#include "platform_sync.h"
#include "platform_time.h"
#include "lwip/stats.h"
#include "lwip/etharp.h"
#include "stm32h7xx.h"
#include <stddef.h>
#include <string.h>

//保留旧 PCB 直到确认退休，等待包含 lwIP TIME_WAIT 的完整生命周期。
#define NETWORK_STOP_TIMEOUT_MS 130000U
#define NETWORK_POLL_MS 10U
#define NETWORK_MDIO_FAULT_STREAK 3U
#define NETWORK_RECOVERY_COOLDOWN_MS 500U
#define NETWORK_RECOVERY_READY_MS 30000U
#define NETWORK_LEGACY_HTTP 0x100U
#define NETWORK_LEGACY_ADDRESS_MASK 3U
#define NETWORK_STATIC_IP UINT32_C(0xC0A83202)
#define NETWORK_STATIC_MASK UINT32_C(0xFFFFFF00)
//实际帧率由复制、背压和 TCP ACK 决定。
#define NETWORK_FRAME_PERIOD_MS 50U

typedef struct
{
    uint8_t prefix;
    NetworkServiceConfig_t config;
} NetworkServiceConfigAlignment_t;

//ARMCC 5 明确核对定宽配置与 Network 邮箱载荷 ABI。
typedef char NetworkConfigSize[(sizeof(NetworkServiceConfig_t) == NETWORK_SERVICE_CONFIG_BYTES &&
    sizeof(NetworkServiceConfig_t) == APP_V3_MAILBOX_NETWORK_PAYLOAD_BYTES) ? 1 : -1];
typedef char NetworkConfigAlignment[(offsetof(NetworkServiceConfigAlignment_t, config) == 4U) ? 1 : -1];
typedef char NetworkConfigOffsets[(offsetof(NetworkServiceConfig_t, version) == 0U &&
    offsetof(NetworkServiceConfig_t, size) == 1U &&
    offsetof(NetworkServiceConfig_t, address_mode) == 2U &&
    offsetof(NetworkServiceConfig_t, service_mode) == 3U &&
    offsetof(NetworkServiceConfig_t, peer_ipv4) == 4U &&
    offsetof(NetworkServiceConfig_t, peer_port) == 8U &&
    offsetof(NetworkServiceConfig_t, profile) == 10U &&
    offsetof(NetworkServiceConfig_t, reserved) == 11U) ? 1 : -1];

static struct
{
    //现有异步命令、结果背压与单调事务身份。
    AppV3ServiceMailbox_t mailbox;
    AppV3HardwareRequest_t request;
    AppV3HardwareReport_t hardware;
    //启动屏障后常驻的只读配置，不能由 NetworkTask 改写。
    const AppV3Context_t *context;
    NetworkServiceConfig_t active_config;   //当前实例拥有的配置，资源退休后清除
    NetworkServiceConfig_t pending_config;  //已受理 START/RESTART 的配置，终结前不可覆盖
    NetworkServiceConfig_t recovery_config; //首次故障捕获，供退休与冷却后的单次恢复
    uint32_t stop_started;//资源退休的整体截止时间起点
    bool started;
    bool stack_observable;//全局 lwIP 初始化后统计对象一直有效
    bool interface_owned;//初始化中途失败也保留实例，STOP 成功才撤销
    bool transport_bound;//已绑定配置，可能仍有 TIME_WAIT PCB
    bool http_bound;//动态 Source 有效期覆盖全部私有帧借用
    bool http_frames_active;//当前 HTTP 流已获得新帧准入
    bool video_bound;//独立 UDP Video 实例拥有 PCB 或未退休帧
    bool video_frames_active;//通过本机地址及 ARP 门禁
    bool video_observable;//首次创建后保留统计，包含 STOP 结果
    uint32_t video_ip, video_mask;//上次验证的主机序地址和掩码
    uint32_t recovery_tick;//冷却或重建后等待端点就绪的起点
    SysResult_t stop_result;//主动与自动 STOP 共用的资源退休结果
    EthResult_t fault_driver;//当前运行事务的首个驱动故障
    bool draining;//直到资源退休前，禁止链路管理及新业务
    bool stop_pending;//本次有界 STOP 仍在推进
    bool recovery_available;//每个显式 START/RESTART 最多一次自动重建
    bool recovery_pending;//已触发自动重建，先等资源退休与冷却
    bool recovery_wait_ready;//已开始重建，等待 Link、IPv4 与 Listener
} s_network;

static EthNetwork_t s_interface __attribute__((aligned(32)));
static AppV3Queue_t s_endpoint;
volatile NetworkServiceStatus_t g_network_status;
static const uint8_t s_mac[6] = {0x02, 0x47, 0x47, 0x00, 0x00, 0x01};

//排除 ISR、临界区和其他任务，所有 Raw API 使用同一拥有者。
static int NetworkService_IsOwner(void *context)
{
    (void)context;
    return App_MessagesIsOwner(RUNTIME_TARGET_NETWORK) &&
        Platform_SyncGetPrimask() == 0U && Platform_SyncGetBasepri() == 0U;
}

static err_t NetworkService_Udp(const ip4_addr_t *ip, uint16_t port,
    const uint8_t *data, uint16_t length, void *arg)
{
    (void)arg;
    return eth_udp_send(ip, port, data, length);
}

static void NetworkService_Observe(void)
{
    uint16_t flags = 0U;
    s_network.hardware.primary = 0U;
    if (s_network.started)
    {
        if (netif_is_link_up(&s_interface.interface))
            flags |= 1U;
        if (!ip4_addr_isany(netif_ip4_addr(&s_interface.interface)))
            flags |= 2U;
        if (eth_tcp_listening())
            flags |= 4U;
        if (eth_tcp_get_state(eth_tcp_handle(ETH_TCP_CLIENT)) == ETH_TCP_OPEN)
            flags |= 8U;
        if (s_network.video_frames_active)
            flags |= NETWORK_SERVICE_UDP_VIDEO_READY;
        s_network.hardware.primary =
            ip4_addr_get_u32(netif_ip4_addr(&s_interface.interface));
        if (s_network.hardware.first_fault == SYS_OK)
            s_network.hardware.detail = (uint32_t)s_interface.last_driver_result;
    }
    s_network.hardware.flags = flags;
    ++g_network_status.heartbeat;
    g_network_status.ccr = SCB->CCR;
    g_network_status.lifecycle = (uint32_t)s_network.hardware.state;
    g_network_status.flags = flags;
    g_network_status.address = s_interface.address;
    g_network_status.last_driver_result = s_interface.last_driver_result;
    g_network_status.fault_driver = s_network.fault_driver;
    g_network_status.first_fault = s_network.hardware.first_fault;
    g_network_status.stop_result = s_network.stop_result;
    g_network_status.mdio_streak = s_interface.mdio_streak;
    g_network_status.draining = s_network.draining;
    g_network_status.recovering = s_network.recovery_pending || s_network.recovery_wait_ready;
    (void)eth_mac_get_statistics((EthStatistics_t *)&g_network_status.driver);
    if (!s_network.stack_observable)
        return;
    eth_transport_get_statistics((EthTransportStats_t *)&g_network_status.transport);
    eth_http_get_statistics((EthHttpStats_t *)&g_network_status.http);
    if (s_network.video_observable)
    {
        eth_udp_video_get_statistics((EthUdpVideoStats_t *)&g_network_status.udp_video);
        eth_udp_tx_get_statistics((EthUdpTxStats_t *)&g_network_status.udp_tx);
    }
#define NETWORK_POOL_READ(field, pool) do { \
    g_network_status.field.used = lwip_stats.memp[pool]->used; \
    g_network_status.field.peak = lwip_stats.memp[pool]->max; \
    g_network_status.field.errors = lwip_stats.memp[pool]->err; \
} while (0)
    NETWORK_POOL_READ(pbuf, MEMP_PBUF_POOL);
    NETWORK_POOL_READ(tcp_pcb, MEMP_TCP_PCB);
    NETWORK_POOL_READ(tcp_listen, MEMP_TCP_PCB_LISTEN);
    NETWORK_POOL_READ(tcp_seg, MEMP_TCP_SEG);
    NETWORK_POOL_READ(udp_pcb, MEMP_UDP_PCB);
    NETWORK_POOL_READ(timers, MEMP_SYS_TIMEOUT);
#undef NETWORK_POOL_READ
    g_network_status.heap.used = lwip_stats.mem.used;
    g_network_status.heap.peak = lwip_stats.mem.max;
    g_network_status.heap.errors = lwip_stats.mem.err;
}

//连续掩码且具有普通主机地址的 IPv4 子网，禁止网络地址和有向广播。
static bool NetworkService_VideoPeerValid(uint32_t peer, uint32_t local, uint32_t mask)
{
    uint32_t host = ~mask;
    uint32_t peer_host = peer & host;
    uint32_t local_host = local & host;
    return mask != 0U && host >= 3U && (host & (host + 1U)) == 0U &&
        (peer & mask) == (local & mask) && peer != local &&
        peer_host != 0U && peer_host != host && local_host != 0U && local_host != host;
}

static SysResult_t NetworkService_ValidateConfig(const NetworkServiceConfig_t *config)
{
    static const uint8_t reserved[5] = {0};
    uint32_t first_octet;
    if (config->version != NETWORK_SERVICE_CONFIG_VERSION ||
        config->size != NETWORK_SERVICE_CONFIG_BYTES ||
        config->address_mode > ETH_ADDRESS_DHCP_FALLBACK ||
        config->service_mode > NETWORK_SERVICE_MODE_UDP_VIDEO ||
        memcmp(config->reserved, reserved, sizeof(reserved)) != 0)
        return SYS_ERR_INVALID_ARG;
    if (config->service_mode != NETWORK_SERVICE_MODE_UDP_VIDEO)
    {
        return config->peer_ipv4 == 0U && config->peer_port == 0U && config->profile == 0U ?
            SYS_OK : SYS_ERR_INVALID_ARG;
    }
    first_octet = config->peer_ipv4 >> 24;
    if (first_octet == 0U || first_octet == 127U || first_octet >= 224U ||
        config->peer_port == 0U || config->profile != NETWORK_SERVICE_UDP_VIDEO_PROFILE_V1)
        return SYS_ERR_INVALID_ARG;
    if (config->address_mode == ETH_ADDRESS_STATIC &&
        !NetworkService_VideoPeerValid(config->peer_ipv4, NETWORK_STATIC_IP, NETWORK_STATIC_MASK))
        return SYS_ERR_INVALID_ARG;
    return SYS_OK;
}

static SysResult_t NetworkService_DecodeConfig(const AppV3MailboxNetworkCommand_t *command,
    NetworkServiceConfig_t *config)
{
    static const uint8_t empty[APP_V3_MAILBOX_NETWORK_PAYLOAD_BYTES] = {0};
    uint32_t mode = command->argument;
    bool typed = memcmp(command->payload, empty, sizeof(empty)) != 0;
    if (command->operation != NETWORK_SERVICE_START && command->operation != NETWORK_SERVICE_RESTART)
        return typed ? SYS_ERR_INVALID_ARG : SYS_OK;
    if (typed)
    {
        if (mode != 0U)
            return SYS_ERR_INVALID_ARG;
        memcpy(config, command->payload, sizeof(*config));
        return NetworkService_ValidateConfig(config);
    }
    if ((mode & ~(NETWORK_LEGACY_HTTP | NETWORK_LEGACY_ADDRESS_MASK)) != 0U ||
        (mode & NETWORK_LEGACY_ADDRESS_MASK) > ETH_ADDRESS_DHCP_FALLBACK)
    {
        //旧 START 保留原生命周期检查顺序，非法 RESTART 在 BeginStop 前拒绝。
        return command->operation == NETWORK_SERVICE_RESTART ? SYS_ERR_INVALID_ARG : SYS_OK;
    }
    config->version = NETWORK_SERVICE_CONFIG_VERSION;
    config->size = NETWORK_SERVICE_CONFIG_BYTES;
    config->address_mode = (uint8_t)(mode & NETWORK_LEGACY_ADDRESS_MASK);
    config->service_mode = (mode & NETWORK_LEGACY_HTTP) != 0U ?
        NETWORK_SERVICE_MODE_HTTP : NETWORK_SERVICE_MODE_ECHO;
    return SYS_OK;
}

static EthUdpVideoAcquire_t NetworkService_VideoAcquire(void *context,
    EthUdpVideoFrame_t *frame, uint32_t *token)
{
    NetworkFrameView_t view;
    NetworkFrameAcquire_t result;
    (void)context;
    result = NetworkFrames_AcquireView(&view, token);
    if (result != NETWORK_FRAME_ACQUIRED)
        return result == NETWORK_FRAME_UNAVAILABLE ? ETH_UDP_VIDEO_UNAVAILABLE : ETH_UDP_VIDEO_INVALID;
    frame->data = view.data;
    frame->length = view.length;
    frame->crc32 = view.crc32;
    frame->offer_ms = view.offer_ms;
    return ETH_UDP_VIDEO_ACQUIRED;
}

static err_t NetworkService_VideoRelease(void *context, uint32_t token)
{
    (void)context;
    return NetworkFrames_ReleaseView(token) == SYS_OK ? ERR_OK : ERR_IF;
}

static err_t NetworkService_BindMode(const NetworkServiceConfig_t *config)
{
    EthTransportConfig_t transport = {0};
    err_t result;
    switch ((NetworkServiceMode_t)config->service_mode)
    {
    case NETWORK_SERVICE_MODE_HTTP:
        if (NetworkFrames_Begin() != SYS_OK)
            return ERR_IF;
        result = eth_http_init_source(&s_interface, NetworkFrames_Source(), NETWORK_FRAME_PERIOD_MS);
        s_network.http_bound = result == ERR_OK;
        return result;
    case NETWORK_SERVICE_MODE_ECHO:
        transport.listen_port = 5003U;
        transport.udp_port = 5005U;
        transport.udp_receive = NetworkService_Udp;
        return eth_transport_init(&s_interface, &transport);
    case NETWORK_SERVICE_MODE_UDP_VIDEO:
    {
        static const EthUdpVideoSource_t source = {NULL, NetworkService_VideoAcquire,
            NetworkService_VideoRelease};
        ip4_addr_t peer;
        if (NetworkFrames_Begin() != SYS_OK)
            return ERR_IF;
        ip4_addr_set_u32(&peer, lwip_htonl(config->peer_ipv4));
        result = eth_udp_video_init(&s_interface.interface, &peer, config->peer_port, &source);
        s_network.video_bound = result == ERR_OK;
        s_network.video_observable = s_network.video_observable || s_network.video_bound;
        return result;
    }
    default:
        return ERR_VAL;
    }
}

static SysResult_t NetworkService_Start(const NetworkServiceConfig_t *config, bool automatic)
{
    EthNetworkAddressConfig_t address = {.mode = ETH_ADDRESS_STATIC};
    err_t result;
    SysResult_t validated = NetworkService_ValidateConfig(config);
    if (validated != SYS_OK)
        return validated;
    if (s_network.started || s_network.interface_owned)
        return SYS_ERR_ALREADY_EXISTS;
    g_network_status.memory_valid = (uint32_t)eth_memory_valid();
    if (!g_network_status.memory_valid)
        return SYS_ERR_INVALID_STATE;
    //只有显式新事务清除运行故障快照。驱动的首次 MDIO 现场独立保存。
    if (!automatic)
    {
        s_network.hardware = (AppV3HardwareReport_t){.state = APP_V3_HW_STARTING};
        s_network.fault_driver = ETH_OK;
        s_network.stop_result = SYS_OK;
        s_network.recovery_available = true;
    }
    else
        s_network.hardware.state = APP_V3_HW_STARTING;
    s_network.active_config = *config;
    address.mode = (EthNetworkAddressMode_t)config->address_mode;
    ip4_addr_set_u32(&address.ip, lwip_htonl(NETWORK_STATIC_IP));
    ip4_addr_set_u32(&address.mask, lwip_htonl(NETWORK_STATIC_MASK));
    ip4_addr_set_zero(&address.gateway);
    address.timeout_ms = 30000U;
    s_network.interface_owned = true;
    result = eth_network_init_address(&s_interface, s_mac, &address);
    if (result != ERR_OK)
        return SYS_ERR_IO;
    s_network.stack_observable = true;
    s_network.started = true;
    result = NetworkService_BindMode(config);
    s_network.transport_bound = result == ERR_OK && !s_network.video_bound;
    if (result != ERR_OK)
        return SYS_ERR_IO;
    return SYS_OK;
}

//Echo 提供有界回送，发送环不足时不消费接收数据。
static SysResult_t NetworkService_DataPoll(void)
{
    uint8_t data[256];
    unsigned role;
    for (role = 0U; role < ETH_TCP_ROLES; ++role)
    {
        EthTcpStats_t stats;
        EthTcpHandle_t handle = eth_tcp_handle((EthTcpRole_t)role);
        uint16_t amount, available;
        eth_tcp_get_statistics((EthTcpRole_t)role, &stats);
        if (stats.state != ETH_TCP_OPEN || stats.rx_pending == 0U)
            continue;
        available = (uint16_t)(ETH_TCP_QUEUE_BYTES - stats.tx_pending);
        amount = stats.rx_pending < sizeof(data) ? stats.rx_pending : sizeof(data);
        if (amount > available)
            amount = available;
        if (amount != 0U)
        {
            amount = eth_tcp_read(handle, data, amount);
            if (amount != 0U && eth_tcp_send(handle, data, amount) != ERR_OK)
                return SYS_ERR_IO;
        }
    }
    return SYS_OK;
}

static void NetworkService_BeginStop(void)
{
    if (s_network.stop_pending)
        return;
    NetworkFrames_BeginStop();
    s_network.http_frames_active = false;
    s_network.video_frames_active = false;
    if (s_network.video_bound)
        eth_udp_video_begin_stop();
    if (s_network.http_bound)
        eth_http_begin_stop();
    if (s_network.transport_bound)
        eth_transport_begin_stop();
    s_network.stop_started = Platform_TimeGetMs();
    s_network.draining = true;
    s_network.stop_pending = true;
    s_network.stop_result = SYS_ERR_BUSY;
    s_network.hardware.state = APP_V3_HW_QUIESCING;
}

static SysResult_t NetworkService_Stop(void)
{
    err_t result;
    if (s_network.video_bound)
    {
        result = eth_udp_video_finish_stop();
        if (result == ERR_INPROGRESS)
            return SYS_ERR_BUSY;
        if (result != ERR_OK)
            return SYS_ERR_IO;
        s_network.video_bound = false;
    }
    if (s_network.transport_bound)
    {
        result = eth_transport_finish_stop();
        if (result == ERR_INPROGRESS)
            return SYS_ERR_BUSY;
        if (result != ERR_OK)
            return SYS_ERR_IO;
        s_network.transport_bound = false;
    }
    if (s_network.http_bound)
    {
        if (eth_http_finish_stop() != ERR_OK)
            return SYS_ERR_BUSY;
        s_network.http_bound = false;
    }
    if (!NetworkFrames_Retired())
        return SYS_ERR_BUSY;
    if (s_network.interface_owned)
    {
        if (eth_network_stop(&s_interface) != ERR_OK)
            return SYS_ERR_IO;
        s_network.interface_owned = false;
    }
    s_network.started = false;
    s_network.draining = false;
    s_network.video_ip = 0U;
    s_network.video_mask = 0U;
    s_network.active_config = (NetworkServiceConfig_t){0};
    return SYS_OK;
}

static void NetworkService_RecordFault(SysResult_t result, EthResult_t driver)
{
    if (s_network.hardware.first_fault == SYS_OK)
    {
        s_network.hardware.first_fault = result;
        s_network.fault_driver = driver;
        s_network.hardware.detail = (uint32_t)driver;
    }
}

static void NetworkService_Fault(SysResult_t result, EthResult_t driver)
{
    NetworkService_RecordFault(result, driver);
    //连续 MDIO 故障才允许一次自动重建。启动失败、PHY 状态或 DMA 故障等待显式请求。
    s_network.recovery_pending = driver == ETH_MDIO && s_network.recovery_available &&
        s_network.hardware.state == APP_V3_HW_ACTIVE;
    s_network.recovery_config = s_network.recovery_pending ?
        s_network.active_config : (NetworkServiceConfig_t){0};
    s_network.recovery_available = false;
    s_network.recovery_wait_ready = false;
    NetworkService_BeginStop();
}

static void NetworkService_AdvanceStop(uint32_t now)
{
    SysResult_t result;
    if (!s_network.stop_pending)
        return;
    result = NetworkService_Stop();
    if (result == SYS_ERR_BUSY && now - s_network.stop_started < NETWORK_STOP_TIMEOUT_MS)
        return;
    s_network.stop_pending = false;
    s_network.stop_result = result == SYS_ERR_BUSY ? SYS_ERR_TIMEOUT : result;
    if (s_network.stop_result != SYS_OK)
    {
        NetworkService_RecordFault(s_network.stop_result, s_interface.last_driver_result);
        s_network.recovery_pending = false;
        s_network.recovery_config = (NetworkServiceConfig_t){0};
    }
    s_network.recovery_tick = now;
    s_network.hardware.state = s_network.hardware.first_fault == SYS_OK ?
        APP_V3_HW_READY : APP_V3_HW_FAULT;
}

static void NetworkService_AdvanceRecovery(uint32_t now)
{
    if (s_network.recovery_pending && !s_network.draining &&
        now - s_network.recovery_tick >= NETWORK_RECOVERY_COOLDOWN_MS)
    {
        SysResult_t result;
        s_network.recovery_pending = false;
        ++g_network_status.recovery_attempts;
        result = NetworkService_Start(&s_network.recovery_config, true);
        s_network.recovery_config = (NetworkServiceConfig_t){0};
        if (result != SYS_OK)
            NetworkService_Fault(result, s_interface.last_driver_result);
        else
        {
            s_network.recovery_wait_ready = true;
            s_network.recovery_tick = now;
        }
    }
    if (s_network.recovery_wait_ready)
    {
        if (netif_is_link_up(&s_interface.interface) &&
            !ip4_addr_isany(netif_ip4_addr(&s_interface.interface)) &&
            (s_network.video_bound ? s_network.video_frames_active : eth_tcp_listening()))
        {
            s_network.recovery_wait_ready = false;
            s_network.hardware.state = APP_V3_HW_ACTIVE;
            ++g_network_status.recovery_successes;
        }
        else if (now - s_network.recovery_tick >= NETWORK_RECOVERY_READY_MS)
            NetworkService_Fault(SYS_ERR_TIMEOUT, s_interface.last_driver_result);
    }
}

//一次只接受一个事务，旧命令和结果仍由共用 Mailbox 保留。
static SysResult_t NetworkService_Readable(AppV3Queue_t queue, void *argument)
{
    AppV3MailboxNetworkCommand_t packet = {0};
    NetworkServiceConfig_t config = {0};
    AppV3ServiceCommand_t command;
    SysResult_t result;
    (void)argument;
    if (!NetworkService_IsOwner(NULL) ||
        queue.index != s_network.mailbox.queue.index ||
        queue.generation != s_network.mailbox.queue.generation)
        return SYS_ERR_INVALID_STATE;
    if (s_network.request.pending)
        return SYS_ERR_BUSY;
    result = AppV3Mailbox_ReceiveNetwork(&s_network.mailbox, &packet);
    if (packet.command_id == 0U || packet.requester >= RUNTIME_TARGET_COUNT)
        return result;
    command = (AppV3ServiceCommand_t){packet.command_id, packet.operation, packet.argument,
        (RuntimeEventTarget_t)packet.requester};
    if (result == SYS_OK &&
        (command.operation < NETWORK_SERVICE_START || command.operation > NETWORK_SERVICE_CLOSE_CLIENT))
        result = SYS_ERR_NOT_SUPPORTED;
    if (result == SYS_OK)
        result = NetworkService_DecodeConfig(&packet, &config);
    if (result != SYS_OK)
        return AppV3Mailbox_CompleteHardware(&s_network.mailbox, &command, result, &s_network.hardware);
    s_network.request.command = command;
    s_network.pending_config = config;
    s_network.request.started_ms = Platform_TimeGetMs();
    s_network.request.pending = true;
    if (command.operation == NETWORK_SERVICE_STOP || command.operation == NETWORK_SERVICE_RESTART)
    {
        s_network.recovery_pending = false;
        s_network.recovery_config = (NetworkServiceConfig_t){0};
        s_network.recovery_wait_ready = false;
        s_network.recovery_available = false;
        NetworkService_BeginStop();
    }
    return SYS_OK;
}

SysResult_t AppV3_NetworkInit(const AppV3Context_t *context)
{
    SysResult_t result;
    if (!NetworkService_IsOwner(NULL) || context == NULL)
        return SYS_ERR_INVALID_STATE;
    if (s_network.context != NULL)
        return SYS_ERR_ALREADY_EXISTS;
    result = AppV3Mailbox_InitNetwork(&s_network.mailbox, NetworkService_Readable, &s_endpoint);
    if (result != SYS_OK)
        return result;
    if (!eth_execution_bind(NetworkService_IsOwner, NULL))
    {
        AppV3Mailbox_Discard(&s_network.mailbox, &s_endpoint);
        return SYS_ERR_INVALID_STATE;
    }
    s_network.context = context;
    s_network.hardware.state = APP_V3_HW_READY;
    return SYS_OK;
}

void AppV3_NetworkDiscard(void)
{
    if (NetworkService_IsOwner(NULL))
        AppV3Mailbox_Discard(&s_network.mailbox, &s_endpoint);
}

static void NetworkService_HandleRequest(void)
{
    SysResult_t result = SYS_OK;
    uint32_t operation = s_network.request.command.operation;
    if (operation == NETWORK_SERVICE_STOP || operation == NETWORK_SERVICE_RESTART)
    {
        if (s_network.stop_pending)
            return;
        result = s_network.stop_result;
        if (result == SYS_OK)
        {
            s_network.hardware.state = APP_V3_HW_READY;
            if (operation == NETWORK_SERVICE_RESTART)
                result = NetworkService_Start(&s_network.pending_config, false);
        }
    }
    else if (operation == NETWORK_SERVICE_START)
    {
        if (s_network.hardware.state == APP_V3_HW_FAULT || s_network.draining ||
            s_network.recovery_wait_ready)
            result = SYS_ERR_INVALID_STATE;
        else
            result = NetworkService_Start(&s_network.pending_config, false);
    }
    else if (operation == NETWORK_SERVICE_CONNECT)
    {
        ip4_addr_t peer;
        ip4_addr_set_u32(&peer, s_network.request.command.argument);
        if (s_network.hardware.state != APP_V3_HW_ACTIVE ||
            s_network.active_config.service_mode != NETWORK_SERVICE_MODE_ECHO || !eth_transport_ready() || ip4_addr_isany(&peer) ||
            ip4_addr_ismulticast(&peer) || ip4_addr_isloopback(&peer))
            result = SYS_ERR_INVALID_STATE;
        else if (eth_tcp_client_connect(&s_interface.interface, &peer, 5004U) != ERR_OK)
            result = SYS_ERR_IO;
    }
    else if (operation == NETWORK_SERVICE_CLOSE_CLIENT)
    {
        if (s_network.hardware.state != APP_V3_HW_ACTIVE)
            result = SYS_ERR_INVALID_STATE;
        else
        {
            err_t closed = eth_tcp_close(eth_tcp_handle(ETH_TCP_CLIENT));
            if (closed != ERR_OK && closed != ERR_ALREADY && closed != ERR_CONN)
                result = SYS_ERR_IO;
        }
    }
    if ((operation == NETWORK_SERVICE_START || operation == NETWORK_SERVICE_RESTART) &&
        s_network.hardware.state == APP_V3_HW_STARTING)
    {
        if (result == SYS_OK)
            s_network.hardware.state = APP_V3_HW_ACTIVE;
        else
            NetworkService_Fault(result, s_interface.last_driver_result);
    }
    //START 终结只表示已接纳，地址与端点就绪通过 QUERY 检查。
    s_network.request.pending = false;
    s_network.pending_config = (NetworkServiceConfig_t){0};
    NetworkService_Observe();
    if (AppV3Mailbox_CompleteHardware(&s_network.mailbox, &s_network.request.command,
        result, &s_network.hardware) != SYS_OK && !s_network.mailbox.pending_valid &&
        !s_network.draining)
        NetworkService_Fault(SYS_ERR_PROTOCOL, ETH_OK);
}

static void NetworkService_HttpPoll(void)
{
    //RX 或 Transport 可能已经切换 TCP 连接。先撤销旧流准入，再推进 HTTP。
    if (s_network.http_frames_active && !eth_http_stream_active())
    {
        NetworkFrames_Pause();
        s_network.http_frames_active = false;
    }
    eth_http_poll();

    //解析请求才会进入 MJPEG。旧帧未退休时保持暂停，后续轮询重试恢复。
    if (eth_http_stream_active())
    {
        if (!s_network.http_frames_active)
            s_network.http_frames_active = NetworkFrames_Resume() == SYS_OK;
    }
    else if (s_network.http_frames_active)
    {
        NetworkFrames_Pause();
        s_network.http_frames_active = false;
    }
}

static void NetworkService_VideoPause(void)
{
    NetworkFrames_Pause();
    eth_udp_video_pause();
    s_network.video_frames_active = false;
}

static void NetworkService_VideoSync(void)
{
    struct netif *interface = &s_interface.interface;
    uint32_t local = lwip_ntohl(ip4_addr_get_u32(netif_ip4_addr(interface)));
    uint32_t mask = lwip_ntohl(ip4_addr_get_u32(netif_ip4_netmask(interface)));
    if (!netif_is_link_up(interface) || !netif_is_up(interface) || local == 0U)
    {
        NetworkService_VideoPause();
        if (s_network.video_ip != 0U && netif_is_link_up(interface))
            etharp_cleanup_netif(interface);
        s_network.video_ip = 0U;
        s_network.video_mask = 0U;
        (void)eth_udp_tx_peer_ready();
        return;
    }
    if (!NetworkService_VideoPeerValid(s_network.active_config.peer_ipv4, local, mask))
    {
        NetworkService_Fault(SYS_ERR_INVALID_ARG, ETH_OK);
        return;
    }
    if (local != s_network.video_ip || mask != s_network.video_mask)
    {
        //地址改变时取消旧片，并从新地址开始解析对端。
        NetworkService_VideoPause();
        if (s_network.video_ip != 0U)
            etharp_cleanup_netif(interface);
        s_network.video_ip = local;
        s_network.video_mask = mask;
    }
    if (eth_udp_tx_peer_ready() != ERR_OK)
    {
        NetworkService_VideoPause();
        return;
    }
    if (!s_network.video_frames_active)
    {
        if (NetworkFrames_Resume() != SYS_OK)
            return;
        eth_udp_video_resume();
        s_network.video_frames_active = true;
    }
}

uint32_t AppV3_NetworkAdvance(void)
{
    uint32_t now;
    if (!NetworkService_IsOwner(NULL))
        return NETWORK_POLL_MS;
    if (s_network.draining)
        eth_network_drain_poll(&s_interface);
    else if (s_network.started)
    {
        EthResult_t driver;
        eth_network_poll(&s_interface);
        driver = s_interface.last_driver_result;
        if (driver == ETH_MDIO)
        {
            if (s_interface.mdio_streak >= NETWORK_MDIO_FAULT_STREAK)
                NetworkService_Fault(SYS_ERR_IO, driver);
        }
        else if (driver != ETH_OK && driver != ETH_LINK_DOWN && driver != ETH_BUSY)
            NetworkService_Fault(SYS_ERR_IO, driver);
    }
    else
        eth_network_timers_poll();

    if (s_network.transport_bound)
        eth_transport_poll();
    if (s_network.http_bound && !s_network.draining)
        NetworkService_HttpPoll();
    else if (s_network.transport_bound && !s_network.draining &&
        s_network.active_config.service_mode == NETWORK_SERVICE_MODE_ECHO &&
        NetworkService_DataPoll() != SYS_OK)
        NetworkService_Fault(SYS_ERR_IO, ETH_OK);
    if (s_network.video_bound && !s_network.draining)
        NetworkService_VideoSync();
    //即使客户端断开或服务正在关闭，也继续推进 Camera 归还事务。
    NetworkFrames_Poll();

    now = Platform_TimeGetMs();
    NetworkService_AdvanceStop(now);
    NetworkService_AdvanceRecovery(now);
    NetworkService_Observe();
    if (s_network.request.pending)
        NetworkService_HandleRequest();
    //暂停时也推进已借帧的归还，只有 RUNNING 才生成新分片。
    if (s_network.video_bound && !s_network.draining)
    {
        EthUdpVideoStats_t statistics;
        uint32_t sent;
        eth_udp_video_get_statistics(&statistics);
        sent = statistics.frames_sent;
        eth_udp_video_poll();
        eth_udp_video_get_statistics(&statistics);
        //仅成功发送后及时接续需求，READY 拒绝或错误路径不形成请求忙循环。
        if (s_network.video_frames_active && statistics.frames_sent != sent)
            NetworkFrames_RequestNext();
        return eth_udp_video_wait_ms(NETWORK_POLL_MS);
    }
    return NETWORK_POLL_MS;
}

SysResult_t NetworkService_Request(uint32_t command_id,
    NetworkServiceOperation_t operation, uint32_t argument)
{
    return AppV3Mailbox_RequestNetwork(&s_endpoint, command_id, operation, argument, NULL);
}

SysResult_t NetworkService_RequestConfig(uint32_t command_id,
    NetworkServiceOperation_t operation, NetworkServiceConfig_t config)
{
    SysResult_t validated;
    if (command_id == 0U || (operation != NETWORK_SERVICE_START && operation != NETWORK_SERVICE_RESTART))
        return SYS_ERR_INVALID_ARG;
    validated = NetworkService_ValidateConfig(&config);
    if (validated != SYS_OK)
        return validated;
    return AppV3Mailbox_RequestNetwork(&s_endpoint, command_id, operation, 0U,
        (const uint8_t *)&config);
}

void AppV3_NetworkRun(void *argument)
{
    AppV3_ServiceRun(argument, &s_network.mailbox, AppV3_NetworkAdvance);
}
