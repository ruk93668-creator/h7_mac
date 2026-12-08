#include <string.h>
#include <limits.h>
#include "../../../CM7/ApplicationV3/Services/USB/usb_service.c"
#include "../../../CM4/Application/UI/product_usb.h"

volatile uint32_t g_failure;
volatile uint32_t g_assertions;
static bool t_owner;
static uint32_t t_exception;
static uint32_t t_mask;
static uint32_t t_queries;
static uint32_t t_start;
static uint32_t t_stop;
static uint32_t t_now;
static UsbDeviceLinkState_t t_link;
static UsbUvcStreamStatus_t t_stream;
static UsbUvcReaderProof_t t_proof;
static SysResult_t t_stream_result;
static SysResult_t t_proof_result;
static VideoConfig_t t_video;

#define CHECK(condition) do { g_assertions++; if (!(condition)) { g_failure = __LINE__; return __LINE__; } } while (0)

bool App_MessagesIsOwner(RuntimeEventTarget_t target)
{
    return t_owner && t_exception == 0U && target == RUNTIME_TARGET_USB;
}
SysResult_t App_MessagesSend(AppChannel_t channel, const AppMessage_t *message)
{
    (void)channel; (void)message; return SYS_OK;
}
bool App_MessagesReceive(AppChannel_t channel, AppMessage_t *message)
{
    (void)channel; (void)message; return false;
}
SysResult_t AppV3Mailbox_Init(AppV3ServiceMailbox_t *mailbox, RuntimeEventTarget_t owner,
    AppV3QueueReadable_t readable, AppV3Queue_t *endpoint)
{
    (void)owner; (void)readable;
    mailbox->queue.index = 1U; mailbox->queue.generation = 1U; *endpoint = mailbox->queue;
    return SYS_OK;
}
void AppV3Mailbox_Discard(AppV3ServiceMailbox_t *mailbox, AppV3Queue_t *endpoint)
{
    (void)mailbox; memset(endpoint, 0, sizeof(*endpoint));
}
SysResult_t AppV3Mailbox_Request(RuntimeEventTarget_t owner, const AppV3Queue_t *endpoint,
    uint32_t id, uint32_t operation, uint32_t argument)
{
    (void)owner; (void)endpoint; (void)id; (void)operation; (void)argument; return SYS_OK;
}
SysResult_t AppV3Mailbox_Receive(AppV3ServiceMailbox_t *mailbox, AppV3ServiceCommand_t *command)
{
    (void)mailbox; memset(command, 0, sizeof(*command)); return SYS_ERR_BUSY;
}
SysResult_t AppV3Mailbox_Complete(AppV3ServiceMailbox_t *mailbox, const AppV3ServiceCommand_t *command,
    SysResult_t result, bool running, uint32_t parameter)
{
    (void)mailbox; (void)command; (void)running; (void)parameter; return result;
}
SysResult_t AppV3Mailbox_CompleteHardware(AppV3ServiceMailbox_t *mailbox,
    const AppV3ServiceCommand_t *command, SysResult_t result, const AppV3HardwareReport_t *report)
{
    (void)mailbox; (void)command; (void)report; return result;
}
void AppV3_ServiceRun(void *argument, AppV3ServiceMailbox_t *mailbox, uint32_t (*advance)(void))
{
    (void)argument; (void)mailbox; (void)advance;
}
uint32_t Platform_TimeGetMs(void) { return t_now; }
uint32_t Platform_SyncGetException(void) { return t_exception; }
uint32_t Platform_SyncGetPrimask(void) { return t_mask; }
void Platform_SyncDisableIrq(void) { t_mask = 1U; }
void Platform_SyncRestoreIrq(uint32_t value) { t_mask = value; }
void Platform_SyncMemoryBarrier(void) { }
bool USB_Device_ReadLinkState(UsbDeviceLinkState_t *state)
{
    t_queries++; *state = t_link;
    return t_link.started && !t_link.stop_required && t_link.dev_state == USBD_STATE_CONFIGURED;
}
SysResult_t USB_Device_Start(void) { t_start++; t_link.started = true; return SYS_OK; }
SysResult_t USB_Device_Stop(void) { t_stop++; t_link.started = false; return SYS_OK; }
SysResult_t USB_Device_GetLastResult(void) { return t_link.last_result; }
bool USB_Device_IsConfigured(void)
{
    return t_link.started && !t_link.stop_required && t_link.dev_state == USBD_STATE_CONFIGURED;
}
SysResult_t USB_Device_GetEpState(uint8_t ep, UsbDeviceEndpointState_t *state)
{
    (void)ep; memset(state, 0, sizeof(*state)); return SYS_OK;
}
SysResult_t USB_UVC_Configure(const VideoStreamConfig_t *config) { (void)config; return SYS_OK; }
SysResult_t USB_UVC_Register(void) { return SYS_OK; }
void USB_UVC_Process(void) { }
SysResult_t USB_UVC_GetStreamStatus(UsbUvcStreamStatus_t *status)
{
    t_queries++; if (t_stream_result == SYS_OK) *status = t_stream; return t_stream_result;
}
SysResult_t USB_UVC_ReadReaderProof(UsbUvcReaderProof_t *proof)
{
    t_queries++; if (t_proof_result == SYS_OK) *proof = t_proof; return t_proof_result;
}
SysResult_t USB_UVC_SubmitFrame(const uint8_t *frame, uint32_t length)
{
    (void)frame; (void)length; return SYS_ERR_BUSY;
}
SysResult_t USB_UVC_SubmitFrameView(const VideoFrameView_t *view) { (void)view; return SYS_ERR_BUSY; }
SysResult_t USB_UVC_CancelFrame(void) { return SYS_OK; }

