#include "../Services/Network/network_service.h"
#include "../Core/app_services.h"
#include "app_tasks.h"
#include "ipc_task.h"
#include "app_events.h"
#include "platform_sync.h"
#include "service_tasks.h"
#include "supervisor.h"
#include "product_control.h"
#include "../Services/Camera/camera_service.h"
#include "../Services/USB/usb_service.h"
#include "../Services/Storage/storage_service.h"
#include "../Runtime/service_event_loop.h"
#include "../Runtime/service_events.h"
#include <stddef.h>
#include <string.h>

//服务启动结果等待上限，单位毫秒
#define STARTUP_DEADLINE_MS 1000U
//Control检查队列进度与启动超时的周期，单位毫秒
#define STARTUP_POLL_MS 100U
//启动阶段同轮允许处理的结果上限
#define STARTUP_MAX_ATTEMPTS (1U + STARTUP_DEADLINE_MS / STARTUP_POLL_MS)

//保留原Control静态栈及各目标任务的创建状态
static StackType_t s_control_stack[768U] __attribute__((aligned(8)));
//各任务的静态内核控制块，创建失败也不复用
static StaticTask_t s_task_controls[RUNTIME_TARGET_COUNT];
//记录已尝试创建的任务身份位，防止重复创建
static uint32_t s_task_attempted;
//调度启动后只读；仅记录成功登记的任务及其真实栈字数。
static uint32_t s_registered_stack_words[RUNTIME_TARGET_COUNT];

//在服务所属任务内等待BOOT、准备实例并提交结果
void AppV3_ServiceRun(void *argument, AppV3ServiceMailbox_t *mailbox, uint32_t (*advance)(void))
{
    const AppV3ThreadSpec_t *thread = argument;
    SysResult_t initialization = SYS_ERR_INVALID_STATE;
    uint32_t events;
    uint32_t report_attempts = 0U;
    bool report_pending = false;
    bool boot_seen = false;


    for (;;)
    {
        uint32_t wait_ms = report_pending ? STARTUP_POLL_MS : APP_EVENTS_WAIT_FOREVER;
        SysResult_t result;

        //仅在本服务发布成功后推进其私有队列，未发布时只等待BOOT或重试报告
        if (initialization == SYS_OK && !report_pending)
        {
            //硬件推进发生在Service任务内，结果队列背压不会阻止必要的停止推进
            if (AppV3_BusinessReady())
                wait_ms = advance();
            result = AppV3Mailbox_Flush(mailbox);
            if (result == SYS_OK)
                result = AppV3EventLoop_Step(&mailbox->loop, wait_ms, &events);
            if (result != SYS_OK && result != SYS_ERR_TIMEOUT)
                vTaskDelay(1U);
            continue;
        }

        result = App_EventsWait(thread->owner, wait_ms, &events);
        //等待异常时让出CPU，服务保持原启动结果
        if (result != SYS_OK && result != SYS_ERR_TIMEOUT)
        {
            configASSERT(result == SYS_OK);
            vTaskDelay(1U);
            continue;
        }

        //任何普通通知都不能触发重复初始化。
        if (!boot_seen && result == SYS_OK && (events & thread->boot_events) == thread->boot_events)
        {
            boot_seen = true;
            initialization = AppV3_InitService(thread->owner, AppV3_GetContext());
            report_pending = true;
        }

        //队列满时保留原结果。入队成功后只由 Control 消费。
        if (report_pending)
        {
            SysResult_t report = AppV3_ReportInitialization(thread->owner, initialization);
            ++report_attempts;
            report_pending = report == SYS_ERR_NO_RESOURCE && report_attempts < STARTUP_MAX_ATTEMPTS;
        }
    }
}

//用Tick差值判定启动期限，适配计数器回绕
static SysResult_t AppV3_CheckStartupDeadline(const TickType_t *started)
{
    if ((TickType_t)(xTaskGetTickCount() - *started) < pdMS_TO_TICKS(STARTUP_DEADLINE_MS))
        return SYS_OK;
    return AppV3_ExpireInitialization();
}

//Control收到队列可读提示后推进启动报告
static SysResult_t AppV3_StartupReadable(AppV3Queue_t queue, void *context)
{
    SysResult_t result;
    (void)queue;

    //先检查截止时间，再处理队列，避免晚到报告把超时改写为成功。
    result = AppV3_CheckStartupDeadline(context);
    if (result != SYS_OK)
        return result;
    return AppV3_DrainInitialization();
}


//由原ControlTask串行调度Service，不在BOOT期间自动申请网络业务
#define SUPERVISOR_TIMEOUT_MS 10000U
#define SUPERVISOR_NETWORK_TIMEOUT_MS 140000U
#define SUPERVISOR_NETWORK_READY_MS 30000U
#define SUPERVISOR_NETWORK_RECOVERY_MS 162000U
#define SUPERVISOR_NETWORK_QUERY_MS 100U

//监督器对单组件发出的生命周期动作
typedef enum
{
    SUPERVISOR_START,
    SUPERVISOR_STOP,
    SUPERVISOR_RECOVER,
    SUPERVISOR_QUERY,
    SUPERVISOR_RESTART
} SupervisorOperation_t;

//固定的组件依赖及业务命令登记
typedef struct
{
    uint32_t bit; //组件在活动集合中的位
    uint32_t provider; //启动前必须确认可用的依赖
    RuntimeEventTarget_t service; //消息及真实结果所属服务
    uint8_t operations[5]; //按SupervisorOperation_t映射公开命令
} SupervisorService_t;

