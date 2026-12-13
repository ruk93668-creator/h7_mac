#include "ipc_product.h"
#include <stddef.h>

//参数宽度由目标明确给定，其他服务不接受配置载荷。
static uint32_t IpcProduct_ProfileWords(uint32_t target);

//校验预期动作的参数数目，未使用参数仍须保持为零。
static SysResult_t IpcProduct_ValidateArguments(const IpcProductCommand_t *command);

//先拒绝无效身份和协议动作，禁止异常请求进入业务队列。
SysResult_t IPC_Product_ValidateCommand(const IpcProductCommand_t *command)
{
    //先校验请求身份、目标范围和参数区长度，后续才能按操作解释参数。
    if (command == NULL || command->server_generation == 0U || command->client_session == 0U ||
        command->request_id == 0U || command->target < IPC_PRODUCT_CAMERA ||
        command->target > IPC_PRODUCT_CONFIG || command->argument_words > IPC_PRODUCT_ARGUMENT_WORDS)
        return SYS_ERR_INVALID_ARG;

    //相同目标可以接受多种操作，具体参数个数由该操作决定。
    return IpcProduct_ValidateArguments(command);
}

//配置动作按产品能力分组，参数均按值传递。
static uint32_t IpcProduct_ProfileWords(uint32_t target)
{
    //Camera 和 Storage 的配置各占四个字，Network 使用整个参数区。
    if (target == IPC_PRODUCT_CAMERA || target == IPC_PRODUCT_STORAGE)
        return 4U;
    if (target == IPC_PRODUCT_NETWORK)
        return IPC_PRODUCT_ARGUMENT_WORDS;
    return 0U;
}

//验证长度和通用标量，服务所有者另外检查资源状态和实际模式。
static SysResult_t IpcProduct_ValidateArguments(const IpcProductCommand_t *command)
{
    uint32_t expected = 0U;
    uint32_t index;

    //按操作确定哪些目标可以执行、需要几个参数，以及哪些标量有取值限制。
    switch (command->operation)
    {
    case IPC_PRODUCT_QUERY:
        break;
    case IPC_PRODUCT_SET_ENABLED:
        if (command->target > IPC_PRODUCT_NETWORK)
            return SYS_ERR_NOT_SUPPORTED;
        if (command->arguments[0] > 1U)
            return SYS_ERR_INVALID_ARG;
        expected = 1U;
        break;
    case IPC_PRODUCT_SET_PROFILE:
        expected = IpcProduct_ProfileWords(command->target);
        if (expected == 0U)
            return SYS_ERR_NOT_SUPPORTED;
        break;
    case IPC_PRODUCT_RECOVER:
        if (command->target > IPC_PRODUCT_NETWORK)
            return SYS_ERR_NOT_SUPPORTED;
        break;
    case IPC_PRODUCT_SET_PREFERENCE:
        if (command->target != IPC_PRODUCT_CONFIG)
            return SYS_ERR_NOT_SUPPORTED;
        if (command->arguments[0] == 0U || command->arguments[0] > IPC_PRODUCT_PREF_LAST_PAGE)
            return SYS_ERR_INVALID_ARG;
        expected = 2U;
        break;
    case IPC_PRODUCT_SAVE_CONFIG:
        if (command->target != IPC_PRODUCT_CONFIG)
            return SYS_ERR_NOT_SUPPORTED;
        //第一个字按低至高半字节携带布局、光标、曲线、字体、窗口、明暗、FPS。
        if ((command->arguments[0] & 0xF0000000U) != 0U)
            return SYS_ERR_INVALID_ARG;
        expected = 5U;
        break;
    case IPC_PRODUCT_RESTORE_DEFAULTS:
        if (command->target != IPC_PRODUCT_CONFIG)
            return SYS_ERR_NOT_SUPPORTED;
        break;
    case IPC_PRODUCT_BROWSE_FILE:
        if (command->target != IPC_PRODUCT_STORAGE)
            return SYS_ERR_NOT_SUPPORTED;
        expected = 1U;
        break;
    case IPC_PRODUCT_SET_RECORDING:
        if (command->target != IPC_PRODUCT_STORAGE)
            return SYS_ERR_NOT_SUPPORTED;
        //开始时零表示自动选号；停止不携带文件身份。
        if (command->arguments[0] > 1U || (command->arguments[0] == 0U && command->arguments[1] != 0U))
            return SYS_ERR_INVALID_ARG;
        expected = 2U;
        break;
    default:
        return SYS_ERR_PROTOCOL;
    }

    //声明长度必须与操作一致，剩余字必须为零，防止旧请求的参数混入本次命令。
    if (command->argument_words != expected)
        return SYS_ERR_INVALID_ARG;
    for (index = expected; index < IPC_PRODUCT_ARGUMENT_WORDS; ++index)
    {
        if (command->arguments[index] != 0U)
            return SYS_ERR_PROTOCOL;
    }
    return SYS_OK;
}
