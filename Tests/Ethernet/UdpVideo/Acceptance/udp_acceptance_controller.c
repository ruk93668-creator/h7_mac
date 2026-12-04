#include "udp_acceptance_controller.h"
#include "../../../../CM7/ApplicationV3/Core/app_services.h"
#include "../../../../CM7/ApplicationV3/Services/Camera/camera_service.h"
#include "platform_time.h"
#include <string.h>

#define ACCEPTANCE_SUBMIT_MS 5000U
#define ACCEPTANCE_CAMERA_START_MS 8000U
#define ACCEPTANCE_CAMERA_STOP_MS 5000U
#define ACCEPTANCE_NETWORK_STOP_MS 135000U
#define ACCEPTANCE_RESULT_MS 5000U
#define ACCEPTANCE_READY_MS 30000U
#define ACCEPTANCE_QUERY_MS 100U

volatile UdpAcceptanceCommand_t g_udp_acceptance_command =
{
    0U, 0U,
    {NETWORK_SERVICE_CONFIG_VERSION, NETWORK_SERVICE_CONFIG_BYTES, ETH_ADDRESS_STATIC,
     NETWORK_SERVICE_MODE_UDP_VIDEO, UINT32_C(0xC0A8320A), 5600U,
     NETWORK_SERVICE_UDP_VIDEO_PROFILE_V1, {0}}
};
volatile UdpAcceptanceStatus_t g_udp_acceptance_status;

typedef enum
{
    ACCEPTANCE_CAMERA_QUERY,
    ACCEPTANCE_NETWORK_START,
    ACCEPTANCE_NETWORK_QUERY,
    ACCEPTANCE_CAMERA_START,
    ACCEPTANCE_NETWORK_STOP,
    ACCEPTANCE_CAMERA_STOP,
    ACCEPTANCE_NETWORK_RESTART,
    ACCEPTANCE_QUERY_ONLY
} AcceptanceStep_t;

typedef struct
{
    AppV3ServiceEvent_t event;//同步回调只保存值副本
    RuntimeEventTarget_t service;
    AcceptanceStep_t step;
    uint32_t operation;
    uint32_t id;
    uint32_t started;
    uint32_t budget;
    bool active;
    bool accepted;
    bool event_ready;
} AcceptancePending_t;

typedef struct
{
    UdpAcceptanceCommand_t command;//固定按值副本，不保存调试发布区或调用者指针
    uint32_t started_ms;
    bool active;
} AcceptanceForeground_t;

static struct
{
    AcceptancePending_t pending;
    AcceptanceForeground_t foreground;//仅验收Control拥有，不新增任务或队列
    NetworkServiceConfig_t config;//接纳时锁存，后续调试修改不能改变在途载荷
    uint32_t ticket;
    uint32_t observed_revision;
    uint32_t revision_watermark;
    uint32_t sequence[RUNTIME_TARGET_COUNT];
    uint32_t ready_started;
    uint32_t query_tick;
    uint32_t query_return_state;
    bool initialized;
    bool recovering_stream;
    bool stop_requested;//已接纳 STOP 意图，等待当前终结后继续真实清理
} s_acceptance;

//验收命令编号不回绕，常规命令必须为已拥有资源保留后继 STOP 编号。
static uint32_t s_acceptance_command_id;

NetworkServiceConfig_t UdpAcceptance_DefaultConfig(void)
{
    const NetworkServiceConfig_t config =
    {
        NETWORK_SERVICE_CONFIG_VERSION, NETWORK_SERVICE_CONFIG_BYTES, ETH_ADDRESS_STATIC,
        NETWORK_SERVICE_MODE_UDP_VIDEO, UINT32_C(0xC0A8320A), 5600U,
        NETWORK_SERVICE_UDP_VIDEO_PROFILE_V1, {0}
    };
    return config;
}

static void Acceptance_RecordFault(SysResult_t result)
{
    if (g_udp_acceptance_status.first_fault == SYS_OK)
        g_udp_acceptance_status.first_fault = result;
}

static void Acceptance_ClearPending(void)
{
    s_acceptance.pending = (AcceptancePending_t){.active = false};
    g_udp_acceptance_status.pending_id = 0U;
    g_udp_acceptance_status.pending_operation = 0U;
    g_udp_acceptance_status.pending_service = RUNTIME_TARGET_COUNT;
    g_udp_acceptance_status.pending_accepted = 0U;
}