static const SupervisorService_t s_supervisor_services[] =
{
    {
        APP_V3_PIPE_CAMERA, 0U, RUNTIME_TARGET_CAMERA,
        {CAMERA_SERVICE_START, CAMERA_SERVICE_STOP, CAMERA_SERVICE_RECOVER, CAMERA_SERVICE_HARDWARE_QUERY, 0U}
    },
    {
        APP_V3_PIPE_USB, APP_V3_PIPE_CAMERA, RUNTIME_TARGET_USB,
        {USB_SERVICE_START, USB_SERVICE_STOP, USB_SERVICE_RECOVER, USB_SERVICE_HARDWARE_QUERY, 0U}
    },
    {
        APP_V3_PIPE_RECORD, APP_V3_PIPE_CAMERA, RUNTIME_TARGET_STORAGE,
        {STORAGE_SERVICE_RECORD_START, STORAGE_SERVICE_RECORD_STOP, STORAGE_SERVICE_RECOVER, STORAGE_SERVICE_RECORD_QUERY, 0U}
    },
    {
        APP_V3_PIPE_SD_MOUNT, 0U, RUNTIME_TARGET_STORAGE,
        {STORAGE_SERVICE_START, STORAGE_SERVICE_STOP, STORAGE_SERVICE_RECOVER, STORAGE_SERVICE_HARDWARE_QUERY, 0U}
    },
    {
        APP_V3_PIPE_NETWORK, APP_V3_PIPE_CAMERA, RUNTIME_TARGET_NETWORK,
        {NETWORK_SERVICE_START, NETWORK_SERVICE_STOP, NETWORK_SERVICE_STOP, NETWORK_SERVICE_QUERY, NETWORK_SERVICE_RESTART}
    }
};

#define SUPERVISOR_SERVICES (sizeof(s_supervisor_services) / sizeof(s_supervisor_services[0]))

//网络就绪和回退仍使用原监督器的单个在途邮箱事务
typedef enum
{
    SUPERVISOR_NETWORK_IDLE,
    SUPERVISOR_NETWORK_WAIT_READY,
    SUPERVISOR_NETWORK_WAIT_RECOVERY,
    SUPERVISOR_NETWORK_STOPPING
} SupervisorNetworkPhase_t;

static struct
{
    AppV3SupervisorStatus_t status;
    const SupervisorService_t *pending; //真实终结前不得复用的当前步骤
    SupervisorOperation_t operation;
    uint32_t requested; //上层显式选择的组件，不含自动展开的依赖
    uint32_t desired; //展开依赖后的本次协调目标
    uint32_t file_number;
    uint32_t subscription;
    TickType_t started;
    bool submitted;
    SupervisorNetworkPhase_t network_phase;
    NetworkServiceConfig_t session_config; //实例建立后供就绪/自动恢复查询核对
    uint32_t session_revision;
    TickType_t network_ready_started;
    TickType_t network_observed;
    bool session_valid;
    bool network_restart;
    bool network_stop_requested;
} s_supervisor;
//只在同一目录查询命令的在途期间解释目录序号。
static uint32_t s_browse_command;
static uint32_t s_browse_index;
static uint32_t s_supervisor_id = 0x79000000U;

static void Supervisor_Plan(void);
//产品单组件操作和原全量接口共用同一协调流程。
static SysResult_t Supervisor_Set(uint32_t components, uint32_t file_number);

//依赖只从编译期服务表展开，不引入另一套业务生命周期
static uint32_t Supervisor_Expand(uint32_t components)
{
    uint32_t index, desired = components;

    for (index = 0U; index < SUPERVISOR_SERVICES; ++index)
        if ((components & s_supervisor_services[index].bit) != 0U)
            desired |= s_supervisor_services[index].provider;
    return desired;
}

static const SupervisorService_t *Supervisor_NetworkService(void)
{
    return &s_supervisor_services[SUPERVISOR_SERVICES - 1U];
}

//保留首错，已入队事务仍等待真实身份的终结
static void Supervisor_Fail(SysResult_t result)
{
    if (s_supervisor.status.first_fault == SYS_OK)
        s_supervisor.status.first_fault = result;
    s_supervisor.status.planning = false;
}

//只在真实终结或明确未入队失败后退出当前等待
static void Supervisor_ClearPending(void)
{
    bool network = s_supervisor.pending != NULL &&
        s_supervisor.pending->service == RUNTIME_TARGET_NETWORK;

    s_supervisor.pending = NULL;
    s_supervisor.status.pending_id = 0U;
    s_supervisor.status.pending_component = 0U;
    s_supervisor.submitted = false;
    if (network)
    {
        s_supervisor.status.network_config.pending_id = 0U;
        s_supervisor.status.network_config.pending_operation = 0U;
        if (s_supervisor.network_phase == SUPERVISOR_NETWORK_IDLE)
            s_supervisor.status.network_config.pending_valid = false;
    }
}

static void Supervisor_Store(const AppV3ServiceEvent_t *event)
{
    switch (event->service)
    {
        case RUNTIME_TARGET_NETWORK:
            s_supervisor.status.network = *event;
            break;
        case RUNTIME_TARGET_CAMERA:
            s_supervisor.status.camera = *event;
            break;
        case RUNTIME_TARGET_USB:
            s_supervisor.status.usb = *event;
            break;
        case RUNTIME_TARGET_STORAGE:
            s_supervisor.status.storage = *event;
            break;
        default:
            break;
    }
}

//失败回退只撤销Network及其隐式依赖，不停止其他消费者需要的Camera
static void Supervisor_NetworkRollback(SysResult_t result)
{
    AppV3SupervisorNetworkStatus_t *network = &s_supervisor.status.network_config;

    if (result != SYS_OK && s_supervisor.status.first_fault == SYS_OK)
        s_supervisor.status.first_fault = result;
    if (result != SYS_OK)
        network->result = result;
    network->desired_running = false;
    network->ready = false;
    network->active_valid = false;
    s_supervisor.requested &= ~APP_V3_PIPE_NETWORK;
    //失败时只保留已确认的其他消费者，不能重新启动尚未完成的依赖
    if (result != SYS_OK)
        s_supervisor.requested &= s_supervisor.status.active;
    s_supervisor.desired = Supervisor_Expand(s_supervisor.requested);
    s_supervisor.network_restart = false;
    s_supervisor.network_stop_requested = true;
    s_supervisor.network_phase = SUPERVISOR_NETWORK_STOPPING;
    s_supervisor.status.planning = true;
}

static bool Supervisor_NetworkReady(const AppV3HardwareReport_t *hardware)
{
    uint16_t expected = s_supervisor.session_config.service_mode == NETWORK_SERVICE_MODE_HTTP ?
        7U : (uint16_t)(3U | NETWORK_SERVICE_UDP_VIDEO_READY);

    return hardware->state == APP_V3_HW_ACTIVE && (hardware->flags & expected) == expected;
}

