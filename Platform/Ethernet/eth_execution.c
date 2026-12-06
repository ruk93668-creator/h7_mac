#include "eth_execution.h"
#include <stddef.h>
//由绑定者提供任务身份检查，平台不保存RTOS句柄。
static EthExecutionCheck_t s_check;
static void *s_context;
//只允许合法拥有者绑定一次，回调与上下文由绑定者常驻持有。
int eth_execution_bind(EthExecutionCheck_t check, void *context)
{
    if (check == NULL || s_check != NULL || !check(context))
        return 0;
    s_context = context;
    s_check = check;
    return 1;
}
//正式服务未绑定时拒绝调用，独立单循环保留未绑定入口。
int eth_execution_allowed(void)
{
#if defined(ETH_NETWORK_SERVICE)
    return s_check != NULL && s_check(s_context);
#else
    return s_check == NULL || s_check(s_context);
#endif
}

#ifdef ETH_NETWORK_SERVICE
#include "arch/cc.h"
//检查失败进入平台断言处理，不在此切换拥有者或执行协议操作
void eth_execution_assert(void)
{
    if (!eth_execution_allowed())
        eth_lwip_assert("foreign lwIP execution context", __FILE__, __LINE__);
}
#endif