static void Acceptance_Cleanup(void);

static void Acceptance_ClearForeground(void)
{
    s_acceptance.foreground = (AcceptanceForeground_t){.active = false};
    g_udp_acceptance_status.queued_revision = 0U;
    g_udp_acceptance_status.queued_operation = 0U;
    g_udp_acceptance_status.queued_started_ms = 0U;
}

//未派发意图没有生产命令ID。撤销它不能清除正在等待真实终结的pending。
static void Acceptance_CancelForeground(SysResult_t reason, bool stopped)
{
    if (!s_acceptance.foreground.active)
        return;
    g_udp_acceptance_status.foreground_state = stopped ?
        UDP_ACCEPTANCE_FOREGROUND_CANCELLED : UDP_ACCEPTANCE_FOREGROUND_FAILED;
    g_udp_acceptance_status.foreground_result = reason;
    Acceptance_ClearForeground();
}

static bool Acceptance_Begin(RuntimeEventTarget_t service, uint32_t operation,
    AcceptanceStep_t step, uint32_t budget, UdpAcceptanceState_t state)
{
    bool cleanup = step == ACCEPTANCE_NETWORK_STOP || step == ACCEPTANCE_CAMERA_STOP;
    uint32_t reserved = g_udp_acceptance_status.network_owned + g_udp_acceptance_status.camera_owned;
    if (s_acceptance.pending.active)
    {
        //保留已入队的准确身份，不能为新请求覆盖在途终结。
        Acceptance_RecordFault(SYS_ERR_INVALID_STATE);
        g_udp_acceptance_status.uncertain = 1U;
        g_udp_acceptance_status.state = UDP_ACCEPTANCE_UNCERTAIN;
        return false;
    }
    if (s_acceptance_command_id == UINT32_MAX)
    {
        Acceptance_RecordFault(SYS_ERR_NO_RESOURCE);
        g_udp_acceptance_status.uncertain = reserved != 0U;
        g_udp_acceptance_status.state = reserved != 0U ?
            UDP_ACCEPTANCE_UNCERTAIN : UDP_ACCEPTANCE_FAULT;
        return false;
    }
    if (step == ACCEPTANCE_NETWORK_START && g_udp_acceptance_status.network_owned == 0U)
        ++reserved;
    if (step == ACCEPTANCE_CAMERA_START && g_udp_acceptance_status.camera_owned == 0U)
        ++reserved;
    if (!cleanup && UINT32_MAX - s_acceptance_command_id <= reserved)
    {
        Acceptance_RecordFault(SYS_ERR_NO_RESOURCE);
        Acceptance_Cleanup();
        return false;
    }
    s_acceptance.pending = (AcceptancePending_t)
    {
        .service = service, .step = step, .operation = operation,
        .id = ++s_acceptance_command_id, .started = Platform_TimeGetMs(),
        .budget = budget, .active = true
    };
    g_udp_acceptance_status.pending_service = service;
    g_udp_acceptance_status.pending_operation = operation;
    g_udp_acceptance_status.pending_id = s_acceptance.pending.id;
    g_udp_acceptance_status.pending_accepted = 0U;
    g_udp_acceptance_status.state = state;
    return true;
}

static void Acceptance_Cleanup(void)
{
    Acceptance_CancelForeground(g_udp_acceptance_status.first_fault != SYS_OK ?
        g_udp_acceptance_status.first_fault : SYS_ERR_INVALID_STATE,
        s_acceptance.stop_requested && g_udp_acceptance_status.first_fault == SYS_OK);
    if (g_udp_acceptance_status.network_owned != 0U)
    {
        (void)Acceptance_Begin(RUNTIME_TARGET_NETWORK, NETWORK_SERVICE_STOP,
            ACCEPTANCE_NETWORK_STOP, ACCEPTANCE_NETWORK_STOP_MS, UDP_ACCEPTANCE_NETWORK_STOP_WAIT);
    }
    else if (g_udp_acceptance_status.camera_owned != 0U)
    {
        (void)Acceptance_Begin(RUNTIME_TARGET_CAMERA, CAMERA_SERVICE_STOP,
            ACCEPTANCE_CAMERA_STOP, ACCEPTANCE_CAMERA_STOP_MS, UDP_ACCEPTANCE_CAMERA_STOP_WAIT);
    }
    else
    {
        g_udp_acceptance_status.cleanup_result = SYS_OK;
        g_udp_acceptance_status.uncertain = 0U;
        s_acceptance.stop_requested = false;
        g_udp_acceptance_status.state = g_udp_acceptance_status.first_fault == SYS_OK ?
            UDP_ACCEPTANCE_DONE : UDP_ACCEPTANCE_FAULT;
    }
}

