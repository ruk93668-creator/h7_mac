#include "udp_acceptance_controller.h"
#include "../../../../CM7/ApplicationV3/Tasks/service_tasks.h"
#include "../../../../CM7/ApplicationV3/Core/app_tasks.h"
#include "../../../../CM7/ApplicationV3/Core/app_services.h"
#include <stddef.h>

#define ACCEPTANCE_STARTUP_MS 1000U
#define ACCEPTANCE_CONTROL_POLL_MS 100U

//原产品私有 Control 栈可能随合并段保留；验收使用独立同容量静态栈，实际占用以 MAP 为准。
static StackType_t s_udp_acceptance_control_stack[768U] __attribute__((aligned(8)));

static SysResult_t Acceptance_StartupDeadline(const TickType_t *started)
{
    if ((TickType_t)(xTaskGetTickCount() - *started) < pdMS_TO_TICKS(ACCEPTANCE_STARTUP_MS))
        return SYS_OK;
    return AppV3_ExpireInitialization();
}

static SysResult_t Acceptance_StartupReadable(AppV3Queue_t queue, void *context)
{
    SysResult_t result;
    (void)queue;
    result = Acceptance_StartupDeadline(context);
    return result == SYS_OK ? AppV3_DrainInitialization() : result;
}

static void Acceptance_StartupFault(SysResult_t result)
{
    UdpAcceptance_Abort(result);
}

SysResult_t UdpAcceptance_ControlBootPrepare(UdpAcceptanceBoot_t *boot)
{
    SysResult_t result;
    if (boot == NULL)
        return SYS_ERR_INVALID_ARG;
    if (!App_MessagesIsOwner(RUNTIME_TARGET_CONTROL))
        return SYS_ERR_INVALID_STATE;
    if (boot->prepared || boot->loop.initialized)
        return SYS_ERR_ALREADY_EXISTS;
    boot->started = xTaskGetTickCount();
    result = AppV3EventLoop_Init(&boot->loop, RUNTIME_TARGET_CONTROL);
    if (result == SYS_OK)
        result = AppV3_GetStartupQueue(&boot->startup_queue);
    if (result == SYS_OK)
        result = AppV3EventLoop_Subscribe(&boot->loop, boot->startup_queue,
            Acceptance_StartupReadable, &boot->started);
    if (result == SYS_OK)
        result = App_TasksReleaseBoot();
    if (result == SYS_OK)
        boot->prepared = true;
    else
        Acceptance_StartupFault(result);
    return result;
}

SysResult_t UdpAcceptance_ControlStep(UdpAcceptanceBoot_t *boot)
{
    uint32_t consumed = 0U, events;
    SysResult_t result;
    if (boot == NULL || !boot->prepared || !App_MessagesIsOwner(RUNTIME_TARGET_CONTROL))
        return SYS_ERR_INVALID_STATE;
    if (AppV3_BusinessReady())
    {
        if (!boot->controller_attempted)
        {
            boot->controller_attempted = true;
            result = UdpAcceptance_Init();
            boot->controller_initialized = result == SYS_OK;
            if (result != SYS_OK)
                Acceptance_StartupFault(result);
        }
        //每轮先消费真实终结，订阅失败也继续释放公共结果队列背压。
        result = AppV3Business_Drain(&consumed);
        if (result != SYS_OK)
            Acceptance_StartupFault(result);
        if (boot->controller_initialized)
            UdpAcceptance_Poll();
    }
    if (consumed >= 4U)
        vTaskDelay(1U);
    result = AppV3EventLoop_Step(&boot->loop,
        consumed != 0U ? 0U : ACCEPTANCE_CONTROL_POLL_MS, &events);
    if (result == SYS_OK || result == SYS_ERR_TIMEOUT)
        return Acceptance_StartupDeadline(&boot->started);
    Acceptance_StartupFault(result);
    vTaskDelay(1U);
    //等待错误不停止服务任务，后续轮次仍须消费结果并推进清理。
    return SYS_OK;
}

static void Acceptance_ControlRun(void *argument)
{
    UdpAcceptanceBoot_t boot = {.prepared = false};
    SysResult_t result;
    (void)argument;
    result = UdpAcceptance_ControlBootPrepare(&boot);
    configASSERT(result == SYS_OK);
    while (result != SYS_OK)
        vTaskDelay(portMAX_DELAY);
    for (;;)
    {
        result = UdpAcceptance_ControlStep(&boot);
        //启动聚合失败沿用原 Control 停驻语义，不伪造服务完成。
        configASSERT(result == SYS_OK);
    }
}

SysResult_t ControlTask_Create(void)
{
    static const AppV3ThreadSpec_t control =
    {
        RUNTIME_TARGET_CONTROL, "Control", Acceptance_ControlRun, s_udp_acceptance_control_stack,
        sizeof(s_udp_acceptance_control_stack) / sizeof(s_udp_acceptance_control_stack[0]), 2U, 0U
    };
    return AppV3_CreateThread(&control);
}
