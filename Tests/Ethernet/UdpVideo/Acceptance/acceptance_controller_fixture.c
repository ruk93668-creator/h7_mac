//复用冻结测试调度器；生产服务、Registry、Mailbox、Queue 和 lwIP 独立编译。
#define AppV3_TestRun U1C_LegacyTestRun
#include "../../../ApplicationV3/startup_test.c"
#undef AppV3_TestRun
#include "udp_acceptance_controller.h"

volatile uint32_t g_acceptance_assertions;
volatile uint32_t g_acceptance_metrics[12];
volatile int g_acceptance_probe_result;
static uint32_t s_refused_offers, s_consumed, s_requests;
static uint32_t s_network_stopped_at_camera_stop;
#define ACCEPT_CHECK(condition) do { ++g_acceptance_assertions; CHECK(condition); } while (0)

SysResult_t Test_RealAppMessagesSend(AppChannel_t channel, const AppMessage_t *message);
SysResult_t App_MessagesSend(AppChannel_t channel, const AppMessage_t *message)
{
    SysResult_t result = Test_RealAppMessagesSend(channel, message);
    if (result != SYS_OK)
        return result;
    if (channel == APP_CHANNEL_NETWORK_TO_CAMERA && message->type == APP_MESSAGE_FRAME_REQUEST)
        ++s_requests;
    if (channel == APP_CHANNEL_CAMERA_TO_NETWORK && message->type == APP_MESSAGE_FRAME_OFFER &&
        message->result == SYS_ERR_INVALID_STATE && message->stream_epoch == 0U &&
        message->lease_id == 0U)
        ++s_refused_offers;
    if (channel == APP_CHANNEL_NETWORK_TO_CAMERA && message->type == APP_MESSAGE_RETURN_ACK_CONSUMED)
        ++s_consumed;
    return result;
}

static void AcceptanceTest_Config(void)
{
    fixture_video.output = VIDEO_OUTPUT_USB_UVC;
    fixture_video.camera = (CameraConfig_t){320U, 240U, CAMERA_PIXEL_FORMAT_JPEG};
    fixture_storage.record_fps = 25U;
}

static uint32_t AcceptanceTest_Boot(bool initialize_controller)
{
    AcceptanceTest_Config();
    ACCEPT_CHECK(App_Init() == SYS_OK);
    ACCEPT_CHECK(App_MessagesInit() == SYS_OK);
    ACCEPT_CHECK(Test_StartBusiness(AppV3_GetContext()) == 0U);
    if (initialize_controller)
        ACCEPT_CHECK(UdpAcceptance_Init() == SYS_OK);
    g_network_link = 1U;
    g_network_dhcp_server = 1U;
    return 0U;
}

static uint32_t AcceptanceTest_Control(void)
{
    uint32_t consumed;
    owner = RUNTIME_TARGET_CONTROL;
    ACCEPT_CHECK(AppV3Business_Drain(&consumed) == SYS_OK);
    UdpAcceptance_Poll();
    return 0U;
}

static uint32_t AcceptanceTest_Step(uint32_t ms)
{
    SysResult_t result;
    g_hardware.now_ms += ms;
    result = Test_ServiceStep(RUNTIME_TARGET_CAMERA);
    ACCEPT_CHECK(result == SYS_OK || result == SYS_ERR_BUSY || result == SYS_ERR_TIMEOUT);
    if (g_udp_acceptance_status.pending_service == RUNTIME_TARGET_CAMERA &&
        g_udp_acceptance_status.pending_operation == CAMERA_SERVICE_STOP)
        s_network_stopped_at_camera_stop = g_network_stop_calls;
    Test_PollHardware(RUNTIME_TARGET_CAMERA);
    result = Test_ServiceStep(RUNTIME_TARGET_NETWORK);
    ACCEPT_CHECK(result == SYS_OK || result == SYS_ERR_BUSY || result == SYS_ERR_TIMEOUT);
    Test_PollHardware(RUNTIME_TARGET_NETWORK);
    return AcceptanceTest_Control();
}

