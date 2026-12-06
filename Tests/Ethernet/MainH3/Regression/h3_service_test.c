//只复用调度、身份和设备夹具；V3服务、Mailbox和FreeRTOS Queue独立编译。
#define AppV3_TestRun H3LegacyFixtureRun
#include "../../../ApplicationV3/startup_test.c"
#undef AppV3_TestRun
#include "h3_control_bridge.h"

volatile uint32_t g_h3_assertions;
volatile uint32_t g_h3_diagnostics[24];

static uint32_t H3_Failure(uint32_t line)
{
    AppV3SupervisorStatus_t pipeline = {0};
    AppV3SupervisorNetworkStatus_t network = {0};
    owner = RUNTIME_TARGET_CONTROL;
    (void)AppV3Supervisor_Read(&pipeline);
    (void)AppV3Supervisor_ReadNetwork(&network);
    g_h3_diagnostics[0] = g_h3_status.phase;
    g_h3_diagnostics[1] = g_h3_status.accepted_revision;
    g_h3_diagnostics[2] = g_h3_status.completed_revision;
    g_h3_diagnostics[3] = g_h3_status.rejected_revision;
    g_h3_diagnostics[4] = g_h3_status.deferred_revision;
    g_h3_diagnostics[5] = g_h3_status.test_pending_id;
    g_h3_diagnostics[6] = g_h3_status.test_pending_operation;
    g_h3_diagnostics[7] = (uint32_t)g_h3_status.command_result;
    g_h3_diagnostics[8] = (uint32_t)g_h3_status.first_fault;
    g_h3_diagnostics[9] = pipeline.active;
    g_h3_diagnostics[10] = pipeline.uncertain;
    g_h3_diagnostics[11] = pipeline.pending_id;
    g_h3_diagnostics[12] = (uint32_t)pipeline.first_fault;
    g_h3_diagnostics[13] = network.pending_valid;
    g_h3_diagnostics[14] = network.ready;
    g_h3_diagnostics[15] = network.instance_owned;
    g_h3_diagnostics[16] = g_network_status.flags;
    g_h3_diagnostics[17] = g_network_start_calls;
    g_h3_diagnostics[18] = g_network_stop_calls;
    g_h3_diagnostics[19] = g_h3_test_service.commands;
    g_h3_diagnostics[20] = g_h3_test_service.marker;
    g_h3_diagnostics[21] = g_h3_status.test_events;
    g_h3_diagnostics[22] = g_h3_status.stale_events;
    g_h3_diagnostics[23] = g_h3_status.timeout_events;
    if (g_failure == 0U)
        g_failure = line;
    return g_failure;
}

#define H3_CHECK(condition) do { ++g_h3_assertions; if (!(condition)) { \
    return H3_Failure(__LINE__); } } while (0)

