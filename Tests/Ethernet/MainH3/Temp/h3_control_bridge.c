#include "h3_control_bridge.h"
#include "app_messages.h"
#include "app_services.h"
#include <stddef.h>
#include <string.h>

#define H3_MAILBOX_DEADLINE_MS 5000U
#define H3_SUPERVISOR_DEADLINE_MS 180000U

typedef char H3CommandSizeCheck[(sizeof(H3ControlCommand_t) == 32U) ? 1 : -1];
typedef char H3CommandConfigOffsetCheck[(offsetof(H3ControlCommand_t, config) == 16U) ? 1 : -1];

extern void $Super$$AppV3Supervisor_Poll(void);

//调试器先填写值，最后发布revision；测试侧从不写正式服务内部状态。
volatile H3ControlCommand_t g_h3_command =
{
    H3_CONTROL_VERSION, 0U, H3_COMMAND_NONE, 1U,
    {
        NETWORK_SERVICE_CONFIG_VERSION, NETWORK_SERVICE_CONFIG_BYTES,
        ETH_ADDRESS_STATIC, NETWORK_SERVICE_MODE_UDP_VIDEO,
        0xC0A8320AU, 5600U, NETWORK_SERVICE_UDP_VIDEO_PROFILE_V1, {0}
    }
};
volatile H3ControlStatus_t g_h3_status;

//Control私有静态快照，避免把大状态对象放到原768字栈上。
static struct
{
    H3ControlCommand_t command;
    AppV3SupervisorStatus_t observed;
    AppV3ServiceEvent_t event;
    TickType_t phase_started;
    uint32_t subscription;
    uint32_t watermark;
    uint32_t step_id;
    uint32_t expected_revision;
    uint32_t session_run_id;
    uint32_t last_sequence;
    SysResult_t terminal_result;
    H3TestOperation_t marker;
    bool initialized;
    bool active;
    bool event_ready;
    bool configured;
    bool session_owned;
    bool test_wait_timed_out;
} s_bridge;
static uint32_t s_test_command_id = 0x7A100000U;

static void H3Control_RecordFault(SysResult_t result)
{
    if (result < SYS_OK && result != SYS_ERR_BUSY &&
        result != SYS_ERR_NO_RESOURCE && g_h3_status.first_fault == SYS_OK)
        g_h3_status.first_fault = result;
}

static bool H3Control_Expired(uint32_t milliseconds)
{
    return (TickType_t)(xTaskGetTickCount() - s_bridge.phase_started) >= pdMS_TO_TICKS(milliseconds);
}

static void H3Control_Phase(H3ControlPhase_t phase)
{
    g_h3_status.phase = (uint32_t)phase;
    s_bridge.phase_started = xTaskGetTickCount();
}

static void H3Control_Finish(SysResult_t result)
{
    //只有真实测试终结已经退休时才完成前台；正式Pending只读观察。
    if (g_h3_status.test_pending_id != 0U)
        return;
    g_h3_status.command_result = result;
    H3Control_RecordFault(result);
    g_h3_status.completed_revision = s_bridge.command.revision;
    s_bridge.watermark = s_bridge.command.revision;
    s_bridge.active = false;
    s_bridge.step_id = 0U;
    H3Control_Phase(result == SYS_OK ? H3_PHASE_COMPLETE : H3_PHASE_FAULT);
}

static void H3Control_Reject(SysResult_t result)
{
    //未入队失败不伪造一次Service终结，BUSY不进入此路径。
    g_h3_status.command_result = result;
    H3Control_RecordFault(result);
    g_h3_status.rejected_revision = s_bridge.command.revision;
    s_bridge.watermark = s_bridge.command.revision;
    s_bridge.active = false;
    s_bridge.step_id = 0U;
    H3Control_Phase(H3_PHASE_FAULT);
}

