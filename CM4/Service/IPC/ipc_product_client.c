#include "ipc_product_client.h"
#include "ipc_platform.h"
#include "ipc_product_transport.h"
#include <stddef.h>
#include <string.h>

//没有新的完整快照满两秒后，OLED停止把旧值当作当前状态。
#define PRODUCT_SNAPSHOT_MAX_AGE_MS 2000U

//一般业务启停沿用Supervisor的10秒上限，另留通信与调度余量。
#define PRODUCT_COMMAND_DEADLINE_MS 12000U

//Network包含DHCP及服务就绪等待，完整执行时限更长。
#define PRODUCT_NETWORK_DEADLINE_MS 165000U

//配置保存包含整池校验，在 CM7 的 60 秒事务预算外为 IPC 调度留出余量。
#define PRODUCT_SAVE_CONFIG_DEADLINE_MS 65000U

//主循环和同一主循环内的IPC Timer访问本地对象，ISR不可进入。
static struct
{
    IpcProductClientFrame_t request; //下一帧所携带的会话登记或业务请求。
    IpcProductServerFrame_t incoming; //本次验证的完整远端帧。
    IpcProductSnapshot_t snapshot; //已确认会话的本地状态副本。
    IpcProductResponse_t response; //最近一次终结或本地失败结论。
    uint32_t generation; //服务器当前代次。
    uint32_t session; //当前登记的非零客户端会话。
    uint32_t request_id; //本会话已分配的最大请求号。
    uint32_t started_ms; //当前命令在本核受理的时刻。
    uint32_t received_ms; //最近新状态在本核接收的时刻。
    bool ready; //已收到对应会话的完整状态。
    bool pending; //业务命令仍等待真实终结。
    bool publish; //下一次IPC节拍应提交本地请求。
} s_client;

//重新登记需要新会话并保留上一笔本地错误。
static void IpcProductClient_Disconnect(SysResult_t result);

//受理实际终结前核对整个请求身份。
static void IpcProductClient_AcceptResponse(const IpcProductResponse_t *response);

//在普通线程取得本核IPC端口，不保存临时调用者指针。
static const IpcCorePort_t *IpcProductClient_Port(void);

//失联、超时或更换代次后，已经发出的请求不能自动再发一次。
static void IpcProductClient_Disconnect(SysResult_t result)
{
    const IpcProductCommand_t *command = &s_client.request.command;

    //断线时保留在途命令的身份与失败原因，菜单仍可读到本次操作的结论。
    if (s_client.pending)
    {
        s_client.response.server_generation = command->server_generation;
        s_client.response.client_session = command->client_session;
        s_client.response.request_id = command->request_id;
        s_client.response.target = command->target;
        s_client.response.operation = command->operation;
        s_client.response.phase = IPC_PRODUCT_RESPONSE_COMPLETE;
        s_client.response.result = result;
        s_client.response.status_revision = 0U;
    }

    //撤销旧会话及重发标记，下次通信从会话登记开始。
    s_client.ready = false;
    s_client.pending = false;
    s_client.publish = false;
    s_client.session = 0U;
    s_client.request_id = 0U;
}

//只有相同代次、会话、命令号及业务动作的真实响应可以终结本地等待。
static void IpcProductClient_AcceptResponse(const IpcProductResponse_t *response)
{
    const IpcProductCommand_t *command = &s_client.request.command;

    //只接受对应请求的终态，且本核已取得该响应引用的状态修订。
    if (!s_client.pending || response->phase != IPC_PRODUCT_RESPONSE_COMPLETE ||
        response->server_generation != command->server_generation || response->client_session != command->client_session ||
        response->request_id != command->request_id || response->target != command->target ||
        response->operation != command->operation || response->status_revision == 0U ||
        response->status_revision > s_client.snapshot.revision)
        return;

    //先留存完整响应，再释放唯一的待处理命令位置。
    s_client.response = *response;
    s_client.pending = false;
}