//仍由真实Registry发布Record，四个原服务不够时不放行业务。
static uint32_t H3_Boot(bool full_startup)
{
    static const RuntimeEventTarget_t services[] = {
        RUNTIME_TARGET_CAMERA, RUNTIME_TARGET_USB, RUNTIME_TARGET_STORAGE, RUNTIME_TARGET_NETWORK};
    const AppV3Context_t *context;
    uint32_t i;
    fixture_video.output = VIDEO_OUTPUT_USB_UVC;
    fixture_video.camera = (CameraConfig_t){320U, 240U, CAMERA_PIXEL_FORMAT_JPEG};
    fixture_storage.record_fps = 25U;
    fixture_storage.segment_bytes = 1024U;
    g_network_link = 1U;
    g_network_dhcp_server = 1U; //复用夹具的直连ARP应答，静态配置不发DHCP。
    check_boot_order = true;
    H3_CHECK(RUNTIME_TARGET_H3_TEST != RUNTIME_TARGET_CONTROL && RUNTIME_TARGET_COUNT == 7U);
    H3_CHECK(App_TasksReleaseBoot() == SYS_ERR_INVALID_STATE);
    H3_CHECK(App_TasksCreate() == SYS_OK && created_threads == 7U &&
        g_app_tasks_debug.created_tasks == 7U);
    H3_CHECK(App_TasksCreate() == SYS_ERR_INVALID_STATE && created_threads == 7U);
    H3_CHECK(App_Init() == SYS_OK);
    context = AppV3_GetContext();
    H3_CHECK(App_TasksRecordInitialization(SYS_OK) == SYS_OK);
    H3_CHECK(App_TasksReleaseBoot() == SYS_ERR_INVALID_STATE);
    scheduler = taskSCHEDULER_RUNNING;
    H3_CHECK(App_TasksReleaseBoot() == SYS_OK);
    for (i = 0U; i < sizeof(services) / sizeof(services[0]); ++i)
    {
        owner = services[i];
        H3_CHECK(AppV3_InitService(owner, context) == SYS_OK);
        H3_CHECK(AppV3_ReportInitialization(owner, SYS_OK) == SYS_OK);
    }
    owner = RUNTIME_TARGET_CONTROL;
    if (!full_startup)
        H3_CHECK(AppV3_DrainInitialization() == SYS_OK && !AppV3_BusinessReady());
    owner = RUNTIME_TARGET_H3_TEST;
    H3_CHECK(AppV3_InitService(owner, context) == SYS_OK);
    if (full_startup)
    {
        //第五份真实报告遇到原四槽队列背压，Record保留而业务仍不放行。
        H3_CHECK(AppV3_ReportInitialization(owner, SYS_OK) == SYS_ERR_NO_RESOURCE);
        H3_CHECK(!AppV3_BusinessReady());
        owner = RUNTIME_TARGET_CONTROL;
        H3_CHECK(AppV3_DrainInitialization() == SYS_OK && !AppV3_BusinessReady());
        owner = RUNTIME_TARGET_H3_TEST;
    }
    H3_CHECK(AppV3_ReportInitialization(owner, SYS_OK) == SYS_OK);
    owner = RUNTIME_TARGET_CONTROL;
    H3_CHECK(AppV3_DrainInitialization() == SYS_OK && AppV3_BusinessReady());
    H3_CHECK(fixture_loops[RUNTIME_TARGET_H3_TEST] != NULL &&
        fixture_loops[RUNTIME_TARGET_H3_TEST]->owner == RUNTIME_TARGET_H3_TEST);
    event_test = true;
    H3_CHECK(H3Control_Init() == SYS_OK);
    H3_CHECK(H3Control_Init() == SYS_ERR_ALREADY_EXISTS);
    H3Control_Poll();
    return 0U;
}

//设备夹具只提供时钟和帧，命令与终结始终由真实事件循环处理。
static void H3_ServiceRound(RuntimeEventTarget_t service)
{
    owner = service;
    (void)AppV3Mailbox_Flush((AppV3ServiceMailbox_t *)fixture_loops[service]->context);
    (void)Test_ServiceStep(service);
    owner = service;
    if (service == RUNTIME_TARGET_H3_TEST)
        (void)H3Test_Advance();
    else
        Test_PollHardware(service);
    owner = RUNTIME_TARGET_CONTROL;
}

static void H3_Pump(uint32_t rounds)
{
    uint32_t i, consumed;
    for (i = 0U; i < rounds; ++i)
    {
        g_hardware.now_ms += 50U;
        test_tick += pdMS_TO_TICKS(50U);
        g_hardware.frame_ready = true;
        g_network_frame_ready = 1U;
        owner = RUNTIME_TARGET_CONTROL;
        H3Control_Poll();
        H3_ServiceRound(RUNTIME_TARGET_H3_TEST);
        H3_ServiceRound(RUNTIME_TARGET_CAMERA);
        H3_ServiceRound(RUNTIME_TARGET_USB);
        H3_ServiceRound(RUNTIME_TARGET_STORAGE);
        H3_ServiceRound(RUNTIME_TARGET_NETWORK);
        (void)AppV3Business_Drain(&consumed);
        H3Control_Poll();
    }
}

