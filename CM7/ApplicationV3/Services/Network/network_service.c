//NetworkTask独占网络协议栈，沿用现有Mailbox和Service生命周期
#include "network_service.h"
#include "network_frames.h"
#include "network_product.h"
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
    bool recovery_wait_ready;//已开始重建，等待Link、IPv4和当前模式端点就绪
} s_network;

static EthNetwork_t s_interface __attribute__((aligned(32)));
static AppV3Queue_t s_endpoint;
volatile NetworkServiceStatus_t g_network_status;
static const uint8_t s_mac[6] = {0x02, 0x47, 0x47, 0x00, 0x00, 0x01};

//只有实际执行PHY轮询后才认可当前实例的Link采样，MDIO失败不能沿用旧Link。
static bool s_product_link_sampled;
//当前故障独立于历史first_fault，自动恢复成功后允许保留历史而清除当前故障。
static bool s_product_current_fault;
//最近一次明确业务结果，与资源首次故障和调试统计分开。
static SysResult_t s_product_result = SYS_ERR_INVALID_STATE;

//仅由NetworkTask收集已拥有实例的实际协议、地址和发送统计。
static void NetworkService_PublishProductStatus(void);

//原生命周期和有界轮询不变，公共入口在推进后提交本次采样。
static uint32_t NetworkService_AdvanceOwned(void);


//排除 ISR、临界区和其他任务，所有 Raw API 使用同一拥有者。
static int NetworkService_IsOwner(void *context)
{
    (void)context;
    return App_MessagesIsOwner(RUNTIME_TARGET_NETWORK) &&
        Platform_SyncGetPrimask() == 0U && Platform_SyncGetBasepri() == 0U;
}

//Echo接收回调同步提交一份回送副本，不保存接收缓冲
static err_t NetworkService_Udp(const ip4_addr_t *ip, uint16_t port,
    const uint8_t *data, uint16_t length, void *arg)
{
    (void)arg;
    return eth_udp_send(ip, port, data, length);
}

//由唯一拥有者汇总真实状态，业务完成与只读调试镜像分开发布
static void NetworkService_Observe(void)
{
    uint16_t flags = 0U;
    //未启动时不把旧地址当作当前业务地址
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
    //自动恢复覆盖退休、冷却和重新就绪等待，业务方不读取调试镜像
    if (s_network.recovery_pending || s_network.recovery_wait_ready)
        flags |= NETWORK_SERVICE_RECOVERING;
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
    //lwIP全局初始化前不能读取尚未建立的池统计
    if (!s_network.stack_observable)
        return;
    eth_transport_get_statistics((EthTransportStats_t *)&g_network_status.transport);
    eth_http_get_statistics((EthHttpStats_t *)&g_network_status.http);
    //独立视频统计只在首次建立实例后读取，停止后仍保留累计值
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

//校验按值配置结构和模式参数，不创建资源或停止旧实例
SysResult_t NetworkService_ValidateConfig(const NetworkServiceConfig_t *config)
{
    static const uint8_t reserved[5] = {0};
    uint32_t first_octet;
    //校验不依赖任务或协议栈状态，允许Control在停止旧实例前拒绝非法配置
    if (config == NULL)
        return SYS_ERR_INVALID_ARG;
    //先拒绝未知版本、长度和保留位，防止不同ABI被当作有效配置
    if (config->version != NETWORK_SERVICE_CONFIG_VERSION ||
        config->size != NETWORK_SERVICE_CONFIG_BYTES ||
        config->address_mode > ETH_ADDRESS_DHCP_FALLBACK ||
        config->service_mode > NETWORK_SERVICE_MODE_UDP_VIDEO ||
        memcmp(config->reserved, reserved, sizeof(reserved)) != 0)
        return SYS_ERR_INVALID_ARG;
    //Echo和HTTP不接受视频目标，防止模式参数被静默忽略
    if (config->service_mode != NETWORK_SERVICE_MODE_UDP_VIDEO)
    {
        return config->peer_ipv4 == 0U && config->peer_port == 0U && config->profile == 0U ?
            SYS_OK : SYS_ERR_INVALID_ARG;
    }
    //此处先排除非法单播地址，动态同网段检查等本机地址就绪后完成
    first_octet = config->peer_ipv4 >> 24;
    if (first_octet == 0U || first_octet == 127U || first_octet >= 224U ||
        config->peer_port == 0U || config->profile != NETWORK_SERVICE_UDP_VIDEO_PROFILE_V1)
        return SYS_ERR_INVALID_ARG;
    if (config->address_mode == ETH_ADDRESS_STATIC &&
        !NetworkService_VideoPeerValid(config->peer_ipv4, NETWORK_STATIC_IP, NETWORK_STATIC_MASK))
        return SYS_ERR_INVALID_ARG;
    return SYS_OK;
}

//把旧参数或类型化载荷解码为同一种配置快照
static SysResult_t NetworkService_DecodeConfig(const AppV3MailboxNetworkCommand_t *command,
    NetworkServiceConfig_t *config)
{
    static const uint8_t empty[APP_V3_MAILBOX_NETWORK_PAYLOAD_BYTES] = {0};
    uint32_t mode = command->argument;
    bool typed = memcmp(command->payload, empty, sizeof(empty)) != 0;
    if (command->operation != NETWORK_SERVICE_START && command->operation != NETWORK_SERVICE_RESTART)
        return typed ? SYS_ERR_INVALID_ARG : SYS_OK;
    //类型化命令不与旧argument混用，复制后再做完整校验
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
    //旧入口保留静态或DHCP及HTTP选择语义，不自动进入视频模式
    config->version = NETWORK_SERVICE_CONFIG_VERSION;
    config->size = NETWORK_SERVICE_CONFIG_BYTES;
    config->address_mode = (uint8_t)(mode & NETWORK_LEGACY_ADDRESS_MASK);
    config->service_mode = (mode & NETWORK_LEGACY_HTTP) != 0U ?
        NETWORK_SERVICE_MODE_HTTP : NETWORK_SERVICE_MODE_ECHO;
    return SYS_OK;
}

//将统一私有帧视图映射为UDP源，沿用同一归还token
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
    //发送端时间戳沿用Camera OFFER，不能代替曝光或PC接收时刻
    frame->offer_ms = view.offer_ms;
    return ETH_UDP_VIDEO_ACQUIRED;
}

