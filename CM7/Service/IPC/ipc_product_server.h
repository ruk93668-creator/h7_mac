#ifndef CM7_IPC_PRODUCT_SERVER_H
#define CM7_IPC_PRODUCT_SERVER_H

#include "ipc_product.h"
#include <stdbool.h>

//业务端口由Control提供，IPC层不接管任何Service生命周期。
typedef struct
{
    SysResult_t (*begin)(const IpcProductCommand_t *command, bool *pending); //同步拒绝或提交真实事务。
    SysResult_t (*poll)(bool *pending); //无终结时设置pending，首错原样返回。
    void (*snapshot)(IpcProductSnapshot_t *snapshot); //复制Control及各服务已发布的完整状态。
    bool (*is_owner)(void); //确认当前执行者是原Control任务。
} IpcProductServerPort_t;

//在原HSEM放行之前由CM7完成产品区冷启动。
SysResult_t IPC_ProductServer_EarlyInit(void);

//仅由Control在原业务循环推进，端口第一次校验后保持绑定。
SysResult_t IPC_ProductServer_Poll(const IpcProductServerPort_t *business, uint32_t now_ms, bool peer_online);

#endif
