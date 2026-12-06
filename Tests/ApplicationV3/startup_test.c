#include "supervisor.h"
#include "record_board.h"
//使用真实 FreeRTOS Queue/List。测试只模拟调度、身份和设备状态。
#include "app_services.h"
#include "app_events.h"
#include "app_main.h"
#include "app_tasks.h"
#include "app_status.h"
#include "service_tasks.h"
#include "board_smoke.h"
#include "queue.h"
#include "queue_pool.h"
#include "service_record.h"
#include "service_event_loop.h"
#include "service_events.h"
#include "hardware_fixture.h"
#include "../../CM7/ApplicationV3/Services/Camera/camera_service.h"
#include "../../CM7/ApplicationV3/Services/USB/usb_service.h"
#include "../../CM7/ApplicationV3/Services/Storage/storage_service.h"
#include <setjmp.h>
#include "../../CM7/ApplicationV3/Services/Network/network_service.h"
#include "eth_execution.h"
#include "../Ethernet/network_board_acceptance.h"
#include "../../CM7/ApplicationV3/Services/Network/network_frames.h"
extern uint32_t g_network_frame_ready, g_network_frame_releases, g_network_release_fail;
#include "eth_http.h"
#include "eth_udp_tx.h"
#include "lwip/stats.h"
#include "lwip/dhcp.h"
#include "lwip/udp.h"
#include "lwip/timeouts.h"
#include "lwip/priv/tcp_priv.h"
extern uint32_t g_network_stop_fail, g_network_link, g_network_init_calls;

#if APP_V3_VERIFY_PRODUCT
// Keep archived mock scenario names local to this test translation unit.
#define CAMERA_SERVICE_MOCK_START ((CameraServiceOperation_t)1U)
#define CAMERA_SERVICE_QUERY ((CameraServiceOperation_t)4U)
#define CAMERA_SERVICE_MOCK_FAIL ((CameraServiceOperation_t)5U)
#define USB_SERVICE_SET_PARAMETER ((UsbServiceOperation_t)3U)
#define USB_SERVICE_QUERY ((UsbServiceOperation_t)4U)
#define STORAGE_SERVICE_MOCK_START ((StorageServiceOperation_t)1U)
#define STORAGE_SERVICE_MOCK_STOP ((StorageServiceOperation_t)2U)
#define STORAGE_SERVICE_SET_PARAMETER ((StorageServiceOperation_t)3U)
#define STORAGE_SERVICE_QUERY ((StorageServiceOperation_t)4U)
#define STORAGE_SERVICE_MOCK_FAIL ((StorageServiceOperation_t)5U)
#endif


volatile uint32_t g_failure;
volatile uint32_t g_trace_count;
volatile uint32_t g_trace[1][8];
static RuntimeEventTarget_t owner = RUNTIME_TARGET_CONTROL;
static BaseType_t scheduler = taskSCHEDULER_NOT_STARTED;
static uint32_t critical_depth;
static bool notify_fails, event_hint, count_event_hints;
static uint32_t exception, primask;
static uint32_t irq_priority = configLIBRARY_MAX_SYSCALL_INTERRUPT_PRIORITY;
static TickType_t test_tick;
static bool blocking_probe;
static AppV3Queue_t pinned_queue;
static SysResult_t during_wait;
static bool record_probe;
static const AppV3Context_t *record_context;
static SysResult_t record_probe_expected;
static bool reject_next_queue_send;
static uint32_t rejected_queue_sends;

BaseType_t Test_RealQueueSend(QueueHandle_t queue, const void *item, TickType_t timeout,
    BaseType_t position);

//只拦截专项点上的一次提交，其余收发使用真实FreeRTOS队列
BaseType_t xQueueGenericSend(QueueHandle_t queue, const void *item, TickType_t timeout,
    BaseType_t position)
{
    if (reject_next_queue_send)
    {
        reject_next_queue_send = false;
        ++rejected_queue_sends;
        return errQUEUE_FULL;
    }
    return Test_RealQueueSend(queue, item, timeout, position);
}

TaskHandle_t xTaskGetCurrentTaskHandle(void)
{
    return (TaskHandle_t)(uintptr_t)(owner + 1U);
}

#define CHECK(condition) do { if (!(condition)) { g_failure = __LINE__; return __LINE__; } } while (0)

uint32_t Platform_SyncGetException(void)
{
    return exception;
}

uint32_t Platform_SyncGetPrimask(void)
{
    return primask;
}

uint32_t Platform_SyncGetBasepri(void)
{
    return 0U;
}

uint32_t Platform_SyncGetIrqPriority(uint32_t irq_number)
{
    (void)irq_number;
    return irq_priority;
}

TickType_t xTaskGetTickCount(void)
{
    return test_tick;
}

void Platform_SyncDisableIrq(void)
{
    primask = 1U;
}

void Platform_SyncRestoreIrq(uint32_t saved)
{
    primask = saved;
}

void Platform_SyncMemoryBarrier(void)
{
}

void vPortFree(void *pointer)
{
    (void)pointer;
    g_failure = __LINE__;
}

SysResult_t RuntimeEvent_PostFromIsr(RuntimeEventTarget_t target, uint32_t events)
{
    return RuntimeEvent_Post(target, events);
}

bool App_EventsIsOwner(RuntimeEventTarget_t target)
{
    return owner == target;
}

BaseType_t xTaskGetSchedulerState(void)
{
    return scheduler;
}

SysResult_t RuntimeEvent_Post(RuntimeEventTarget_t target, uint32_t events)
{
    (void)target;
    if (count_event_hints && !notify_fails && (events & RUNTIME_EVENT_WAKE) != 0U)
        event_hint = true;
    return notify_fails ? SYS_ERR_IO : SYS_OK;
}

void Platform_RtosAssert(const char *file, uint32_t line)
{
    (void)file;
    g_failure = line;
}

void vPortEnterCritical(void)
{
    ++critical_depth;
}

void vPortExitCritical(void)
{
    if (critical_depth == 0U)
        g_failure = __LINE__;
    else
        --critical_depth;
}

//软测只执行非阻塞队列操作，意外的任务阻塞视为失败。
void vTaskSuspendAll(void)
{
    if (record_probe)
    {
        RuntimeEventTarget_t saved_owner = owner;
        owner = RUNTIME_TARGET_CAMERA;
        if (AppV3_InitService(owner, record_context) != record_probe_expected ||
            AppV3Record_Destroy(owner) != SYS_ERR_BUSY)
            g_failure = __LINE__;
        owner = saved_owner;
    }
    else if (blocking_probe)
        during_wait = AppV3Queue_Free(pinned_queue);
    else
        g_failure = __LINE__;
}

BaseType_t xTaskResumeAll(void)
{
    if (!blocking_probe && !record_probe)
        g_failure = __LINE__;
    return pdTRUE;
}

BaseType_t xTaskRemoveFromEventList(const List_t *list)
{
    (void)list;
    g_failure = __LINE__;
    return pdFALSE;
}

void vTaskPlaceOnEventList(List_t *list, TickType_t ticks)
{
    (void)list;
    (void)ticks;
    g_failure = __LINE__;
}

void vTaskInternalSetTimeOutState(TimeOut_t *timeout)
{
    timeout->xOverflowCount = 0;
    timeout->xTimeOnEntering = 0U;
}

BaseType_t xTaskCheckForTimeOut(TimeOut_t *timeout, TickType_t *remaining_ticks)
{
    (void)timeout;
    (void)remaining_ticks;
    return pdTRUE;
}

void vTaskMissedYield(void)
{
    g_failure = __LINE__;
}

UBaseType_t uxTaskGetNumberOfTasks(void)
{
    return 0U;
}

void vPortValidateInterruptPriority(void)
{
}

static VideoConfig_t fixture_video;
static AppStorageConfig_t fixture_storage;
static bool fixture_missing_config;
static SysResult_t fixture_camera_result;
static AppControlStatus_t published;
static unsigned int published_count, waited;
static unsigned int scheduled_priority, created_threads, fail_thread;
static uint32_t scheduled_stack_words;
static bool event_test;
static unsigned int event_count;
static uint32_t event_delays, event_wait_ms, event_callback_calls;
static AppV3EventLoop_t *fixture_loops[RUNTIME_TARGET_COUNT];
static bool reject_event_subscribe;
static AppV3ServiceEvent_t business_events[20U];
static uint32_t business_event_count;
static bool run_control_business, run_storage_business;
#if APP_V3_BOARD_SMOKE != APP_V3_BOARD_SMOKE_OFF
static uint32_t board_scenario;
#if APP_V3_BOARD_SMOKE == APP_V3_BOARD_SMOKE_USB
static uint32_t usb_observe_polls;
#endif
static void Test_BoardWait(void);
#if APP_V3_BOARD_STRESS != APP_V3_BOARD_STRESS_OFF
static void Test_StressWait(void);
#endif
#endif
static SysResult_t Test_StoreEvent(const AppV3ServiceEvent_t *event, void *context);
static uint32_t Test_StartBusiness(const AppV3Context_t *context);
static SysResult_t Test_ServiceStep(RuntimeEventTarget_t service);


SysResult_t Test_RealEventSubscribe(AppV3EventLoop_t *loop, AppV3Queue_t queue,
    AppV3QueueReadable_t callback, void *context);

//只在软测记录实际订阅入口；可注入订阅失败，其他测试走真实Event Loop
SysResult_t AppV3EventLoop_Subscribe(AppV3EventLoop_t *loop, AppV3Queue_t queue,
    AppV3QueueReadable_t callback, void *context)
{
    SysResult_t result;
    if (reject_event_subscribe)
        return SYS_ERR_IO;
    result = Test_RealEventSubscribe(loop, queue, callback, context);
    if (result == SYS_OK)
        fixture_loops[owner] = loop;
    return result;
}

static bool check_boot_order, framework_ready;
static TaskFunction_t scheduled_entry;
static void *scheduled_argument;
static jmp_buf task_exit;

const VideoConfig_t *VideoConfig_GetDefault(void)
{
    return fixture_missing_config ? NULL : &fixture_video;
}

const AppStorageConfig_t *VideoConfig_GetStorage(void)
{
    return &fixture_storage;
}

SysResult_t CameraCapture_ValidateStreamConfig(const CameraConfig_t *config)
{
    return config == &fixture_video.camera ? fixture_camera_result : SYS_ERR_INVALID_ARG;
}

SysResult_t App_StatusPublishControl(const AppControlStatus_t *status)
{
    if (owner != RUNTIME_TARGET_CONTROL)
        return SYS_ERR_INVALID_STATE;
    published = *status;
    ++published_count;
    return SYS_OK;
}

TaskHandle_t xTaskCreateStatic(TaskFunction_t entry, const char *const name,
    const uint32_t stack_words, void *const argument, UBaseType_t priority,
    StackType_t *const stack, StaticTask_t *const task)
{
    (void)name;
    (void)stack;
    if (++created_threads == fail_thread)
        return NULL;
    scheduled_entry = entry;
    scheduled_argument = argument;
    scheduled_priority = priority;
    scheduled_stack_words = stack_words;
    return (TaskHandle_t)task;
}

SysResult_t App_EventsAttach(RuntimeEventTarget_t target, TaskHandle_t handle)
{
    return target != RUNTIME_TARGET_IPC && handle != NULL
        ? SYS_OK : SYS_ERR_INVALID_ARG;
}

SysResult_t App_EventsInit(void)
{
    return SYS_OK;
}

SysResult_t IpcTask_Create(void)
{
    ++created_threads;
    return SYS_OK;
}

SysResult_t App_EventsRecordInitialization(SysResult_t result)
{
    framework_ready = result == SYS_OK;
    return result;
}

SysResult_t App_EventsReleaseBoot(void)
{
    if (check_boot_order && (!framework_ready || scheduler != taskSCHEDULER_RUNNING))
        return SYS_ERR_INVALID_STATE;
    return owner == RUNTIME_TARGET_CONTROL ? SYS_OK : SYS_ERR_INVALID_STATE;
}

void vTaskDelay(TickType_t ticks)
{
    if (event_test && ticks == 1U)
    {
        ++event_delays;
        return;
    }
    g_failure = __LINE__;
    longjmp(task_exit, 1);
}

SysResult_t App_EventsWait(RuntimeEventTarget_t target, uint32_t timeout_ms, uint32_t *events)
{
#if APP_V3_BOARD_SMOKE != APP_V3_BOARD_SMOKE_OFF
    if (board_scenario != 0U && target == RUNTIME_TARGET_CONTROL)
    {
#if APP_V3_BOARD_STRESS != APP_V3_BOARD_STRESS_OFF
        if (board_scenario >= 58U)
            Test_StressWait();
        else
#endif
            Test_BoardWait();
        return SYS_ERR_TIMEOUT;
    }
#endif
    if (run_storage_business)
    {
        uint32_t consumed;
        static uint32_t subscription;
        if (target != RUNTIME_TARGET_STORAGE)
            return SYS_ERR_INVALID_STATE;
        ++waited;
        if (waited == 1U && timeout_ms == APP_EVENTS_WAIT_FOREVER)
        {
            *events = RUNTIME_EVENT_BOOT_READY;
            return SYS_OK;
        }

        //让Control在真实Storage线程两次等待之间提交命令，模拟调度但不调用硬件
        owner = RUNTIME_TARGET_CONTROL;
        if (waited == 2U && timeout_ms == 100U)
        {
            if (AppV3_DrainInitialization() != SYS_OK || !AppV3_BusinessReady() ||
                AppV3Business_Subscribe(RUNTIME_TARGET_STORAGE, Test_StoreEvent, NULL, &subscription) != SYS_OK ||
                StorageService_Request(1U, STORAGE_SERVICE_MOCK_START, 0U) != SYS_OK)
                g_failure = __LINE__;
        }
        else if (waited == 3U && timeout_ms == 100U)
        {
            if (AppV3Business_Drain(&consumed) != SYS_OK || consumed != 1U ||
                StorageService_Request(2U, STORAGE_SERVICE_MOCK_STOP, 0U) != SYS_OK)
                g_failure = __LINE__;
        }
        else
        {
            if (waited != 4U || timeout_ms != 100U ||
                AppV3Business_Drain(&consumed) != SYS_OK || consumed != 1U ||
                AppV3Business_Unsubscribe(subscription) != SYS_OK)
                g_failure = __LINE__;
            longjmp(task_exit, 1);
        }
        owner = RUNTIME_TARGET_STORAGE;
        return SYS_ERR_TIMEOUT;
    }
    if (run_control_business)
    {
        static uint32_t ticket;
        if (target != RUNTIME_TARGET_CONTROL)
            return SYS_ERR_TIMEOUT;
        ++waited;
        if (waited == 1U && timeout_ms == 100U && !AppV3_BusinessReady())
        {
            if (Test_StartBusiness(AppV3_GetContext()) != 0U ||
                AppV3Business_Subscribe(RUNTIME_TARGET_STORAGE, Test_StoreEvent, NULL, &ticket) != SYS_OK)
                g_failure = __LINE__;
            return SYS_ERR_TIMEOUT;
        }
        if (waited == 2U && timeout_ms == 100U)
        {
            if (StorageService_Request(1U, STORAGE_SERVICE_MOCK_START, 0U) != SYS_OK ||
                StorageService_Request(2U, STORAGE_SERVICE_QUERY, 0U) != SYS_OK ||
                Test_ServiceStep(RUNTIME_TARGET_STORAGE) != SYS_OK)
                g_failure = __LINE__;
            return SYS_ERR_TIMEOUT;
        }
        if (waited != 3U || timeout_ms != 0U || business_event_count != 2U ||
            AppV3Business_Unsubscribe(ticket) != SYS_OK)
            g_failure = __LINE__;
        longjmp(task_exit, 1);
    }

    if (event_test)
    {
        ++waited;
        event_wait_ms += timeout_ms;
        if (event_hint)
        {
            event_hint = false;
            *events = RUNTIME_EVENT_WAKE;
            return SYS_OK;
        }
        return SYS_ERR_TIMEOUT;
    }

    if (target == RUNTIME_TARGET_CONTROL)
    {
        if (timeout_ms == 0U)
            return SYS_ERR_TIMEOUT;
        if (timeout_ms == 100U && waited++ == 0U)
        {
            test_tick += pdMS_TO_TICKS(1000U);
            return SYS_ERR_TIMEOUT;
        }
        if (timeout_ms != 100U || waited != 2U)
            g_failure = __LINE__;
        longjmp(task_exit, 1);
    }
    if (target != RUNTIME_TARGET_NETWORK)
    {
        g_failure = __LINE__;
        longjmp(task_exit, 1);
    }

    //先送普通提示，再给 BOOT。队列填满时只有待发结果触发定时重试。
    if (waited++ == 0U && timeout_ms == APP_EVENTS_WAIT_FOREVER)
    {
        *events = RUNTIME_EVENT_WAKE;
        return SYS_OK;
    }
    if (waited == 2U && timeout_ms == APP_EVENTS_WAIT_FOREVER)
    {
        *events = RUNTIME_EVENT_BOOT_READY;
        return SYS_OK;
    }
    if (waited == 3U && timeout_ms == 100U)
    {
        owner = RUNTIME_TARGET_CONTROL;
        if (AppV3_DrainInitialization() != SYS_OK || published_count != 0U)
            g_failure = __LINE__;
        owner = RUNTIME_TARGET_NETWORK;
        *events = RUNTIME_EVENT_BOOT_READY;
        return SYS_OK;
    }

    if (waited != 4U || timeout_ms != 100U)
        g_failure = __LINE__;
    longjmp(task_exit, 1);
}

static SysResult_t Test_QueueReadable(AppV3Queue_t queue, void *context)
{
    AppMessage_t message;
    (void)context;
    if (AppV3Queue_Get(queue, &message, 0U) != SYS_OK || message.command_id != event_count + 1U)
        return SYS_ERR_IO;
    ++event_count;
    return SYS_OK;
}

//保留原业务结果通道核验，并验证四条历史通道明确拒绝
static uint32_t Test_ExistingMessageChannels(void)
{
    static const struct
    {
        AppChannel_t channel;
        RuntimeEventTarget_t sender;
        RuntimeEventTarget_t receiver;
    } routes[] =
    {
        {APP_CHANNEL_CAMERA_COMMAND, RUNTIME_TARGET_CONTROL, RUNTIME_TARGET_CAMERA},
        {APP_CHANNEL_USB_COMMAND, RUNTIME_TARGET_CONTROL, RUNTIME_TARGET_USB},
        {APP_CHANNEL_TO_CAMERA, RUNTIME_TARGET_USB, RUNTIME_TARGET_CAMERA},
        {APP_CHANNEL_TO_USB, RUNTIME_TARGET_CAMERA, RUNTIME_TARGET_USB}
    };
    AppMessage_t message = {.type = APP_MESSAGE_START};
    uint32_t route_index;

    for (route_index = 0U; route_index < sizeof(routes) / sizeof(routes[0]); ++route_index)
    {
        owner = routes[route_index].sender;
        message.source = owner;
        message.command_id = route_index + 1U;
        CHECK(App_MessagesSend(routes[route_index].channel, &message) == SYS_ERR_NOT_SUPPORTED);
        owner = routes[route_index].receiver;
        CHECK(!App_MessagesReceive(routes[route_index].channel, &message));
    }
    owner = RUNTIME_TARGET_CAMERA;
    message.source = owner;
    message.command_id = 7U;
    CHECK(App_MessagesSend(APP_CHANNEL_CONTROL, &message) == SYS_OK);
    owner = RUNTIME_TARGET_CONTROL;
    CHECK(App_MessagesReceive(APP_CHANNEL_CONTROL, &message) &&
        message.source == RUNTIME_TARGET_CAMERA && message.command_id == 7U);
    return 0U;
}

//完成原任务组织、BOOT和三个实际Service初始化后审计两个静态池
static uint32_t Test_PrivateQueuesAfterStartup(void)
{
    static const RuntimeEventTarget_t service_owners[] =
    {
        RUNTIME_TARGET_CAMERA, RUNTIME_TARGET_USB, RUNTIME_TARGET_STORAGE, RUNTIME_TARGET_NETWORK
    };
    AppV3Queue_t service_queues[4U], excess, startup;
    AppV3RecordRef_t references[4U] = {{0}};
    UBaseType_t capacity, remaining;
    uint32_t service_index;

    check_boot_order = true;
    CHECK(App_TasksCreate() == SYS_OK && g_app_tasks_debug.created_tasks == RUNTIME_TARGET_COUNT);
    CHECK(App_Init() == SYS_OK);
    CHECK(App_TasksRecordInitialization(SYS_OK) == SYS_OK);
    scheduler = taskSCHEDULER_RUNNING;
    CHECK(App_TasksReleaseBoot() == SYS_OK && g_app_tasks_debug.boot_released == 1U);
    for (service_index = 0U; service_index < 4U; ++service_index)
    {
        owner = service_owners[service_index];
        CHECK(AppV3_InitService(owner, AppV3_GetContext()) == SYS_OK);
        CHECK(AppV3_ReportInitialization(owner, SYS_OK) == SYS_OK);
    }
    owner = RUNTIME_TARGET_CONTROL;
    CHECK(AppV3_DrainInitialization() == SYS_OK && published_count == 1U && published.result == SYS_OK);
    CHECK(AppV3_GetStartupQueue(&startup) == SYS_OK);
    CHECK(AppV3Queue_Query(startup, &capacity, &remaining) == SYS_OK && capacity == 4U && remaining == 4U);
    CHECK(AppV3Queue_Alloc(sizeof(uint32_t), 1U, &excess) == SYS_ERR_NO_RESOURCE);

    //V3.1B由各Service初始化时真实占用R1预留槽，测试不再重复申请
    for (service_index = 0U; service_index < 4U; ++service_index)
    {
        const AppV3EventLoop_t *loop = fixture_loops[service_owners[service_index]];
        CHECK(loop != NULL && loop->owner == service_owners[service_index]);
        service_queues[service_index] = loop->queue;
        CHECK(AppV3Queue_Query(loop->queue, &capacity, &remaining) == SYS_OK &&
            capacity == 4U && remaining == 4U);
        CHECK(AppV3Record_Open(service_owners[service_index], 0U, &references[service_index]) == SYS_OK);
    }
    CHECK(service_queues[0].index != service_queues[1].index &&
        service_queues[0].index != service_queues[2].index &&
        service_queues[1].index != service_queues[2].index);
    CHECK(AppV3Queue_Alloc(sizeof(AppMessage_t), 4U, &excess) == SYS_ERR_NO_RESOURCE);
    CHECK(Test_ExistingMessageChannels() == 0U);
    for (service_index = 0U; service_index < 4U; ++service_index)
        CHECK(AppV3Record_Close(&references[service_index]) == SYS_OK);
    return 0U;
}

//模式一在每次消费后补入新消息，模式二故意不消费
static SysResult_t Test_R1Readable(AppV3Queue_t queue, void *context)
{
    uint32_t mode = *(const uint32_t *)context;
    AppMessage_t message;
    SysResult_t result;

    ++event_callback_calls;
    if (mode == 2U)
        return SYS_OK;
    result = Test_QueueReadable(queue, NULL);
    if (result != SYS_OK || mode == 0U)
        return result;

    message = (AppMessage_t){.type = APP_MESSAGE_START, .command_id = event_count + 4U};
    return AppV3Queue_Put(queue, &message, 0U);
}

static uint32_t Test_EventLoopR1(uint32_t mode)
{
    AppV3EventLoop_t loop = {.initialized = false};
    AppV3Queue_t queue;
    AppMessage_t message = {.type = APP_MESSAGE_START};
    UBaseType_t capacity, remaining;
    uint32_t events, message_index;

    event_test = true;
    count_event_hints = true;
    notify_fails = mode != 0U;
    CHECK(AppV3Queue_Alloc(sizeof(message), 4U, &queue) == SYS_OK);
    CHECK(AppV3EventLoop_Init(&loop, owner) == SYS_OK);
    CHECK(AppV3EventLoop_Subscribe(&loop, queue, Test_R1Readable, &mode) == SYS_OK);
    for (message_index = 1U; message_index <= 4U; ++message_index)
    {
        message.command_id = message_index;
        CHECK(AppV3Queue_Put(queue, &message, 0U) == SYS_OK);
    }
    CHECK(AppV3EventLoop_Step(&loop, 100U, &events) == SYS_OK);
    CHECK(event_callback_calls == 4U && event_wait_ms == 0U && event_delays == 1U && waited == 1U);
    CHECK(events == (mode == 0U ? RUNTIME_EVENT_WAKE : 0U));
    CHECK(AppV3Queue_Query(queue, &capacity, &remaining) == SYS_OK && capacity == 4U);
    if (mode == 0U)
    {
        CHECK(event_count == 4U && remaining == 4U);
        CHECK(AppV3EventLoop_Step(&loop, 100U, &events) == SYS_ERR_TIMEOUT && event_wait_ms == 100U);
        CHECK(event_callback_calls == 4U && event_delays == 1U);
        return 0U;
    }

    //持续来件和不消费都必须受相同的回调预算约束
    CHECK(remaining == 0U);
    CHECK(AppV3EventLoop_Step(&loop, 100U, &events) == SYS_OK);
    CHECK(event_callback_calls == 8U && event_wait_ms == 0U && event_delays == 2U && waited == 2U);
    CHECK(event_count == (mode == 1U ? 8U : 0U));
    CHECK(AppV3Queue_Query(queue, &capacity, &remaining) == SYS_OK && remaining == 0U);
    return 0U;
}

//在Open已登记等待者时拒绝实际信号提交，检查失败、超时及槽位撤回
static uint32_t Test_RecordSignalFailure(bool prior_failure, const AppV3Context_t *context)
{
    AppV3RecordRef_t reference = {0};
    AppV3ServiceInstance_t instance = {RUNTIME_TARGET_CAMERA, context};
    SysResult_t published_result;

    record_probe = true;
    record_context = context;
    reject_next_queue_send = true;
    fixture_camera_result = prior_failure ? SYS_ERR_IO : SYS_OK;
    record_probe_expected = prior_failure ? SYS_ERR_IO : SYS_ERR_BUSY;
    CHECK(AppV3Record_Open(RUNTIME_TARGET_CAMERA, 1U, &reference) == record_probe_expected);
    CHECK(record_probe && rejected_queue_sends == 1U && reference.ticket == 0U && reference.instance == NULL);
    record_probe = false;

    //后来调用者仍观察原错误，成功的假报告无法越过Record核验
    CHECK(AppV3Record_Query(RUNTIME_TARGET_CAMERA, &published_result) == SYS_OK &&
        published_result == record_probe_expected);
    CHECK(AppV3Record_Open(RUNTIME_TARGET_CAMERA, 0U, &reference) == record_probe_expected);
    owner = RUNTIME_TARGET_CAMERA;
    CHECK(AppV3_ReportInitialization(owner, SYS_OK) == SYS_ERR_INVALID_STATE);
    CHECK(AppV3_ReportInitialization(owner, record_probe_expected) == SYS_OK);
    owner = RUNTIME_TARGET_CONTROL;
    CHECK(AppV3_DrainInitialization() == SYS_OK && published_count == 1U &&
        published.last_fault == record_probe_expected);
    owner = RUNTIME_TARGET_CAMERA;
    CHECK(AppV3Record_Destroy(owner) == SYS_OK);
    CHECK(AppV3Record_Create(owner, &instance) == SYS_OK);
    CHECK(AppV3Record_Open(owner, 0U, &reference) == SYS_OK && reference.instance == &instance);
    CHECK(AppV3Record_Close(&reference) == SYS_OK && AppV3Record_Destroy(owner) == SYS_OK);
    CHECK(g_failure == 0U && critical_depth == 0U);
    return 0U;
}

//按真实服务身份推进初始化，Control继续使用原启动通道
static uint32_t Test_StartBusiness(const AppV3Context_t *context)
{
    static const RuntimeEventTarget_t services[] =
    {
        RUNTIME_TARGET_CAMERA, RUNTIME_TARGET_USB, RUNTIME_TARGET_STORAGE, RUNTIME_TARGET_NETWORK
    };
    uint32_t service_index;

    scheduler = taskSCHEDULER_RUNNING;
    for (service_index = 0U; service_index < sizeof(services) / sizeof(services[0]); ++service_index)
    {
        owner = services[service_index];
        CHECK(AppV3_InitService(owner, context) == SYS_OK);
        CHECK(AppV3_ReportInitialization(owner, SYS_OK) == SYS_OK);
    }
    owner = RUNTIME_TARGET_CONTROL;
    CHECK(AppV3_DrainInitialization() == SYS_OK && published.result == SYS_OK);
    CHECK(AppV3_BusinessReady());
    event_test = true;
    return 0U;
}

//通过真实订阅回调、队列和Event Loop处理一个Service批次
static SysResult_t Test_ServiceStep(RuntimeEventTarget_t service)
{
    uint32_t events;
    SysResult_t result;
    owner = service;
    result = AppV3EventLoop_Step(fixture_loops[service], 0U, &events);
    owner = RUNTIME_TARGET_CONTROL;
    return result;
}

static SysResult_t Test_StoreEvent(const AppV3ServiceEvent_t *event, void *context)
{
    if (business_event_count >= sizeof(business_events) / sizeof(business_events[0]) || context != NULL)
        return SYS_ERR_NO_RESOURCE;
    business_events[business_event_count++] = *event;
    return SYS_OK;
}

static uint32_t Test_BusinessIsolation(const AppV3Context_t *context)
{
    uint32_t ticket, consumed, events;
    CHECK(Test_StartBusiness(context) == 0U);
    CHECK(AppV3Business_Subscribe(RUNTIME_TARGET_COUNT, Test_StoreEvent, NULL, &ticket) == SYS_OK);
    CHECK(CameraService_Request(1U, CAMERA_SERVICE_MOCK_START, 0U) == SYS_OK);
    CHECK(UsbService_Request(1U, USB_SERVICE_SET_PARAMETER, 720U) == SYS_OK);
    CHECK(StorageService_Request(1U, STORAGE_SERVICE_QUERY, 0U) == SYS_OK);
    CHECK(business_event_count == 0U);
    owner = RUNTIME_TARGET_USB;
    CHECK(AppV3EventLoop_Step(fixture_loops[RUNTIME_TARGET_CAMERA], 0U, &events) == SYS_ERR_INVALID_STATE);
    CHECK(UsbService_Request(2U, USB_SERVICE_QUERY, 0U) == SYS_ERR_INVALID_STATE);
    CHECK(AppV3Business_Drain(&consumed) == SYS_ERR_INVALID_STATE);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_USB) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_CAMERA) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_STORAGE) == SYS_OK);
    CHECK(AppV3Business_Drain(&consumed) == SYS_OK && consumed == 3U && business_event_count == 3U);
    CHECK(business_events[0].service == RUNTIME_TARGET_USB && business_events[0].parameter == 720U &&
        !business_events[0].simulated_running);
    CHECK(business_events[1].service == RUNTIME_TARGET_CAMERA && business_events[1].simulated_running &&
        business_events[1].requester == RUNTIME_TARGET_CONTROL && business_events[1].sequence == 1U);
    CHECK(business_events[2].service == RUNTIME_TARGET_STORAGE && !business_events[2].simulated_running);
    CHECK(AppV3Business_Unsubscribe(ticket) == SYS_OK && published_count == 1U);
    return 0U;
}

static uint32_t Test_BusinessBackpressure(const AppV3Context_t *context)
{
    uint32_t ticket, consumed, command_index;
    CHECK(Test_StartBusiness(context) == 0U);
    notify_fails = true;
    CHECK(AppV3Business_Subscribe(RUNTIME_TARGET_COUNT, Test_StoreEvent, NULL, &ticket) == SYS_OK);

    //先占满Control结果队列；Camera完成首项后必须保留结果并停止取后续命令
    for (command_index = 1U; command_index <= 4U; ++command_index)
        CHECK(UsbService_Request(command_index, USB_SERVICE_QUERY, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_USB) == SYS_OK);
    for (command_index = 1U; command_index <= 4U; ++command_index)
        CHECK(CameraService_Request(command_index, CAMERA_SERVICE_QUERY, 0U) == SYS_OK);
    CHECK(CameraService_Request(5U, CAMERA_SERVICE_QUERY, 0U) == SYS_ERR_BUSY);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_CAMERA) == SYS_ERR_BUSY);
    CHECK(AppV3Business_Drain(&consumed) == SYS_OK && consumed == 4U);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_CAMERA) == SYS_OK);
    CHECK(AppV3Business_Drain(&consumed) == SYS_OK && consumed == 4U && business_event_count == 8U);
    for (command_index = 0U; command_index < 4U; ++command_index)
    {
        const AppV3ServiceEvent_t *event = &business_events[4U + command_index];
        CHECK(event->service == RUNTIME_TARGET_CAMERA && event->command_id == command_index + 1U &&
            event->sequence == command_index + 1U);
    }
    CHECK(CameraService_Request(5U, CAMERA_SERVICE_QUERY, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_CAMERA) == SYS_OK);
    CHECK(AppV3Business_Drain(&consumed) == SYS_OK && consumed == 1U && business_event_count == 9U);
    CHECK(AppV3Business_Unsubscribe(ticket) == SYS_OK);
    return 0U;
}

static uint32_t Test_BusinessCommandFaults(const AppV3Context_t *context)
{
    uint32_t ticket, consumed;
    CHECK(Test_StartBusiness(context) == 0U);
    CHECK(AppV3Business_Subscribe(RUNTIME_TARGET_STORAGE, Test_StoreEvent, NULL, &ticket) == SYS_OK);
    CHECK(StorageService_Request(0U, STORAGE_SERVICE_QUERY, 0U) == SYS_ERR_INVALID_ARG);
    CHECK(StorageService_Request(3U, STORAGE_SERVICE_MOCK_START, 0U) == SYS_OK);
    CHECK(StorageService_Request(3U, STORAGE_SERVICE_MOCK_STOP, 0U) == SYS_OK);
    CHECK(StorageService_Request(1U, STORAGE_SERVICE_MOCK_STOP, 0U) == SYS_OK);
    CHECK(StorageService_Request(4U, (StorageServiceOperation_t)99U, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_STORAGE) == SYS_OK);
    CHECK(AppV3Business_Drain(&consumed) == SYS_OK && consumed == 4U);
    CHECK(business_events[0].result == SYS_OK && business_events[0].simulated_running);
    CHECK(business_events[1].result == SYS_ERR_ALREADY_EXISTS && business_events[1].simulated_running);
    CHECK(business_events[2].result == SYS_ERR_PROTOCOL && business_events[2].simulated_running);
    CHECK(business_events[3].result == SYS_ERR_NOT_SUPPORTED && business_events[3].simulated_running);

    CHECK(StorageService_Request(5U, STORAGE_SERVICE_MOCK_FAIL, 0U) == SYS_OK);
    CHECK(StorageService_Request(6U, STORAGE_SERVICE_SET_PARAMETER, 65U) == SYS_OK);
    CHECK(StorageService_Request(7U, STORAGE_SERVICE_MOCK_STOP, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_STORAGE) == SYS_OK);
    CHECK(AppV3Business_Drain(&consumed) == SYS_OK && consumed == 3U);
    CHECK(business_events[4].result == SYS_ERR_IO && business_events[4].simulated_running);
    CHECK(business_events[5].result == SYS_ERR_INVALID_ARG && business_events[5].parameter == 0U);
    CHECK(business_events[6].result == SYS_OK && !business_events[6].simulated_running);
    CHECK(AppV3Business_Unsubscribe(ticket) == SYS_OK);
    return 0U;
}

typedef struct
{
    uint32_t removed;
    uint32_t added;
} TestSubscriptionChange_t;