//真实QUERY才证明Link、IPv4及当前模式端点就绪，START ACK只证明实例建立
static void Supervisor_NetworkObserve(const AppV3ServiceEvent_t *event)
{
    AppV3SupervisorNetworkStatus_t *network = &s_supervisor.status.network_config;

    s_supervisor.network_observed = xTaskGetTickCount();
    network->instance_owned = event->hardware.state != APP_V3_HW_READY;
    network->recovering = (event->hardware.flags & NETWORK_SERVICE_RECOVERING) != 0U;
    network->ready = false;
    s_supervisor.status.active &= ~APP_V3_PIPE_NETWORK;
    s_supervisor.status.uncertain &= ~APP_V3_PIPE_NETWORK;
    if (network->instance_owned || network->recovering)
        s_supervisor.status.uncertain |= APP_V3_PIPE_NETWORK;
    if (event->result == SYS_OK && s_supervisor.session_valid &&
        Supervisor_NetworkReady(&event->hardware) && !network->recovering && !s_supervisor.network_stop_requested &&
        !s_supervisor.status.timed_out)
    {
        network->ready = true;
        network->active_valid = true;
        network->active_config = s_supervisor.session_config;
        network->active_revision = s_supervisor.session_revision;
        network->result = SYS_OK;
        s_supervisor.status.active |= APP_V3_PIPE_NETWORK;
        s_supervisor.status.uncertain &= ~APP_V3_PIPE_NETWORK;
        s_supervisor.network_phase = SUPERVISOR_NETWORK_IDLE;
    }
    else if (!network->instance_owned)
        network->active_valid = false;
}

//先判期限再消费结果，迟到终结只能用于确认资源事实
static bool Supervisor_DeadlineExpired(TickType_t now)
{
    if ((s_supervisor.network_phase == SUPERVISOR_NETWORK_WAIT_READY &&
         (TickType_t)(now - s_supervisor.network_ready_started) >= pdMS_TO_TICKS(SUPERVISOR_NETWORK_READY_MS)) ||
        (s_supervisor.network_phase == SUPERVISOR_NETWORK_WAIT_RECOVERY &&
         (TickType_t)(now - s_supervisor.network_ready_started) >= pdMS_TO_TICKS(SUPERVISOR_NETWORK_RECOVERY_MS)))
        return true;
    return s_supervisor.pending != NULL &&
        (TickType_t)(now - s_supervisor.started) >= pdMS_TO_TICKS(
            s_supervisor.pending->service == RUNTIME_TARGET_NETWORK ?
            SUPERVISOR_NETWORK_TIMEOUT_MS : SUPERVISOR_TIMEOUT_MS);
}

static void Supervisor_Timeout(void)
{
    s_supervisor.status.timed_out = true;
    Supervisor_Fail(SYS_ERR_TIMEOUT);
    if ((s_supervisor.pending != NULL && s_supervisor.pending->service == RUNTIME_TARGET_NETWORK) ||
        (s_supervisor.requested & APP_V3_PIPE_NETWORK) != 0U ||
        (s_supervisor.network_phase == SUPERVISOR_NETWORK_STOPPING &&
         s_supervisor.operation == SUPERVISOR_START))
        Supervisor_NetworkRollback(SYS_ERR_TIMEOUT);
}