void UdpAcceptance_Abort(SysResult_t reason)
{
    if (!App_MessagesIsOwner(RUNTIME_TARGET_CONTROL) || reason >= SYS_OK)
        return;
    Acceptance_RecordFault(reason);
    Acceptance_CancelForeground(reason, false);
    if (!s_acceptance.initialized)
    {
        g_udp_acceptance_status.state = UDP_ACCEPTANCE_FAULT;
        return;
    }
    s_acceptance.stop_requested = true;
    if (!s_acceptance.pending.active)
        Acceptance_Cleanup();
}

static SysResult_t Acceptance_Result(const AppV3ServiceEvent_t *event, void *context)
{
    AcceptancePending_t *pending = &s_acceptance.pending;
    (void)context;
    if (event->requester != RUNTIME_TARGET_CONTROL || !pending->active ||
        event->service != pending->service || event->command_id != pending->id)
    {
        ++g_udp_acceptance_status.callback_foreign;
        return SYS_OK;
    }
    if (!pending->accepted || !event->real_hardware || event->simulated_running || pending->event_ready ||
        event->sequence == 0U || event->sequence <= s_acceptance.sequence[event->service])
    {
        ++g_udp_acceptance_status.callback_rejected;
        return SYS_OK;
    }
    pending->event = *event;
    pending->event_ready = true;
    s_acceptance.sequence[event->service] = event->sequence;
    return SYS_OK;
}

SysResult_t UdpAcceptance_Init(void)
{
    SysResult_t result;
    if (!App_MessagesIsOwner(RUNTIME_TARGET_CONTROL))
        return SYS_ERR_INVALID_STATE;
    if (s_acceptance.initialized)
        return SYS_ERR_ALREADY_EXISTS;
    if (!AppV3_BusinessReady())
        return SYS_ERR_BUSY;
    result = AppV3Business_Subscribe(RUNTIME_TARGET_COUNT, Acceptance_Result,
        &s_acceptance, &s_acceptance.ticket);
    if (result == SYS_OK)
    {
        s_acceptance.initialized = true;
        g_udp_acceptance_status.state = UDP_ACCEPTANCE_IDLE;
        g_udp_acceptance_status.pending_service = RUNTIME_TARGET_COUNT;
    }
    return result;
}

static bool Acceptance_Ready(const AppV3ServiceEvent_t *event)
{
    return event->result == SYS_OK && event->hardware.state == APP_V3_HW_ACTIVE &&
        event->hardware.first_fault == SYS_OK && (event->hardware.flags & 0x13U) == 0x13U &&
        (event->hardware.flags & 0x0cU) == 0U;
}