static uint32_t AcceptanceTest_Command(uint32_t revision, uint32_t operation)
{
    g_udp_acceptance_command.config = UdpAcceptance_DefaultConfig();
    g_udp_acceptance_command.operation = operation;
    g_udp_acceptance_command.revision = revision;
    ACCEPT_CHECK(AcceptanceTest_Control() == 0U);
    ACCEPT_CHECK(g_udp_acceptance_status.accepted_revision == revision &&
        g_udp_acceptance_status.command_result == SYS_OK);
    return 0U;
}

static uint32_t AcceptanceTest_Until(uint32_t state, uint32_t max_steps)
{
    uint32_t i;
    for (i = 0U; i < max_steps && g_udp_acceptance_status.state != state; ++i)
        ACCEPT_CHECK(AcceptanceTest_Step(10U) == 0U);
    ACCEPT_CHECK(g_udp_acceptance_status.state == state);
    return 0U;
}

static uint32_t AcceptanceTest_H0(void)
{
    ACCEPT_CHECK(AcceptanceTest_Command(1U, UDP_ACCEPTANCE_H0_START) == 0U);
    ACCEPT_CHECK(AcceptanceTest_Until(UDP_ACCEPTANCE_H0_READY, 80U) == 0U);
    ACCEPT_CHECK(g_network_status.flags == 0x13U &&
        g_network_status.udp_pcb.used == 1U && g_network_discover == 0U &&
        g_network_status.address.ip.addr == PP_HTONL(UINT32_C(0xC0A83202)) &&
        g_hardware.capture_start_calls == 0U);
    return 0U;
}

static uint32_t AcceptanceTest_Stream(uint32_t revision)
{
    ACCEPT_CHECK(AcceptanceTest_Command(revision, UDP_ACCEPTANCE_STREAM_START) == 0U);
    ACCEPT_CHECK(AcceptanceTest_Step(10U) == 0U);
    g_hardware.frame_ready = true;
    ACCEPT_CHECK(AcceptanceTest_Until(UDP_ACCEPTANCE_STREAMING, 60U) == 0U);
    ACCEPT_CHECK(g_hardware.capture_start_calls == 1U &&
        g_udp_acceptance_status.camera.hardware.state == APP_V3_HW_ACTIVE);
    return 0U;
}

static uint32_t AcceptanceTest_Stop(uint32_t revision)
{
    uint32_t releases = g_network_frame_releases;
    ACCEPT_CHECK(AcceptanceTest_Command(revision, UDP_ACCEPTANCE_STOP) == 0U);
    ACCEPT_CHECK(AcceptanceTest_Until(UDP_ACCEPTANCE_DONE, 80U) == 0U);
    ACCEPT_CHECK(g_udp_acceptance_status.network_owned == 0U &&
        g_udp_acceptance_status.camera_owned == 0U &&
        g_udp_acceptance_status.cleanup_result == SYS_OK &&
        g_udp_acceptance_status.uncertain == 0U &&
        g_network_status.udp_pcb.used == 0U && g_network_status.pbuf.used == 0U &&
        g_network_status.heap.used == 0U && g_network_frame_releases == releases);
    return 0U;
}

static uint32_t AcceptanceTest_Tasks(void)
{
    ACCEPT_CHECK(U1C_LegacyTestRun(15U) == 0U);
    ACCEPT_CHECK(created_threads == RUNTIME_TARGET_COUNT &&
        scheduled_stack_words == 768U && scheduled_priority == 2U);
    ACCEPT_CHECK(((const AppV3ThreadSpec_t *)scheduled_argument)->owner == RUNTIME_TARGET_CONTROL);
    ACCEPT_CHECK(ControlTask_Create() == SYS_ERR_INVALID_STATE);
    return 0U;
}

