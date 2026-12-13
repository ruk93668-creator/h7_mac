#include "ipc_product_server.h"
#include "ipc_platform.h"
#include "ipc_product_transport.h"
#include <stddef.h>
#include <string.h>

//与原IPC观察周期相同，不增加新任务或高频消息。
#define PRODUCT_STATUS_PERIOD_MS 100U

//冷启动后由Control独占，最近的请求及响应版本均在本核维护。
static struct
{
    const IpcProductServerPort_t *business; //唯一Control端口，首次绑定后不可换写者。
    IpcProductServerFrame_t frame; //待发布的一致状态。
    IpcProductSnapshot_t observed; //上一次成功发布的状态，用于计算变化目标。
    IpcProductCommand_t current; //当前会话最近一次真正受理的请求。
    uint32_t last_publish_ms; //本核最近成功发布的时刻。
    bool pending; //监督器仍持有本次业务事务。
    bool dirty; //会话或响应变化需要立即发布。
} s_server;

//检查会话身份和请求次序，重复帧沿用原有响应。
static void IpcProductServer_Receive(const IpcProductCommand_t *command);

//记录匹配请求的状态，直至实际终结完成。
static void IpcProductServer_SetResult(bool pending, SysResult_t result);

//提交新修订，保证响应与同一份业务状态一起发布。
static SysResult_t IpcProductServer_Publish(const IpcCorePort_t *port, uint32_t now_ms);

//对比两次完整快照，只为发生变化的业务目标产生事件位。
static uint32_t IpcProductServer_ChangedTargets(const IpcProductSnapshot_t *current,
    const IpcProductSnapshot_t *previous);

//启动时CM4还未取得产品区写权限，此后普通事务不重建共享区。
SysResult_t IPC_ProductServer_EarlyInit(void)
{
    SysResult_t result;

    //冷启动只分配一次代次，重复初始化会使 CM4 已登记的会话失效。
    if (s_server.frame.generation != 0U)
        return SYS_ERR_ALREADY_EXISTS;
    result = IPC_ProductTransport_ColdStart(IPC_Platform_GetPort(), &s_server.frame.generation);
    if (result == SYS_OK)
        s_server.dirty = true;
    return result;
}

//命令终结事实只来自Control端口，等待期间保留唯一在途身份。
static void IpcProductServer_SetResult(bool pending, SysResult_t result)
{
    IpcProductResponse_t *response = &s_server.frame.response;

    //从实际受理的请求复制身份，使 CM4 能将响应与菜单操作对应。
    response->server_generation = s_server.current.server_generation;
    response->client_session = s_server.current.client_session;
    response->request_id = s_server.current.request_id;
    response->target = s_server.current.target;
    response->operation = s_server.current.operation;
    //在途响应报告 BUSY，完成后才发布业务层给出的结果。
    response->phase = pending ? IPC_PRODUCT_RESPONSE_PENDING : IPC_PRODUCT_RESPONSE_COMPLETE;
    response->result = pending ? SYS_ERR_BUSY : result;
    s_server.pending = pending;
    s_server.dirty = true;
}

//上一会话的在途操作保持原生命周期，收尾后才承认新的会话登记。
static void IpcProductServer_Receive(const IpcProductCommand_t *command)
{
    bool pending = false;
    SysResult_t result;

    //拒绝上次启动的命令和缺少会话身份的帧。
    if (command->server_generation != s_server.frame.generation || command->client_session == 0U)
        return;
    if (command->request_id == 0U)
    {
        //零请求号是登记帧，须等旧事务收尾后才能承认新的会话。
        if (!s_server.pending && command->client_session > s_server.frame.client_session)
        {
            s_server.frame.client_session = command->client_session;
            memset(&s_server.current, 0, sizeof(s_server.current));
            memset(&s_server.frame.response, 0, sizeof(s_server.frame.response));
            s_server.dirty = true;
        }
        return;
    }

    //只执行当前会话的下一条请求，同号重复和冲突均不执行第二次。
    if (command->client_session != s_server.frame.client_session || s_server.pending ||
        s_server.current.request_id == UINT32_MAX || command->request_id != s_server.current.request_id + 1U)
        return;

    //先记录请求身份；协议校验或业务受理失败时也能返回匹配的终态。
    s_server.current = *command;
    result = IPC_Product_ValidateCommand(command);
    if (result == SYS_OK)
        result = s_server.business->begin(command, &pending);
    IpcProductServer_SetResult(result == SYS_OK && pending, result);
}

