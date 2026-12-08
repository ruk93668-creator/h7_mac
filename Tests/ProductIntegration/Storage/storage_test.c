#include "storage_service.h"
#include "product_storage.h"
#include "service_tasks.h"
#include "storage_fs.h"
#include "sd_block.h"
#include <string.h>

//独立夹具只提供物理卡、文件I/O和消息事实；真实Service与AVI实现参与执行。
volatile uint32_t g_failure, g_assertions;
static bool s_owner = true, s_card = true, s_claimed, s_writable, s_open;
static bool s_short_write, s_collision;
static uint32_t s_now, s_primask, s_exception;
static uint32_t s_detect_calls, s_block_calls, s_diag_calls, s_mount_calls, s_space_calls;
static uint32_t s_open_calls, s_write_calls, s_close_calls, s_unmount_calls, s_partition;
static uint32_t s_position, s_length, s_request_id;
static uint64_t s_total = 16ULL * 1024U * 1024U, s_free = 1024U * 1024U + 512U;
static uint8_t s_file[8192];
static const uint8_t s_jpeg[] = {0xFFU, 0xD8U, 0x55U, 0xAAU, 0xFFU, 0xD9U};
static char s_path[16];
static SysResult_t s_detect_result = SYS_OK, s_block_result = SYS_OK, s_diag_result = SYS_OK;
static SysResult_t s_terminal;
static StorageFsDiagnostics_t s_fs = {.state = 1U};
static AppV3QueueReadable_t s_readable;
static AppV3ServiceCommand_t s_command;
static bool s_command_valid, s_incoming_valid;
static AppMessage_t s_incoming;

#define CHECK(condition) do { ++g_assertions; if (!(condition)) { g_failure = __LINE__; return __LINE__; } } while (0)

