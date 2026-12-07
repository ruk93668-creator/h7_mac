#include "ipc_product_transport.h"
#include "ipc_config.h"
#include <stddef.h>

//独立于旧IPC V3的产品输运标识。
#define IPC_PRODUCT_MAGIC 0x48504331UL

//静态保证新区域在原无缓存窗口内，并且不会覆盖原IPC状态块。
typedef char IpcProductSharedRangeCheck[(IPC_PRODUCT_SHARED_OFFSET >= IPC_LAYOUT_BYTES &&
    IPC_PRODUCT_SHARED_OFFSET + IPC_PRODUCT_SHARED_BYTES <= IPC_SHARED_WINDOW_BYTES &&
    sizeof(IpcProductShared_t) <= IPC_PRODUCT_SHARED_BYTES) ? 1 : -1];

//两核链接到同一UNINIT区域，启动和运行各遵守唯一写者约束。
volatile IpcProductShared_t g_ipc_product __attribute__((section(".ipc_product"), aligned(32), used));

//校验普通线程和本地缓冲区，拒绝通过读写接口覆盖任一共享区域。
static SysResult_t IpcProduct_CheckPort(const IpcCorePort_t *port, const void *data, size_t length);

//将跨核发布标记为未提交，序号耗尽时拒绝继续发送。
static SysResult_t IpcProduct_BeginWrite(volatile uint32_t *sequence, const IpcCorePort_t *port,
    uint32_t *committed);

//先检查共享区范围，再允许普通线程执行有限长度的快照操作。
static SysResult_t IpcProduct_CheckPort(const IpcCorePort_t *port, const void *data, size_t length)
{
    uintptr_t address = (uintptr_t)data;
    uintptr_t shared = (uintptr_t)&g_ipc_product;

    if (port == NULL || port->barrier == NULL || port->is_thread == NULL || data == NULL ||
        (address & 3U) != 0U || address > UINTPTR_MAX - length)
        return SYS_ERR_INVALID_ARG;
    if ((address < IPC_SHARED_BASE + IPC_SHARED_WINDOW_BYTES && address + length > IPC_SHARED_BASE) ||
        (address < shared + sizeof(g_ipc_product) && address + length > shared))
        return SYS_ERR_INVALID_ARG;
    return port->is_thread() ? SYS_OK : SYS_ERR_INVALID_STATE;
}

//奇数标记必须先可见；读者遇到写入中途的内容立即让出执行权。
static SysResult_t IpcProduct_BeginWrite(volatile uint32_t *sequence, const IpcCorePort_t *port,
    uint32_t *committed)
{
    uint32_t previous = *sequence;

    if (previous >= UINT32_MAX - 2U)
        return SYS_ERR_NO_RESOURCE;
    *committed = (previous & ~1UL) + 2U;
    *sequence = *committed - 1U;
    port->barrier();
    return SYS_OK;
}

#if defined(CORE_CM7)
//M4仍处于启动等待时才能清空上一代的未完成请求。
SysResult_t IPC_ProductTransport_ColdStart(const IpcCorePort_t *port, uint32_t *generation)
{
    IpcProductServerFrame_t initial = {0};
    IpcProductClientFrame_t empty = {0};
    SysResult_t result = IpcProduct_CheckPort(port, generation, sizeof(*generation));

    if (result != SYS_OK)
        return result;

    initial.generation = 1U;
    if (g_ipc_product.server.frame.magic == IPC_PRODUCT_MAGIC &&
        g_ipc_product.server.frame.version == IPC_PRODUCT_VERSION)
    {
        if (g_ipc_product.server.frame.generation == UINT32_MAX)
            return SYS_ERR_NO_RESOURCE;
        initial.generation = g_ipc_product.server.frame.generation + 1U;
    }

    //监听方必须先看到服务不可用，旧请求才可按冷启动独占边界清空。
    g_ipc_product.server.sequence = 0U;
    g_ipc_product.client.sequence = 0U;
    port->barrier();
    //保留代次的格式身份；序号仍为零，直到Control首次提交完整状态。
    initial.magic = IPC_PRODUCT_MAGIC;
    initial.version = IPC_PRODUCT_VERSION;
    g_ipc_product.client.frame = empty;
    g_ipc_product.server.frame = initial;
    port->barrier();
    *generation = initial.generation;
    return SYS_OK;
}

