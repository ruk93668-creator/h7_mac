#ifndef H7MAC_PRODUCT_SYSTEM_VIEW_H
#define H7MAC_PRODUCT_SYSTEM_VIEW_H

#include "ipc_product.h"
#include "oled_ui_status.h"

//只把已验证的产品快照转换成原System渲染模型，不读取设备或共享内存。
//server_generation和received_ms分别来自正式IPC接收元数据及CM4本地时钟。
SysResult_t ProductSystemView_Build(const IpcProductSnapshot_t *source,
    uint32_t server_generation, uint32_t received_ms, OledUiSystemStatus_t *status);

#endif