uint32_t Platform_TimeGetMs(void) { return s_now; }
uint32_t Platform_SyncGetException(void) { return s_exception; }
uint32_t Platform_SyncGetPrimask(void) { return s_primask; }
void Platform_SyncDisableIrq(void) { s_primask = 1U; }
void Platform_SyncRestoreIrq(uint32_t saved) { s_primask = saved; }
void Platform_SyncMemoryBarrier(void) { }
bool App_MessagesIsOwner(RuntimeEventTarget_t target) { return s_owner && target == RUNTIME_TARGET_STORAGE; }
void AppV3_ServiceRun(void *argument, AppV3ServiceMailbox_t *mailbox, uint32_t (*advance)(void))
{ (void)argument; (void)mailbox; (void)advance; }
bool App_MessagesReceive(AppChannel_t channel, AppMessage_t *message)
{
    if (channel != APP_CHANNEL_CAMERA_TO_STORAGE || !s_incoming_valid) return false;
    *message = s_incoming; s_incoming_valid = false; return true;
}
SysResult_t App_MessagesSend(AppChannel_t channel, const AppMessage_t *message)
{
    if (channel != APP_CHANNEL_STORAGE_TO_CAMERA) return SYS_ERR_INVALID_ARG;
    if (message->type == APP_MESSAGE_FRAME_REQUEST) s_request_id = message->command_id;
    if (message->type == APP_MESSAGE_FRAME_RETURN)
    {
        s_incoming = (AppMessage_t){.source = RUNTIME_TARGET_CAMERA, .type = APP_MESSAGE_RETURN_ACK,
            .command_id = message->command_id, .stream_epoch = message->stream_epoch,
            .lease_id = message->lease_id, .result = SYS_OK};
        s_incoming_valid = true;
    }
    else if (message->type == APP_MESSAGE_FRAME_CANCEL_REQUEST)
    {
        s_incoming = (AppMessage_t){.source = RUNTIME_TARGET_CAMERA, .type = APP_MESSAGE_FRAME_OFFER,
            .command_id = message->command_id, .result = SYS_ERR_INVALID_STATE};
        s_incoming_valid = true;
    }
    return SYS_OK;
}
SysResult_t AppV3Mailbox_Init(AppV3ServiceMailbox_t *mailbox, RuntimeEventTarget_t owner,
    AppV3QueueReadable_t readable, AppV3Queue_t *endpoint)
{
    mailbox->owner = owner; mailbox->queue = (AppV3Queue_t){.index = 1U, .generation = 1U};
    *endpoint = mailbox->queue; s_readable = readable; return SYS_OK;
}
void AppV3Mailbox_Discard(AppV3ServiceMailbox_t *mailbox, AppV3Queue_t *endpoint)
{ (void)mailbox; *endpoint = (AppV3Queue_t){0}; }
SysResult_t AppV3Mailbox_Request(RuntimeEventTarget_t owner, const AppV3Queue_t *endpoint,
    uint32_t command_id, uint32_t operation, uint32_t argument)
{
    (void)owner; (void)endpoint;
    if (s_command_valid) return SYS_ERR_BUSY;
    s_command = (AppV3ServiceCommand_t){command_id, operation, argument, RUNTIME_TARGET_CONTROL};
    s_command_valid = true; return SYS_OK;
}
SysResult_t AppV3Mailbox_Receive(AppV3ServiceMailbox_t *mailbox, AppV3ServiceCommand_t *command)
{ (void)mailbox; if (!s_command_valid) return SYS_ERR_BUSY; *command = s_command; s_command_valid = false; return SYS_OK; }
SysResult_t AppV3Mailbox_CompleteHardware(AppV3ServiceMailbox_t *mailbox,
    const AppV3ServiceCommand_t *command, SysResult_t result, const AppV3HardwareReport_t *report)
{ (void)mailbox; (void)command; (void)report; s_terminal = result; return SYS_OK; }
SysResult_t AppV3Mailbox_Complete(AppV3ServiceMailbox_t *mailbox,
    const AppV3ServiceCommand_t *command, SysResult_t result, bool running, uint32_t parameter)
{ (void)mailbox; (void)command; (void)running; (void)parameter; s_terminal = result; return SYS_OK; }
SysResult_t BSP_SDMMC_ReadDetect(uint32_t *raw, bool *present)
{ ++s_detect_calls; if (s_detect_result != SYS_OK) return s_detect_result; *raw = s_card ? 1U : 0U; *present = s_card; return SYS_OK; }
bool SD_Block_IsOwner(SdBlockClient_t client) { return client == SD_BLOCK_CLIENT_FATFS && s_claimed; }
SysResult_t SD_Block_GetStatus(SdBlockStatus_t *status)
{ ++s_block_calls; if (s_block_result != SYS_OK) return s_block_result; *status = (SdBlockStatus_t){s_card, true, false, false}; return SYS_OK; }
SysResult_t StorageFS_Mount(bool writable, uint8_t partition)
{ ++s_mount_calls; s_partition = partition; s_claimed = true; s_writable = writable; s_fs.state = 2U; s_fs.writable = writable; return SYS_OK; }
SysResult_t StorageFS_GetDiagnostics(StorageFsDiagnostics_t *facts)
{ ++s_diag_calls; if (s_diag_result != SYS_OK) return s_diag_result; *facts = s_fs; return SYS_OK; }
SysResult_t StorageFS_GetSpace(uint64_t *total, uint64_t *available)
{ ++s_space_calls; *total = s_total; *available = s_free; return SYS_OK; }
//本夹具的录像回归不枚举目录，浏览交互由OLED夹具测试。
SysResult_t StorageFS_ReadEntry(uint32_t index, char name[16], uint32_t *bytes, uint32_t *more)
{
    (void)index;
    (void)name;
    (void)bytes;
    (void)more;
    return SYS_ERR_NOT_SUPPORTED;
}