//回调只保存真实终结和下一步意图，所有发布仍在Control的Poll执行
static SysResult_t Supervisor_Result(const AppV3ServiceEvent_t *event, void *context)
{
    const SupervisorService_t *pending = s_supervisor.pending;
    AppV3SupervisorNetworkStatus_t *network = &s_supervisor.status.network_config;
    AppV3HardwareState_t expected;
    uint32_t component;
    bool network_step;

    (void)context;
    if (!s_supervisor.submitted || pending == NULL || !event->real_hardware ||
        event->requester != RUNTIME_TARGET_CONTROL || event->service != pending->service ||
        event->command_id != s_supervisor.status.pending_id)
        return SYS_OK;

    //Control先Drain后Poll，故匹配结果本身也必须执行相同的截止检查
    if (Supervisor_DeadlineExpired(xTaskGetTickCount()))
        Supervisor_Timeout();
    component = pending->bit;
    network_step = component == APP_V3_PIPE_NETWORK;
    Supervisor_Store(event);
    if (network_step)
    {
        if (s_supervisor.operation == SUPERVISOR_START || s_supervisor.operation == SUPERVISOR_RESTART)
        {
            //保存本次已提交的配置，后来修改desired也不能替换这个实例的依据
            if (event->result == SYS_OK && event->hardware.state == APP_V3_HW_ACTIVE)
            {
                s_supervisor.session_config = network->pending_config;
                s_supervisor.session_revision = network->pending_revision;
                s_supervisor.session_valid = true;
                network->active_valid = false;
                s_supervisor.network_phase = SUPERVISOR_NETWORK_WAIT_READY;
                s_supervisor.network_ready_started = xTaskGetTickCount();
            }
            //即使START终结已携带就绪位，也由后续独立QUERY确认当前端点
            network->instance_owned = event->hardware.state != APP_V3_HW_READY;
            network->ready = false;
            network->recovering = (event->hardware.flags & NETWORK_SERVICE_RECOVERING) != 0U;
            s_supervisor.status.active &= ~APP_V3_PIPE_NETWORK;
            s_supervisor.status.uncertain &= ~APP_V3_PIPE_NETWORK;
            if (network->instance_owned || network->recovering)
                s_supervisor.status.uncertain |= APP_V3_PIPE_NETWORK;
            s_supervisor.network_observed = xTaskGetTickCount();
            if (event->result != SYS_OK || event->hardware.state != APP_V3_HW_ACTIVE ||
                s_supervisor.network_stop_requested || s_supervisor.status.timed_out)
                Supervisor_NetworkRollback(event->result != SYS_OK ? event->result :
                    (s_supervisor.status.timed_out ? SYS_ERR_TIMEOUT : SYS_OK));
        }
        else if (s_supervisor.operation == SUPERVISOR_QUERY)
        {
            Supervisor_NetworkObserve(event);
            if (network->recovering && network->desired_running &&
                !s_supervisor.network_stop_requested && !s_supervisor.status.timed_out)
            {
                //服务只自动恢复一次，监督器等待原退休/冷却/就绪期限，不另起重建
                if (s_supervisor.network_phase != SUPERVISOR_NETWORK_WAIT_RECOVERY)
                    s_supervisor.network_ready_started = xTaskGetTickCount();
                s_supervisor.network_phase = SUPERVISOR_NETWORK_WAIT_RECOVERY;
                network->result = SYS_ERR_BUSY;
                s_supervisor.status.planning = true;
            }
            else if (event->result != SYS_OK || s_supervisor.network_stop_requested ||
                s_supervisor.status.timed_out ||
                (network->desired_running && s_supervisor.session_valid &&
                 event->hardware.state != APP_V3_HW_ACTIVE))
                Supervisor_NetworkRollback(event->result != SYS_OK ? event->result :
                    (s_supervisor.status.timed_out ? SYS_ERR_TIMEOUT :
                    (s_supervisor.network_stop_requested ? SYS_OK : SYS_ERR_IO)));
        }
        else
        {
            Supervisor_NetworkObserve(event);
            network->active_valid = false;
            network->ready = false;
            if (event->result == SYS_OK && event->hardware.state == APP_V3_HW_READY)
            {
                network->instance_owned = false;
                network->pending_valid = false;
                s_supervisor.session_valid = false;
                s_supervisor.network_stop_requested = false;
                s_supervisor.network_phase = SUPERVISOR_NETWORK_IDLE;
                if (network->result == SYS_ERR_BUSY)
                    network->result = SYS_OK;
            }
            else
            {
                Supervisor_Fail(event->result == SYS_OK ? SYS_ERR_PROTOCOL : event->result);
                network->result = event->result == SYS_OK ? SYS_ERR_PROTOCOL : event->result;
            }
        }
        Supervisor_ClearPending();
        return SYS_OK;
    }

    s_supervisor.status.active &= ~component;
    s_supervisor.status.uncertain &= ~component;
    if (event->hardware.state == APP_V3_HW_ACTIVE)
        s_supervisor.status.active |= component;
    else if (event->hardware.state != APP_V3_HW_READY)
        s_supervisor.status.uncertain |= component;
    expected = s_supervisor.operation == SUPERVISOR_START ? APP_V3_HW_ACTIVE : APP_V3_HW_READY;
    if (event->result != SYS_OK || (s_supervisor.operation != SUPERVISOR_QUERY && event->hardware.state != expected))
    {
        Supervisor_Fail(event->result == SYS_OK ? SYS_ERR_PROTOCOL : event->result);
        if ((s_supervisor.requested & APP_V3_PIPE_NETWORK) != 0U ||
            (s_supervisor.network_phase == SUPERVISOR_NETWORK_STOPPING &&
             s_supervisor.operation == SUPERVISOR_START))
            Supervisor_NetworkRollback(event->result == SYS_OK ? SYS_ERR_PROTOCOL : event->result);
    }
    else if (s_supervisor.operation == SUPERVISOR_QUERY && event->hardware.first_fault != SYS_OK)
        Supervisor_Fail(event->hardware.first_fault);
    Supervisor_ClearPending();
    return SYS_OK;
}

static SysResult_t Supervisor_Begin(void)
{
    SysResult_t result = SYS_OK;

    if (!App_MessagesIsOwner(RUNTIME_TARGET_CONTROL) || !AppV3_BusinessReady())
        return SYS_ERR_INVALID_STATE;
    if (s_supervisor.pending != NULL || s_supervisor.status.planning)
        return SYS_ERR_BUSY;
    if (s_supervisor.subscription == 0U)
        result = AppV3Business_Subscribe(RUNTIME_TARGET_COUNT, Supervisor_Result, NULL, &s_supervisor.subscription);
    return result;
}

static void Supervisor_NewStep(const SupervisorService_t *service, SupervisorOperation_t operation)
{
    AppV3SupervisorNetworkStatus_t *network = &s_supervisor.status.network_config;

    if (s_supervisor_id == UINT32_MAX)
    {
        Supervisor_Fail(SYS_ERR_NO_RESOURCE);
        return;
    }
    s_supervisor.pending = service;
    s_supervisor.operation = operation;
    s_supervisor.status.pending_component = service->bit;
    s_supervisor.status.pending_id = ++s_supervisor_id;
    s_supervisor.started = xTaskGetTickCount();
    if (service->bit == APP_V3_PIPE_NETWORK)
    {
        network->pending_id = s_supervisor.status.pending_id;
        network->pending_operation = service->operations[operation];
        network->pending_valid = true;
        if (operation == SUPERVISOR_START || operation == SUPERVISOR_RESTART)
        {
            network->pending_config = network->desired_config;
            network->pending_revision = network->desired_revision;
            network->result = SYS_ERR_BUSY;
        }
        else if (s_supervisor.session_valid)
        {
            network->pending_config = s_supervisor.session_config;
            network->pending_revision = s_supervisor.session_revision;
        }
    }
}

static uint32_t Supervisor_Dependents(uint32_t provider)
{
    uint32_t index, mask = 0U;

    for (index = 0U; index < SUPERVISOR_SERVICES; ++index)
        if ((s_supervisor_services[index].provider & provider) != 0U)
            mask |= s_supervisor_services[index].bit;
    return mask;
}