static SysResult_t H3Control_TestEvent(const AppV3ServiceEvent_t *event, void *context)
{
    (void)context;
    if (event == NULL || !App_MessagesIsOwner(RUNTIME_TARGET_CONTROL))
        return SYS_ERR_INVALID_STATE;
    if (event->service != RUNTIME_TARGET_H3_TEST || event->requester != RUNTIME_TARGET_CONTROL ||
        event->real_hardware || g_h3_status.test_pending_id == 0U ||
        event->command_id != g_h3_status.test_pending_id ||
        event->parameter != s_bridge.command.run_id || s_bridge.event_ready ||
        event->sequence <= s_bridge.last_sequence)
    {
        ++g_h3_status.stale_events;
        return SYS_OK;
    }
    s_bridge.event = *event;
    s_bridge.event_ready = true;
    s_bridge.last_sequence = event->sequence;
    ++g_h3_status.test_events;
    return SYS_OK;
}

SysResult_t H3Control_Init(void)
{
    SysResult_t result;

    if (!App_MessagesIsOwner(RUNTIME_TARGET_CONTROL) || !AppV3_BusinessReady())
        return SYS_ERR_INVALID_STATE;
    if (s_bridge.initialized)
        return SYS_ERR_ALREADY_EXISTS;
    result = AppV3Business_Subscribe(RUNTIME_TARGET_H3_TEST,
        H3Control_TestEvent, NULL, &s_bridge.subscription);
    if (result == SYS_OK)
        s_bridge.initialized = true;
    return result;
}

static void H3Control_ReadCommand(void)
{
    uint32_t revision = g_h3_command.revision;
    H3ControlCommand_t *command = &s_bridge.command;
    SysResult_t result = SYS_OK;

    if (revision == 0U || revision <= s_bridge.watermark)
        return;
    if (s_bridge.active)
    {
        if (revision != command->revision)
            g_h3_status.deferred_revision = revision;
        return;
    }
    //输入只有值对象。发布号前后不同表示调试器仍在提交，留到下轮。
    *command = g_h3_command;
    if (command->revision != revision || g_h3_command.revision != revision)
        return;
    g_h3_status.active_revision = revision;
    g_h3_status.operation = command->operation;
    g_h3_status.run_id = command->run_id;
    g_h3_status.frozen_config = command->config;
    g_h3_status.timed_out = false;
    g_h3_status.cleanup_requested = false;
    g_h3_status.cleanup_result = SYS_OK;
    g_h3_status.test_result = SYS_ERR_BUSY;
    g_h3_status.deferred_revision = 0U;
    s_bridge.configured = false;
    s_bridge.event_ready = false;
    s_bridge.step_id = 0U;
    if (command->version != H3_CONTROL_VERSION || command->run_id == 0U ||
        command->operation < H3_COMMAND_START || command->operation > H3_COMMAND_RESTART)
        result = SYS_ERR_INVALID_ARG;
    else if (command->operation != H3_COMMAND_STOP &&
        (command->config.service_mode != NETWORK_SERVICE_MODE_UDP_VIDEO ||
         command->config.address_mode != ETH_ADDRESS_STATIC))
        result = SYS_ERR_NOT_SUPPORTED;
    else if (command->operation != H3_COMMAND_STOP)
        //纯值校验先于ARM和正式配置；非法RESTART不改变旧实例及测试标记。
        result = NetworkService_ValidateConfig(&command->config);
    if (result == SYS_OK && s_bridge.session_owned && command->run_id != s_bridge.session_run_id)
        result = SYS_ERR_INVALID_STATE;
    if (result == SYS_OK)
        result = AppV3Supervisor_Read(&s_bridge.observed);
    if (result == SYS_OK &&
        ((s_bridge.observed.active | s_bridge.observed.uncertain) &
         (APP_V3_PIPE_USB | APP_V3_PIPE_RECORD)) != 0U)
        result = SYS_ERR_INVALID_STATE;
    if (result == SYS_OK && !s_bridge.session_owned &&
        (s_bridge.observed.active != 0U || s_bridge.observed.uncertain != 0U ||
         s_bridge.observed.network_config.instance_owned))
        result = SYS_ERR_INVALID_STATE;
    if (result == SYS_OK && command->operation != H3_COMMAND_STOP &&
        (s_bridge.observed.planning || s_bridge.observed.pending_id != 0U))
        result = SYS_ERR_BUSY;
    if (result == SYS_ERR_BUSY || result == SYS_ERR_NO_RESOURCE)
    {
        //尚未接纳的命令可原revision重试，不覆盖任何正式在途身份。
        g_h3_status.command_result = result;
        g_h3_status.deferred_revision = revision;
        return;
    }
    if (result != SYS_OK)
    {
        H3Control_Reject(result);
        return;
    }
    s_bridge.active = true;
    s_bridge.terminal_result = SYS_ERR_BUSY;
    g_h3_status.command_result = SYS_ERR_BUSY;
    H3Control_Phase(H3_PHASE_QUEUE_ARM);
}

