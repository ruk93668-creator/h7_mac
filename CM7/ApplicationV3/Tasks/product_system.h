#ifndef H7MAC_PRODUCT_SYSTEM_H
#define H7MAC_PRODUCT_SYSTEM_H

#include "ipc_product.h"

//任务栈只按秒采样，不随OLED刷新重复扫描。
#define PRODUCT_SYSTEM_SAMPLE_MS 1000U

//仅Control调用；now_ms来自现有本地毫秒时钟，未到期返回BUSY且不改输出。
//栈证据不全时task_count为零；uptime和IPC结果仍按真实采样发布。
SysResult_t ProductSystem_Sample(uint32_t now_ms, IpcProductSystemStatus_t *status);

#endif