//阻止中断使用本地会话状态，数据由协作式主循环依次更新。
static const IpcCorePort_t *IpcProductClient_Port(void)
{
    const IpcCorePort_t *port = IPC_Platform_GetPort();

    //本地会话由主循环串行维护，中断不得读写这份状态。
    if (port == NULL || !port->is_thread())
        return NULL;
    return port;
}

//菜单绑定、提交和读取均以本核最近接收完整快照的时刻判断有效期。
static bool IpcProductClient_HasFreshSnapshot(uint32_t now_ms)
{
    //先确认在主循环并已完成会话登记，再用本地 Tick 差值判断快照是否过期。
    return IpcProductClient_Port() != NULL && s_client.ready &&
        now_ms - s_client.received_ms < PRODUCT_SNAPSHOT_MAX_AGE_MS;
}

//以原IPC节拍接收完整状态、推进会话登记并发送单一待处理请求。
void IPC_ProductClient_Poll(uint32_t now_ms, bool peer_online)
{
    const IpcCorePort_t *port = IpcProductClient_Port();
    IpcProductServerFrame_t *incoming = &s_client.incoming;
    SysResult_t result;
    uint32_t deadline;

    if (port == NULL)
        return;
    //对端掉线时终结本地等待，保留失败原因供菜单读取。
    if (!peer_online)
    {
        IpcProductClient_Disconnect(SYS_ERR_IO);
        return;
    }

    //网络就绪和配置保存耗时更长，按在途操作选择等待上限。
    deadline = s_client.request.command.target == IPC_PRODUCT_NETWORK ?
        PRODUCT_NETWORK_DEADLINE_MS : PRODUCT_COMMAND_DEADLINE_MS;
    if (s_client.request.command.operation == IPC_PRODUCT_SAVE_CONFIG)
        deadline = PRODUCT_SAVE_CONFIG_DEADLINE_MS;
    if (s_client.pending && now_ms - s_client.started_ms >= deadline)
        IpcProductClient_Disconnect(SYS_ERR_TIMEOUT);
    //配置保存期间允许快照暂停刷新，命令本身仍受上面的超时约束。
    if (s_client.ready && !(s_client.pending && s_client.request.command.operation == IPC_PRODUCT_SAVE_CONFIG) &&
        now_ms - s_client.received_ms >= PRODUCT_SNAPSHOT_MAX_AGE_MS)
        IpcProductClient_Disconnect(SYS_ERR_TIMEOUT);

    //读到完整的服务帧后核对代次；CM7 重启会使旧会话立即失效。
    result = IPC_ProductTransport_ReadServer(port, incoming);
    if (result != SYS_OK)
        return;
    if (incoming->generation != s_client.generation)
    {
        IpcProductClient_Disconnect(SYS_ERR_IO);
        s_client.generation = incoming->generation;
    }

    //先登记本核新会话；带命令的帧只能在服务器确认后产生。
    if (s_client.session == 0U)
    {
        result = IPC_ProductTransport_NextSession(port, &s_client.session);
        if (result != SYS_OK)
            return;
        memset(&s_client.request, 0, sizeof(s_client.request));
        s_client.request.command.server_generation = s_client.generation;
        s_client.request.command.client_session = s_client.session;
        s_client.publish = true;
    }
    else if (incoming->client_session == s_client.session && incoming->snapshot.revision != 0U)
    {
        //同一修订反复出现时保留旧接收时间，避免把陈旧快照续期。
        if (!s_client.ready || incoming->snapshot.revision > s_client.snapshot.revision)
        {
            s_client.snapshot = incoming->snapshot;
            s_client.received_ms = now_ms;
            s_client.ready = true;
        }
        //先更新快照，再判断本条响应引用的修订是否已在本核可见。
        IpcProductClient_AcceptResponse(&incoming->response);
    }

    //统一在 IPC 节拍发布登记或请求；写入失败则结束会话，避免重复执行业务。
    if (s_client.publish)
    {
        result = IPC_ProductTransport_WriteClient(port, &s_client.request);
        if (result == SYS_OK)
            s_client.publish = false;
        else
            IpcProductClient_Disconnect(result);
    }
}