static void H3Control_QueueTest(H3TestOperation_t operation, H3ControlPhase_t waiting)
{
    SysResult_t result;

    if (s_bridge.step_id == 0U)
    {
        if (s_test_command_id == UINT32_MAX)
        {
            if (g_h3_status.accepted_revision == s_bridge.command.revision)
                H3Control_Finish(SYS_ERR_NO_RESOURCE);
            else
                H3Control_Reject(SYS_ERR_NO_RESOURCE);
            return;
        }
        s_bridge.step_id = ++s_test_command_id;
    }
    result = H3TestService_Request(s_bridge.step_id, operation, s_bridge.command.run_id);
    if (result == SYS_OK)
    {
        s_bridge.test_wait_timed_out = false;
        g_h3_status.test_pending_id = s_bridge.step_id;
        g_h3_status.test_pending_operation = operation;
        if (operation == H3_TEST_ARM)
            g_h3_status.accepted_revision = s_bridge.command.revision;
        H3Control_Phase(waiting);
    }
    else if (result != SYS_ERR_BUSY && result != SYS_ERR_NO_RESOURCE)
    {
        g_h3_status.test_result = result;
        if (g_h3_status.accepted_revision == s_bridge.command.revision)
            H3Control_Finish(s_bridge.terminal_result < SYS_OK &&
                s_bridge.terminal_result != SYS_ERR_BUSY ? s_bridge.terminal_result : result);
        else
            H3Control_Reject(result);
    }
    else if (H3Control_Expired(H3_MAILBOX_DEADLINE_MS))
    {
        g_h3_status.test_result = SYS_ERR_TIMEOUT;
        if (g_h3_status.accepted_revision == s_bridge.command.revision)
            H3Control_Finish(s_bridge.terminal_result < SYS_OK &&
                s_bridge.terminal_result != SYS_ERR_BUSY ? s_bridge.terminal_result : SYS_ERR_TIMEOUT);
        else
            H3Control_Reject(SYS_ERR_TIMEOUT);
    }
}

static void H3Control_QueueMarker(SysResult_t result, H3TestOperation_t marker)
{
    s_bridge.terminal_result = result;
    s_bridge.marker = marker;
    s_bridge.step_id = 0U;
    H3Control_RecordFault(result);
    H3Control_Phase(H3_PHASE_QUEUE_MARKER);
}

static void H3Control_WaitTest(bool arm)
{
    SysResult_t result;

    if (!s_bridge.event_ready)
    {
        if (!s_bridge.test_wait_timed_out && H3Control_Expired(H3_MAILBOX_DEADLINE_MS))
        {
            //已入队的身份继续保留；超时也不能把迟到ACK变成启动许可。
            g_h3_status.timed_out = true;
            s_bridge.test_wait_timed_out = true;
            ++g_h3_status.timeout_events;
            g_h3_status.command_result = SYS_ERR_TIMEOUT;
            H3Control_RecordFault(SYS_ERR_TIMEOUT);
        }
        return;
    }
    result = s_bridge.event.result;
    g_h3_status.test_result = result;
    s_bridge.event_ready = false;
    g_h3_status.test_pending_id = 0U;
    g_h3_status.test_pending_operation = 0U;
    s_bridge.step_id = 0U;
    if (s_bridge.test_wait_timed_out)
    {
        if (arm && result == SYS_OK)
            H3Control_QueueMarker(SYS_ERR_TIMEOUT, H3_TEST_MARK_FAILED);
        else
            H3Control_Finish(!arm && s_bridge.terminal_result < SYS_OK ?
                s_bridge.terminal_result : SYS_ERR_TIMEOUT);
    }
    else if (result != SYS_OK)
        H3Control_Finish(!arm && s_bridge.terminal_result < SYS_OK ? s_bridge.terminal_result : result);
    else if (arm)
        H3Control_Phase(H3_PHASE_SUPERVISOR_REQUEST);
    else
        H3Control_Finish(s_bridge.terminal_result);
}