//状态值均为定宽字段；计算变化时排除修订号及事件位本身。
static uint32_t IpcProductServer_ChangedTargets(const IpcProductSnapshot_t *current,
    const IpcProductSnapshot_t *previous)
{
    uint32_t changed = 0U;

    //逐个比较业务目标，将变化映射到该目标对应的通知位。
    if (memcmp(&current->camera, &previous->camera, sizeof(current->camera)) != 0)
        changed |= 1UL << (IPC_PRODUCT_CAMERA - 1U);
    if (memcmp(&current->usb, &previous->usb, sizeof(current->usb)) != 0)
        changed |= 1UL << (IPC_PRODUCT_USB - 1U);
    if (memcmp(&current->storage, &previous->storage, sizeof(current->storage)) != 0)
        changed |= 1UL << (IPC_PRODUCT_STORAGE - 1U);
    if (memcmp(&current->network, &previous->network, sizeof(current->network)) != 0)
        changed |= 1UL << (IPC_PRODUCT_NETWORK - 1U);
    if (memcmp(&current->system, &previous->system, sizeof(current->system)) != 0)
        changed |= 1UL << (IPC_PRODUCT_SYSTEM - 1U);
    if (memcmp(&current->config, &previous->config, sizeof(current->config)) != 0)
        changed |= 1UL << (IPC_PRODUCT_CONFIG - 1U);
    return changed;
}

//采样与发布分开，拷贝失败时保留dirty，稍后可重发状态但不重发命令。
static SysResult_t IpcProductServer_Publish(const IpcCorePort_t *port, uint32_t now_ms)
{
    IpcProductSnapshot_t *snapshot = &s_server.frame.snapshot;
    uint32_t revision = s_server.observed.revision;
    SysResult_t result;

    //修订号必须单调递增，耗尽时保留上一份已发布状态。
    if (revision == UINT32_MAX)
        return SYS_ERR_NO_RESOURCE;
    //重新采样业务状态，以最近一次成功发布的快照为基准计算变化。
    memset(snapshot, 0, sizeof(*snapshot));
    s_server.business->snapshot(snapshot);
    snapshot->revision = revision + 1U;
    snapshot->changed_targets = IpcProductServer_ChangedTargets(snapshot, &s_server.observed);
    //让响应指向同一帧中的状态修订，客户端可同时核对结果和状态。
    if (s_server.dirty && s_server.frame.response.request_id != 0U)
        s_server.frame.response.status_revision = snapshot->revision;

    //只有共享帧提交成功后才更新比较基准和发布时间。
    result = IPC_ProductTransport_WriteServer(port, &s_server.frame);
    if (result == SYS_OK)
    {
        s_server.observed = *snapshot;
        s_server.last_publish_ms = now_ms;
        s_server.dirty = false;
    }
    return result;
}

//仅Control接收业务请求，失联期间仍让已经受理的服务操作自然收尾。
SysResult_t IPC_ProductServer_Poll(const IpcProductServerPort_t *business, uint32_t now_ms, bool peer_online)
{
    const IpcCorePort_t *port = IPC_Platform_GetPort();
    IpcProductClientFrame_t incoming;
    SysResult_t result;
    bool pending = true;

    //检查 Control 端口的必需回调，运行期间只接受同一个所有者端口。
    if (business == NULL || business->is_owner == NULL || business->begin == NULL ||
        business->poll == NULL || business->snapshot == NULL)
        return SYS_ERR_INVALID_ARG;
    if (s_server.frame.generation == 0U || !business->is_owner() ||
        (s_server.business != NULL && s_server.business != business))
        return SYS_ERR_INVALID_STATE;
    s_server.business = business;

    //即使对端掉线也推进已受理事务，直到业务层报告操作结束。
    if (s_server.pending)
    {
        result = business->poll(&pending);
        if (!pending)
            IpcProductServer_SetResult(false, result);
    }
    //仅在线时读取 CM4 新命令，重复帧由会话号和请求号过滤。
    if (peer_online && IPC_ProductTransport_ReadClient(port, &incoming) == SYS_OK)
        IpcProductServer_Receive(&incoming.command);

    //会话或响应有变化时立即发布；其余时间按固定周期刷新快照。
    if (s_server.dirty || now_ms - s_server.last_publish_ms >= PRODUCT_STATUS_PERIOD_MS)
        return IpcProductServer_Publish(port, now_ms);
    return SYS_OK;
}