static uint32_t AcceptanceTest_BootPath(void)
{
    UdpAcceptanceBoot_t boot = {.prepared = false};
    const AppV3Context_t *context;
    static const RuntimeEventTarget_t services[] =
        {RUNTIME_TARGET_CAMERA, RUNTIME_TARGET_USB, RUNTIME_TARGET_STORAGE, RUNTIME_TARGET_NETWORK};
    uint32_t i;
    AcceptanceTest_Config();
    check_boot_order = true;
    ACCEPT_CHECK(App_TasksCreate() == SYS_OK);
    ACCEPT_CHECK(App_Init() == SYS_OK);
    context = AppV3_GetContext();
    ACCEPT_CHECK(App_TasksRecordInitialization(SYS_OK) == SYS_OK);
    scheduler = taskSCHEDULER_RUNNING;
    event_test = true;
    ACCEPT_CHECK(UdpAcceptance_ControlBootPrepare(&boot) == SYS_OK &&
        g_app_tasks_debug.boot_released == 1U && fixture_loops[RUNTIME_TARGET_CONTROL] == &boot.loop);
    ACCEPT_CHECK(UdpAcceptance_ControlBootPrepare(&boot) == SYS_ERR_ALREADY_EXISTS);
    for (i = 0U; i < 4U; ++i)
    {
        owner = services[i];
        g_acceptance_probe_result = AppV3_InitService(owner, context);
        ACCEPT_CHECK(g_acceptance_probe_result == SYS_OK);
        ACCEPT_CHECK(AppV3_ReportInitialization(owner, SYS_OK) == SYS_OK);
    }
    owner = RUNTIME_TARGET_CONTROL;
    ACCEPT_CHECK(!AppV3_BusinessReady());
    ACCEPT_CHECK(UdpAcceptance_ControlStep(&boot) == SYS_OK && AppV3_BusinessReady());
    ACCEPT_CHECK(UdpAcceptance_ControlStep(&boot) == SYS_OK &&
        boot.controller_initialized && g_udp_acceptance_status.state == UDP_ACCEPTANCE_IDLE);
    ACCEPT_CHECK(g_hardware.capture_start_calls == 0U && g_network_init_calls == 0U &&
        created_threads == RUNTIME_TARGET_COUNT);
    return 0U;
}

static uint32_t AcceptanceTest_Refusal(void)
{
    uint32_t i;
    ACCEPT_CHECK(AcceptanceTest_Boot(true) == 0U && AcceptanceTest_H0() == 0U);
    for (i = 0U; i < 40U; ++i)
        ACCEPT_CHECK(AcceptanceTest_Step(10U) == 0U);
    ACCEPT_CHECK(s_requests > 3U && s_refused_offers > 3U && s_consumed > 3U &&
        g_hardware.frame_acquire_calls == 0U && g_hardware.capture_start_calls == 0U &&
        g_network_frame_releases == 0U && g_network_status.udp_video.datagrams_sent == 0U);
    ACCEPT_CHECK(AcceptanceTest_Stream(2U) == 0U);
    ACCEPT_CHECK(g_udp_acceptance_status.first_fault == SYS_OK);
    ACCEPT_CHECK(AcceptanceTest_Stop(3U) == 0U);
    ACCEPT_CHECK(s_consumed >= s_refused_offers && s_network_stopped_at_camera_stop > 0U);
    return 0U;
}

static uint32_t AcceptanceTest_ValueCopy(void)
{
    ACCEPT_CHECK(AcceptanceTest_Boot(true) == 0U);
    g_udp_acceptance_command.operation = UDP_ACCEPTANCE_H0_START;
    g_udp_acceptance_command.config = UdpAcceptance_DefaultConfig();
    g_udp_acceptance_command.config.peer_ipv4 = UINT32_C(0xC0A83201);
    g_udp_acceptance_command.revision = 1U;
    ACCEPT_CHECK(AcceptanceTest_Control() == 0U &&
        g_udp_acceptance_status.command_result == SYS_ERR_INVALID_ARG &&
        g_udp_acceptance_status.rejected_revision == 1U && g_network_init_calls == 0U);
    ACCEPT_CHECK(AcceptanceTest_Command(2U, UDP_ACCEPTANCE_H0_START) == 0U);
    g_udp_acceptance_command.config.peer_port = 5006U;
    g_udp_acceptance_command.config.peer_ipv4 = 0U;
    ACCEPT_CHECK(AcceptanceTest_Until(UDP_ACCEPTANCE_H0_READY, 80U) == 0U);
    ACCEPT_CHECK(g_network_status.flags == 0x13U);
    return AcceptanceTest_Stop(3U);
}