static void H3Control_RequestSupervisor(void)
{
    SysResult_t result;
    H3ControlOperation_t operation = (H3ControlOperation_t)s_bridge.command.operation;

    if (operation == H3_COMMAND_STOP)
        result = AppV3Supervisor_StopNetwork();
    else
    {
        if (!s_bridge.configured)
        {
            result = AppV3Supervisor_ConfigureNetwork(s_bridge.command.config);
            if (result != SYS_OK)
            {
                if (result != SYS_ERR_BUSY && result != SYS_ERR_NO_RESOURCE)
                    H3Control_QueueMarker(result, H3_TEST_MARK_FAILED);
                else if (H3Control_Expired(H3_MAILBOX_DEADLINE_MS))
                    H3Control_QueueMarker(SYS_ERR_TIMEOUT, H3_TEST_MARK_FAILED);
                return;
            }
            s_bridge.configured = true;
            if (AppV3Supervisor_Read(&s_bridge.observed) != SYS_OK)
            {
                H3Control_QueueMarker(SYS_ERR_INVALID_STATE, H3_TEST_MARK_FAILED);
                return;
            }
            s_bridge.expected_revision = s_bridge.observed.network_config.desired_revision;
        }
        result = operation == H3_COMMAND_START ?
            AppV3Supervisor_StartNetwork() : AppV3Supervisor_RestartNetwork();
    }
    if (result == SYS_OK)
    {
        if (operation != H3_COMMAND_STOP)
        {
            s_bridge.session_owned = true;
            s_bridge.session_run_id = s_bridge.command.run_id;
        }
        H3Control_Phase(H3_PHASE_WAIT_SUPERVISOR);
    }
    else if (result != SYS_ERR_BUSY && result != SYS_ERR_NO_RESOURCE)
        H3Control_QueueMarker(result, H3_TEST_MARK_FAILED);
    else if (H3Control_Expired(H3_MAILBOX_DEADLINE_MS))
        H3Control_QueueMarker(SYS_ERR_TIMEOUT, H3_TEST_MARK_FAILED);
}

static void H3Control_Observe(void)
{
    AppV3SupervisorStatus_t *status = &s_bridge.observed;
    AppV3SupervisorNetworkStatus_t *network = &status->network_config;
    bool stopped;

    if (AppV3Supervisor_Read(status) != SYS_OK)
        return;
    g_h3_status.supervisor = *status;
    if (!s_bridge.active || (g_h3_status.phase != H3_PHASE_WAIT_SUPERVISOR &&
        g_h3_status.phase != H3_PHASE_WAIT_ABORT))
        return;
    stopped = !status->planning && status->pending_id == 0U &&
        status->active == 0U && status->uncertain == 0U &&
        !network->instance_owned && !network->pending_valid;
    if (g_h3_status.phase == H3_PHASE_WAIT_ABORT)
    {
        if (stopped)
        {
            s_bridge.session_owned = false;
            g_h3_status.cleanup_result = SYS_OK;
            H3Control_QueueMarker(s_bridge.terminal_result, H3_TEST_MARK_FAILED);
        }
        else if (H3Control_Expired(H3_SUPERVISOR_DEADLINE_MS))
        {
            //仍在途的真实资源保留在公开快照中，不把超时当作STOP完成。
            g_h3_status.cleanup_result = SYS_ERR_TIMEOUT;
            H3Control_QueueMarker(s_bridge.terminal_result, H3_TEST_MARK_FAILED);
        }
        return;
    }
    if (s_bridge.command.operation == H3_COMMAND_STOP && stopped)
    {
        s_bridge.session_owned = false;
        H3Control_QueueMarker(SYS_OK, H3_TEST_MARK_STOPPED);
    }
    else if (s_bridge.command.operation != H3_COMMAND_STOP && !status->planning &&
        status->pending_id == 0U && network->ready && network->active_valid &&
        network->desired_running && network->result == SYS_OK &&
        (status->active & (APP_V3_PIPE_CAMERA | APP_V3_PIPE_NETWORK)) ==
        (APP_V3_PIPE_CAMERA | APP_V3_PIPE_NETWORK) && status->uncertain == 0U)
    {
        if (network->active_revision != s_bridge.expected_revision ||
            memcmp(&network->active_config, &s_bridge.command.config, sizeof(network->active_config)) != 0)
            H3Control_QueueMarker(SYS_ERR_PROTOCOL, H3_TEST_MARK_FAILED);
        else
            H3Control_QueueMarker(SYS_OK, H3_TEST_MARK_RUNNING);
    }
    else if (!status->planning && status->pending_id == 0U &&
        network->result < SYS_OK && network->result != SYS_ERR_BUSY)
    {
        //只结束失败的测试事务，不把仍uncertain的资源伪称STOPPED。
        if (stopped)
            s_bridge.session_owned = false;
        H3Control_QueueMarker(network->result, H3_TEST_MARK_FAILED);
    }
    else if (!g_h3_status.timed_out && H3Control_Expired(H3_SUPERVISOR_DEADLINE_MS))
    {
        g_h3_status.timed_out = true;
        ++g_h3_status.timeout_events;
        s_bridge.terminal_result = SYS_ERR_TIMEOUT;
        g_h3_status.command_result = SYS_ERR_TIMEOUT;
        H3Control_RecordFault(SYS_ERR_TIMEOUT);
        g_h3_status.cleanup_requested = true;
        g_h3_status.cleanup_result = SYS_ERR_BUSY;
        H3Control_Phase(H3_PHASE_ABORT_REQUEST);
    }
}