SysResult_t StorageFS_Unmount(void)
{ ++s_unmount_calls; if (s_open) return SYS_ERR_BUSY; s_fs.state = 1U; s_claimed = false; s_writable = false; return SYS_OK; }
SysResult_t StorageFS_Recover(void)
{ s_fs.state = 1U; s_claimed = false; s_writable = false; s_open = false; s_fs.open_files = 0U; return SYS_OK; }
SysResult_t StorageFS_Open(const char *path, uint32_t mode, StorageFile_t *file)
{
    ++s_open_calls;
    if (!s_writable || mode != (STORAGE_FS_OPEN_WRITE | STORAGE_FS_OPEN_CREATE_NEW)) return SYS_ERR_INVALID_STATE;
    if (s_collision) return SYS_ERR_ALREADY_EXISTS;
    strcpy(s_path, path); s_open = true; s_fs.open_files = 1U; s_position = 0U; s_length = 0U;
    *file = 1U; return SYS_OK;
}
SysResult_t StorageFS_GetSize(StorageFile_t file, uint32_t *size)
{ if (!s_open || file != 1U) return SYS_ERR_INVALID_STATE; *size = s_length; return SYS_OK; }
SysResult_t StorageFS_Write(StorageFile_t file, const void *data, uint32_t bytes, uint32_t *done)
{
    ++s_write_calls;
    if (!s_open || file != 1U || bytes > sizeof(s_file) - s_position) return SYS_ERR_IO;
    *done = s_short_write && bytes != 0U ? bytes - 1U : bytes;
    memcpy(s_file + s_position, data, *done); s_position += *done;
    if (s_length < s_position) s_length = s_position;
    return SYS_OK;
}
SysResult_t StorageFS_Seek(StorageFile_t file, uint32_t offset)
{ if (!s_open || file != 1U || offset > s_length) return SYS_ERR_INVALID_ARG; s_position = offset; return SYS_OK; }
SysResult_t StorageFS_Sync(StorageFile_t file) { return s_open && file == 1U ? SYS_OK : SYS_ERR_INVALID_STATE; }
SysResult_t StorageFS_Close(StorageFile_t file)
{ if (!s_open || file != 1U) return SYS_ERR_INVALID_STATE; ++s_close_calls; s_open = false; s_fs.open_files = 0U; return SYS_OK; }

//通过公开Request及真实登记回调提交命令，不篡改生产私有状态。
static void Issue(uint32_t operation, uint32_t argument)
{
    (void)StorageService_Request(1U, (StorageServiceOperation_t)operation, argument);
    (void)s_readable((AppV3Queue_t){.index = 1U, .generation = 1U}, NULL);
    (void)AppV3_StorageAdvance();
}
static void Deliver(const VideoConfig_t *video)
{
    (void)AppV3_StorageAdvance();
    s_incoming = (AppMessage_t){.type = APP_MESSAGE_FRAME_OFFER, .source = RUNTIME_TARGET_CAMERA,
        .command_id = s_request_id, .stream_epoch = 1U, .lease_id = 1U, .result = SYS_OK,
        .timestamp_ms = s_now, .frame = {.width = video->camera.width, .height = video->camera.height,
            .format = CAMERA_PIXEL_FORMAT_JPEG, .data = s_jpeg, .size_bytes = sizeof(s_jpeg)}};
    s_incoming_valid = true;
    (void)AppV3_StorageAdvance();
}
static void Stop(void)
{
    uint32_t count;
    Issue(STORAGE_SERVICE_RECORD_STOP, 0U);
    for (count = 0U; count < 8U; ++count) (void)AppV3_StorageAdvance();
}

