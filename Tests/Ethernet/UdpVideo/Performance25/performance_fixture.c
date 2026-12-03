//复用原软件夹具，生产任务、Mailbox、帧交接及 lwIP 仍分别编译。
#define AppV3_TestRun Performance25_ArchivedRun
#define RuntimeEvent_Post Performance25_BasePost
#include "../../../ApplicationV3/startup_test.c"
#undef RuntimeEvent_Post
#undef AppV3_TestRun

volatile uint32_t g_performance25_assertions;
volatile uint32_t g_performance25_metrics[16];
static uint32_t s_wake;
static uint32_t s_camera_due, s_network_due;
static uint32_t s_max_same_ms, s_max_attempts;
static uint32_t s_force_tx_busy;
#define PERF_CHECK(condition) do { ++g_performance25_assertions; CHECK(condition); } while (0)

EthResult_t Performance25_BaseTxSubmit(const void *data, size_t length, uint32_t *ticket);

//只注入明确未提交的 MAC Busy，生产 UDP 重试和发送预算不替换。
EthResult_t eth_mac_tx_submit(const void *data, size_t length, uint32_t *ticket)
{
    const uint8_t *frame = data;
    if (s_force_tx_busy != 0U && length >= 71U && frame[12] == 8U && frame[13] == 0U &&
        frame[23] == 17U && frame[36] == 0x13U && frame[37] == 0x8eU)
    {
        --s_force_tx_busy;
        return ETH_BUSY;
    }
    return Performance25_BaseTxSubmit(data, length, ticket);
}

//只记录真实消息路径产生的唤醒。设备和内核时间由本夹具控制，不代表实板执行时间。
SysResult_t RuntimeEvent_Post(RuntimeEventTarget_t target, uint32_t events)
{
    SysResult_t result = Performance25_BasePost(target, events);
    if (result == SYS_OK && (events & RUNTIME_EVENT_WAKE) != 0U)
        s_wake |= 1UL << target;
    return result;
}

static EthUdpVideoStats_t Performance25_Stats(void)
{
    EthUdpVideoStats_t stats = {0};
    RuntimeEventTarget_t saved = owner;
    owner = RUNTIME_TARGET_NETWORK;
    eth_udp_video_get_statistics(&stats);
    owner = saved;
    return stats;
}

static uint32_t Performance25_At(uint32_t now)
{
    uint32_t round, advances = 0U;
    g_hardware.now_ms = now;
    test_tick = pdMS_TO_TICKS(now);
    for (round = 0U; round < 32U; ++round)
    {
        bool progressed = false;
        uint32_t wait_ms;
        if ((s_wake & (1UL << RUNTIME_TARGET_CAMERA)) != 0U ||
            (int32_t)(now - s_camera_due) >= 0)
        {
            s_wake &= ~(1UL << RUNTIME_TARGET_CAMERA);
            owner = RUNTIME_TARGET_CAMERA;
            wait_ms = AppV3_CameraAdvance();
            PERF_CHECK(wait_ms != 0U);
            s_camera_due = now + wait_ms;
            ++advances;
            progressed = true;
        }
        if ((s_wake & (1UL << RUNTIME_TARGET_NETWORK)) != 0U ||
            (int32_t)(now - s_network_due) >= 0)
        {
            EthUdpVideoStats_t before = Performance25_Stats(), after;
            s_wake &= ~(1UL << RUNTIME_TARGET_NETWORK);
            owner = RUNTIME_TARGET_NETWORK;
            wait_ms = AppV3_NetworkAdvance();
            after = Performance25_Stats();
            PERF_CHECK(wait_ms != 0U && wait_ms <= 10U);
            PERF_CHECK(after.send_attempts - before.send_attempts <= 2U);
            if (after.send_attempts - before.send_attempts > s_max_attempts)
                s_max_attempts = after.send_attempts - before.send_attempts;
            s_network_due = now + wait_ms;
            ++advances;
            progressed = true;
        }
        if (!progressed)
            break;
    }
    PERF_CHECK(round < 32U);
    if (advances > s_max_same_ms)
        s_max_same_ms = advances;
    owner = RUNTIME_TARGET_CONTROL;
    return 0U;
}

