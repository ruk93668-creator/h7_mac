#include "camera_service.h"
#include "camera_product_status.h"
#include "product_camera.h"
#include "service_tasks.h"
#include "camera_capture.h"
#include "ov5640_device.h"
#include "platform_sync.h"
#include <string.h>

//本夹具只在独立测试中提供硬件、邮箱和时钟事实，不修改服务私有对象。
volatile uint32_t g_failure;
volatile uint32_t g_assertions;
static bool s_owner = true;
static uint32_t s_now, s_exception, s_primask, s_completed = 1U;
static uint32_t s_stops, s_stop_sequence, s_configures, s_starts;
static SysResult_t s_media_result = SYS_OK, s_stats_result = SYS_OK;
static SysResult_t s_start_result = SYS_OK;
static bool s_running;
static AppV3QueueReadable_t s_readable;
static AppV3ServiceCommand_t s_command;
static bool s_command_valid;
static CameraConfig_t s_config;
static uint8_t s_pixel;
static SysResult_t s_terminal;

#define CHECK(condition) do { ++g_assertions; if (!(condition)) { g_failure = __LINE__; return __LINE__; } } while (0)

uint32_t Platform_TimeGetMs(void) { return s_now; }
uint32_t Platform_SyncGetException(void) { return s_exception; }
uint32_t Platform_SyncGetPrimask(void) { return s_primask; }
void Platform_SyncDisableIrq(void) { s_primask = 1U; }
void Platform_SyncRestoreIrq(uint32_t saved) { s_primask = saved; }
void Platform_SyncMemoryBarrier(void) { }
bool App_MessagesIsOwner(RuntimeEventTarget_t target) { return s_owner && target == RUNTIME_TARGET_CAMERA; }
bool App_MessagesReceive(AppChannel_t channel, AppMessage_t *message) { (void)channel; (void)message; return false; }
SysResult_t App_MessagesSend(AppChannel_t channel, const AppMessage_t *message) { (void)channel; (void)message; return SYS_OK; }
void AppV3_ServiceRun(void *argument, AppV3ServiceMailbox_t *mailbox, uint32_t (*advance)(void))
{ (void)argument; (void)mailbox; (void)advance; }
SysResult_t AppV3Mailbox_Init(AppV3ServiceMailbox_t *mailbox, RuntimeEventTarget_t owner,
    AppV3QueueReadable_t readable, AppV3Queue_t *endpoint)
{
    mailbox->owner = owner;
    mailbox->queue = (AppV3Queue_t){.index = 1U, .generation = 1U};
    *endpoint = mailbox->queue;
    s_readable = readable;
    return SYS_OK;
}
void AppV3Mailbox_Discard(AppV3ServiceMailbox_t *mailbox, AppV3Queue_t *endpoint)
{ (void)mailbox; *endpoint = (AppV3Queue_t){0}; }
SysResult_t AppV3Mailbox_Request(RuntimeEventTarget_t owner, const AppV3Queue_t *endpoint,
    uint32_t command_id, uint32_t operation, uint32_t argument)
{
    (void)owner; (void)endpoint;
    if (s_command_valid) return SYS_ERR_BUSY;
    s_command = (AppV3ServiceCommand_t){command_id, operation, argument, RUNTIME_TARGET_CONTROL};
    s_command_valid = true;
    return SYS_OK;
}
SysResult_t AppV3Mailbox_Receive(AppV3ServiceMailbox_t *mailbox, AppV3ServiceCommand_t *command)
{
    (void)mailbox;
    if (!s_command_valid) return SYS_ERR_BUSY;
    *command = s_command;
    s_command_valid = false;
    return SYS_OK;
}
SysResult_t AppV3Mailbox_CompleteHardware(AppV3ServiceMailbox_t *mailbox,
    const AppV3ServiceCommand_t *command, SysResult_t result, const AppV3HardwareReport_t *report)
{ (void)mailbox; (void)command; (void)report; s_terminal = result; return SYS_OK; }
SysResult_t AppV3Mailbox_Complete(AppV3ServiceMailbox_t *mailbox,
    const AppV3ServiceCommand_t *command, SysResult_t result, bool running, uint32_t parameter)
{ (void)mailbox; (void)command; (void)running; (void)parameter; s_terminal = result; return SYS_OK; }
static SysResult_t Configure(Ov5640Device_t *device, const CameraConfig_t *config)
{ (void)device; s_config = *config; ++s_configures; return SYS_OK; }
static const Ov5640Ops_t s_ops = {.configure = Configure};
static Ov5640Device_t s_sensor = {.base = {.state = DEVICE_STATE_READY}, .ops = &s_ops};
Device_t *Device_Find(const char *name) { return strcmp(name, "ov5640") == 0 ? &s_sensor.base : NULL; }
SysResult_t Device_Start(Device_t *device) { ++s_starts; device->state = DEVICE_STATE_RUNNING; return SYS_OK; }
SysResult_t Device_Stop(Device_t *device) { ++s_stops; device->state = DEVICE_STATE_READY; return SYS_OK; }
SysResult_t CameraCapture_ValidateStreamConfig(const CameraConfig_t *config) { return config != NULL ? SYS_OK : SYS_ERR_INVALID_ARG; }
SysResult_t CameraCapture_Init(const CameraConfig_t *config) { s_config = *config; return SYS_OK; }
SysResult_t CameraCapture_StartStream(void) { s_running = true; return s_start_result; }
void CameraCapture_Process(void) { }
SysResult_t CameraCapture_GetLastResult(void) { return s_media_result; }
SysResult_t CameraCapture_GetStats(CameraCaptureStats_t *stats)
{ if (s_stats_result != SYS_OK) return s_stats_result; *stats = (CameraCaptureStats_t){s_completed, 0U}; return SYS_OK; }
SysResult_t CameraCapture_GetStopFacts(CameraCaptureStopFacts_t *facts)
{ *facts = (CameraCaptureStopFacts_t){s_stop_sequence, SYS_OK, CAMERA_STOP_COMPLETE}; return SYS_OK; }
bool CameraCapture_IsStopped(void) { return !s_running; }
SysResult_t CameraCapture_Stop(void) { s_running = false; ++s_stop_sequence; return SYS_OK; }
bool CameraCapture_StreamGetFrame(CameraFrame_t *frame)
{
    uint32_t bytes = 16U;
    if (s_config.format != CAMERA_PIXEL_FORMAT_JPEG)
        (void)CameraConfig_GetFrameSize(&s_config, &bytes);
    *frame = (CameraFrame_t){.width = s_config.width, .height = s_config.height,
        .format = s_config.format, .data = &s_pixel, .size_bytes = bytes};
    return true;
}
SysResult_t CameraCapture_StreamReleaseFrame(void) { return SYS_OK; }
SysResult_t CameraCapture_StreamAcquire(CameraFrameConsumer_t consumer, CameraFrameLease_t *lease, CameraFrame_t *frame)
{ (void)consumer; (void)lease; (void)frame; return SYS_ERR_BUSY; }
SysResult_t CameraCapture_StreamAcquireJpeg(CameraFrameConsumer_t consumer, CameraMjpegLease_t *lease, CameraFrame_t *frame)
{ (void)consumer; (void)lease; (void)frame; return SYS_ERR_BUSY; }
SysResult_t CameraCapture_StreamReleaseLease(const CameraFrameLease_t *lease) { (void)lease; return SYS_OK; }
SysResult_t CameraCapture_StreamReleaseJpeg(const CameraMjpegLease_t *lease) { (void)lease; return SYS_OK; }