//当前订阅可以撤销下一项；后来注册的回调从下一事件开始生效
static SysResult_t Test_ChangeSubscription(const AppV3ServiceEvent_t *event, void *context)
{
    TestSubscriptionChange_t *change = context;
    uint32_t recursive_count;
    (void)event;
    if (AppV3Business_Drain(&recursive_count) != SYS_ERR_BUSY)
        return SYS_ERR_PROTOCOL;
    if (change->added != 0U)
        return SYS_OK;
    if (AppV3Business_Unsubscribe(change->removed) != SYS_OK)
        return SYS_ERR_PROTOCOL;
    if (AppV3Business_Subscribe(RUNTIME_TARGET_CAMERA, Test_StoreEvent, NULL, &change->added) != SYS_OK)
        return SYS_ERR_PROTOCOL;
    return SYS_ERR_IO;
}

static uint32_t Test_BusinessSubscribers(const AppV3Context_t *context)
{
    TestSubscriptionChange_t change = {0};
    AppV3ServiceInstance_t replacement = {RUNTIME_TARGET_CAMERA, context};
    AppV3BusinessDiagnostics_t diagnostics;
    AppMessage_t unknown = {.type = APP_MESSAGE_START, .source = RUNTIME_TARGET_CAMERA, .command_id = 99U};
    uint32_t first, duplicate, consumed;

    CHECK(Test_StartBusiness(context) == 0U);
    CHECK(AppV3Business_Subscribe(RUNTIME_TARGET_CAMERA, Test_ChangeSubscription, &change, &first) == SYS_OK);
    CHECK(AppV3Business_Subscribe(RUNTIME_TARGET_CAMERA, Test_StoreEvent, NULL, &change.removed) == SYS_OK);
    CHECK(AppV3Business_Subscribe(RUNTIME_TARGET_CAMERA, Test_StoreEvent, NULL, &duplicate) == SYS_ERR_ALREADY_EXISTS);
    owner = RUNTIME_TARGET_CAMERA;
    CHECK(AppV3Business_Unsubscribe(first) == SYS_ERR_INVALID_STATE);
    CHECK(App_MessagesSend(APP_CHANNEL_CONTROL, &unknown) == SYS_OK);
    owner = RUNTIME_TARGET_CONTROL;
    CHECK(AppV3Business_Drain(&consumed) == SYS_ERR_PROTOCOL && consumed == 1U);
    CHECK(CameraService_Request(1U, CAMERA_SERVICE_QUERY, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_CAMERA) == SYS_OK);
    CHECK(AppV3Business_Drain(&consumed) == SYS_ERR_IO && consumed == 1U && business_event_count == 0U);
    CHECK(change.added != 0U && change.added != change.removed);
    CHECK(AppV3Business_Unsubscribe(change.removed) == SYS_ERR_NOT_FOUND);
    CHECK(CameraService_Request(2U, CAMERA_SERVICE_QUERY, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_CAMERA) == SYS_OK);
    CHECK(AppV3Business_Drain(&consumed) == SYS_OK && consumed == 1U && business_event_count == 1U);
    CHECK(business_events[0].result == SYS_OK && business_events[0].command_id == 2U);
    CHECK(AppV3Business_GetDiagnostics(&diagnostics) == SYS_OK && diagnostics.accepted == 2U &&
        diagnostics.rejected == 1U && diagnostics.callback_failures == 1U &&
        diagnostics.rejected_command_id == 99U && diagnostics.rejected_type == APP_MESSAGE_START && diagnostics.first_error == SYS_ERR_PROTOCOL);
    CHECK(AppV3Business_Unsubscribe(first) == SYS_OK && AppV3Business_Unsubscribe(change.added) == SYS_OK);
    owner = RUNTIME_TARGET_CAMERA;
    CHECK(AppV3Record_Destroy(owner) == SYS_OK);
    owner = RUNTIME_TARGET_CONTROL;
    CHECK(CameraService_Request(3U, CAMERA_SERVICE_QUERY, 0U) == SYS_ERR_BUSY);
    owner = RUNTIME_TARGET_CAMERA;
    CHECK(AppV3Record_Create(owner, &replacement) == SYS_OK);
    owner = RUNTIME_TARGET_CONTROL;
    CHECK(CameraService_Request(3U, CAMERA_SERVICE_QUERY, 0U) == SYS_ERR_INVALID_STATE);
    owner = RUNTIME_TARGET_CAMERA;
    CHECK(AppV3Record_Destroy(owner) == SYS_OK);
    AppV3_CameraDiscard();
    return 0U;
}

static uint32_t Test_BusinessStartupFailure(const AppV3Context_t *context, bool record_failure)
{
    AppV3Queue_t reclaimed;
    AppV3RecordRef_t reference = {0};

    scheduler = taskSCHEDULER_RUNNING;
    CHECK(CameraService_Request(1U, CAMERA_SERVICE_QUERY, 0U) == SYS_ERR_BUSY);
    owner = RUNTIME_TARGET_USB;
    CHECK(AppV3_InitService(owner, context) == SYS_OK);
    CHECK(AppV3_ReportInitialization(owner, SYS_OK) == SYS_OK);
    owner = RUNTIME_TARGET_CONTROL;
    CHECK(UsbService_Request(1U, USB_SERVICE_QUERY, 0U) == SYS_ERR_BUSY);

    owner = RUNTIME_TARGET_CAMERA;
    reject_event_subscribe = !record_failure;
    reject_next_queue_send = record_failure;
    CHECK(AppV3_InitService(owner, context) == (record_failure ? SYS_ERR_BUSY : SYS_ERR_IO));
    reject_event_subscribe = false;
    CHECK(AppV3_ReportInitialization(owner, record_failure ? SYS_ERR_BUSY : SYS_ERR_IO) == SYS_OK);
    owner = RUNTIME_TARGET_CONTROL;
    CHECK(AppV3_DrainInitialization() == SYS_OK && !AppV3_BusinessReady());
    CHECK(AppV3Record_Open(RUNTIME_TARGET_CAMERA, 0U, &reference) == (record_failure ? SYS_ERR_BUSY : SYS_ERR_IO));
    CHECK(reference.ticket == 0U);
    CHECK(UsbService_Request(2U, USB_SERVICE_QUERY, 0U) == SYS_ERR_BUSY);
    CHECK(AppV3Queue_Alloc(sizeof(AppMessage_t), 4U, &reclaimed) == SYS_OK);
    CHECK(AppV3Queue_Free(reclaimed) == SYS_OK);
    CHECK(g_failure == 0U);
    return 0U;
}

//IPC在没有订阅者且通知失败时，仍能取得自己的ACK与FAULT
static uint32_t Test_IpcResult(const AppV3Context_t *context)
{
    AppV3ServiceEvent_t event;
    uint32_t consumed;

    CHECK(Test_StartBusiness(context) == 0U);
    notify_fails = true;
    owner = RUNTIME_TARGET_IPC;
    CHECK(CameraService_Request(1U, CAMERA_SERVICE_MOCK_START, 0U) == SYS_OK);
    CHECK(AppV3Business_TakeResult(RUNTIME_TARGET_CAMERA, 1U, &event) == SYS_ERR_BUSY);
    CHECK(AppV3Business_TakeResult(RUNTIME_TARGET_CAMERA, 9U, &event) == SYS_ERR_NOT_FOUND);
    CHECK(StorageService_Request(1U, STORAGE_SERVICE_QUERY, 0U) == SYS_ERR_BUSY);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_CAMERA) == SYS_OK);
    CHECK(AppV3Business_Drain(&consumed) == SYS_OK && consumed == 1U);
    owner = RUNTIME_TARGET_IPC;
    CHECK(CameraService_Request(2U, CAMERA_SERVICE_MOCK_FAIL, 0U) == SYS_ERR_BUSY);
    CHECK(AppV3Business_TakeResult(RUNTIME_TARGET_CAMERA, 1U, &event) == SYS_OK &&
        event.requester == RUNTIME_TARGET_IPC && event.command_id == 1U &&
        event.result == SYS_OK && event.simulated_running);
    CHECK(AppV3Business_TakeResult(RUNTIME_TARGET_CAMERA, 1U, &event) == SYS_ERR_NOT_FOUND);

    CHECK(CameraService_Request(2U, CAMERA_SERVICE_MOCK_FAIL, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_CAMERA) == SYS_OK);
    CHECK(AppV3Business_Drain(&consumed) == SYS_OK && consumed == 1U);
    owner = RUNTIME_TARGET_IPC;
    CHECK(AppV3Business_TakeResult(RUNTIME_TARGET_CAMERA, 2U, &event) == SYS_OK &&
        event.result == SYS_ERR_IO && event.command_id == 2U);
    return 0U;
}

//同一个Service收到两个任务的相同编号，仅对应任务能取出各自结果
static uint32_t Test_SharedCommandId(const AppV3Context_t *context)
{
    AppV3ServiceEvent_t event;
    uint32_t consumed;

    CHECK(Test_StartBusiness(context) == 0U);
    owner = RUNTIME_TARGET_USB;
    CHECK(CameraService_Request(5U, CAMERA_SERVICE_MOCK_FAIL, 0U) == SYS_OK);
    owner = RUNTIME_TARGET_IPC;
    CHECK(CameraService_Request(5U, CAMERA_SERVICE_QUERY, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_CAMERA) == SYS_OK);
    CHECK(AppV3Business_Drain(&consumed) == SYS_OK && consumed == 2U);
    owner = RUNTIME_TARGET_STORAGE;
    CHECK(AppV3Business_TakeResult(RUNTIME_TARGET_CAMERA, 5U, &event) == SYS_ERR_NOT_FOUND);
    owner = RUNTIME_TARGET_IPC;
    CHECK(AppV3Business_TakeResult(RUNTIME_TARGET_CAMERA, 5U, &event) == SYS_OK &&
        event.requester == RUNTIME_TARGET_IPC && event.result == SYS_OK && event.command_id == 5U);
    owner = RUNTIME_TARGET_USB;
    CHECK(AppV3Business_TakeResult(RUNTIME_TARGET_CAMERA, 5U, &event) == SYS_OK &&
        event.requester == RUNTIME_TARGET_USB && event.result == SYS_ERR_IO && event.command_id == 5U);
    return 0U;
}

typedef struct
{
    uint32_t ticket;
    uint32_t calls;
    bool context_live;
} TestActiveSubscription_t;

static SysResult_t Test_ActiveCallback(const AppV3ServiceEvent_t *event, void *context)
{
    TestActiveSubscription_t *active = context;
    SysResult_t cross_task_result;
    (void)event;

    //模拟Control回调执行期间被IPC抢占，外任务不能撤销Control的Context
    owner = RUNTIME_TARGET_IPC;
    cross_task_result = AppV3Business_Unsubscribe(active->ticket);
    owner = RUNTIME_TARGET_CONTROL;
    if (cross_task_result != SYS_ERR_INVALID_STATE ||
        AppV3Business_Unsubscribe(active->ticket) != SYS_ERR_BUSY || !active->context_live)
        return SYS_ERR_PROTOCOL;
    ++active->calls;
    return SYS_OK;
}

static uint32_t Test_UnsubscribeDuringCallback(const AppV3Context_t *context)
{
    TestActiveSubscription_t active = {.context_live = true};
    uint32_t consumed;

    CHECK(Test_StartBusiness(context) == 0U);
    CHECK(AppV3Business_Subscribe(RUNTIME_TARGET_CAMERA, Test_ActiveCallback, &active, &active.ticket) == SYS_OK);
    CHECK(CameraService_Request(1U, CAMERA_SERVICE_QUERY, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_CAMERA) == SYS_OK);
    CHECK(AppV3Business_Drain(&consumed) == SYS_OK && consumed == 1U && active.calls == 1U);
    CHECK(AppV3Business_Unsubscribe(active.ticket) == SYS_OK);
    active.context_live = false;
    CHECK(CameraService_Request(2U, CAMERA_SERVICE_QUERY, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_CAMERA) == SYS_OK);
    CHECK(AppV3Business_Drain(&consumed) == SYS_OK && consumed == 1U && active.calls == 1U);
    return 0U;
}

//Control业务队列满时，Service保留原FAULT，结果槽一直处于待完成
static uint32_t Test_ResultBackpressure(const AppV3Context_t *context)
{
    AppV3ServiceEvent_t event;
    uint32_t consumed, command_id;

    CHECK(Test_StartBusiness(context) == 0U);
    notify_fails = true;
    for (command_id = 1U; command_id <= 4U; ++command_id)
        CHECK(UsbService_Request(command_id, USB_SERVICE_QUERY, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_USB) == SYS_OK);
    owner = RUNTIME_TARGET_IPC;
    CHECK(CameraService_Request(1U, CAMERA_SERVICE_MOCK_FAIL, 0U) == SYS_OK);
    owner = RUNTIME_TARGET_CONTROL;
    CHECK(CameraService_Request(1U, CAMERA_SERVICE_QUERY, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_CAMERA) == SYS_ERR_BUSY);
    owner = RUNTIME_TARGET_IPC;
    CHECK(AppV3Business_TakeResult(RUNTIME_TARGET_CAMERA, 1U, &event) == SYS_ERR_BUSY);
    owner = RUNTIME_TARGET_CONTROL;
    CHECK(AppV3Business_Drain(&consumed) == SYS_OK && consumed == 4U);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_CAMERA) == SYS_OK);
    CHECK(AppV3Business_Drain(&consumed) == SYS_OK && consumed == 2U);
    owner = RUNTIME_TARGET_IPC;
    CHECK(AppV3Business_TakeResult(RUNTIME_TARGET_CAMERA, 1U, &event) == SYS_OK &&
        event.requester == RUNTIME_TARGET_IPC && event.sequence == 1U && event.result == SYS_ERR_IO);
    CHECK(AppV3Business_TakeResult(RUNTIME_TARGET_CAMERA, 1U, &event) == SYS_ERR_NOT_FOUND);
    return 0U;
}

//请求未入私有队列时撤销预留，调用任务可原样重试编号
static uint32_t Test_RequestReservationRollback(const AppV3Context_t *context)
{
    AppV3ServiceEvent_t event;
    uint32_t consumed, command_id;

    CHECK(Test_StartBusiness(context) == 0U);
    for (command_id = 1U; command_id <= 4U; ++command_id)
        CHECK(StorageService_Request(command_id, STORAGE_SERVICE_QUERY, 0U) == SYS_OK);
    owner = RUNTIME_TARGET_IPC;
    CHECK(StorageService_Request(1U, STORAGE_SERVICE_QUERY, 0U) == SYS_ERR_BUSY);
    CHECK(AppV3Business_TakeResult(RUNTIME_TARGET_STORAGE, 1U, &event) == SYS_ERR_NOT_FOUND);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_STORAGE) == SYS_OK);
    CHECK(AppV3Business_Drain(&consumed) == SYS_OK && consumed == 4U);
    owner = RUNTIME_TARGET_IPC;
    CHECK(StorageService_Request(1U, STORAGE_SERVICE_QUERY, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_STORAGE) == SYS_OK);
    CHECK(AppV3Business_Drain(&consumed) == SYS_OK && consumed == 1U);
    owner = RUNTIME_TARGET_IPC;
    CHECK(AppV3Business_TakeResult(RUNTIME_TARGET_STORAGE, 1U, &event) == SYS_OK &&
        event.result == SYS_OK && event.sequence == 5U);
    return 0U;
}

//通过真实Service事件回调获取真实硬件报告，底层仍由专用夹具控制
static bool Test_ReadHardwareResult(RuntimeEventTarget_t service, uint32_t command_id,
    AppV3HardwareState_t state, SysResult_t result)
{
    AppV3ServiceEvent_t *event;
    uint32_t terminal_count = business_event_count, consumed;

    if (AppV3Business_Drain(&consumed) != SYS_OK || consumed != 1U ||
        business_event_count != terminal_count + 1U)
        return false;
    event = &business_events[terminal_count];
    return event->service == service && event->command_id == command_id &&
        event->real_hardware && !event->simulated_running && event->hardware.state == state &&
        event->result == result;
}

static uint32_t Test_HardwareBoot(const AppV3Context_t *context)
{
    uint32_t ticket;
    CHECK(Test_StartBusiness(context) == 0U);
    CHECK(AppV3Business_Subscribe(RUNTIME_TARGET_COUNT, Test_StoreEvent, NULL, &ticket) == SYS_OK);
    CHECK(g_hardware.capture_init_calls == 0U && g_hardware.usb_start_calls == 0U &&
        g_hardware.mount_calls == 0U);
    return 0U;
}

static void Test_PollHardware(RuntimeEventTarget_t service)
{
    owner = service;
    if (service == RUNTIME_TARGET_CAMERA)
        (void)AppV3_CameraAdvance();
    else if (service == RUNTIME_TARGET_USB)
        (void)AppV3_UsbAdvance();
    else if (service == RUNTIME_TARGET_NETWORK)
        (void)AppV3_NetworkAdvance();
    else
        (void)AppV3_StorageAdvance();
    owner = RUNTIME_TARGET_CONTROL;
}

static uint32_t Test_FrameTransportBoot(const AppV3Context_t *context)
{
    CHECK(Test_HardwareBoot(context) == 0U);
    CHECK(CameraService_Request(1U, CAMERA_SERVICE_START, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_CAMERA) == SYS_OK);
    Test_PollHardware(RUNTIME_TARGET_CAMERA);
    g_hardware.frame_ready = true;
    Test_PollHardware(RUNTIME_TARGET_CAMERA);
    CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_CAMERA, 1U, APP_V3_HW_ACTIVE, SYS_OK));
    CHECK(UsbService_Request(2U, USB_SERVICE_START, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_USB) == SYS_OK);
    Test_PollHardware(RUNTIME_TARGET_USB);
    g_hardware.usb_configured = true;
    g_hardware.uvc_present = true;
    Test_PollHardware(RUNTIME_TARGET_USB);
    CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_USB, 2U, APP_V3_HW_ACTIVE, SYS_OK));
    return 0U;
}

static uint32_t Test_FillFrameQueue(AppChannel_t channel)
{
    AppMessage_t filler = {.command_id = 100U};
    uint32_t index;

    owner = channel == APP_CHANNEL_TO_CAMERA ? RUNTIME_TARGET_USB : RUNTIME_TARGET_CAMERA;
    filler.source = owner;
    filler.type = channel == APP_CHANNEL_TO_CAMERA ? APP_MESSAGE_FRAME_CANCEL_REQUEST : APP_MESSAGE_FRAME_OFFER;
    for (index = 0U; index < 4U; ++index)
        CHECK(App_MessagesSend(channel, &filler) == SYS_OK);
    CHECK(App_MessagesSend(channel, &filler) == SYS_ERR_NO_RESOURCE);
    return 0U;
}

static uint32_t Test_FrameTransport(const AppV3Context_t *context, uint32_t scenario)
{
    CameraFrame_t frame;
    uint32_t frame_id, consumed;
    AppMessage_t message = {.type = APP_MESSAGE_FRAME_REQUEST, .source = RUNTIME_TARGET_USB, .command_id = 1U};
    bool pressure = scenario == 71U;
    bool stop_camera = scenario == 72U;
    bool stop_usb = scenario == 74U;

    CHECK(Test_FrameTransportBoot(context) == 0U);
    //权限按当前任务及消息方向判断，不能伪造已登记任务的source字段。
    CHECK(App_MessagesSend(APP_CHANNEL_TO_CAMERA, &message) == SYS_ERR_INVALID_STATE);
    owner = RUNTIME_TARGET_USB;
    CHECK(App_MessagesSend(APP_CHANNEL_TO_USB, &message) == SYS_ERR_NOT_SUPPORTED);
    CHECK(!App_MessagesReceive(APP_CHANNEL_TO_CAMERA, &message));
    notify_fails = true;
    if (pressure)
    {
        CHECK(Test_FillFrameQueue(APP_CHANNEL_TO_CAMERA) == 0U);
        CHECK(UsbService_RequestFrame() == SYS_ERR_NO_RESOURCE);
        Test_PollHardware(RUNTIME_TARGET_CAMERA);
        owner = RUNTIME_TARGET_USB;
    }
    CHECK(UsbService_RequestFrame() == SYS_OK);
    CHECK(UsbService_RequestFrame() == SYS_ERR_BUSY);
    g_hardware.frame_ready = true;
    Test_PollHardware(RUNTIME_TARGET_CAMERA);
    CHECK(g_hardware.frame_acquire_calls == 1U);

    if (scenario == 73U)
    {
        owner = RUNTIME_TARGET_USB;
        CHECK(UsbService_CancelFrameRequest() == SYS_OK);
        Test_PollHardware(RUNTIME_TARGET_USB);
        Test_PollHardware(RUNTIME_TARGET_CAMERA);
        CHECK(g_hardware.frame_lease_releases == 1U);
        Test_PollHardware(RUNTIME_TARGET_CAMERA);
        Test_PollHardware(RUNTIME_TARGET_USB);
        owner = RUNTIME_TARGET_USB;
        CHECK(UsbService_ReadFrame(&frame, &frame_id) == SYS_ERR_INVALID_STATE);
        Test_PollHardware(RUNTIME_TARGET_CAMERA);
        CHECK(CameraService_Request(3U, CAMERA_SERVICE_STOP, 0U) == SYS_OK);
        CHECK(Test_ServiceStep(RUNTIME_TARGET_CAMERA) == SYS_OK);
        Test_PollHardware(RUNTIME_TARGET_CAMERA);
        CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_CAMERA, 3U, APP_V3_HW_READY, SYS_OK));
        return 0U;
    }

    if (pressure)
        CHECK(Test_FillFrameQueue(APP_CHANNEL_TO_USB) == 0U);
    Test_PollHardware(RUNTIME_TARGET_CAMERA);
    Test_PollHardware(RUNTIME_TARGET_USB);
    owner = RUNTIME_TARGET_USB;
    if (pressure)
    {
        CHECK(UsbService_ReadFrame(&frame, &frame_id) == SYS_ERR_BUSY);
        Test_PollHardware(RUNTIME_TARGET_CAMERA);
        Test_PollHardware(RUNTIME_TARGET_USB);
        owner = RUNTIME_TARGET_USB;
    }
    CHECK(UsbService_ReadFrame(&frame, &frame_id) == SYS_OK && frame_id == 1U);
    CHECK(frame.size_bytes == 38400U && frame.data != NULL);

    if (stop_camera)
    {
        owner = RUNTIME_TARGET_CONTROL;
        CHECK(CameraService_Request(3U, CAMERA_SERVICE_STOP, 0U) == SYS_OK);
        CHECK(Test_ServiceStep(RUNTIME_TARGET_CAMERA) == SYS_OK);
        Test_PollHardware(RUNTIME_TARGET_CAMERA);
        CHECK(g_hardware.sensor_stop_calls == 0U && g_hardware.frame_lease_releases == 0U);
        owner = RUNTIME_TARGET_USB;
        //错误代次的RETURN即使从合法任务送来，也不能解除发布的租约。
        message.type = APP_MESSAGE_FRAME_RETURN;
        message.stream_epoch = 2U;
        message.lease_id = 1U;
        CHECK(App_MessagesSend(APP_CHANNEL_TO_CAMERA, &message) == SYS_OK);
        Test_PollHardware(RUNTIME_TARGET_CAMERA);
        CHECK(g_hardware.frame_lease_releases == 0U);
        owner = RUNTIME_TARGET_USB;
    }

    if (stop_usb)
    {
        owner = RUNTIME_TARGET_CONTROL;
        CHECK(UsbService_Request(3U, USB_SERVICE_STOP, 0U) == SYS_OK);
        CHECK(Test_ServiceStep(RUNTIME_TARGET_USB) == SYS_OK);
        Test_PollHardware(RUNTIME_TARGET_USB);
        CHECK(g_hardware.usb_stop_calls == 0U && g_hardware.frame_lease_releases == 0U);
        owner = RUNTIME_TARGET_USB;
        CHECK(UsbService_RequestFrame() == SYS_ERR_INVALID_STATE);
    }

    if (pressure)
        CHECK(Test_FillFrameQueue(APP_CHANNEL_TO_CAMERA) == 0U);
    CHECK(UsbService_ReleaseFrame() == SYS_OK);
    Test_PollHardware(RUNTIME_TARGET_USB);
    if (pressure)
    {
        Test_PollHardware(RUNTIME_TARGET_CAMERA);
        CHECK(g_hardware.frame_lease_releases == 0U);
        Test_PollHardware(RUNTIME_TARGET_USB);
        CHECK(Test_FillFrameQueue(APP_CHANNEL_TO_USB) == 0U);
    }
    Test_PollHardware(RUNTIME_TARGET_CAMERA);
    CHECK(g_hardware.frame_lease_releases == 1U);
    Test_PollHardware(RUNTIME_TARGET_CAMERA);

    if (stop_camera)
    {
        CHECK(AppV3Business_Drain(&consumed) == SYS_OK && consumed == 0U);
        CHECK(g_hardware.sensor_stop_calls == 0U);
    }
    if (pressure)
    {
        Test_PollHardware(RUNTIME_TARGET_USB);
        Test_PollHardware(RUNTIME_TARGET_CAMERA);
        //ACK现在已经入队。填满上行使USB保留消费确认并拒绝下一请求。
        CHECK(Test_FillFrameQueue(APP_CHANNEL_TO_CAMERA) == 0U);
        Test_PollHardware(RUNTIME_TARGET_USB);
        owner = RUNTIME_TARGET_USB;
        CHECK(UsbService_RequestFrame() == SYS_ERR_BUSY);
        Test_PollHardware(RUNTIME_TARGET_CAMERA);
    }
    Test_PollHardware(RUNTIME_TARGET_USB);
    Test_PollHardware(RUNTIME_TARGET_CAMERA);
    if (stop_camera)
        CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_CAMERA, 3U, APP_V3_HW_READY, SYS_OK));
    else
        CHECK(g_hardware.sensor_stop_calls == 0U);
    if (stop_usb)
        CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_USB, 3U, APP_V3_HW_READY, SYS_OK));
    CHECK(g_hardware.frame_lease_releases == 1U);
    return 0U;
}

#if APP_V3_RAW_UVC_TEST
static uint32_t Test_RawUvcTransport(const AppV3Context_t *context, uint32_t scenario)
{
    uint32_t consumed, processes;
    bool submit_failed = scenario == 78U || scenario == 79U;

    CHECK(Test_FrameTransportBoot(context) == 0U);
    g_hardware.frame_ready = true;
    Test_PollHardware(RUNTIME_TARGET_USB);
    Test_PollHardware(RUNTIME_TARGET_CAMERA);
    CHECK(g_hardware.frame_acquire_calls == 0U && g_hardware.raw_submits == 0U);

    g_hardware.raw_can_submit = true;
    if (submit_failed)
        g_hardware.raw_submit_result = scenario == 78U ? SYS_ERR_BUSY : SYS_ERR_IO;
    Test_PollHardware(RUNTIME_TARGET_USB);
    Test_PollHardware(RUNTIME_TARGET_CAMERA);
    Test_PollHardware(RUNTIME_TARGET_CAMERA);
    Test_PollHardware(RUNTIME_TARGET_USB);
    CHECK(g_hardware.raw_submits == 1U && g_hardware.frame_lease_releases == 0U);
    g_hardware.raw_can_submit = false;
    if (submit_failed)
    {
        Test_PollHardware(RUNTIME_TARGET_USB);
        Test_PollHardware(RUNTIME_TARGET_CAMERA);
        CHECK(g_hardware.raw_proof.accepted_id == 0U && g_hardware.frame_lease_releases == 1U);
        return 0U;
    }

    CHECK(g_hardware.raw_proof.accepted_id == 1U && g_hardware.raw_proof.retired_id == 0U);
    if (scenario == 76U)
    {
        CHECK(UsbService_Request(3U, USB_SERVICE_STOP, 0U) == SYS_OK);
        CHECK(Test_ServiceStep(RUNTIME_TARGET_USB) == SYS_OK);
        Test_PollHardware(RUNTIME_TARGET_USB);
        CHECK(g_hardware.usb_cancel_calls == 1U);
        CHECK(g_hardware.usb_stop_calls == 0U && g_hardware.frame_lease_releases == 0U);
    }
    else if (scenario == 77U || scenario == 82U)
    {
        //旧Class消失后，新Class虽然空闲，旧提交仍无退出凭据。
        if (scenario == 77U)
        {
            g_hardware.uvc_present = false;
            g_hardware.usb_configured = false;
            g_hardware.usb_bus_state = USBD_STATE_DEFAULT;
            Test_PollHardware(RUNTIME_TARGET_USB);
        }
        g_hardware.uvc_present = true;
        g_hardware.usb_configured = true;
        g_hardware.usb_bus_state = USBD_STATE_CONFIGURED;
        g_hardware.usb_frame_owned = false;
        g_hardware.raw_can_submit = true;
        //变化完全发生在两轮之间时同样需要以旧提交身份判断。
        Test_PollHardware(RUNTIME_TARGET_USB);
        CHECK(UsbService_Request(3U, USB_SERVICE_RECOVER, 0U) == SYS_OK);
        CHECK(Test_ServiceStep(RUNTIME_TARGET_USB) == SYS_OK);
        g_hardware.now_ms = 1001U;
        Test_PollHardware(RUNTIME_TARGET_USB);
        Test_PollHardware(RUNTIME_TARGET_CAMERA);
        CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_USB, 3U, APP_V3_HW_FAULT, SYS_ERR_TIMEOUT));
        CHECK(g_hardware.raw_proof.retired_id == 0U && g_hardware.raw_submits == 1U);
        CHECK(g_hardware.frame_lease_releases == 0U && g_hardware.usb_stop_calls == 0U);
        return 0U;
    }
    else if (scenario == 80U)
    {
        processes = g_hardware.usb_process_calls;
        g_hardware.usb_bus_state = USBD_STATE_SUSPENDED;
        Test_PollHardware(RUNTIME_TARGET_USB);
        Test_PollHardware(RUNTIME_TARGET_CAMERA);
        CHECK(g_hardware.usb_process_calls == processes && g_hardware.usb_cancel_calls == 0U);
        CHECK(g_hardware.frame_lease_releases == 0U);
        g_hardware.usb_bus_state = USBD_STATE_CONFIGURED;
    }
    else if (scenario == 81U)
    {
        CHECK(CameraService_Request(3U, CAMERA_SERVICE_STOP, 0U) == SYS_OK);
        CHECK(Test_ServiceStep(RUNTIME_TARGET_CAMERA) == SYS_OK);
        Test_PollHardware(RUNTIME_TARGET_CAMERA);
        CHECK(AppV3Business_Drain(&consumed) == SYS_OK && consumed == 0U);
        CHECK(g_hardware.sensor_stop_calls == 0U && g_hardware.frame_lease_releases == 0U);
    }

    //只有该次Submit的正向退出凭据才能触发真实Return。
    g_hardware.raw_proof.retired_id = 1U;
    g_hardware.raw_proof.retired_reason = scenario == 76U ?
        USB_UVC_READER_EXIT_CANCELLED : USB_UVC_READER_EXIT_EOF;
    g_hardware.usb_frame_owned = false;
    Test_PollHardware(RUNTIME_TARGET_USB);
    Test_PollHardware(RUNTIME_TARGET_CAMERA);
    CHECK(g_hardware.frame_lease_releases == 1U && g_hardware.usb_stop_calls == 0U);
    Test_PollHardware(RUNTIME_TARGET_CAMERA);
    Test_PollHardware(RUNTIME_TARGET_USB);
    Test_PollHardware(RUNTIME_TARGET_CAMERA);
    if (scenario == 76U)
        CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_USB, 3U, APP_V3_HW_READY, SYS_OK));
    if (scenario == 81U)
        CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_CAMERA, 3U, APP_V3_HW_READY, SYS_OK));
    CHECK(g_hardware.frame_lease_releases == 1U && g_hardware.raw_submits == 1U);
    return 0U;
}
#endif

static uint32_t Test_CameraHardware(const AppV3Context_t *context)
{
    AppV3Queue_t queue;
    uint32_t consumed;

    CHECK(Test_HardwareBoot(context) == 0U);
    queue = fixture_loops[RUNTIME_TARGET_CAMERA]->queue;
    CHECK(CameraService_Request(1U, CAMERA_SERVICE_START, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_CAMERA) == SYS_OK);
    CHECK(g_hardware.capture_start_calls == 0U);
    Test_PollHardware(RUNTIME_TARGET_CAMERA);
    CHECK(g_hardware.capture_start_calls == 1U);
    Test_PollHardware(RUNTIME_TARGET_CAMERA);
    CHECK(AppV3Business_Drain(&consumed) == SYS_OK && consumed == 0U);
    g_hardware.frame_ready = true;
    g_hardware.camera_completed = 4U;
    g_hardware.camera_dropped = 2U;
    Test_PollHardware(RUNTIME_TARGET_CAMERA);
    CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_CAMERA, 1U, APP_V3_HW_ACTIVE, SYS_OK));
    CHECK(g_hardware.frame_release_calls == 1U && business_events[0].hardware.primary == 4U &&
        business_events[0].hardware.detail == 2U);
    CHECK(CameraService_Request(2U, CAMERA_SERVICE_START, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_CAMERA) == SYS_OK);
    CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_CAMERA, 2U, APP_V3_HW_ACTIVE, SYS_ERR_ALREADY_EXISTS));

    CHECK(CameraService_Request(3U, CAMERA_SERVICE_STOP, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_CAMERA) == SYS_OK);
    g_hardware.camera_stop_result = SYS_ERR_BUSY;
    Test_PollHardware(RUNTIME_TARGET_CAMERA);
    CHECK(g_hardware.sensor_stop_calls == 0U && AppV3Business_Drain(&consumed) == SYS_OK && consumed == 0U);
    g_hardware.camera_stop_result = SYS_OK;
    Test_PollHardware(RUNTIME_TARGET_CAMERA);
    CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_CAMERA, 3U, APP_V3_HW_READY, SYS_OK));
    CHECK(g_hardware.sensor_stop_calls == 1U);

    CHECK(CameraService_Request(4U, CAMERA_SERVICE_START, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_CAMERA) == SYS_OK);
    Test_PollHardware(RUNTIME_TARGET_CAMERA);
    g_hardware.frame_ready = true;
    Test_PollHardware(RUNTIME_TARGET_CAMERA);
    CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_CAMERA, 4U, APP_V3_HW_ACTIVE, SYS_OK));
    owner = RUNTIME_TARGET_CAMERA;
    CHECK(AppV3Queue_Free(queue) == SYS_ERR_BUSY);
    CHECK(queue.index == fixture_loops[RUNTIME_TARGET_CAMERA]->queue.index &&
        queue.generation == fixture_loops[RUNTIME_TARGET_CAMERA]->queue.generation);
    CHECK(g_hardware.capture_init_calls == 1U && g_hardware.sensor_configure_calls == 1U);
    return 0U;
}

static uint32_t Test_CameraStopFailure(const AppV3Context_t *context, bool stale)
{
    CHECK(Test_HardwareBoot(context) == 0U);
    CHECK(CameraService_Request(1U, CAMERA_SERVICE_START, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_CAMERA) == SYS_OK);
    Test_PollHardware(RUNTIME_TARGET_CAMERA);
    if (stale)
        g_hardware.stale_camera_stop = true;
    else
        g_hardware.sensor_stop_result = SYS_ERR_IO;

    //超时回滚保留START首错；假停止序号或Device ERROR均不得报告READY
    g_hardware.now_ms = 3000U;
    Test_PollHardware(RUNTIME_TARGET_CAMERA);
    Test_PollHardware(RUNTIME_TARGET_CAMERA);
    CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_CAMERA, 1U, APP_V3_HW_FAULT, SYS_ERR_TIMEOUT));
    CHECK(g_hardware.sensor_stop_calls == (stale ? 0U : 1U));
    CHECK(CameraService_Request(2U, CAMERA_SERVICE_RECOVER, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_CAMERA) == SYS_OK);
    Test_PollHardware(RUNTIME_TARGET_CAMERA);
    CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_CAMERA, 2U, APP_V3_HW_FAULT,
        stale ? SYS_ERR_PROTOCOL : SYS_ERR_INVALID_STATE));
    CHECK(business_events[1].hardware.first_fault == SYS_ERR_TIMEOUT);
    return 0U;
}