static uint32_t Performance25_Start(const AppV3Context_t *context, bool camera_active)
{
    NetworkServiceConfig_t config = Test_NetworkConfig(NETWORK_SERVICE_MODE_UDP_VIDEO,
        ETH_ADDRESS_STATIC);
    uint32_t i;
    PERF_CHECK((camera_active ? Test_NetworkViewBoot(context, false) :
        Test_HardwareBoot(context)) == 0U);
    g_network_link = 1U;
    g_network_dhcp_server = 1U; //原 MAC 夹具用此标志回复静态同网段 ARP。
    config.peer_ipv4 = UINT32_C(0xC0A83201);
    config.peer_port = 5006U;
    config.profile = NETWORK_SERVICE_UDP_VIDEO_PROFILE_V1;
    owner = RUNTIME_TARGET_CONTROL;
    PERF_CHECK(NetworkService_RequestConfig(2U, NETWORK_SERVICE_START, config) == SYS_OK);
    PERF_CHECK(Test_ServiceStep(RUNTIME_TARGET_NETWORK) == SYS_OK);
    s_camera_due = s_network_due = g_hardware.now_ms;
    for (i = 0U; i < 1000U &&
        (g_network_status.flags & NETWORK_SERVICE_UDP_VIDEO_READY) == 0U; ++i)
        PERF_CHECK(Performance25_At(g_hardware.now_ms + 1U) == 0U);
    PERF_CHECK(g_network_status.flags == (3U | NETWORK_SERVICE_UDP_VIDEO_READY));
    PERF_CHECK(g_network_status.tcp_listen.used == 0U && g_network_status.tcp_pcb.used == 0U);
    PERF_CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_NETWORK, 2U, APP_V3_HW_ACTIVE, SYS_OK));
    return 0U;
}

static uint32_t Performance25_Stop(void)
{
    uint32_t i;
    EthUdpVideoStats_t before = Performance25_Stats(), after;
    owner = RUNTIME_TARGET_CONTROL;
    PERF_CHECK(NetworkService_Request(3U, NETWORK_SERVICE_STOP, 0U) == SYS_OK);
    PERF_CHECK(Test_ServiceStep(RUNTIME_TARGET_NETWORK) == SYS_OK);
    s_wake |= (1UL << RUNTIME_TARGET_NETWORK) | (1UL << RUNTIME_TARGET_CAMERA);
    for (i = 0U; i < 1000U && netif_list != NULL; ++i)
        PERF_CHECK(Performance25_At(g_hardware.now_ms + 1U) == 0U);
    PERF_CHECK(netif_list == NULL);
    PERF_CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_NETWORK, 3U, APP_V3_HW_READY, SYS_OK));
    owner = RUNTIME_TARGET_NETWORK;
    (void)AppV3_NetworkAdvance();
    after = Performance25_Stats();
    PERF_CHECK(NetworkFrames_Retired() && !after.frame_pinned);
    PERF_CHECK(after.datagrams_sent == before.datagrams_sent);
    PERF_CHECK(g_network_status.udp_pcb.used == 0U && g_network_status.pbuf.used == 0U &&
        g_network_status.heap.used == 0U);
    PERF_CHECK(g_network_frame_releases == g_hardware.frame_acquire_calls);
    owner = RUNTIME_TARGET_CONTROL;
    return 0U;
}

static uint32_t Performance25_UntilPinned(void)
{
    uint32_t i;
    for (i = 0U; i < 1000U && Performance25_Stats().datagrams_sent == 0U; ++i)
        PERF_CHECK(Performance25_At(g_hardware.now_ms + 1U) == 0U);
    PERF_CHECK(Performance25_Stats().frame_pinned &&
        Performance25_Stats().datagrams_sent == 2U);
    return 0U;
}