//只通过公开入队接口及登记的邮箱回调驱动真实服务生命周期。
static void Issue(uint32_t operation)
{
    (void)CameraService_Request(1U, (CameraServiceOperation_t)operation, 0U);
    (void)s_readable((AppV3Queue_t){.index = 1U, .generation = 1U}, NULL);
}
static void Start(void)
{
    Issue(CAMERA_SERVICE_START);
    (void)AppV3_CameraAdvance();
    s_now += 10U;
    (void)AppV3_CameraAdvance();
}

//每个用例由新的仿真进程状态启动，不直接访问任何生产static对象。
uint32_t CameraProduct_Test(uint32_t scenario)
{
    const VideoConfig_t *video = VideoConfig_GetDefault();
    AppV3Context_t context = {.video = video};
    IpcProductCameraStatus_t status = {0};
    IpcProductCameraStatus_t before;
    OledUiStatus_t display;
    IpcProductCommand_t intent;
    CameraProductSampler_t sampler = {0};

    if (scenario == 0U)
    {
        memset(&status, 0xA5, sizeof(status)); before = status;
        CHECK(CameraService_ReadProductStatus(&status) == SYS_ERR_NOT_FOUND);
        CHECK(memcmp(&status, &before, sizeof(status)) == 0);
        CHECK(CameraService_ReadProductStatus(NULL) == SYS_ERR_INVALID_ARG);
        return 0U;
    }
    if (scenario >= 16U && scenario <= 25U)
    {
        switch (scenario)
        {
            case 16U:
                CameraProduct_Sample(&sampler, true, 10U, 0U);
                CameraProduct_Sample(&sampler, true, 22U, 500U);
                CHECK(sampler.fps_valid && sampler.fps_milli == 24000U); break;
            case 17U:
                CameraProduct_Sample(&sampler, true, 1U, UINT32_MAX - 249U);
                CameraProduct_Sample(&sampler, true, 11U, 250U);
                CHECK(sampler.fps_valid && sampler.fps_milli == 20000U); break;
            case 18U:
                CameraProduct_Sample(&sampler, true, 10U, 0U);
                CameraProduct_Sample(&sampler, true, 10U, 500U);
                CHECK(sampler.fps_valid && sampler.fps_milli == 0U); break;
            case 19U:
                CameraProduct_Sample(&sampler, true, 10U, 0U);
                CameraProduct_Sample(&sampler, true, 20U, 499U);
                CHECK(!sampler.fps_valid); break;
            case 20U:
                CameraProduct_Sample(&sampler, true, 10U, 0U);
                CameraProduct_Sample(&sampler, true, 20U, 1001U);
                CHECK(!sampler.fps_valid && sampler.completed == 20U); break;
            case 21U:
                CameraProduct_Sample(&sampler, true, 10U, 0U);
                CameraProduct_Sample(&sampler, true, 20U, 500U);
                CameraProduct_Sample(&sampler, false, 20U, 510U);
                CHECK(!sampler.fps_valid && !sampler.baseline_valid); break;
            case 22U:
                CameraProduct_Sample(&sampler, true, 100U, 0U);
                CameraProduct_Sample(&sampler, true, 1U, 500U);
                CHECK(!sampler.fps_valid && sampler.completed == 1U); break;
            case 23U:
                CameraProduct_Sample(&sampler, true, 0U, 0U);
                CameraProduct_Sample(&sampler, true, UINT32_MAX, 500U);
                CHECK(!sampler.fps_valid && sampler.fps_milli == 0U); break;
            case 24U:
                CameraProduct_Sample(&sampler, true, 1U, 100U);
                CameraProduct_Sample(&sampler, true, 2U, 99U);
                CHECK(!sampler.fps_valid && sampler.tick == 99U); break;
            default:
                CameraProduct_Sample(NULL, true, 0U, 0U);
                CHECK(CameraService_ValidateProductProfile(video->camera.width, video->camera.height,
                    video->camera.format, video->output_fps) == SYS_OK);
                CHECK(CameraService_ValidateProductProfile(0U, video->camera.height,
                    video->camera.format, video->output_fps) == SYS_ERR_INVALID_ARG);
                CHECK(CameraService_ValidateProductProfile(video->camera.width + 1U, video->camera.height,
                    video->camera.format, video->output_fps) == SYS_ERR_NOT_SUPPORTED);
                CHECK(CameraService_ValidateProductProfile(video->camera.width, video->camera.height,
                    video->camera.format, video->output_fps + 1U) == SYS_ERR_NOT_SUPPORTED);
                CHECK(CameraService_ValidateProductProfile(video->camera.width, video->camera.height,
                    UINT32_MAX, video->output_fps) == SYS_ERR_NOT_SUPPORTED); break;
        }
        return 0U;
    }
    if (scenario >= 26U && scenario <= 32U)
    {
        status.profile_valid = 1U; status.width = 320U; status.height = 240U;
        status.format = CAMERA_PIXEL_FORMAT_JPEG; status.target_fps = 25U;
        status.service.valid_flags = IPC_PRODUCT_READY | IPC_PRODUCT_STREAMING | IPC_PRODUCT_FAULT;
        status.service.flags = IPC_PRODUCT_READY | IPC_PRODUCT_STREAMING;
        status.fps_valid = 1U; status.fps_milli = 24300U;
        switch (scenario)
        {
            case 26U:
                CHECK(ProductCamera_BuildStatus(&status, true, &display));
                CHECK(strcmp(display.lines[0], "CAPTURE RUN") == 0);
                CHECK(strcmp(display.lines[1], "ACTUAL 24.3 FPS") == 0);
                CHECK(strcmp(display.lines[2], "SENSOR READY") == 0); break;
            case 27U:
                CHECK(ProductCamera_BuildStatus(&status, false, &display));
                CHECK(strcmp(display.lines[0], "CAMERA STALE") == 0);
                CHECK(display.lines[1][0] == 0 && display.lines[2][0] == 0); break;
            case 28U:
                CHECK(ProductCamera_BuildProfile(&status, true, &display));
                CHECK(strcmp(display.lines[0], "320x240") == 0);
                CHECK(strcmp(display.lines[1], "MJPEG") == 0);
                CHECK(strcmp(display.lines[2], "TARGET 25 FPS FIXED") == 0); break;
            case 29U:
                status.service.valid_flags = 0U; status.fps_valid = 0U;
                CHECK(ProductCamera_BuildStatus(&status, true, &display));
                CHECK(strcmp(display.lines[0], "CAPTURE N/A") == 0);
                CHECK(strcmp(display.lines[1], "ACTUAL FPS N/A") == 0); break;
            case 30U:
                status.service.flags |= IPC_PRODUCT_FAULT;
                CHECK(ProductCamera_BuildStatus(&status, true, &display));
                CHECK(strcmp(display.lines[0], "CAMERA FAULT") == 0); break;
            case 31U:
                CHECK(ProductCamera_SetEnabledIntent(1U, &intent) == SYS_OK);
                CHECK(intent.target == IPC_PRODUCT_CAMERA && intent.operation == IPC_PRODUCT_SET_ENABLED);
                CHECK(intent.argument_words == 1U && intent.arguments[0] == 1U);
                CHECK(intent.server_generation == 0U && intent.client_session == 0U && intent.request_id == 0U);
                CHECK(intent.arguments[1] == 0U && intent.arguments[4] == 0U);
                CHECK(ProductCamera_SetEnabledIntent(0U, &intent) == SYS_OK && intent.arguments[0] == 0U);
                intent.request_id = 123U;
                CHECK(ProductCamera_SetEnabledIntent(2U, &intent) == SYS_ERR_INVALID_ARG && intent.request_id == 123U);
                CHECK(ProductCamera_SetEnabledIntent(1U, NULL) == SYS_ERR_INVALID_ARG); break;
            default:
                CHECK(ProductCamera_BuildStatus(NULL, true, &display));
                CHECK(strcmp(display.lines[0], "CAMERA NO DATA") == 0);
                CHECK(!ProductCamera_BuildStatus(&status, true, NULL));
                CHECK(!ProductCamera_BuildProfile(&status, true, NULL));
                status.profile_valid = 0U;
                CHECK(ProductCamera_BuildProfile(&status, true, &display));
                CHECK(strcmp(display.lines[0], "PROFILE N/A") == 0); break;
        }
        return 0U;
    }
    if (scenario == 1U)
    {
        s_owner = false;
        CHECK(AppV3_CameraInit(&context) == SYS_ERR_INVALID_STATE);
        CHECK(AppV3_CameraAdvance() == APP_EVENTS_WAIT_FOREVER);
        return 0U;
    }
    if (scenario == 15U)
    {
        CHECK(AppV3_CameraInit(NULL) == SYS_ERR_INVALID_STATE);
        return 0U;
    }
    CHECK(AppV3_CameraInit(&context) == SYS_OK);
    CHECK(CameraService_ReadProductStatus(&status) == SYS_OK);
    CHECK(status.profile_valid && status.width == video->camera.width && status.height == video->camera.height);
    CHECK(status.target_fps == video->output_fps && status.format == (uint32_t)video->camera.format);
    CHECK((status.service.flags & IPC_PRODUCT_READY) == 0U && !status.fps_valid);
    if (scenario == 34U)
    {
        s_start_result = SYS_ERR_IO;
        Issue(CAMERA_SERVICE_START); (void)AppV3_CameraAdvance();
        CHECK(CameraService_ReadProductStatus(&status) == SYS_OK);
        CHECK(status.service.result == SYS_ERR_IO && status.service.first_fault == SYS_ERR_IO);
        CHECK(!status.fps_valid && (status.service.valid_flags & IPC_PRODUCT_STREAMING) == 0U);
        (void)AppV3_CameraAdvance();
        CHECK(CameraService_ReadProductStatus(&status) == SYS_OK);
        CHECK(status.service.result == SYS_ERR_IO && s_terminal == SYS_ERR_IO);
        CHECK(s_stops == 1U && (status.service.flags & IPC_PRODUCT_ENABLED) == 0U);
        return 0U;
    }
    if (scenario == 33U)
    {
        Issue(CAMERA_SERVICE_START); (void)AppV3_CameraAdvance();
        CHECK(CameraService_ReadProductStatus(&status) == SYS_OK);
        CHECK(!status.fps_valid && (status.service.valid_flags & IPC_PRODUCT_STREAMING) == 0U);
        CHECK((status.service.flags & IPC_PRODUCT_ENABLED) != 0U);
        CHECK(s_configures == 1U && s_starts == 1U);
        before = status;
        CHECK(CameraService_ReadProductStatus(&status) == SYS_OK);
        CHECK(memcmp(&before, &status, sizeof(status)) == 0 && s_configures == 1U && s_starts == 1U);
        CHECK(s_primask == 0U);
        return 0U;
    }
    if (scenario == 2U)
    {
        CHECK(s_configures == 0U && s_starts == 0U);
        return 0U;
    }
    if (scenario == 3U || scenario == 4U)
    {
        before = status;
        s_now = 1001U;
        if (scenario == 4U) { s_owner = false; CHECK(AppV3_CameraAdvance() == APP_EVENTS_WAIT_FOREVER); }
        CHECK(CameraService_ReadProductStatus(&status) == SYS_ERR_TIMEOUT);
        CHECK(memcmp(&status, &before, sizeof(status)) == 0);
        return 0U;
    }
    if (scenario == 13U)
    {
        s_exception = 1U; before = status;
        CHECK(CameraService_ReadProductStatus(&status) == SYS_ERR_INVALID_STATE);
        CHECK(memcmp(&status, &before, sizeof(status)) == 0);
        return 0U;
    }
    if (scenario == 14U)
    {
        s_primask = 1U;
        CHECK(CameraService_ReadProductStatus(&status) == SYS_OK && s_primask == 1U);
        AppV3_CameraDiscard();
        CHECK(CameraService_ReadProductStatus(&status) == SYS_OK && !status.profile_valid);
        CHECK((status.service.flags & IPC_PRODUCT_STREAMING) == 0U);
        return 0U;
    }
    Start();
    CHECK(CameraService_ReadProductStatus(&status) == SYS_OK);
    CHECK(s_configures == 1U && s_starts == 1U && s_terminal == SYS_OK);
    CHECK((status.service.flags & (IPC_PRODUCT_READY | IPC_PRODUCT_ENABLED | IPC_PRODUCT_STREAMING)) ==
        (IPC_PRODUCT_READY | IPC_PRODUCT_ENABLED | IPC_PRODUCT_STREAMING));
    CHECK(!status.fps_valid);
    if (scenario == 6U)
    {
        s_now += 200U; s_completed += 5U; (void)AppV3_CameraAdvance();
        CHECK(CameraService_ReadProductStatus(&status) == SYS_OK && !status.fps_valid);
        return 0U;
    }
    s_now += 500U; s_completed += 12U; (void)AppV3_CameraAdvance();
    CHECK(CameraService_ReadProductStatus(&status) == SYS_OK);
    CHECK(status.fps_valid && status.fps_milli == 24000U);
    if (scenario == 5U) return 0U;
    if (scenario == 7U)
    {
        Issue(CAMERA_SERVICE_STOP); (void)AppV3_CameraAdvance();
        CHECK(CameraService_ReadProductStatus(&status) == SYS_OK);
        CHECK(!status.fps_valid && (status.service.flags & (IPC_PRODUCT_STREAMING | IPC_PRODUCT_ENABLED)) == 0U);
        CHECK(s_stops == 1U && s_terminal == SYS_OK);
    }
    else if (scenario == 8U || scenario == 12U)
    {
        s_media_result = SYS_ERR_IO; (void)AppV3_CameraAdvance();
        CHECK(CameraService_ReadProductStatus(&status) == SYS_OK);
        CHECK((status.service.flags & IPC_PRODUCT_FAULT) != 0U && !status.fps_valid);
        CHECK(status.service.first_fault == SYS_ERR_IO && status.service.result == SYS_ERR_IO);
        if (scenario == 12U)
        {
            Issue(CAMERA_SERVICE_RECOVER); (void)AppV3_CameraAdvance();
            CHECK(CameraService_ReadProductStatus(&status) == SYS_OK);
            CHECK((status.service.flags & IPC_PRODUCT_FAULT) == 0U);
            CHECK(status.service.first_fault == SYS_ERR_IO && s_stops == 1U);
        }
    }
    else if (scenario == 9U)
    {
        s_stats_result = SYS_ERR_BUSY; (void)AppV3_CameraAdvance();
        CHECK(CameraService_ReadProductStatus(&status) == SYS_OK);
        CHECK(!status.fps_valid && (status.service.valid_flags & IPC_PRODUCT_STREAMING) == 0U);
    }
    else if (scenario == 10U)
    {
        s_completed = 0U; (void)AppV3_CameraAdvance();
        CHECK(CameraService_ReadProductStatus(&status) == SYS_OK && !status.fps_valid);
    }
    else if (scenario == 11U)
    {
        Issue(CAMERA_SERVICE_STOP); (void)AppV3_CameraAdvance();
        Start();
        CHECK(CameraService_ReadProductStatus(&status) == SYS_OK && !status.fps_valid);
        CHECK(s_starts == 2U && s_configures == 1U);
    }
    return 0U;
}
