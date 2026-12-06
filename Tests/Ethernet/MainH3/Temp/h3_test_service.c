#include "h3_test_service.h"
#include "app_messages.h"
#include "service_mailbox.h"

typedef char H3MailboxCommandSizeCheck[(sizeof(AppV3ServiceCommand_t) == 16U) ? 1 : -1];

//邮箱和测试标记仅由测试任务拥有，Control只通过真实终结观察。
static AppV3ServiceMailbox_t s_mailbox;
static AppV3Queue_t s_endpoint;
volatile H3TestServiceStatus_t g_h3_test_service;

static void H3Test_RecordFault(SysResult_t result)
{
    if (result < SYS_OK && g_h3_test_service.first_fault == SYS_OK)
        g_h3_test_service.first_fault = result;
}

//这些操作只改变测试记账，不操作网络、相机或其他外设。
static SysResult_t H3Test_Apply(const AppV3ServiceCommand_t *command)
{
    uint32_t run_id = command->argument;

    if (run_id == 0U)
        return SYS_ERR_INVALID_ARG;
    if (command->operation == H3_TEST_ARM)
    {
        //运行中的测试轮次不能被另一轮悄然覆盖。
        if ((g_h3_test_service.marker == H3_TEST_ARMED ||
             g_h3_test_service.marker == H3_TEST_RUNNING) &&
            g_h3_test_service.run_id != run_id)
            return SYS_ERR_INVALID_STATE;
        g_h3_test_service.run_id = run_id;
        g_h3_test_service.marker = H3_TEST_ARMED;
        return SYS_OK;
    }
    if (g_h3_test_service.run_id != run_id)
        return SYS_ERR_INVALID_STATE;
    switch (command->operation)
    {
        case H3_TEST_MARK_RUNNING:
            if (g_h3_test_service.marker != H3_TEST_ARMED)
                return SYS_ERR_INVALID_STATE;
            g_h3_test_service.marker = H3_TEST_RUNNING;
            return SYS_OK;
        case H3_TEST_MARK_STOPPED:
            if (g_h3_test_service.marker != H3_TEST_ARMED)
                return SYS_ERR_INVALID_STATE;
            g_h3_test_service.marker = H3_TEST_STOPPED;
            return SYS_OK;
        case H3_TEST_MARK_FAILED:
            if (g_h3_test_service.marker != H3_TEST_ARMED)
                return SYS_ERR_INVALID_STATE;
            g_h3_test_service.marker = H3_TEST_FAILED;
            return SYS_OK;
        default:
            return SYS_ERR_NOT_SUPPORTED;
    }
}

static SysResult_t H3Test_Readable(AppV3Queue_t queue, void *context)
{
    AppV3ServiceCommand_t command = {0};
    SysResult_t result;
    (void)queue;
    (void)context;

    result = AppV3Mailbox_Receive(&s_mailbox, &command);
    if (result == SYS_ERR_BUSY)
        return SYS_OK;
    if (command.command_id == 0U)
        return result;
    ++g_h3_test_service.commands;
    g_h3_test_service.last_command_id = command.command_id;
    if (result == SYS_OK && command.requester != RUNTIME_TARGET_CONTROL)
        result = SYS_ERR_INVALID_STATE;
    if (result == SYS_OK)
        result = H3Test_Apply(&command);
    g_h3_test_service.last_result = result;
    H3Test_RecordFault(result);

    //真实普通终结只确认测试记账；不能生成硬件报告或代替网络ACK。
    //参数回显本条请求的run_id，即使拒绝也能按原身份关联。
    return AppV3Mailbox_Complete(&s_mailbox, &command, result, false, command.argument);
}

SysResult_t H3Test_Init(const AppV3Context_t *context)
{
    SysResult_t result;

    if (context == NULL)
        return SYS_ERR_INVALID_ARG;
    if (!App_MessagesIsOwner(RUNTIME_TARGET_H3_TEST))
        return SYS_ERR_INVALID_STATE;
    result = AppV3Mailbox_Init(&s_mailbox, RUNTIME_TARGET_H3_TEST, H3Test_Readable, &s_endpoint);
    H3Test_RecordFault(result);
    return result;
}

void H3Test_Discard(void)
{
    if (s_mailbox.queue.generation != 0U)
        AppV3Mailbox_Discard(&s_mailbox, &s_endpoint);
}

uint32_t H3Test_Advance(void)
{
    ++g_h3_test_service.heartbeat;
    return 100U;
}

void H3Test_Run(void *argument)
{
    AppV3_ServiceRun(argument, &s_mailbox, H3Test_Advance);
}

SysResult_t H3TestService_Request(uint32_t command_id, H3TestOperation_t operation, uint32_t run_id)
{
    if (!App_MessagesIsOwner(RUNTIME_TARGET_CONTROL))
        return SYS_ERR_INVALID_STATE;
    if (command_id == 0U || run_id == 0U || operation < H3_TEST_ARM || operation > H3_TEST_MARK_FAILED)
        return SYS_ERR_INVALID_ARG;
    return AppV3Mailbox_Request(RUNTIME_TARGET_H3_TEST, &s_endpoint, command_id,
        (uint32_t)operation, run_id);
}