static NetworkServiceConfig_t H3_Config(void)
{
    NetworkServiceConfig_t config = Test_NetworkConfig(NETWORK_SERVICE_MODE_UDP_VIDEO, ETH_ADDRESS_STATIC);
    //该夹具的真实ARP应答端为.1；实板工程固定使用.10，生产协议不变。
    config.peer_ipv4 = UINT32_C(0xC0A83201);
    config.peer_port = 5600U;
    config.profile = NETWORK_SERVICE_UDP_VIDEO_PROFILE_V1;
    return config;
}

//与Watch约定一致，先写内容，最后发布revision，不清理控制器内部状态。
static void H3_Publish(uint32_t revision, uint32_t operation, uint32_t run_id,
    NetworkServiceConfig_t config)
{
    g_h3_command.version = H3_CONTROL_VERSION;
    g_h3_command.operation = operation;
    g_h3_command.run_id = run_id;
    g_h3_command.config = config;
    g_h3_command.revision = revision;
}

static bool H3_Complete(uint32_t revision)
{
    uint32_t i;
    for (i = 0U; i < 600U; ++i)
    {
        H3_Pump(1U);
        if (g_h3_status.completed_revision == revision)
            return true;
        if (g_h3_status.phase == H3_PHASE_FAULT)
            return false;
    }
    return false;
}

static uint32_t H3_Retired(void)
{
    AppV3SupervisorStatus_t pipeline;
    AppV3SupervisorNetworkStatus_t network;
    H3_CHECK(AppV3Supervisor_Read(&pipeline) == SYS_OK && !pipeline.active && !pipeline.uncertain &&
        !pipeline.planning && pipeline.pending_id == 0U);
    H3_CHECK(AppV3Supervisor_ReadNetwork(&network) == SYS_OK && !network.instance_owned &&
        !network.pending_valid && !network.active_valid);
    H3_CHECK(netif_list == NULL && g_network_status.flags == 0U &&
        g_network_status.driver.state == ETH_MAC_READY);
    H3_CHECK(g_network_status.udp_pcb.used == 0U && g_network_status.tcp_pcb.used == 0U &&
        g_network_status.tcp_seg.used == 0U && g_network_status.pbuf.used == 0U);
    H3_CHECK(!g_network_status.recovering && g_network_status.transport.connections == 0U);
    H3_CHECK(g_hardware.frame_acquire_calls == g_network_frame_releases);
    return 0U;
}

