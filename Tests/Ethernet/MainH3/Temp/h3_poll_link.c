#include "h3_control_bridge.h"

//只在验收链接中替换可见的Poll引用；原ControlTask入口和BOOT代码保留。
void $Sub$$AppV3Supervisor_Poll(void)
{
    H3Control_Poll();
}