static void Acceptance_Finish(void)
{
    AcceptancePending_t pending = s_acceptance.pending;
    AppV3ServiceEvent_t event = pending.event;
    bool timed_out = g_udp_acceptance_status.uncertain != 0U;
    SysResult_t result = event.result;

    if (event.service == RUNTIME_TARGET_NETWORK)
        g_udp_acceptance_status.network = event;
    else
        g_udp_acceptance_status.camera = event;
    ++g_udp_acceptance_status.terminal_count;
    Acceptance_ClearPending();
    //退休可以成功，硬件报告中的原始故障仍必须留在验收记录中。
    if (event.hardware.first_fault != SYS_OK)
        Acceptance_RecordFault(event.hardware.first_fault);

    if (pending.step == ACCEPTANCE_NETWORK_STOP || pending.step == ACCEPTANCE_CAMERA_STOP)
    {
        if (result != SYS_OK || event.hardware.state != APP_V3_HW_READY)
        {
            result = result != SYS_OK ? result : SYS_ERR_PROTOCOL;
            Acceptance_RecordFault(result);
            g_udp_acceptance_status.cleanup_result = result;
            g_udp_acceptance_status.uncertain = 1U;
            g_udp_acceptance_status.state = UDP_ACCEPTANCE_UNCERTAIN;
            return;
        }
        if (pending.step == ACCEPTANCE_NETWORK_STOP)
            g_udp_acceptance_status.network_owned = 0U;
        else
            g_udp_acceptance_status.camera_owned = 0U;
        g_udp_acceptance_status.uncertain = 0U;
        Acceptance_Cleanup();
        return;
    }

    if (timed_out || result != SYS_OK || s_acceptance.stop_requested)
    {
        if (result != SYS_OK)
            Acceptance_RecordFault(result);
        Acceptance_Cleanup();
        return;
    }

    switch (pending.step)
    {
    case ACCEPTANCE_CAMERA_QUERY:
        if (event.hardware.state != APP_V3_HW_READY || event.hardware.first_fault != SYS_OK)
        {
            Acceptance_RecordFault(SYS_ERR_INVALID_STATE);
            Acceptance_Cleanup();
            break;
        }
        (void)Acceptance_Begin(RUNTIME_TARGET_NETWORK, NETWORK_SERVICE_START,
            ACCEPTANCE_NETWORK_START, ACCEPTANCE_RESULT_MS, UDP_ACCEPTANCE_NETWORK_START_WAIT);
        break;
    case ACCEPTANCE_NETWORK_START:
    case ACCEPTANCE_NETWORK_RESTART:
        if (event.hardware.state != APP_V3_HW_ACTIVE || event.hardware.first_fault != SYS_OK)
        {
            Acceptance_RecordFault(SYS_ERR_INVALID_STATE);
            Acceptance_Cleanup();
            break;
        }
        s_acceptance.ready_started = Platform_TimeGetMs();
        s_acceptance.query_tick = Platform_TimeGetMs() - ACCEPTANCE_QUERY_MS;
        g_udp_acceptance_status.state = UDP_ACCEPTANCE_NETWORK_READY_WAIT;
        break;
    case ACCEPTANCE_NETWORK_QUERY:
        if (Acceptance_Ready(&event))
            g_udp_acceptance_status.state = s_acceptance.recovering_stream ?
                UDP_ACCEPTANCE_STREAMING : UDP_ACCEPTANCE_H0_READY;
        else if (event.hardware.first_fault != SYS_OK || event.hardware.state == APP_V3_HW_FAULT)
        {
            Acceptance_RecordFault(event.hardware.first_fault != SYS_OK ?
                event.hardware.first_fault : SYS_ERR_IO);
            Acceptance_Cleanup();
        }
        else
            g_udp_acceptance_status.state = UDP_ACCEPTANCE_NETWORK_READY_WAIT;
        break;
    case ACCEPTANCE_CAMERA_START:
        if (event.hardware.state == APP_V3_HW_ACTIVE && event.hardware.first_fault == SYS_OK)
            g_udp_acceptance_status.state = UDP_ACCEPTANCE_STREAMING;
        else
        {
            Acceptance_RecordFault(SYS_ERR_INVALID_STATE);
            Acceptance_Cleanup();
        }
        break;
    case ACCEPTANCE_QUERY_ONLY:
        if (event.hardware.first_fault != SYS_OK || event.hardware.state == APP_V3_HW_FAULT)
        {
            Acceptance_RecordFault(event.hardware.first_fault != SYS_OK ?
                event.hardware.first_fault : SYS_ERR_IO);
            Acceptance_Cleanup();
        }
        else
            g_udp_acceptance_status.state = s_acceptance.query_return_state;
        break;
    default:
        Acceptance_RecordFault(SYS_ERR_PROTOCOL);
        Acceptance_Cleanup();
        break;
    }
}

static SysResult_t Acceptance_Submit(void)
{
    AcceptancePending_t *pending = &s_acceptance.pending;
    if (pending->service == RUNTIME_TARGET_CAMERA)
        return CameraService_Request(pending->id, (CameraServiceOperation_t)pending->operation, 0U);
    if (pending->step == ACCEPTANCE_NETWORK_START || pending->step == ACCEPTANCE_NETWORK_RESTART)
        return NetworkService_RequestConfig(pending->id,
            (NetworkServiceOperation_t)pending->operation, s_acceptance.config);
    return NetworkService_Request(pending->id, (NetworkServiceOperation_t)pending->operation, 0U);
}