static uint32_t Performance25_Budget(const AppV3Context_t *context, uint32_t scenario)
{
    EthUdpVideoStats_t stats;
    uint32_t i, now, before;
    PERF_CHECK(Performance25_Start(context, true) == 0U);
    g_network_frame_bytes = 61440U;
    g_network_frame_ready = 1U;
    PERF_CHECK(Performance25_UntilPinned() == 0U);
    owner = RUNTIME_TARGET_NETWORK;
    stats = Performance25_Stats();
    now = g_hardware.now_ms;
    if (scenario == 301U)
    {
        before = stats.send_attempts;
        PERF_CHECK(eth_udp_video_wait_ms(10U) == 5U);
        for (i = 0U; i < 10U; ++i)
            eth_udp_video_poll();
        PERF_CHECK(Performance25_Stats().send_attempts == before);
        g_hardware.now_ms = now + 4U;
        eth_udp_video_poll();
        PERF_CHECK(Performance25_Stats().send_attempts == before &&
            eth_udp_video_wait_ms(10U) == 1U);
        g_hardware.now_ms = now + 5U;
        eth_udp_video_poll();
        PERF_CHECK(Performance25_Stats().send_attempts == before + 2U);
        g_hardware.now_ms = now + 105U;
        {
            uint32_t ticket;
            while (eth_mac_tx_reclaim(&ticket) == ETH_OK)
            {
            }
        }
        before = Performance25_Stats().send_attempts;
        eth_udp_video_poll();
        PERF_CHECK(Performance25_Stats().send_attempts == before + 2U);
    }
    else if (scenario == 309U)
    {
        before = stats.send_attempts;
        g_hardware.now_ms = now + 5U;
        s_force_tx_busy = 1U;
        eth_udp_video_poll();
        stats = Performance25_Stats();
        PERF_CHECK(stats.send_attempts == before + 1U && stats.send_errors == 1U &&
            stats.send_retries == 0U && stats.datagrams_sent == 2U && stats.frame_pinned);
        eth_udp_video_poll();
        stats = Performance25_Stats();
        PERF_CHECK(stats.send_attempts == before + 2U && stats.send_retries == 1U &&
            stats.datagrams_sent == 3U && stats.frame_pinned);
        eth_udp_video_poll();
        PERF_CHECK(Performance25_Stats().send_attempts == before + 2U &&
            eth_udp_video_wait_ms(10U) == 5U);
    }
    else if (scenario == 303U)
    {
        before = stats.send_attempts;
        PERF_CHECK(eth_udp_video_wait_ms(0U) == 0U && eth_udp_video_wait_ms(2U) == 2U);
        owner = RUNTIME_TARGET_CONTROL;
        PERF_CHECK(eth_udp_video_wait_ms(10U) == 10U);
        owner = RUNTIME_TARGET_NETWORK;
        PERF_CHECK(Performance25_Stats().send_attempts == before);
        eth_udp_video_pause();
        PERF_CHECK(eth_udp_video_wait_ms(10U) == 10U &&
            !Performance25_Stats().frame_pinned);
    }
    else
    {
        g_hardware.now_ms = now + 250U;
        eth_udp_video_poll();
        stats = Performance25_Stats();
        PERF_CHECK(stats.frame_timeouts == 1U && stats.frames_dropped == 1U &&
            stats.frames_sent == 0U && stats.datagrams_sent == 2U && !stats.frame_pinned);
    }
    return Performance25_Stop();
}