//先退消费者，再退不再需要的依赖；只有Network端点就绪后才启动后续业务
static void Supervisor_Plan(void)
{
    uint32_t index, current = s_supervisor.status.active | s_supervisor.status.uncertain;
    uint32_t stop = current & ~s_supervisor.desired;
    uint32_t start = s_supervisor.desired & ~s_supervisor.status.active;

    if (s_supervisor.network_phase == SUPERVISOR_NETWORK_WAIT_READY ||
        s_supervisor.network_phase == SUPERVISOR_NETWORK_WAIT_RECOVERY)
    {
        if ((TickType_t)(xTaskGetTickCount() - s_supervisor.network_observed) >=
            pdMS_TO_TICKS(SUPERVISOR_NETWORK_QUERY_MS))
            Supervisor_NewStep(Supervisor_NetworkService(), SUPERVISOR_QUERY);
        return;
    }
    for (index = SUPERVISOR_SERVICES; index != 0U; --index)
    {
        const SupervisorService_t *service = &s_supervisor_services[index - 1U];
        if ((stop & service->bit) != 0U && (current & Supervisor_Dependents(service->bit)) == 0U)
        {
            Supervisor_NewStep(service, SUPERVISOR_STOP);
            return;
        }
    }
    if (s_supervisor.network_restart &&
        (s_supervisor.status.active & APP_V3_PIPE_CAMERA) == APP_V3_PIPE_CAMERA)
    {
        s_supervisor.network_restart = false;
        Supervisor_NewStep(Supervisor_NetworkService(), SUPERVISOR_RESTART);
        return;
    }
    //不确定所有权必须先停止或恢复，禁止直接重新START
    if ((start & s_supervisor.status.uncertain) != 0U)
    {
        Supervisor_Fail(SYS_ERR_INVALID_STATE);
        return;
    }
    for (index = 0U; index < SUPERVISOR_SERVICES; ++index)
    {
        const SupervisorService_t *service = &s_supervisor_services[index];
        if ((start & service->bit) != 0U && (s_supervisor.status.active & service->provider) == service->provider)
        {
            Supervisor_NewStep(service, SUPERVISOR_START);
            return;
        }
    }
    if (stop != 0U || start != 0U)
        Supervisor_Fail(SYS_ERR_INVALID_STATE);
    else
    {
        s_supervisor.status.planning = false;
        if (s_supervisor.network_phase == SUPERVISOR_NETWORK_STOPPING &&
            !s_supervisor.status.network_config.instance_owned &&
            (current & APP_V3_PIPE_NETWORK) == 0U)
        {
            //取消发生在网络实例建立前时，无需伪造一次STOP终结
            s_supervisor.network_phase = SUPERVISOR_NETWORK_IDLE;
            s_supervisor.network_stop_requested = false;
            s_supervisor.session_valid = false;
            s_supervisor.status.network_config.pending_valid = false;
            if (s_supervisor.status.network_config.result == SYS_ERR_BUSY)
                s_supervisor.status.network_config.result = SYS_OK;
        }
    }
}

//只检查只读配置，不改Camera格式，不触发硬件或网络初始化
static SysResult_t Supervisor_NetworkConfigValid(const NetworkServiceConfig_t *config)
{
    const AppV3Context_t *context;
    SysResult_t result = NetworkService_ValidateConfig(config);

    if (result != SYS_OK)
        return result;
    //业务只接受明确的Static或DHCP，不与底层回退定时器竞争就绪截止
    if (config->address_mode != ETH_ADDRESS_STATIC && config->address_mode != ETH_ADDRESS_DHCP)
        return SYS_ERR_NOT_SUPPORTED;
    if (config->service_mode != NETWORK_SERVICE_MODE_HTTP &&
        config->service_mode != NETWORK_SERVICE_MODE_UDP_VIDEO)
        return SYS_ERR_NOT_SUPPORTED;
    context = AppV3_GetContext();
    if (context == NULL || context->video == NULL || context->video->camera.format != CAMERA_PIXEL_FORMAT_JPEG)
        return SYS_ERR_NOT_SUPPORTED;
    return SYS_OK;
}

//网络必须先有显式、有效的期望配置，Storage的两个实例相互排斥。
static SysResult_t Supervisor_Set(uint32_t components, uint32_t file_number)
{
    AppV3SupervisorNetworkStatus_t *network = &s_supervisor.status.network_config;
    uint32_t index, supported = 0U, desired = Supervisor_Expand(components);
    SysResult_t result;

    //只有 Control 任务能更改目标集合；先排除未登记组件及挂载与录像的冲突请求。
    if (!App_MessagesIsOwner(RUNTIME_TARGET_CONTROL))
        return SYS_ERR_INVALID_STATE;
    for (index = 0U; index < SUPERVISOR_SERVICES; ++index)
        supported |= s_supervisor_services[index].bit;
    if ((components & ~supported) != 0U)
        return SYS_ERR_NOT_SUPPORTED;
    if ((components & (APP_V3_PIPE_SD_MOUNT | APP_V3_PIPE_RECORD)) ==
        (APP_V3_PIPE_SD_MOUNT | APP_V3_PIPE_RECORD))
        return SYS_ERR_BUSY;
    if ((components & APP_V3_PIPE_NETWORK) != 0U)
    {
        //启动网络前校验期望配置，运行中不能直接替换当前实例的参数。
        if (!network->desired_valid)
            return SYS_ERR_INVALID_STATE;
        result = Supervisor_NetworkConfigValid(&network->desired_config);
        if (result != SYS_OK)
            return result;
        if (network->active_valid && memcmp(&network->desired_config, &network->active_config,
            sizeof(network->desired_config)) != 0)
            return SYS_ERR_INVALID_STATE;
    }
    //依赖状态不明时拒绝规划；仅允许已有的网络只读查询与此次请求并存。
    if ((desired & s_supervisor.status.uncertain) != 0U)
        return SYS_ERR_INVALID_STATE;
    if (s_supervisor.pending != NULL &&
        s_supervisor.pending->service == RUNTIME_TARGET_NETWORK &&
        s_supervisor.operation == SUPERVISOR_QUERY &&
        s_supervisor.network_phase == SUPERVISOR_NETWORK_IDLE && !s_supervisor.status.planning)
        result = AppV3_BusinessReady() ? SYS_OK : SYS_ERR_INVALID_STATE;
    else
        result = Supervisor_Begin();
    if (result != SYS_OK)
        return result;

    //分别保存用户请求与展开依赖后的目标，后续轮询据此安排启停。
    s_supervisor.requested = components;
    s_supervisor.desired = desired;
    s_supervisor.file_number = file_number;
    network->desired_running = (components & APP_V3_PIPE_NETWORK) != 0U;
    if (!network->desired_running)
    {
        s_supervisor.network_restart = false;
        //即使网络状态未确认，只要可能仍有实例就进入停止流程。
        if (network->instance_owned || (s_supervisor.status.uncertain & APP_V3_PIPE_NETWORK) != 0U)
        {
            network->requested_operation = NETWORK_SERVICE_STOP;
            network->result = SYS_ERR_BUSY;
            s_supervisor.network_stop_requested = true;
            s_supervisor.network_phase = SUPERVISOR_NETWORK_STOPPING;
        }
    }
    else if (!network->instance_owned)
    {
        network->requested_operation = NETWORK_SERVICE_START;
        network->result = SYS_ERR_BUSY;
        s_supervisor.network_stop_requested = false;
    }
    //仅在所有状态都已确认时清除首错，再交给轮询推进本次计划。
    if (s_supervisor.status.uncertain == 0U)
        s_supervisor.status.first_fault = SYS_OK;
    s_supervisor.status.timed_out = false;
    s_supervisor.status.planning = true;
    return SYS_OK;
}

