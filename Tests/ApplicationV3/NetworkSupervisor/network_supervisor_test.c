//复用测试夹具，不包含生产实现；所有Service和FreeRTOS队列单独编译。
#define AppV3_TestRun M1_LegacyFixtureRun
#include "../startup_test.c"
#undef AppV3_TestRun

volatile uint32_t g_m1_assertions;
const volatile uint32_t g_m1_abi_sizes[4] = {sizeof(NetworkServiceConfig_t), sizeof(AppV3MailboxNetworkCommand_t),
    sizeof(AppV3SupervisorNetworkStatus_t), sizeof(AppV3SupervisorStatus_t)};
volatile uint32_t g_m1_diagnostics[20];

static uint32_t M1_Failure(uint32_t line)
{
    AppV3SupervisorStatus_t pipeline = {0};
    AppV3SupervisorNetworkStatus_t network = {0};
    owner = RUNTIME_TARGET_CONTROL;
    (void)AppV3Supervisor_Read(&pipeline);
    (void)AppV3Supervisor_ReadNetwork(&network);
    g_m1_diagnostics[0] = pipeline.active;
    g_m1_diagnostics[1] = pipeline.uncertain;
    g_m1_diagnostics[2] = pipeline.pending_id;
    g_m1_diagnostics[3] = pipeline.pending_component;
    g_m1_diagnostics[4] = (uint32_t)pipeline.first_fault;
    g_m1_diagnostics[5] = pipeline.planning;
    g_m1_diagnostics[6] = network.pending_operation;
    g_m1_diagnostics[7] = (uint32_t)network.result;
    g_m1_diagnostics[8] = network.instance_owned;
    g_m1_diagnostics[9] = network.pending_valid;
    g_m1_diagnostics[10] = g_network_status.flags;
    g_m1_diagnostics[11] = g_network_status.lifecycle;
    g_m1_diagnostics[12] = (uint32_t)g_network_status.first_fault;
    g_m1_diagnostics[13] = g_network_start_calls;
    g_m1_diagnostics[14] = g_network_stop_calls;
    g_m1_diagnostics[15] = g_hardware.sensor_start_calls;
    g_m1_diagnostics[16] = g_hardware.sensor_stop_calls;
    g_m1_diagnostics[17] = g_hardware.frame_acquire_calls;
    g_m1_diagnostics[18] = (uint32_t)pipeline.camera.result;
    g_m1_diagnostics[19] = pipeline.camera.hardware.state;
    if (g_failure == 0U)
        g_failure = line;
    return g_failure;
}

#define M1_CHECK(condition) do { ++g_m1_assertions; if (!(condition)) { \
    return M1_Failure(__LINE__); } } while (0)

//与常驻AppV3_ServiceRun相同，先重投暂存终结，再处理本轮队列及硬件。
static void M1_ServiceRound(RuntimeEventTarget_t service)
{
    owner = service;
    (void)AppV3Mailbox_Flush((AppV3ServiceMailbox_t *)fixture_loops[service]->context);
    owner = RUNTIME_TARGET_CONTROL;
    Test_SupervisorStep(service);
}

//只推进虚拟硬件时钟和已有任务事件循环，不替代监督器、邮箱或服务状态机。
static void M1_Pump(uint32_t rounds, uint32_t step_ms)
{
    uint32_t i, consumed;
    for (i = 0U; i < rounds; ++i)
    {
        g_hardware.now_ms += step_ms;
        test_tick += pdMS_TO_TICKS(step_ms);
        g_hardware.frame_ready = true;
        M1_ServiceRound(RUNTIME_TARGET_CAMERA);
        M1_ServiceRound(RUNTIME_TARGET_USB);
        M1_ServiceRound(RUNTIME_TARGET_STORAGE);
        M1_ServiceRound(RUNTIME_TARGET_NETWORK);
        owner = RUNTIME_TARGET_CONTROL;
        (void)AppV3Business_Drain(&consumed);
        AppV3Supervisor_Poll();
    }
}

static bool M1_Ready(uint32_t rounds)
{
    AppV3SupervisorNetworkStatus_t network;
    uint32_t i;
    for (i = 0U; i < rounds; ++i)
    {
        M1_Pump(1U, 50U);
        if (AppV3Supervisor_ReadNetwork(&network) == SYS_OK && network.ready &&
            network.active_valid && !network.pending_valid)
            return true;
    }
    return false;
}

static bool M1_Stopped(uint32_t rounds)
{
    AppV3SupervisorStatus_t pipeline;
    AppV3SupervisorNetworkStatus_t network;
    uint32_t i;
    for (i = 0U; i < rounds; ++i)
    {
        M1_Pump(1U, 50U);
        if (AppV3Supervisor_Read(&pipeline) == SYS_OK &&
            AppV3Supervisor_ReadNetwork(&network) == SYS_OK && !pipeline.planning &&
            pipeline.pending_id == 0U && pipeline.pending_component == 0U &&
            !(pipeline.active & APP_V3_PIPE_NETWORK) && !network.pending_valid &&
            !network.instance_owned && !network.active_valid)
            return true;
    }
    return false;
}