static void Acceptance_AdvancePending(void)
{
    AcceptancePending_t *pending = &s_acceptance.pending;
    SysResult_t result;
    uint32_t now = Platform_TimeGetMs();
    bool ready_expired = pending->step == ACCEPTANCE_NETWORK_QUERY &&
        now - s_acceptance.ready_started >= ACCEPTANCE_READY_MS;

    //先判定观察截止期，再消费本轮才取到的终结。迟到结果仍用于真实资源退休。
    if (ready_expired || (pending->accepted && now - pending->started >= pending->budget))
    {
        Acceptance_RecordFault(SYS_ERR_TIMEOUT);
        Acceptance_CancelForeground(SYS_ERR_TIMEOUT, false);
        if (!pending->accepted)
        {
            Acceptance_ClearPending();
            Acceptance_Cleanup();
            return;
        }
        g_udp_acceptance_status.uncertain = 1U;
        g_udp_acceptance_status.state = UDP_ACCEPTANCE_UNCERTAIN;
    }
    if (pending->event_ready)
    {
        Acceptance_Finish();
        return;
    }
    if (!pending->accepted)
    {
        //未入队的意图同样不能在 Control 长时间未调度后越过提交期限。
        result = now - pending->started >= ACCEPTANCE_SUBMIT_MS ?
            SYS_ERR_TIMEOUT : Acceptance_Submit();
        if (result == SYS_OK)
        {
            pending->accepted = true;
            pending->started = now;
            g_udp_acceptance_status.pending_accepted = 1U;
            if (pending->step == ACCEPTANCE_NETWORK_START)
                g_udp_acceptance_status.network_owned = 1U;
            if (pending->step == ACCEPTANCE_CAMERA_START)
                g_udp_acceptance_status.camera_owned = 1U;
            return;
        }
        if ((result == SYS_ERR_BUSY || result == SYS_ERR_NO_RESOURCE) &&
            now - pending->started < ACCEPTANCE_SUBMIT_MS)
            return;
        result = result == SYS_ERR_BUSY || result == SYS_ERR_NO_RESOURCE ?
            SYS_ERR_TIMEOUT : result;
        Acceptance_RecordFault(result);
        if (pending->step == ACCEPTANCE_NETWORK_STOP || pending->step == ACCEPTANCE_CAMERA_STOP)
        {
            Acceptance_ClearPending();
            g_udp_acceptance_status.cleanup_result = result;
            g_udp_acceptance_status.uncertain = 1U;
            g_udp_acceptance_status.state = UDP_ACCEPTANCE_UNCERTAIN;
        }
        else
        {
            Acceptance_ClearPending();
            Acceptance_Cleanup();
        }
        return;
    }
}