//原接口只接收既有组件位，独立Storage挂载由产品入口管理。
SysResult_t AppV3Supervisor_Set(uint32_t components, uint32_t file_number)
{
    if (!App_MessagesIsOwner(RUNTIME_TARGET_CONTROL))
        return SYS_ERR_INVALID_STATE;
    if ((components & APP_V3_PIPE_RECORD & ~s_supervisor.status.active) != 0U && file_number == 0U)
        return SYS_ERR_INVALID_ARG;
    if ((components & APP_V3_PIPE_SD_MOUNT) != 0U)
        return SYS_ERR_NOT_SUPPORTED;
    return Supervisor_Set(components | (s_supervisor.requested & APP_V3_PIPE_SD_MOUNT), file_number);
}

//在同一个Supervisor内调整单组件，禁止关闭仍被显式消费者请求的采集。
SysResult_t AppV3Supervisor_SetProductComponent(uint32_t component, bool enabled, uint32_t file_number)
{
    const uint32_t storage = APP_V3_PIPE_SD_MOUNT | APP_V3_PIPE_RECORD;
    uint32_t requested;
    uint32_t recording_number;

    if (!App_MessagesIsOwner(RUNTIME_TARGET_CONTROL))
        return SYS_ERR_INVALID_STATE;
    if (component == APP_V3_PIPE_NETWORK)
        return enabled ? AppV3Supervisor_StartNetwork() : AppV3Supervisor_StopNetwork();
    if (component != APP_V3_PIPE_CAMERA && component != APP_V3_PIPE_USB &&
        component != APP_V3_PIPE_RECORD && component != APP_V3_PIPE_SD_MOUNT)
        return SYS_ERR_INVALID_ARG;

    requested = enabled ? s_supervisor.requested | component : s_supervisor.requested & ~component;
    if (!enabled && component == APP_V3_PIPE_CAMERA &&
        (Supervisor_Expand(requested) & component) != 0U)
        return SYS_ERR_BUSY;
    //录像和只读挂载共用卷与租约，切换必须先取得前一所有者的真实退休结果。
    if ((component & storage) != 0U &&
        ((s_supervisor.status.active | s_supervisor.status.uncertain | requested) & (storage & ~component)) != 0U)
        return SYS_ERR_BUSY;

    recording_number = component == APP_V3_PIPE_RECORD && enabled ? file_number : s_supervisor.file_number;
    return Supervisor_Set(requested, recording_number);
}

//只申请正式业务服务支持的单次查询或恢复。
static SysResult_t Supervisor_Single(uint32_t component, SupervisorOperation_t operation)
{
    const uint32_t storage = APP_V3_PIPE_SD_MOUNT | APP_V3_PIPE_RECORD;
    uint32_t index;
    SysResult_t result;

    if (!App_MessagesIsOwner(RUNTIME_TARGET_CONTROL))
        return SYS_ERR_INVALID_STATE;
    //卷的ACTIVE不能证明另一Storage模式已启动，不允许跨别名查询或恢复。
    if ((component == APP_V3_PIPE_SD_MOUNT || component == APP_V3_PIPE_RECORD) &&
        ((s_supervisor.status.active | s_supervisor.status.uncertain) & (storage & ~component)) != 0U)
        return SYS_ERR_BUSY;
    if (operation == SUPERVISOR_RECOVER &&
        ((s_supervisor.status.uncertain & component) == 0U ||
         ((s_supervisor.status.active | s_supervisor.status.uncertain) & Supervisor_Dependents(component)) != 0U))
        return SYS_ERR_INVALID_STATE;
    for (index = 0U; index < SUPERVISOR_SERVICES; ++index)
    {
        if (s_supervisor_services[index].bit != component)
            continue;
        result = Supervisor_Begin();
        if (result != SYS_OK)
            return result;
        if (s_supervisor_id == UINT32_MAX)
            return SYS_ERR_NO_RESOURCE;
        Supervisor_NewStep(&s_supervisor_services[index], operation);
        return SYS_OK;
    }
    return SYS_ERR_NOT_SUPPORTED;
}

SysResult_t AppV3Supervisor_Recover(uint32_t component)
{
    //Network恢复仍需显式Restart，通用Recover只请求完整停止并撤销恢复意图
    if (component == APP_V3_PIPE_NETWORK)
        return AppV3Supervisor_StopNetwork();
    return Supervisor_Single(component, SUPERVISOR_RECOVER);
}

//复用原监督查询的命令号、超时和真实回执，不取得录像租约。
SysResult_t AppV3Supervisor_Browse(uint32_t index)
{
    SysResult_t result = Supervisor_Single(APP_V3_PIPE_SD_MOUNT, SUPERVISOR_QUERY);

    if (result == SYS_OK)
    {
        s_browse_command = s_supervisor.status.pending_id;
        s_browse_index = index;
    }
    return result;
}

SysResult_t AppV3Supervisor_Query(uint32_t component)
{
    return Supervisor_Single(component, SUPERVISOR_QUERY);
}

//Control同一轮内检查全部服务与在途操作，保存期间不推进新的启停。
SysResult_t AppV3Supervisor_CheckConfigIdle(void)
{
    if (!App_MessagesIsOwner(RUNTIME_TARGET_CONTROL) || !AppV3_BusinessReady())
        return SYS_ERR_INVALID_STATE;
    if (s_supervisor.pending != NULL || s_supervisor.status.planning || s_supervisor.status.timed_out ||
        s_supervisor.status.active != 0U || s_supervisor.status.uncertain != 0U ||
        s_supervisor.requested != 0U || s_supervisor.network_phase != SUPERVISOR_NETWORK_IDLE ||
        s_supervisor.status.network_config.instance_owned)
        return SYS_ERR_BUSY;
    return SYS_OK;
}