static uint32_t Test_UsbHardware(const AppV3Context_t *context, bool abort_failure)
{
    uint32_t consumed;
    CHECK(Test_HardwareBoot(context) == 0U);
    CHECK(UsbService_Request(1U, USB_SERVICE_START, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_USB) == SYS_OK);
    Test_PollHardware(RUNTIME_TARGET_USB);
    CHECK(g_hardware.usb_start_calls == 1U && g_hardware.uvc_register_calls == 1U);
    g_hardware.usb_configured = true;
    Test_PollHardware(RUNTIME_TARGET_USB);
    CHECK(AppV3Business_Drain(&consumed) == SYS_OK && consumed == 0U);
    g_hardware.uvc_present = true;
    Test_PollHardware(RUNTIME_TARGET_USB);
    CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_USB, 1U, APP_V3_HW_ACTIVE, SYS_OK));
    CHECK(business_events[0].hardware.primary == 0U);

    CHECK(UsbService_Request(2U, USB_SERVICE_STOP, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_USB) == SYS_OK);
    if (abort_failure)
    {
        g_hardware.usb_frame_owned = true;
        Test_PollHardware(RUNTIME_TARGET_USB);
        CHECK(AppV3Business_Drain(&consumed) == SYS_OK && consumed == 0U);
        g_hardware.usb_stream_result = SYS_ERR_IO;
        Test_PollHardware(RUNTIME_TARGET_USB);
        CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_USB, 2U, APP_V3_HW_FAULT, SYS_ERR_IO));
        CHECK(g_hardware.usb_stop_calls == 0U && g_hardware.usb_cancel_calls == 1U);
        //Class上下文不可查时，先前已知道的持有必须继续阻断STOP
        g_hardware.uvc_present = false;
        CHECK(UsbService_Request(3U, USB_SERVICE_RECOVER, 0U) == SYS_OK);
        CHECK(Test_ServiceStep(RUNTIME_TARGET_USB) == SYS_OK);
        Test_PollHardware(RUNTIME_TARGET_USB);
        CHECK(g_hardware.usb_stop_calls == 0U);
        g_hardware.now_ms = 1000U;
        Test_PollHardware(RUNTIME_TARGET_USB);
        CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_USB, 3U, APP_V3_HW_FAULT, SYS_ERR_TIMEOUT));
        return 0U;
    }

    g_hardware.endpoint_busy = true;
    Test_PollHardware(RUNTIME_TARGET_USB);
    CHECK(g_hardware.usb_stop_calls == 1U && AppV3Business_Drain(&consumed) == SYS_OK && consumed == 0U);
    g_hardware.endpoint_busy = false;
    Test_PollHardware(RUNTIME_TARGET_USB);
    CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_USB, 2U, APP_V3_HW_READY, SYS_OK));
    CHECK(g_hardware.usb_stop_calls == 1U);
    CHECK(UsbService_Request(3U, USB_SERVICE_START, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_USB) == SYS_OK);
    Test_PollHardware(RUNTIME_TARGET_USB);
    g_hardware.now_ms = 5000U;
    Test_PollHardware(RUNTIME_TARGET_USB);
    Test_PollHardware(RUNTIME_TARGET_USB);
    CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_USB, 3U, APP_V3_HW_READY, SYS_ERR_TIMEOUT));
    CHECK(g_hardware.uvc_configure_calls == 1U && g_hardware.uvc_register_calls == 1U &&
        g_hardware.usb_start_calls == 2U);
    return 0U;
}

static uint32_t Test_StorageHardware(const AppV3Context_t *context, bool detach)
{
    uint32_t consumed;
    CHECK(Test_HardwareBoot(context) == 0U);
    CHECK(StorageService_Request(1U, STORAGE_SERVICE_START, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_STORAGE) == SYS_OK);
    if (detach)
    {
        g_hardware.mount_result = SYS_ERR_BUSY;
        Test_PollHardware(RUNTIME_TARGET_STORAGE);
        CHECK(AppV3Business_Drain(&consumed) == SYS_OK && consumed == 0U);
        g_hardware.mount_result = SYS_OK;
    }
    Test_PollHardware(RUNTIME_TARGET_STORAGE);
    CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_STORAGE, 1U, APP_V3_HW_ACTIVE, SYS_OK));
    CHECK(g_hardware.storage_owner && !g_hardware.storage_writable &&
        g_hardware.partition == context->storage->partition);
    CHECK(StorageService_Request(2U, STORAGE_SERVICE_HARDWARE_QUERY, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_STORAGE) == SYS_OK);
    Test_PollHardware(RUNTIME_TARGET_STORAGE);
    CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_STORAGE, 2U, APP_V3_HW_ACTIVE, SYS_OK));
    CHECK(business_events[1].hardware.primary == 1024U && business_events[1].hardware.detail == 512U);

    if (detach)
    {
        g_hardware.card_present = false;
        Test_PollHardware(RUNTIME_TARGET_STORAGE);
        g_hardware.unmount_result = SYS_ERR_IO;
        CHECK(StorageService_Request(3U, STORAGE_SERVICE_RECOVER, 0U) == SYS_OK);
        CHECK(Test_ServiceStep(RUNTIME_TARGET_STORAGE) == SYS_OK);
        Test_PollHardware(RUNTIME_TARGET_STORAGE);
        CHECK(g_hardware.storage_owner && g_hardware.recover_calls == 0U);
        Test_PollHardware(RUNTIME_TARGET_STORAGE);
        CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_STORAGE, 3U, APP_V3_HW_READY, SYS_OK));
        CHECK(!g_hardware.storage_owner && g_hardware.recover_calls == 1U &&
            business_events[2].hardware.first_fault == SYS_ERR_NOT_FOUND);
        return 0U;
    }

    g_hardware.storage.open_files = 1U;
    CHECK(StorageService_Request(3U, STORAGE_SERVICE_STOP, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_STORAGE) == SYS_OK);
    Test_PollHardware(RUNTIME_TARGET_STORAGE);
    CHECK(g_hardware.unmount_calls == 0U && g_hardware.storage_owner);
    g_hardware.storage.open_files = 0U;
    Test_PollHardware(RUNTIME_TARGET_STORAGE);
    CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_STORAGE, 3U, APP_V3_HW_READY, SYS_OK));
    CHECK(!g_hardware.storage_owner && g_hardware.unmount_calls == 1U);
    CHECK(StorageService_Request(4U, STORAGE_SERVICE_START, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_STORAGE) == SYS_OK);
    Test_PollHardware(RUNTIME_TARGET_STORAGE);
    CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_STORAGE, 4U, APP_V3_HW_ACTIVE, SYS_OK));
    CHECK(g_hardware.mount_calls == 2U);
    return 0U;
}

//失联与停止失败是独立事实；RECOVER必须重新获得实际停止证明
static uint32_t Test_UsbDisconnect(const AppV3Context_t *context)
{
    CHECK(Test_HardwareBoot(context) == 0U);
    CHECK(UsbService_Request(1U, USB_SERVICE_START, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_USB) == SYS_OK);
    Test_PollHardware(RUNTIME_TARGET_USB);
    g_hardware.usb_configured = true;
    g_hardware.uvc_present = true;
    Test_PollHardware(RUNTIME_TARGET_USB);
    CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_USB, 1U, APP_V3_HW_ACTIVE, SYS_OK));
    g_hardware.usb_configured = false;
    Test_PollHardware(RUNTIME_TARGET_USB);
    CHECK(UsbService_Request(2U, USB_SERVICE_HARDWARE_QUERY, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_USB) == SYS_OK);
    CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_USB, 2U, APP_V3_HW_FAULT, SYS_OK));
    CHECK(business_events[1].hardware.first_fault == SYS_ERR_IO);
    g_hardware.usb_stop_result = SYS_ERR_IO;
    CHECK(UsbService_Request(3U, USB_SERVICE_RECOVER, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_USB) == SYS_OK);
    Test_PollHardware(RUNTIME_TARGET_USB);
    CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_USB, 3U, APP_V3_HW_FAULT, SYS_ERR_IO));
    g_hardware.usb_stop_result = SYS_OK;
    CHECK(UsbService_Request(4U, USB_SERVICE_RECOVER, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_USB) == SYS_OK);
    Test_PollHardware(RUNTIME_TARGET_USB);
    CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_USB, 4U, APP_V3_HW_READY, SYS_OK));
    CHECK(g_hardware.usb_stop_calls == 2U);
    return 0U;
}

//首帧尚未归还时禁止停止媒体和Sensor；归还后以原始IO终结START
static uint32_t Test_CameraFrameReleaseFailure(const AppV3Context_t *context)
{
    uint32_t consumed;

    CHECK(Test_HardwareBoot(context) == 0U);
    CHECK(CameraService_Request(1U, CAMERA_SERVICE_START, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_CAMERA) == SYS_OK);
    Test_PollHardware(RUNTIME_TARGET_CAMERA);
    g_hardware.frame_release_result = SYS_ERR_IO;
    g_hardware.frame_ready = true;
    Test_PollHardware(RUNTIME_TARGET_CAMERA);
    g_hardware.frame_release_result = SYS_ERR_BUSY;
    Test_PollHardware(RUNTIME_TARGET_CAMERA);
    CHECK(AppV3Business_Drain(&consumed) == SYS_OK && consumed == 0U);
    CHECK(g_hardware.capture_stop_calls == 0U && g_hardware.sensor_stop_calls == 0U);
    g_hardware.frame_release_result = SYS_OK;
    Test_PollHardware(RUNTIME_TARGET_CAMERA);
    CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_CAMERA, 1U, APP_V3_HW_READY, SYS_ERR_IO));
    CHECK(g_hardware.frame_release_calls == 3U && g_hardware.capture_stop_calls == 1U &&
        g_hardware.sensor_stop_calls == 1U);
    return 0U;
}

//已经提交Mount但仍有IDMA活动时，只重新查询，不重复挂载
static uint32_t Test_StorageMountFacts(const AppV3Context_t *context)
{
    uint32_t consumed;

    CHECK(Test_HardwareBoot(context) == 0U);
    CHECK(StorageService_Request(1U, STORAGE_SERVICE_START, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_STORAGE) == SYS_OK);
    g_hardware.storage_busy = true;
    Test_PollHardware(RUNTIME_TARGET_STORAGE);
    Test_PollHardware(RUNTIME_TARGET_STORAGE);
    CHECK(g_hardware.mount_calls == 1U && AppV3Business_Drain(&consumed) == SYS_OK && consumed == 0U);
    g_hardware.storage_busy = false;
    Test_PollHardware(RUNTIME_TARGET_STORAGE);
    CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_STORAGE, 1U, APP_V3_HW_ACTIVE, SYS_OK));
    CHECK(g_hardware.mount_calls == 1U && g_hardware.storage_owner);
    return 0U;
}

//业务队列满时真实ACK仍保留，IPC只能按原编号领取一次
static uint32_t Test_HardwareReplyBackpressure(const AppV3Context_t *context)
{
    AppV3ServiceEvent_t event;
    uint32_t command_id, consumed;

    CHECK(Test_StartBusiness(context) == 0U);
    for (command_id = 1U; command_id <= 4U; ++command_id)
        CHECK(UsbService_Request(command_id, USB_SERVICE_QUERY, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_USB) == SYS_OK);
    owner = RUNTIME_TARGET_IPC;
    CHECK(StorageService_Request(6U, STORAGE_SERVICE_START, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_STORAGE) == SYS_OK);
    Test_PollHardware(RUNTIME_TARGET_STORAGE);
    owner = RUNTIME_TARGET_IPC;
    CHECK(AppV3Business_TakeResult(RUNTIME_TARGET_STORAGE, 6U, &event) == SYS_ERR_BUSY);
    owner = RUNTIME_TARGET_CONTROL;
    CHECK(AppV3Business_Drain(&consumed) == SYS_OK && consumed == 4U);
    CHECK(StorageService_Request(1U, STORAGE_SERVICE_QUERY, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_STORAGE) == SYS_OK);
    CHECK(AppV3Business_Drain(&consumed) == SYS_OK && consumed == 2U);
    owner = RUNTIME_TARGET_IPC;
    CHECK(AppV3Business_TakeResult(RUNTIME_TARGET_STORAGE, 6U, &event) == SYS_OK &&
        event.real_hardware && event.hardware.state == APP_V3_HW_ACTIVE && event.result == SYS_OK);
    CHECK(AppV3Business_TakeResult(RUNTIME_TARGET_STORAGE, 6U, &event) == SYS_ERR_NOT_FOUND);
    return 0U;
}

//记录测试夹具中的终结身份和停止次数，供冻结负对照复核
//通过现有Service命令验证健康Suspend和真实失联的边界
static uint32_t Test_UsbSuspend(const AppV3Context_t *context, uint32_t scenario)
{
    uint32_t process_calls, before;
    uint32_t observation_index;

    CHECK(Test_HardwareBoot(context) == 0U);
    CHECK(UsbService_Request(1U, USB_SERVICE_START, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_USB) == SYS_OK);
    Test_PollHardware(RUNTIME_TARGET_USB);
    g_hardware.usb_configured = true;
    g_hardware.uvc_present = true;
    Test_PollHardware(RUNTIME_TARGET_USB);
    CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_USB, 1U, APP_V3_HW_ACTIVE, SYS_OK));

    //模拟五分钟内主机未Resume，USB仍占用原资源，不推进UVC
    process_calls = g_hardware.usb_process_calls;
    g_hardware.usb_configured = false;
    g_hardware.usb_bus_state = USBD_STATE_SUSPENDED;
    g_hardware.usb_previous_state = USBD_STATE_CONFIGURED;
    for (observation_index = 1U; observation_index <= 5U; ++observation_index)
    {
        g_hardware.now_ms = observation_index * 60000U;
        Test_PollHardware(RUNTIME_TARGET_USB);
    }
    CHECK(g_hardware.usb_process_calls == process_calls && g_hardware.usb_stop_calls == 0U);
    CHECK(UsbService_Request(2U, USB_SERVICE_HARDWARE_QUERY, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_USB) == SYS_OK);
    CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_USB, 2U, APP_V3_HW_ACTIVE, SYS_OK));
    CHECK((business_events[1].hardware.flags & 1U) == 0U &&
        business_events[1].hardware.first_fault == SYS_OK);

    if (scenario == 64U)
    {
        //显式STOP仍通过原设备清理路径
        CHECK(UsbService_Request(3U, USB_SERVICE_STOP, 0U) == SYS_OK);
        CHECK(Test_ServiceStep(RUNTIME_TARGET_USB) == SYS_OK);
        Test_PollHardware(RUNTIME_TARGET_USB);
        CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_USB, 3U, APP_V3_HW_READY, SYS_OK));
        CHECK(g_hardware.usb_stop_calls == 1U && (business_events[2].hardware.flags & 2U) != 0U);
        return 0U;
    }

    if (scenario == 63U)
    {
        //只有真实CONFIGURED重新出现，才恢复正常UVC推进
        g_hardware.usb_configured = true;
        g_hardware.usb_bus_state = USBD_STATE_CONFIGURED;
    }
    else if (scenario == 65U)
        g_hardware.usb_result = SYS_ERR_IO;
    else if (scenario == 66U)
        g_hardware.usb_bus_state = USBD_STATE_DEFAULT;
    else if (scenario == 67U)
        g_hardware.usb_bus_state = USBD_STATE_ADDRESSED;
    else if (scenario == 68U)
        g_hardware.usb_core_stop_required = true;
    else
        g_hardware.usb_previous_state = USBD_STATE_ADDRESSED;

    before = g_hardware.usb_process_calls;
    Test_PollHardware(RUNTIME_TARGET_USB);
    CHECK(UsbService_Request(3U, USB_SERVICE_HARDWARE_QUERY, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_USB) == SYS_OK);
    if (scenario == 63U)
    {
        CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_USB, 3U, APP_V3_HW_ACTIVE, SYS_OK));
        CHECK(business_events[2].hardware.first_fault == SYS_OK &&
            (business_events[2].hardware.flags & 1U) != 0U && g_hardware.usb_process_calls == before + 1U);
    }
    else
    {
        CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_USB, 3U, APP_V3_HW_FAULT, SYS_OK));
        CHECK(business_events[2].hardware.first_fault == SYS_ERR_IO);
    }
    CHECK(g_hardware.usb_stop_calls == 0U);
    return 0U;
}

static void Test_TraceUsbRollback(void)
{
    const AppV3ServiceEvent_t *event = &business_events[business_event_count - 1U];
    g_trace[0][0] = event->command_id;
    g_trace[0][1] = (uint32_t)event->hardware.state;
    g_trace[0][2] = (uint32_t)event->result;
    g_trace[0][3] = (uint32_t)event->hardware.first_fault;
    g_trace[0][4] = g_hardware.usb_stop_calls;
    g_trace[0][5] = g_hardware.uvc_register_calls;
    g_trace[0][6] = g_hardware.usb_core_stop_required ? 1U : 0U;
    g_trace[0][7] = g_hardware.usb_start_calls;
    g_trace_count = 1U;
}

//描述符配置失败尚未进入Core，不需要STOP，配置可重新尝试
static uint32_t Test_UsbConfigurationFailure(const AppV3Context_t *context)
{
    CHECK(Test_HardwareBoot(context) == 0U);
    g_hardware.usb_configure_result = SYS_ERR_NOT_SUPPORTED;
    CHECK(UsbService_Request(1U, USB_SERVICE_START, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_USB) == SYS_OK);
    Test_PollHardware(RUNTIME_TARGET_USB);
    Test_PollHardware(RUNTIME_TARGET_USB);
    CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_USB, 1U, APP_V3_HW_READY, SYS_ERR_NOT_SUPPORTED));
    CHECK(business_events[0].hardware.first_fault == SYS_ERR_NOT_SUPPORTED);
    CHECK(g_hardware.uvc_register_calls == 0U && g_hardware.usb_stop_calls == 0U);

    g_hardware.usb_configure_result = SYS_OK;
    CHECK(UsbService_Request(2U, USB_SERVICE_START, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_USB) == SYS_OK);
    Test_PollHardware(RUNTIME_TARGET_USB);
    g_hardware.usb_configured = true;
    g_hardware.uvc_present = true;
    Test_PollHardware(RUNTIME_TARGET_USB);
    CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_USB, 2U, APP_V3_HW_ACTIVE, SYS_OK));
    CHECK(g_hardware.uvc_configure_calls == 2U && g_hardware.uvc_register_calls == 1U);
    return 0U;
}

//注册部分失败或FIFO规划失败均可能留下Core停止义务
static uint32_t Test_UsbRegisterRollback(const AppV3Context_t *context, bool plan_failure)
{
    SysResult_t original_error = plan_failure ? SYS_ERR_TIMEOUT : SYS_ERR_IO;
    uint32_t consumed;

    CHECK(Test_HardwareBoot(context) == 0U);
    if (plan_failure)
        g_hardware.usb_plan_result = original_error;
    else
    {
        g_hardware.usb_register_result = original_error;
        g_hardware.usb_register_partial = true;
    }
    CHECK(UsbService_Request(11U, USB_SERVICE_START, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_USB) == SYS_OK);
    Test_PollHardware(RUNTIME_TARGET_USB);
    CHECK(g_hardware.usb_core_stop_required && g_hardware.usb_start_calls == 0U &&
        g_hardware.usb_plan_calls == 1U);

    //STOP失败不能因Configured=false或Class不存在被当成完成
    g_hardware.usb_stop_result = plan_failure ? SYS_ERR_BUSY : SYS_ERR_IO;
    Test_PollHardware(RUNTIME_TARGET_USB);
    if (plan_failure)
    {
        CHECK(AppV3Business_Drain(&consumed) == SYS_OK);
        if (consumed != 0U)
        {
            Test_TraceUsbRollback();
            CHECK(consumed == 0U);
        }
        g_hardware.usb_stop_result = SYS_ERR_TIMEOUT;
        Test_PollHardware(RUNTIME_TARGET_USB);
    }
    CHECK(AppV3Business_Drain(&consumed) == SYS_OK && consumed == 1U && business_event_count == 1U);
    Test_TraceUsbRollback();
    CHECK(business_events[0].command_id == 11U && business_events[0].result == original_error &&
        business_events[0].hardware.first_fault == original_error);
    CHECK(business_events[0].hardware.state == APP_V3_HW_FAULT &&
        g_hardware.usb_core_stop_required && g_hardware.usb_stop_calls == (plan_failure ? 2U : 1U));

    CHECK(UsbService_Request(12U, USB_SERVICE_RECOVER, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_USB) == SYS_OK);
    g_hardware.usb_stop_result = SYS_ERR_IO;
    Test_PollHardware(RUNTIME_TARGET_USB);
    CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_USB, 12U, APP_V3_HW_FAULT, SYS_ERR_IO));
    CHECK(business_events[1].hardware.first_fault == original_error && g_hardware.usb_core_stop_required);

    CHECK(UsbService_Request(13U, USB_SERVICE_RECOVER, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_USB) == SYS_OK);
    g_hardware.usb_stop_result = SYS_OK;
    Test_PollHardware(RUNTIME_TARGET_USB);
    CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_USB, 13U, APP_V3_HW_READY, SYS_OK));
    CHECK(!g_hardware.usb_core_stop_required && business_events[2].hardware.first_fault == original_error);

    g_hardware.usb_register_result = SYS_OK;
    g_hardware.usb_plan_result = SYS_OK;
    CHECK(UsbService_Request(14U, USB_SERVICE_START, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_USB) == SYS_OK);
    Test_PollHardware(RUNTIME_TARGET_USB);
    g_hardware.usb_configured = true;
    g_hardware.uvc_present = true;
    Test_PollHardware(RUNTIME_TARGET_USB);
    CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_USB, 14U, APP_V3_HW_ACTIVE, SYS_OK));
    CHECK(g_hardware.uvc_configure_calls == 1U && g_hardware.uvc_register_calls == 2U &&
        g_hardware.usb_start_calls == 1U);
    return 0U;
}

//Control满时原START FAULT不能丢失或被失败后的QUERY覆盖
static uint32_t Test_UsbRegisterResultBackpressure(const AppV3Context_t *context)
{
    AppV3ServiceEvent_t event;
    uint32_t consumed, command_index;

    CHECK(Test_StartBusiness(context) == 0U);
    for (command_index = 1U; command_index <= 4U; ++command_index)
        CHECK(CameraService_Request(command_index, CAMERA_SERVICE_QUERY, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_CAMERA) == SYS_OK);
    g_hardware.usb_plan_result = SYS_ERR_IO;
    g_hardware.usb_stop_result = SYS_ERR_TIMEOUT;
    owner = RUNTIME_TARGET_IPC;
    CHECK(UsbService_Request(37U, USB_SERVICE_START, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_USB) == SYS_OK);
    Test_PollHardware(RUNTIME_TARGET_USB);
    Test_PollHardware(RUNTIME_TARGET_USB);

    owner = RUNTIME_TARGET_IPC;
    CHECK(AppV3Business_TakeResult(RUNTIME_TARGET_USB, 37U, &event) == SYS_ERR_BUSY);
    owner = RUNTIME_TARGET_CONTROL;
    CHECK(AppV3Business_Drain(&consumed) == SYS_OK && consumed == 4U);
    CHECK(UsbService_Request(1U, USB_SERVICE_HARDWARE_QUERY, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_USB) == SYS_OK);
    CHECK(AppV3Business_Drain(&consumed) == SYS_OK && consumed == 2U);
    owner = RUNTIME_TARGET_IPC;
    CHECK(AppV3Business_TakeResult(RUNTIME_TARGET_USB, 37U, &event) == SYS_OK &&
        event.requester == RUNTIME_TARGET_IPC && event.service == RUNTIME_TARGET_USB &&
        event.command_id == 37U && event.sequence == 1U && event.real_hardware &&
        event.result == SYS_ERR_IO && event.hardware.first_fault == SYS_ERR_IO);
    CHECK(event.hardware.state == APP_V3_HW_FAULT && g_hardware.usb_core_stop_required &&
        g_hardware.usb_stop_calls == 1U);
    CHECK(AppV3Business_TakeResult(RUNTIME_TARGET_USB, 37U, &event) == SYS_ERR_NOT_FOUND);
    return 0U;
}

#if APP_V3_BOARD_SMOKE != APP_V3_BOARD_SMOKE_OFF
//构造公共业务队列实际允许的结果，核验隔离和迟到过滤
static SysResult_t Test_QueueBoardEvent(RuntimeEventTarget_t service, uint32_t command_id,
    bool hardware, RuntimeEventTarget_t requester)
{
    AppMessage_t message =
    {
        .type = APP_MESSAGE_ACK,
        .source = service,
        .command_id = command_id,
        .stream_epoch = 1U,
        .timestamp_ms = requester,
        .frame_id = hardware ? APP_V3_HW_ACTIVE : 0U,
        .frame = {.size_bytes = hardware ? APP_V3_HARDWARE_RESULT_TAG : APP_V3_SERVICE_RESULT_TAG}
    };
    SysResult_t result;

    owner = service;
    result = App_MessagesSend(APP_CHANNEL_CONTROL, &message);
    owner = RUNTIME_TARGET_CONTROL;
    return result;
}

//完成选中服务的本次操作；Control只在返回后消费业务队列
static uint32_t Test_CompleteBoardOperation(RuntimeEventTarget_t service, uint32_t step)
{
    if (step == 0U && service == RUNTIME_TARGET_CAMERA)
    {
        g_hardware.frame_ready = true;
        g_hardware.camera_completed = 1U;
    }
    if (step == 0U && service == RUNTIME_TARGET_USB)
    {
        g_hardware.usb_configured = true;
        g_hardware.uvc_present = true;
    }
    if (step == 2U && board_scenario == 56U)
    {
        g_hardware.sensor_stop_result = SYS_ERR_IO;
        g_hardware.usb_stop_result = SYS_ERR_IO;
        g_hardware.unmount_result = SYS_ERR_IO;
    }
    CHECK(Test_ServiceStep(service) == SYS_OK);
    Test_PollHardware(service);
    Test_PollHardware(service);
    return 0U;
}

//在真实Control入口的等待点调度选中的Service，保留原BOOT与PubSub路径
static void Test_BoardWait(void)
{
    RuntimeEventTarget_t service = g_app_v3_board_smoke.service;
    AppV3BoardSmokeState_t state = g_app_v3_board_smoke.state;
    uint32_t step = g_app_v3_board_smoke.step;

    ++waited;
    if (waited == 1U)
    {
        if (state != APP_V3_SMOKE_IDLE || AppV3_BusinessReady())
            g_failure = __LINE__;
        if (board_scenario == 57U)
            test_tick += pdMS_TO_TICKS(1000U);
        else if (Test_StartBusiness(AppV3_GetContext()) != 0U)
            g_failure = __LINE__;
        if (board_scenario == 54U)
            reject_next_queue_send = true;
        return;
    }
    if (state == APP_V3_SMOKE_COMPLETE || state == APP_V3_SMOKE_FAILED ||
        board_scenario == 57U || waited > 12U)
        longjmp(task_exit, 1);

    //先越过测试截止时间，再让原START完成，迟到结果不得恢复脚本
    if (board_scenario == 55U && waited == 2U)
    {
        if (state != APP_V3_SMOKE_WAIT || step != 0U)
            g_failure = __LINE__;
        test_tick += pdMS_TO_TICKS(APP_V3_BOARD_SMOKE_TIMEOUT_MS);
        if (Test_CompleteBoardOperation(service, step) != 0U)
            g_failure = __LINE__;
        return;
    }
    if (state == APP_V3_SMOKE_TIMED_OUT)
        longjmp(task_exit, 1);

    if (board_scenario == 54U && waited == 2U)
    {
        //一次入队失败时保持同一步；下一轮才允许以原编号重试
        if (state != APP_V3_SMOKE_SUBMIT || step != 0U || rejected_queue_sends != 1U)
            g_failure = __LINE__;
        return;
    }
    if (board_scenario == 54U && waited == 3U)
    {
        RuntimeEventTarget_t other = service == RUNTIME_TARGET_CAMERA ? RUNTIME_TARGET_USB : RUNTIME_TARGET_CAMERA;
        uint32_t expected_id = APP_V3_BOARD_SMOKE_FIRST_ID;
        if (state != APP_V3_SMOKE_WAIT ||
            Test_QueueBoardEvent(other, expected_id, true, RUNTIME_TARGET_CONTROL) != SYS_OK ||
            Test_QueueBoardEvent(service, expected_id, false, RUNTIME_TARGET_CONTROL) != SYS_OK ||
            Test_QueueBoardEvent(service, expected_id + 1U, true, RUNTIME_TARGET_CONTROL) != SYS_OK)
            g_failure = __LINE__;
        return;
    }
#if APP_V3_BOARD_SMOKE == APP_V3_BOARD_SMOKE_USB
    if (state == APP_V3_SMOKE_OBSERVE)
    {
        UBaseType_t capacity, space;

        //边界前一Tick仍不能入队STOP，避免仅凭尚未调用硬件判定队列为空
        if (step != 2U || g_app_v3_board_smoke.received != 2U || g_hardware.usb_stop_calls != 0U ||
            AppV3Queue_Query(fixture_loops[RUNTIME_TARGET_USB]->queue, &capacity, &space) != SYS_OK ||
            space != capacity || usb_observe_polls >= 2U)
            g_failure = __LINE__;
        test_tick += usb_observe_polls == 0U ? pdMS_TO_TICKS(APP_V3_BOARD_SMOKE_USB_OBSERVE_MS) - 1U : 1U;
        ++usb_observe_polls;
        return;
    }
#endif
    if (state != APP_V3_SMOKE_WAIT || g_app_v3_board_smoke.received != step ||
        Test_CompleteBoardOperation(service, step) != 0U)
    {
        g_failure = __LINE__;
        longjmp(task_exit, 1);
    }
}
#endif

#if APP_V3_BOARD_SMOKE != APP_V3_BOARD_SMOKE_OFF
//用内核队列和真实Service完成测试入口的正反对照
static uint32_t Test_BoardSmoke(uint32_t scenario)
{
#if APP_V3_BOARD_SMOKE == APP_V3_BOARD_SMOKE_CAMERA
    const RuntimeEventTarget_t target = RUNTIME_TARGET_CAMERA;
#elif APP_V3_BOARD_SMOKE == APP_V3_BOARD_SMOKE_USB
    const RuntimeEventTarget_t target = RUNTIME_TARGET_USB;
#else
    const RuntimeEventTarget_t target = RUNTIME_TARGET_STORAGE;
#endif
    uint32_t step, expected_results = APP_V3_BOARD_SMOKE_STEPS;
    CHECK(ControlTask_Create() == SYS_OK);
    scheduler = taskSCHEDULER_RUNNING;
    board_scenario = scenario;
    notify_fails = true;
    if (setjmp(task_exit) == 0)
        scheduled_entry(scheduled_argument);
    CHECK(g_failure == 0U);
    if (scenario == 57U)
    {
        CHECK(g_app_v3_board_smoke.state == APP_V3_SMOKE_IDLE && published.result == SYS_ERR_TIMEOUT);
        CHECK(g_hardware.capture_start_calls == 0U && g_hardware.usb_start_calls == 0U &&
            g_hardware.mount_calls == 0U);
        return 0U;
    }
    CHECK(g_app_v3_board_smoke.service == target);
    CHECK(g_hardware.capture_start_calls == (target == RUNTIME_TARGET_CAMERA ? 1U : 0U));
    CHECK(g_hardware.usb_start_calls == (target == RUNTIME_TARGET_USB ? 1U : 0U));
    CHECK(g_hardware.mount_calls == (target == RUNTIME_TARGET_STORAGE ? 1U : 0U));
    CHECK(!g_hardware.storage_writable);
    if (scenario == 55U)
    {
        CHECK(g_app_v3_board_smoke.state == APP_V3_SMOKE_TIMED_OUT &&
            g_app_v3_board_smoke.result == SYS_ERR_TIMEOUT && g_app_v3_board_smoke.received == 0U);
        CHECK(g_hardware.capture_stop_calls == 0U && g_hardware.usb_stop_calls == 0U &&
            g_hardware.unmount_calls == 0U);
        return 0U;
    }
    if (scenario == 56U)
    {
        expected_results = 3U;
        CHECK(g_app_v3_board_smoke.state == APP_V3_SMOKE_FAILED &&
            g_app_v3_board_smoke.result == SYS_ERR_IO && g_app_v3_board_smoke.step == 2U);
        CHECK(g_app_v3_board_smoke.events[2].hardware.state == APP_V3_HW_FAULT &&
            g_app_v3_board_smoke.events[2].hardware.first_fault == SYS_ERR_IO);
    }
    else
    {
        CHECK(g_app_v3_board_smoke.state == APP_V3_SMOKE_COMPLETE &&
            g_app_v3_board_smoke.result == SYS_OK && g_app_v3_board_smoke.step == APP_V3_BOARD_SMOKE_STEPS);
        if (target == RUNTIME_TARGET_CAMERA)
            CHECK(g_hardware.frame_release_calls == 1U && g_hardware.sensor_stop_calls == 1U);
        if (target == RUNTIME_TARGET_USB)
            CHECK(g_hardware.usb_stop_calls == 1U && !g_hardware.usb_configured);
        if (target == RUNTIME_TARGET_STORAGE)
            CHECK(g_hardware.unmount_calls == 1U && !g_hardware.storage_owner &&
                g_app_v3_board_smoke.events[1].hardware.primary == 1024U);
    }

#if APP_V3_BOARD_SMOKE == APP_V3_BOARD_SMOKE_USB
    //正常与STOP故障都必须先完成观察窗口，截止点随后走原STOP路径
    CHECK(usb_observe_polls == 2U);
#endif
    //验证真实结果的身份、顺序和唯一交付，外部噪声不占用测试快照
    CHECK(g_app_v3_board_smoke.received == expected_results);
    for (step = 0U; step < expected_results; ++step)
    {
        const volatile AppV3ServiceEvent_t *event = &g_app_v3_board_smoke.events[step];
        CHECK(event->service == target && event->requester == RUNTIME_TARGET_CONTROL &&
            event->command_id == APP_V3_BOARD_SMOKE_FIRST_ID + step && event->sequence == step + 1U &&
            event->real_hardware);
    }
    return 0U;
}
#endif

#if APP_V3_BOARD_STRESS != APP_V3_BOARD_STRESS_OFF
//验证Control只在测试终结读取栈水位，实际栈扫描留给实板
bool App_EventsReadStackWatermarks(UBaseType_t remaining_words[RUNTIME_TARGET_COUNT])
{
    uint32_t target_index;

    if (owner != RUNTIME_TARGET_CONTROL)
        return false;
    for (target_index = 0U; target_index < RUNTIME_TARGET_COUNT; ++target_index)
        remaining_words[target_index] = 128U + target_index;
    return true;
}

#if APP_V3_BOARD_STRESS == APP_V3_BOARD_STRESS_RECOVERY
//在两个操作窗口内分别模拟拔除与复接，由真实Service推进FAULT
static void Test_StressDetach(RuntimeEventTarget_t service, uint32_t step)
{
    if (step == 2U && board_scenario != 59U)
    {
        if (service == RUNTIME_TARGET_USB)
            g_hardware.usb_configured = false;
        else
            g_hardware.card_present = false;
        Test_PollHardware(service);
    }
    if (step == 3U && service == RUNTIME_TARGET_STORAGE)
    {
        g_hardware.card_present = true;
        g_hardware.unmount_result = SYS_ERR_IO;
        g_hardware.recover_result = board_scenario == 60U ? SYS_ERR_IO : SYS_OK;
    }
    if (step == 3U && service == RUNTIME_TARGET_USB && board_scenario == 60U)
        g_hardware.usb_stop_result = SYS_ERR_IO;
}
#endif