static void Test_Reset(void)
{
    memset(&s_usb, 0, sizeof(s_usb)); memset(&s_frame, 0, sizeof(s_frame));
    memset(&s_product_status, 0, sizeof(s_product_status)); s_product_valid = false;
    s_product_result = SYS_ERR_INVALID_STATE; s_uvc_reader_id = 0U;
    memset(&t_link, 0, sizeof(t_link)); memset(&t_stream, 0, sizeof(t_stream));
    memset(&t_proof, 0, sizeof(t_proof)); memset(&t_video, 0, sizeof(t_video));
    t_owner = true; t_exception = 0U; t_mask = 0U; t_queries = 0U;
    t_start = 0U; t_stop = 0U; t_now = 1U;
    t_stream_result = SYS_ERR_INVALID_STATE; t_proof_result = SYS_OK;
    t_video.output = VIDEO_OUTPUT_USB_UVC;
}

uint32_t UsbProduct_TestRun(uint32_t id)
{
    AppV3Context_t context = {0};
    AppV3ServiceCommand_t command = {0};
    IpcProductUsbStatus_t status;
    IpcProductUsbStatus_t previous;
    IpcProductCommand_t intent;
    IpcProductCommand_t untouched;
    ProductUsbView_t view;
    uint32_t count;
    uint32_t i;

    Test_Reset(); g_failure = 0U; g_assertions = 0U;
    memset(&status, 0xA5, sizeof(status)); previous = status;
    if (id == 0U)
    {
        CHECK(UsbService_ReadProductStatus(NULL) == SYS_ERR_INVALID_ARG);
        CHECK(UsbService_ReadProductStatus(&status) == SYS_ERR_INVALID_STATE);
        CHECK(memcmp(&status, &previous, sizeof(status)) == 0); CHECK(t_queries == 0U); return 0U;
    }
    context.video = &t_video;
    CHECK(AppV3_UsbInit(&context) == SYS_OK);
    CHECK(UsbService_ReadProductStatus(&status) == SYS_OK);
    if (id == 1U)
    {
        CHECK((status.service.flags & IPC_PRODUCT_READY) != 0U);
        CHECK((status.service.flags & (IPC_PRODUCT_ENABLED | IPC_PRODUCT_SESSION_READY)) == 0U);
        CHECK((status.service.valid_flags & IPC_PRODUCT_CONNECTED) == 0U);
        CHECK(status.frames_valid == 0U); CHECK(t_start == 0U && t_stop == 0U); return 0U;
    }
    if (id == 2U)
    {
        CHECK(AppV3_UsbAdvance() == APP_EVENTS_WAIT_FOREVER);
        CHECK(s_usb.hardware.state == APP_V3_HW_READY);
        CHECK(UsbService_ReadProductStatus(&status) == SYS_OK);
        CHECK(status.service.result == SYS_OK); CHECK(t_start == 0U && t_stop == 0U); return 0U;
    }
    if (id == 3U)
    {
        previous = status; count = t_queries; t_link.started = true;
        CHECK(UsbService_ReadProductStatus(&status) == SYS_OK);
        CHECK(memcmp(&status, &previous, sizeof(status)) == 0); CHECK(t_queries == count); return 0U;
    }
    s_usb.hardware.state = APP_V3_HW_ACTIVE; t_link.started = true;
    t_link.dev_state = USBD_STATE_CONFIGURED; t_stream_result = SYS_OK;
    t_stream.can_submit = true; t_stream.completed_frames = 99U;
    t_stream.state = USB_UVC_WAIT_FRAME;
    if (id == 4U) t_link.dev_state = USBD_STATE_DEFAULT;
    if (id >= 6U && id <= 10U)
    {
        s_uvc_reader_id = 1U; t_proof.accepted_id = 1U; t_stream.frame_owned = true;
        t_stream.state = id == 7U ? USB_UVC_WAIT_CONFIRM : id >= 8U ? USB_UVC_WAIT_SLOT : USB_UVC_IN_FLIGHT;
        t_stream.frame_offset = id == 8U ? 10U : 0U;
        if (id == 10U) t_proof.accepted_id = 2U;
    }
    if (id == 11U || id == 29U) t_stream_result = SYS_ERR_INVALID_STATE;
    if (id == 12U) t_stream.state = USB_UVC_RECOVERY;
    if (id == 13U)
    {
        s_usb.hardware.state = APP_V3_HW_FAULT; command.command_id = 1U;
        command.operation = USB_SERVICE_RECOVER;
        CHECK(UsbService_HardwareCommand(&command, SYS_OK) == SYS_OK);
    }
    if (id == 14U || id == 15U)
    {
        s_usb.hardware.state = APP_V3_HW_FAULT; s_usb.hardware.first_fault = SYS_ERR_PROTOCOL;
        s_product_result = SYS_ERR_TIMEOUT;
        if (id == 15U) t_stream.result = SYS_ERR_IO;
    }
    if (id == 26U || id == 27U)
    {
        s_uvc_reader_id = 1U; t_proof.accepted_id = 1U; t_stream.frame_owned = true;
        t_stream.state = id == 27U ? USB_UVC_CANCELLING : USB_UVC_IN_FLIGHT;
        if (id == 26U) t_link.dev_state = USBD_STATE_DEFAULT;
    }
    if (id == 28U) t_stream_result = SYS_ERR_IO;
    UsbService_PublishProductStatus();
    CHECK(UsbService_ReadProductStatus(&status) == SYS_OK);
    CHECK((status.service.valid_flags & IPC_PRODUCT_CONNECTED) == 0U);
    if (id == 4U) CHECK((status.service.flags & IPC_PRODUCT_ENABLED) != 0U && (status.service.flags & IPC_PRODUCT_SESSION_READY) == 0U);
    else if (id == 5U) CHECK((status.service.flags & IPC_PRODUCT_STREAMING) == 0U && status.completed_frames == 99U);
    else if (id >= 6U && id <= 8U) CHECK((status.service.flags & IPC_PRODUCT_STREAMING) != 0U);
    else if (id == 9U || id == 26U || id == 27U) CHECK((status.service.flags & IPC_PRODUCT_STREAMING) == 0U);
    else if (id == 10U) CHECK((status.service.valid_flags & IPC_PRODUCT_STREAMING) == 0U);
    else if (id == 11U || id == 29U) CHECK(status.frames_valid == 0U && status.completed_frames == 0U);
    else if (id == 12U || id == 13U) CHECK((status.service.flags & IPC_PRODUCT_RECOVERING) != 0U);
    else if (id == 14U || id == 15U)
    {
        CHECK((status.service.flags & IPC_PRODUCT_FAULT) != 0U);
        CHECK(status.service.first_fault == SYS_ERR_PROTOCOL);
        CHECK(status.service.result == (id == 15U ? SYS_ERR_IO : SYS_ERR_TIMEOUT));
    }
    else if (id == 16U)
    {
        previous = status; t_exception = 1U; count = t_queries;
        CHECK(UsbService_ReadProductStatus(&status) == SYS_ERR_INVALID_STATE);
        CHECK(memcmp(&status, &previous, sizeof(status)) == 0 && t_queries == count);
    }
    else if (id == 17U)
    {
        t_mask = 1U; count = t_queries; CHECK(UsbService_ReadProductStatus(&status) == SYS_OK);
        CHECK(t_mask == 1U && t_queries == count);
    }
    else if (id == 18U)
    {
        previous = status; t_owner = false; t_link.started = false; count = t_queries;
        UsbService_PublishProductStatus(); CHECK(UsbService_ReadProductStatus(&status) == SYS_OK);
        CHECK(memcmp(&status, &previous, sizeof(status)) == 0 && t_queries == count);
    }
    else if (id == 19U)
    {
        AppV3_UsbDiscard(); previous = status;
        CHECK(UsbService_ReadProductStatus(&status) == SYS_ERR_INVALID_STATE);
        CHECK(memcmp(&status, &previous, sizeof(status)) == 0);
    }
    else if (id >= 20U && id <= 22U)
    {
        status.service.result = INT32_MIN; status.service.first_fault = INT32_MIN;
        status.frames_valid = 1U; status.completed_frames = UINT32_MAX;
        CHECK(ProductUsb_Render(&status, id != 21U, true, &view) == SYS_OK);
        for (i = 0U; i < PRODUCT_USB_LINE_COUNT; i++) CHECK(memchr(view.lines[i], 0, PRODUCT_USB_LINE_BYTES) != NULL);
        CHECK(strstr(view.lines[0], "PROCESSING") != NULL);
        if (id == 21U) CHECK(strstr(view.lines[3], "N/A") != NULL && strstr(view.lines[5], "N/A") != NULL);
        else CHECK(strstr(view.lines[1], "LINK N/A") != NULL && strstr(view.lines[3], "4294967295") != NULL);
        if (id == 22U) CHECK(strcmp(view.lines[5], "RC -2147483648 F -2147483648") == 0);
    }
    else if (id == 23U || id == 24U)
    {
        CHECK(ProductUsb_MakeEnabledIntent(id - 23U, &intent) == SYS_OK);
        CHECK(intent.target == IPC_PRODUCT_USB && intent.operation == IPC_PRODUCT_SET_ENABLED);
        CHECK(intent.argument_words == 1U && intent.arguments[0] == id - 23U);
        CHECK(intent.server_generation == 0U && intent.client_session == 0U && intent.request_id == 0U);
        for (i = 1U; i < IPC_PRODUCT_ARGUMENT_WORDS; i++) CHECK(intent.arguments[i] == 0U);
    }
    else if (id == 25U)
    {
        memset(&intent, 0xA5, sizeof(intent)); untouched = intent;
        CHECK(ProductUsb_MakeEnabledIntent(2U, &intent) == SYS_ERR_INVALID_ARG);
        CHECK(memcmp(&intent, &untouched, sizeof(intent)) == 0);
        CHECK(ProductUsb_MakeEnabledIntent(1U, NULL) == SYS_ERR_INVALID_ARG);
        CHECK(ProductUsb_Render(NULL, true, false, &view) == SYS_ERR_INVALID_ARG);
    }
    else if (id == 28U) CHECK((status.service.valid_flags & IPC_PRODUCT_RECOVERING) == 0U);
    else if (id == 30U)
    {
        s_usb.hardware.state = APP_V3_HW_READY; t_link.started = false; t_link.dev_state = USBD_STATE_DEFAULT;
        command.command_id = 1U; command.operation = USB_SERVICE_START;
        CHECK(UsbService_HardwareCommand(&command, SYS_OK) == SYS_OK);
        CHECK(t_start == 0U); CHECK(AppV3_UsbAdvance() == USB_HW_POLL_MS); CHECK(t_start == 1U);
        CHECK(UsbService_ReadProductStatus(&status) == SYS_OK);
        CHECK((status.service.flags & IPC_PRODUCT_ENABLED) != 0U && (status.service.flags & IPC_PRODUCT_SESSION_READY) == 0U);
        t_link.dev_state = USBD_STATE_CONFIGURED; CHECK(AppV3_UsbAdvance() == USB_HW_POLL_MS);
        CHECK(s_usb.hardware.state == APP_V3_HW_ACTIVE); CHECK(UsbService_ReadProductStatus(&status) == SYS_OK);
        CHECK(status.service.result == SYS_OK && (status.service.flags & IPC_PRODUCT_SESSION_READY) != 0U);
    }
    else if (id == 31U)
    {
        s_usb.hardware.state = APP_V3_HW_FAULT; command.command_id = 1U; command.operation = USB_SERVICE_RECOVER;
        CHECK(UsbService_HardwareCommand(&command, SYS_OK) == SYS_OK);
        CHECK(AppV3_UsbAdvance() == USB_HW_POLL_MS); CHECK(s_usb.hardware.state == APP_V3_HW_READY);
        CHECK(UsbService_ReadProductStatus(&status) == SYS_OK);
        CHECK(status.service.result == SYS_OK && (status.service.flags & IPC_PRODUCT_RECOVERING) == 0U);
    }
    return 0U;
}