static void H3Control_Abort(void)
{
    SysResult_t result = AppV3Supervisor_StopNetwork();

    //使用同一监督器撤销运行意图，STOP可加入原计划且不清除正式Pending。
    if (result == SYS_OK)
        H3Control_Phase(H3_PHASE_WAIT_ABORT);
    else if (result != SYS_ERR_BUSY && result != SYS_ERR_NO_RESOURCE)
    {
        g_h3_status.cleanup_result = result;
        H3Control_QueueMarker(s_bridge.terminal_result, H3_TEST_MARK_FAILED);
    }
    else if (H3Control_Expired(H3_MAILBOX_DEADLINE_MS))
    {
        g_h3_status.cleanup_result = SYS_ERR_TIMEOUT;
        H3Control_QueueMarker(s_bridge.terminal_result, H3_TEST_MARK_FAILED);
    }
}

static void H3Control_Advance(void)
{
    H3Control_ReadCommand();
    if (!s_bridge.active)
        return;
    switch ((H3ControlPhase_t)g_h3_status.phase)
    {
        case H3_PHASE_QUEUE_ARM:
            H3Control_QueueTest(H3_TEST_ARM, H3_PHASE_WAIT_ARM);
            break;
        case H3_PHASE_WAIT_ARM:
            H3Control_WaitTest(true);
            break;
        case H3_PHASE_SUPERVISOR_REQUEST:
            H3Control_RequestSupervisor();
            break;
        case H3_PHASE_QUEUE_MARKER:
            H3Control_QueueTest(s_bridge.marker, H3_PHASE_WAIT_MARKER);
            break;
        case H3_PHASE_WAIT_MARKER:
            H3Control_WaitTest(false);
            break;
        case H3_PHASE_ABORT_REQUEST:
            H3Control_Abort();
            break;
        default:
            break;
    }
}

void H3Control_Poll(void)
{
    SysResult_t result;

    if (!App_MessagesIsOwner(RUNTIME_TARGET_CONTROL) || !AppV3_BusinessReady())
        return;
    ++g_h3_status.heartbeat;
    if (!s_bridge.initialized)
    {
        result = H3Control_Init();
        if (result != SYS_OK)
        {
            H3Control_RecordFault(result);
            g_h3_status.command_result = result;
            g_h3_status.phase = H3_PHASE_FAULT;
            //测试接入失败不阻止原Supervisor推进已有资源。
            $Super$$AppV3Supervisor_Poll();
            return;
        }
    }
    H3Control_Advance();
    $Super$$AppV3Supervisor_Poll();
    H3Control_Observe();
}