//归还失败向UDP层保留错误，让其继续持有原token重试
static err_t NetworkService_VideoRelease(void *context, uint32_t token)
{
    (void)context;
    return NetworkFrames_ReleaseView(token) == SYS_OK ? ERR_OK : ERR_IF;
}

//按互斥模式绑定端点，UDP Video不会落入Echo创建路径
static err_t NetworkService_BindMode(const NetworkServiceConfig_t *config)
{
    EthTransportConfig_t transport = {0};
    err_t result;
    switch ((NetworkServiceMode_t)config->service_mode)
    {
    case NETWORK_SERVICE_MODE_HTTP:
        if (NetworkFrames_Begin() != SYS_OK)
            return ERR_IF;
        //HTTP先建立暂停帧源，收到实际流请求后才恢复帧准入
        result = eth_http_init_source(&s_interface, NetworkFrames_Source(), NETWORK_FRAME_PERIOD_MS);
        s_network.http_bound = result == ERR_OK;
        return result;
    case NETWORK_SERVICE_MODE_ECHO:
        //Echo模式独占TCP控制监听和UDP回送端口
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
        //配置中的目标地址是主机序，交给lwIP前转成网络序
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

//建立接口和模式资源，失败保留已取得资源供统一STOP退休
static SysResult_t NetworkService_Start(const NetworkServiceConfig_t *config, bool automatic)
{
    EthNetworkAddressConfig_t address = {.mode = ETH_ADDRESS_STATIC};
    EthUdpVideoStats_t product_counters = {0};
    err_t result;
    //先校验配置和旧实例状态，非法请求不能覆盖活动配置
    SysResult_t validated = NetworkService_ValidateConfig(config);
    if (validated != SYS_OK)
        return validated;
    if (s_network.started || s_network.interface_owned)
        return SYS_ERR_ALREADY_EXISTS;
    //启用硬件前核对DMA窗口，不能把此结果当作全部MPU和Cache验证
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
        s_product_current_fault = false;
    }
    else
        s_network.hardware.state = APP_V3_HW_STARTING;
    address.mode = (EthNetworkAddressMode_t)config->address_mode;
    ip4_addr_set_u32(&address.ip, lwip_htonl(NETWORK_STATIC_IP));
    ip4_addr_set_u32(&address.mask, lwip_htonl(NETWORK_STATIC_MASK));
    ip4_addr_set_zero(&address.gateway);
    address.timeout_ms = 30000U;
    //初始化中途失败也可能取得硬件资源，先登记清理责任
    eth_udp_video_get_statistics(&product_counters);
    (void)NetworkProduct_BeginInstance(product_counters.send_errors);
    s_product_link_sampled = false;
    s_network.interface_owned = true;
    result = eth_network_init_address(&s_interface, s_mac, &address);
    if (result != ERR_OK)
        return SYS_ERR_IO;
    s_network.stack_observable = true;
    s_network.started = true;
    //链路与地址可稍后就绪，此处只建立当前模式的生命周期绑定
    result = NetworkService_BindMode(config);
    s_network.transport_bound = result == ERR_OK && !s_network.video_bound;
    if (result != ERR_OK)
        return SYS_ERR_IO;
    //资源建立成功才提交实例配置，失败请求不成为活动配置
    s_network.active_config = *config;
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
        //只读取当前发送环可容纳的数据，避免读出后无法回送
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

//统一关闭新帧和业务准入，只建立一次本轮退休截止
static void NetworkService_BeginStop(void)
{
    if (s_network.stop_pending)
        return;
    //先停止原始帧需求，再让各发送方归还已持有的私有视图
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
    //排空期间禁止正常链路管理重新启动MAC
    s_network.draining = true;
    s_network.stop_pending = true;
    s_network.stop_result = SYS_ERR_BUSY;
    s_network.hardware.state = APP_V3_HW_QUIESCING;
}

//按实际资源顺序退休，任何未确认退出的资源继续保留拥有权
static SysResult_t NetworkService_Stop(void)
{
    err_t result;
    //UDP必须先归还私有帧再移除TX PCB，进行中不撤销绑定
    if (s_network.video_bound)
    {
        result = eth_udp_video_finish_stop();
        if (result == ERR_INPROGRESS)
            return SYS_ERR_BUSY;
        if (result != ERR_OK)
            return SYS_ERR_IO;
        s_network.video_bound = false;
    }
    //TCP有序关闭及TIME_WAIT退休由Transport逐轮推进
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
    //Camera原事务和网络私有借用都退出后才能停止接口
    if (!NetworkFrames_Retired())
        return SYS_ERR_BUSY;
    //接口最后清理DHCP、ARP和MAC/DMA，不让上层状态掩盖旧硬件引用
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

//只锁存当前运行事务首错，后续清理失败不能覆盖原始原因
static void NetworkService_RecordFault(SysResult_t result, EthResult_t driver)
{
    if (s_network.hardware.first_fault == SYS_OK)
    {
        s_network.hardware.first_fault = result;
        s_network.fault_driver = driver;
        s_network.hardware.detail = (uint32_t)driver;
    }
}

//先保存完整活动配置，再进入统一退休流程
static void NetworkService_Fault(SysResult_t result, EthResult_t driver)
{
    s_product_current_fault = true;
    s_product_result = result;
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

//持续推进主动或自动STOP，整体截止不因每轮重试而延长
static void NetworkService_AdvanceStop(uint32_t now)
{
    SysResult_t result;
    if (!s_network.stop_pending)
        return;
    result = NetworkService_Stop();
    if (result == SYS_ERR_BUSY && now - s_network.stop_started < NETWORK_STOP_TIMEOUT_MS)
        return;
    //本轮达到终结点；若失败仍保留draining和未退出的资源
    s_network.stop_pending = false;
    s_network.stop_result = result == SYS_ERR_BUSY ? SYS_ERR_TIMEOUT : result;
    if (s_network.stop_result != SYS_OK)
    {
        s_product_current_fault = true;
        s_product_result = s_network.stop_result;
        NetworkService_RecordFault(s_network.stop_result, s_interface.last_driver_result);
        s_network.recovery_pending = false;
        s_network.recovery_config = (NetworkServiceConfig_t){0};
    }
    s_network.recovery_tick = now;
    s_network.hardware.state = s_network.hardware.first_fault == SYS_OK ?
        APP_V3_HW_READY : APP_V3_HW_FAULT;
}

//只用首次故障快照自动重建一次，先退休再冷却并等待端点
static void NetworkService_AdvanceRecovery(uint32_t now)
{
    if (s_network.recovery_pending && !s_network.draining &&
        now - s_network.recovery_tick >= NETWORK_RECOVERY_COOLDOWN_MS)
    {
        SysResult_t result;
        s_network.recovery_pending = false;
        ++g_network_status.recovery_attempts;
        //自动恢复不清运行首错，启动后即撤销本次配置快照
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
    //HTTP或Echo等待Listener，UDP Video等待地址、ARP与帧准入就绪
    if (s_network.recovery_wait_ready)
    {
        if (netif_is_link_up(&s_interface.interface) &&
            !ip4_addr_isany(netif_ip4_addr(&s_interface.interface)) &&
            (s_network.video_bound ? s_network.video_frames_active : eth_tcp_listening()))
        {
            s_network.recovery_wait_ready = false;
            s_network.hardware.state = APP_V3_HW_ACTIVE;
            s_product_current_fault = false;
            s_product_result = SYS_OK;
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
    //只接受本任务当前Mailbox代次的可读通知
    if (!NetworkService_IsOwner(NULL) ||
        queue.index != s_network.mailbox.queue.index ||
        queue.generation != s_network.mailbox.queue.generation)
        return SYS_ERR_INVALID_STATE;
    //已有业务事务尚未终结时不覆盖命令和配置快照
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
    //Mailbox仍校验真实来源；非Control不能绕过公开入口改变网络资源
    if (result == SYS_OK && command.requester != RUNTIME_TARGET_CONTROL &&
        command.operation != NETWORK_SERVICE_QUERY)
        result = SYS_ERR_INVALID_STATE;
    //配置在停止旧实例前完成校验，非法RESTART只返回失败回执
    if (result == SYS_OK)
        result = NetworkService_DecodeConfig(&packet, &config);
    if (result != SYS_OK)
    {
        s_product_result = result;
        NetworkService_PublishProductStatus();
        return AppV3Mailbox_CompleteHardware(&s_network.mailbox, &command, result, &s_network.hardware);
    }
    //命令和配置由本任务保存，后续邮箱请求不能修改本次事务
    s_network.request.command = command;
    s_network.pending_config = config;
    s_network.request.started_ms = Platform_TimeGetMs();
    s_network.request.pending = true;
    s_product_result = SYS_ERR_BUSY;
    if (command.operation == NETWORK_SERVICE_STOP || command.operation == NETWORK_SERVICE_RESTART)
    {
        //显式STOP或RESTART取消自动恢复，使用本次请求自己的配置
        s_network.recovery_pending = false;
        s_network.recovery_config = (NetworkServiceConfig_t){0};
        s_network.recovery_wait_ready = false;
        s_network.recovery_available = false;
        NetworkService_BeginStop();
    }
    NetworkService_PublishProductStatus();
    return SYS_OK;
}

//在原BOOT屏障后登记邮箱和唯一协议栈拥有者，不启动硬件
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
    //绑定失败时先撤销邮箱，不能留下无合法拥有者的端点
    if (!eth_execution_bind(NetworkService_IsOwner, NULL))
    {
        AppV3Mailbox_Discard(&s_network.mailbox, &s_endpoint);
        return SYS_ERR_INVALID_STATE;
    }
    s_network.context = context;
    s_network.hardware.state = APP_V3_HW_READY;
    s_product_result = SYS_OK;
    NetworkService_PublishProductStatus();
    return SYS_OK;
}

//只回收Record发布前的邮箱初始化，不代替运行中STOP
void AppV3_NetworkDiscard(void)
{
    if (NetworkService_IsOwner(NULL))
    {
        AppV3Mailbox_Discard(&s_network.mailbox, &s_endpoint);
        NetworkProduct_Invalidate();
    }
}

//推进当前业务请求并发布匹配身份的真实终结结果
static void NetworkService_HandleRequest(void)
{
    SysResult_t result = SYS_OK;
    uint32_t operation = s_network.request.command.operation;
    if (operation == NETWORK_SERVICE_STOP || operation == NETWORK_SERVICE_RESTART)
    {
        //STOP与RESTART等待同一退休结果，不能提前启动新实例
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
        //主动TCP连接仅属于Echo模式，不占用HTTP或视频模式资源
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
    s_product_result = result;
    NetworkService_Observe();
    //终结队列背压由Mailbox保留；无法保留终结且未排空时升级协议故障
    if (AppV3Mailbox_CompleteHardware(&s_network.mailbox, &s_network.request.command,
        result, &s_network.hardware) != SYS_OK && !s_network.mailbox.pending_valid &&
        !s_network.draining)
        NetworkService_Fault(SYS_ERR_PROTOCOL, ETH_OK);
}

//以真实HTTP流状态同步帧准入，旧流退出时先撤回需求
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

//同时关闭新帧需求和视频分片，原借用仍沿现有路径归还
static void NetworkService_VideoPause(void)
{
    NetworkFrames_Pause();
    eth_udp_video_pause();
    s_network.video_frames_active = false;
}

//实际Link、地址、子网及ARP都满足后才申请新的Camera帧
static void NetworkService_VideoSync(void)
{
    struct netif *interface = &s_interface.interface;
    uint32_t local = lwip_ntohl(ip4_addr_get_u32(netif_ip4_addr(interface)));
    uint32_t mask = lwip_ntohl(ip4_addr_get_u32(netif_ip4_netmask(interface)));
    //链路或地址失效先停旧分片，保留归还路径并撤销旧地址记忆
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
    //ARP等待时不借出JPEG，不重复排队实际视频数据
    if (eth_udp_tx_peer_ready() != ERR_OK)
    {
        NetworkService_VideoPause();
        return;
    }
    //旧Camera事务排空后再同时恢复帧源和发送端
    if (!s_network.video_frames_active)
    {
        if (NetworkFrames_Resume() != SYS_OK)
            return;
        eth_udp_video_resume();
        s_network.video_frames_active = true;
    }
}

//在唯一网络上下文推进协议、资源退休、业务结果和有界视频发送
static uint32_t NetworkService_AdvanceOwned(void)
{
    uint32_t now;
    if (!NetworkService_IsOwner(NULL))
        return NETWORK_POLL_MS;
    //排空只处理接收与定时器，禁止正常链路轮询再次拉起MAC
    if (s_network.draining)
        eth_network_drain_poll(&s_interface);
    else if (s_network.started)
    {
        EthResult_t driver;
        uint32_t sampled = s_interface.service_tick;

        eth_network_poll(&s_interface);
        if (s_interface.service_tick != sampled)
            s_product_link_sampled = true;
        driver = s_interface.last_driver_result;
        //瞬时MDIO失败保留旧链路事实，连续达到门槛才升级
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

    //所有资源和消息本轮推进后再核对整体截止与自动恢复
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

//兼容旧命令ABI，调用者只入队，不在其上下文执行Raw API
SysResult_t NetworkService_Request(uint32_t command_id,
    NetworkServiceOperation_t operation, uint32_t argument)
{
    //查询保持登记任务只读入口，所有资源操作由Control中的Supervisor串行提交
    if (command_id == 0U)
        return SYS_ERR_INVALID_ARG;
    if (operation != NETWORK_SERVICE_QUERY && !App_MessagesIsOwner(RUNTIME_TARGET_CONTROL))
        return SYS_ERR_INVALID_STATE;
    return AppV3Mailbox_RequestNetwork(&s_endpoint, command_id, operation, argument, NULL);
}

//先同步校验类型化配置，再按值复制到Network邮箱
SysResult_t NetworkService_RequestConfig(uint32_t command_id,
    NetworkServiceOperation_t operation, NetworkServiceConfig_t config)
{
    SysResult_t validated;
    if (command_id == 0U || (operation != NETWORK_SERVICE_START && operation != NETWORK_SERVICE_RESTART))
        return SYS_ERR_INVALID_ARG;
    validated = NetworkService_ValidateConfig(&config);
    if (validated != SYS_OK)
        return validated;
    if (!App_MessagesIsOwner(RUNTIME_TARGET_CONTROL))
        return SYS_ERR_INVALID_STATE;
    //邮箱返回前完成载荷复制，不保存本函数局部配置的地址
    return AppV3Mailbox_RequestNetwork(&s_endpoint, command_id, operation, 0U,
        (const uint8_t *)&config);
}

//沿用Registry的任务、BOOT屏障和静态资源推进服务
void AppV3_NetworkRun(void *argument)
{
    AppV3_ServiceRun(argument, &s_network.mailbox, AppV3_NetworkAdvance);
}

//只采样本任务拥有的实例，不从Control读取者或显示器查询协议栈。
static void NetworkService_PublishProductStatus(void)
{
    NetworkProductFacts_t facts = {0};
    EthTransportStats_t transport = {0};
    EthUdpVideoStats_t video = {0};
    uint32_t now;
    bool address_valid;

    if (!NetworkService_IsOwner(NULL))
        return;

    now = Platform_TimeGetMs();
    facts.initialized = s_network.context != NULL;
    facts.instance = s_network.started;
    facts.current_fault = s_product_current_fault;
    facts.recovering = s_network.recovery_pending || s_network.recovery_wait_ready ||
        (s_network.request.pending && s_network.request.command.operation == NETWORK_SERVICE_RESTART);
    facts.result = s_product_result;
    facts.first_fault = s_network.hardware.first_fault;

    //刚建立实例尚未执行PHY轮询，以及失败的MDIO读取，都不能生成当前Link事实。
    facts.link_valid = s_network.started && s_interface.initialized && !s_network.draining &&
        s_product_link_sampled && now - s_interface.service_tick <= NETWORK_PRODUCT_MAX_AGE_MS &&
        (s_interface.last_driver_result == ETH_OK || s_interface.last_driver_result == ETH_LINK_DOWN);
    facts.link_up = netif_is_link_up(&s_interface.interface) != 0;
    if (s_network.started && s_product_link_sampled && s_interface.last_driver_result < ETH_OK)
        facts.result = SYS_ERR_IO;

    //静态地址与有效DHCP租约分别核对；lwIP字段是网络序，产品整数按IPv4字节打包。
    address_valid = s_interface.address_config.mode == ETH_ADDRESS_STATIC ||
        s_interface.address.lease_valid != 0U ||
        (s_interface.address_config.mode == ETH_ADDRESS_DHCP_FALLBACK &&
         s_interface.address.state == ETH_DHCP_FALLBACK);
    facts.ipv4_valid = s_network.started && s_interface.initialized &&
        netif_is_up(&s_interface.interface) && address_valid &&
        !ip4_addr_isany(netif_ip4_addr(&s_interface.interface));
    if (facts.ipv4_valid)
        facts.ipv4 = lwip_ntohl(ip4_addr_get_u32(netif_ip4_addr(&s_interface.interface)));

    //统计查询不分配PCB或PBUF；计数成功只说明lwIP接纳，不代表PC接收。
    eth_udp_video_get_statistics(&video);
    facts.frames_sent = video.frames_sent;
    facts.bytes_sent = video.bytes_sent;
    facts.send_errors = video.send_errors;
    facts.udp_mode = s_network.active_config.service_mode == NETWORK_SERVICE_MODE_UDP_VIDEO;
    facts.udp_running = s_network.video_bound && s_network.video_frames_active &&
        video.running && !s_network.draining;
    if (s_network.started && s_network.stack_observable)
    {
        if (facts.udp_mode)
            facts.endpoint_ready = facts.udp_running;
        else if (s_network.active_config.service_mode == NETWORK_SERVICE_MODE_HTTP)
            facts.endpoint_ready = s_network.http_bound && eth_tcp_listening();
        else if (s_network.transport_bound)
        {
            eth_transport_get_statistics(&transport);
            facts.endpoint_ready = transport.ready && transport.listening && transport.udp_start == ERR_OK;
        }
    }
    (void)NetworkProduct_Publish(&facts);
}

//原轮询及等待结果保持不变，额外发布只发生在拥有者完成本轮推进之后。
uint32_t AppV3_NetworkAdvance(void)
{
    uint32_t delay = NetworkService_AdvanceOwned();

    NetworkService_PublishProductStatus();
    return delay;
}
