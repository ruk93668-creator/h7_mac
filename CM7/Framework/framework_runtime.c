#include "framework_runtime.h"
#include "framework_timer.h"
#include "framework_event.h"

//执行本核协作式框架的一轮调度
void Framework_Run(void)
{
    //先分发本轮队列中的事件，让订阅者处理输入
    Framework_EventDispatch();

    //再检查最早到期的定时器，回调投递的事件留待下一轮分发
    Framework_TimerProcess();
}