static uint32_t Performance25_Continuous(const AppV3Context_t *context, bool maximum)
{
    uint32_t start, now, capture_due, first_complete = 0U, i;
    uint32_t goal = maximum ? 1U : 100U;
    EthUdpVideoStats_t stats;
    PERF_CHECK(Performance25_Start(context, true) == 0U);
    start = capture_due = g_hardware.now_ms;
    g_performance25_metrics[0] = start;
    for (i = 0U; i < 5000U; ++i)
    {
        now = start + i;
        if ((int32_t)(now - capture_due) >= 0 && g_network_frame_ready == 0U)
        {
            if (maximum)
                g_network_frame_bytes = 61440U;
            else
                Test_UseNetworkJpegFixture();
            g_network_frame_ready = 1U;
            capture_due = now + 33U;
        }
        PERF_CHECK(Performance25_At(now) == 0U);
        stats = Performance25_Stats();
        if (stats.frames_sent != 0U && first_complete == 0U)
            first_complete = now;
        if (stats.frames_sent >= goal)
            break;
    }
    stats = Performance25_Stats();
    PERF_CHECK(i < 5000U && stats.frames_sent == goal && stats.frames_dropped == 0U);
    PERF_CHECK(stats.frame_timeouts == 0U && stats.send_errors == 0U &&
        stats.release_errors == 0U);
    if (maximum)
        PERF_CHECK(stats.datagrams_sent == 46U && g_hardware.now_ms - start < 250U);
    else
        PERF_CHECK(stats.datagrams_sent == 800U && g_hardware.now_ms - first_complete <= 3960U);
    g_performance25_metrics[1] = g_hardware.now_ms - start;
    g_performance25_metrics[2] = first_complete;
    g_performance25_metrics[3] = g_hardware.now_ms;
    g_performance25_metrics[4] = stats.frames_sent;
    g_performance25_metrics[5] = stats.datagrams_sent;
    PERF_CHECK(Performance25_Stop() == 0U);
    return 0U;
}

static uint32_t Performance25_Ready(const AppV3Context_t *context)
{
    uint32_t now, start;
    PERF_CHECK(Performance25_Start(context, false) == 0U);
    start = g_hardware.now_ms;
    for (now = start; now - start < 1000U; ++now)
        PERF_CHECK(Performance25_At(now) == 0U);
    PERF_CHECK(Performance25_Stats().send_attempts == 0U &&
        g_hardware.frame_acquire_calls == 0U && s_max_same_ms <= 16U);
    return Performance25_Stop();
}

static uint32_t Performance25_Demand(const AppV3Context_t *context)
{
    AppMessage_t request, response;
    NetworkFrameView_t view;
    uint32_t token;
    uint32_t i;
    PERF_CHECK(Test_NetworkViewBoot(context, false) == 0U);
    owner = RUNTIME_TARGET_NETWORK;
    PERF_CHECK(NetworkFrames_Begin() == SYS_OK && NetworkFrames_Resume() == SYS_OK);
    PERF_CHECK(Test_NetworkViewProduce(77U) == 0U);
    PERF_CHECK(NetworkFrames_AcquireView(&view, &token) == NETWORK_FRAME_ACQUIRED);
    for (i = 0U; i < 8U; ++i)
        NetworkFrames_RequestNext();
    owner = RUNTIME_TARGET_CAMERA;
    PERF_CHECK(!App_MessagesReceive(APP_CHANNEL_NETWORK_TO_CAMERA, &request));
    owner = RUNTIME_TARGET_NETWORK;
    PERF_CHECK(NetworkFrames_ReleaseView(token + 1U) == SYS_ERR_INVALID_ARG);
    PERF_CHECK(NetworkFrames_ReleaseView(token) == SYS_OK);
    reject_next_queue_send = true;
    NetworkFrames_RequestNext();
    PERF_CHECK(rejected_queue_sends == 1U);
    NetworkFrames_RequestNext();
    for (i = 0U; i < 8U; ++i)
        NetworkFrames_RequestNext();
    owner = RUNTIME_TARGET_CAMERA;
    PERF_CHECK(App_MessagesReceive(APP_CHANNEL_NETWORK_TO_CAMERA, &request) &&
        request.type == APP_MESSAGE_FRAME_REQUEST);
    PERF_CHECK(!App_MessagesReceive(APP_CHANNEL_NETWORK_TO_CAMERA, &response));
    response = request;
    response.type = APP_MESSAGE_FRAME_OFFER;
    response.source = RUNTIME_TARGET_CAMERA;
    response.result = SYS_ERR_INVALID_STATE;
    PERF_CHECK(App_MessagesSend(APP_CHANNEL_CAMERA_TO_NETWORK, &response) == SYS_OK);
    owner = RUNTIME_TARGET_NETWORK;
    NetworkFrames_Poll();
    NetworkFrames_BeginStop();
    NetworkFrames_RequestNext();
    PERF_CHECK(NetworkFrames_Retired());
    owner = RUNTIME_TARGET_CAMERA;
    PERF_CHECK(App_MessagesReceive(APP_CHANNEL_NETWORK_TO_CAMERA, &response) &&
        response.type == APP_MESSAGE_RETURN_ACK_CONSUMED);
    PERF_CHECK(!App_MessagesReceive(APP_CHANNEL_NETWORK_TO_CAMERA, &response));
    return 0U;
}

