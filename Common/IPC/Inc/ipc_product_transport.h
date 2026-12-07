#ifndef H7MAC_IPC_PRODUCT_TRANSPORT_H
#define H7MAC_IPC_PRODUCT_TRANSPORT_H

#include "ipc_core.h"
#include "ipc_product.h"

//产品信箱放在原IPC V3之后的独立链接区，剩余共享空间保留。
#define IPC_PRODUCT_SHARED_OFFSET 0x00000200UL

//产品信箱在SRAM4中的独立保留空间，单位为字节。
#define IPC_PRODUCT_SHARED_BYTES 0x00000A00UL

//M4每次发布都携带本会话身份；request_id为零时仅登记会话。
typedef struct
{
    IpcProductCommand_t command; //待处理命令或空的会话登记。
} IpcProductClientFrame_t;

//M7一次提交一致的会话、响应和完整状态。
typedef struct
{
    uint32_t magic; //产品输运身份，由M7发布。
    uint32_t version; //对应IPC_PRODUCT_VERSION。
    uint32_t generation; //M7当前代次，旧命令不能跨代使用。
    uint32_t client_session; //M7确认的客户端会话。
    IpcProductResponse_t response; //同一会话最近的响应，空响应的请求号为零。
    IpcProductSnapshot_t snapshot; //对应revision的完整产品状态。
} IpcProductServerFrame_t;

//M4单写的命令槽，序号奇数表示尚未提交。
typedef struct __attribute__((aligned(32)))
{
    uint32_t sequence; //提交序号，零表示无有效命令。
    IpcProductClientFrame_t frame; //命令及会话信息。
} IpcProductClientSlot_t;

//M7单写的状态槽，按缓存行和M4命令槽隔离。
typedef struct __attribute__((aligned(32)))
{
    uint32_t sequence; //提交序号，零表示服务尚未发布。
    IpcProductServerFrame_t frame; //会话证明和实际状态。
} IpcProductServerSlot_t;

//原IPC布局未改变，只有本模块和链接脚本解释产品区。
typedef struct
{
    IpcProductClientSlot_t client; //运行中归CM4唯一发布者持有。
    IpcProductServerSlot_t server; //运行中归CM7 Control持有。
} IpcProductShared_t;

//链接脚本定义产品共享区的固定物理地址。
extern volatile IpcProductShared_t g_ipc_product;

#if defined(CORE_CM7)
//仅在CM4未放行时开启一个新代次，随后M7不再修改M4命令槽。
SysResult_t IPC_ProductTransport_ColdStart(const IpcCorePort_t *port, uint32_t *generation);

//读取已提交的CM4请求，失败时保留调用者原缓冲区。
SysResult_t IPC_ProductTransport_ReadClient(const IpcCorePort_t *port, IpcProductClientFrame_t *frame);

//调用者为M7 Control，整帧发布包含真实状态与命令结果。
SysResult_t IPC_ProductTransport_WriteServer(const IpcCorePort_t *port, const IpcProductServerFrame_t *frame);
#elif defined(CORE_CM4)
//读取已提交的M7状态，失败时保留上一次本地状态。
SysResult_t IPC_ProductTransport_ReadServer(const IpcCorePort_t *port, IpcProductServerFrame_t *frame);

//从本核保留槽中取下一会话号，不使用两核绝对Tick作为身份。
SysResult_t IPC_ProductTransport_NextSession(const IpcCorePort_t *port, uint32_t *session);

//由现有CM4 IPC执行者发布上一层准备的请求或会话登记。
SysResult_t IPC_ProductTransport_WriteClient(const IpcCorePort_t *port, const IpcProductClientFrame_t *frame);
#endif

#endif