//跨核读取采用提交前后序号双检，拒绝撕裂副本和保留命令。
SysResult_t IPC_ProductTransport_ReadClient(const IpcCorePort_t *port, IpcProductClientFrame_t *frame)
{
    IpcProductClientFrame_t copy;
    uint32_t sequence;
    SysResult_t result = IpcProduct_CheckPort(port, frame, sizeof(*frame));

    if (result != SYS_OK)
        return result;
    sequence = g_ipc_product.client.sequence;
    if (sequence == 0U)
        return SYS_ERR_NOT_FOUND;
    if ((sequence & 1U) != 0U)
        return SYS_ERR_BUSY;

    port->barrier();
    copy = g_ipc_product.client.frame;
    port->barrier();
    if (g_ipc_product.client.sequence != sequence)
        return SYS_ERR_BUSY;
    *frame = copy;
    return SYS_OK;
}

//发布服务实际状态，未发布或已失效的代次不能借普通更新复活。
SysResult_t IPC_ProductTransport_WriteServer(const IpcCorePort_t *port, const IpcProductServerFrame_t *frame)
{
    IpcProductServerFrame_t copy;
    uint32_t sequence;
    SysResult_t result = IpcProduct_CheckPort(port, frame, sizeof(*frame));

    if (result != SYS_OK)
        return result;
    if (frame->generation == 0U || frame->generation != g_ipc_product.server.frame.generation)
        return SYS_ERR_INVALID_STATE;
    copy = *frame;
    copy.magic = IPC_PRODUCT_MAGIC;
    copy.version = IPC_PRODUCT_VERSION;

    result = IpcProduct_BeginWrite(&g_ipc_product.server.sequence, port, &sequence);
    if (result != SYS_OK)
        return result;
    g_ipc_product.server.frame = copy;
    port->barrier();
    g_ipc_product.server.sequence = sequence;
    return SYS_OK;
}
#elif defined(CORE_CM4)
//只有完整且版本匹配的M7发布才作为调用者的新状态。
SysResult_t IPC_ProductTransport_ReadServer(const IpcCorePort_t *port, IpcProductServerFrame_t *frame)
{
    IpcProductServerFrame_t copy;
    uint32_t sequence;
    SysResult_t result = IpcProduct_CheckPort(port, frame, sizeof(*frame));

    if (result != SYS_OK)
        return result;
    sequence = g_ipc_product.server.sequence;
    if (sequence == 0U)
        return SYS_ERR_NOT_FOUND;
    if ((sequence & 1U) != 0U)
        return SYS_ERR_BUSY;

    port->barrier();
    copy = g_ipc_product.server.frame;
    port->barrier();
    if (g_ipc_product.server.sequence != sequence)
        return SYS_ERR_BUSY;
    if (copy.magic != IPC_PRODUCT_MAGIC || copy.version != IPC_PRODUCT_VERSION || copy.generation == 0U)
        return SYS_ERR_PROTOCOL;
    *frame = copy;
    return SYS_OK;
}

//CM4重启时沿用单写槽的会话水位，防止重复请求号被当作新操作。
SysResult_t IPC_ProductTransport_NextSession(const IpcCorePort_t *port, uint32_t *session)
{
    uint32_t previous;
    SysResult_t result = IpcProduct_CheckPort(port, session, sizeof(*session));

    if (result != SYS_OK)
        return result;
    previous = g_ipc_product.client.frame.command.client_session;
    if (previous == UINT32_MAX)
        return SYS_ERR_NO_RESOURCE;
    *session = previous + 1U;
    return SYS_OK;
}

//状态失去新鲜度后的重新登记只提交身份；业务命令必须通过封套校验。
SysResult_t IPC_ProductTransport_WriteClient(const IpcCorePort_t *port, const IpcProductClientFrame_t *frame)
{
    uint32_t sequence;
    uint32_t index;
    SysResult_t result = IpcProduct_CheckPort(port, frame, sizeof(*frame));

    if (result != SYS_OK)
        return result;
    if (frame->command.server_generation == 0U || frame->command.client_session == 0U)
        return SYS_ERR_INVALID_ARG;
    if (frame->command.request_id != 0U)
    {
        result = IPC_Product_ValidateCommand(&frame->command);
        if (result != SYS_OK)
            return result;
    }
    else
    {
        //会话登记没有任何业务意图，避免零请求号掩盖残留的控制参数。
        if (frame->command.target != 0U || frame->command.operation != 0U || frame->command.argument_words != 0U)
            return SYS_ERR_PROTOCOL;
        for (index = 0U; index < IPC_PRODUCT_ARGUMENT_WORDS; ++index)
        {
            if (frame->command.arguments[index] != 0U)
                return SYS_ERR_PROTOCOL;
        }
    }

    result = IpcProduct_BeginWrite(&g_ipc_product.client.sequence, port, &sequence);
    if (result != SYS_OK)
        return result;
    g_ipc_product.client.frame = *frame;
    port->barrier();
    g_ipc_product.client.sequence = sequence;
    return SYS_OK;
}
#else
#error IPC_product_transport_requires_a_core_role
#endif