//为实板脚本提供可控时间和外设事实，仍经过原Control、队列、Service和PubSub
static void Test_StressWait(void)
{
    RuntimeEventTarget_t service = g_app_v3_board_smoke.service;
    AppV3BoardSmokeState_t state = g_app_v3_board_smoke.state;
    uint32_t step = g_app_v3_board_smoke.step;

    ++waited;
    if (waited == 1U)
    {
        if (state != APP_V3_SMOKE_IDLE || Test_StartBusiness(AppV3_GetContext()) != 0U)
            g_failure = __LINE__;
        return;
    }
    if (state == APP_V3_SMOKE_COMPLETE || state == APP_V3_SMOKE_FAILED ||
        state == APP_V3_SMOKE_TIMED_OUT || waited > APP_V3_BOARD_SMOKE_STEPS * 3U + 12U)
        longjmp(task_exit, 1);

    if (state == APP_V3_SMOKE_OBSERVE)
    {
        UBaseType_t capacity, space;

        //观察时下一条命令必须尚未入队
        if (AppV3Queue_Query(fixture_loops[service]->queue, &capacity, &space) != SYS_OK ||
            space != capacity || g_app_v3_board_smoke.received != step)
            g_failure = __LINE__;
#if APP_V3_BOARD_STRESS == APP_V3_BOARD_STRESS_RECOVERY
        Test_StressDetach(service, step);
        test_tick += pdMS_TO_TICKS(APP_V3_BOARD_STRESS_OPERATOR_MS);
#else
#if APP_V3_BOARD_SMOKE == APP_V3_BOARD_SMOKE_USB
        if (board_scenario == 61U || board_scenario == 62U)
        {
            //分别注入失去配置和Core IO，之后恢复Core夹具结果，让STOP正常完成
            g_hardware.usb_configured = board_scenario == 62U;
            g_hardware.usb_result = board_scenario == 62U ? SYS_ERR_IO : SYS_OK;
            g_hardware.now_ms = 123U;
            Test_PollHardware(service);
            g_hardware.usb_result = SYS_OK;
        }
#endif
        test_tick += pdMS_TO_TICKS(APP_V3_BOARD_STRESS_SOAK_MS);
#endif
        return;
    }
    if (state != APP_V3_SMOKE_WAIT || g_app_v3_board_smoke.received != step)
    {
        g_failure = __LINE__;
        longjmp(task_exit, 1);
    }

#if APP_V3_BOARD_STRESS == APP_V3_BOARD_STRESS_RECOVERY
    if (step == 4U && service == RUNTIME_TARGET_STORAGE)
        g_hardware.unmount_result = SYS_OK;
    if (Test_CompleteBoardOperation(service, step == 4U ? 0U : step) != 0U)
        g_failure = __LINE__;
#else
    if (board_scenario == 59U && step == 6U)
    {
        g_hardware.sensor_stop_result = SYS_ERR_IO;
        g_hardware.usb_stop_result = SYS_ERR_IO;
        g_hardware.unmount_result = SYS_ERR_IO;
    }
    if (Test_CompleteBoardOperation(service, step % APP_V3_BOARD_SMOKE_CYCLE_STEPS) != 0U)
        g_failure = __LINE__;
#endif
}

static uint32_t Test_BoardStress(uint32_t scenario)
{
    uint32_t step, expected_results = APP_V3_BOARD_SMOKE_STEPS;
    CHECK(ControlTask_Create() == SYS_OK);
    scheduler = taskSCHEDULER_RUNNING;
    board_scenario = scenario;
    notify_fails = true;
    if (setjmp(task_exit) == 0)
        scheduled_entry(scheduled_argument);
    //保留脚本停在哪一步，避免外层断言覆盖夹具首错
    g_trace_count = 1U;
    g_trace[0][0] = g_failure;
    g_trace[0][1] = waited;
    g_trace[0][2] = g_app_v3_board_smoke.received;
    g_trace[0][3] = g_app_v3_board_smoke.state;
    g_trace[0][4] = g_app_v3_board_smoke.step;
    g_trace[0][5] = (uint32_t)g_app_v3_board_smoke.result;
    g_trace[0][6] = g_app_v3_board_smoke.stack_sampled;
    g_trace[0][7] = (uint32_t)g_app_v3_board_smoke.events[g_app_v3_board_smoke.received == 0U ?
        0U : g_app_v3_board_smoke.received - 1U].result;
    CHECK(g_failure == 0U && g_app_v3_board_smoke.stack_sampled);
    for (step = 0U; step < RUNTIME_TARGET_COUNT; ++step)
        CHECK(g_app_v3_board_smoke.stack_remaining_words[step] == 128U + step);

    if (scenario == 58U)
    {
        CHECK(g_app_v3_board_smoke.state == APP_V3_SMOKE_COMPLETE &&
            g_app_v3_board_smoke.result == SYS_OK);
#if APP_V3_BOARD_STRESS == APP_V3_BOARD_STRESS_REPEAT
        CHECK(g_hardware.capture_start_calls + g_hardware.usb_start_calls + g_hardware.mount_calls ==
            APP_V3_BOARD_STRESS_CYCLES);
        CHECK(g_hardware.sensor_stop_calls + g_hardware.usb_stop_calls + g_hardware.unmount_calls ==
            APP_V3_BOARD_STRESS_CYCLES);
#else
        CHECK(g_app_v3_board_smoke.events[2].hardware.state == APP_V3_HW_FAULT &&
            g_app_v3_board_smoke.events[2].hardware.first_fault != SYS_OK);
        CHECK(g_app_v3_board_smoke.events[3].hardware.state == APP_V3_HW_READY &&
            g_app_v3_board_smoke.events[3].hardware.first_fault ==
            g_app_v3_board_smoke.events[2].hardware.first_fault);
        CHECK(g_hardware.usb_start_calls + g_hardware.mount_calls == 2U);
#endif
        CHECK(!g_hardware.storage_owner && !g_hardware.usb_configured && !g_hardware.storage_writable);
    }
    else
    {
        CHECK(g_app_v3_board_smoke.state == APP_V3_SMOKE_FAILED);
#if APP_V3_BOARD_STRESS == APP_V3_BOARD_STRESS_RECOVERY
        expected_results = scenario == 59U ? 3U : 4U;
        CHECK(g_app_v3_board_smoke.result == (scenario == 59U ? SYS_ERR_PROTOCOL : SYS_ERR_IO));
        CHECK(g_hardware.usb_start_calls + g_hardware.mount_calls == 1U);
        if (scenario == 60U)
        {
            CHECK(g_app_v3_board_smoke.events[3].hardware.state == APP_V3_HW_FAULT);
            CHECK(g_app_v3_board_smoke.events[3].hardware.first_fault ==
                g_app_v3_board_smoke.events[2].hardware.first_fault);
        }
#else
#if APP_V3_BOARD_SMOKE == APP_V3_BOARD_SMOKE_USB
        if (scenario == 61U || scenario == 62U)
        {
            SysResult_t expected_result = scenario == 62U ? SYS_ERR_IO : SYS_OK;
            CHECK(g_app_v3_usb_first_fault.captured == 1U && g_app_v3_usb_first_fault.time_ms == 123U &&
                g_app_v3_usb_first_fault.configured == (scenario == 62U) &&
                g_app_v3_usb_first_fault.core_result == expected_result &&
                g_app_v3_usb_first_fault.observe_result == expected_result);
            CHECK(g_app_v3_usb_first_fault.platform.dev_state ==
                (scenario == 62U ? USBD_STATE_CONFIGURED : USBD_STATE_DEFAULT));
            CHECK(g_app_v3_usb_first_fault.platform.dev_old_state == USBD_STATE_CONFIGURED &&
                g_app_v3_usb_first_fault.platform.last_result == expected_result &&
                g_app_v3_usb_first_fault.platform.event_sequence == 4U &&
                g_app_v3_usb_first_fault.platform.events[0].tick_ms == 123U);
            CHECK(g_app_v3_board_smoke.received == 3U && g_app_v3_board_smoke.result == SYS_ERR_IO &&
                g_app_v3_board_smoke.events[2].result == SYS_OK &&
                g_app_v3_board_smoke.events[2].hardware.state == APP_V3_HW_READY &&
                g_app_v3_board_smoke.events[2].hardware.first_fault == SYS_ERR_IO &&
                g_hardware.usb_start_calls == 1U);
            return 0U;
        }
#endif
        expected_results = 7U;
        CHECK(g_app_v3_board_smoke.result == SYS_ERR_IO &&
            g_app_v3_board_smoke.events[6].hardware.state == APP_V3_HW_FAULT);
        CHECK(g_hardware.capture_start_calls + g_hardware.usb_start_calls + g_hardware.mount_calls == 2U);
#endif
    }

    //断连、恢复和跨轮运营都保留独立且单调的命令身份
    CHECK(g_app_v3_board_smoke.received == expected_results);
    for (step = 0U; step < expected_results; ++step)
    {
        const volatile AppV3ServiceEvent_t *event = &g_app_v3_board_smoke.events[step];
        CHECK(event->service == g_app_v3_board_smoke.service && event->requester == RUNTIME_TARGET_CONTROL &&
            event->command_id == APP_V3_BOARD_SMOKE_FIRST_ID + step && event->sequence == step + 1U &&
            event->real_hardware);
    }
    return 0U;
}
#endif

//录像以真实Service消息推进，AVI和SD后端由可注入夹具提供。
static uint32_t Test_Recording(const AppV3Context_t *context, uint32_t scenario)
{
    uint32_t i;
    AppMessage_t retired;

    if (scenario != 90U)
        fixture_video.camera.format = CAMERA_PIXEL_FORMAT_JPEG;
    fixture_storage.segment_bytes = 1024U;
    fixture_storage.segment_ms = 1000U;
    CHECK(Test_HardwareBoot(context) == 0U);
    if (scenario != 90U)
    {
        CHECK(CameraService_Request(1U, CAMERA_SERVICE_START, 0U) == SYS_OK);
        CHECK(Test_ServiceStep(RUNTIME_TARGET_CAMERA) == SYS_OK);
        Test_PollHardware(RUNTIME_TARGET_CAMERA);
        g_hardware.frame_ready = true;
        Test_PollHardware(RUNTIME_TARGET_CAMERA);
        CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_CAMERA, 1U, APP_V3_HW_ACTIVE, SYS_OK));
    }
    g_hardware.card_present = true;
    owner = RUNTIME_TARGET_CONTROL;
    CHECK(StorageService_Request(2U, STORAGE_SERVICE_RECORD_START, 0x51U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_STORAGE) == SYS_OK);
    Test_PollHardware(RUNTIME_TARGET_STORAGE);
    if (scenario == 90U)
    {
        CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_STORAGE, 2U, APP_V3_HW_READY, SYS_ERR_NOT_SUPPORTED));
        CHECK(g_hardware.mount_calls == 0U);
        return 0U;
    }
    CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_STORAGE, 2U, APP_V3_HW_ACTIVE, SYS_OK));
    CHECK(g_hardware.storage_writable && g_hardware.storage_owner);
    if (scenario == 89U)
        g_hardware.record_write_result = SYS_ERR_IO;
    g_hardware.frame_ready = true;
    Test_PollHardware(RUNTIME_TARGET_STORAGE);
    Test_PollHardware(RUNTIME_TARGET_CAMERA);
    Test_PollHardware(RUNTIME_TARGET_CAMERA);
    if (scenario == 91U)
    {
        //已发布的帧在STOP后仍需完整归还，Storage不开始写该帧。
        owner = RUNTIME_TARGET_CONTROL;
        CHECK(StorageService_Request(3U, STORAGE_SERVICE_RECORD_STOP, 0U) == SYS_OK);
        CHECK(Test_ServiceStep(RUNTIME_TARGET_STORAGE) == SYS_OK);
    }
    Test_PollHardware(RUNTIME_TARGET_STORAGE);
    CHECK(g_hardware.frame_lease_releases == 0U);
    CHECK(g_hardware.record_writes == (scenario == 91U ? 0U : 1U));
    CHECK(g_hardware.record_finishes == 0U);
    if (scenario == 88U)
    {
        owner = RUNTIME_TARGET_CONTROL;
        CHECK(StorageService_Request(3U, STORAGE_SERVICE_RECORD_STOP, 0U) == SYS_OK);
        CHECK(Test_ServiceStep(RUNTIME_TARGET_STORAGE) == SYS_OK);
    }
    for (i = 0U; i < 5U; ++i)
    {
        Test_PollHardware(RUNTIME_TARGET_CAMERA);
        Test_PollHardware(RUNTIME_TARGET_STORAGE);
    }
    CHECK(g_hardware.frame_lease_releases == 1U);
    CHECK(g_hardware.storage.open_files == 0U && !g_hardware.storage_owner);
    CHECK(g_hardware.record_finishes == (scenario == 88U ? 1U : 0U));
    owner = RUNTIME_TARGET_CAMERA;
    CHECK(!App_MessagesReceive(APP_CHANNEL_STORAGE_TO_CAMERA, &retired));
    owner = RUNTIME_TARGET_CONTROL;
    if (scenario != 89U)
        CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_STORAGE, 3U, APP_V3_HW_READY, SYS_OK));
    else
    {
        owner = RUNTIME_TARGET_CONTROL;
        CHECK(StorageService_Request(3U, STORAGE_SERVICE_RECORD_QUERY, 0U) == SYS_OK);
        CHECK(Test_ServiceStep(RUNTIME_TARGET_STORAGE) == SYS_OK);
        CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_STORAGE, 3U, APP_V3_HW_FAULT, SYS_OK));
    }
    return 0U;
}

//只推进真实Control结果和指定任务本轮，验证依赖顺序及真实终结身份。
static void Test_SupervisorStep(RuntimeEventTarget_t service)
{
    uint32_t consumed;

    owner = RUNTIME_TARGET_CONTROL;
    AppV3Supervisor_Poll();
    (void)Test_ServiceStep(service);
    Test_PollHardware(service);
    (void)AppV3Business_Drain(&consumed);
}

static uint32_t Test_Supervisor(const AppV3Context_t *context, uint32_t scenario)
{
    AppV3SupervisorStatus_t snapshot;
    uint32_t pending, i;

    fixture_video.camera.format = CAMERA_PIXEL_FORMAT_JPEG;
    fixture_storage.segment_bytes = 1024U;
    fixture_storage.segment_ms = 1000U;
    CHECK(Test_HardwareBoot(context) == 0U);
    g_hardware.card_present = true;
    CHECK(AppV3Supervisor_Set(16U, 0U) == SYS_ERR_NOT_SUPPORTED);
    CHECK(AppV3Supervisor_Set(APP_V3_PIPE_RECORD, 0U) == SYS_ERR_INVALID_ARG);
    owner = RUNTIME_TARGET_USB;
    CHECK(AppV3Supervisor_Set(APP_V3_PIPE_USB, 0U) == SYS_ERR_INVALID_STATE);
    owner = RUNTIME_TARGET_CONTROL;
    CHECK(AppV3Supervisor_Set(APP_V3_PIPE_USB | APP_V3_PIPE_RECORD, 7U) == SYS_OK);
    CHECK(AppV3Supervisor_Set(0U, 0U) == SYS_ERR_BUSY);

    Test_SupervisorStep(RUNTIME_TARGET_CAMERA);
    CHECK(g_hardware.capture_start_calls == 1U && g_hardware.usb_start_calls == 0U &&
        g_hardware.mount_calls == 0U);
    CHECK(AppV3Supervisor_Read(&snapshot) == SYS_OK && snapshot.pending_component == APP_V3_PIPE_CAMERA);
    if (scenario == 94U)
    {
        pending = snapshot.pending_id;
        test_tick = pdMS_TO_TICKS(12000U);
        AppV3Supervisor_Poll();
        CHECK(AppV3Supervisor_Read(&snapshot) == SYS_OK && snapshot.first_fault == SYS_ERR_TIMEOUT &&
            snapshot.pending_id == pending && snapshot.timed_out);
        CHECK(AppV3Supervisor_Set(0U, 0U) == SYS_ERR_BUSY);
        g_hardware.frame_ready = true;
        Test_SupervisorStep(RUNTIME_TARGET_CAMERA);
        CHECK(AppV3Supervisor_Read(&snapshot) == SYS_OK && snapshot.pending_id == 0U &&
            snapshot.first_fault == SYS_ERR_TIMEOUT && snapshot.active == APP_V3_PIPE_CAMERA);
        AppV3Supervisor_Poll();
        CHECK(g_hardware.usb_start_calls == 0U && g_hardware.mount_calls == 0U);
        return 0U;
    }
    g_hardware.frame_ready = true;
    Test_SupervisorStep(RUNTIME_TARGET_CAMERA);
    CHECK(AppV3Supervisor_Read(&snapshot) == SYS_OK && snapshot.active == APP_V3_PIPE_CAMERA);

    g_hardware.uvc_present = true;
    g_hardware.usb_configured = true;
    if (scenario == 93U)
        g_hardware.usb_configure_result = SYS_ERR_IO;
    Test_SupervisorStep(RUNTIME_TARGET_USB);
    Test_SupervisorStep(RUNTIME_TARGET_USB);
    if (scenario == 93U)
    {
        CHECK(AppV3Supervisor_Read(&snapshot) == SYS_OK && snapshot.first_fault == SYS_ERR_IO &&
            !snapshot.planning && g_hardware.mount_calls == 0U);
        CHECK(AppV3Supervisor_Set(0U, 0U) == SYS_OK);
        Test_SupervisorStep(RUNTIME_TARGET_CAMERA);
        CHECK(g_hardware.sensor_stop_calls == 1U);
        return 0U;
    }
    CHECK(AppV3Supervisor_Read(&snapshot) == SYS_OK &&
        snapshot.active == (APP_V3_PIPE_CAMERA | APP_V3_PIPE_USB));
    Test_SupervisorStep(RUNTIME_TARGET_STORAGE);
    AppV3Supervisor_Poll();
    CHECK(AppV3Supervisor_Read(&snapshot) == SYS_OK && snapshot.active == 7U && !snapshot.planning);

    if (scenario == 95U)
    {
        g_hardware.endpoint_busy = true;
        CHECK(AppV3Supervisor_Set(APP_V3_PIPE_RECORD, 0U) == SYS_OK);
        Test_SupervisorStep(RUNTIME_TARGET_USB);
        g_hardware.now_ms += 3000U;
        Test_SupervisorStep(RUNTIME_TARGET_USB);
        CHECK(AppV3Supervisor_Read(&snapshot) == SYS_OK && (snapshot.uncertain & APP_V3_PIPE_USB) != 0U);
        CHECK(g_hardware.sensor_stop_calls == 0U && g_hardware.unmount_calls == 0U);
        CHECK(AppV3Supervisor_Recover(APP_V3_PIPE_CAMERA) == SYS_ERR_INVALID_STATE);
        g_hardware.endpoint_busy = false;
        CHECK(AppV3Supervisor_Recover(APP_V3_PIPE_USB) == SYS_OK);
        Test_SupervisorStep(RUNTIME_TARGET_USB);
        CHECK(AppV3Supervisor_Read(&snapshot) == SYS_OK && snapshot.uncertain == 0U &&
            snapshot.active == (APP_V3_PIPE_CAMERA | APP_V3_PIPE_RECORD));
        return 0U;
    }

    CHECK(AppV3Supervisor_Set(APP_V3_PIPE_RECORD, 0U) == SYS_OK);
    Test_SupervisorStep(RUNTIME_TARGET_USB);
    AppV3Supervisor_Poll();
    CHECK(AppV3Supervisor_Read(&snapshot) == SYS_OK &&
        snapshot.active == (APP_V3_PIPE_CAMERA | APP_V3_PIPE_RECORD));
    CHECK(g_hardware.sensor_stop_calls == 0U && g_hardware.unmount_calls == 0U);
    CHECK(AppV3Supervisor_Query(APP_V3_PIPE_RECORD) == SYS_OK);
    Test_SupervisorStep(RUNTIME_TARGET_STORAGE);
    CHECK(AppV3Supervisor_Read(&snapshot) == SYS_OK &&
        (snapshot.storage.hardware.flags & STORAGE_RECORD_ACTIVE) != 0U);

    CHECK(AppV3Supervisor_Set(0U, 0U) == SYS_OK);
    for (i = 0U; i < 5U; ++i)
    {
        Test_SupervisorStep(RUNTIME_TARGET_STORAGE);
        Test_SupervisorStep(RUNTIME_TARGET_CAMERA);
    }
    AppV3Supervisor_Poll();
    CHECK(AppV3Supervisor_Read(&snapshot) == SYS_OK && snapshot.active == 0U &&
        snapshot.uncertain == 0U && !snapshot.planning && snapshot.first_fault == SYS_OK);
    CHECK(g_hardware.sensor_stop_calls == 1U && g_hardware.unmount_calls == 1U);
    return 0U;
}

#if APP_V3_RECORD_BOARD_TEST
bool App_EventsReadStackWatermarks(UBaseType_t remaining_words[RUNTIME_TARGET_COUNT])
{
    uint32_t index;

    if (owner != RUNTIME_TARGET_CONTROL)
        return false;
    for (index = 0U; index < RUNTIME_TARGET_COUNT; ++index)
        remaining_words[index] = 128U + index;
    return true;
}

SysResult_t BSP_SDMMC_GetIoDiagnostics(BspSdmmcIoDiagnostics_t *diagnostics)
{
    *diagnostics = (BspSdmmcIoDiagnostics_t){.active = 0U};
    return SYS_OK;
}

static uint32_t Test_RecordBoard(const AppV3Context_t *context, uint32_t scenario)
{
    fixture_video.camera.format = CAMERA_PIXEL_FORMAT_JPEG;
    fixture_storage.partition = APP_STORAGE_PARTITION;
    CHECK(Test_HardwareBoot(context) == 0U);
    AppV3_RecordBoardPoll();
    CHECK(g_app_v3_record_board.configured_partition == APP_STORAGE_PARTITION);
    CHECK(g_app_v3_record_board.issued == 0U && g_hardware.capture_start_calls == 0U &&
        g_hardware.mount_calls == 0U);

    //非Control轮次不能消耗命令。错误分区不得触碰相机或卷。
    g_app_v3_record_command.command = 2U;
    g_app_v3_record_command.file_number = 0x51U;
    owner = RUNTIME_TARGET_STORAGE;
    AppV3_RecordBoardPoll();
    CHECK(g_app_v3_record_command.command == 2U);
    owner = RUNTIME_TARGET_CONTROL;
    AppV3_RecordBoardPoll();
    CHECK(g_app_v3_record_board.dispatch_result == SYS_ERR_INVALID_ARG &&
        g_app_v3_record_command.command == 0U && g_app_v3_record_command.file_number == 0U);
    CHECK(g_hardware.capture_start_calls == 0U && g_hardware.mount_calls == 0U);

    if (scenario == 96U)
    {
        g_app_v3_record_command.command = 8U;
        AppV3_RecordBoardPoll();
        CHECK(g_app_v3_record_board.stack_valid &&
            g_app_v3_record_board.stack_remaining_words[RUNTIME_TARGET_CAMERA] == 128U + RUNTIME_TARGET_CAMERA);
        return 0U;
    }
    g_hardware.card_present = true;
    g_app_v3_record_command.approved_partition = APP_STORAGE_PARTITION;
    g_app_v3_record_command.file_number = 0x51U;
    g_app_v3_record_command.command = 2U;
    AppV3_RecordBoardPoll();
    CHECK(g_app_v3_record_board.command_pending && g_app_v3_record_board.dispatch_result == SYS_OK);
    Test_SupervisorStep(RUNTIME_TARGET_CAMERA);
    CHECK(g_hardware.capture_start_calls == 1U && g_hardware.mount_calls == 0U);
    g_hardware.frame_ready = true;
    Test_SupervisorStep(RUNTIME_TARGET_CAMERA);
    Test_SupervisorStep(RUNTIME_TARGET_STORAGE);
    AppV3Supervisor_Poll();
    AppV3_RecordBoardPoll();
    CHECK(!g_app_v3_record_board.command_pending && g_app_v3_record_storage.fatfs_owner &&
        g_app_v3_record_storage.file_number == 0x51U);
    CHECK(g_app_v3_record_board.supervisor.active == (APP_V3_PIPE_CAMERA | APP_V3_PIPE_RECORD));
    return 0U;
}
#endif

#if APP_V3_JOINT_BOARD_TEST
static uint32_t Test_JointJpeg(const AppV3Context_t *context, uint32_t scenario)
{
    uint32_t i, pending;
    AppMessage_t filler = {.type = APP_MESSAGE_FRAME_RETURN, .source = RUNTIME_TARGET_USB};

    fixture_video.camera.format = CAMERA_PIXEL_FORMAT_JPEG;
    fixture_video.output_max_frame_bytes = 40000U;
    fixture_storage.partition = APP_STORAGE_PARTITION;
    fixture_storage.segment_bytes = 4096U;
    fixture_storage.segment_ms = 1000U;
    CHECK(Test_FrameTransportBoot(context) == 0U);
    CHECK(StorageService_Request(3U, STORAGE_SERVICE_RECORD_START, 1U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_STORAGE) == SYS_OK);
    Test_PollHardware(RUNTIME_TARGET_STORAGE);
    CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_STORAGE, 3U, APP_V3_HW_ACTIVE, SYS_OK));

    g_hardware.raw_can_submit = true;
    g_hardware.jpeg_oversize = scenario == 99U;
    if (scenario == 103U)
    {
        //两路上行请求背压期间都不得建立新实体租约。
        owner = RUNTIME_TARGET_USB;
        for (i = 0U; i < 4U; ++i)
            CHECK(App_MessagesSend(APP_CHANNEL_TO_CAMERA, &filler) == SYS_OK);
        owner = RUNTIME_TARGET_STORAGE;
        filler.source = RUNTIME_TARGET_STORAGE;
        for (i = 0U; i < 4U; ++i)
            CHECK(App_MessagesSend(APP_CHANNEL_STORAGE_TO_CAMERA, &filler) == SYS_OK);
        Test_PollHardware(RUNTIME_TARGET_USB);
        Test_PollHardware(RUNTIME_TARGET_STORAGE);
        CHECK(g_app_v3_joint_usb.request == 0U && g_hardware.frame_acquire_calls == 0U);
        Test_PollHardware(RUNTIME_TARGET_CAMERA);
    }

    Test_PollHardware(RUNTIME_TARGET_USB);
    g_hardware.frame_ready = true;
    Test_PollHardware(RUNTIME_TARGET_CAMERA);
    Test_PollHardware(RUNTIME_TARGET_CAMERA);
    Test_PollHardware(RUNTIME_TARGET_USB);
    if (scenario == 99U)
    {
        Test_PollHardware(RUNTIME_TARGET_USB);
        Test_PollHardware(RUNTIME_TARGET_CAMERA);
        CHECK(g_hardware.jpeg_submits == 0U && g_hardware.jpeg_usb_releases == 1U &&
            g_app_v3_joint_usb.oversize == 1U && g_hardware.usb_stop_calls == 0U);
        return 0U;
    }
    CHECK(g_hardware.jpeg_submits == 1U && g_hardware.raw_proof.accepted_id == 1U);
    Test_PollHardware(RUNTIME_TARGET_STORAGE);
    g_hardware.frame_ready = true;
    Test_PollHardware(RUNTIME_TARGET_CAMERA);
    Test_PollHardware(RUNTIME_TARGET_CAMERA);
    CHECK(g_hardware.frame_acquire_calls == 2U);
    CHECK(g_hardware.jpeg_usb_releases == 0U && g_hardware.frame_lease_releases == 0U);

    if (scenario == 101U)
    {
        //USB独立STOP先等自己的Reader；已发布给SD的帧不被USB释放。
        CHECK(UsbService_Request(4U, USB_SERVICE_STOP, 0U) == SYS_OK);
        CHECK(Test_ServiceStep(RUNTIME_TARGET_USB) == SYS_OK);
        Test_PollHardware(RUNTIME_TARGET_USB);
        CHECK(g_hardware.usb_cancel_calls == 1U && g_hardware.usb_stop_calls == 0U);
        g_hardware.raw_proof.retired_id = 1U;
        g_hardware.raw_proof.retired_reason = USB_UVC_READER_EXIT_CANCELLED;
        g_hardware.usb_frame_owned = false;
        for (i = 0U; i < 5U; ++i)
        {
            Test_PollHardware(RUNTIME_TARGET_USB);
            Test_PollHardware(RUNTIME_TARGET_CAMERA);
        }
        CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_USB, 4U, APP_V3_HW_READY, SYS_OK));
        CHECK(g_hardware.jpeg_usb_releases == 1U && g_hardware.frame_lease_releases == 0U &&
            g_hardware.record_writes == 0U && g_hardware.unmount_calls == 0U);
        Test_PollHardware(RUNTIME_TARGET_STORAGE);
        Test_PollHardware(RUNTIME_TARGET_CAMERA);
        CHECK(g_hardware.record_writes == 1U && g_hardware.frame_lease_releases == 1U);
        return 0U;
    }
    if (scenario == 103U)
    {
        //旧ACK占满两路下行，终结不能误认错误命令ID或提前退休。
        Test_PollHardware(RUNTIME_TARGET_STORAGE);
        g_hardware.raw_proof.retired_id = 1U;
        g_hardware.raw_proof.retired_reason = USB_UVC_READER_EXIT_EOF;
        g_hardware.usb_frame_owned = false;
        Test_PollHardware(RUNTIME_TARGET_USB);
        owner = RUNTIME_TARGET_CAMERA;
        filler = (AppMessage_t){.type = APP_MESSAGE_RETURN_ACK, .source = RUNTIME_TARGET_CAMERA,
            .command_id = 0U, .stream_epoch = 1U, .lease_id = 1U};
        for (i = 0U; i < 4U; ++i)
        {
            CHECK(App_MessagesSend(APP_CHANNEL_TO_USB, &filler) == SYS_OK);
            CHECK(App_MessagesSend(APP_CHANNEL_CAMERA_TO_STORAGE, &filler) == SYS_OK);
        }
        Test_PollHardware(RUNTIME_TARGET_CAMERA);
        Test_PollHardware(RUNTIME_TARGET_CAMERA);
        Test_PollHardware(RUNTIME_TARGET_USB);
        Test_PollHardware(RUNTIME_TARGET_STORAGE);
        CHECK(g_app_v3_joint_usb.ack == 0U && g_app_v3_record_storage.ack == 0U);
        Test_PollHardware(RUNTIME_TARGET_CAMERA);
        Test_PollHardware(RUNTIME_TARGET_USB);
        Test_PollHardware(RUNTIME_TARGET_STORAGE);
        Test_PollHardware(RUNTIME_TARGET_CAMERA);
        CHECK(g_app_v3_joint_camera.usb_confirmed == 1U && g_app_v3_joint_camera.sd_confirmed == 1U);
        CHECK(g_hardware.jpeg_usb_releases == 1U && g_hardware.frame_lease_releases == 1U);
        return 0U;
    }
    if (scenario == 102U)
    {
        //两条上行同时满时保留各自的RETURN，任一路都不能提前清账。
        owner = RUNTIME_TARGET_USB;
        for (i = 0U; i < 4U; ++i)
            CHECK(App_MessagesSend(APP_CHANNEL_TO_CAMERA, &filler) == SYS_OK);
        owner = RUNTIME_TARGET_STORAGE;
        filler.source = RUNTIME_TARGET_STORAGE;
        for (i = 0U; i < 4U; ++i)
            CHECK(App_MessagesSend(APP_CHANNEL_STORAGE_TO_CAMERA, &filler) == SYS_OK);
        g_hardware.raw_proof.retired_id = 1U;
        g_hardware.raw_proof.retired_reason = USB_UVC_READER_EXIT_EOF;
        g_hardware.usb_frame_owned = false;
        Test_PollHardware(RUNTIME_TARGET_USB);
        Test_PollHardware(RUNTIME_TARGET_STORAGE);
        CHECK(g_hardware.record_writes == 1U && g_app_v3_joint_usb.returned == 0U &&
            g_app_v3_record_storage.returned == 0U);
        Test_PollHardware(RUNTIME_TARGET_CAMERA);
        CHECK(g_hardware.jpeg_usb_releases == 0U && g_hardware.frame_lease_releases == 0U);
        Test_PollHardware(RUNTIME_TARGET_USB);
        Test_PollHardware(RUNTIME_TARGET_STORAGE);
        Test_PollHardware(RUNTIME_TARGET_CAMERA);
        CHECK(g_hardware.jpeg_usb_releases == 1U && g_hardware.frame_lease_releases == 1U);
        return 0U;
    }

    if (scenario == 100U)
    {
        //SD仍持有OFFER时，USB EOF可以独立归还；Camera STOP必须等SD。
        CHECK(CameraService_Request(4U, CAMERA_SERVICE_STOP, 0U) == SYS_OK);
        CHECK(Test_ServiceStep(RUNTIME_TARGET_CAMERA) == SYS_OK);
        Test_PollHardware(RUNTIME_TARGET_CAMERA);
        CHECK(g_hardware.capture_stop_calls != 0U && g_hardware.sensor_stop_calls == 0U);
        g_hardware.raw_proof.retired_id = 1U;
        g_hardware.raw_proof.retired_reason = USB_UVC_READER_EXIT_EOF;
        g_hardware.usb_frame_owned = false;
        Test_PollHardware(RUNTIME_TARGET_USB);
        Test_PollHardware(RUNTIME_TARGET_CAMERA);
        CHECK(g_hardware.jpeg_usb_releases == 1U && g_hardware.frame_lease_releases == 0U &&
            g_hardware.sensor_stop_calls == 0U);
        for (i = 0U; i < 5U; ++i)
        {
            Test_PollHardware(RUNTIME_TARGET_USB);
            Test_PollHardware(RUNTIME_TARGET_STORAGE);
            Test_PollHardware(RUNTIME_TARGET_CAMERA);
        }
        CHECK(g_hardware.frame_lease_releases == 1U && g_hardware.sensor_stop_calls == 1U);
        return 0U;
    }

    //USB暂时未退休，Storage写入和归还不等待它。
    Test_PollHardware(RUNTIME_TARGET_STORAGE);
    CHECK(g_hardware.record_writes == 1U && g_hardware.jpeg_usb_releases == 0U);
    Test_PollHardware(RUNTIME_TARGET_CAMERA);
    CHECK(g_hardware.frame_lease_releases == 1U && g_hardware.jpeg_usb_releases == 0U);
    CHECK(StorageService_Request(4U, STORAGE_SERVICE_RECORD_STOP, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_STORAGE) == SYS_OK);
    for (i = 0U; i < 4U; ++i)
    {
        Test_PollHardware(RUNTIME_TARGET_STORAGE);
        Test_PollHardware(RUNTIME_TARGET_CAMERA);
    }
    CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_STORAGE, 4U, APP_V3_HW_READY, SYS_OK));
    CHECK(g_hardware.jpeg_usb_releases == 0U && g_hardware.usb_frame_owned);

    //USB归还遇到队列满；待发RETURN保留，此时旧租约仍未释放。
    owner = RUNTIME_TARGET_USB;
    for (pending = 0U; pending < 4U; ++pending)
        CHECK(App_MessagesSend(APP_CHANNEL_TO_CAMERA, &filler) == SYS_OK);
    g_hardware.raw_proof.retired_id = 1U;
    g_hardware.raw_proof.retired_reason = USB_UVC_READER_EXIT_EOF;
    g_hardware.usb_frame_owned = false;
    Test_PollHardware(RUNTIME_TARGET_USB);
    CHECK(g_hardware.jpeg_usb_releases == 0U);
    Test_PollHardware(RUNTIME_TARGET_CAMERA);
    Test_PollHardware(RUNTIME_TARGET_USB);
    Test_PollHardware(RUNTIME_TARGET_CAMERA);
    CHECK(g_hardware.jpeg_usb_releases == 1U);
    return 0U;
}
#endif

