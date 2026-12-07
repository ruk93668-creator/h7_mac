#ifndef CM4_IPC_PRODUCT_CLIENT_H
#define CM4_IPC_PRODUCT_CLIENT_H

#include "ipc_product.h"
#include <stdbool.h>

//由原100ms IPC执行者推进通信，不在OLED回调访问共享内存。
void IPC_ProductClient_Poll(uint32_t now_ms, bool peer_online);

//提交单一显式意图，身份由客户端分配，已有待处理请求时返回BUSY。
SysResult_t IPC_ProductClient_Request(const IpcProductCommand_t *intent, uint32_t now_ms);

//复制本地完整状态，连接丢失或快照过期时拒绝输出旧业务事实。
SysResult_t IPC_ProductClient_Read(IpcProductSnapshot_t *snapshot, uint32_t now_ms);

//复制最近一次带身份的终结，并返回是否有待处理的命令。
SysResult_t IPC_ProductClient_ReadResponse(IpcProductResponse_t *response, bool *pending);

#endif