static uint32_t AcceptanceTest_Owner(void)
{
    ACCEPT_CHECK(UdpAcceptance_Init() == SYS_ERR_BUSY);
    owner = RUNTIME_TARGET_NETWORK;
    ACCEPT_CHECK(UdpAcceptance_Init() == SYS_ERR_INVALID_STATE);
    UdpAcceptance_Poll();
    ACCEPT_CHECK(g_udp_acceptance_status.heartbeat == 0U);
    owner = RUNTIME_TARGET_CONTROL;
    ACCEPT_CHECK(AcceptanceTest_Boot(true) == 0U);
    ACCEPT_CHECK(UdpAcceptance_Init() == SYS_ERR_ALREADY_EXISTS);
    owner = RUNTIME_TARGET_CAMERA;
    g_udp_acceptance_command.revision = 1U;
    g_udp_acceptance_command.operation = UDP_ACCEPTANCE_H0_START;
    UdpAcceptance_Poll();
    ACCEPT_CHECK(g_udp_acceptance_status.accepted_revision == 0U);
    return 0U;
}

static uint32_t AcceptanceTest_Backpressure(void)
{
    uint32_t before;
    ACCEPT_CHECK(AcceptanceTest_Boot(true) == 0U);
    reject_next_queue_send = true;
    ACCEPT_CHECK(AcceptanceTest_Command(1U, UDP_ACCEPTANCE_H0_START) == 0U);
    before = g_udp_acceptance_status.pending_id;
    ACCEPT_CHECK(g_udp_acceptance_status.pending_accepted == 0U && rejected_queue_sends == 1U);
    ACCEPT_CHECK(AcceptanceTest_Control() == 0U &&
        g_udp_acceptance_status.pending_accepted == 1U && g_udp_acceptance_status.pending_id == before);
    ACCEPT_CHECK(AcceptanceTest_Until(UDP_ACCEPTANCE_H0_READY, 80U) == 0U);
    ACCEPT_CHECK(g_network_start_calls == 1U);
    return AcceptanceTest_Stop(2U);
}

static uint32_t AcceptanceTest_Late(void)
{
    uint32_t id;
    ACCEPT_CHECK(AcceptanceTest_Boot(true) == 0U);
    ACCEPT_CHECK(AcceptanceTest_Command(1U, UDP_ACCEPTANCE_H0_START) == 0U);
    id = g_udp_acceptance_status.pending_id;
    g_hardware.now_ms += 5000U;
    ACCEPT_CHECK(AcceptanceTest_Control() == 0U &&
        g_udp_acceptance_status.state == UDP_ACCEPTANCE_UNCERTAIN &&
        g_udp_acceptance_status.pending_id == id &&
        g_udp_acceptance_status.pending_accepted == 1U &&
        g_udp_acceptance_status.first_fault == SYS_ERR_TIMEOUT);
    g_udp_acceptance_command.revision = 2U;
    g_udp_acceptance_command.operation = UDP_ACCEPTANCE_H0_START;
    ACCEPT_CHECK(AcceptanceTest_Control() == 0U &&
        g_udp_acceptance_status.command_result == SYS_ERR_BUSY &&
        g_udp_acceptance_status.pending_id == id);
    ACCEPT_CHECK(AcceptanceTest_Step(10U) == 0U);
    ACCEPT_CHECK(g_udp_acceptance_status.state == UDP_ACCEPTANCE_FAULT &&
        g_udp_acceptance_status.pending_id == 0U &&
        g_udp_acceptance_status.first_fault == SYS_ERR_TIMEOUT && g_network_init_calls == 0U);
    return 0U;
}

static uint32_t AcceptanceTest_StreamStop(void)
{
    ACCEPT_CHECK(AcceptanceTest_Boot(true) == 0U && AcceptanceTest_H0() == 0U);
    ACCEPT_CHECK(AcceptanceTest_Stream(2U) == 0U);
    ACCEPT_CHECK(AcceptanceTest_Stop(3U) == 0U);
    ACCEPT_CHECK(s_network_stopped_at_camera_stop == 1U && g_hardware.capture_stop_calls == 1U);
    return 0U;
}

static uint32_t AcceptanceTest_Restart(void)
{
    uint32_t before;
    ACCEPT_CHECK(AcceptanceTest_Boot(true) == 0U && AcceptanceTest_H0() == 0U);
    before = g_network_start_calls;
    ACCEPT_CHECK(AcceptanceTest_Command(2U, UDP_ACCEPTANCE_RESTART) == 0U);
    g_udp_acceptance_command.config.peer_ipv4 = 0U;
    ACCEPT_CHECK(AcceptanceTest_Until(UDP_ACCEPTANCE_H0_READY, 80U) == 0U);
    ACCEPT_CHECK(g_network_start_calls == before + 1U && g_network_stop_calls == 1U &&
        g_network_status.flags == 0x13U && g_network_status.udp_pcb.used == 1U);
    return AcceptanceTest_Stop(3U);
}