#if APP_V3_VERIFY_PRODUCT
static uint32_t Test_ProductRejectsArchivedOperations(const AppV3Context_t *context)
{
    uint32_t ticket[3], count, index;

    CHECK(Test_StartBusiness(context) == 0U);
    CHECK(AppV3Business_Subscribe(RUNTIME_TARGET_CAMERA, Test_StoreEvent, NULL, &ticket[0]) == SYS_OK);
    CHECK(AppV3Business_Subscribe(RUNTIME_TARGET_USB, Test_StoreEvent, NULL, &ticket[1]) == SYS_OK);
    CHECK(AppV3Business_Subscribe(RUNTIME_TARGET_STORAGE, Test_StoreEvent, NULL, &ticket[2]) == SYS_OK);
    CHECK(CameraService_Request(40U, CAMERA_SERVICE_MOCK_START, 0U) == SYS_OK);
    CHECK(UsbService_Request(41U, USB_SERVICE_SET_PARAMETER, 64U) == SYS_OK);
    CHECK(StorageService_Request(42U, STORAGE_SERVICE_MOCK_FAIL, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_CAMERA) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_USB) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_STORAGE) == SYS_OK);
    CHECK(AppV3Business_Drain(&count) == SYS_OK && count == 3U);
    for (index = 0U; index < count; ++index)
    {
        CHECK(business_events[index].result == SYS_ERR_NOT_SUPPORTED);
        CHECK(business_events[index].command_id == 40U + index);
        CHECK(!business_events[index].simulated_running && !business_events[index].real_hardware);
        CHECK(business_events[index].parameter == 0U);
        CHECK(AppV3Business_Unsubscribe(ticket[index]) == SYS_OK);
    }
    CHECK(g_hardware.capture_start_calls == 0U && g_hardware.usb_start_calls == 0U);
    CHECK(!g_hardware.storage_owner);
    return 0U;
}
#endif

extern uint32_t g_network_dhcp_server;
//验证正式 Client 连接尝试及业务 UDP PCB 耗尽后的真实清理。
static uint32_t Test_NetworkTransportResources(const AppV3Context_t *context, uint32_t scenario)
{
    uint32_t count, ticket;
    struct udp_pcb *held[2] = {NULL, NULL};
    ip4_addr_t peer;
    CHECK(Test_StartBusiness(context) == 0U);
    CHECK(AppV3Business_Subscribe(RUNTIME_TARGET_NETWORK, Test_StoreEvent, NULL, &ticket) == SYS_OK);
    g_network_link = 1U;
    CHECK(NetworkService_Request(1U, NETWORK_SERVICE_START, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_NETWORK) == SYS_OK);
    Test_PollHardware(RUNTIME_TARGET_NETWORK);
    CHECK(AppV3Business_Drain(&count) == SYS_OK && count == 1U);
    if (scenario == 125U)
    {
        owner = RUNTIME_TARGET_NETWORK;
        held[0] = udp_new();
        held[1] = udp_new();
        CHECK(held[0] != NULL && held[1] != NULL);
        owner = RUNTIME_TARGET_CONTROL;
    }
    g_hardware.now_ms += 10U;
    Test_PollHardware(RUNTIME_TARGET_NETWORK);
    if (scenario == 125U)
    {
        CHECK(g_network_status.transport.udp_start == ERR_MEM);
        owner = RUNTIME_TARGET_NETWORK;
        udp_remove(held[0]);
        udp_remove(held[1]);
        owner = RUNTIME_TARGET_CONTROL;
        g_hardware.now_ms += 1000U;
        Test_PollHardware(RUNTIME_TARGET_NETWORK);
        CHECK(g_network_status.transport.udp_start == ERR_OK && g_network_status.udp_pcb.used == 1U);
    }
    else
    {
        IP4_ADDR(&peer, 192, 168, 50, 1);
        CHECK(NetworkService_Request(2U, NETWORK_SERVICE_CONNECT, peer.addr) == SYS_OK);
        CHECK(Test_ServiceStep(RUNTIME_TARGET_NETWORK) == SYS_OK);
        Test_PollHardware(RUNTIME_TARGET_NETWORK);
        CHECK(AppV3Business_Drain(&count) == SYS_OK && count == 1U);
        CHECK(business_events[business_event_count - 1U].result == SYS_OK);
        CHECK(g_network_status.tcp_pcb.used == 1U &&
            g_network_status.transport.tcp[ETH_TCP_CLIENT].state == ETH_TCP_CONNECTING);
    }
    CHECK(NetworkService_Request(3U, NETWORK_SERVICE_STOP, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_NETWORK) == SYS_OK);
    Test_PollHardware(RUNTIME_TARGET_NETWORK);
    CHECK(AppV3Business_Drain(&count) == SYS_OK && count == 1U);
    CHECK(business_events[business_event_count - 1U].result == SYS_OK);
    CHECK(g_network_status.tcp_pcb.used == 0U && g_network_status.udp_pcb.used == 0U &&
        g_network_status.tcp_seg.used == 0U && g_network_status.pbuf.used == 0U);
    CHECK(AppV3Business_Unsubscribe(ticket) == SYS_OK);
    return 0U;
}

static uint32_t Test_NetworkCommandBackpressure(const AppV3Context_t *context)
{
    uint32_t i, count, ticket;
    CHECK(Test_StartBusiness(context) == 0U);
    CHECK(AppV3Business_Subscribe(RUNTIME_TARGET_NETWORK, Test_StoreEvent, NULL, &ticket) == SYS_OK);
    for (i = 1U; i <= 4U; ++i)
        CHECK(NetworkService_Request(i, NETWORK_SERVICE_QUERY, 0U) == SYS_OK);
    CHECK(NetworkService_Request(5U, NETWORK_SERVICE_QUERY, 0U) == SYS_ERR_BUSY);
    for (i = 1U; i <= 4U; ++i)
    {
        //已有待完成请求时 Event Loop 按契约返回 BUSY，队首保留至下一轮。
        CHECK(Test_ServiceStep(RUNTIME_TARGET_NETWORK) == (i < 4U ? SYS_ERR_BUSY : SYS_OK));
        Test_PollHardware(RUNTIME_TARGET_NETWORK);
        CHECK(AppV3Business_Drain(&count) == SYS_OK && count == 1U);
        CHECK(business_events[business_event_count - 1U].command_id == i);
    }
    CHECK(NetworkService_Request(5U, NETWORK_SERVICE_QUERY, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_NETWORK) == SYS_OK);
    Test_PollHardware(RUNTIME_TARGET_NETWORK);
    CHECK(AppV3Business_Drain(&count) == SYS_OK && count == 1U);
    CHECK(business_events[business_event_count - 1U].result == SYS_OK);
    CHECK(AppV3Business_Unsubscribe(ticket) == SYS_OK);
    return 0U;
}

static uint32_t Test_NetworkAcceptanceProducer(const AppV3Context_t *context, uint32_t scenario)
{
    uint32_t i;
    NetworkServiceConfig_t config = {NETWORK_SERVICE_CONFIG_VERSION, NETWORK_SERVICE_CONFIG_BYTES,
        ETH_ADDRESS_DHCP, NETWORK_SERVICE_MODE_HTTP, 0U, 0U, 0U, {0U}};
    fixture_video.camera.format = CAMERA_PIXEL_FORMAT_JPEG;
    fixture_storage.segment_bytes = 1024U;
    CHECK(Test_HardwareBoot(context) == 0U);
    g_hardware.usb_configured = g_hardware.uvc_present = true;
    //验收控制器仍经正式Supervisor；先提供显式配置，再由原命令启动。
    CHECK(AppV3Supervisor_ConfigureNetwork(config) == SYS_OK);
    g_network_link = g_network_dhcp_server = scenario == 127U ? 0U : 1U;
    g_n5_ready_ms = scenario == 127U ? 1000U : 30000U;
    g_n5_cycles = 3U;
    g_n5_dwell_ms = 100U;
    if (scenario == 122U)
        g_n5_command = 2U;
    else if (scenario == 123U)
    {
        g_n5_command = 2U;
        g_n5_file_number = 7U;
        g_n5_joint_ms = 500U;
    }
    else
        g_n5_command = 1U;
    for (i = 0U; i < 400U; ++i)
    {
        owner = RUNTIME_TARGET_CONTROL;
        NetworkBoardAcceptance_Poll();
        AppV3Supervisor_Poll();
        g_hardware.frame_ready = true;
        Test_SupervisorStep(RUNTIME_TARGET_CAMERA);
        Test_SupervisorStep(RUNTIME_TARGET_USB);
        Test_SupervisorStep(RUNTIME_TARGET_STORAGE);
        Test_SupervisorStep(RUNTIME_TARGET_NETWORK);
        business_event_count = 0U;
        g_hardware.now_ms += 100U;
        test_tick += pdMS_TO_TICKS(100U);
        if (g_n5_acceptance.phase == NETWORK_ACCEPTANCE_DONE ||
            g_n5_acceptance.phase == NETWORK_ACCEPTANCE_FAULT)
            break;
    }
    if (scenario == 127U)
    {
        CHECK(g_n5_acceptance.phase == NETWORK_ACCEPTANCE_FAULT &&
            g_n5_acceptance.first_fault == SYS_ERR_TIMEOUT && g_n5_acceptance.completed == 0U);
        g_n5_command = 3U;
        for (i = 0U; i < 12U; ++i)
        {
            owner = RUNTIME_TARGET_CONTROL;
            NetworkBoardAcceptance_Poll();
            Test_SupervisorStep(RUNTIME_TARGET_NETWORK);
            Test_SupervisorStep(RUNTIME_TARGET_CAMERA);
            business_event_count = 0U;
        }
        CHECK(g_n5_acceptance.phase == NETWORK_ACCEPTANCE_FAULT &&
            g_n5_acceptance.first_fault == SYS_ERR_TIMEOUT && g_n5_acceptance.active == 0U);
    }
    else if (scenario == 122U)
    {
        CHECK(g_n5_acceptance.phase == NETWORK_ACCEPTANCE_FAULT &&
            g_n5_acceptance.first_fault == SYS_ERR_INVALID_ARG);
        CHECK(g_hardware.mount_calls == 0U && g_hardware.capture_start_calls == 0U);
    }
    else
    {
        CHECK(g_n5_acceptance.phase == NETWORK_ACCEPTANCE_DONE &&
            g_n5_acceptance.first_fault == SYS_OK && g_n5_acceptance.active == 0U &&
            g_n5_acceptance.uncertain == 0U);
        CHECK(g_n5_acceptance.completed == (scenario == 121U ? 3U : 1U));
        CHECK(g_network_status.pbuf.used == 0U && g_network_status.tcp_pcb.used == 0U);
    }
    return 0U;
}

extern uint32_t g_network_browser_bytes, g_network_frame_bytes;
void Test_UseNetworkJpegFixture(void);
void Test_NetworkBrowserOpen(void);
void Test_NetworkBrowserReset(void);
extern uint32_t g_network_start_calls, g_network_stop_calls, g_network_samples;
extern uint32_t g_network_fault_samples;
extern EthResult_t g_network_fault_result;

//真实 TCP 三次握手、HTTP 请求、Camera 消息副本和 RST 清理闭环。
static uint32_t Test_NetworkBrowser(const AppV3Context_t *context, uint32_t scenario)
{
    uint32_t i;
    bool borrowed = false;
    fixture_video.camera.format = CAMERA_PIXEL_FORMAT_JPEG;
    CHECK(Test_HardwareBoot(context) == 0U);
    CHECK(CameraService_Request(1U, CAMERA_SERVICE_START, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_CAMERA) == SYS_OK);
    Test_PollHardware(RUNTIME_TARGET_CAMERA);
    g_hardware.frame_ready = true;
    Test_PollHardware(RUNTIME_TARGET_CAMERA);
    CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_CAMERA, 1U, APP_V3_HW_ACTIVE, SYS_OK));
    g_network_link = 1U;
    g_network_dhcp_server = 1U;
    g_network_frame_bytes = 4096U;
    if (scenario == 128U)
        Test_UseNetworkJpegFixture();
    g_network_frame_ready = 1U;
    CHECK(NetworkService_Request(2U, NETWORK_SERVICE_START, 0x100U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_NETWORK) == SYS_OK);
    Test_PollHardware(RUNTIME_TARGET_NETWORK);
    CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_NETWORK, 2U, APP_V3_HW_ACTIVE, SYS_OK));
    g_hardware.now_ms += 10U;
    Test_PollHardware(RUNTIME_TARGET_NETWORK);
    if (scenario == 136U)
    {
        //只有实际视频会话才能驱动帧申请。仅监听时保持相机帧可用。
        for (i = 0U; i < 8U; ++i)
        {
            Test_PollHardware(RUNTIME_TARGET_CAMERA);
            g_hardware.now_ms += 10U;
            Test_PollHardware(RUNTIME_TARGET_NETWORK);
        }
        owner = RUNTIME_TARGET_NETWORK;
        CHECK(NetworkFrames_Drained() && !eth_http_stream_active());
        owner = RUNTIME_TARGET_CONTROL;
        CHECK(g_network_status.tcp_listen.used == 1U && g_network_status.http.sessions == 0U);
        CHECK(g_network_frame_ready == 1U && g_network_frame_releases == 0U);
    }
    Test_NetworkBrowserOpen();
    for (i = 0U; i < 120U; ++i)
    {
        Test_PollHardware(RUNTIME_TARGET_CAMERA);
        g_hardware.now_ms += 10U;
        Test_PollHardware(RUNTIME_TARGET_NETWORK);
        if (g_network_status.http.stream_state == ETH_MJPEG_FRAME_DATA)
        {
            owner = RUNTIME_TARGET_NETWORK;
            borrowed = !NetworkFrames_Drained();
            owner = RUNTIME_TARGET_CONTROL;
            break;
        }
    }
    CHECK(borrowed && g_network_frame_releases == 1U && g_network_browser_bytes != 0U);
    if (scenario == 140U)
    {
        //TCP 仍持有待退休资源时，HTTP 已撤销私有 JPEG 借用。
        CHECK(g_network_status.http.stream.frames_completed == 0U);
        CHECK(NetworkService_Request(3U, NETWORK_SERVICE_STOP, 0U) == SYS_OK);
        CHECK(Test_ServiceStep(RUNTIME_TARGET_NETWORK) == SYS_OK);
        owner = RUNTIME_TARGET_NETWORK;
        CHECK(NetworkFrames_Drained() && !eth_http_stream_active());
        owner = RUNTIME_TARGET_CONTROL;
        Test_PollHardware(RUNTIME_TARGET_NETWORK);
        CHECK(g_network_status.draining && g_network_stop_calls == 0U &&
            g_network_status.stop_result == SYS_ERR_BUSY);
        Test_NetworkBrowserReset();
        for (i = 0U; i < 32U && g_network_status.draining; ++i)
        {
            Test_PollHardware(RUNTIME_TARGET_CAMERA);
            g_hardware.now_ms += 250U;
            Test_PollHardware(RUNTIME_TARGET_NETWORK);
        }
        CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_NETWORK, 3U, APP_V3_HW_READY, SYS_OK));
        CHECK(g_network_stop_calls == 1U && netif_list == NULL && g_network_frame_releases == 1U);
        CHECK(g_network_status.pbuf.used == 0U && g_network_status.tcp_pcb.used == 0U &&
            g_network_status.tcp_seg.used == 0U && g_network_status.tcp_listen.used == 0U);
        return 0U;
    }
    if (scenario == 130U)
    {
        uint32_t completed;
        g_network_fault_result = ETH_MDIO;
        g_network_fault_samples = 3U;
        for (i = 0U; i < 3U; ++i)
        {
            g_hardware.now_ms += 10U;
            Test_PollHardware(RUNTIME_TARGET_NETWORK);
        }
        CHECK(g_network_status.draining && g_network_status.tcp_listen.used == 0U);
        CHECK(g_network_status.http.stream_state == ETH_MJPEG_STOPPING);
        CHECK(g_network_frame_releases == 1U && g_network_start_calls == 1U);
        Test_NetworkBrowserReset();
        for (i = 0U; i < 600U && g_network_status.recovery_successes == 0U; ++i)
        {
            Test_PollHardware(RUNTIME_TARGET_CAMERA);
            g_hardware.now_ms += 250U;
            Test_PollHardware(RUNTIME_TARGET_NETWORK);
        }
        CHECK(g_network_status.recovery_successes == 1U && g_network_status.tcp_listen.used == 1U);
        CHECK(g_network_status.tcp_pcb.used == 0U && g_network_status.tcp_seg.used == 0U &&
            g_network_status.pbuf.used == 0U && g_network_frame_releases == 1U);
        CHECK(g_network_start_calls == 2U && g_network_stop_calls == 1U);
        owner = RUNTIME_TARGET_NETWORK;
        CHECK(NetworkFrames_Drained());
        owner = RUNTIME_TARGET_CONTROL;
        completed = g_network_status.http.stream.frames_completed;
        g_network_frame_ready = 1U;
        Test_NetworkBrowserOpen();
        for (i = 0U; i < 120U && g_network_status.http.stream.frames_completed == completed; ++i)
        {
            Test_PollHardware(RUNTIME_TARGET_CAMERA);
            g_hardware.now_ms += 10U;
            Test_PollHardware(RUNTIME_TARGET_NETWORK);
        }
        CHECK(g_network_status.http.stream.frames_completed == completed + 1U &&
            g_network_frame_releases == 2U && g_network_status.http.sessions == 2U);
        return 0U;
    }
    if (scenario == 128U)
    {
        for (i = 0U; i < 120U && g_network_status.http.stream.frames_completed == 0U; ++i)
        {
            Test_PollHardware(RUNTIME_TARGET_CAMERA);
            g_hardware.now_ms += 10U;
            Test_PollHardware(RUNTIME_TARGET_NETWORK);
        }
        CHECK(g_network_status.http.stream.frames_completed == 1U && g_network_frame_releases == 1U);
    }
    Test_NetworkBrowserReset();
    for (i = 0U; i < 12U; ++i)
    {
        Test_PollHardware(RUNTIME_TARGET_CAMERA);
        g_hardware.now_ms += 10U;
        Test_PollHardware(RUNTIME_TARGET_NETWORK);
    }
    owner = RUNTIME_TARGET_NETWORK;
    CHECK(NetworkFrames_Drained());
    CHECK(eth_tcp_get_state(eth_tcp_handle(ETH_TCP_SERVER)) == ETH_TCP_IDLE);
    owner = RUNTIME_TARGET_CONTROL;
    g_network_frame_bytes = 20U;
    g_network_frame_ready = 1U;
    if (scenario == 136U)
    {
        for (i = 0U; i < 8U; ++i)
        {
            Test_PollHardware(RUNTIME_TARGET_CAMERA);
            g_hardware.now_ms += 10U;
            Test_PollHardware(RUNTIME_TARGET_NETWORK);
        }
        owner = RUNTIME_TARGET_NETWORK;
        CHECK(NetworkFrames_Drained() && !eth_http_stream_active());
        owner = RUNTIME_TARGET_CONTROL;
        CHECK(g_network_frame_ready == 1U && g_network_frame_releases == 1U &&
            g_network_status.http.sessions == 1U);
    }
    Test_NetworkBrowserOpen();
    borrowed = false;
    for (i = 0U; i < 120U; ++i)
    {
        Test_PollHardware(RUNTIME_TARGET_CAMERA);
        g_hardware.now_ms += 10U;
        Test_PollHardware(RUNTIME_TARGET_NETWORK);
        if (g_network_status.http.stream_state == ETH_MJPEG_FRAME_DATA)
        {
            owner = RUNTIME_TARGET_NETWORK;
            borrowed = !NetworkFrames_Drained();
            owner = RUNTIME_TARGET_CONTROL;
            break;
        }
    }
    CHECK(borrowed && g_network_frame_releases == 2U && g_network_status.http.sessions == 2U);
    Test_NetworkBrowserReset();
    for (i = 0U; i < 12U; ++i)
    {
        Test_PollHardware(RUNTIME_TARGET_CAMERA);
        g_hardware.now_ms += 10U;
        Test_PollHardware(RUNTIME_TARGET_NETWORK);
    }
    owner = RUNTIME_TARGET_NETWORK;
    CHECK(NetworkFrames_Drained());
    owner = RUNTIME_TARGET_CONTROL;
    CHECK(NetworkService_Request(3U, NETWORK_SERVICE_STOP, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_NETWORK) == SYS_OK);
    Test_PollHardware(RUNTIME_TARGET_NETWORK);
    CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_NETWORK, 3U, APP_V3_HW_READY, SYS_OK));
    CHECK(g_network_status.pbuf.used == 0U && g_network_status.tcp_pcb.used == 0U &&
        g_network_status.tcp_seg.used == 0U && g_network_status.tcp_listen.used == 0U);
    return 0U;
}

extern uint32_t g_network_dhcp_server, g_network_discover, g_network_request, g_network_ack;

//由实际报文完成 DORA/ACD，再验证 HTTP listener 和租约随 STOP 一起退休。
static uint32_t Test_NetworkDhcpHttp(const AppV3Context_t *context)
{
    uint32_t i, count, ticket;
    CHECK(Test_StartBusiness(context) == 0U);
    CHECK(AppV3Business_Subscribe(RUNTIME_TARGET_NETWORK, Test_StoreEvent, NULL, &ticket) == SYS_OK);
    g_network_link = g_network_dhcp_server = 1U;
    CHECK(NetworkService_Request(1U, NETWORK_SERVICE_START, 0x101U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_NETWORK) == SYS_OK);
    Test_PollHardware(RUNTIME_TARGET_NETWORK);
    CHECK(AppV3Business_Drain(&count) == SYS_OK && count == 1U);
    //ACD 的 100ms 定时不能用每秒一次的模拟轮询替代。
    for (i = 0U; i < 120U; ++i)
    {
        g_hardware.now_ms += 100U;
        Test_PollHardware(RUNTIME_TARGET_NETWORK);
    }
    CHECK(g_network_status.address.lease_valid == 1U);
    //取得租约后以 DHCP fine timer 的 500ms 粒度推进至 T1 之后。
    for (i = 0U; i < 140U; ++i)
    {
        g_hardware.now_ms += 500U;
        Test_PollHardware(RUNTIME_TARGET_NETWORK);
    }
    g_trace_count = 1U;
    g_trace[0][0] = g_network_discover;
    g_trace[0][1] = g_network_request;
    g_trace[0][2] = g_network_ack;
    g_trace[0][3] = g_network_status.address.state;
    g_trace[0][4] = netif_dhcp_data(netif_list)->t1_timeout;
    g_trace[0][5] = netif_dhcp_data(netif_list)->t1_renew_time;
    g_trace[0][6] = netif_dhcp_data(netif_list)->lease_used;
    g_trace[0][7] = g_hardware.now_ms;
    CHECK(g_network_discover == 1U && g_network_request >= 2U && g_network_ack >= 2U);
    owner = RUNTIME_TARGET_NETWORK;
    CHECK(netif_list != NULL && netif_is_link_up(netif_list));
    CHECK(!ip4_addr_isany(netif_ip4_addr(netif_list)));
    CHECK(eth_tcp_listening());
    CHECK(lwip_stats.memp[MEMP_UDP_PCB]->used == 1U);
    owner = RUNTIME_TARGET_CONTROL;
    CHECK(NetworkService_Request(2U, NETWORK_SERVICE_STOP, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_NETWORK) == SYS_OK);
    Test_PollHardware(RUNTIME_TARGET_NETWORK);
    CHECK(AppV3Business_Drain(&count) == SYS_OK && count == 1U);
    CHECK(business_events[business_event_count - 1U].result == SYS_OK);
    CHECK(netif_list == NULL && lwip_stats.memp[MEMP_UDP_PCB]->used == 0U &&
        lwip_stats.memp[MEMP_TCP_PCB_LISTEN]->used == 0U &&
        lwip_stats.memp[MEMP_PBUF_POOL]->used == 0U);
    CHECK(g_network_status.address.lease_valid == 0U && g_network_status.pbuf.used == 0U &&
        g_network_status.udp_pcb.used == 0U && g_network_status.tcp_listen.used == 0U);
    CHECK(AppV3Business_Unsubscribe(ticket) == SYS_OK);
    return 0U;
}

static uint32_t s_stopped_timer_calls;
static void Test_NetworkStoppedTimer(void *context)
{
    (void)context;
    if (!App_MessagesIsOwner(RUNTIME_TARGET_NETWORK))
        g_failure = __LINE__;
    ++s_stopped_timer_calls;
}

static uint32_t Test_NetworkRetirementGate(const AppV3Context_t *context)
{
    struct tcp_pcb *pcb;
    uint32_t count, ticket;
    CHECK(Test_StartBusiness(context) == 0U);
    CHECK(AppV3Business_Subscribe(RUNTIME_TARGET_NETWORK, Test_StoreEvent, NULL, &ticket) == SYS_OK);
    CHECK(NetworkService_Request(1U, NETWORK_SERVICE_START, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_NETWORK) == SYS_OK);
    Test_PollHardware(RUNTIME_TARGET_NETWORK);
    CHECK(AppV3Business_Drain(&count) == SYS_OK && count == 1U);
    owner = RUNTIME_TARGET_NETWORK;
    pcb = tcp_new();
    CHECK(pcb != NULL && tcp_bind(pcb, IP_ADDR_ANY, 5500U) == ERR_OK);
    owner = RUNTIME_TARGET_CONTROL;
    CHECK(NetworkService_Request(2U, NETWORK_SERVICE_STOP, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_NETWORK) == SYS_OK);
    Test_PollHardware(RUNTIME_TARGET_NETWORK);
    CHECK(AppV3Business_Drain(&count) == SYS_OK && count == 0U);
    CHECK(netif_list != NULL && lwip_stats.memp[MEMP_TCP_PCB]->used == 1U);
    g_hardware.now_ms += 130001U;
    Test_PollHardware(RUNTIME_TARGET_NETWORK);
    CHECK(AppV3Business_Drain(&count) == SYS_OK && count == 1U);
    CHECK(business_events[business_event_count - 1U].result == SYS_ERR_TIMEOUT);
    CHECK(netif_list != NULL && lwip_stats.memp[MEMP_TCP_PCB]->used == 1U);
    owner = RUNTIME_TARGET_NETWORK;
    tcp_abort(pcb);
    owner = RUNTIME_TARGET_CONTROL;
    CHECK(NetworkService_Request(3U, NETWORK_SERVICE_STOP, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_NETWORK) == SYS_OK);
    Test_PollHardware(RUNTIME_TARGET_NETWORK);
    CHECK(AppV3Business_Drain(&count) == SYS_OK && count == 1U);
    CHECK(business_events[business_event_count - 1U].result == SYS_OK);
    CHECK(netif_list == NULL && lwip_stats.memp[MEMP_TCP_PCB]->used == 0U);
    owner = RUNTIME_TARGET_NETWORK;
    sys_timeout(20U, Test_NetworkStoppedTimer, NULL);
    owner = RUNTIME_TARGET_CONTROL;
    g_hardware.now_ms += 21U;
    Test_PollHardware(RUNTIME_TARGET_NETWORK);
    CHECK(s_stopped_timer_calls == 1U);
    CHECK(AppV3Business_Unsubscribe(ticket) == SYS_OK);
    return 0U;
}

//四服务沿用同一监督器，Network 退休后才允许 Camera 停止。
static uint32_t Test_NetworkSupervisor(const AppV3Context_t *context)
{
    uint32_t i;
    AppV3SupervisorStatus_t snapshot;
    NetworkServiceConfig_t config = {NETWORK_SERVICE_CONFIG_VERSION, NETWORK_SERVICE_CONFIG_BYTES,
        ETH_ADDRESS_STATIC, NETWORK_SERVICE_MODE_HTTP, 0U, 0U, 0U, {0U}};
    fixture_video.camera.format = CAMERA_PIXEL_FORMAT_JPEG;
    fixture_storage.segment_bytes = 1024U;
    CHECK(Test_HardwareBoot(context) == 0U);
    g_hardware.card_present = true;
    g_hardware.usb_configured = true;
    g_hardware.uvc_present = true;
    //正式网络计划必须先由Control保存配置，并等待真实Link/IP/端点就绪。
    CHECK(AppV3Supervisor_Set(APP_V3_PIPE_NETWORK, 0U) == SYS_ERR_INVALID_STATE);
    CHECK(AppV3Supervisor_ConfigureNetwork(config) == SYS_OK);
    g_network_link = 1U;
    CHECK(AppV3Supervisor_Set(APP_V3_PIPE_USB | APP_V3_PIPE_RECORD | APP_V3_PIPE_NETWORK, 7U) == SYS_OK);
    for (i = 0U; i < 20U; ++i)
    {
        g_hardware.now_ms += 50U;
        test_tick += pdMS_TO_TICKS(50U);
        g_hardware.frame_ready = true;
        Test_SupervisorStep(RUNTIME_TARGET_CAMERA);
        Test_SupervisorStep(RUNTIME_TARGET_USB);
        Test_SupervisorStep(RUNTIME_TARGET_STORAGE);
        Test_SupervisorStep(RUNTIME_TARGET_NETWORK);
    }
    AppV3Supervisor_Poll();
    CHECK(AppV3Supervisor_Read(&snapshot) == SYS_OK && snapshot.active == 15U && !snapshot.planning);
    CHECK(AppV3Supervisor_Set(0U, 0U) == SYS_OK);
    for (i = 0U; i < 20U; ++i)
    {
        g_hardware.now_ms += 50U;
        test_tick += pdMS_TO_TICKS(50U);
        Test_SupervisorStep(RUNTIME_TARGET_NETWORK);
        Test_SupervisorStep(RUNTIME_TARGET_STORAGE);
        Test_SupervisorStep(RUNTIME_TARGET_USB);
        Test_SupervisorStep(RUNTIME_TARGET_CAMERA);
    }
    AppV3Supervisor_Poll();
    CHECK(AppV3Supervisor_Read(&snapshot) == SYS_OK && snapshot.active == 0U &&
        snapshot.uncertain == 0U && !snapshot.planning);
    CHECK(snapshot.network.hardware.state == APP_V3_HW_READY);
    CHECK(g_hardware.sensor_stop_calls == 1U && g_hardware.unmount_calls == 1U);
    return 0U;
}

//完整生产消息协议；Camera 夹具仅提供可控 DMA 帧及释放结果。
static uint32_t Test_NetworkFrames(const AppV3Context_t *context, uint32_t scenario)
{
    const EthMjpegSource_t *source;
    EthMjpegFrame_t frame;
    uint32_t lease, i;
    AppMessage_t filler = {.type = APP_MESSAGE_FRAME_CANCEL_REQUEST,
        .source = RUNTIME_TARGET_NETWORK, .command_id = 1000U};
    fixture_video.camera.format = CAMERA_PIXEL_FORMAT_JPEG;
    CHECK(Test_HardwareBoot(context) == 0U);
    CHECK(CameraService_Request(1U, CAMERA_SERVICE_START, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_CAMERA) == SYS_OK);
    Test_PollHardware(RUNTIME_TARGET_CAMERA);
    g_hardware.frame_ready = true;
    Test_PollHardware(RUNTIME_TARGET_CAMERA);
    CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_CAMERA, 1U, APP_V3_HW_ACTIVE, SYS_OK));
    if (scenario == 134U)
        g_network_link = 1U;
    CHECK(NetworkService_Request(2U, NETWORK_SERVICE_START, 0x100U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_NETWORK) == SYS_OK);
    Test_PollHardware(RUNTIME_TARGET_NETWORK);
    CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_NETWORK, 2U, APP_V3_HW_ACTIVE, SYS_OK));
    if (scenario == 134U)
    {
        g_hardware.now_ms += 10U;
        Test_PollHardware(RUNTIME_TARGET_NETWORK);
        CHECK(g_network_status.flags == 7U);
    }
    owner = RUNTIME_TARGET_NETWORK;
    CHECK(NetworkFrames_Resume() == SYS_OK);
    source = NetworkFrames_Source();
    CHECK(source != NULL && NetworkFrames_Drained());
    if (scenario == 110U)
    {
        for (i = 0U; i < 4U; ++i)
            CHECK(App_MessagesSend(APP_CHANNEL_NETWORK_TO_CAMERA, &filler) == SYS_OK);
        CHECK(App_MessagesSend(APP_CHANNEL_NETWORK_TO_CAMERA, &filler) == SYS_ERR_NO_RESOURCE);
    }
    CHECK(source->acquire(source->context, &frame, &lease) == ETH_MJPEG_UNAVAILABLE);
    NetworkFrames_Poll();
    if (scenario == 110U)
    {
        CHECK(NetworkFrames_Drained());
        Test_PollHardware(RUNTIME_TARGET_CAMERA);
        owner = RUNTIME_TARGET_NETWORK;
        NetworkFrames_Poll();
    }
    CHECK(!NetworkFrames_Drained());
    if (scenario == 134U)
    {
        owner = RUNTIME_TARGET_CONTROL;
        g_network_frame_ready = 1U;
        //Camera 接受请求并发布真实 OFFER；暂缓它处理归还，覆盖故障与租约交叉。
        Test_PollHardware(RUNTIME_TARGET_CAMERA);
        g_network_fault_result = ETH_MDIO;
        g_network_fault_samples = 3U;
        for (i = 0U; i < 3U; ++i)
        {
            g_hardware.now_ms += 10U;
            Test_PollHardware(RUNTIME_TARGET_NETWORK);
        }
        CHECK(g_network_status.draining && g_network_status.stop_result == SYS_ERR_BUSY &&
            g_network_stop_calls == 0U && g_network_frame_releases == 0U);
        g_hardware.now_ms += 130000U;
        Test_PollHardware(RUNTIME_TARGET_NETWORK);
        CHECK(g_network_status.lifecycle == APP_V3_HW_FAULT &&
            g_network_status.draining && g_network_status.stop_result == SYS_ERR_TIMEOUT);
        CHECK(g_network_stop_calls == 0U && g_network_status.recovery_attempts == 0U);
        for (i = 0U; i < 12U; ++i)
        {
            Test_PollHardware(RUNTIME_TARGET_CAMERA);
            g_hardware.now_ms += 10U;
            Test_PollHardware(RUNTIME_TARGET_NETWORK);
        }
        CHECK(g_network_frame_releases == 1U && g_network_stop_calls == 0U);
        CHECK(NetworkService_Request(3U, NETWORK_SERVICE_STOP, 0U) == SYS_OK);
        CHECK(Test_ServiceStep(RUNTIME_TARGET_NETWORK) == SYS_OK);
        Test_PollHardware(RUNTIME_TARGET_NETWORK);
        CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_NETWORK, 3U, APP_V3_HW_READY, SYS_OK));
        CHECK(g_network_stop_calls == 1U && netif_list == NULL && !g_network_status.draining);
        return 0U;
    }
    if (scenario == 111U)
    {
        NetworkFrames_BeginStop();
        NetworkFrames_Poll();
    }
    else
        g_network_frame_ready = 1U;
    if (scenario == 114U)
        g_network_release_fail = 1U;
    if (scenario == 113U)
    {
        AppMessage_t stale = {.type = APP_MESSAGE_RETURN_ACK,
            .source = RUNTIME_TARGET_CAMERA, .command_id = 1U,
            .stream_epoch = UINT32_MAX, .lease_id = UINT32_MAX};
        //先处理真实 OFFER 并排队归还，暂不让 Camera 执行物理释放。
        //按协议边界注入旧身份 ACK，不再依赖第几轮才会发送 OFFER。
        Test_PollHardware(RUNTIME_TARGET_CAMERA);
        owner = RUNTIME_TARGET_NETWORK;
        NetworkFrames_Poll();
        CHECK(!NetworkFrames_Drained() && g_network_frame_releases == 0U);
        owner = RUNTIME_TARGET_CAMERA;
        CHECK(App_MessagesSend(APP_CHANNEL_CAMERA_TO_NETWORK, &stale) == SYS_OK);
        owner = RUNTIME_TARGET_NETWORK;
        NetworkFrames_Poll();
        CHECK(!NetworkFrames_Drained() && g_network_frame_releases == 0U);
        CHECK(source->acquire(source->context, &frame, &lease) == ETH_MJPEG_UNAVAILABLE);
    }
    for (i = 0U; i < 12U; ++i)
    {
        Test_PollHardware(RUNTIME_TARGET_CAMERA);
        owner = RUNTIME_TARGET_NETWORK;
        if (scenario == 112U && i == 1U)
            NetworkFrames_BeginStop();
        NetworkFrames_Poll();
    }
    owner = RUNTIME_TARGET_NETWORK;
    CHECK(NetworkFrames_Drained());
    CHECK(NetworkFrames_Retired() == (scenario == 111U || scenario == 112U));
    if (scenario == 111U)
        CHECK(g_network_frame_releases == 0U);
    else if (scenario == 112U)
        CHECK(g_network_frame_releases == 1U);
    else
    {
        CHECK(g_network_frame_releases == 1U);
        CHECK(source->acquire(source->context, &frame, &lease) == ETH_MJPEG_ACQUIRED);
        CHECK(frame.length == 20U && frame.data[0] == 0xffU && frame.data[19] == 0xd9U);
        CHECK(!NetworkFrames_Drained());
        if (scenario == 115U)
        {
            owner = RUNTIME_TARGET_USB;
            source->release(source->context, lease);
            CHECK(source->acquire(source->context, &frame, &i) == ETH_MJPEG_INVALID);
            owner = RUNTIME_TARGET_NETWORK;
            CHECK(!NetworkFrames_Drained());
        }
        source->release(source->context, lease + 1U);
        CHECK(!NetworkFrames_Drained());
        source->release(source->context, lease);
        CHECK(NetworkFrames_Drained());
    }
    owner = RUNTIME_TARGET_CONTROL;
    CHECK(NetworkService_Request(3U, NETWORK_SERVICE_STOP, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_NETWORK) == SYS_OK);
    Test_PollHardware(RUNTIME_TARGET_NETWORK);
    CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_NETWORK, 3U, APP_V3_HW_READY, SYS_OK));
    CHECK(g_hardware.usb_start_calls == 0U && g_hardware.mount_calls == 0U);
    return 0U;
}