static NetworkServiceConfig_t M1_Config(uint8_t mode, uint8_t address)
{
    NetworkServiceConfig_t config = Test_NetworkConfig(mode, address);
    if (mode == NETWORK_SERVICE_MODE_UDP_VIDEO)
    {
        config.peer_ipv4 = UINT32_C(0xC0A83201);
        config.peer_port = 5600U;
        config.profile = NETWORK_SERVICE_UDP_VIDEO_PROFILE_V1;
    }
    return config;
}

static uint32_t M1_Start(NetworkServiceConfig_t config)
{
    M1_CHECK(AppV3Supervisor_ConfigureNetwork(config) == SYS_OK);
    M1_CHECK(AppV3Supervisor_StartNetwork() == SYS_OK);
    M1_CHECK(M1_Ready(200U));
    return 0U;
}

static uint32_t M1_CheckRetired(void)
{
    M1_CHECK(netif_list == NULL && g_network_status.flags == 0U);
    M1_CHECK(g_network_status.driver.state == ETH_MAC_READY);
    M1_CHECK(g_network_status.udp_pcb.used == 0U && g_network_status.tcp_pcb.used == 0U);
    M1_CHECK(g_network_status.tcp_seg.used == 0U && g_network_status.pbuf.used == 0U);
    M1_CHECK(g_network_status.transport.connections == 0U && !g_network_status.recovering);
    return 0U;
}

//验证Mailbox本身，不经NetworkService执行测试载荷中的START/RESTART。
//该用例不把模拟的终结快照当作生产网络启动证据。
static uint32_t M1_MailboxReservation(void)
{
    AppV3ServiceMailbox_t *mailbox = fixture_loops[RUNTIME_TARGET_NETWORK]->context;
    AppV3Queue_t endpoint = fixture_loops[RUNTIME_TARGET_NETWORK]->queue;
    NetworkServiceConfig_t original = M1_Config(NETWORK_SERVICE_MODE_HTTP, ETH_ADDRESS_STATIC);
    NetworkServiceConfig_t config = original;
    AppV3MailboxNetworkCommand_t received, sentinel;
    AppV3ServiceCommand_t command;
    AppV3ServiceEvent_t event;
    AppV3HardwareReport_t report = {.state = APP_V3_HW_ACTIVE, .flags = 7U};
    uint32_t i, consumed;
    M1_CHECK(sizeof(config) == 16U && sizeof(received) == 32U);
    for (i = 1U; i <= 4U; ++i)
        M1_CHECK(UsbService_Request(i, USB_SERVICE_QUERY, 0U) == SYS_OK);
    M1_CHECK(Test_ServiceStep(RUNTIME_TARGET_USB) == SYS_OK);
    owner = RUNTIME_TARGET_IPC;
    M1_CHECK(AppV3Mailbox_RequestNetwork(&endpoint, 1U, NETWORK_SERVICE_START, 0U,
        (const uint8_t *)&config) == SYS_OK);
    config.service_mode = NETWORK_SERVICE_MODE_ECHO;
    owner = RUNTIME_TARGET_CONTROL;
    for (i = 1U; i <= 3U; ++i)
        M1_CHECK(AppV3Mailbox_RequestNetwork(&endpoint, i, NETWORK_SERVICE_QUERY, 0U, NULL) == SYS_OK);
    owner = RUNTIME_TARGET_CAMERA;
    M1_CHECK(AppV3Mailbox_RequestNetwork(&endpoint, 2U, NETWORK_SERVICE_RESTART, 0U,
        (const uint8_t *)&config) == SYS_ERR_BUSY);
    owner = RUNTIME_TARGET_NETWORK;
    M1_CHECK(AppV3Mailbox_ReceiveNetwork(mailbox, &received) == SYS_OK);
    M1_CHECK(received.requester == RUNTIME_TARGET_IPC && received.command_id == 1U &&
        memcmp(received.payload, &original, sizeof(original)) == 0);
    command = (AppV3ServiceCommand_t){received.command_id, received.operation,
        received.argument, (RuntimeEventTarget_t)received.requester};
    M1_CHECK(AppV3Mailbox_CompleteHardware(mailbox, &command, SYS_OK, &report) == SYS_ERR_BUSY);
    sentinel = received;
    M1_CHECK(AppV3Mailbox_ReceiveNetwork(mailbox, &received) == SYS_ERR_BUSY &&
        memcmp(&received, &sentinel, sizeof(received)) == 0);
    owner = RUNTIME_TARGET_IPC;
    M1_CHECK(AppV3Business_TakeResult(RUNTIME_TARGET_NETWORK, 1U, &event) == SYS_ERR_BUSY);
    M1_CHECK(AppV3Mailbox_RequestNetwork(&endpoint, 2U, NETWORK_SERVICE_RESTART, 0U,
        (const uint8_t *)&config) == SYS_ERR_BUSY);
    owner = RUNTIME_TARGET_CAMERA;
    M1_CHECK(AppV3Mailbox_RequestNetwork(&endpoint, 2U, NETWORK_SERVICE_RESTART, 0U,
        (const uint8_t *)&config) == SYS_OK);
    owner = RUNTIME_TARGET_CONTROL;
    M1_CHECK(AppV3Business_Drain(&consumed) == SYS_OK && consumed == 4U);
    owner = RUNTIME_TARGET_NETWORK;
    M1_CHECK(AppV3Mailbox_Flush(mailbox) == SYS_OK);
    owner = RUNTIME_TARGET_CONTROL;
    M1_CHECK(AppV3Business_Drain(&consumed) == SYS_OK && consumed == 1U);
    owner = RUNTIME_TARGET_IPC;
    M1_CHECK(AppV3Business_TakeResult(RUNTIME_TARGET_NETWORK, 1U, &event) == SYS_OK &&
        event.requester == RUNTIME_TARGET_IPC && event.command_id == 1U &&
        event.hardware.state == APP_V3_HW_ACTIVE && event.result == SYS_OK);
    M1_CHECK(AppV3Business_TakeResult(RUNTIME_TARGET_NETWORK, 1U, &event) == SYS_ERR_NOT_FOUND);
    for (i = 1U; i <= 4U; ++i)
    {
        owner = RUNTIME_TARGET_NETWORK;
        M1_CHECK(AppV3Mailbox_ReceiveNetwork(mailbox, &received) == SYS_OK);
        M1_CHECK(received.requester == (i == 4U ? RUNTIME_TARGET_CAMERA : RUNTIME_TARGET_CONTROL));
        command = (AppV3ServiceCommand_t){received.command_id, received.operation,
            received.argument, (RuntimeEventTarget_t)received.requester};
        M1_CHECK(AppV3Mailbox_CompleteHardware(mailbox, &command, SYS_OK, &report) == SYS_OK);
        owner = RUNTIME_TARGET_CONTROL;
        M1_CHECK(AppV3Business_Drain(&consumed) == SYS_OK && consumed == 1U);
    }
    owner = RUNTIME_TARGET_CAMERA;
    M1_CHECK(AppV3Business_TakeResult(RUNTIME_TARGET_NETWORK, 2U, &event) == SYS_OK &&
        event.requester == RUNTIME_TARGET_CAMERA && event.command_id == 2U && event.result == SYS_OK);
    M1_CHECK(AppV3Business_TakeResult(RUNTIME_TARGET_NETWORK, 2U, &event) == SYS_ERR_NOT_FOUND);
    owner = RUNTIME_TARGET_CONTROL;
    M1_CHECK(g_network_init_calls == 0U && g_network_start_calls == 0U && netif_list == NULL);
    return 0U;
}