uint32_t StorageProduct_Test(uint32_t scenario)
{
    VideoConfig_t video = *VideoConfig_GetDefault();
    AppStorageConfig_t storage = *VideoConfig_GetStorage();
    AppV3Context_t context = {.video = &video, .storage = &storage};
    IpcProductStorageStatus_t status = {0}, before;
    IpcProductCommand_t command;
    OledUiStatus_t display;
    uint32_t detects, blocks, spaces, diagnostics;

    if (scenario >= 23U && scenario <= 29U)
    {
        status.service.valid_flags = IPC_PRODUCT_CONNECTED | IPC_PRODUCT_SESSION_READY | IPC_PRODUCT_STREAMING;
        status.service.flags = status.service.valid_flags;
        status.capacity_valid = 1U; status.available_kib = 12345U;
        status.file_valid = 1U; status.file_number = 0x1234ABCDU; status.written_frames = 23U;
        switch (scenario)
        {
            case 23U:
                CHECK(ProductStorage_BuildStatus(&status, false, &display));
                CHECK(strcmp(display.lines[0], "STORAGE STALE") == 0 && display.lines[1][0] == 0); break;
            case 24U:
                CHECK(ProductStorage_BuildStatus(&status, true, &display));
                CHECK(strcmp(display.lines[0], "CARD PRESENT") == 0);
                CHECK(strcmp(display.lines[1], "VOL MOUNTED") == 0);
                CHECK(strcmp(display.lines[2], "FREE 12345 KiB") == 0); break;
            case 25U:
                status.service.valid_flags = 0U; status.capacity_valid = 0U;
                CHECK(ProductStorage_BuildStatus(&status, true, &display));
                CHECK(strcmp(display.lines[0], "CARD N/A") == 0);
                CHECK(strcmp(display.lines[1], "VOL N/A") == 0);
                CHECK(strcmp(display.lines[2], "FREE N/A") == 0); break;
            case 26U:
                CHECK(ProductStorage_BuildRecording(&status, true, &display));
                CHECK(strcmp(display.lines[0], "RECORD RUN") == 0);
                CHECK(strcmp(display.lines[1], "FILE 1234ABCD.AVI") == 0);
                CHECK(strcmp(display.lines[2], "FRAMES 23") == 0); break;
            case 27U:
                CHECK(ProductStorage_SetMountedIntent(1U, &command) == SYS_OK);
                CHECK(command.target == IPC_PRODUCT_STORAGE && command.operation == IPC_PRODUCT_SET_ENABLED);
                CHECK(command.argument_words == 1U && command.arguments[0] == 1U && command.arguments[1] == 0U);
                CHECK(command.request_id == 0U && command.client_session == 0U && command.server_generation == 0U);
                CHECK(ProductStorage_SetMountedIntent(0U, &command) == SYS_OK && command.arguments[0] == 0U);
                command.request_id = 9U;
                CHECK(ProductStorage_SetMountedIntent(2U, &command) == SYS_ERR_INVALID_ARG && command.request_id == 9U); break;
            case 28U:
                CHECK(ProductStorage_SetRecordingIntent(1U, 42U, &command) == SYS_OK);
                CHECK(command.operation == IPC_PRODUCT_SET_RECORDING && command.argument_words == 2U);
                CHECK(command.target == IPC_PRODUCT_STORAGE && command.arguments[0] == 1U && command.arguments[1] == 42U);
                CHECK(command.arguments[2] == 0U && command.request_id == 0U);
                CHECK(ProductStorage_SetRecordingIntent(0U, 0U, &command) == SYS_OK && command.arguments[0] == 0U);
                command.request_id = 9U;
                CHECK(ProductStorage_SetRecordingIntent(0U, 1U, &command) == SYS_ERR_INVALID_ARG && command.request_id == 9U);
                CHECK(ProductStorage_SetRecordingIntent(1U, 0U, &command) == SYS_OK &&
                    command.operation == IPC_PRODUCT_SET_RECORDING && command.arguments[1] == 0U);
                command.request_id = 9U;
                CHECK(ProductStorage_SetRecordingIntent(2U, 1U, &command) == SYS_ERR_INVALID_ARG && command.request_id == 9U); break;
            default:
                CHECK(ProductStorage_BuildStatus(NULL, true, &display));
                CHECK(strcmp(display.lines[0], "STORAGE NO DATA") == 0);
                CHECK(!ProductStorage_BuildStatus(&status, true, NULL));
                CHECK(!ProductStorage_BuildRecording(&status, true, NULL));
                CHECK(ProductStorage_SetMountedIntent(1U, NULL) == SYS_ERR_INVALID_ARG);
                CHECK(ProductStorage_SetRecordingIntent(1U, 1U, NULL) == SYS_ERR_INVALID_ARG); break;
        }
        return 0U;
    }
    if (scenario == 0U)
    {
        memset(&status, 0xA5, sizeof(status)); before = status;
        CHECK(StorageService_ReadProductStatus(&status) == SYS_ERR_NOT_FOUND);
        CHECK(memcmp(&status, &before, sizeof(status)) == 0);
        CHECK(StorageService_ReadProductStatus(NULL) == SYS_ERR_INVALID_ARG); return 0U;
    }
    if (scenario == 1U)
    {
        s_owner = false;
        CHECK(AppV3_StorageInit(&context) == SYS_ERR_INVALID_STATE);
        CHECK(AppV3_StorageAdvance() == APP_EVENTS_WAIT_FOREVER);
        CHECK(s_detect_calls == 0U && s_mount_calls == 0U); return 0U;
    }
    if (scenario == 19U) video.camera.format = CAMERA_PIXEL_FORMAT_YUV422;
    if (scenario == 34U) storage.partition = 4U;
    CHECK(AppV3_StorageInit(&context) == SYS_OK);
    CHECK(StorageService_ReadProductStatus(&status) == SYS_OK);
    CHECK((status.service.valid_flags & (IPC_PRODUCT_CONNECTED | IPC_PRODUCT_SESSION_READY | IPC_PRODUCT_READY)) == 0U);
    CHECK(!status.capacity_valid && !status.file_valid);
    if (scenario == 2U || scenario == 22U)
    {
        CHECK(s_detect_calls == 0U && s_mount_calls == 0U);
        CHECK(AppV3_StorageAdvance() == APP_EVENTS_WAIT_FOREVER);
        CHECK(s_detect_calls == 0U && s_diag_calls == 0U); return 0U;
    }
    if (scenario == 3U)
    {
        s_owner = false;
        CHECK(AppV3_StorageAdvance() == APP_EVENTS_WAIT_FOREVER);
        CHECK(s_detect_calls == 0U && s_space_calls == 0U); return 0U;
    }
    if (scenario == 30U)
    {
        before = status; s_exception = 1U;
        CHECK(StorageService_ReadProductStatus(&status) == SYS_ERR_INVALID_STATE);
        CHECK(memcmp(&before, &status, sizeof(status)) == 0);
        s_exception = 0U; s_primask = 1U;
        CHECK(StorageService_ReadProductStatus(&status) == SYS_OK && s_primask == 1U); return 0U;
    }
    if (scenario == 8U) s_card = false;
    if (scenario == 9U) s_block_result = SYS_ERR_IO;
    if (scenario == 33U) s_diag_result = SYS_ERR_IO;
    if ((scenario >= 13U && scenario <= 20U) && scenario != 19U)
    {
        Issue(STORAGE_SERVICE_RECORD_START, scenario == 18U ? 0U : 42U);
        if (scenario == 18U)
        {
            //当前主线允许JPEG自动选择文件编号，仍需等首帧再打开文件。
            if (video.camera.format == CAMERA_PIXEL_FORMAT_JPEG)
                CHECK(s_terminal == SYS_OK && s_mount_calls == 1U);
            else
                CHECK(s_terminal == SYS_ERR_NOT_SUPPORTED && s_mount_calls == 0U);
            CHECK(s_open_calls == 0U); return 0U;
        }
        CHECK(s_terminal == SYS_OK && s_mount_calls == 1U && s_writable);
        CHECK(StorageService_ReadProductStatus(&status) == SYS_OK && !status.file_valid);
        CHECK((status.service.flags & IPC_PRODUCT_STREAMING) == 0U && s_open_calls == 0U);
        if (scenario == 13U) return 0U;
        if (scenario == 16U) s_collision = true;
        if (scenario == 17U) s_short_write = true;
        if (scenario == 20U)
        {
            Issue(STORAGE_SERVICE_RECORD_QUERY, 0U);
            CHECK(StorageService_ReadProductStatus(&status) == SYS_OK && status.capacity_valid);
        }
        Deliver(&video);
        CHECK(StorageService_ReadProductStatus(&status) == SYS_OK);
        if (scenario == 16U || scenario == 17U)
        {
            CHECK(!status.file_valid && !status.capacity_valid && status.written_frames == 0U);
            CHECK(status.service.first_fault == (scenario == 16U ? SYS_ERR_ALREADY_EXISTS : SYS_ERR_NO_RESOURCE));
            CHECK(s_open_calls == 1U);
            CHECK(scenario != 16U || s_write_calls == 0U); return 0U;
        }
        CHECK(status.file_valid && status.file_number == 42U && status.written_frames == 1U);
        CHECK((status.service.flags & IPC_PRODUCT_STREAMING) != 0U && !status.capacity_valid);
        CHECK(strcmp(s_path, "0:/0000002A.AVI") == 0);
        CHECK(memcmp(s_file, "RIFF", 4U) == 0 && memcmp(s_file + 224U, "00dc", 4U) == 0);
        CHECK(memcmp(s_file + 232U, s_jpeg, sizeof(s_jpeg)) == 0);
        if (scenario == 15U)
        {
            Stop();
            CHECK(StorageService_ReadProductStatus(&status) == SYS_OK);
            CHECK(!status.file_valid && (status.service.flags & (IPC_PRODUCT_STREAMING | IPC_PRODUCT_SESSION_READY)) == 0U);
            CHECK(s_close_calls == 1U && s_unmount_calls == 1U && s_terminal == SYS_OK);
            CHECK(s_file[48] == 1U && s_file[49] == 0U);
        }
        return 0U;
    }
    if (scenario == 19U)
    {
        Issue(STORAGE_SERVICE_RECORD_START, 42U);
        CHECK(s_terminal == SYS_ERR_NOT_SUPPORTED && s_mount_calls == 0U); return 0U;
    }
    Issue(STORAGE_SERVICE_START, 0U);
    CHECK(StorageService_ReadProductStatus(&status) == SYS_OK);
    if (scenario == 8U || scenario == 9U || scenario == 33U)
    {
        CHECK(s_terminal == (scenario == 8U ? SYS_ERR_NOT_FOUND : SYS_ERR_IO));
        CHECK((status.service.flags & IPC_PRODUCT_FAULT) != 0U);
        CHECK((status.service.flags & IPC_PRODUCT_SESSION_READY) == 0U && !status.capacity_valid);
        CHECK(s_open_calls == 0U && s_write_calls == 0U); return 0U;
    }
    CHECK(s_terminal == SYS_OK && s_mount_calls == 1U && !s_writable);
    CHECK((status.service.flags & (IPC_PRODUCT_CONNECTED | IPC_PRODUCT_SESSION_READY | IPC_PRODUCT_READY)) ==
        (IPC_PRODUCT_CONNECTED | IPC_PRODUCT_SESSION_READY | IPC_PRODUCT_READY));
    CHECK(!status.capacity_valid && s_space_calls == 0U);
    if (scenario == 4U || scenario == 34U)
    {
        CHECK(s_diag_calls == 1U && s_open_calls == 0U && s_write_calls == 0U);
        CHECK(s_partition == storage.partition); return 0U;
    }
    if (scenario == 10U)
    {
        Issue(STORAGE_SERVICE_RECORD_START, 42U);
        CHECK(s_terminal == (video.camera.format == CAMERA_PIXEL_FORMAT_JPEG ? SYS_ERR_ALREADY_EXISTS : SYS_ERR_NOT_SUPPORTED));
        CHECK(s_mount_calls == 1U && !s_writable && s_open_calls == 0U); return 0U;
    }
    if (scenario == 11U)
    {
        Issue(STORAGE_SERVICE_STOP, 0U);
        CHECK(StorageService_ReadProductStatus(&status) == SYS_OK);
        CHECK((status.service.flags & IPC_PRODUCT_SESSION_READY) == 0U && !status.capacity_valid);
        CHECK(s_unmount_calls == 1U && !s_claimed && s_terminal == SYS_OK); return 0U;
    }
    if (scenario == 7U || scenario == 12U || scenario == 35U)
    {
        s_detect_result = SYS_ERR_IO; (void)AppV3_StorageAdvance();
        CHECK(StorageService_ReadProductStatus(&status) == SYS_OK);
        CHECK((status.service.valid_flags & IPC_PRODUCT_CONNECTED) == 0U);
        CHECK((status.service.valid_flags & IPC_PRODUCT_READY) == 0U);
        CHECK((status.service.flags & IPC_PRODUCT_FAULT) != 0U && status.service.first_fault == SYS_ERR_IO);
        CHECK(!status.capacity_valid);
        if (scenario == 12U)
        {
            s_detect_result = SYS_OK; Issue(STORAGE_SERVICE_RECOVER, 0U);
            CHECK(StorageService_ReadProductStatus(&status) == SYS_OK);
            CHECK((status.service.flags & IPC_PRODUCT_FAULT) == 0U && status.service.first_fault == SYS_ERR_IO);
            CHECK(s_unmount_calls == 1U);
        }
        return 0U;
    }
    if (scenario == 31U) s_now = UINT32_MAX - 499U;
    if (scenario == 32U) s_free = s_total = (uint64_t)UINT32_MAX * 512U + 512U;
    Issue(STORAGE_SERVICE_HARDWARE_QUERY, 0U);
    CHECK(StorageService_ReadProductStatus(&status) == SYS_OK);
    if (scenario == 32U)
    {
        CHECK(s_terminal == SYS_ERR_NO_RESOURCE && !status.capacity_valid); return 0U;
    }
    CHECK(status.capacity_valid && status.available_kib == 1024U && s_space_calls == 1U);
    detects = s_detect_calls; blocks = s_block_calls; spaces = s_space_calls; diagnostics = s_diag_calls;
    CHECK(StorageService_ReadProductStatus(&status) == SYS_OK);
    CHECK(s_detect_calls == detects && s_block_calls == blocks && s_space_calls == spaces && s_diag_calls == diagnostics);
    if (scenario == 36U)
    {
        s_now += 1001U;
        (void)AppV3_StorageAdvance();
        CHECK(StorageService_ReadProductStatus(&status) == SYS_OK);
        CHECK((status.service.flags & (IPC_PRODUCT_CONNECTED | IPC_PRODUCT_READY | IPC_PRODUCT_SESSION_READY)) ==
            (IPC_PRODUCT_CONNECTED | IPC_PRODUCT_READY | IPC_PRODUCT_SESSION_READY));
        CHECK(!status.capacity_valid && status.available_kib == 0U && s_space_calls == spaces);
        s_now = 0U;
        (void)AppV3_StorageAdvance();
        CHECK(StorageService_ReadProductStatus(&status) == SYS_OK && !status.capacity_valid);
        CHECK(s_space_calls == spaces);
    }
    if (scenario == 6U)
    {
        s_now += 1001U;
        CHECK(StorageService_ReadProductStatus(&status) == SYS_OK);
        CHECK((status.service.valid_flags & (IPC_PRODUCT_CONNECTED | IPC_PRODUCT_READY | IPC_PRODUCT_SESSION_READY)) == 0U);
        CHECK(!status.capacity_valid && status.available_kib == 0U);
        CHECK(s_detect_calls == detects && s_space_calls == spaces);
    }
    if (scenario == 31U)
    {
        s_now += 500U;
        CHECK(StorageService_ReadProductStatus(&status) == SYS_OK && status.capacity_valid);
        s_now += 501U;
        CHECK(StorageService_ReadProductStatus(&status) == SYS_OK && !status.capacity_valid);
    }
    return 0U;
}