typedef struct
{
    bool offered, pinned;
    uint32_t releases;
} Performance25_Source_t;

static EthUdpVideoAcquire_t Performance25_Acquire(void *context, EthUdpVideoFrame_t *frame,
    uint32_t *token)
{
    static const uint8_t data[4097] = {0xffU, 0xd8U};
    Performance25_Source_t *source = context;
    if (source->offered)
        return ETH_UDP_VIDEO_UNAVAILABLE;
    source->offered = source->pinned = true;
    *frame = (EthUdpVideoFrame_t){data, sizeof(data), 0U, g_hardware.now_ms};
    *token = 1U;
    return ETH_UDP_VIDEO_ACQUIRED;
}

static err_t Performance25_Release(void *context, uint32_t token)
{
    Performance25_Source_t *source = context;
    if (!source->pinned || token != 1U)
        return ERR_ARG;
    source->pinned = false;
    ++source->releases;
    return ERR_OK;
}

static uint32_t Performance25_Wrap(const AppV3Context_t *context)
{
    Performance25_Source_t source = {false, false, 0U};
    EthUdpVideoSource_t callbacks = {&source, Performance25_Acquire, Performance25_Release};
    ip4_addr_t peer;
    uint32_t attempts;
    PERF_CHECK(Performance25_Start(context, true) == 0U);
    owner = RUNTIME_TARGET_NETWORK;
    //仅用公开入口替换本次软件夹具的数据源，实际 TX PCB、lwIP 和限速器不替换。
    eth_udp_video_begin_stop();
    PERF_CHECK(eth_udp_video_finish_stop() == ERR_OK);
    IP4_ADDR(&peer, 192, 168, 50, 1);
    PERF_CHECK(eth_udp_video_init(netif_list, &peer, 5006U, &callbacks) == ERR_OK);
    eth_udp_video_resume();
    g_hardware.now_ms = UINT32_MAX - 2U;
    eth_udp_video_poll();
    attempts = Performance25_Stats().send_attempts;
    PERF_CHECK(attempts == 2U && source.pinned && eth_udp_video_wait_ms(10U) == 5U);
    g_hardware.now_ms = 1U;
    eth_udp_video_poll();
    PERF_CHECK(Performance25_Stats().send_attempts == attempts &&
        eth_udp_video_wait_ms(10U) == 1U);
    g_hardware.now_ms = 2U;
    eth_udp_video_poll();
    PERF_CHECK(Performance25_Stats().send_attempts == attempts + 2U &&
        source.releases == 1U && !source.pinned);
    PERF_CHECK(Performance25_Stop() == 0U);
    return 0U;
}