SysResult_t AppV3Supervisor_Read(AppV3SupervisorStatus_t *status)
{
    if (status == NULL)
        return SYS_ERR_INVALID_ARG;
    if (!App_MessagesIsOwner(RUNTIME_TARGET_CONTROL))
        return SYS_ERR_INVALID_STATE;
    *status = s_supervisor.status;
    return SYS_OK;
}

SysResult_t AppV3Supervisor_ConfigureNetwork(NetworkServiceConfig_t config)
{
    AppV3SupervisorNetworkStatus_t *network = &s_supervisor.status.network_config;
    SysResult_t result;

    if (!App_MessagesIsOwner(RUNTIME_TARGET_CONTROL) || !AppV3_BusinessReady())
        return SYS_ERR_INVALID_STATE;
    result = Supervisor_NetworkConfigValid(&config);
    if (result != SYS_OK)
        return result;
    if (s_supervisor.pending != NULL || s_supervisor.status.planning)
        return SYS_ERR_BUSY;
    if (network->desired_revision == UINT32_MAX)
        return SYS_ERR_NO_RESOURCE;
    network->desired_config = config;
    ++network->desired_revision;
    network->desired_valid = true;
    return SYS_OK;
}

SysResult_t AppV3Supervisor_StartNetwork(void)
{
    AppV3SupervisorNetworkStatus_t *network = &s_supervisor.status.network_config;

    SysResult_t result;

    if (!App_MessagesIsOwner(RUNTIME_TARGET_CONTROL))
        return SYS_ERR_INVALID_STATE;
    if (network->instance_owned && (!network->ready || !network->active_valid))
        return SYS_ERR_INVALID_STATE;
    result = Supervisor_Set(s_supervisor.requested | APP_V3_PIPE_NETWORK, s_supervisor.file_number);
    if (result == SYS_OK)
        network->requested_operation = NETWORK_SERVICE_START;
    return result;
}

SysResult_t AppV3Supervisor_StopNetwork(void)
{
    AppV3SupervisorNetworkStatus_t *network = &s_supervisor.status.network_config;
    SysResult_t result;

    if (!App_MessagesIsOwner(RUNTIME_TARGET_CONTROL) || !AppV3_BusinessReady())
        return SYS_ERR_INVALID_STATE;
    //STOP可以加入本监督器正在推进的计划，但不能覆盖真实在途身份
    if (s_supervisor.pending == NULL && !s_supervisor.status.planning)
    {
        result = Supervisor_Begin();
        if (result != SYS_OK)
            return result;
    }
    network->requested_operation = NETWORK_SERVICE_STOP;
    network->result = SYS_ERR_BUSY;
    Supervisor_NetworkRollback(SYS_OK);
    return SYS_OK;
}

SysResult_t AppV3Supervisor_RestartNetwork(void)
{
    AppV3SupervisorNetworkStatus_t *network = &s_supervisor.status.network_config;
    SysResult_t result;

    if (!App_MessagesIsOwner(RUNTIME_TARGET_CONTROL))
        return SYS_ERR_INVALID_STATE;
    if (!network->desired_valid)
        return SYS_ERR_INVALID_STATE;
    result = Supervisor_NetworkConfigValid(&network->desired_config);
    if (result != SYS_OK)
        return result;
    if ((s_supervisor.status.uncertain & APP_V3_PIPE_CAMERA) != 0U)
        return SYS_ERR_INVALID_STATE;
    result = Supervisor_Begin();
    if (result != SYS_OK)
        return result;
    s_supervisor.requested |= APP_V3_PIPE_NETWORK;
    s_supervisor.desired = Supervisor_Expand(s_supervisor.requested);
    s_supervisor.network_restart = true;
    s_supervisor.network_stop_requested = false;
    network->desired_running = true;
    network->requested_operation = NETWORK_SERVICE_RESTART;
    network->result = SYS_ERR_BUSY;
    if (s_supervisor.status.uncertain == 0U)
        s_supervisor.status.first_fault = SYS_OK;
    s_supervisor.status.timed_out = false;
    s_supervisor.status.planning = true;
    return SYS_OK;
}

SysResult_t AppV3Supervisor_ReadNetwork(AppV3SupervisorNetworkStatus_t *status)
{
    if (status == NULL)
        return SYS_ERR_INVALID_ARG;
    if (!App_MessagesIsOwner(RUNTIME_TARGET_CONTROL))
        return SYS_ERR_INVALID_STATE;
    *status = s_supervisor.status.network_config;
    return SYS_OK;
}

static SysResult_t Supervisor_Submit(void)
{
    const SupervisorService_t *service = s_supervisor.pending;
    uint32_t id = s_supervisor.status.pending_id;
    uint32_t operation = service->operations[s_supervisor.operation];

    switch (service->service)
    {
        case RUNTIME_TARGET_CAMERA:
            return CameraService_Request(id, (CameraServiceOperation_t)operation, 0U);
        case RUNTIME_TARGET_USB:
            return UsbService_Request(id, (UsbServiceOperation_t)operation, 0U);
        case RUNTIME_TARGET_STORAGE:
            if (id == s_browse_command && operation == STORAGE_SERVICE_HARDWARE_QUERY)
                return StorageService_Request(id, STORAGE_SERVICE_BROWSE, s_browse_index);
            return StorageService_Request(id, (StorageServiceOperation_t)operation, s_supervisor.file_number);
        case RUNTIME_TARGET_NETWORK:
            if (operation == NETWORK_SERVICE_START || operation == NETWORK_SERVICE_RESTART)
                return NetworkService_RequestConfig(id, (NetworkServiceOperation_t)operation,
                    s_supervisor.status.network_config.pending_config);
            return NetworkService_Request(id, (NetworkServiceOperation_t)operation, 0U);
        default:
            return SYS_ERR_NOT_SUPPORTED;
    }
}

