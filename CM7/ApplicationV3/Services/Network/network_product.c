#include "network_product.h"
#include "../../Core/app_messages.h"
#include "platform_sync.h"
#include "platform_time.h"
#include <stddef.h>

//只在短临界区提交完整的本核产品状态。
static IpcProductNetworkStatus_t s_status;
//最近完整发布的本核毫秒时间，读取者据此拒绝陈旧状态。
static uint32_t s_sampled_ms;
//尚无完整发布或服务已撤回时禁止读取旧字节。
static bool s_status_valid;
//当前实例开始前已累计的UDP发送错误，不把旧实例错误归入新实例。
static uint32_t s_error_base;
//实例起点已由拥有者明确登记，初始化本身不建立网络实例。
static bool s_instance_known;

//速率只使用同一有效路径中两次真实累计计数采样。
static struct
{
    uint32_t sampled_ms; //前一个计数采样时刻。
    uint32_t ipv4; //前一个采样的实际本机地址。
    uint32_t frames; //前一次开机累计完整帧数。
    uint32_t bytes; //前一次开机累计已提交字节数。
    uint32_t calculated_ms; //当前速率窗口完成时刻。
    uint32_t fps_milli; //最近有效窗口的提交帧率乘以1000。
    uint32_t bytes_per_second; //最近有效窗口的UDP数据字节每秒。
    bool point_valid; //已有同一路径的第一采样点。
    bool rate_valid; //已有完整有效窗口，且结果没有溢出。
} s_rate;

//发布必须来自唯一拥有者，禁止ISR和临界区中的协议状态采样。
static bool NetworkProduct_IsOwner(void);

//路径、实例或时基不连续时丢弃旧窗口，不以零伪造测量结果。
static void NetworkProduct_ResetRate(void);

//用实际计数差及总毫秒数计算速率，明确拒绝无法表达的结果。
static void NetworkProduct_Rates(const NetworkProductFacts_t *facts,
    uint32_t now, IpcProductNetworkStatus_t *status);

//拥有者证明与既有NetworkService执行约束一致，不创建新的任务或锁。
static bool NetworkProduct_IsOwner(void)
{
    return Platform_SyncGetException() == 0U &&
        Platform_SyncGetPrimask() == 0U && Platform_SyncGetBasepri() == 0U &&
        App_MessagesIsOwner(RUNTIME_TARGET_NETWORK);
}

//失去连续采样后，下一轮必须重新取得两个有效点。
static void NetworkProduct_ResetRate(void)
{
    s_rate.point_valid = false;
    s_rate.rate_valid = false;
}

//新实例有独立错误起点，不能继承旧Link、旧地址或旧提交速率。
SysResult_t NetworkProduct_BeginInstance(uint32_t send_errors)
{
    if (!NetworkProduct_IsOwner())
        return SYS_ERR_INVALID_STATE;

    s_error_base = send_errors;
    s_instance_known = true;
    NetworkProduct_ResetRate();
    return SYS_OK;
}

//仅在真实UDP准入和Link、地址、恢复状态都连续有效时计算速率。
static void NetworkProduct_Rates(const NetworkProductFacts_t *facts,
    uint32_t now, IpcProductNetworkStatus_t *status)
{
    uint32_t elapsed;
    uint64_t fps;
    uint64_t bytes;
    bool eligible = facts->instance && facts->udp_mode && facts->udp_running &&
        facts->link_valid && facts->link_up && facts->ipv4_valid && facts->endpoint_ready &&
        !facts->recovering && !facts->current_fault && s_instance_known;

    if (!eligible)
    {
        NetworkProduct_ResetRate();
        return;
    }

    if (!s_rate.point_valid || s_rate.ipv4 != facts->ipv4 ||
        now - s_rate.sampled_ms > NETWORK_PRODUCT_MAX_AGE_MS)
    {
        s_rate.sampled_ms = now;
        s_rate.ipv4 = facts->ipv4;
        s_rate.frames = facts->frames_sent;
        s_rate.bytes = facts->bytes_sent;
        s_rate.point_valid = true;
        s_rate.rate_valid = false;
        return;
    }

    elapsed = now - s_rate.sampled_ms;
    if (elapsed >= NETWORK_PRODUCT_RATE_WINDOW_MS)
    {
        //无符号差处理一次自然回绕；累计计数在当前实例中不由本模块重置。
        fps = (uint64_t)(facts->frames_sent - s_rate.frames) * 1000000U / elapsed;
        bytes = (uint64_t)(facts->bytes_sent - s_rate.bytes) * 1000U / elapsed;
        s_rate.rate_valid = fps <= UINT32_MAX && bytes <= UINT32_MAX;
        if (s_rate.rate_valid)
        {
            s_rate.fps_milli = (uint32_t)fps;
            s_rate.bytes_per_second = (uint32_t)bytes;
            s_rate.calculated_ms = now;
        }
        s_rate.sampled_ms = now;
        s_rate.frames = facts->frames_sent;
        s_rate.bytes = facts->bytes_sent;
    }

    if (s_rate.rate_valid && now - s_rate.calculated_ms <= NETWORK_PRODUCT_MAX_AGE_MS)
    {
        status->rate_valid = 1U;
        status->fps_milli = s_rate.fps_milli;
        status->bytes_per_second = s_rate.bytes_per_second;
    }
}