static uint32_t AcceptanceTest_Subscription(void)
{
    uint32_t tickets[3], i;
    static const RuntimeEventTarget_t services[] =
        {RUNTIME_TARGET_CAMERA,RUNTIME_TARGET_USB,RUNTIME_TARGET_STORAGE};
    ACCEPT_CHECK(AcceptanceTest_Boot(false) == 0U);
    for (i = 0U; i < 3U; ++i)
        ACCEPT_CHECK(AppV3Business_Subscribe(services[i], Test_StoreEvent, NULL, &tickets[i]) == SYS_OK);
    ACCEPT_CHECK(UdpAcceptance_Init() == SYS_ERR_NO_RESOURCE);
    ACCEPT_CHECK(g_network_init_calls == 0U);
    ACCEPT_CHECK(AppV3Business_Unsubscribe(tickets[0]) == SYS_OK);
    ACCEPT_CHECK(UdpAcceptance_Init() == SYS_OK);
    return 0U;
}

static uint32_t AcceptanceTest_CameraFailure(void)
{
    uint32_t i;
    ACCEPT_CHECK(AcceptanceTest_Boot(true) == 0U && AcceptanceTest_H0() == 0U);
    ACCEPT_CHECK(AcceptanceTest_Command(2U, UDP_ACCEPTANCE_STREAM_START) == 0U);
    for (i = 0U; i < 800U && g_udp_acceptance_status.state != UDP_ACCEPTANCE_FAULT; ++i)
        ACCEPT_CHECK(AcceptanceTest_Step(10U) == 0U);
    ACCEPT_CHECK(g_udp_acceptance_status.state == UDP_ACCEPTANCE_FAULT &&
        g_udp_acceptance_status.first_fault == SYS_ERR_TIMEOUT &&
        g_udp_acceptance_status.network_owned == 0U && g_udp_acceptance_status.camera_owned == 0U &&
        g_network_status.udp_pcb.used == 0U && g_udp_acceptance_status.uncertain == 0U);
    return 0U;
}

static uint32_t AcceptanceTest_Revision(void)
{
    ACCEPT_CHECK(AcceptanceTest_Boot(true) == 0U && AcceptanceTest_H0() == 0U);
    ACCEPT_CHECK(AcceptanceTest_Command(2U, UDP_ACCEPTANCE_QUERY) == 0U);
    g_udp_acceptance_command.revision = 1U;
    ACCEPT_CHECK(AcceptanceTest_Control() == 0U &&
        g_udp_acceptance_status.command_result == SYS_ERR_PROTOCOL);
    ACCEPT_CHECK(AcceptanceTest_Command(3U, UDP_ACCEPTANCE_STOP) == 0U);
    return AcceptanceTest_Until(UDP_ACCEPTANCE_DONE, 80U);
}

static uint32_t AcceptanceTest_Wire(void)
{
    uint32_t i;
    ACCEPT_CHECK(AcceptanceTest_Boot(true) == 0U && AcceptanceTest_H0() == 0U);
    ACCEPT_CHECK(AcceptanceTest_Stream(2U) == 0U);
    Test_UseNetworkJpegFixture();
    g_network_frame_ready = 1U;
    for (i = 0U; i < 80U && g_network_status.udp_video.frames_sent == 0U; ++i)
        ACCEPT_CHECK(AcceptanceTest_Step(10U) == 0U);
    ACCEPT_CHECK(g_network_status.udp_video.frames_sent == 1U &&
        g_network_frame_releases == 1U && g_network_status.udp_video.frames_dropped == 0U);
    return AcceptanceTest_Stop(3U);
}