static uint32_t Performance25_NegativeCooldown(const AppV3Context_t *context)
{
    AppMessage_t request, response, next;
    uint32_t start = UINT32_MAX - 5U;
    PERF_CHECK(Test_NetworkViewBoot(context, false) == 0U);
    owner = RUNTIME_TARGET_NETWORK;
    PERF_CHECK(NetworkFrames_Begin() == SYS_OK && NetworkFrames_Resume() == SYS_OK);
    g_hardware.now_ms = start;
    NetworkFrames_RequestNext();
    owner = RUNTIME_TARGET_CAMERA;
    PERF_CHECK(App_MessagesReceive(APP_CHANNEL_NETWORK_TO_CAMERA, &request));
    response = request;
    response.type = APP_MESSAGE_FRAME_OFFER;
    response.source = RUNTIME_TARGET_CAMERA;
    response.result = SYS_ERR_INVALID_STATE;
    PERF_CHECK(App_MessagesSend(APP_CHANNEL_CAMERA_TO_NETWORK, &response) == SYS_OK);
    owner = RUNTIME_TARGET_NETWORK;
    NetworkFrames_Poll();
    NetworkFrames_RequestNext();
    owner = RUNTIME_TARGET_CAMERA;
    PERF_CHECK(App_MessagesReceive(APP_CHANNEL_NETWORK_TO_CAMERA, &response) &&
        response.type == APP_MESSAGE_RETURN_ACK_CONSUMED);
    PERF_CHECK(!App_MessagesReceive(APP_CHANNEL_NETWORK_TO_CAMERA, &next));
    g_hardware.now_ms = start + 9U;
    owner = RUNTIME_TARGET_NETWORK;
    NetworkFrames_Poll();
    NetworkFrames_RequestNext();
    owner = RUNTIME_TARGET_CAMERA;
    PERF_CHECK(!App_MessagesReceive(APP_CHANNEL_NETWORK_TO_CAMERA, &next));
    g_hardware.now_ms = start + 10U;
    owner = RUNTIME_TARGET_NETWORK;
    NetworkFrames_Poll();
    owner = RUNTIME_TARGET_CAMERA;
    PERF_CHECK(App_MessagesReceive(APP_CHANNEL_NETWORK_TO_CAMERA, &next) &&
        next.type == APP_MESSAGE_FRAME_REQUEST && next.command_id == request.command_id + 1U);
    PERF_CHECK(!App_MessagesReceive(APP_CHANNEL_NETWORK_TO_CAMERA, &response));
    response = next;
    response.type = APP_MESSAGE_FRAME_OFFER;
    response.source = RUNTIME_TARGET_CAMERA;
    response.result = SYS_ERR_INVALID_STATE;
    PERF_CHECK(App_MessagesSend(APP_CHANNEL_CAMERA_TO_NETWORK, &response) == SYS_OK);
    owner = RUNTIME_TARGET_NETWORK;
    NetworkFrames_Poll();
    NetworkFrames_RequestNext();
    NetworkFrames_BeginStop();
    NetworkFrames_RequestNext();
    PERF_CHECK(NetworkFrames_Retired());
    owner = RUNTIME_TARGET_CAMERA;
    PERF_CHECK(App_MessagesReceive(APP_CHANNEL_NETWORK_TO_CAMERA, &response) &&
        response.type == APP_MESSAGE_RETURN_ACK_CONSUMED);
    PERF_CHECK(!App_MessagesReceive(APP_CHANNEL_NETWORK_TO_CAMERA, &response));
    return 0U;
}

uint32_t Performance25_TestRun(uint32_t scenario)
{
    const AppV3Context_t *context;
    uint32_t result;
    fixture_video.output = VIDEO_OUTPUT_USB_UVC;
    fixture_video.camera = (CameraConfig_t){320U, 240U, CAMERA_PIXEL_FORMAT_JPEG};
    fixture_storage.record_fps = 25U;
    PERF_CHECK(App_Init() == SYS_OK && App_MessagesInit() == SYS_OK);
    context = AppV3_GetContext();
    if (scenario == 301U || scenario == 303U || scenario == 307U || scenario == 309U)
        result = Performance25_Budget(context, scenario);
    else if (scenario == 302U || scenario == 304U)
        result = Performance25_Continuous(context, scenario == 302U);
    else if (scenario == 305U)
        result = Performance25_Ready(context);
    else if (scenario == 308U)
        result = Performance25_Wrap(context);
    else if (scenario == 310U)
        result = Performance25_NegativeCooldown(context);
    else
        result = Performance25_Demand(context);
    g_performance25_metrics[6] = s_max_same_ms;
    g_performance25_metrics[7] = s_max_attempts;
    g_performance25_metrics[8] = g_network_frame_releases;
    g_performance25_metrics[9] = g_hardware.frame_acquire_calls;
    return result;
}