static SysResult_t Acceptance_Command(uint32_t operation, const NetworkServiceConfig_t *config)
{
    NetworkServiceConfig_t fixed = UdpAcceptance_DefaultConfig();
    uint32_t state = g_udp_acceptance_status.state;
    if (operation < UDP_ACCEPTANCE_H0_START || operation > UDP_ACCEPTANCE_QUERY)
        return SYS_ERR_INVALID_ARG;
    if (operation == UDP_ACCEPTANCE_STOP)
    {
        Acceptance_CancelForeground(SYS_ERR_INVALID_STATE, true);
        s_acceptance.stop_requested = true;
        if (!s_acceptance.pending.active)
            Acceptance_Cleanup();
        return SYS_OK;
    }
    if (s_acceptance.pending.active)
        return SYS_ERR_BUSY;
    if (operation == UDP_ACCEPTANCE_H0_START)
    {
        if ((state != UDP_ACCEPTANCE_IDLE && state != UDP_ACCEPTANCE_DONE) ||
            g_udp_acceptance_status.first_fault != SYS_OK ||
            memcmp(config, &fixed, sizeof(fixed)) != 0)
            return SYS_ERR_INVALID_ARG;
        s_acceptance.config = *config;
        s_acceptance.recovering_stream = false;
        return Acceptance_Begin(RUNTIME_TARGET_CAMERA, CAMERA_SERVICE_HARDWARE_QUERY,
            ACCEPTANCE_CAMERA_QUERY, ACCEPTANCE_RESULT_MS, UDP_ACCEPTANCE_CAMERA_QUERY_WAIT) ?
            SYS_OK : SYS_ERR_NO_RESOURCE;
    }
    if (operation == UDP_ACCEPTANCE_STREAM_START)
    {
        if (state != UDP_ACCEPTANCE_H0_READY ||
            g_udp_acceptance_status.first_fault != SYS_OK ||
            memcmp(config, &fixed, sizeof(fixed)) != 0)
            return SYS_ERR_INVALID_STATE;
        return Acceptance_Begin(RUNTIME_TARGET_CAMERA, CAMERA_SERVICE_START,
            ACCEPTANCE_CAMERA_START, ACCEPTANCE_CAMERA_START_MS, UDP_ACCEPTANCE_CAMERA_START_WAIT) ?
            SYS_OK : SYS_ERR_NO_RESOURCE;
    }
    if (operation == UDP_ACCEPTANCE_RESTART)
    {
        if ((state != UDP_ACCEPTANCE_H0_READY && state != UDP_ACCEPTANCE_STREAMING) ||
            memcmp(config, &fixed, sizeof(fixed)) != 0 ||
            g_udp_acceptance_status.first_fault != SYS_OK)
            return SYS_ERR_INVALID_ARG;
        s_acceptance.config = *config;
        s_acceptance.recovering_stream = state == UDP_ACCEPTANCE_STREAMING;
        return Acceptance_Begin(RUNTIME_TARGET_NETWORK, NETWORK_SERVICE_RESTART,
            ACCEPTANCE_NETWORK_RESTART, ACCEPTANCE_NETWORK_STOP_MS, UDP_ACCEPTANCE_NETWORK_START_WAIT) ?
            SYS_OK : SYS_ERR_NO_RESOURCE;
    }
    if (operation == UDP_ACCEPTANCE_QUERY)
    {
        if (state != UDP_ACCEPTANCE_H0_READY && state != UDP_ACCEPTANCE_STREAMING)
            return SYS_ERR_INVALID_STATE;
        s_acceptance.query_return_state = state;
        s_acceptance.query_tick = Platform_TimeGetMs();
        return Acceptance_Begin(RUNTIME_TARGET_NETWORK, NETWORK_SERVICE_QUERY,
            ACCEPTANCE_QUERY_ONLY, ACCEPTANCE_RESULT_MS, (UdpAcceptanceState_t)state) ?
            SYS_OK : SYS_ERR_NO_RESOURCE;
    }
    return SYS_ERR_INVALID_ARG;
}

static SysResult_t Acceptance_DispatchForeground(void)
{
    UdpAcceptanceCommand_t command = s_acceptance.foreground.command;
    SysResult_t result;
    if (!s_acceptance.foreground.active || s_acceptance.pending.active)
        return SYS_ERR_BUSY;
    //先移出槽，再进入原生命周期入口。入口失败可启动清理，但不能重派同一意图。
    Acceptance_ClearForeground();
    if (s_acceptance.stop_requested || g_udp_acceptance_status.first_fault != SYS_OK ||
        g_udp_acceptance_status.uncertain != 0U)
        result = g_udp_acceptance_status.first_fault != SYS_OK ?
            g_udp_acceptance_status.first_fault : SYS_ERR_INVALID_STATE;
    else
        result = Acceptance_Command(command.operation, &command.config);
    g_udp_acceptance_status.foreground_state = result == SYS_OK ?
        UDP_ACCEPTANCE_FOREGROUND_DISPATCHED : UDP_ACCEPTANCE_FOREGROUND_FAILED;
    g_udp_acceptance_status.foreground_result = result;
    if (result != SYS_OK)
    {
        Acceptance_RecordFault(result);
        if (!s_acceptance.pending.active)
            Acceptance_Cleanup();
    }
    return result;
}

static SysResult_t Acceptance_AdmitForeground(const UdpAcceptanceCommand_t *command)
{
    NetworkServiceConfig_t fixed = UdpAcceptance_DefaultConfig();
    uint32_t state = g_udp_acceptance_status.state;
    if (memcmp(&command->config, &fixed, sizeof(fixed)) != 0)
        return SYS_ERR_INVALID_ARG;
    if (s_acceptance.stop_requested || g_udp_acceptance_status.first_fault != SYS_OK ||
        g_udp_acceptance_status.uncertain != 0U)
        return SYS_ERR_INVALID_STATE;
    if (s_acceptance.foreground.active)
        return SYS_ERR_BUSY;
    if (s_acceptance.pending.active && s_acceptance.pending.step != ACCEPTANCE_QUERY_ONLY)
        return SYS_ERR_BUSY;
    if ((command->operation == UDP_ACCEPTANCE_STREAM_START && state != UDP_ACCEPTANCE_H0_READY) ||
        (command->operation == UDP_ACCEPTANCE_RESTART &&
         state != UDP_ACCEPTANCE_H0_READY && state != UDP_ACCEPTANCE_STREAMING))
        return SYS_ERR_INVALID_STATE;

    s_acceptance.foreground.command = *command;
    s_acceptance.foreground.started_ms = Platform_TimeGetMs();
    s_acceptance.foreground.active = true;
    g_udp_acceptance_status.queued_revision = command->revision;
    g_udp_acceptance_status.queued_operation = command->operation;
    g_udp_acceptance_status.queued_started_ms = s_acceptance.foreground.started_ms;
    g_udp_acceptance_status.foreground_revision = command->revision;
    g_udp_acceptance_status.foreground_operation = command->operation;
    g_udp_acceptance_status.foreground_state = UDP_ACCEPTANCE_FOREGROUND_QUEUED;
    g_udp_acceptance_status.foreground_result = SYS_OK;
    return s_acceptance.pending.active ? SYS_OK : Acceptance_DispatchForeground();
}

