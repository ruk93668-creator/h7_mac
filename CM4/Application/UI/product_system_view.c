#include "product_system_view.h"
#include "runtime_event.h"
#include <stddef.h>
#include <string.h>

//名称对应既有登记身份，不从对端传递任务指针或可变字符串。
static const char * const s_task_names[] =
{
    "Camera", "Usb", "Control", "IPC", "Storage", "Network"
};

//登记身份变化时必须显式更新本地名称，不允许静默补空指针。
typedef char ProductSystemTaskNameCountCheck[
    (sizeof(s_task_names) / sizeof(s_task_names[0]) == RUNTIME_TARGET_COUNT) ? 1 : -1];

//先验证完整输入，失败时不污染上次可显示的本地快照。
SysResult_t ProductSystemView_Build(const IpcProductSnapshot_t *source,
    uint32_t server_generation, uint32_t received_ms, OledUiSystemStatus_t *status)
{
    const IpcProductSystemStatus_t *system;
    uint32_t i;
    uint32_t previous;

    //拒绝空输出、未建立的会话和未发布的版本。
    if (source == NULL || status == NULL)
        return SYS_ERR_INVALID_ARG;
    if (server_generation == 0U || source->revision == 0U)
        return SYS_ERR_INVALID_STATE;
    system = &source->system;
    //先检查容量，再核对所有任务的身份和栈水位范围。
    if (system->task_count > IPC_PRODUCT_TASK_CAPACITY || system->task_count > OLED_UI_TASK_CAPACITY)
        return SYS_ERR_PROTOCOL;
    for (i = 0U; i < system->task_count; ++i)
    {
        if (system->tasks[i].target >= RUNTIME_TARGET_COUNT || system->tasks[i].stack_bytes == 0U ||
            system->tasks[i].minimum_free_bytes > system->tasks[i].stack_bytes)
            return SYS_ERR_PROTOCOL;
        //一个快照中每个任务只能出现一次，避免不同记录共用同一光标身份。
        for (previous = 0U; previous < i; ++previous)
            if (system->tasks[previous].target == system->tasks[i].target)
                return SYS_ERR_PROTOCOL;
    }
    //所有记录验证通过后才填写输出，保留原始版本和本核接收时间。
    memset(status, 0, sizeof(*status));
    status->version = OLED_UI_SYSTEM_VERSION;
    status->session = server_generation;
    status->generation = source->revision;
    status->received_ms = received_ms;
    status->uptime_ms = system->uptime_ms;
    status->flags = OLED_UI_SYSTEM_UPTIME | OLED_UI_SYSTEM_REGISTERED_ONLY;
    status->total = system->task_count;
    status->count = (uint8_t)system->task_count;
    if (status->count != 0U)
        status->flags |= OLED_UI_SYSTEM_TASKS;
    for (i = 0U; i < system->task_count; ++i)
    {
        const IpcProductTaskStatus_t *input = &system->tasks[i];
        OledUiTaskStatus_t *output = &status->tasks[i];

        //目标零是Camera，UI任务身份必须非零，故使用固定加一映射。
        output->id = input->target + 1U;
        output->stack_bytes = input->stack_bytes;
        output->hwm_bytes = input->minimum_free_bytes;
        output->flags = OLED_UI_TASK_STACK;
        output->state = OLED_UI_TASK_VALUE_UNKNOWN;
        output->priority = OLED_UI_TASK_VALUE_UNKNOWN;
        memcpy(output->name, s_task_names[input->target], strlen(s_task_names[input->target]) + 1U);
    }
    return SYS_OK;
}
