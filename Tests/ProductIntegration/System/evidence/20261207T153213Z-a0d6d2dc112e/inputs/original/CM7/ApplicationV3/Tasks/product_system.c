#include "product_system.h"
#include "app_events.h"
#include "ipc_service.h"
#include <stddef.h>
#include <string.h>

//固定Control采样节拍，不创建任务、队列或统计定时器。
static uint32_t s_sampled_ms;
//允许启动时刻零立即采样，与零值时间戳区分。
static bool s_sampled;

//由任务登记模块实现，必须读取真实静态栈资源，不能复制一份容量常数。
extern bool AppV3_ReadStaticStackBytes(RuntimeEventTarget_t target, uint32_t *bytes);

//完整取得六个已登记业务任务，失败时不发布部分或虚构的水位。
static bool ProductSystem_ReadTasks(IpcProductSystemStatus_t *status);

//从原正式拥有者接口取历史最小空闲栈，单位转换后复核范围。
static bool ProductSystem_ReadTasks(IpcProductSystemStatus_t *status)
{
    UBaseType_t remaining[RUNTIME_TARGET_COUNT];
    uint32_t bytes;
    uint32_t target;

    if (RUNTIME_TARGET_COUNT > IPC_PRODUCT_TASK_CAPACITY || !App_EventsReadStackWatermarks(remaining))
        return false;
    for (target = 0U; target < RUNTIME_TARGET_COUNT; ++target)
    {
        if (!AppV3_ReadStaticStackBytes((RuntimeEventTarget_t)target, &bytes) || bytes == 0U ||
            remaining[target] > UINT32_MAX / sizeof(StackType_t) ||
            remaining[target] * sizeof(StackType_t) > bytes)
            return false;
        status->tasks[target].target = target;
        status->tasks[target].stack_bytes = bytes;
        status->tasks[target].minimum_free_bytes = (uint32_t)(remaining[target] * sizeof(StackType_t));
    }
    status->task_count = RUNTIME_TARGET_COUNT;
    return true;
}

//按固定入口采样真实本地信息，不能把调试全局当作业务读取接口。
SysResult_t ProductSystem_Sample(uint32_t now_ms, IpcProductSystemStatus_t *status)
{
    IpcProductSystemStatus_t sample;
    IpcRuntimeStatus_t runtime;
    SysResult_t result;

    if (status == NULL)
        return SYS_ERR_INVALID_ARG;
    if (!App_EventsIsOwner(RUNTIME_TARGET_CONTROL))
        return SYS_ERR_INVALID_STATE;
    if (s_sampled && (uint32_t)(now_ms - s_sampled_ms) < PRODUCT_SYSTEM_SAMPLE_MS)
        return SYS_ERR_BUSY;
    memset(&sample, 0, sizeof(sample));
    sample.uptime_ms = now_ms;
    result = IPC_Service_GetRuntimeStatus(&runtime);
    sample.ipc_result = result;
    if (result == SYS_OK)
    {
        if (runtime.peer_state <= IPC_PEER_PROTOCOL_ERROR)
        {
            sample.ipc_peer_state = runtime.peer_state;
            sample.ipc_result = runtime.read_result;
        }
        else
        {
            sample.ipc_peer_state = IPC_PEER_PROTOCOL_ERROR;
            sample.ipc_result = SYS_ERR_PROTOCOL;
        }
    }
    if (!ProductSystem_ReadTasks(&sample))
    {
        //未知不是零余量，清空未完整确认的条目并撤销任务有效数量。
        memset(sample.tasks, 0, sizeof(sample.tasks));
        sample.task_count = 0U;
    }
    *status = sample;
    s_sampled_ms = now_ms;
    s_sampled = true;
    return SYS_OK;
}