static uint32_t AcceptanceTest_Arp(void)
{
    uint32_t i;
    ACCEPT_CHECK(AcceptanceTest_Boot(true) == 0U);
    g_network_dhcp_server = 0U;
    ACCEPT_CHECK(AcceptanceTest_Command(1U, UDP_ACCEPTANCE_H0_START) == 0U);
    for (i = 0U; i < 80U; ++i)
        ACCEPT_CHECK(AcceptanceTest_Step(10U) == 0U);
    ACCEPT_CHECK(g_udp_acceptance_status.state == UDP_ACCEPTANCE_NETWORK_READY_WAIT &&
        g_network_status.udp_video.datagrams_sent == 0U && g_hardware.capture_start_calls == 0U);
    g_network_dhcp_server = 1U;
    ACCEPT_CHECK(AcceptanceTest_Until(UDP_ACCEPTANCE_H0_READY, 700U) == 0U);
    return AcceptanceTest_Stop(2U);
}

static uint32_t AcceptanceTest_QueuedLate(void)
{
    ACCEPT_CHECK(AcceptanceTest_Boot(true) == 0U);
    ACCEPT_CHECK(AcceptanceTest_Command(1U, UDP_ACCEPTANCE_H0_START) == 0U);
    ACCEPT_CHECK(Test_ServiceStep(RUNTIME_TARGET_CAMERA) == SYS_OK);
    g_hardware.now_ms += 5000U;
    ACCEPT_CHECK(AcceptanceTest_Control() == 0U);
    ACCEPT_CHECK(g_udp_acceptance_status.first_fault == SYS_ERR_TIMEOUT &&
        g_udp_acceptance_status.state == UDP_ACCEPTANCE_FAULT &&
        g_udp_acceptance_status.pending_id == 0U && g_network_init_calls == 0U);
    return 0U;
}

uint32_t AcceptanceTest_SeedGate(void) __attribute__((noinline));
uint32_t AcceptanceTest_SeedGate(void)
{
    return g_acceptance_assertions;
}

static uint32_t AcceptanceTest_Exhaustion(bool fully)
{
    ACCEPT_CHECK(AcceptanceTest_Boot(true) == 0U && AcceptanceTest_H0() == 0U);
    (void)AcceptanceTest_SeedGate();
    g_udp_acceptance_command.operation = UDP_ACCEPTANCE_QUERY;
    g_udp_acceptance_command.revision = 2U;
    ACCEPT_CHECK(AcceptanceTest_Control() == 0U &&
        g_udp_acceptance_status.command_result == SYS_ERR_NO_RESOURCE &&
        g_udp_acceptance_status.first_fault == SYS_ERR_NO_RESOURCE);
    if (fully)
    {
        ACCEPT_CHECK(g_udp_acceptance_status.state == UDP_ACCEPTANCE_UNCERTAIN &&
            g_udp_acceptance_status.uncertain == 1U &&
            g_udp_acceptance_status.network_owned == 1U && g_network_status.udp_pcb.used == 1U);
    }
    else
    {
        ACCEPT_CHECK(g_udp_acceptance_status.pending_id == UINT32_MAX);
        ACCEPT_CHECK(AcceptanceTest_Until(UDP_ACCEPTANCE_FAULT, 80U) == 0U);
        ACCEPT_CHECK(g_udp_acceptance_status.uncertain == 0U &&
            g_udp_acceptance_status.network_owned == 0U && g_network_status.udp_pcb.used == 0U);
    }
    return 0U;
}

static uint32_t AcceptanceTest_Foreign(void)
{
    AppMessage_t message = {.command_id = 0U};
    uint32_t consumed;
    ACCEPT_CHECK(AcceptanceTest_Boot(true) == 0U);
    ACCEPT_CHECK(AcceptanceTest_Command(1U, UDP_ACCEPTANCE_H0_START) == 0U);
    owner = RUNTIME_TARGET_CAMERA;
    message.type = APP_MESSAGE_ACK;
    message.source = owner;
    message.command_id = 999U;
    message.stream_epoch = 1U;
    message.timestamp_ms = RUNTIME_TARGET_CONTROL;
    message.frame_id = APP_V3_HW_READY;
    message.frame.size_bytes = APP_V3_HARDWARE_RESULT_TAG;
    ACCEPT_CHECK(App_MessagesSend(APP_CHANNEL_CONTROL, &message) == SYS_OK);
    owner = RUNTIME_TARGET_CONTROL;
    ACCEPT_CHECK(AppV3Business_Drain(&consumed) == SYS_OK &&
        g_udp_acceptance_status.callback_foreign == 1U && g_udp_acceptance_status.terminal_count == 0U);
    owner = RUNTIME_TARGET_CAMERA;
    message.command_id = g_udp_acceptance_status.pending_id;
    message.frame_id = 0U;
    message.frame.size_bytes = APP_V3_SERVICE_RESULT_TAG;
    ACCEPT_CHECK(App_MessagesSend(APP_CHANNEL_CONTROL, &message) == SYS_OK);
    owner = RUNTIME_TARGET_CONTROL;
    ACCEPT_CHECK(AppV3Business_Drain(&consumed) == SYS_OK &&
        g_udp_acceptance_status.callback_rejected == 1U && g_udp_acceptance_status.terminal_count == 0U);
    ACCEPT_CHECK(AcceptanceTest_Until(UDP_ACCEPTANCE_H0_READY, 80U) == 0U);
    return AcceptanceTest_Stop(2U);
}