void AppV3Supervisor_Poll(void)
{
    AppV3SupervisorNetworkStatus_t *network = &s_supervisor.status.network_config;
    SysResult_t result;
    TickType_t now;

    if (!App_MessagesIsOwner(RUNTIME_TARGET_CONTROL))
        return;
    now = xTaskGetTickCount();
    if (Supervisor_DeadlineExpired(now))
    {
        Supervisor_Timeout();
        if (s_supervisor.pending != NULL && !s_supervisor.submitted)
            Supervisor_ClearPending();
        return;
    }
    if (s_supervisor.pending == NULL && s_supervisor.status.planning)
        Supervisor_Plan();
    //运行期查询也走真实邮箱结果，不跨任务读取调试镜像
    if (s_supervisor.pending == NULL && !s_supervisor.status.planning &&
        network->desired_running && s_supervisor.session_valid &&
        (TickType_t)(now - s_supervisor.network_observed) >= pdMS_TO_TICKS(SUPERVISOR_NETWORK_QUERY_MS))
        Supervisor_NewStep(Supervisor_NetworkService(), SUPERVISOR_QUERY);
    if (s_supervisor.pending == NULL)
        return;
    if (s_supervisor.submitted)
        return;
    result = Supervisor_Submit();
    if (result == SYS_OK)
        s_supervisor.submitted = true;
    else if (result != SYS_ERR_BUSY && result != SYS_ERR_NO_RESOURCE)
    {
        Supervisor_Fail(result);
        if (s_supervisor.pending->service == RUNTIME_TARGET_NETWORK ||
            (s_supervisor.requested & APP_V3_PIPE_NETWORK) != 0U)
            Supervisor_NetworkRollback(result);
        Supervisor_ClearPending();
    }
}


//协调BOOT屏障、启动结果消费和超时处理
static void AppV3_ControlRun(void *argument)
{
    uint32_t events;
    TickType_t started = xTaskGetTickCount();
    AppV3Queue_t startup_queue;
    AppV3EventLoop_t loop = {.initialized = false};
    SysResult_t result = AppV3EventLoop_Init(&loop, RUNTIME_TARGET_CONTROL);
    (void)argument;

    //控制入口先能接收结果，再释放原 BOOT 屏障。
    if (result == SYS_OK)
        result = AppV3_GetStartupQueue(&startup_queue);
    if (result == SYS_OK)
        result = AppV3EventLoop_Subscribe(&loop, startup_queue, AppV3_StartupReadable, &started);
    if (result == SYS_OK)
        result = App_TasksReleaseBoot();
    //任何准备错误都禁止该Control入口继续运行
    configASSERT(result == SYS_OK);
    while (result != SYS_OK)
        vTaskDelay(portMAX_DELAY);

    for (;;)
    {
        uint32_t business_consumed = 0U;

        //启动成功后单独推进业务结果。非法消息与回调错误保留在业务诊断中
        if (AppV3_BusinessReady())
        {
            (void)AppV3Business_Drain(&business_consumed);
            AppV3Supervisor_Poll();
        }
        AppV3_ProductControlPoll();
        if (business_consumed >= 4U)
            vTaskDelay(1U);

        //漏通知时按原周期回查；业务仍有积压时先取通知再继续消费
        result = AppV3EventLoop_Step(&loop, business_consumed != 0U ? 0U : STARTUP_POLL_MS, &events);
        if (result == SYS_OK || result == SYS_ERR_TIMEOUT)
        {
            result = AppV3_CheckStartupDeadline(&started);
            configASSERT(result == SYS_OK);
        }
        else
        {
            //异常等待不能空转占住其他服务的 CPU 时间。
            vTaskDelay(1U);
        }
    }
}

//使用静态栈与TCB创建唯一任务并登记通知入口
SysResult_t AppV3_CreateThread(const AppV3ThreadSpec_t *thread)
{
    TaskHandle_t handle;
    SysResult_t result;
    uint32_t owner_bit;

    if (thread == NULL || (uint32_t)thread->owner >= RUNTIME_TARGET_COUNT)
        return SYS_ERR_INVALID_ARG;

    //在调度前独占初始化；失败后保留已尝试事实，避免再次使用 TCB。
    if (Platform_SyncGetException() != 0U || xTaskGetSchedulerState() != taskSCHEDULER_NOT_STARTED)
        return SYS_ERR_INVALID_STATE;
    owner_bit = 1UL << thread->owner;
    if ((s_task_attempted & owner_bit) != 0U)
        return SYS_ERR_ALREADY_EXISTS;

    //调用内核前冻结创建尝试，部分失败也不会重复使用TCB
    s_task_attempted |= owner_bit;
    handle = xTaskCreateStatic(thread->entry, thread->name, thread->stack_words,
        (void *)thread, thread->priority, thread->stack, &s_task_controls[thread->owner]);
    if (handle == NULL)
        return SYS_ERR_NO_RESOURCE;

    //只在任务实际创建成功后登记通知接收端
    result = App_EventsAttach(thread->owner, handle);
    if (result == SYS_OK)
        s_registered_stack_words[thread->owner] = thread->stack_words;
    return result;
}

//IPC任务使用自己的静态创建入口，其他任务以通知登记结果为准。
bool AppV3_ReadStaticStackBytes(RuntimeEventTarget_t target, uint32_t *bytes)
{
    if (bytes == NULL || (uint32_t)target >= RUNTIME_TARGET_COUNT ||
        !App_MessagesIsOwner(RUNTIME_TARGET_CONTROL))
        return false;
    if (target == RUNTIME_TARGET_IPC)
        return IpcTask_ReadStaticStackBytes(bytes);
    if (s_registered_stack_words[target] == 0U)
        return false;
    *bytes = s_registered_stack_words[target] * sizeof(StackType_t);
    return true;
}

//按原栈和优先级创建Control专用任务
SysResult_t ControlTask_Create(void)
{
    static const AppV3ThreadSpec_t control =
    {
        RUNTIME_TARGET_CONTROL, "Control", AppV3_ControlRun, s_control_stack,
        sizeof(s_control_stack) / sizeof(s_control_stack[0]), 2U, 0U
    };
    return AppV3_CreateThread(&control);
}