uint32_t H3Service_TestRun(uint32_t scenario)
{
    NetworkServiceConfig_t config = H3_Config(), bad;
    AppV3SupervisorNetworkStatus_t network;
    AppV3RecordRef_t record = {0};
    AppV3Queue_t excess;
    uint32_t i, before, consumed;
    H3_CHECK(sizeof(H3ControlCommand_t) == 32U && sizeof(AppV3ServiceCommand_t) == 16U);
    H3_CHECK(H3_Boot(scenario == 15U) == 0U);
    if (scenario == 0U || scenario == 15U)
    {
        H3_CHECK(AppV3_FindService(RUNTIME_TARGET_H3_TEST) != NULL);
        H3_CHECK(AppV3Record_Open(RUNTIME_TARGET_H3_TEST, 0U, &record) == SYS_OK);
        H3_CHECK(AppV3_IsServiceInstance(RUNTIME_TARGET_H3_TEST, record.instance));
        H3_CHECK(AppV3Record_Close(&record) == SYS_OK);
        H3_CHECK(AppV3Queue_Alloc(sizeof(AppMessage_t), 4U, &excess) == SYS_ERR_NO_RESOURCE);
        H3_Pump(10U);
        H3_CHECK(g_network_init_calls == 0U && g_network_start_calls == 0U && netif_list == NULL);
        H3_CHECK(g_hardware.sensor_start_calls == 0U && g_hardware.capture_start_calls == 0U);
        H3_CHECK(g_h3_test_service.heartbeat > 0U && g_h3_test_service.commands == 0U);
        return 0U;
    }
    if (scenario == 1U)
    {
        owner = RUNTIME_TARGET_H3_TEST;
        H3_CHECK(NetworkService_Request(1U, NETWORK_SERVICE_START, 0U) == SYS_ERR_INVALID_STATE);
        H3_CHECK(NetworkService_Request(2U, NETWORK_SERVICE_STOP, 0U) == SYS_ERR_INVALID_STATE);
        H3_CHECK(NetworkService_RequestConfig(3U, NETWORK_SERVICE_START, config) == SYS_ERR_INVALID_STATE);
        H3_CHECK(AppV3Supervisor_ConfigureNetwork(config) == SYS_ERR_INVALID_STATE);
        H3_CHECK(AppV3Supervisor_StartNetwork() == SYS_ERR_INVALID_STATE);
        H3_CHECK(H3Control_Init() == SYS_ERR_INVALID_STATE);
        H3Control_Poll();
        owner = RUNTIME_TARGET_CONTROL;
        H3_CHECK(g_network_init_calls == 0U && g_network_start_calls == 0U &&
            g_h3_test_service.commands == 0U);
        return 0U;
    }
    if (scenario == 5U)
    {
        for (i = 1U; i <= 4U; ++i)
            H3_CHECK(H3TestService_Request(i, H3_TEST_ARM, 88U) == SYS_OK);
        H3_CHECK(H3TestService_Request(5U, H3_TEST_ARM, 88U) == SYS_ERR_BUSY);
        H3_CHECK(g_h3_test_service.commands == 0U);
        H3_ServiceRound(RUNTIME_TARGET_H3_TEST);
        H3_CHECK(AppV3Business_Drain(&consumed) == SYS_OK && consumed > 0U);
        H3_CHECK(H3TestService_Request(5U, H3_TEST_ARM, 88U) == SYS_OK);
        H3_CHECK(g_network_init_calls == 0U && g_network_start_calls == 0U);
        return 0U;
    }
    if (scenario == 11U)
    {
        owner = RUNTIME_TARGET_H3_TEST;
        H3_CHECK(H3TestService_Request(1U, H3_TEST_ARM, 1U) == SYS_ERR_INVALID_STATE);
        owner = RUNTIME_TARGET_CONTROL;
        H3_CHECK(H3TestService_Request(0U, H3_TEST_ARM, 1U) == SYS_ERR_INVALID_ARG);
        H3_CHECK(H3TestService_Request(1U, (H3TestOperation_t)99U, 1U) == SYS_ERR_INVALID_ARG);
        H3_Publish(1U, 99U, 1U, config);
        H3Control_Poll();
        H3_CHECK(g_h3_status.rejected_revision == 1U && g_network_start_calls == 0U);
        H3_CHECK(g_h3_status.accepted_revision == 0U);
        return 0U;
    }
    if (scenario == 13U)
    {
        H3_CHECK(AppV3Supervisor_Set(APP_V3_PIPE_USB, 0U) == SYS_OK);
        g_hardware.usb_configured = g_hardware.uvc_present = true;
        H3_Pump(30U);
        H3_Publish(1U, H3_COMMAND_START, 1U, config);
        H3Control_Poll();
        H3_CHECK(g_h3_status.rejected_revision == 1U &&
            g_h3_status.command_result == SYS_ERR_INVALID_STATE);
        H3_CHECK(g_h3_test_service.commands == 0U && g_network_start_calls == 0U);
        H3_CHECK(g_hardware.usb_stop_calls == 0U);
        return 0U;
    }
    if (scenario == 14U)
    {
        for (i = 1U; i <= 4U; ++i)
            H3_CHECK(H3TestService_Request(i, H3_TEST_ARM, 1U) == SYS_OK);
        H3_Publish(1U, H3_COMMAND_START, 1U, config);
        H3Control_Poll();
        H3_CHECK(g_h3_status.accepted_revision == 0U && g_h3_status.rejected_revision == 0U &&
            g_h3_status.phase == H3_PHASE_QUEUE_ARM);
        H3_CHECK(g_network_start_calls == 0U && g_h3_command.revision == 1U);
        H3_ServiceRound(RUNTIME_TARGET_H3_TEST);
        (void)AppV3Business_Drain(&consumed);
        H3_CHECK(H3_Complete(1U));
        H3_CHECK(g_h3_status.accepted_revision == 1U && g_h3_status.first_fault == SYS_OK);
        H3_Publish(2U, H3_COMMAND_STOP, 1U, config);
        H3_CHECK(H3_Complete(2U));
        return H3_Retired();
    }
    H3_Publish(1U, H3_COMMAND_START, 1U, config);
    H3Control_Poll();
    H3_CHECK(g_network_start_calls == 0U && g_h3_test_service.commands == 0U);
    if (scenario == 12U)
    {
        //暂不调度Network，保留真实队列里的START，不能伪造其ACK。
        for (i = 0U; i < 12U; ++i)
        {
            g_hardware.now_ms += 50U;
            test_tick += pdMS_TO_TICKS(50U);
            g_hardware.frame_ready = true;
            H3_ServiceRound(RUNTIME_TARGET_H3_TEST);
            H3_ServiceRound(RUNTIME_TARGET_CAMERA);
            (void)AppV3Business_Drain(&consumed);
            H3Control_Poll();
        }
        H3_CHECK(AppV3Supervisor_ReadNetwork(&network) == SYS_OK && network.pending_valid);
        H3_CHECK(g_network_start_calls == 0U);
        g_hardware.now_ms += 180001U;
        test_tick += pdMS_TO_TICKS(180001U);
        H3Control_Poll();
        H3Control_Poll();
        H3_CHECK(g_h3_status.first_fault == SYS_ERR_TIMEOUT && g_h3_status.cleanup_requested);
        H3_CHECK(AppV3Supervisor_ReadNetwork(&network) == SYS_OK && network.pending_valid);
        H3_Pump(200U);
        H3_CHECK(g_h3_status.completed_revision == 1U &&
            g_h3_status.command_result == SYS_ERR_TIMEOUT && g_h3_status.cleanup_result == SYS_OK);
        return H3_Retired();
    }
    if (scenario == 3U)
    {
        g_h3_command.config.peer_port = 5601U;
        H3_CHECK(g_h3_status.frozen_config.peer_port == 5600U);
    }
    if (scenario == 4U)
    {
        H3_Publish(2U, H3_COMMAND_STOP, 1U, config);
        H3Control_Poll();
        H3_CHECK(g_h3_status.deferred_revision == 2U &&
            g_h3_status.rejected_revision == 0U && g_h3_status.accepted_revision == 1U);
        H3_CHECK(H3_Complete(2U));
        H3_CHECK(g_h3_status.accepted_revision == 2U && g_h3_status.completed_revision == 2U);
        return H3_Retired();
    }
    if (scenario == 6U)
    {
        for (i = 1U; i <= 4U; ++i)
            H3_CHECK(UsbService_Request(i, USB_SERVICE_QUERY, 0U) == SYS_OK);
        H3_ServiceRound(RUNTIME_TARGET_USB);
        H3_ServiceRound(RUNTIME_TARGET_H3_TEST);
        H3_CHECK(((AppV3ServiceMailbox_t *)fixture_loops[RUNTIME_TARGET_H3_TEST]->context)->pending_valid);
        H3_CHECK(g_network_start_calls == 0U && g_h3_status.completed_revision == 0U);
    }
    if (scenario == 9U)
    {
        before = g_h3_status.test_pending_id;
        g_hardware.now_ms += 120001U;
        test_tick += pdMS_TO_TICKS(120001U);
        H3Control_Poll();
        H3_CHECK(g_h3_status.timeout_events > 0U && g_h3_status.first_fault == SYS_ERR_TIMEOUT);
        H3_CHECK(before != 0U && g_h3_status.test_pending_id == before);
        H3_Pump(50U);
        H3_CHECK(g_network_start_calls == 0U && g_h3_status.test_pending_id == 0U);
        H3_CHECK(g_h3_status.first_fault == SYS_ERR_TIMEOUT &&
            g_h3_status.command_result == SYS_ERR_TIMEOUT &&
            g_h3_test_service.marker == H3_TEST_FAILED);
        return 0U;
    }
    H3_CHECK(H3_Complete(1U));
    H3_CHECK(g_h3_status.command_result == SYS_OK && g_h3_status.first_fault == SYS_OK);
    H3_CHECK(g_h3_status.test_events >= 2U && g_h3_test_service.marker == H3_TEST_RUNNING);
    H3_CHECK(AppV3Supervisor_ReadNetwork(&network) == SYS_OK && network.ready && network.active_valid);
    H3_CHECK(network.active_config.peer_port == 5600U && g_network_status.flags == 0x13U &&
        g_network_status.udp_pcb.used == 1U);
    H3_CHECK(g_network_start_calls == 1U && g_hardware.sensor_start_calls == 1U);
    H3_Pump(8U);
    H3_CHECK(g_hardware.frame_acquire_calls > 0U && g_network_frame_releases > 0U);
    if (scenario == 7U)
    {
        bad = config;
        bad.version = 0U;
        H3_Publish(2U, H3_COMMAND_RESTART, 1U, bad);
        H3Control_Poll();
        H3_CHECK(g_h3_status.rejected_revision == 2U && g_h3_status.command_result == SYS_ERR_INVALID_ARG);
        H3_CHECK(AppV3Supervisor_ReadNetwork(&network) == SYS_OK && network.ready && network.active_valid);
        H3_CHECK(g_network_start_calls == 1U && g_network_stop_calls == 0U);
        return 0U;
    }
    if (scenario == 8U)
    {
        before = g_h3_status.stale_events;
        H3_CHECK(H3TestService_Request(0x7A100100U, H3_TEST_MARK_RUNNING, 1U) == SYS_OK);
        H3_ServiceRound(RUNTIME_TARGET_H3_TEST);
        H3_CHECK(AppV3Business_Drain(&consumed) == SYS_OK && consumed == 1U);
        H3_CHECK(g_h3_status.stale_events == before + 1U && g_h3_status.completed_revision == 1U);
        H3_CHECK(H3TestService_Request(0x7A100100U, H3_TEST_MARK_RUNNING, 1U) == SYS_OK);
        H3_ServiceRound(RUNTIME_TARGET_H3_TEST);
        H3_CHECK(g_h3_test_service.commands == 4U &&
            g_h3_test_service.last_result == SYS_ERR_ALREADY_EXISTS &&
            g_h3_test_service.marker == H3_TEST_RUNNING);
        H3_CHECK(g_network_start_calls == 1U && g_network_stop_calls == 0U);
        return 0U;
    }
    if (scenario == 10U)
    {
        config.peer_port = 5602U;
        H3_Publish(2U, H3_COMMAND_RESTART, 1U, config);
        H3Control_Poll();
        g_h3_command.config.peer_port = 5603U;
        H3_CHECK(H3_Complete(2U));
        H3_CHECK(AppV3Supervisor_ReadNetwork(&network) == SYS_OK && network.ready &&
            network.active_config.peer_port == 5602U);
        H3_CHECK(g_network_start_calls == 2U && g_network_stop_calls == 1U);
        H3_Publish(3U, H3_COMMAND_STOP, 1U, config);
        H3_CHECK(H3_Complete(3U));
        return H3_Retired();
    }
    H3_Publish(2U, H3_COMMAND_STOP, 1U, config);
    H3_CHECK(H3_Complete(2U));
    H3_CHECK(g_h3_test_service.marker == H3_TEST_STOPPED && g_h3_status.first_fault == SYS_OK);
    return H3_Retired();
}