//填满真实 Network→Camera 队列，分别阻塞归还、终结确认或取消。
static uint32_t Test_NetworkStopFrameBackpressure(const AppV3Context_t *context, uint32_t scenario)
{
    const EthMjpegSource_t *source;
    EthMjpegFrame_t frame;
    AppMessage_t filler = {.type = APP_MESSAGE_FRAME_CANCEL_REQUEST,
        .source = RUNTIME_TARGET_NETWORK, .command_id = 1000U};
    AppMessage_t message;
    uint32_t lease, i, consumed;
    const uint32_t released_before_stop = scenario == 138U ? 1U : 0U;
    const uint32_t expected_releases = scenario == 139U ? 0U : 1U;

    fixture_video.camera.format = CAMERA_PIXEL_FORMAT_JPEG;
    CHECK(Test_HardwareBoot(context) == 0U);
    CHECK(CameraService_Request(1U, CAMERA_SERVICE_START, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_CAMERA) == SYS_OK);
    Test_PollHardware(RUNTIME_TARGET_CAMERA);
    g_hardware.frame_ready = true;
    Test_PollHardware(RUNTIME_TARGET_CAMERA);
    CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_CAMERA, 1U, APP_V3_HW_ACTIVE, SYS_OK));

    g_network_link = 1U;
    CHECK(NetworkService_Request(2U, NETWORK_SERVICE_START, 0x100U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_NETWORK) == SYS_OK);
    Test_PollHardware(RUNTIME_TARGET_NETWORK);
    CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_NETWORK, 2U, APP_V3_HW_ACTIVE, SYS_OK));
    g_hardware.now_ms += 10U;
    Test_PollHardware(RUNTIME_TARGET_NETWORK);
    CHECK(g_network_status.flags == 7U);

    owner = RUNTIME_TARGET_NETWORK;
    CHECK(NetworkFrames_Resume() == SYS_OK);
    source = NetworkFrames_Source();
    CHECK(source != NULL);
    CHECK(source->acquire(source->context, &frame, &lease) == ETH_MJPEG_UNAVAILABLE);
    NetworkFrames_Poll();
    CHECK(!NetworkFrames_Drained());
    g_network_frame_ready = scenario != 139U;
    //Camera 分轮执行实际借用和 OFFER 入队。139 无帧，保持等待取消。
    Test_PollHardware(RUNTIME_TARGET_CAMERA);
    Test_PollHardware(RUNTIME_TARGET_CAMERA);
    CHECK(g_network_frame_ready == 0U);
    if (scenario == 138U)
    {
        owner = RUNTIME_TARGET_NETWORK;
        NetworkFrames_Poll();
        //先执行原帧归还，下一轮才提交 RETURN_ACK。
        Test_PollHardware(RUNTIME_TARGET_CAMERA);
        Test_PollHardware(RUNTIME_TARGET_CAMERA);
    }
    CHECK(g_network_frame_releases == released_before_stop);
    owner = RUNTIME_TARGET_NETWORK;
    for (i = 0U; i < 4U; ++i)
    {
        filler.command_id = 1000U + i;
        CHECK(App_MessagesSend(APP_CHANNEL_NETWORK_TO_CAMERA, &filler) == SYS_OK);
    }
    CHECK(App_MessagesSend(APP_CHANNEL_NETWORK_TO_CAMERA, &filler) == SYS_ERR_NO_RESOURCE);

    owner = RUNTIME_TARGET_CONTROL;
    CHECK(NetworkService_Request(3U, NETWORK_SERVICE_STOP, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_NETWORK) == SYS_OK);
    for (i = 0U; i < 2U; ++i)
        Test_PollHardware(RUNTIME_TARGET_NETWORK);
    CHECK(g_network_status.draining && g_network_status.stop_result == SYS_ERR_BUSY);
    CHECK(g_network_stop_calls == 0U && g_network_frame_releases == released_before_stop);
    CHECK(AppV3Business_Drain(&consumed) == SYS_OK && consumed == 0U);
    if (scenario == 154U)
    {
        NetworkFrameView_t view;
        owner = RUNTIME_TARGET_NETWORK;
        CHECK(!NetworkFrames_Retired() && NetworkFrames_Resume() == SYS_ERR_INVALID_STATE);
        CHECK(NetworkFrames_AcquireView(&view, &lease) == NETWORK_FRAME_UNAVAILABLE &&
            view.data == NULL && lease == 0U);
    }

    //仅释放一个真实队列槽。相机尚未执行其余命令，Network 须只提交一次待办。
    owner = RUNTIME_TARGET_CAMERA;
    CHECK(App_MessagesReceive(APP_CHANNEL_NETWORK_TO_CAMERA, &message) &&
        message.command_id == 1000U && message.type == APP_MESSAGE_FRAME_CANCEL_REQUEST);
    Test_PollHardware(RUNTIME_TARGET_NETWORK);
    owner = RUNTIME_TARGET_NETWORK;
    CHECK(App_MessagesSend(APP_CHANNEL_NETWORK_TO_CAMERA, &filler) == SYS_ERR_NO_RESOURCE);
    CHECK(source->acquire(source->context, &frame, &lease) == ETH_MJPEG_UNAVAILABLE);
    CHECK(NetworkFrames_Retired() == (scenario == 138U));
    CHECK(g_network_stop_calls == (scenario == 138U ? 1U : 0U));

    for (i = 0U; i < 12U; ++i)
    {
        Test_PollHardware(RUNTIME_TARGET_CAMERA);
        g_hardware.now_ms += 10U;
        Test_PollHardware(RUNTIME_TARGET_NETWORK);
    }
    CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_NETWORK, 3U, APP_V3_HW_READY, SYS_OK));
    CHECK(AppV3Business_Drain(&consumed) == SYS_OK && consumed == 0U);
    if (scenario == 154U)
    {
        NetworkFrameView_t view;
        owner = RUNTIME_TARGET_NETWORK;
        CHECK(NetworkFrames_Retired() && NetworkFrames_Resume() == SYS_ERR_INVALID_STATE);
        CHECK(NetworkFrames_AcquireView(&view, &lease) == NETWORK_FRAME_UNAVAILABLE &&
            view.data == NULL && lease == 0U);
    }
    CHECK(g_network_stop_calls == 1U && !g_network_status.draining && netif_list == NULL);
    CHECK(g_network_frame_releases == expected_releases);
    CHECK(g_network_status.tcp_listen.used == 0U && g_network_status.tcp_pcb.used == 0U);
    owner = RUNTIME_TARGET_CAMERA;
    CHECK(!App_MessagesReceive(APP_CHANNEL_NETWORK_TO_CAMERA, &message));
    owner = RUNTIME_TARGET_NETWORK;
    CHECK(NetworkFrames_Retired() && !App_MessagesReceive(APP_CHANNEL_CAMERA_TO_NETWORK, &message));
    owner = RUNTIME_TARGET_CONTROL;
    return 0U;
}

//真实 Service/Mailbox/lwIP 生命周期，只有 MAC MMIO 被替代。
static uint32_t Test_NetworkLifecycle(const AppV3Context_t *context, uint32_t scenario)
{
    uint32_t ticket, count, round;
    uint32_t mode = scenario == 106U ? 1U : (scenario == 107U ? 0x100U : 0U);
    CHECK(Test_StartBusiness(context) == 0U);
    CHECK(AppV3Business_Subscribe(RUNTIME_TARGET_NETWORK, Test_StoreEvent, NULL, &ticket) == SYS_OK);
    CHECK(!eth_execution_allowed());
    g_network_link = 1U;
    for (round = 0U; round < (scenario == 120U ? 100U : 3U); ++round)
    {
        business_event_count = 0U;
        CHECK(NetworkService_Request(round * 4U + 1U, NETWORK_SERVICE_START, mode) == SYS_OK);
        CHECK(Test_ServiceStep(RUNTIME_TARGET_NETWORK) == SYS_OK);
        owner = RUNTIME_TARGET_NETWORK;
        CHECK(eth_execution_allowed());
        (void)AppV3_NetworkAdvance();
        g_hardware.now_ms += 10U;
        (void)AppV3_NetworkAdvance();
        owner = RUNTIME_TARGET_CONTROL;
        CHECK(AppV3Business_Drain(&count) == SYS_OK && count == 1U);
        CHECK(business_events[business_event_count - 1U].result == SYS_OK);
        CHECK(business_events[business_event_count - 1U].hardware.state == APP_V3_HW_ACTIVE);
        CHECK(g_network_init_calls == 1U);
        CHECK(business_events[business_event_count - 1U].hardware.first_fault == SYS_OK);
        if (scenario == 108U && round == 0U)
            g_network_stop_fail = 1U;
        CHECK(NetworkService_Request(round * 4U + 2U, NETWORK_SERVICE_STOP, 0U) == SYS_OK);
        CHECK(Test_ServiceStep(RUNTIME_TARGET_NETWORK) == SYS_OK);
        owner = RUNTIME_TARGET_NETWORK;
        (void)AppV3_NetworkAdvance();
        owner = RUNTIME_TARGET_CONTROL;
        CHECK(AppV3Business_Drain(&count) == SYS_OK && count == 1U);
        if (g_network_stop_fail)
        {
            CHECK(business_events[business_event_count - 1U].result == SYS_ERR_IO);
            CHECK(business_events[business_event_count - 1U].hardware.state == APP_V3_HW_FAULT);
            g_network_stop_fail = 0U;
            CHECK(NetworkService_Request(3U, NETWORK_SERVICE_STOP, 0U) == SYS_OK);
            CHECK(Test_ServiceStep(RUNTIME_TARGET_NETWORK) == SYS_OK);
            owner = RUNTIME_TARGET_NETWORK;
            (void)AppV3_NetworkAdvance();
            owner = RUNTIME_TARGET_CONTROL;
            CHECK(AppV3Business_Drain(&count) == SYS_OK && count == 1U);
        }
        CHECK(business_events[business_event_count - 1U].result == SYS_OK);
        CHECK(business_events[business_event_count - 1U].hardware.state == APP_V3_HW_READY);
        CHECK(lwip_stats.memp[MEMP_UDP_PCB]->used == 0U);
        CHECK(lwip_stats.memp[MEMP_TCP_PCB]->used == 0U);
        CHECK(lwip_stats.memp[MEMP_TCP_PCB_LISTEN]->used == 0U);
        CHECK(lwip_stats.memp[MEMP_TCP_SEG]->used == 0U);
        CHECK(lwip_stats.memp[MEMP_PBUF_POOL]->used == 0U);
        CHECK(netif_list == NULL);
    }
    CHECK(NetworkService_Request(500U, NETWORK_SERVICE_RESTART, mode) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_NETWORK) == SYS_OK);
    owner = RUNTIME_TARGET_NETWORK;
    (void)AppV3_NetworkAdvance();
    owner = RUNTIME_TARGET_CONTROL;
    CHECK(AppV3Business_Drain(&count) == SYS_OK && count == 1U);
    CHECK(business_events[business_event_count - 1U].hardware.state == APP_V3_HW_ACTIVE);
    CHECK(NetworkService_Request(501U, NETWORK_SERVICE_STOP, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_NETWORK) == SYS_OK);
    owner = RUNTIME_TARGET_NETWORK;
    (void)AppV3_NetworkAdvance();
    owner = RUNTIME_TARGET_CONTROL;
    CHECK(AppV3Business_Drain(&count) == SYS_OK && count == 1U);
    CHECK(business_events[business_event_count - 1U].hardware.state == APP_V3_HW_READY);
    CHECK(AppV3Business_Unsubscribe(ticket) == SYS_OK);
    return 0U;
}

static void Test_NetworkTick(uint32_t ms)
{
    g_hardware.now_ms += ms;
    Test_PollHardware(RUNTIME_TARGET_NETWORK);
}

static uint32_t Test_NetworkFault(const AppV3Context_t *context, uint32_t scenario)
{
    uint32_t i, samples;
    uint32_t mode = scenario == 133U ? 0x101U : 0U;
    ip4_addr_t peer;
    CHECK(Test_HardwareBoot(context) == 0U);
    g_network_link = g_network_dhcp_server = 1U;
    CHECK(NetworkService_Request(1U, NETWORK_SERVICE_START, mode) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_NETWORK) == SYS_OK);
    Test_PollHardware(RUNTIME_TARGET_NETWORK);
    CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_NETWORK, 1U, APP_V3_HW_ACTIVE, SYS_OK));
    for (i = 0U; i < 120U && g_network_status.flags != 7U; ++i)
        Test_NetworkTick(100U);
    CHECK(g_network_status.flags == 7U);

    if (scenario == 129U)
    {
        g_network_fault_result = ETH_MDIO;
        g_network_fault_samples = 1U;
        Test_NetworkTick(10U);
        samples = g_network_samples;
        for (i = 0U; i < 4U; ++i)
            Test_PollHardware(RUNTIME_TARGET_NETWORK);
        CHECK(g_network_samples == samples && g_network_status.mdio_streak == 1U &&
            g_network_status.flags == 7U && g_network_stop_calls == 0U);
        Test_NetworkTick(10U);
        CHECK(g_network_status.mdio_streak == 0U && g_network_status.first_fault == SYS_OK);
        g_network_link = 0U;
        Test_NetworkTick(10U);
        CHECK((g_network_status.flags & 5U) == 0U &&
            g_network_status.lifecycle == APP_V3_HW_ACTIVE && g_network_status.first_fault == SYS_OK);
        g_network_link = 1U;
        Test_NetworkTick(10U);
        CHECK(g_network_status.flags == 7U && g_network_start_calls == 2U &&
            g_network_status.recovery_attempts == 0U);
        return 0U;
    }
    if (scenario != 133U)
    {
        IP4_ADDR(&peer, 192, 168, 50, 1);
        CHECK(NetworkService_Request(2U, NETWORK_SERVICE_CONNECT, peer.addr) == SYS_OK);
        CHECK(Test_ServiceStep(RUNTIME_TARGET_NETWORK) == SYS_OK);
        Test_PollHardware(RUNTIME_TARGET_NETWORK);
        CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_NETWORK, 2U, APP_V3_HW_ACTIVE, SYS_OK));
        CHECK(g_network_status.tcp_pcb.used == 1U && g_network_status.udp_pcb.used == 1U);
    }
    g_network_stop_fail = scenario == 132U;
    g_network_fault_result = scenario == 132U ? ETH_IO : ETH_MDIO;
    g_network_fault_samples = 3U;
    for (i = 0U; i < 3U; ++i)
        Test_NetworkTick(10U);
    CHECK(g_network_status.lifecycle == APP_V3_HW_FAULT &&
        g_network_status.first_fault == SYS_ERR_IO && g_network_status.tcp_listen.used == 0U &&
        g_network_status.udp_pcb.used == 0U && g_network_status.tcp_pcb.used == 0U);
    CHECK(g_network_stop_calls == 1U && g_network_start_calls == 1U);
    if (scenario == 132U)
    {
        CHECK(g_network_status.draining && g_network_status.stop_result == SYS_ERR_IO);
        for (i = 0U; i < 20U; ++i)
            Test_NetworkTick(1000U);
        CHECK(g_network_stop_calls == 1U && g_network_start_calls == 1U &&
            g_network_status.recovery_attempts == 0U);
        CHECK(NetworkService_Request(3U, NETWORK_SERVICE_START, 0U) == SYS_OK);
        CHECK(Test_ServiceStep(RUNTIME_TARGET_NETWORK) == SYS_OK);
        Test_PollHardware(RUNTIME_TARGET_NETWORK);
        CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_NETWORK, 3U, APP_V3_HW_FAULT, SYS_ERR_INVALID_STATE));
        g_network_stop_fail = g_network_fault_samples = 0U;
        CHECK(NetworkService_Request(4U, NETWORK_SERVICE_STOP, 0U) == SYS_OK);
        CHECK(Test_ServiceStep(RUNTIME_TARGET_NETWORK) == SYS_OK);
        Test_PollHardware(RUNTIME_TARGET_NETWORK);
        CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_NETWORK, 4U, APP_V3_HW_READY, SYS_OK));
        CHECK(g_network_stop_calls == 2U && !g_network_status.draining && netif_list == NULL);
        return 0U;
    }
    CHECK(netif_list == NULL && !g_network_status.draining && g_network_status.stop_result == SYS_OK);
    if (scenario == 135U)
    {
        CHECK(g_network_status.recovering);
        CHECK(NetworkService_Request(3U, NETWORK_SERVICE_STOP, 0U) == SYS_OK);
        CHECK(Test_ServiceStep(RUNTIME_TARGET_NETWORK) == SYS_OK);
        Test_PollHardware(RUNTIME_TARGET_NETWORK);
        CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_NETWORK, 3U, APP_V3_HW_READY, SYS_OK));
        Test_NetworkTick(1000U);
        CHECK(g_network_status.recovery_attempts == 0U && g_network_start_calls == 1U &&
            netif_list == NULL && !g_network_status.recovering);
        return 0U;
    }
    if (scenario == 133U)
        g_network_dhcp_server = 0U;
    Test_NetworkTick(490U);
    CHECK(g_network_start_calls == 1U);
    for (i = 0U; i < 315U && g_network_status.recovery_successes == 0U; ++i)
        Test_NetworkTick(100U);
    CHECK(g_network_status.recovery_attempts == 1U);
    if (scenario == 133U)
    {
        CHECK(g_network_status.lifecycle == APP_V3_HW_FAULT && netif_list == NULL &&
            g_network_status.recovery_successes == 0U && g_network_status.udp_pcb.used == 0U);
        return 0U;
    }
    CHECK(g_network_status.recovery_successes == 1U && g_network_status.flags == 7U &&
        g_network_status.lifecycle == APP_V3_HW_ACTIVE && g_network_start_calls == 2U);
    g_network_fault_samples = 3U;
    for (i = 0U; i < 10U; ++i)
        Test_NetworkTick(100U);
    CHECK(g_network_status.lifecycle == APP_V3_HW_FAULT && !g_network_status.recovering &&
        g_network_status.recovery_attempts == 1U && g_network_start_calls == 2U && netif_list == NULL);
    CHECK(NetworkService_Request(3U, NETWORK_SERVICE_RESTART, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_NETWORK) == SYS_OK);
    Test_PollHardware(RUNTIME_TARGET_NETWORK);
    CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_NETWORK, 3U, APP_V3_HW_ACTIVE, SYS_OK));
    Test_NetworkTick(10U);
    CHECK(g_network_status.flags == 7U && g_network_status.first_fault == SYS_OK &&
        g_network_start_calls == 3U);
    return 0U;
}


//用真实邮箱验证类型化配置、旧接口和恢复事务保持各自的值。
static NetworkServiceConfig_t Test_NetworkConfig(uint8_t mode, uint8_t address)
{
    NetworkServiceConfig_t config = {
        .version = NETWORK_SERVICE_CONFIG_VERSION, .size = NETWORK_SERVICE_CONFIG_BYTES,
        .service_mode = mode, .address_mode = address
    };
    return config;
}

static uint32_t Test_NetworkTypedStart(const AppV3Context_t *context)
{
    NetworkServiceConfig_t config = Test_NetworkConfig(NETWORK_SERVICE_MODE_HTTP, ETH_ADDRESS_STATIC);

    CHECK(Test_HardwareBoot(context) == 0U);
    g_network_link = 1U;
    CHECK(NetworkService_RequestConfig(1U, NETWORK_SERVICE_START, config) == SYS_OK);
    //写回调用者栈对象，再让 Network 从真实队列取原命令。
    config.service_mode = NETWORK_SERVICE_MODE_ECHO;
    config.address_mode = ETH_ADDRESS_DHCP;
    CHECK(NetworkService_RequestConfig(2U, NETWORK_SERVICE_QUERY, config) == SYS_ERR_INVALID_ARG);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_NETWORK) == SYS_OK);
    Test_PollHardware(RUNTIME_TARGET_NETWORK);
    CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_NETWORK, 1U, APP_V3_HW_ACTIVE, SYS_OK));
    Test_NetworkTick(10U);
    CHECK(g_network_status.flags == 7U && g_network_status.udp_pcb.used == 0U);
    CHECK(g_network_status.address.state == ETH_DHCP_DISABLED && g_network_discover == 0U);
    CHECK(NetworkService_Request(2U, NETWORK_SERVICE_STOP, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_NETWORK) == SYS_OK);
    Test_PollHardware(RUNTIME_TARGET_NETWORK);
    CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_NETWORK, 2U, APP_V3_HW_READY, SYS_OK));
    CHECK(netif_list == NULL && g_network_stop_calls == 1U);
    return 0U;
}

static uint32_t Test_NetworkTypedInvalid(const AppV3Context_t *context)
{
    NetworkServiceConfig_t valid = Test_NetworkConfig(NETWORK_SERVICE_MODE_HTTP, ETH_ADDRESS_STATIC);
    NetworkServiceConfig_t bad = valid;
    NetworkServiceConfig_t video = Test_NetworkConfig(NETWORK_SERVICE_MODE_UDP_VIDEO, ETH_ADDRESS_STATIC);
    uint32_t consumed;

    CHECK(Test_HardwareBoot(context) == 0U);
    g_network_link = 1U;
    video.peer_ipv4 = UINT32_C(0xC0A83301);
    video.peer_port = 5006U;
    video.profile = NETWORK_SERVICE_UDP_VIDEO_PROFILE_V1;
    CHECK(NetworkService_RequestConfig(1U, NETWORK_SERVICE_START, video) == SYS_ERR_INVALID_ARG);
    Test_PollHardware(RUNTIME_TARGET_NETWORK);
    CHECK(g_network_start_calls == 0U && g_network_status.udp_pcb.used == 0U && netif_list == NULL);
    CHECK(AppV3Business_Drain(&consumed) == SYS_OK && consumed == 0U);

    CHECK(NetworkService_RequestConfig(1U, NETWORK_SERVICE_START, valid) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_NETWORK) == SYS_OK);
    Test_PollHardware(RUNTIME_TARGET_NETWORK);
    CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_NETWORK, 1U, APP_V3_HW_ACTIVE, SYS_OK));
    Test_NetworkTick(10U);
    CHECK(g_network_status.flags == 7U && g_network_status.udp_pcb.used == 0U);
    bad.version = 0U;
    CHECK(NetworkService_RequestConfig(2U, NETWORK_SERVICE_RESTART, bad) == SYS_ERR_INVALID_ARG);
    bad = valid;
    bad.size = NETWORK_SERVICE_CONFIG_BYTES - 1U;
    CHECK(NetworkService_RequestConfig(2U, NETWORK_SERVICE_RESTART, bad) == SYS_ERR_INVALID_ARG);
    bad = valid;
    bad.address_mode = 3U;
    CHECK(NetworkService_RequestConfig(2U, NETWORK_SERVICE_RESTART, bad) == SYS_ERR_INVALID_ARG);
    bad = valid;
    bad.service_mode = 3U;
    CHECK(NetworkService_RequestConfig(2U, NETWORK_SERVICE_RESTART, bad) == SYS_ERR_INVALID_ARG);
    bad = valid;
    bad.reserved[4] = 1U;
    CHECK(NetworkService_RequestConfig(2U, NETWORK_SERVICE_RESTART, bad) == SYS_ERR_INVALID_ARG);
    bad = valid;
    bad.peer_port = 1U;
    CHECK(NetworkService_RequestConfig(2U, NETWORK_SERVICE_RESTART, bad) == SYS_ERR_INVALID_ARG);
    bad = video;
    bad.peer_port = 0U;
    CHECK(NetworkService_RequestConfig(2U, NETWORK_SERVICE_RESTART, bad) == SYS_ERR_INVALID_ARG);
    CHECK(NetworkService_RequestConfig(2U, NETWORK_SERVICE_RESTART, video) == SYS_ERR_INVALID_ARG);
    CHECK(AppV3Business_Drain(&consumed) == SYS_OK && consumed == 0U);
    CHECK(NetworkService_Request(2U, NETWORK_SERVICE_RESTART, 0x200U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_NETWORK) == SYS_OK);
    CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_NETWORK, 2U, APP_V3_HW_ACTIVE, SYS_ERR_INVALID_ARG));
    Test_NetworkTick(10U);
    CHECK(g_network_status.flags == 7U && !g_network_status.draining &&
        g_network_start_calls == 1U && g_network_stop_calls == 0U && g_network_status.udp_pcb.used == 0U);
    return 0U;
}

static uint32_t Test_NetworkTypedBackpressure(const AppV3Context_t *context)
{
    NetworkServiceConfig_t http = Test_NetworkConfig(NETWORK_SERVICE_MODE_HTTP, ETH_ADDRESS_STATIC);
    NetworkServiceConfig_t echo = Test_NetworkConfig(NETWORK_SERVICE_MODE_ECHO, ETH_ADDRESS_STATIC);
    AppV3ServiceEvent_t event;
    uint32_t i, consumed;

    CHECK(Test_HardwareBoot(context) == 0U);
    for (i = 1U; i <= 4U; ++i)
        CHECK(UsbService_Request(i, USB_SERVICE_QUERY, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_USB) == SYS_OK);
    g_network_link = 1U;

    owner = RUNTIME_TARGET_IPC;
    CHECK(NetworkService_RequestConfig(1U, NETWORK_SERVICE_START, http) == SYS_OK);
    owner = RUNTIME_TARGET_CONTROL;
    //同一命令编号由不同 requester 独立使用。旧接口与类型化接口共用四槽。
    for (i = 1U; i <= 3U; ++i)
        CHECK(NetworkService_Request(i, NETWORK_SERVICE_QUERY, 0U) == SYS_OK);
    owner = RUNTIME_TARGET_CAMERA;
    CHECK(NetworkService_RequestConfig(2U, NETWORK_SERVICE_RESTART, echo) == SYS_ERR_BUSY);
    owner = RUNTIME_TARGET_CONTROL;
    CHECK(Test_ServiceStep(RUNTIME_TARGET_NETWORK) == SYS_ERR_BUSY);
    Test_PollHardware(RUNTIME_TARGET_NETWORK);
    owner = RUNTIME_TARGET_IPC;
    CHECK(AppV3Business_TakeResult(RUNTIME_TARGET_NETWORK, 1U, &event) == SYS_ERR_BUSY);
    CHECK(NetworkService_RequestConfig(2U, NETWORK_SERVICE_RESTART, echo) == SYS_ERR_BUSY);
    owner = RUNTIME_TARGET_CAMERA;
    //释放命令槽后原请求者可重投，第一次入队失败不得留下结果预留。
    CHECK(NetworkService_RequestConfig(2U, NETWORK_SERVICE_RESTART, echo) == SYS_OK);
    owner = RUNTIME_TARGET_CONTROL;
    CHECK(Test_ServiceStep(RUNTIME_TARGET_NETWORK) == SYS_ERR_BUSY);
    CHECK(AppV3Business_Drain(&consumed) == SYS_OK && consumed == 4U);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_NETWORK) == SYS_ERR_BUSY);
    CHECK(AppV3Business_Drain(&consumed) == SYS_OK && consumed == 1U);
    owner = RUNTIME_TARGET_IPC;
    CHECK(AppV3Business_TakeResult(RUNTIME_TARGET_NETWORK, 1U, &event) == SYS_OK &&
        event.requester == RUNTIME_TARGET_IPC && event.command_id == 1U &&
        event.hardware.state == APP_V3_HW_ACTIVE && event.result == SYS_OK);
    CHECK(AppV3Business_TakeResult(RUNTIME_TARGET_NETWORK, 1U, &event) == SYS_ERR_NOT_FOUND);
    owner = RUNTIME_TARGET_CONTROL;
    for (i = 1U; i <= 3U; ++i)
    {
        if (i != 1U)
            CHECK(Test_ServiceStep(RUNTIME_TARGET_NETWORK) == SYS_ERR_BUSY);
        Test_NetworkTick(10U);
        CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_NETWORK, i, APP_V3_HW_ACTIVE, SYS_OK));
    }
    CHECK(g_network_status.flags == 7U && g_network_status.udp_pcb.used == 0U);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_NETWORK) == SYS_OK);
    Test_NetworkTick(10U);
    CHECK(AppV3Business_Drain(&consumed) == SYS_OK && consumed == 1U);
    owner = RUNTIME_TARGET_CAMERA;
    CHECK(AppV3Business_TakeResult(RUNTIME_TARGET_NETWORK, 2U, &event) == SYS_OK &&
        event.requester == RUNTIME_TARGET_CAMERA && event.command_id == 2U &&
        event.hardware.state == APP_V3_HW_ACTIVE && event.result == SYS_OK);
    CHECK(AppV3Business_TakeResult(RUNTIME_TARGET_NETWORK, 2U, &event) == SYS_ERR_NOT_FOUND);
    owner = RUNTIME_TARGET_CONTROL;
    Test_NetworkTick(10U);
    CHECK(g_network_status.flags == 7U && g_network_status.udp_pcb.used == 1U &&
        g_network_start_calls == 2U && g_network_stop_calls == 1U);
    return 0U;
}

static uint32_t Test_NetworkTypedRestart(const AppV3Context_t *context)
{
    NetworkServiceConfig_t config = Test_NetworkConfig(NETWORK_SERVICE_MODE_HTTP, ETH_ADDRESS_STATIC);
    const EthMjpegSource_t *source;
    EthMjpegFrame_t frame;
    uint32_t lease, consumed, i;

    fixture_video.camera.format = CAMERA_PIXEL_FORMAT_JPEG;
    CHECK(Test_HardwareBoot(context) == 0U);
    CHECK(CameraService_Request(1U, CAMERA_SERVICE_START, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_CAMERA) == SYS_OK);
    Test_PollHardware(RUNTIME_TARGET_CAMERA);
    g_hardware.frame_ready = true;
    Test_PollHardware(RUNTIME_TARGET_CAMERA);
    CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_CAMERA, 1U, APP_V3_HW_ACTIVE, SYS_OK));
    g_network_link = 1U;
    CHECK(NetworkService_RequestConfig(2U, NETWORK_SERVICE_START, config) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_NETWORK) == SYS_OK);
    Test_PollHardware(RUNTIME_TARGET_NETWORK);
    CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_NETWORK, 2U, APP_V3_HW_ACTIVE, SYS_OK));
    Test_NetworkTick(10U);

    owner = RUNTIME_TARGET_NETWORK;
    CHECK(NetworkFrames_Resume() == SYS_OK);
    source = NetworkFrames_Source();
    CHECK(source != NULL && source->acquire(source->context, &frame, &lease) == ETH_MJPEG_UNAVAILABLE);
    NetworkFrames_Poll();
    g_network_frame_ready = 1U;
    for (i = 0U; i < 8U; ++i)
    {
        Test_PollHardware(RUNTIME_TARGET_CAMERA);
        owner = RUNTIME_TARGET_NETWORK;
        NetworkFrames_Poll();
    }
    //模拟已有消费者借用，RESTART 不得跳过旧缓冲区的退休。
    CHECK(source->acquire(source->context, &frame, &lease) == ETH_MJPEG_ACQUIRED);
    owner = RUNTIME_TARGET_CONTROL;

    config.service_mode = NETWORK_SERVICE_MODE_ECHO;
    CHECK(NetworkService_RequestConfig(3U, NETWORK_SERVICE_RESTART, config) == SYS_OK);
    config.service_mode = NETWORK_SERVICE_MODE_HTTP;
    CHECK(NetworkService_RequestConfig(4U, NETWORK_SERVICE_RESTART, config) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_NETWORK) == SYS_ERR_BUSY);
    Test_NetworkTick(10U);
    CHECK(g_network_status.draining && g_network_stop_calls == 0U &&
        g_network_status.stop_result == SYS_ERR_BUSY);
    CHECK(AppV3Business_Drain(&consumed) == SYS_OK && consumed == 0U);
    owner = RUNTIME_TARGET_NETWORK;
    source->release(source->context, lease);
    owner = RUNTIME_TARGET_CONTROL;
    Test_NetworkTick(10U);
    CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_NETWORK, 3U, APP_V3_HW_ACTIVE, SYS_OK));
    Test_NetworkTick(10U);
    CHECK(g_network_status.flags == 7U && g_network_status.udp_pcb.used == 1U &&
        g_network_stop_calls == 1U && g_network_start_calls == 2U);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_NETWORK) == SYS_OK);
    Test_NetworkTick(10U);
    CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_NETWORK, 4U, APP_V3_HW_ACTIVE, SYS_OK));
    Test_NetworkTick(10U);
    CHECK(g_network_status.flags == 7U && g_network_status.udp_pcb.used == 0U &&
        g_network_stop_calls == 2U && g_network_start_calls == 3U);
    return 0U;
}