uint32_t M1NetworkSupervisor_TestRun(uint32_t scenario)
{
    const AppV3Context_t *context;
    AppV3SupervisorStatus_t pipeline;
    AppV3SupervisorNetworkStatus_t state, before;
    NetworkServiceConfig_t http = M1_Config(NETWORK_SERVICE_MODE_HTTP, ETH_ADDRESS_STATIC);
    NetworkServiceConfig_t video = M1_Config(NETWORK_SERVICE_MODE_UDP_VIDEO, ETH_ADDRESS_STATIC);
    NetworkServiceConfig_t bad;
    uint32_t i, calls, consumed;
    M1_CHECK(g_m1_abi_sizes[0] == 16U && g_m1_abi_sizes[1] == 32U &&
        g_m1_abi_sizes[2] == 84U && g_m1_abi_sizes[3] == 284U);
    fixture_video.output = VIDEO_OUTPUT_USB_UVC;
    fixture_video.camera = (CameraConfig_t){320U, 240U, CAMERA_PIXEL_FORMAT_JPEG};
    fixture_storage.record_fps = 25U;
    fixture_storage.segment_bytes = 1024U;
    M1_CHECK(App_Init() == SYS_OK);
    context = AppV3_GetContext();
    M1_CHECK(App_MessagesInit() == SYS_OK);
    M1_CHECK(Test_StartBusiness(context) == 0U);
    AppV3Supervisor_Poll();
    if (scenario == 17U)
        return M1_MailboxReservation();
    M1_CHECK(AppV3Supervisor_ReadNetwork(&state) == SYS_OK);
    M1_CHECK(!state.desired_valid && !state.active_valid && !state.pending_valid);
    if (scenario == 0U)
    {
        M1_Pump(40U, 50U);
        M1_CHECK(g_network_init_calls == 0U && g_network_start_calls == 0U && g_network_discover == 0U);
        M1_CHECK(netif_list == NULL && !g_network_status.flags && !g_network_status.udp_pcb.used);
        M1_CHECK(g_hardware.sensor_start_calls == 0U && g_hardware.capture_start_calls == 0U);
        M1_CHECK(AppV3Supervisor_StartNetwork() == SYS_ERR_INVALID_STATE);
        M1_CHECK(AppV3Supervisor_Set(APP_V3_PIPE_NETWORK, 0U) == SYS_ERR_INVALID_STATE);
        return 0U;
    }
    if (scenario == 1U)
    {
        M1_CHECK(sizeof(NetworkServiceConfig_t) == 16U && sizeof(AppV3MailboxNetworkCommand_t) == 32U);
        M1_CHECK(offsetof(NetworkServiceConfig_t, peer_ipv4) == 4U &&
            offsetof(NetworkServiceConfig_t, peer_port) == 8U);
        M1_CHECK(NetworkService_ValidateConfig(NULL) == SYS_ERR_INVALID_ARG);
        M1_CHECK(AppV3Supervisor_ConfigureNetwork(http) == SYS_OK);
        http.address_mode = ETH_ADDRESS_DHCP;
        M1_CHECK(AppV3Supervisor_ReadNetwork(&state) == SYS_OK && state.desired_valid &&
            state.desired_config.address_mode == ETH_ADDRESS_STATIC && !state.active_valid);
        M1_CHECK(!state.desired_running && !state.pending_valid && g_network_start_calls == 0U);
        bad = http; bad.version = 0U;
        M1_CHECK(AppV3Supervisor_ConfigureNetwork(bad) == SYS_ERR_INVALID_ARG);
        bad = http; bad.size = 15U;
        M1_CHECK(AppV3Supervisor_ConfigureNetwork(bad) == SYS_ERR_INVALID_ARG);
        bad = http; bad.reserved[4] = 1U;
        M1_CHECK(AppV3Supervisor_ConfigureNetwork(bad) == SYS_ERR_INVALID_ARG);
        bad = http; bad.address_mode = ETH_ADDRESS_DHCP_FALLBACK;
        M1_CHECK(AppV3Supervisor_ConfigureNetwork(bad) == SYS_ERR_NOT_SUPPORTED);
        bad = M1_Config(NETWORK_SERVICE_MODE_ECHO, ETH_ADDRESS_STATIC);
        M1_CHECK(AppV3Supervisor_ConfigureNetwork(bad) == SYS_ERR_NOT_SUPPORTED);
        M1_CHECK(g_network_init_calls == 0U && g_network_start_calls == 0U);
        return 0U;
    }
    if (scenario == 10U)
    {
        AppV3ServiceEvent_t result;
        for (i = RUNTIME_TARGET_CAMERA; i < RUNTIME_TARGET_COUNT; ++i)
        {
            if (i == RUNTIME_TARGET_CONTROL || i == RUNTIME_TARGET_NETWORK)
                continue;
            owner = (RuntimeEventTarget_t)i;
            M1_CHECK(AppV3Supervisor_ConfigureNetwork(http) == SYS_ERR_INVALID_STATE);
            M1_CHECK(AppV3Supervisor_StartNetwork() == SYS_ERR_INVALID_STATE);
            M1_CHECK(NetworkService_RequestConfig(1U, NETWORK_SERVICE_START, http) == SYS_ERR_INVALID_STATE);
            M1_CHECK(NetworkService_Request(1U, NETWORK_SERVICE_STOP, 0U) == SYS_ERR_INVALID_STATE);
        }
        owner = RUNTIME_TARGET_USB;
        M1_CHECK(AppV3Mailbox_RequestNetwork(&fixture_loops[RUNTIME_TARGET_NETWORK]->queue,
            1U, NETWORK_SERVICE_START, 0x100U, NULL) == SYS_OK);
        owner = RUNTIME_TARGET_CONTROL;
        M1_CHECK(Test_ServiceStep(RUNTIME_TARGET_NETWORK) == SYS_OK);
        M1_CHECK(AppV3Business_Drain(&consumed) == SYS_OK && consumed == 1U);
        owner = RUNTIME_TARGET_USB;
        M1_CHECK(AppV3Business_TakeResult(RUNTIME_TARGET_NETWORK, 1U, &result) == SYS_OK &&
            result.result == SYS_ERR_INVALID_STATE);
        owner = RUNTIME_TARGET_CONTROL;
        M1_CHECK(g_network_start_calls == 0U && g_network_init_calls == 0U && netif_list == NULL);
        return 0U;
    }
    if (scenario == 12U)
    {
        fixture_video.camera.format = CAMERA_PIXEL_FORMAT_YUV422;
        M1_CHECK(AppV3Supervisor_ConfigureNetwork(http) == SYS_ERR_NOT_SUPPORTED);
        M1_CHECK(AppV3Supervisor_ConfigureNetwork(video) == SYS_ERR_NOT_SUPPORTED);
        M1_CHECK(AppV3Supervisor_ReadNetwork(&state) == SYS_OK && !state.desired_valid);
        M1_CHECK(AppV3Supervisor_Set(APP_V3_PIPE_USB, 0U) == SYS_OK);
        g_hardware.usb_configured = g_hardware.uvc_present = true;
        M1_Pump(25U, 50U);
        M1_CHECK(AppV3Supervisor_Read(&pipeline) == SYS_OK &&
            (pipeline.active & APP_V3_PIPE_USB) && !(pipeline.active & APP_V3_PIPE_NETWORK));
        M1_CHECK(g_network_init_calls == 0U && netif_list == NULL);
        return 0U;
    }
    g_network_link = 1U;
    if (scenario == 3U)
    {
        http.address_mode = ETH_ADDRESS_DHCP;
        M1_CHECK(AppV3Supervisor_ConfigureNetwork(http) == SYS_OK);
        M1_CHECK(AppV3Supervisor_StartNetwork() == SYS_OK);
        M1_Pump(20U, 50U);
        M1_CHECK(AppV3Supervisor_ReadNetwork(&state) == SYS_OK && state.instance_owned &&
            !state.active_valid && !state.ready && state.pending_valid);
        M1_CHECK(!g_network_status.address.lease_valid && g_network_status.address.state == ETH_DHCP_SELECTING);
        g_network_dhcp_server = 1U;
        M1_CHECK(M1_Ready(300U));
        M1_CHECK(g_network_status.address.lease_valid && g_network_ack != 0U && g_network_status.flags == 7U);
        return 0U;
    }
    if (scenario == 7U)
    {
        g_network_link = 0U;
        M1_CHECK(AppV3Supervisor_ConfigureNetwork(http) == SYS_OK);
        M1_CHECK(AppV3Supervisor_StartNetwork() == SYS_OK);
        M1_Pump(10U, 50U);
        M1_CHECK(AppV3Supervisor_ReadNetwork(&before) == SYS_OK && before.pending_valid && !before.active_valid);
        M1_CHECK(AppV3Supervisor_StopNetwork() == SYS_OK);
        M1_CHECK(AppV3Supervisor_ReadNetwork(&state) == SYS_OK && !state.desired_running);
        M1_CHECK(M1_Stopped(100U));
        return M1_CheckRetired();
    }
    if (scenario == 8U)
    {
        for (i = 1U; i <= 4U; ++i)
            M1_CHECK(NetworkService_Request(100U + i, NETWORK_SERVICE_QUERY, 0U) == SYS_OK);
        M1_CHECK(AppV3Supervisor_ConfigureNetwork(http) == SYS_OK);
        M1_CHECK(AppV3Supervisor_StartNetwork() == SYS_OK);
        M1_Pump(1U, 50U);
        M1_CHECK(AppV3Supervisor_ReadNetwork(&before) == SYS_OK && !before.active_valid);
        M1_CHECK(M1_Ready(200U));
        M1_CHECK(g_network_start_calls == 1U && g_network_status.flags == 7U);
        return 0U;
    }
    if (scenario == 11U)
    {
        g_network_link = 0U;
        M1_CHECK(AppV3Supervisor_ConfigureNetwork(http) == SYS_OK);
        M1_CHECK(AppV3Supervisor_StartNetwork() == SYS_OK);
        M1_Pump(45U, 1000U);
        M1_CHECK(AppV3Supervisor_ReadNetwork(&state) == SYS_OK && !state.ready && !state.active_valid);
        M1_CHECK(AppV3Supervisor_Read(&pipeline) == SYS_OK && pipeline.first_fault == SYS_ERR_TIMEOUT);
        M1_CHECK(!pipeline.planning && !pipeline.uncertain && !pipeline.active);
        M1_CHECK(g_network_stop_calls == 1U && g_hardware.sensor_stop_calls == 1U);
        return M1_CheckRetired();
    }
    if (scenario == 20U)
    {
        g_hardware.camera_start_result = SYS_ERR_IO;
        M1_CHECK(AppV3Supervisor_ConfigureNetwork(http) == SYS_OK);
        M1_CHECK(AppV3Supervisor_StartNetwork() == SYS_OK);
        M1_CHECK(M1_Stopped(150U));
        M1_CHECK(AppV3Supervisor_Read(&pipeline) == SYS_OK && pipeline.first_fault == SYS_ERR_IO &&
            !pipeline.active && !pipeline.uncertain);
        M1_CHECK(g_network_init_calls == 0U && g_network_start_calls == 0U && netif_list == NULL);
        M1_CHECK(g_hardware.sensor_stop_calls == 1U);
        return 0U;
    }
    if (scenario == 21U)
    {
        M1_CHECK(AppV3Supervisor_ConfigureNetwork(http) == SYS_OK);
        M1_CHECK(AppV3Supervisor_StartNetwork() == SYS_OK);
        AppV3Supervisor_Poll();
        M1_CHECK(AppV3Supervisor_Read(&pipeline) == SYS_OK && pipeline.pending_id != 0U &&
            pipeline.pending_component == APP_V3_PIPE_CAMERA);
        calls = pipeline.pending_id;
        //真实命令已入队，但所属任务尚未调度；超时后仍必须等待原终结。
        for (i = 0U; i < 12U; ++i)
        {
            g_hardware.now_ms += 1000U;
            test_tick += pdMS_TO_TICKS(1000U);
            AppV3Supervisor_Poll();
        }
        M1_CHECK(AppV3Supervisor_Read(&pipeline) == SYS_OK && pipeline.timed_out &&
            pipeline.pending_id == calls && pipeline.first_fault == SYS_ERR_TIMEOUT);
        M1_CHECK(g_hardware.sensor_start_calls == 0U && g_network_start_calls == 0U);
        M1_CHECK(M1_Stopped(150U));
        M1_CHECK(AppV3Supervisor_Read(&pipeline) == SYS_OK && pipeline.first_fault == SYS_ERR_TIMEOUT &&
            !pipeline.active && !pipeline.uncertain && pipeline.pending_id == 0U);
        M1_CHECK(g_hardware.sensor_start_calls == 1U && g_hardware.sensor_stop_calls == 1U &&
            g_network_start_calls == 0U);
        return 0U;
    }
    if (scenario == 22U || scenario == 23U)
    {
        M1_CHECK(AppV3Supervisor_ConfigureNetwork(http) == SYS_OK);
        M1_CHECK(AppV3Supervisor_StartNetwork() == SYS_OK);
        AppV3Supervisor_Poll();
        M1_CHECK(Test_ServiceStep(RUNTIME_TARGET_CAMERA) == SYS_OK);
        Test_PollHardware(RUNTIME_TARGET_CAMERA);
        g_hardware.frame_ready = true;
        Test_PollHardware(RUNTIME_TARGET_CAMERA);
        M1_CHECK(AppV3Business_Drain(&consumed) == SYS_OK && consumed == 1U);
        AppV3Supervisor_Poll();
        M1_CHECK(AppV3Supervisor_ReadNetwork(&state) == SYS_OK && state.pending_valid &&
            state.pending_operation == NETWORK_SERVICE_START && state.pending_id != 0U);
        M1_CHECK(Test_ServiceStep(RUNTIME_TARGET_NETWORK) == SYS_OK);
        Test_PollHardware(RUNTIME_TARGET_NETWORK);
        if (scenario == 22U)
        {
            M1_CHECK(AppV3Business_Drain(&consumed) == SYS_OK && consumed == 1U);
            M1_CHECK(AppV3Supervisor_ReadNetwork(&state) == SYS_OK && state.instance_owned && !state.active_valid);
            Test_NetworkTick(100U);
            test_tick += pdMS_TO_TICKS(100U);
            AppV3Supervisor_Poll();
            M1_CHECK(AppV3Supervisor_ReadNetwork(&state) == SYS_OK &&
                state.pending_operation == NETWORK_SERVICE_QUERY && state.pending_id != 0U);
            M1_CHECK(g_network_status.flags == 7U);
            M1_CHECK(Test_ServiceStep(RUNTIME_TARGET_NETWORK) == SYS_OK);
            Test_PollHardware(RUNTIME_TARGET_NETWORK);
        }
        else
            Test_NetworkTick(100U);
        //模拟正式Control先Drain再Poll；已到截止点的真实终结不能先确认成功。
        g_hardware.now_ms += scenario == 22U ? 30001U : 140001U;
        test_tick += pdMS_TO_TICKS(scenario == 22U ? 30001U : 140001U);
        M1_CHECK(AppV3Business_Drain(&consumed) == SYS_OK && consumed == 1U);
        M1_CHECK(AppV3Supervisor_ReadNetwork(&state) == SYS_OK && !state.active_valid && !state.ready &&
            state.instance_owned);
        M1_CHECK(M1_Stopped(150U));
        M1_CHECK(AppV3Supervisor_Read(&pipeline) == SYS_OK && pipeline.first_fault == SYS_ERR_TIMEOUT &&
            !pipeline.active && !pipeline.uncertain);
        M1_CHECK(g_network_start_calls == 1U && g_network_stop_calls == 1U && g_hardware.sensor_stop_calls == 1U);
        return M1_CheckRetired();
    }
    if (scenario == 4U)
    {
        g_network_dhcp_server = 1U;
        M1_CHECK(M1_Start(video) == 0U);
        video.peer_port = 6000U;
        M1_CHECK(AppV3Supervisor_ReadNetwork(&state) == SYS_OK && state.active_config.peer_port == 5600U);
        M1_CHECK(g_network_status.flags == 0x13U && g_network_status.udp_pcb.used == 1U);
        M1_CHECK(!g_network_status.transport.listening && !g_network_status.http.sessions);
        return 0U;
    }
    if (scenario == 16U)
    {
        M1_CHECK(AppV3Supervisor_ConfigureNetwork(http) == SYS_OK);
        g_hardware.usb_configured = g_hardware.uvc_present = true;
        g_hardware.card_present = true;
        M1_CHECK(AppV3Supervisor_Set(APP_V3_PIPE_USB | APP_V3_PIPE_RECORD | APP_V3_PIPE_NETWORK, 7U) == SYS_OK);
        M1_Pump(40U, 50U);
        M1_CHECK(AppV3Supervisor_Read(&pipeline) == SYS_OK && pipeline.active == 15U && !pipeline.planning);
        M1_CHECK(AppV3Supervisor_StopNetwork() == SYS_OK);
        M1_CHECK(M1_Stopped(100U));
        M1_CHECK(AppV3Supervisor_Read(&pipeline) == SYS_OK && pipeline.active == 7U);
        M1_CHECK(g_hardware.sensor_stop_calls == 0U && g_hardware.unmount_calls == 0U);
        M1_CHECK(AppV3Supervisor_Set(0U, 0U) == SYS_OK);
        M1_Pump(30U, 50U);
        M1_CHECK(AppV3Supervisor_Read(&pipeline) == SYS_OK && !pipeline.active && !pipeline.planning);
        return M1_CheckRetired();
    }
    M1_CHECK(AppV3Supervisor_ConfigureNetwork(http) == SYS_OK);
    M1_CHECK(AppV3Supervisor_StartNetwork() == SYS_OK);
    M1_CHECK(AppV3Supervisor_ReadNetwork(&state) == SYS_OK && !state.active_valid);
    M1_CHECK(g_network_start_calls == 0U);
    if (scenario == 9U)
    {
        //让真实Control结果队列背压，未分发的终结不能提前确认为活动。
        for (i = 1U; i <= 4U; ++i)
            M1_CHECK(UsbService_Request(100U + i, USB_SERVICE_QUERY, 0U) == SYS_OK);
        M1_CHECK(Test_ServiceStep(RUNTIME_TARGET_USB) == SYS_OK);
        AppV3Supervisor_Poll();
        M1_CHECK(Test_ServiceStep(RUNTIME_TARGET_CAMERA) == SYS_OK);
        g_hardware.frame_ready = true;
        Test_PollHardware(RUNTIME_TARGET_CAMERA);
        Test_PollHardware(RUNTIME_TARGET_CAMERA);
        M1_CHECK(((AppV3ServiceMailbox_t *)fixture_loops[RUNTIME_TARGET_CAMERA]->context)->pending_valid);
        M1_CHECK(AppV3Supervisor_ReadNetwork(&state) == SYS_OK && !state.active_valid);
        M1_CHECK(g_network_start_calls == 0U);
        M1_CHECK(AppV3Business_Drain(&consumed) == SYS_OK && consumed == 4U);
    }
    M1_CHECK(M1_Ready(200U));
    M1_CHECK(AppV3Supervisor_ReadNetwork(&before) == SYS_OK && before.ready && before.active_valid);
    M1_CHECK(g_network_status.flags == 7U && g_network_status.udp_pcb.used == 0U);
    if (scenario == 2U || scenario == 9U)
    {
        M1_CHECK(AppV3Supervisor_StopNetwork() == SYS_OK);
        M1_CHECK(M1_Stopped(100U));
        return M1_CheckRetired();
    }
    if (scenario == 5U)
    {
        g_network_dhcp_server = 1U;
        M1_CHECK(AppV3Supervisor_ConfigureNetwork(video) == SYS_OK);
        video.peer_port = 6000U;
        M1_CHECK(AppV3Supervisor_ReadNetwork(&state) == SYS_OK && state.desired_config.peer_port == 5600U &&
            state.active_config.service_mode == NETWORK_SERVICE_MODE_HTTP);
        M1_CHECK(AppV3Supervisor_StartNetwork() == SYS_ERR_INVALID_STATE);
        M1_CHECK(AppV3Supervisor_RestartNetwork() == SYS_OK);
        M1_CHECK(AppV3Supervisor_ConfigureNetwork(http) == SYS_ERR_BUSY);
        M1_CHECK(M1_Ready(250U));
        M1_CHECK(AppV3Supervisor_ReadNetwork(&state) == SYS_OK &&
            state.active_config.peer_port == 5600U && state.active_config.service_mode == NETWORK_SERVICE_MODE_UDP_VIDEO);
        M1_CHECK(g_network_status.flags == 0x13U && g_network_start_calls == 2U && g_network_stop_calls == 1U);
        return 0U;
    }
    if (scenario == 6U)
    {
        calls = g_network_stop_calls;
        bad = video; bad.peer_port = 0U;
        M1_CHECK(AppV3Supervisor_ConfigureNetwork(bad) == SYS_ERR_INVALID_ARG);
        M1_CHECK(AppV3Supervisor_ReadNetwork(&state) == SYS_OK &&
            memcmp(&state.desired_config, &before.desired_config, sizeof(http)) == 0);
        M1_CHECK(g_network_stop_calls == calls && g_network_status.flags == 7U);
        return 0U;
    }
    if (scenario == 13U)
    {
        for (i = 0U; i < 6U; ++i)
        {
            M1_CHECK(AppV3Supervisor_StopNetwork() == SYS_OK);
            M1_CHECK(M1_Stopped(100U));
            M1_CHECK(M1_CheckRetired() == 0U);
            M1_CHECK(AppV3Supervisor_StartNetwork() == SYS_OK);
            M1_CHECK(M1_Ready(200U));
        }
        M1_CHECK(g_network_start_calls == 7U && g_network_stop_calls == 6U);
        return 0U;
    }
    if (scenario == 24U)
    {
        M1_CHECK(AppV3Supervisor_Recover(APP_V3_PIPE_NETWORK) == SYS_OK);
        M1_CHECK(M1_Stopped(150U));
        M1_CHECK(AppV3Supervisor_ReadNetwork(&state) == SYS_OK && !state.desired_running);
        M1_Pump(30U, 50U);
        M1_CHECK(g_network_start_calls == 1U && !g_network_status.recovering);
        return M1_CheckRetired();
    }
    if (scenario == 25U)
    {
        g_network_dhcp_server = 1U;
        M1_CHECK(AppV3Supervisor_ConfigureNetwork(video) == SYS_OK);
        M1_CHECK(AppV3Supervisor_RestartNetwork() == SYS_OK);
        AppV3Supervisor_Poll();
        M1_CHECK(AppV3Supervisor_ReadNetwork(&state) == SYS_OK &&
            state.pending_operation == NETWORK_SERVICE_RESTART && state.pending_id != 0U);
        M1_CHECK(Test_ServiceStep(RUNTIME_TARGET_NETWORK) == SYS_OK);
        for (i = 0U; i < 10U; ++i)
            Test_NetworkTick(50U);
        M1_CHECK(g_network_start_calls == 2U && g_network_status.flags == 0x13U);
        g_hardware.now_ms += 140001U;
        test_tick += pdMS_TO_TICKS(140001U);
        M1_CHECK(AppV3Business_Drain(&consumed) == SYS_OK && consumed == 1U);
        M1_CHECK(AppV3Supervisor_ReadNetwork(&state) == SYS_OK && !state.active_valid && !state.ready &&
            state.instance_owned);
        M1_CHECK(M1_Stopped(150U));
        M1_CHECK(AppV3Supervisor_Read(&pipeline) == SYS_OK && pipeline.first_fault == SYS_ERR_TIMEOUT &&
            !pipeline.active && !pipeline.uncertain);
        M1_CHECK(g_network_start_calls == 2U && g_network_stop_calls == 2U && g_hardware.sensor_stop_calls == 1U);
        return M1_CheckRetired();
    }
    if (scenario == 19U)
    {
        g_network_fault_result = ETH_MDIO;
        g_network_fault_samples = 3U;
        for (i = 0U; i < 3U; ++i)
            Test_NetworkTick(10U);
        M1_Pump(30U, 50U);
        M1_CHECK(g_network_status.recovery_successes == 1U && g_network_status.flags == 7U);
        g_network_fault_samples = 3U;
        for (i = 0U; i < 3U; ++i)
            Test_NetworkTick(10U);
        M1_CHECK(!g_network_status.recovering && g_network_status.lifecycle == APP_V3_HW_FAULT);
        M1_CHECK(g_hardware.sensor_stop_calls == 0U);
        M1_CHECK(M1_Stopped(150U));
        M1_CHECK(AppV3Supervisor_Read(&pipeline) == SYS_OK && !pipeline.active && !pipeline.uncertain &&
            pipeline.first_fault != SYS_OK && !pipeline.planning);
        M1_CHECK(AppV3Supervisor_ReadNetwork(&state) == SYS_OK && !state.instance_owned && !state.desired_running);
        M1_CHECK(g_network_start_calls == 2U && g_hardware.sensor_stop_calls == 1U);
        return M1_CheckRetired();
    }
    if (scenario == 18U)
    {
        M1_CHECK(AppV3Supervisor_ConfigureNetwork(video) == SYS_OK);
        g_network_fault_result = ETH_MDIO;
        g_network_fault_samples = 3U;
        for (i = 0U; i < 3U; ++i)
            Test_NetworkTick(10U);
        M1_CHECK(g_network_status.recovering && (g_network_status.flags & NETWORK_SERVICE_RECOVERING));
        M1_Pump(2U, 50U);
        M1_CHECK(AppV3Supervisor_ReadNetwork(&state) == SYS_OK && state.recovering && !state.ready);
        M1_Pump(30U, 50U);
        M1_CHECK(AppV3Supervisor_ReadNetwork(&state) == SYS_OK && state.active_valid && state.ready && !state.recovering);
        M1_CHECK(state.active_config.service_mode == NETWORK_SERVICE_MODE_HTTP &&
            state.desired_config.service_mode == NETWORK_SERVICE_MODE_UDP_VIDEO && state.active_revision == before.active_revision);
        M1_CHECK(g_network_status.recovery_successes == 1U && g_network_status.first_fault != SYS_OK &&
            g_network_status.flags == 7U && g_network_status.udp_pcb.used == 0U && g_network_start_calls == 2U);
        M1_CHECK(AppV3Supervisor_StopNetwork() == SYS_OK);
        M1_CHECK(M1_Stopped(100U));
        M1_CHECK(!(g_network_status.flags & NETWORK_SERVICE_RECOVERING));
        return M1_CheckRetired();
    }
    if (scenario == 14U)
    {
        M1_CHECK(AppV3Supervisor_ConfigureNetwork(video) == SYS_OK);
        g_network_fault_result = ETH_MDIO;
        g_network_fault_samples = 3U;
        for (i = 0U; i < 3U; ++i)
            Test_NetworkTick(10U);
        M1_CHECK(g_network_status.recovering && g_network_status.lifecycle == APP_V3_HW_FAULT);
        M1_CHECK(AppV3Supervisor_StopNetwork() == SYS_OK);
        M1_CHECK(M1_Stopped(100U));
        M1_Pump(30U, 50U);
        M1_CHECK(!g_network_status.recovering && g_network_start_calls == 1U &&
            g_network_status.recovery_attempts == 0U);
        return M1_CheckRetired();
    }
    if (scenario == 15U)
    {
        AppMessage_t late = {.type = APP_MESSAGE_ACK, .source = RUNTIME_TARGET_NETWORK,
            .command_id = 1U, .stream_epoch = 100U, .timestamp_ms = RUNTIME_TARGET_CONTROL,
            .frame_id = APP_V3_HW_ACTIVE, .frame = {.size_bytes = APP_V3_HARDWARE_RESULT_TAG, .width = 0x13U}};
        owner = RUNTIME_TARGET_NETWORK;
        M1_CHECK(App_MessagesSend(APP_CHANNEL_CONTROL, &late) == SYS_OK);
        owner = RUNTIME_TARGET_CONTROL;
        M1_CHECK(AppV3Business_Drain(&consumed) == SYS_OK && consumed == 1U);
        M1_CHECK(AppV3Supervisor_ReadNetwork(&state) == SYS_OK && state.active_valid &&
            memcmp(&state.active_config, &before.active_config, sizeof(http)) == 0 && !state.pending_valid);
        M1_CHECK(g_network_start_calls == 1U && g_network_stop_calls == 0U);
        return 0U;
    }
    g_failure = __LINE__;
    return g_failure;
}