//只绑定已连通会话的确认意图，尚未分配业务请求号。
SysResult_t IPC_ProductClient_BindIntent(IpcProductCommand_t *intent, uint32_t now_ms)
{
    if (intent == NULL)
        return SYS_ERR_INVALID_ARG;
    if (!IpcProductClient_HasFreshSnapshot(now_ms))
        return SYS_ERR_INVALID_STATE;
    //将菜单操作绑定到当前会话，请求号留到真正提交时分配。
    intent->server_generation = s_client.generation;
    intent->client_session = s_client.session;
    intent->request_id = 0U;
    return SYS_OK;
}

//菜单仅准备本地意图，序号分配和共享区发布由IPC层统一处理。
SysResult_t IPC_ProductClient_Request(const IpcProductCommand_t *intent, uint32_t now_ms)
{
    IpcProductCommand_t command;
    SysResult_t result;

    if (intent == NULL)
        return SYS_ERR_INVALID_ARG;
    if (!IpcProductClient_HasFreshSnapshot(now_ms))
        return SYS_ERR_INVALID_STATE;
    //已绑定的意图必须仍属于同一会话，避免重启后误执行旧菜单动作。
    if ((intent->server_generation != 0U || intent->client_session != 0U) &&
        (intent->server_generation != s_client.generation || intent->client_session != s_client.session))
        return SYS_ERR_INVALID_STATE;
    //单槽只容纳一个待发布或待完成的请求，请求号耗尽时结束本会话。
    if (s_client.pending || s_client.publish)
        return SYS_ERR_BUSY;
    if (s_client.request_id == UINT32_MAX)
    {
        IpcProductClient_Disconnect(SYS_ERR_NO_RESOURCE);
        return SYS_ERR_NO_RESOURCE;
    }

    //在本地副本上补全身份并校验；非法请求不消耗请求号。
    command = *intent;
    command.server_generation = s_client.generation;
    command.client_session = s_client.session;
    command.request_id = s_client.request_id + 1U;
    result = IPC_Product_ValidateCommand(&command);
    if (result != SYS_OK)
        return result;

    //记录受理时间并交给下一次 IPC 节拍发送，此时服务端尚未执行。
    s_client.request_id = command.request_id;
    s_client.request.command = command;
    s_client.started_ms = now_ms;
    s_client.pending = true;
    s_client.publish = true;
    return SYS_OK;
}

//检查本核接收时间，只向UI返回仍有效的观测。
SysResult_t IPC_ProductClient_Read(IpcProductSnapshot_t *snapshot, uint32_t now_ms)
{
    if (snapshot == NULL)
        return SYS_ERR_INVALID_ARG;
    if (!IpcProductClient_HasFreshSnapshot(now_ms))
        return SYS_ERR_INVALID_STATE;
    //仅交付当前会话仍有效的状态副本。
    *snapshot = s_client.snapshot;
    return SYS_OK;
}

//不给陈旧快照产生新的本地时间戳。
SysResult_t IPC_ProductClient_ReadStamp(uint32_t *generation, uint32_t *received_ms, uint32_t now_ms)
{
    if (generation == NULL || received_ms == NULL)
        return SYS_ERR_INVALID_ARG;
    if (!IpcProductClient_HasFreshSnapshot(now_ms))
        return SYS_ERR_INVALID_STATE;
    //返回原始接收时间，调用方可据此判断自己保存的观测是否过期。
    *generation = s_client.generation;
    *received_ms = s_client.received_ms;
    return SYS_OK;
}

//响应供本地UI消费；没有终结记录时返回NOT_FOUND并报告当前等待状态。
SysResult_t IPC_ProductClient_ReadResponse(IpcProductResponse_t *response, bool *pending)
{
    if (response == NULL || pending == NULL)
        return SYS_ERR_INVALID_ARG;
    if (IpcProductClient_Port() == NULL)
        return SYS_ERR_INVALID_STATE;

    //即使尚无终结记录，也先告诉菜单是否还有请求在途。
    *pending = s_client.pending;
    if (s_client.response.request_id == 0U)
        return SYS_ERR_NOT_FOUND;
    *response = s_client.response;
    return SYS_OK;
}