static uint32_t Test_NetworkTypedRecovery(const AppV3Context_t *context, uint32_t scenario)
{
    NetworkServiceConfig_t config = Test_NetworkConfig(NETWORK_SERVICE_MODE_HTTP, ETH_ADDRESS_DHCP);
    uint32_t i, acks;

    CHECK(Test_HardwareBoot(context) == 0U);
    g_network_link = g_network_dhcp_server = 1U;
    CHECK(NetworkService_RequestConfig(1U, NETWORK_SERVICE_START, config) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_NETWORK) == SYS_OK);
    Test_PollHardware(RUNTIME_TARGET_NETWORK);
    CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_NETWORK, 1U, APP_V3_HW_ACTIVE, SYS_OK));
    for (i = 0U; i < 120U && g_network_status.flags != 7U; ++i)
        Test_NetworkTick(100U);
    CHECK(g_network_status.flags == 7U && g_network_status.address.lease_valid);
    acks = g_network_ack;
    CHECK(acks != 0U);

    g_network_fault_result = ETH_MDIO;
    g_network_fault_samples = 3U;
    for (i = 0U; i < 3U; ++i)
        Test_NetworkTick(10U);
    CHECK(g_network_status.recovering && g_network_status.lifecycle == APP_V3_HW_FAULT &&
        netif_list == NULL && g_network_start_calls == 1U && g_network_stop_calls == 1U);
    if (scenario == 146U)
    {
        CHECK(NetworkService_Request(2U, NETWORK_SERVICE_STOP, 0U) == SYS_OK);
        CHECK(Test_ServiceStep(RUNTIME_TARGET_NETWORK) == SYS_OK);
        Test_PollHardware(RUNTIME_TARGET_NETWORK);
        CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_NETWORK, 2U, APP_V3_HW_READY, SYS_OK));
        Test_NetworkTick(1000U);
        CHECK(!g_network_status.recovering && g_network_status.recovery_attempts == 0U &&
            g_network_start_calls == 1U && netif_list == NULL && g_network_ack == acks);
        return 0U;
    }

    //新 RESTART 等待邮箱调度，冷却后恢复只能使用此前的 HTTP + DHCP 快照。
    config.service_mode = NETWORK_SERVICE_MODE_ECHO;
    config.address_mode = ETH_ADDRESS_STATIC;
    CHECK(NetworkService_RequestConfig(2U, NETWORK_SERVICE_RESTART, config) == SYS_OK);
    Test_NetworkTick(490U);
    CHECK(g_network_status.recovering && g_network_start_calls == 1U);
    for (i = 0U; i < 120U && g_network_status.recovery_successes == 0U; ++i)
        Test_NetworkTick(100U);
    CHECK(g_network_status.recovery_attempts == 1U && g_network_status.recovery_successes == 1U &&
        g_network_status.flags == 7U && g_network_status.address.lease_valid &&
        g_network_status.udp_pcb.used == 1U && g_network_ack > acks);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_NETWORK) == SYS_OK);
    Test_NetworkTick(10U);
    CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_NETWORK, 2U, APP_V3_HW_ACTIVE, SYS_OK));
    Test_NetworkTick(10U);
    CHECK(g_network_status.flags == 7U && g_network_status.address.state == ETH_DHCP_DISABLED &&
        !g_network_status.address.lease_valid && g_network_status.udp_pcb.used == 1U &&
        g_network_start_calls == 3U && g_network_stop_calls == 2U);
    return 0U;
}


//只替代 Camera DMA 出帧；命令队列、交接和 NetworkFrameView 都执行生产代码。
static uint32_t Test_NetworkViewBoot(const AppV3Context_t *context, bool start_http)
{
    fixture_video.camera.format = CAMERA_PIXEL_FORMAT_JPEG;
    CHECK(Test_HardwareBoot(context) == 0U);
    CHECK(CameraService_Request(1U, CAMERA_SERVICE_START, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_CAMERA) == SYS_OK);
    Test_PollHardware(RUNTIME_TARGET_CAMERA);
    g_hardware.frame_ready = true;
    Test_PollHardware(RUNTIME_TARGET_CAMERA);
    CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_CAMERA, 1U, APP_V3_HW_ACTIVE, SYS_OK));
    if (start_http)
    {
        g_network_link = 1U;
        CHECK(NetworkService_Request(2U, NETWORK_SERVICE_START, 0x100U) == SYS_OK);
        CHECK(Test_ServiceStep(RUNTIME_TARGET_NETWORK) == SYS_OK);
        Test_PollHardware(RUNTIME_TARGET_NETWORK);
        CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_NETWORK, 2U, APP_V3_HW_ACTIVE, SYS_OK));
        Test_NetworkTick(10U);
        CHECK(g_network_status.flags == 7U);
    }
    owner = RUNTIME_TARGET_NETWORK;
    return 0U;
}

static void Test_NetworkViewPump(void)
{
    uint32_t i;
    for (i = 0U; i < 8U; ++i)
    {
        Test_PollHardware(RUNTIME_TARGET_CAMERA);
        owner = RUNTIME_TARGET_NETWORK;
        NetworkFrames_Poll();
    }
}

static uint32_t Test_NetworkViewProduce(uint32_t offer_ms)
{
    NetworkFrameView_t view;
    uint32_t token, releases = g_network_frame_releases;

    g_hardware.now_ms = offer_ms;
    CHECK(NetworkFrames_AcquireView(&view, &token) == NETWORK_FRAME_UNAVAILABLE &&
        view.data == NULL && token == 0U);
    NetworkFrames_Poll();
    CHECK(!NetworkFrames_Drained());
    g_network_frame_ready = 1U;
    //Camera 获取帧时采样 Offer 时间。发布和复制均由后续轮次执行。
    Test_PollHardware(RUNTIME_TARGET_CAMERA);
    CHECK(g_network_frame_ready == 0U && g_network_frame_releases == releases);
    g_hardware.now_ms += 37U;
    Test_NetworkViewPump();
    CHECK(NetworkFrames_Drained() && g_network_frame_releases == releases + 1U);
    return 0U;
}

static uint32_t Test_NetworkViewSource(const AppV3Context_t *context)
{
    const EthMjpegSource_t *source;
    EthMjpegFrame_t frame;
    AppMessage_t message;
    uint32_t token;

    CHECK(Test_HardwareBoot(context) == 0U);
    CHECK(NetworkFrames_Source() == NULL);
    owner = RUNTIME_TARGET_NETWORK;
    source = NetworkFrames_Source();
    CHECK(source != NULL && NetworkFrames_Source() == source && NetworkFrames_Retired());
    CHECK(NetworkFrames_Resume() == SYS_ERR_INVALID_STATE);
    CHECK(source->acquire(source->context, &frame, &token) == ETH_MJPEG_UNAVAILABLE &&
        frame.data == NULL && token == 0U);
    CHECK(NetworkFrames_Begin() == SYS_OK && !NetworkFrames_Retired());
    CHECK(NetworkFrames_Source() == source);
    CHECK(source->acquire(source->context, &frame, &token) == ETH_MJPEG_UNAVAILABLE);
    NetworkFrames_Poll();
    owner = RUNTIME_TARGET_CAMERA;
    CHECK(!App_MessagesReceive(APP_CHANNEL_NETWORK_TO_CAMERA, &message));
    owner = RUNTIME_TARGET_NETWORK;
    CHECK(NetworkFrames_Resume() == SYS_OK);
    CHECK(NetworkFrames_Source() == source && NetworkFrames_Resume() == SYS_ERR_INVALID_STATE);
    NetworkFrames_BeginStop();
    CHECK(NetworkFrames_Source() == source && NetworkFrames_Retired());
    return 0U;
}

static uint32_t Test_NetworkViewPublish(const AppV3Context_t *context, uint32_t scenario)
{
    NetworkFrameView_t view;
    uint32_t token;
    uint32_t offer_ms = scenario == 149U ? UINT32_MAX - 16U : 77U;

    CHECK(Test_NetworkViewBoot(context, false) == 0U);
    CHECK(NetworkFrames_Begin() == SYS_OK && NetworkFrames_Resume() == SYS_OK);
    CHECK(Test_NetworkViewProduce(offer_ms) == 0U);
    CHECK(NetworkFrames_AcquireView(&view, &token) == NETWORK_FRAME_ACQUIRED);
    CHECK(view.data == (const uint8_t *)0x24020000U && view.length == 20U && token != 0U);
    CHECK(view.data[0] == 0xffU && view.data[1] == 0xd8U &&
        view.data[18] == 0xffU && view.data[19] == 0xd9U);
    CHECK(view.crc32 == UINT32_C(0x9C20A247) && g_network_frame_releases == 1U);
    if (scenario == 149U)
    {
        CHECK(view.offer_ms == offer_ms && view.offer_ms != g_hardware.now_ms);
        CHECK(NetworkFrames_ReleaseView(token) == SYS_OK);
        CHECK(Test_NetworkViewProduce(0U) == 0U);
        CHECK(NetworkFrames_AcquireView(&view, &token) == NETWORK_FRAME_ACQUIRED);
        CHECK(view.offer_ms == 0U && g_hardware.now_ms == 37U);
    }
    CHECK(NetworkFrames_ReleaseView(token) == SYS_OK);
    NetworkFrames_BeginStop();
    CHECK(NetworkFrames_Retired());
    return 0U;
}

static uint32_t Test_NetworkViewWithdraw(const AppV3Context_t *context, uint32_t scenario)
{
    NetworkFrameView_t view;
    uint32_t token;

    CHECK(Test_NetworkViewBoot(context, false) == 0U);
    CHECK(NetworkFrames_Begin() == SYS_OK && NetworkFrames_Resume() == SYS_OK);

    if (scenario == 150U)
    {
        CHECK(NetworkFrames_AcquireView(&view, &token) == NETWORK_FRAME_UNAVAILABLE);
        NetworkFrames_Poll();
        Test_PollHardware(RUNTIME_TARGET_CAMERA);
        owner = RUNTIME_TARGET_NETWORK;
        NetworkFrames_Pause();
        CHECK(NetworkFrames_Resume() == SYS_ERR_BUSY);
        NetworkFrames_Poll();
        Test_NetworkViewPump();
        CHECK(NetworkFrames_Drained() && !NetworkFrames_Retired() && g_network_frame_releases == 0U);
        CHECK(NetworkFrames_Resume() == SYS_OK);
    }

    CHECK(NetworkFrames_AcquireView(&view, &token) == NETWORK_FRAME_UNAVAILABLE);
    NetworkFrames_Poll();
    g_network_frame_ready = 1U;
    Test_PollHardware(RUNTIME_TARGET_CAMERA);
    Test_PollHardware(RUNTIME_TARGET_CAMERA);
    owner = RUNTIME_TARGET_NETWORK;
    CHECK(g_network_frame_ready == 0U && g_network_frame_releases == 0U);
    if (scenario == 150U)
    {
        //相机已提交 OFFER 后关闭准入。旧事务未归还前，Source 也不能重新打开会话。
        NetworkFrames_Pause();
        CHECK(NetworkFrames_Source() != NULL && NetworkFrames_Resume() == SYS_ERR_BUSY);
    }
    else
    {
        //已排队的 OFFER 在 2000 ms 边界同样失效，不能发布给同一个或下一个客户端。
        g_hardware.now_ms += 2000U;
    }
    NetworkFrames_Poll();
    Test_NetworkViewPump();
    CHECK(NetworkFrames_Drained() && g_network_frame_releases == 1U);
    if (scenario == 151U)
        NetworkFrames_Pause();
    CHECK(NetworkFrames_Resume() == SYS_OK);
    CHECK(NetworkFrames_AcquireView(&view, &token) == NETWORK_FRAME_UNAVAILABLE &&
        view.data == NULL && token == 0U);
    CHECK(Test_NetworkViewProduce(7111U) == 0U);
    CHECK(NetworkFrames_AcquireView(&view, &token) == NETWORK_FRAME_ACQUIRED && view.offer_ms == 7111U);
    CHECK(NetworkFrames_ReleaseView(token) == SYS_OK);
    NetworkFrames_BeginStop();
    CHECK(NetworkFrames_Retired() && g_network_frame_releases == 2U);
    return 0U;
}

static uint32_t Test_NetworkViewPins(const AppV3Context_t *context, uint32_t scenario)
{
    const EthMjpegSource_t *source;
    NetworkFrameView_t first, second;
    EthMjpegFrame_t frame;
    uint32_t token, next;

    CHECK(Test_NetworkViewBoot(context, false) == 0U);
    CHECK(NetworkFrames_Begin() == SYS_OK && NetworkFrames_Resume() == SYS_OK);
    source = NetworkFrames_Source();
    CHECK(source != NULL && Test_NetworkViewProduce(123U) == 0U);
    CHECK(NetworkFrames_AcquireView(&first, &token) == NETWORK_FRAME_ACQUIRED);
    CHECK(source->acquire(source->context, &frame, &next) == ETH_MJPEG_UNAVAILABLE &&
        frame.data == NULL && next == 0U);
    source->release(source->context, token + 1U);
    CHECK(!NetworkFrames_Drained());
    if (scenario == 153U)
    {
        CHECK(NetworkFrames_ReleaseView(0U) == SYS_ERR_INVALID_ARG);
        owner = RUNTIME_TARGET_USB;
        CHECK(NetworkFrames_ReleaseView(token) == SYS_ERR_INVALID_STATE);
        CHECK(NetworkFrames_AcquireView(&second, &next) == NETWORK_FRAME_INVALID &&
            second.data == NULL && next == 0U);
        owner = RUNTIME_TARGET_NETWORK;
        CHECK(!NetworkFrames_Drained());
    }
    CHECK(NetworkFrames_ReleaseView(token) == SYS_OK);
    CHECK(NetworkFrames_ReleaseView(token) == SYS_ERR_INVALID_STATE);
    CHECK(Test_NetworkViewProduce(456U) == 0U);
    CHECK(source->acquire(source->context, &frame, &next) == ETH_MJPEG_ACQUIRED && next == token + 1U);
    CHECK(frame.data == first.data && frame.length == first.length && frame.crc32 == first.crc32);
    CHECK(NetworkFrames_AcquireView(&second, &token) == NETWORK_FRAME_UNAVAILABLE &&
        second.data == NULL && token == 0U);
    CHECK(NetworkFrames_ReleaseView(next - 1U) == SYS_ERR_INVALID_ARG && !NetworkFrames_Drained());
    source->release(source->context, next);
    CHECK(NetworkFrames_Drained() && NetworkFrames_ReleaseView(next) == SYS_ERR_INVALID_STATE);
    NetworkFrames_BeginStop();
    CHECK(NetworkFrames_Retired());
    return 0U;
}

static uint32_t Test_NetworkViewStopPin(const AppV3Context_t *context)
{
    NetworkFrameView_t view, unavailable;
    uint32_t token, other, consumed;

    CHECK(Test_NetworkViewBoot(context, true) == 0U);
    CHECK(NetworkFrames_Resume() == SYS_OK && Test_NetworkViewProduce(901U) == 0U);
    CHECK(NetworkFrames_AcquireView(&view, &token) == NETWORK_FRAME_ACQUIRED);
    NetworkFrames_Pause();
    CHECK(NetworkFrames_Resume() == SYS_ERR_BUSY);
    CHECK(view.data[0] == 0xffU && view.length == 20U && view.offer_ms == 901U);
    owner = RUNTIME_TARGET_CONTROL;
    CHECK(NetworkService_Request(3U, NETWORK_SERVICE_STOP, 0U) == SYS_OK);
    CHECK(Test_ServiceStep(RUNTIME_TARGET_NETWORK) == SYS_OK);
    Test_NetworkTick(10U);
    CHECK(g_network_status.draining && g_network_status.stop_result == SYS_ERR_BUSY &&
        g_network_stop_calls == 0U);
    CHECK(AppV3Business_Drain(&consumed) == SYS_OK && consumed == 0U);

    owner = RUNTIME_TARGET_NETWORK;
    CHECK(!NetworkFrames_Retired() && NetworkFrames_Begin() == SYS_ERR_INVALID_STATE);
    CHECK(NetworkFrames_AcquireView(&unavailable, &other) == NETWORK_FRAME_UNAVAILABLE &&
        unavailable.data == NULL && other == 0U);
    CHECK(view.data[19] == 0xd9U && view.offer_ms == 901U);
    CHECK(NetworkFrames_ReleaseView(token + 1U) == SYS_ERR_INVALID_ARG && !NetworkFrames_Retired());
    CHECK(NetworkFrames_ReleaseView(token) == SYS_OK && NetworkFrames_Retired());
    Test_NetworkTick(10U);
    CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_NETWORK, 3U, APP_V3_HW_READY, SYS_OK));
    CHECK(netif_list == NULL && g_network_stop_calls == 1U && g_network_frame_releases == 1U);
    return 0U;
}

static uint32_t Test_NetworkViewCycles(const AppV3Context_t *context, uint32_t scenario)
{
    NetworkFrameView_t view;
    AppMessage_t message;
    uint32_t round, token, last = 0U;
    const uint32_t rounds = scenario == 158U ? 3U : (scenario == 156U ? 2U : 1U);

    CHECK(Test_NetworkViewBoot(context, false) == 0U);
    for (round = 0U; round < rounds; ++round)
    {
        uint32_t offer = 200U + round * 1000U;
        CHECK(NetworkFrames_Retired() && NetworkFrames_Begin() == SYS_OK);
        CHECK(NetworkFrames_AcquireView(&view, &token) == NETWORK_FRAME_UNAVAILABLE && view.data == NULL);
        CHECK(NetworkFrames_Resume() == SYS_OK);
        CHECK(Test_NetworkViewProduce(offer) == 0U);
        if (scenario == 158U)
        {
            //完成复制但尚未私有借用，Pause 必须丢弃旧的 ready 帧。
            NetworkFrames_Pause();
            CHECK(NetworkFrames_AcquireView(&view, &token) == NETWORK_FRAME_UNAVAILABLE && !NetworkFrames_Retired());
            CHECK(NetworkFrames_Resume() == SYS_OK);
            offer += 500U;
            CHECK(Test_NetworkViewProduce(offer) == 0U);
        }
        CHECK(NetworkFrames_AcquireView(&view, &token) == NETWORK_FRAME_ACQUIRED && view.offer_ms == offer);
        CHECK(token > last);
        if (scenario == 157U)
            CHECK(token == UINT32_MAX);
        else
            CHECK(token == last + 1U);
        last = token;
        if (scenario == 158U)
        {
            NetworkFrames_Pause();
            CHECK(NetworkFrames_Resume() == SYS_ERR_BUSY);
        }
        CHECK(NetworkFrames_ReleaseView(token) == SYS_OK);
        NetworkFrames_BeginStop();
        CHECK(NetworkFrames_Retired() && NetworkFrames_Source() != NULL);
    }

    if (scenario == 157U)
    {
        CHECK(NetworkFrames_Begin() == SYS_OK && NetworkFrames_Resume() == SYS_OK);
        CHECK(NetworkFrames_AcquireView(&view, &token) == NETWORK_FRAME_INVALID &&
            view.data == NULL && token == 0U && NetworkFrames_Drained());
        CHECK(NetworkFrames_ReleaseView(UINT32_MAX) == SYS_ERR_INVALID_STATE);
        NetworkFrames_Poll();
        owner = RUNTIME_TARGET_CAMERA;
        CHECK(!App_MessagesReceive(APP_CHANNEL_NETWORK_TO_CAMERA, &message));
        owner = RUNTIME_TARGET_NETWORK;
        NetworkFrames_BeginStop();
        CHECK(NetworkFrames_Retired());
    }
    CHECK(g_network_frame_releases == rounds * (scenario == 158U ? 2U : 1U));
    return 0U;
}


extern uint32_t g_video_test_capture, g_video_test_arp, g_video_test_arp_requests;
extern uint32_t g_video_test_packets, g_video_test_frame_bytes, g_video_test_id, g_video_test_errors;
extern uint32_t g_video_test_busy, g_video_test_busy_seen;
void Test_VideoExpect(uint32_t bytes, uint32_t offer_ms, uint32_t crc);
extern uint32_t g_video_test_echo_packets;
void Test_DhcpEchoInject(void);

volatile uint32_t g_udp_video_assertions;
volatile uint32_t g_udp_video_metrics[10];
#define VIDEO_CHECK(condition) do { ++g_udp_video_assertions; CHECK(condition); } while (0)

//每轮先推进真实 CameraService，再由 NetworkTask 执行生产 UDP Video。
static uint32_t Test_VideoStep(void)
{
    uint32_t before = g_video_test_packets;
    Test_PollHardware(RUNTIME_TARGET_CAMERA);
    Test_NetworkTick(10U);
    VIDEO_CHECK(g_video_test_packets - before <= 2U);
    VIDEO_CHECK(g_video_test_errors == 0U);
    return 0U;
}

static uint32_t Test_VideoStart(const AppV3Context_t *context, uint8_t address, bool arp)
{
    NetworkServiceConfig_t config = Test_NetworkConfig(NETWORK_SERVICE_MODE_UDP_VIDEO, address);
    VIDEO_CHECK(Test_NetworkViewBoot(context, false) == 0U);
    g_network_link = 1U;
    g_network_dhcp_server = address == ETH_ADDRESS_DHCP;
    g_video_test_capture = 1U;
    g_video_test_arp = arp;
    config.peer_ipv4 = UINT32_C(0xC0A83201);
    config.peer_port = 5006U;
    config.profile = NETWORK_SERVICE_UDP_VIDEO_PROFILE_V1;
    owner = RUNTIME_TARGET_CONTROL;
    VIDEO_CHECK(NetworkService_RequestConfig(2U, NETWORK_SERVICE_START, config) == SYS_OK);
    VIDEO_CHECK(Test_ServiceStep(RUNTIME_TARGET_NETWORK) == SYS_OK);
    Test_PollHardware(RUNTIME_TARGET_NETWORK);
    VIDEO_CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_NETWORK, 2U, APP_V3_HW_ACTIVE, SYS_OK));
    return 0U;
}

static uint32_t Test_VideoReady(void)
{
    uint32_t i;
    for (i = 0U; i < 120U && (g_network_status.flags & NETWORK_SERVICE_UDP_VIDEO_READY) == 0U; ++i)
    {
        Test_PollHardware(RUNTIME_TARGET_CAMERA);
        Test_NetworkTick(100U);
    }
    VIDEO_CHECK(g_network_status.flags == (3U | NETWORK_SERVICE_UDP_VIDEO_READY) &&
        g_network_status.tcp_listen.used == 0U && g_network_status.tcp_pcb.used == 0U);
    return 0U;
}

static uint32_t Test_VideoOffer(uint32_t length, uint32_t crc)
{
    uint32_t i, camera_tick = 0U;
    g_network_frame_bytes = length;
    g_network_frame_ready = 1U;
    for (i = 0U; i < 12U && g_network_frame_ready != 0U; ++i)
    {
        camera_tick = g_hardware.now_ms;
        VIDEO_CHECK(Test_VideoStep() == 0U);
    }
    VIDEO_CHECK(g_network_frame_ready == 0U);
    //上一轮只取得原始相机帧。后续 OFFER、复制和发送使用更晚的 Network 时间。
    Test_VideoExpect(length, camera_tick, crc);
    return 0U;
}

static uint32_t Test_VideoUntilPackets(uint32_t goal)
{
    uint32_t i;
    for (i = 0U; i < 32U && g_video_test_packets < goal; ++i)
        VIDEO_CHECK(Test_VideoStep() == 0U);
    VIDEO_CHECK(g_video_test_packets == goal);
    return 0U;
}

static uint32_t Test_VideoFrame(uint32_t length, uint32_t crc)
{
    uint32_t pieces = (length + 1363U) / 1364U;
    uint32_t previous = g_video_test_packets;
    uint32_t frames = g_network_status.udp_video.frames_sent;

    VIDEO_CHECK(Test_VideoOffer(length, crc) == 0U);
    VIDEO_CHECK(Test_VideoUntilPackets(previous + pieces) == 0U);
    VIDEO_CHECK(g_video_test_frame_bytes == length);
    VIDEO_CHECK(Test_VideoStep() == 0U);
    VIDEO_CHECK(g_network_status.udp_video.frames_sent == frames + 1U &&
        g_network_status.udp_video.datagrams_sent == g_video_test_packets &&
        !g_network_status.udp_video.frame_pinned);
    return 0U;
}

static uint32_t Test_VideoStop(uint32_t id)
{
    uint32_t before = g_video_test_packets;
    uint32_t i;
    VIDEO_CHECK(NetworkService_Request(id, NETWORK_SERVICE_STOP, 0U) == SYS_OK);
    VIDEO_CHECK(Test_ServiceStep(RUNTIME_TARGET_NETWORK) == SYS_OK);
    for (i = 0U; i < 8U; ++i)
        VIDEO_CHECK(Test_VideoStep() == 0U);
    VIDEO_CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_NETWORK, id, APP_V3_HW_READY, SYS_OK));
    VIDEO_CHECK(netif_list == NULL && g_network_status.udp_pcb.used == 0U &&
        g_network_status.pbuf.used == 0U && g_network_status.heap.used == 0U &&
        g_video_test_packets == before && !g_network_status.udp_video.frame_pinned);
    owner = RUNTIME_TARGET_NETWORK;
    VIDEO_CHECK(NetworkFrames_Retired());
    owner = RUNTIME_TARGET_CONTROL;
    return 0U;
}

static uint32_t Test_VideoWire(const AppV3Context_t *context, uint32_t scenario)
{
    VIDEO_CHECK(Test_VideoStart(context, ETH_ADDRESS_STATIC, true) == 0U);
    VIDEO_CHECK(Test_VideoReady() == 0U && g_network_status.udp_pcb.used == 1U);
    if (scenario == 159U)
    {
        VIDEO_CHECK(Test_VideoFrame(20U, UINT32_C(0x9c20a247)) == 0U);
        VIDEO_CHECK(Test_VideoFrame(1364U, UINT32_C(0x47c18051)) == 0U);
        VIDEO_CHECK(Test_VideoFrame(1365U, UINT32_C(0x26177e8d)) == 0U);
        VIDEO_CHECK(Test_VideoFrame(4097U, UINT32_C(0x0244cdbd)) == 0U);
        VIDEO_CHECK(g_video_test_packets == 8U && g_network_frame_releases == 4U);
        VIDEO_CHECK(g_network_status.udp_video.bytes_sent == 6846U + 8U * 28U);
    }
    else if (scenario == 160U)
    {
        VIDEO_CHECK(Test_VideoFrame(61440U, UINT32_C(0x94d06a12)) == 0U);
        VIDEO_CHECK(g_video_test_packets == 46U && g_network_frame_releases == 1U &&
            g_network_status.udp_video.bytes_sent == 61440U + 46U * 28U);
    }
    else
    {
        VIDEO_CHECK(Test_VideoFrame(20U, UINT32_C(0x9c20a247)) == 0U &&
            g_video_test_id == UINT32_MAX);
        VIDEO_CHECK(Test_VideoFrame(20U, UINT32_C(0x9c20a247)) == 0U &&
            g_video_test_id == 0U && g_video_test_packets == 2U);
    }
    return Test_VideoStop(3U);
}

static uint32_t Test_VideoLink(const AppV3Context_t *context)
{
    uint32_t i, packets;

    VIDEO_CHECK(Test_VideoStart(context, ETH_ADDRESS_STATIC, false) == 0U);
    g_network_frame_ready = 1U;
    for (i = 0U; i < 70U; ++i)
        VIDEO_CHECK(Test_VideoStep() == 0U);
    VIDEO_CHECK(g_video_test_arp_requests > 0U && g_video_test_arp_requests <= 2U &&
        g_video_test_packets == 0U && g_network_frame_ready == 1U &&
        (g_network_status.flags & NETWORK_SERVICE_UDP_VIDEO_READY) == 0U);
    g_network_frame_ready = 0U;
    g_video_test_arp = 1U;
    VIDEO_CHECK(Test_VideoReady() == 0U);
    VIDEO_CHECK(Test_VideoOffer(4097U, UINT32_C(0x0244cdbd)) == 0U);
    VIDEO_CHECK(Test_VideoUntilPackets(2U) == 0U);
    packets = g_video_test_packets;
    g_network_link = 0U;
    VIDEO_CHECK(Test_VideoStep() == 0U);
    VIDEO_CHECK((g_network_status.flags & NETWORK_SERVICE_UDP_VIDEO_READY) == 0U &&
        g_video_test_packets == packets && !g_network_status.udp_video.frame_pinned &&
        g_network_status.udp_video.frames_dropped == 1U);
    g_network_link = 1U;
    VIDEO_CHECK(Test_VideoReady() == 0U);
    VIDEO_CHECK(Test_VideoFrame(20U, UINT32_C(0x9c20a247)) == 0U &&
        g_video_test_packets == packets + 1U);
    return Test_VideoStop(3U);
}

static uint32_t Test_VideoAddress(const AppV3Context_t *context)
{
    ip4_addr_t address, mask, gateway;
    uint32_t arp_requests, i;
    VIDEO_CHECK(Test_VideoStart(context, ETH_ADDRESS_DHCP, true) == 0U);
    VIDEO_CHECK(Test_VideoReady() == 0U && g_network_status.address.lease_valid &&
        g_network_status.udp_pcb.used == 2U && g_network_status.udp_pcb.peak == 2U);
    VIDEO_CHECK(Test_VideoFrame(20U, UINT32_C(0x9c20a247)) == 0U);
    arp_requests = g_video_test_arp_requests;

    owner = RUNTIME_TARGET_NETWORK;
    mask = *netif_ip4_netmask(netif_list);
    gateway = *netif_ip4_gw(netif_list);
    IP4_ADDR(&address, 192, 168, 50, 9);
    netif_set_addr(netif_list, &address, &mask, &gateway);
    Test_NetworkTick(10U);
    VIDEO_CHECK(Test_VideoReady() == 0U && g_video_test_arp_requests > arp_requests);
    VIDEO_CHECK(Test_VideoFrame(20U, UINT32_C(0x9c20a247)) == 0U);

    owner = RUNTIME_TARGET_NETWORK;
    IP4_ADDR(&address, 192, 168, 51, 2);
    netif_set_addr(netif_list, &address, &mask, &gateway);
    Test_NetworkTick(10U);
    for (i = 0U; i < 12U && netif_list != NULL; ++i)
        VIDEO_CHECK(Test_VideoStep() == 0U);
    VIDEO_CHECK(g_network_status.lifecycle == APP_V3_HW_FAULT &&
        g_network_status.first_fault == SYS_ERR_INVALID_ARG && netif_list == NULL &&
        g_network_status.udp_pcb.used == 0U && g_video_test_packets == 2U);
    return 0U;
}

static uint32_t Test_VideoRestart(const AppV3Context_t *context)
{
    NetworkServiceConfig_t config;
    VIDEO_CHECK(Test_VideoStart(context, ETH_ADDRESS_STATIC, true) == 0U && Test_VideoReady() == 0U);
    VIDEO_CHECK(Test_VideoOffer(4097U, UINT32_C(0x0244cdbd)) == 0U &&
        Test_VideoUntilPackets(2U) == 0U);
    config = Test_NetworkConfig(NETWORK_SERVICE_MODE_ECHO, ETH_ADDRESS_DHCP);
    g_network_dhcp_server = 1U;
    VIDEO_CHECK(NetworkService_RequestConfig(3U, NETWORK_SERVICE_RESTART, config) == SYS_OK);
    VIDEO_CHECK(Test_ServiceStep(RUNTIME_TARGET_NETWORK) == SYS_OK);
    Test_NetworkTick(10U);
    VIDEO_CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_NETWORK, 3U, APP_V3_HW_ACTIVE, SYS_OK));
    {
        uint32_t i;
        for (i = 0U; i < 120U && g_network_status.flags != 7U; ++i)
            Test_NetworkTick(100U);
    }
    VIDEO_CHECK(g_network_status.flags == 7U && g_network_status.udp_pcb.used == 2U &&
        g_network_status.tcp_listen.used == 1U && g_network_status.address.lease_valid &&
        g_network_stop_calls == 1U && g_video_test_packets == 2U &&
        !g_network_status.udp_video.frame_pinned && g_network_status.udp_video.frames_dropped == 1U);
    Test_DhcpEchoInject();
    {
        uint32_t i;
        for (i = 0U; i < 8U && g_video_test_echo_packets == 0U; ++i)
            VIDEO_CHECK(Test_VideoStep() == 0U);
    }
    VIDEO_CHECK(g_video_test_echo_packets == 1U && g_video_test_packets == 2U);
    VIDEO_CHECK(NetworkService_Request(4U, NETWORK_SERVICE_STOP, 0U) == SYS_OK);
    VIDEO_CHECK(Test_ServiceStep(RUNTIME_TARGET_NETWORK) == SYS_OK);
    Test_NetworkTick(10U);
    VIDEO_CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_NETWORK, 4U, APP_V3_HW_READY, SYS_OK));
    VIDEO_CHECK(g_network_status.udp_pcb.used == 0U && netif_list == NULL);
    return 0U;
}

static uint32_t Test_VideoPbufFailure(const AppV3Context_t *context)
{
    struct pbuf *held[16];
    EthUdpTxStats_t stats = {0};
    uint32_t count = 0U, i;

    VIDEO_CHECK(Test_VideoStart(context, ETH_ADDRESS_STATIC, true) == 0U && Test_VideoReady() == 0U);
    VIDEO_CHECK(Test_VideoOffer(1364U, UINT32_C(0x47c18051)) == 0U);
    owner = RUNTIME_TARGET_NETWORK;
    while (count < 16U && (held[count] = pbuf_alloc(PBUF_RAW, 1320U, PBUF_RAM)) != NULL)
        ++count;
    VIDEO_CHECK(count > 0U && count < 16U);
    for (i = 0U; i < 12U && stats.tx_no_memory == 0U; ++i)
    {
        VIDEO_CHECK(Test_VideoStep() == 0U);
        owner = RUNTIME_TARGET_NETWORK;
        eth_udp_tx_get_statistics(&stats);
    }
    VIDEO_CHECK(stats.tx_no_memory == 1U && stats.tx_busy == 0U && g_video_test_packets == 0U);
    while (count != 0U)
        pbuf_free(held[--count]);
    VIDEO_CHECK(Test_VideoUntilPackets(1U) == 0U);
    VIDEO_CHECK(Test_VideoStep() == 0U);
    VIDEO_CHECK(g_network_status.udp_video.frames_sent == 1U &&
        g_network_status.udp_video.send_attempts == 2U && g_network_status.udp_video.send_retries == 1U &&
        g_network_status.heap.used == 0U && g_network_status.pbuf.used == 0U);
    return Test_VideoStop(3U);
}

static uint32_t Test_VideoTxBusy(const AppV3Context_t *context)
{
    uint32_t i;
    VIDEO_CHECK(Test_VideoStart(context, ETH_ADDRESS_STATIC, true) == 0U && Test_VideoReady() == 0U);
    g_video_test_busy = 1U;
    VIDEO_CHECK(Test_VideoFrame(1365U, UINT32_C(0x26177e8d)) == 0U);
    VIDEO_CHECK(g_network_status.udp_tx.tx_busy == 1U && g_network_status.udp_video.send_retries == 1U &&
        g_network_status.udp_video.send_attempts == 3U && g_video_test_packets == 2U);

    g_video_test_busy = 2U;
    VIDEO_CHECK(Test_VideoOffer(20U, UINT32_C(0x9c20a247)) == 0U);
    for (i = 0U; i < 12U && g_video_test_busy != 0U; ++i)
        VIDEO_CHECK(Test_VideoStep() == 0U);
    VIDEO_CHECK(Test_VideoStep() == 0U);
    VIDEO_CHECK(g_video_test_busy == 0U && g_video_test_busy_seen == 2U && g_video_test_packets == 2U &&
        g_network_status.udp_tx.tx_busy == 3U && g_network_status.udp_video.send_retries == 2U &&
        g_network_status.udp_video.send_attempts == 5U && g_network_status.udp_video.frames_dropped == 1U &&
        !g_network_status.udp_video.frame_pinned);
    return Test_VideoStop(3U);
}

static uint32_t Test_VideoLease(const AppV3Context_t *context)
{
    uint32_t i;
    VIDEO_CHECK(Test_VideoStart(context, ETH_ADDRESS_STATIC, true) == 0U && Test_VideoReady() == 0U);
    Test_NetworkTick(1000U);
    VIDEO_CHECK(Test_VideoOffer(4097U, UINT32_C(0x0244cdbd)) == 0U &&
        Test_VideoUntilPackets(2U) == 0U);
    for (i = 0U; i < 4U; ++i)
        Test_PollHardware(RUNTIME_TARGET_NETWORK);
    VIDEO_CHECK(g_video_test_packets == 2U);
    Test_NetworkTick(250U);
    VIDEO_CHECK(Test_VideoStep() == 0U);
    VIDEO_CHECK(g_video_test_packets == 2U && g_network_status.udp_video.frame_timeouts == 1U &&
        g_network_status.udp_video.frames_dropped == 1U && !g_network_status.udp_video.frame_pinned);
    VIDEO_CHECK(Test_VideoFrame(20U, UINT32_C(0x9c20a247)) == 0U);
    return Test_VideoStop(3U);
}