static uint32_t AcceptanceTest_ReadyLate(void)
{
    uint32_t i;
    ACCEPT_CHECK(AcceptanceTest_Boot(true) == 0U);
    ACCEPT_CHECK(AcceptanceTest_Command(1U, UDP_ACCEPTANCE_H0_START) == 0U);
    ACCEPT_CHECK(AcceptanceTest_Until(UDP_ACCEPTANCE_NETWORK_READY_WAIT, 40U) == 0U);
    for (i = 0U; i < 30U; ++i)
    {
        Test_PollHardware(RUNTIME_TARGET_CAMERA);
        Test_NetworkTick(10U);
    }
    ACCEPT_CHECK(g_network_status.flags == 0x13U);
    g_hardware.now_ms = 29900U;
    ACCEPT_CHECK(AcceptanceTest_Control() == 0U);
    ACCEPT_CHECK(AcceptanceTest_Control() == 0U &&
        g_udp_acceptance_status.pending_accepted == 1U);
    ACCEPT_CHECK(Test_ServiceStep(RUNTIME_TARGET_NETWORK) == SYS_OK);
    Test_PollHardware(RUNTIME_TARGET_NETWORK);
    g_hardware.now_ms = 31000U;
    ACCEPT_CHECK(AcceptanceTest_Control() == 0U);
    ACCEPT_CHECK(g_udp_acceptance_status.first_fault == SYS_ERR_TIMEOUT);
    ACCEPT_CHECK(AcceptanceTest_Until(UDP_ACCEPTANCE_FAULT, 80U) == 0U);
    ACCEPT_CHECK(g_udp_acceptance_status.network_owned == 0U &&
        g_network_status.udp_pcb.used == 0U);
    return 0U;
}

static uint32_t AcceptanceTest_SubmitLate(void)
{
    ACCEPT_CHECK(AcceptanceTest_Boot(true) == 0U);
    reject_next_queue_send = true;
    ACCEPT_CHECK(AcceptanceTest_Command(1U, UDP_ACCEPTANCE_H0_START) == 0U);
    ACCEPT_CHECK(g_udp_acceptance_status.pending_accepted == 0U &&
        rejected_queue_sends == 1U);
    g_hardware.now_ms += 5000U;
    ACCEPT_CHECK(AcceptanceTest_Control() == 0U);
    ACCEPT_CHECK(g_udp_acceptance_status.first_fault == SYS_ERR_TIMEOUT &&
        g_udp_acceptance_status.pending_id == 0U &&
        g_udp_acceptance_status.state == UDP_ACCEPTANCE_FAULT &&
        g_network_init_calls == 0U);
    return 0U;
}

