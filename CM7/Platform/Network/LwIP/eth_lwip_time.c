#include "platform_time.h"
#include "lwip/sys.h"

//lwIP定时器使用与CM7业务相同的毫秒时基
u32_t sys_now(void)
{
    //沿用平台毫秒计数及其自然回绕，不另建RTOS或网络专用时钟
    return Platform_TimeGetMs();
}