static uint32_t Test_VideoRecovery(const AppV3Context_t *context)
{
    uint32_t i, before;
    VIDEO_CHECK(Test_VideoStart(context, ETH_ADDRESS_DHCP, true) == 0U && Test_VideoReady() == 0U);
    VIDEO_CHECK(Test_VideoFrame(20U, UINT32_C(0x9c20a247)) == 0U);
    before = g_network_ack;
    g_network_fault_result = ETH_MDIO;
    g_network_fault_samples = 3U;
    for (i = 0U; i < 3U; ++i)
        Test_NetworkTick(10U);
    for (i = 0U; i < 12U && netif_list != NULL; ++i)
        VIDEO_CHECK(Test_VideoStep() == 0U);
    VIDEO_CHECK(g_network_status.recovering && g_network_status.lifecycle == APP_V3_HW_FAULT &&
        netif_list == NULL && g_network_status.udp_pcb.used == 0U && g_network_stop_calls == 1U &&
        g_video_test_packets == 1U);
    Test_NetworkTick(490U);
    VIDEO_CHECK(g_network_start_calls == 1U);
    VIDEO_CHECK(Test_VideoReady() == 0U);
    VIDEO_CHECK(g_network_status.recovery_attempts == 1U && g_network_status.recovery_successes == 1U &&
        g_network_ack > before && g_network_status.address.lease_valid && g_network_status.udp_pcb.used == 2U);
    VIDEO_CHECK(Test_VideoFrame(20U, UINT32_C(0x9c20a247)) == 0U &&
        g_video_test_packets == 2U);
    return Test_VideoStop(3U);
}

static uint32_t Test_VideoSoak(const AppV3Context_t *context)
{
    uint32_t i, heap;
    VIDEO_CHECK(Test_VideoStart(context, ETH_ADDRESS_STATIC, true) == 0U && Test_VideoReady() == 0U);
    heap = g_network_status.heap.used;
    for (i = 0U; i < 30U; ++i)
    {
        Test_NetworkTick(2000U);
        VIDEO_CHECK(Test_VideoFrame(2000U, UINT32_C(0x807793fc)) == 0U);
        VIDEO_CHECK(g_network_status.heap.used == heap && g_network_status.pbuf.used == 0U &&
            g_network_status.udp_pcb.used == 1U && g_network_frame_releases == i + 1U);
    }
    VIDEO_CHECK(g_video_test_packets == 60U && g_network_status.udp_video.frames_sent == 30U &&
        g_network_status.udp_video.frames_dropped == 0U && g_network_status.udp_video.release_errors == 0U);
    return Test_VideoStop(3U);
}

typedef struct
{
    uint16_t length;
    uint32_t outstanding;
    uint32_t releases;
    uint8_t sample;
} VideoInvalidSource_t;

static EthUdpVideoAcquire_t Test_VideoInvalidAcquire(void *context, EthUdpVideoFrame_t *frame, uint32_t *token)
{
    VideoInvalidSource_t *source = context;
    if (source->outstanding == 0U)
        return ETH_UDP_VIDEO_UNAVAILABLE;
    frame->data = &source->sample;
    frame->length = source->length;
    *token = source->outstanding;
    return ETH_UDP_VIDEO_ACQUIRED;
}

static err_t Test_VideoInvalidRelease(void *context, uint32_t token)
{
    VideoInvalidSource_t *source = context;
    if (token != source->outstanding || token == 0U)
        return ERR_ARG;
    source->outstanding = 0U;
    ++source->releases;
    return ERR_OK;
}

static uint32_t Test_VideoInvalid(const AppV3Context_t *context)
{
    VideoInvalidSource_t state = {0};
    EthUdpVideoSource_t source = {&state, Test_VideoInvalidAcquire, Test_VideoInvalidRelease};
    EthUdpVideoStats_t stats;
    struct udp_pcb *reserve;
    uint8_t byte = 0U;
    ip4_addr_t peer;
    VIDEO_CHECK(Test_HardwareBoot(context) == 0U);
    g_network_link = 1U;
    VIDEO_CHECK(NetworkService_Request(1U, NETWORK_SERVICE_START, 0U) == SYS_OK);
    VIDEO_CHECK(Test_ServiceStep(RUNTIME_TARGET_NETWORK) == SYS_OK);
    Test_NetworkTick(10U);
    VIDEO_CHECK(Test_ReadHardwareResult(RUNTIME_TARGET_NETWORK, 1U, APP_V3_HW_ACTIVE, SYS_OK));
    Test_NetworkTick(10U);
    VIDEO_CHECK(g_network_status.udp_pcb.used == 1U && netif_list != NULL);
    owner = RUNTIME_TARGET_NETWORK;

    IP4_ADDR(&peer, 192, 168, 50, 1);
    reserve = udp_new_ip_type(IPADDR_TYPE_V4);
    VIDEO_CHECK(reserve != NULL && lwip_stats.memp[MEMP_UDP_PCB]->used == 2U);
    VIDEO_CHECK(eth_udp_video_init(netif_list, &peer, 5006U, &source) == ERR_MEM &&
        lwip_stats.memp[MEMP_UDP_PCB]->used == 2U);
    udp_remove(reserve);
    VIDEO_CHECK(eth_udp_video_init(netif_list, &peer, 5006U, &source) == ERR_OK);
    source.acquire = NULL;
    source.release = NULL;
    VIDEO_CHECK(eth_udp_tx_send(&byte, 0U) == ERR_ARG);
    VIDEO_CHECK(eth_udp_tx_send(&byte, 1393U) == ERR_ARG);
    VIDEO_CHECK(eth_udp_tx_send(NULL, 1U) == ERR_ARG);
    eth_udp_video_resume();
    state.outstanding = 1U;
    state.length = 0U;
    eth_udp_video_poll();
    state.outstanding = 2U;
    state.length = 61441U;
    eth_udp_video_poll();
    eth_udp_video_get_statistics(&stats);
    VIDEO_CHECK(stats.source_errors == 2U && stats.frames_dropped == 2U && stats.send_attempts == 0U &&
        state.releases == 2U && !stats.frame_pinned);
    eth_udp_video_begin_stop();
    VIDEO_CHECK(eth_udp_video_finish_stop() == ERR_OK && lwip_stats.memp[MEMP_UDP_PCB]->used == 1U);
    owner = RUNTIME_TARGET_CONTROL;
    return Test_VideoStop(2U);
}

static uint32_t Test_VideoStopInFlight(const AppV3Context_t *context)
{
    VIDEO_CHECK(Test_VideoStart(context, ETH_ADDRESS_STATIC, true) == 0U && Test_VideoReady() == 0U);
    VIDEO_CHECK(Test_VideoOffer(4097U, UINT32_C(0x0244cdbd)) == 0U &&
        Test_VideoUntilPackets(2U) == 0U);
    Test_PollHardware(RUNTIME_TARGET_CAMERA);
    Test_PollHardware(RUNTIME_TARGET_NETWORK);
    VIDEO_CHECK(g_network_status.udp_video.frame_pinned &&
        g_video_test_packets == 2U && g_network_frame_releases == 1U);
    VIDEO_CHECK(Test_VideoStop(3U) == 0U);
    VIDEO_CHECK(g_video_test_packets == 2U && g_network_status.udp_video.frames_sent == 0U &&
        g_network_status.udp_video.frames_dropped == 1U &&
        g_network_status.udp_video.release_errors == 0U && g_network_frame_releases == 1U);
    return 0U;
}

static uint32_t Test_VideoScenario(const AppV3Context_t *context, uint32_t scenario)
{
    uint32_t result;
    switch (scenario)
    {
    case 159U: case 160U: case 161U: result = Test_VideoWire(context, scenario); break;
    case 162U: result = Test_VideoLink(context); break;
    case 163U: result = Test_VideoAddress(context); break;
    case 164U: result = Test_VideoRestart(context); break;
    case 165U: result = Test_VideoPbufFailure(context); break;
    case 166U: result = Test_VideoTxBusy(context); break;
    case 167U: result = Test_VideoLease(context); break;
    case 168U: result = Test_VideoRecovery(context); break;
    case 169U: result = Test_VideoSoak(context); break;
    case 170U: result = Test_VideoInvalid(context); break;
    default: result = Test_VideoStopInFlight(context); break;
    }
    g_udp_video_metrics[0] = g_network_status.heap.peak;
    g_udp_video_metrics[1] = g_network_status.pbuf.peak;
    g_udp_video_metrics[2] = g_network_status.udp_pcb.peak;
    g_udp_video_metrics[3] = g_network_status.udp_tx.tx_busy;
    g_udp_video_metrics[4] = g_network_status.udp_video.frames_sent;
    g_udp_video_metrics[5] = g_network_status.udp_video.frames_dropped;
    g_udp_video_metrics[6] = g_network_status.udp_video.datagrams_sent;
    g_udp_video_metrics[7] = g_network_status.udp_video.bytes_sent;
    g_udp_video_metrics[8] = g_video_test_packets;
    g_udp_video_metrics[9] = g_network_status.udp_tx.tx_no_memory;
    return result;
}

uint32_t AppV3_TestRun(uint32_t scenario)
{
    const AppV3Context_t *context;
    AppMessage_t startup_message = {.type = APP_MESSAGE_START};
    uint32_t filler_index;

    CHECK(sizeof(AppV3ServiceCommand_t) == 16U);
    CHECK(sizeof(AppMessage_t) == 52U);
    CHECK(offsetof(AppMessage_t, frame) == 28U);
    CHECK(sizeof(IpcApplicationStatus_t) == 80U);
    fixture_video.output = VIDEO_OUTPUT_USB_UVC;
    fixture_video.camera = (CameraConfig_t){160U, 120U, CAMERA_PIXEL_FORMAT_YUV422};
    fixture_storage.record_fps = 25U;

    if (scenario == 0U)
    {
        fixture_missing_config = true;
        CHECK(App_Init() == SYS_ERR_INVALID_STATE);
        return 0U;
    }

    if (scenario >= 15U && scenario <= 17U)
    {
        check_boot_order = true;
        fail_thread = scenario == 16U ? 2U : 0U;
        if (scenario == 16U)
        {
            CHECK(App_TasksCreate() == SYS_ERR_NO_RESOURCE);
            CHECK(App_TasksRecordInitialization(SYS_OK) == SYS_ERR_INVALID_STATE);
            CHECK(App_TasksReleaseBoot() == SYS_ERR_INVALID_STATE);
            CHECK(g_app_tasks_debug.created_tasks == 1U && g_app_tasks_debug.boot_released == 0U);
            return 0U;
        }

        CHECK(App_TasksCreate() == SYS_OK && g_app_tasks_debug.created_tasks == RUNTIME_TARGET_COUNT);
        CHECK(App_TasksCreate() == SYS_ERR_INVALID_STATE && created_threads == RUNTIME_TARGET_COUNT);
        CHECK(App_TasksReleaseBoot() == SYS_ERR_INVALID_STATE);
        if (scenario == 17U)
        {
            CHECK(App_TasksRecordInitialization(SYS_ERR_IO) == SYS_ERR_IO);
            scheduler = taskSCHEDULER_RUNNING;
            CHECK(App_TasksReleaseBoot() == SYS_ERR_INVALID_STATE);
            CHECK(g_app_tasks_debug.prepared == 0U && g_app_tasks_debug.boot_released == 0U);
            return 0U;
        }

        CHECK(App_Init() == SYS_OK);
        CHECK(App_TasksRecordInitialization(SYS_OK) == SYS_OK && g_app_tasks_debug.prepared == 1U);
        CHECK(App_TasksReleaseBoot() == SYS_ERR_INVALID_STATE);
        scheduler = taskSCHEDULER_RUNNING;
        CHECK(App_TasksReleaseBoot() == SYS_OK && g_app_tasks_debug.boot_released == 1U);
        return 0U;
    }

    if (scenario == 18U)
        return Test_PrivateQueuesAfterStartup();

    CHECK(App_Init() == SYS_OK);
    context = AppV3_GetContext();
    CHECK(context->video == &fixture_video && context->storage == &fixture_storage);
    CHECK(App_MessagesInit() == SYS_OK);

#if APP_V3_BOARD_SMOKE != APP_V3_BOARD_SMOKE_OFF
    if (scenario >= 53U && scenario <= 57U)
        return Test_BoardSmoke(scenario);
#if APP_V3_BOARD_STRESS != APP_V3_BOARD_STRESS_OFF
    if (scenario >= 58U && scenario <= 62U)
        return Test_BoardStress(scenario);
#endif
#endif

#if APP_V3_VERIFY_PRODUCT
    if (scenario == 104U)
        return Test_ProductRejectsArchivedOperations(context);
#endif
#if APP_V3_RAW_UVC_TEST
    if (scenario >= 75U && scenario <= 82U)
        return Test_RawUvcTransport(context, scenario);
#endif
#if APP_V3_JOINT_BOARD_TEST
    if (scenario >= 98U && scenario <= 103U)
        return Test_JointJpeg(context, scenario);
#endif
#if APP_V3_RECORD_BOARD_TEST
    if (scenario >= 96U && scenario <= 97U)
        return Test_RecordBoard(context, scenario);
#endif
    if (scenario >= 159U && scenario <= 171U)
        return Test_VideoScenario(context, scenario);
    if (scenario == 147U)
        return Test_NetworkViewSource(context);
    if (scenario == 148U || scenario == 149U)
        return Test_NetworkViewPublish(context, scenario);
    if (scenario == 150U || scenario == 151U)
        return Test_NetworkViewWithdraw(context, scenario);
    if (scenario == 152U || scenario == 153U)
        return Test_NetworkViewPins(context, scenario);
    if (scenario == 154U)
        return Test_NetworkStopFrameBackpressure(context, scenario);
    if (scenario == 155U)
        return Test_NetworkViewStopPin(context);
    if (scenario >= 156U && scenario <= 158U)
        return Test_NetworkViewCycles(context, scenario);
    if (scenario == 141U)
        return Test_NetworkTypedStart(context);
    if (scenario == 142U)
        return Test_NetworkTypedInvalid(context);
    if (scenario == 143U)
        return Test_NetworkTypedBackpressure(context);
    if (scenario == 144U)
        return Test_NetworkTypedRestart(context);
    if (scenario == 145U || scenario == 146U)
        return Test_NetworkTypedRecovery(context, scenario);
    if (scenario == 126U)
        return Test_NetworkCommandBackpressure(context);
    if (scenario == 124U || scenario == 125U)
        return Test_NetworkTransportResources(context, scenario);
    if (scenario == 127U || (scenario >= 121U && scenario <= 123U))
        return Test_NetworkAcceptanceProducer(context, scenario);
    if (scenario == 119U || scenario == 128U || scenario == 130U ||
        scenario == 136U || scenario == 140U)
        return Test_NetworkBrowser(context, scenario);
    if (scenario >= 137U && scenario <= 139U)
        return Test_NetworkStopFrameBackpressure(context, scenario);
    if (scenario == 134U)
        return Test_NetworkFrames(context, scenario);
    if ((scenario >= 129U && scenario <= 133U) || scenario == 135U)
        return Test_NetworkFault(context, scenario);
    if (scenario == 118U)
        return Test_NetworkDhcpHttp(context);
    if (scenario == 117U)
        return Test_NetworkRetirementGate(context);
    if (scenario == 116U)
        return Test_NetworkSupervisor(context);
    if (scenario >= 109U && scenario <= 115U)
        return Test_NetworkFrames(context, scenario);
    if (scenario == 120U || (scenario >= 105U && scenario <= 108U))
        return Test_NetworkLifecycle(context, scenario);
    if (scenario >= 92U && scenario <= 95U)
        return Test_Supervisor(context, scenario);
    if (scenario >= 88U && scenario <= 91U)
        return Test_Recording(context, scenario);
    if (scenario >= 70U && scenario <= 74U)
        return Test_FrameTransport(context, scenario);

    if (scenario >= 63U && scenario <= 69U)
        return Test_UsbSuspend(context, scenario);

    switch (scenario)
    {
        case 24U: return Test_BusinessIsolation(context);
        case 25U: return Test_BusinessBackpressure(context);
        case 26U: return Test_BusinessCommandFaults(context);
        case 27U: return Test_BusinessSubscribers(context);
        case 28U:
        case 29U: return Test_BusinessStartupFailure(context, scenario == 29U);
        case 30U:
            CHECK(ControlTask_Create() == SYS_OK);
            scheduler = taskSCHEDULER_RUNNING;
            run_control_business = true;
            notify_fails = true;
            if (setjmp(task_exit) == 0)
                scheduled_entry(scheduled_argument);
            CHECK(waited == 3U && business_event_count == 2U && published_count == 1U);
            CHECK(business_events[0].command_id == 1U && business_events[0].simulated_running);
            CHECK(business_events[1].command_id == 2U && business_events[1].simulated_running);
            CHECK(g_failure == 0U);
            return 0U;
        case 31U:
        {
            uint32_t created;
            CHECK(AppV3_StartServices(&created) == SYS_OK && created == 4U);
            CHECK(scheduled_entry == AppV3_StorageRun);
            scheduler = taskSCHEDULER_RUNNING;
            CHECK(App_TasksReleaseBoot() == SYS_OK);
            owner = RUNTIME_TARGET_CAMERA;
            CHECK(AppV3_InitService(owner, context) == SYS_OK && AppV3_ReportInitialization(owner, SYS_OK) == SYS_OK);
            owner = RUNTIME_TARGET_USB;
            CHECK(AppV3_InitService(owner, context) == SYS_OK && AppV3_ReportInitialization(owner, SYS_OK) == SYS_OK);
            owner = RUNTIME_TARGET_STORAGE;
            run_storage_business = true;
            notify_fails = true;
            if (setjmp(task_exit) == 0)
                scheduled_entry(scheduled_argument);
            CHECK(waited == 4U && business_event_count == 2U && g_failure == 0U);
            CHECK(business_events[0].simulated_running && business_events[0].command_id == 1U);
            CHECK(!business_events[1].simulated_running && business_events[1].command_id == 2U);
            return 0U;
        }
        case 32U: return Test_IpcResult(context);
        case 33U: return Test_SharedCommandId(context);
        case 34U: return Test_UnsubscribeDuringCallback(context);
        case 35U:
            scheduler = taskSCHEDULER_RUNNING;
            return Test_ExistingMessageChannels();
        case 36U: return Test_ResultBackpressure(context);
        case 37U: return Test_RequestReservationRollback(context);
        case 38U: return Test_CameraHardware(context);
        case 39U:
        case 40U: return Test_CameraStopFailure(context, scenario == 39U);
        case 41U:
        case 42U: return Test_UsbHardware(context, scenario == 42U);
        case 43U:
        case 44U: return Test_StorageHardware(context, scenario == 44U);
        case 45U: return Test_UsbDisconnect(context);
        case 46U: return Test_CameraFrameReleaseFailure(context);
        case 47U: return Test_StorageMountFacts(context);
        case 48U: return Test_HardwareReplyBackpressure(context);
        case 49U: return Test_UsbConfigurationFailure(context);
        case 50U:
        case 51U: return Test_UsbRegisterRollback(context, scenario == 51U);
        case 52U: return Test_UsbRegisterResultBackpressure(context);
        default: break;
    }
    if (scenario >= 19U)
    {
        scheduler = taskSCHEDULER_RUNNING;
        if (scenario <= 21U)
            return Test_EventLoopR1(scenario - 19U);
        return Test_RecordSignalFailure(scenario == 23U, context);
    }

    if (scenario == 8U || scenario == 9U)
    {
        AppV3Queue_t queue, replacement;
        UBaseType_t capacity, space;
        AppMessage_t item = {.type = APP_MESSAGE_START};
        scheduler = taskSCHEDULER_RUNNING;
        AppV3Queue_t reserved[4U];
        CHECK(AppV3_GetStartupQueue(&queue) == SYS_OK);
        for (uint32_t private_index = 0U; private_index < 4U; ++private_index)
            CHECK(AppV3Queue_Alloc(sizeof(item), 4U, &reserved[private_index]) == SYS_OK);
        CHECK(AppV3Queue_Alloc(sizeof(item), 1U, &replacement) == SYS_ERR_NO_RESOURCE);
        CHECK(AppV3Queue_Query(queue, &capacity, &space) == SYS_OK && capacity == 4U && space == 4U);
        CHECK(AppV3Queue_Subscribe(queue, owner) == SYS_OK);
        CHECK(AppV3Queue_Free(queue) == SYS_ERR_BUSY);
        notify_fails = true;
        item.command_id = 11U;
        CHECK(AppV3Queue_Put(queue, &item, 0U) == SYS_OK);
        item.command_id = 12U;
        CHECK(AppV3Queue_Put(queue, &item, 0U) == SYS_OK);
        CHECK(AppV3Queue_Put(queue, &item, 0U) == SYS_OK);
        CHECK(AppV3Queue_Put(queue, &item, 0U) == SYS_OK);
        CHECK(AppV3Queue_Put(queue, &item, 0U) == SYS_ERR_BUSY);
        CHECK(AppV3Queue_Get(queue, &item, 0U) == SYS_OK && item.command_id == 11U);
        if (scenario == 9U)
        {
            CHECK(AppV3Queue_GetFromIsr(queue, &item) == SYS_ERR_INVALID_STATE);
            exception = 3U;
            CHECK(AppV3Queue_GetFromIsr(queue, &item) == SYS_ERR_INVALID_STATE);
            exception = 16U;
            --irq_priority;
            CHECK(AppV3Queue_GetFromIsr(queue, &item) == SYS_ERR_INVALID_STATE);
            ++irq_priority;
            CHECK(AppV3Queue_Free(queue) == SYS_ERR_INVALID_STATE);
            CHECK(AppV3Queue_GetFromIsr(queue, &item) == SYS_OK && item.command_id == 12U);
            CHECK(AppV3Queue_PutFromIsr(queue, &item) == SYS_OK);
            exception = 0U;
        }
        CHECK(AppV3Queue_Unsubscribe(queue, owner) == SYS_OK);
        CHECK(AppV3Queue_Free(queue) == SYS_ERR_BUSY);
        CHECK(AppV3Queue_Get(queue, &item, 0U) == SYS_OK && item.command_id == 12U);
        CHECK(AppV3Queue_Get(queue, &item, 0U) == SYS_OK && item.command_id == 12U);
        CHECK(AppV3Queue_Get(queue, &item, 0U) == SYS_OK && item.command_id == 12U);
        blocking_probe = true;
        pinned_queue = queue;
        CHECK(AppV3Queue_Get(queue, &item, 1U) == SYS_ERR_TIMEOUT && during_wait == SYS_ERR_BUSY);
        blocking_probe = false;
        CHECK(AppV3Queue_Free(queue) == SYS_OK);
        CHECK(AppV3Queue_Free(queue) == SYS_ERR_NOT_FOUND);
        CHECK(AppV3Queue_Alloc(sizeof(item), 2U, &replacement) == SYS_OK);
        CHECK(AppV3Queue_Get(queue, &item, 0U) == SYS_ERR_NOT_FOUND);
        CHECK(g_failure == 0U);
        return 0U;
    }

    if (scenario == 10U || scenario == 11U)
    {
        AppV3RecordRef_t references[5] = {{0}}, stale;
        RuntimeEventTarget_t camera = RUNTIME_TARGET_CAMERA;
        uint32_t holder_index;
        scheduler = taskSCHEDULER_RUNNING;
        CHECK(AppV3Record_Open(camera, 0U, &references[0]) == SYS_ERR_BUSY);
        blocking_probe = true;
        CHECK(AppV3Record_Open(camera, 1U, &references[0]) == SYS_ERR_TIMEOUT);
        blocking_probe = false;
        if (scenario == 11U)
        {
            owner = camera;
            fixture_camera_result = SYS_ERR_IO;
            CHECK(AppV3_InitService(owner, context) == SYS_ERR_IO);
            owner = RUNTIME_TARGET_CONTROL;
            CHECK(AppV3Record_Open(camera, 1U, &references[0]) == SYS_ERR_IO);
            CHECK(AppV3Record_Destroy(camera) == SYS_ERR_INVALID_STATE);
            CHECK(g_failure == 0U);
            return 0U;
        }
        record_probe = true;
        record_context = context;
        CHECK(AppV3Record_Open(camera, 1U, &references[0]) == SYS_OK);
        record_probe = false;
        CHECK(references[0].instance->config == context && references[0].instance->owner == camera);
        for (holder_index = 1U; holder_index < 4U; ++holder_index)
            CHECK(AppV3Record_Open(camera, 0U, &references[holder_index]) == SYS_OK);
        CHECK(AppV3Record_Open(camera, 0U, &references[4]) == SYS_ERR_NO_RESOURCE);
        owner = camera;
        CHECK(AppV3Record_Close(&references[0]) == SYS_ERR_NOT_FOUND);
        CHECK(AppV3_InitService(owner, context) == SYS_ERR_ALREADY_EXISTS);
        CHECK(AppV3Record_Destroy(camera) == SYS_ERR_BUSY);
        owner = RUNTIME_TARGET_CONTROL;
        stale = references[0];
        for (holder_index = 0U; holder_index < 4U; ++holder_index)
            CHECK(AppV3Record_Close(&references[holder_index]) == SYS_OK);
        CHECK(AppV3Record_Close(&stale) == SYS_ERR_NOT_FOUND);
        owner = camera;
        CHECK(AppV3Record_Destroy(camera) == SYS_OK);
        CHECK(AppV3Record_Open(camera, 0U, &references[0]) == SYS_ERR_BUSY);
        CHECK(g_failure == 0U);
        return 0U;
    }

    if (scenario == 12U)
    {
        AppV3EventLoop_t loop = {.initialized = false};
        AppV3Queue_t queue;
        AppMessage_t item = {.type = APP_MESSAGE_START};
        uint32_t events;
        scheduler = taskSCHEDULER_RUNNING;
        event_test = true;
        notify_fails = true;
        CHECK(AppV3_GetStartupQueue(&queue) == SYS_OK);
        item.command_id = 1U;
        CHECK(AppV3Queue_Put(queue, &item, 0U) == SYS_OK);
        CHECK(AppV3EventLoop_Init(&loop, owner) == SYS_OK);
        CHECK(AppV3EventLoop_Subscribe(&loop, queue, Test_QueueReadable, NULL) == SYS_OK);
        item.command_id = 2U;
        CHECK(AppV3Queue_Put(queue, &item, 0U) == SYS_OK);
        CHECK(AppV3EventLoop_Step(&loop, 20U, &events) == SYS_OK && event_count == 2U && waited == 1U);
        CHECK(AppV3EventLoop_Step(&loop, 20U, &events) == SYS_ERR_TIMEOUT && waited == 2U);
        exception = 16U;
        CHECK(AppV3EventLoop_Step(&loop, 20U, &events) == SYS_ERR_INVALID_STATE && waited == 2U);
        exception = 0U;
        owner = RUNTIME_TARGET_CAMERA;
        CHECK(AppV3EventLoop_Unsubscribe(&loop) == SYS_ERR_INVALID_STATE);
        owner = RUNTIME_TARGET_CONTROL;
        CHECK(AppV3EventLoop_Unsubscribe(&loop) == SYS_OK);
        CHECK(AppV3Queue_Free(queue) == SYS_OK);
        return 0U;
    }

    if (scenario == 1U)
    {
        CHECK(AppV3_FindService(RUNTIME_TARGET_CONTROL) == NULL);
        CHECK(AppV3_FindService(RUNTIME_TARGET_IPC) == NULL);
        CHECK(AppV3_FindService(RUNTIME_TARGET_COUNT) == NULL);
        CHECK(*AppV3_FindService(RUNTIME_TARGET_CAMERA) == RUNTIME_TARGET_CAMERA);
        CHECK(*AppV3_FindService(RUNTIME_TARGET_USB) == RUNTIME_TARGET_USB);
        CHECK(*AppV3_FindService(RUNTIME_TARGET_STORAGE) == RUNTIME_TARGET_STORAGE);
        CHECK(AppV3_InitService(RUNTIME_TARGET_USB, context) == SYS_ERR_INVALID_STATE);
        CHECK(AppV3_ReportInitialization(RUNTIME_TARGET_USB, SYS_OK) == SYS_ERR_INVALID_STATE);
        return 0U;
    }

    if (scenario == 7U)
    {
        uint32_t created;
        fail_thread = 2U;
        CHECK(AppV3_StartServices(&created) == SYS_ERR_NO_RESOURCE);
        CHECK(created == 1U && created_threads == 2U);
        CHECK(AppV3_StartServices(&created) == SYS_ERR_ALREADY_EXISTS && created == 0U);
        return 0U;
    }
    if (scenario == 5U)
    {
        uint32_t created;
        CHECK(AppV3_StartServices(&created) == SYS_OK && created == 4U);
        CHECK(AppV3_StartServices(&created) == SYS_ERR_ALREADY_EXISTS && created == 0U);
        CHECK(scheduled_stack_words == 2048U && scheduled_priority == 2U);
    }

    if (scenario == 6U || scenario == 14U)
    {
        CHECK(ControlTask_Create() == SYS_OK);
        CHECK(scheduled_stack_words == 768U && scheduled_priority == 2U);
        scheduler = taskSCHEDULER_RUNNING;
        owner = RUNTIME_TARGET_CAMERA;
        notify_fails = true;
        if (scenario == 6U)
        {
            fixture_camera_result = SYS_ERR_IO;
            CHECK(AppV3_InitService(owner, context) == SYS_ERR_IO);
            CHECK(AppV3_ReportInitialization(owner, SYS_ERR_IO) == SYS_OK);
        }
        owner = RUNTIME_TARGET_CONTROL;
        if (setjmp(task_exit) == 0)
            scheduled_entry(scheduled_argument);
        CHECK(waited == 2U && published_count == 1U);
        CHECK(published.last_fault == (scenario == 6U ? SYS_ERR_IO : SYS_ERR_TIMEOUT));
        CHECK(g_failure == 0U);
        return 0U;
    }

    scheduler = taskSCHEDULER_RUNNING;
    if (scenario == 2U)
    {
        owner = RUNTIME_TARGET_CAMERA;
        CHECK(AppV3_InitService(owner, context) == SYS_OK);
        CHECK(AppV3_InitService(owner, context) == SYS_ERR_ALREADY_EXISTS);
        CHECK(AppV3_ReportInitialization(owner, SYS_OK) == SYS_OK);
        owner = RUNTIME_TARGET_USB;
        CHECK(AppV3_InitService(owner, context) == SYS_OK);
        CHECK(AppV3_ReportInitialization(owner, SYS_OK) == SYS_OK);
        owner = RUNTIME_TARGET_STORAGE;
        CHECK(AppV3_InitService(owner, context) == SYS_OK);
        CHECK(AppV3_ReportInitialization(owner, SYS_OK) == SYS_OK);
        owner = RUNTIME_TARGET_NETWORK;
        CHECK(AppV3_InitService(owner, context) == SYS_OK);
        CHECK(AppV3_ReportInitialization(owner, SYS_OK) == SYS_OK);
        owner = RUNTIME_TARGET_CONTROL;
        CHECK(AppV3_DrainInitialization() == SYS_OK);
        CHECK(published_count == 1U && published.result == SYS_OK);
        return 0U;
    }

    if (scenario == 3U)
    {
        fixture_camera_result = SYS_ERR_IO;
        owner = RUNTIME_TARGET_CAMERA;
        CHECK(AppV3_InitService(owner, context) == SYS_ERR_IO);
        CHECK(AppV3_ReportInitialization(owner, SYS_ERR_IO) == SYS_OK);
        owner = RUNTIME_TARGET_CONTROL;
        CHECK(AppV3_DrainInitialization() == SYS_OK && published.result == SYS_ERR_IO);
        fixture_storage.record_fps = 0U;
        owner = RUNTIME_TARGET_STORAGE;
        CHECK(AppV3_InitService(owner, context) == SYS_ERR_INVALID_ARG);
        CHECK(AppV3_ReportInitialization(owner, SYS_ERR_INVALID_ARG) == SYS_OK);
        owner = RUNTIME_TARGET_USB;
        CHECK(AppV3_InitService(owner, context) == SYS_OK);
        CHECK(AppV3_ReportInitialization(owner, SYS_OK) == SYS_OK);
        owner = RUNTIME_TARGET_CONTROL;
        CHECK(AppV3_DrainInitialization() == SYS_OK && published.last_fault == SYS_ERR_IO);
        return 0U;
    }

    if (scenario == 4U)
    {
        owner = RUNTIME_TARGET_USB;
        notify_fails = true;
        CHECK(AppV3_ReportInitialization(owner, SYS_OK) == SYS_ERR_INVALID_STATE);
        CHECK(AppV3_InitService(owner, context) == SYS_OK);
        CHECK(AppV3_ReportInitialization(owner, SYS_OK) == SYS_OK);
        owner = RUNTIME_TARGET_CONTROL;
        CHECK(AppV3_DrainInitialization() == SYS_OK && published_count == 0U);
        CHECK(AppV3_DrainInitialization() == SYS_OK && published_count == 0U);
        return 0U;
    }

    if (scenario == 13U)
    {
        AppV3Queue_t queue;
        CHECK(AppV3_GetStartupQueue(&queue) == SYS_OK);
        startup_message.type = APP_MESSAGE_ACK;
        startup_message.source = RUNTIME_TARGET_STORAGE;
        CHECK(AppV3Queue_Put(queue, &startup_message, 0U) == SYS_OK);
        startup_message.type = APP_MESSAGE_START;
        startup_message.source = owner;
        CHECK(App_MessagesSend(APP_CHANNEL_CONTROL, &startup_message) == SYS_OK);
        owner = RUNTIME_TARGET_USB;
        CHECK(AppV3_InitService(owner, context) == SYS_OK);
        CHECK(AppV3_ReportInitialization(owner, SYS_OK) == SYS_OK);
        CHECK(AppV3_ReportInitialization(owner, SYS_OK) == SYS_OK);
        owner = RUNTIME_TARGET_CONTROL;
        CHECK(AppV3_DrainInitialization() == SYS_OK && published_count == 0U);
        CHECK(App_MessagesReceive(APP_CHANNEL_CONTROL, &startup_message));
        CHECK(startup_message.type == APP_MESSAGE_START);
        CHECK(AppV3_ExpireInitialization() == SYS_OK && published.result == SYS_ERR_TIMEOUT);
        owner = RUNTIME_TARGET_CAMERA;
        CHECK(AppV3_InitService(owner, context) == SYS_OK);
        CHECK(AppV3_ReportInitialization(owner, SYS_OK) == SYS_OK);
        owner = RUNTIME_TARGET_STORAGE;
        CHECK(AppV3_InitService(owner, context) == SYS_OK);
        CHECK(AppV3_ReportInitialization(owner, SYS_OK) == SYS_OK);
        owner = RUNTIME_TARGET_CONTROL;
        CHECK(AppV3_DrainInitialization() == SYS_OK && published_count == 1U);
        CHECK(published.result == SYS_ERR_TIMEOUT);
        return 0U;
    }

    CHECK(scenario == 5U);
    startup_message.source = RUNTIME_TARGET_CONTROL;
    startup_message.type = APP_MESSAGE_START;
    AppV3Queue_t queue;
    CHECK(AppV3_GetStartupQueue(&queue) == SYS_OK);
    for (filler_index = 0U; filler_index < 4U; ++filler_index)
        CHECK(AppV3Queue_Put(queue, &startup_message, 0U) == SYS_OK);

    //执行真实任务入口，模拟等待函数在已观察到重试后返回测试。
    owner = RUNTIME_TARGET_NETWORK;
    if (setjmp(task_exit) == 0)
        scheduled_entry(scheduled_argument);
    CHECK(waited == 4U && g_failure == 0U);
    owner = RUNTIME_TARGET_CONTROL;
    CHECK(App_MessagesReceive(APP_CHANNEL_STARTUP, &startup_message));
    CHECK(startup_message.type == APP_MESSAGE_ACK && startup_message.source == RUNTIME_TARGET_NETWORK);
    CHECK(!App_MessagesReceive(APP_CHANNEL_STARTUP, &startup_message));
    return 0U;
}
