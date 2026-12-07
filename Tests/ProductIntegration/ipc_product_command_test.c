#include "ipc_product.h"
#include <stdio.h>

//同时覆盖有效公开动作、跨目标拒绝和未提交字段污染。
static int Check(const IpcProductCommand_t *command, SysResult_t expected, const char *case_name);

//主机验证运行实际公共校验函数，不接触共享区或硬件。
int main(void)
{
    IpcProductCommand_t command = {1U, 1U, 1U, IPC_PRODUCT_CAMERA, IPC_PRODUCT_QUERY, 0U, {0U}};
    int failures = 0;

    failures += Check(&command, SYS_OK, "camera query");
    command.operation = IPC_PRODUCT_SET_ENABLED;
    command.argument_words = 1U;
    command.arguments[0] = 1U;
    failures += Check(&command, SYS_OK, "enable camera");
    command.arguments[0] = 2U;
    failures += Check(&command, SYS_ERR_INVALID_ARG, "invalid enable state");
    command.arguments[0] = 0U;
    failures += Check(&command, SYS_OK, "disable camera");
    command.target = IPC_PRODUCT_SYSTEM;
    failures += Check(&command, SYS_ERR_NOT_SUPPORTED, "system command cannot enable service");
    command.target = IPC_PRODUCT_NETWORK;
    command.arguments[4] = 1U;
    failures += Check(&command, SYS_ERR_PROTOCOL, "extra parameter after length");
    command.operation = IPC_PRODUCT_SET_PROFILE;
    command.argument_words = 5U;
    failures += Check(&command, SYS_OK, "network profile envelope");
    command.target = IPC_PRODUCT_STORAGE;
    failures += Check(&command, SYS_ERR_INVALID_ARG, "network envelope cannot become storage profile");
    command.argument_words = 4U;
    command.arguments[4] = 0U;
    failures += Check(&command, SYS_OK, "storage profile envelope");
    command.operation = 255U;
    failures += Check(&command, SYS_ERR_PROTOCOL, "unknown operation");
    command.operation = IPC_PRODUCT_QUERY;
    command.argument_words = 0U;
    command.client_session = 0U;
    failures += Check(&command, SYS_ERR_INVALID_ARG, "missing session");
    failures += Check(NULL, SYS_ERR_INVALID_ARG, "missing command");
    return failures != 0;
}

//报告首个不匹配的具体用例和错误码。
static int Check(const IpcProductCommand_t *command, SysResult_t expected, const char *case_name)
{
    SysResult_t result = IPC_Product_ValidateCommand(command);

    printf("%s %s (%ld)\n", result == expected ? "PASS" : "FAIL", case_name, (long)result);
    return result != expected;
}