static void Acceptance_ReadCommand(void)
{
    uint32_t revision = g_udp_acceptance_command.revision;
    UdpAcceptanceCommand_t command;
    SysResult_t result;
    if (revision == 0U || revision == s_acceptance.observed_revision)
        return;
    if (revision <= s_acceptance.revision_watermark)
        result = SYS_ERR_PROTOCOL;
    else
    {
        command = g_udp_acceptance_command;
        //调试写入须在 CPU 暂停时完成，revision 作为最后发布字段。
        if (command.revision != revision || g_udp_acceptance_command.revision != revision)
            result = SYS_ERR_BUSY;
        else if (command.operation == UDP_ACCEPTANCE_STREAM_START ||
                 command.operation == UDP_ACCEPTANCE_RESTART)
            result = Acceptance_AdmitForeground(&command);
        else
            result = Acceptance_Command(command.operation, &command.config);
    }
    g_udp_acceptance_status.command_result = result;
    if (result == SYS_ERR_BUSY)
    {
        //没有接纳或终结，发布区保持不变时会自动重试，不能提前燃烧revision。
        g_udp_acceptance_status.busy_revision = revision;
        return;
    }
    s_acceptance.observed_revision = revision;
    if (revision > s_acceptance.revision_watermark)
        s_acceptance.revision_watermark = revision;
    if (result == SYS_OK)
        g_udp_acceptance_status.accepted_revision = revision;
    else
        g_udp_acceptance_status.rejected_revision = revision;
}

void UdpAcceptance_Poll(void)
{
    uint32_t now;
    if (!App_MessagesIsOwner(RUNTIME_TARGET_CONTROL) || !s_acceptance.initialized)
        return;
    ++g_udp_acceptance_status.heartbeat;
    Acceptance_ReadCommand();
    if (s_acceptance.pending.active)
    {
        Acceptance_AdvancePending();
        if (!s_acceptance.pending.active && s_acceptance.foreground.active)
            (void)Acceptance_DispatchForeground();
        return;
    }
    if (s_acceptance.foreground.active)
    {
        (void)Acceptance_DispatchForeground();
        return;
    }
    now = Platform_TimeGetMs();
    if (g_udp_acceptance_status.state == UDP_ACCEPTANCE_H0_READY ||
        g_udp_acceptance_status.state == UDP_ACCEPTANCE_STREAMING)
    {
        if (now - s_acceptance.query_tick >= ACCEPTANCE_QUERY_MS)
            (void)Acceptance_Command(UDP_ACCEPTANCE_QUERY, &s_acceptance.config);
        return;
    }
    if (g_udp_acceptance_status.state != UDP_ACCEPTANCE_NETWORK_READY_WAIT)
        return;
    if (now - s_acceptance.ready_started >= ACCEPTANCE_READY_MS)
    {
        Acceptance_RecordFault(SYS_ERR_TIMEOUT);
        Acceptance_Cleanup();
    }
    else if (now - s_acceptance.query_tick >= ACCEPTANCE_QUERY_MS)
    {
        s_acceptance.query_tick = now;
        (void)Acceptance_Begin(RUNTIME_TARGET_NETWORK, NETWORK_SERVICE_QUERY,
            ACCEPTANCE_NETWORK_QUERY, ACCEPTANCE_RESULT_MS, UDP_ACCEPTANCE_NETWORK_READY_WAIT);
    }
}