static uint32_t AcceptanceTest_StopFailure(void)
{
    ACCEPT_CHECK(AcceptanceTest_Boot(true) == 0U && AcceptanceTest_H0() == 0U);
    g_network_stop_fail = 1U;
    ACCEPT_CHECK(AcceptanceTest_Command(2U, UDP_ACCEPTANCE_STOP) == 0U);
    ACCEPT_CHECK(AcceptanceTest_Until(UDP_ACCEPTANCE_UNCERTAIN, 80U) == 0U);
    ACCEPT_CHECK(g_udp_acceptance_status.first_fault < SYS_OK &&
        g_udp_acceptance_status.network_owned == 1U &&
        g_udp_acceptance_status.uncertain == 1U);
    g_network_stop_fail = 0U;
    ACCEPT_CHECK(AcceptanceTest_Command(3U, UDP_ACCEPTANCE_STOP) == 0U);
    ACCEPT_CHECK(AcceptanceTest_Until(UDP_ACCEPTANCE_FAULT, 80U) == 0U);
    ACCEPT_CHECK(g_udp_acceptance_status.first_fault < SYS_OK &&
        g_udp_acceptance_status.network_owned == 0U &&
        g_udp_acceptance_status.cleanup_result == SYS_OK &&
        g_udp_acceptance_status.uncertain == 0U);
    return 0U;
}

static uint32_t AcceptanceTest_Abort(void)
{
    ACCEPT_CHECK(AcceptanceTest_Boot(true) == 0U && AcceptanceTest_H0() == 0U);
    ACCEPT_CHECK(AcceptanceTest_Command(2U, UDP_ACCEPTANCE_STREAM_START) == 0U);
    UdpAcceptance_Abort(SYS_ERR_PROTOCOL);
    ACCEPT_CHECK(g_udp_acceptance_status.first_fault == SYS_ERR_PROTOCOL &&
        g_udp_acceptance_status.pending_accepted == 1U);
    g_hardware.frame_ready = true;
    ACCEPT_CHECK(AcceptanceTest_Until(UDP_ACCEPTANCE_FAULT, 80U) == 0U);
    ACCEPT_CHECK(g_udp_acceptance_status.network_owned == 0U &&
        g_udp_acceptance_status.camera_owned == 0U &&
        g_udp_acceptance_status.cleanup_result == SYS_OK &&
        g_udp_acceptance_status.uncertain == 0U);
    return 0U;
}

uint32_t Acceptance_TestRun(uint32_t scenario)
{
    uint32_t result;
    switch (scenario)
    {
    case 201U: result = AcceptanceTest_Tasks(); break;
    case 202U: result = AcceptanceTest_BootPath(); break;
    case 203U: result = AcceptanceTest_Refusal(); break;
    case 204U: result = AcceptanceTest_ValueCopy(); break;
    case 205U: result = AcceptanceTest_Owner(); break;
    case 206U: result = AcceptanceTest_Backpressure(); break;
    case 207U: result = AcceptanceTest_Late(); break;
    case 208U: result = AcceptanceTest_StreamStop(); break;
    case 209U: result = AcceptanceTest_Restart(); break;
    case 210U: result = AcceptanceTest_Subscription(); break;
    case 211U: result = AcceptanceTest_CameraFailure(); break;
    case 212U: result = AcceptanceTest_Revision(); break;
    case 213U: result = AcceptanceTest_Wire(); break;
    case 214U: result = AcceptanceTest_Arp(); break;
    case 215U: result = AcceptanceTest_QueuedLate(); break;
    case 216U: result = AcceptanceTest_Exhaustion(false); break;
    case 217U: result = AcceptanceTest_Exhaustion(true); break;
    case 218U: result = AcceptanceTest_Foreign(); break;
    case 219U: result = AcceptanceTest_ReadyLate(); break;
    case 220U: result = AcceptanceTest_SubmitLate(); break;
    case 221U: result = AcceptanceTest_StopFailure(); break;
    default: result = AcceptanceTest_Abort(); break;
    }
    g_acceptance_metrics[0] = s_requests;
    g_acceptance_metrics[1] = s_refused_offers;
    g_acceptance_metrics[2] = s_consumed;
    g_acceptance_metrics[3] = g_network_status.udp_pcb.used;
    g_acceptance_metrics[4] = g_network_status.heap.used;
    g_acceptance_metrics[5] = g_network_status.pbuf.used;
    g_acceptance_metrics[6] = g_udp_acceptance_status.first_fault;
    g_acceptance_metrics[7] = g_udp_acceptance_status.cleanup_result;
    g_acceptance_metrics[8] = g_network_status.udp_video.frames_sent;
    g_acceptance_metrics[9] = g_network_status.udp_video.datagrams_sent;
    g_acceptance_metrics[10] = g_udp_acceptance_status.terminal_count;
    g_acceptance_metrics[11] = g_udp_acceptance_status.state;
    return result;
}