//所有硬件、协议和统计查询已由NetworkTask完成，此处只解释和提交值类型事实。
SysResult_t NetworkProduct_Publish(const NetworkProductFacts_t *facts)
{
    IpcProductNetworkStatus_t status = {0};
    uint32_t now;
    uint32_t saved;

    if (facts == NULL)
        return SYS_ERR_INVALID_ARG;
    if (!NetworkProduct_IsOwner())
        return SYS_ERR_INVALID_STATE;
    if (!facts->initialized)
    {
        NetworkProduct_Invalidate();
        return SYS_ERR_INVALID_STATE;
    }

    now = Platform_TimeGetMs();
    status.service.valid_flags = IPC_PRODUCT_READY | IPC_PRODUCT_ENABLED |
        IPC_PRODUCT_RECOVERING | IPC_PRODUCT_FAULT;
    if (!facts->current_fault)
        status.service.flags |= IPC_PRODUCT_READY;
    if (facts->instance)
        status.service.flags |= IPC_PRODUCT_ENABLED;
    if (facts->recovering)
        status.service.flags |= IPC_PRODUCT_RECOVERING;
    if (facts->current_fault)
        status.service.flags |= IPC_PRODUCT_FAULT;
    status.service.result = facts->result;
    status.service.first_fault = facts->first_fault;

    if (facts->link_valid)
    {
        status.service.valid_flags |= IPC_PRODUCT_CONNECTED | IPC_PRODUCT_SESSION_READY;
        if (facts->link_up)
            status.service.flags |= IPC_PRODUCT_CONNECTED;
        if (facts->instance && facts->link_up && facts->ipv4_valid && facts->endpoint_ready &&
            !facts->recovering && !facts->current_fault)
            status.service.flags |= IPC_PRODUCT_SESSION_READY;
    }
    else if (!facts->instance)
        status.service.valid_flags |= IPC_PRODUCT_SESSION_READY;

    if (facts->ipv4_valid)
    {
        status.ipv4_valid = 1U;
        status.ipv4 = facts->ipv4;
    }
    if (facts->instance && s_instance_known)
        status.error_count = facts->send_errors - s_error_base;

    NetworkProduct_Rates(facts, now, &status);
    if (status.rate_valid != 0U)
    {
        status.service.valid_flags |= IPC_PRODUCT_STREAMING;
        if (status.bytes_per_second != 0U)
            status.service.flags |= IPC_PRODUCT_STREAMING;
    }
    else if (!facts->instance || !facts->udp_mode || !facts->udp_running ||
        facts->recovering || facts->current_fault || (facts->link_valid && !facts->link_up))
        status.service.valid_flags |= IPC_PRODUCT_STREAMING;

    //读者与写者采用相同短临界区，复制期间没有网络查询或等待。
    saved = Platform_SyncGetPrimask();
    Platform_SyncDisableIrq();
    s_status = status;
    s_sampled_ms = now;
    Platform_SyncMemoryBarrier();
    s_status_valid = true;
    Platform_SyncRestoreIrq(saved);
    return SYS_OK;
}

//只撤销本核读取资格，不能代替实际STOP或销毁任何网络资源。
void NetworkProduct_Invalidate(void)
{
    uint32_t saved;

    if (!NetworkProduct_IsOwner())
        return;
    saved = Platform_SyncGetPrimask();
    Platform_SyncDisableIrq();
    s_status_valid = false;
    Platform_SyncMemoryBarrier();
    Platform_SyncRestoreIrq(saved);
    s_instance_known = false;
    NetworkProduct_ResetRate();
}

//普通任务只复制拥有者事实，超过期限或未发布时不改写调用者输出。
SysResult_t NetworkService_ReadProductStatus(IpcProductNetworkStatus_t *status)
{
    IpcProductNetworkStatus_t snapshot;
    uint32_t sampled;
    uint32_t saved;

    if (status == NULL)
        return SYS_ERR_INVALID_ARG;
    if (Platform_SyncGetException() != 0U)
        return SYS_ERR_INVALID_STATE;

    saved = Platform_SyncGetPrimask();
    Platform_SyncDisableIrq();
    if (!s_status_valid)
    {
        Platform_SyncRestoreIrq(saved);
        return SYS_ERR_INVALID_STATE;
    }
    snapshot = s_status;
    sampled = s_sampled_ms;
    Platform_SyncMemoryBarrier();
    Platform_SyncRestoreIrq(saved);
    if (Platform_TimeGetMs() - sampled > NETWORK_PRODUCT_MAX_AGE_MS)
        return SYS_ERR_TIMEOUT;
    *status = snapshot;
    return SYS_OK;
}
