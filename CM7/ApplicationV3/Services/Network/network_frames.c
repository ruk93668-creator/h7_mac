//由NetworkTask推进Camera帧事务，并提供互斥借用的JPEG私有副本
#include "network_frames.h"
#include "../../Core/app_messages.h"
#include "eth_execution.h"
#include "eth_jpeg_copy.h"
#include "camera_mjpeg_fifo.h"
#include "platform_time.h"
#include "stm32h7xx.h"

//容量对应完整JPEG，不能把全部空间当作熵编码区
#define NETWORK_JPEG_CAPACITY 61440U
#define NETWORK_FRAME_WAIT_MS 2000U
#define NETWORK_FRAME_RETRY_MS 10U

//Camera原始帧事务状态，与私有副本是否借出分开记录
typedef enum
{
    NETWORK_FRAME_IDLE,
    NETWORK_FRAME_WAIT_OFFER,
    NETWORK_FRAME_RETURN_PENDING,
    NETWORK_FRAME_WAIT_RETURN,
    NETWORK_FRAME_CONSUMED_PENDING
} NetworkFrameState_t;

//独立私有副本，链接器放入 AXI SRAM；相机和网口 DMA 均不访问。
static uint8_t s_jpeg[NETWORK_JPEG_CAPACITY]
    __attribute__((section(".network_jpeg"), zero_init, aligned(32)));
//同一编号空间覆盖所有模式和会话，已退休令牌不再使用。
static uint32_t s_frame_token;

static struct
{
    NetworkFramesLifecycle_t lifecycle;//当前会话的准入与停止状态
    NetworkFrameState_t state;//与Camera交接原始帧的阶段
    AppMessage_t identity; //只保存 Camera 事务凭据，不保存 SDRAM 帧地址
    NetworkFrameView_t frame;//私有副本视图，pinned期间保持不变
    uint32_t command;//按来源单调递增的Camera请求编号
    uint32_t requested;//当前请求实际入队前的本地时刻
    uint32_t retry_started; //负向 OFFER 后的本地冷却起点，不使用远端时间戳
    bool retry_pending;//已收到负向OFFER，终结消费后按冷却重试
    bool demand;//消费者已提出但尚未成功提交的帧需求
    bool ready;//原事务已终结且副本尚未借出
    bool pinned;//当前私有视图仍由唯一消费者借用
    bool copied;//已复制成功，等待原事务终结后发布
    bool cancel_sent;//当前撤回请求的取消消息已经入队
    bool withdrawn; //当前 Camera 请求已经撤回，迟到 OFFER 只做归还
} s_frames;

//从 SDRAM FIFO 分段读取，每最多八字节执行一次 DSB。
static void NetworkFrames_Barrier(void)
{
    __DSB();
}

//只有原始事务结束且私有借用归还才允许复用副本
static bool NetworkFrames_TransactionIdle(void)
{
    return s_frames.state == NETWORK_FRAME_IDLE && !s_frames.pinned;
}

//停止时等待两类所有权都退出，不用清状态代替归还
static void NetworkFrames_AdvanceStop(void)
{
    if (s_frames.lifecycle == NETWORK_FRAMES_STOPPING && NetworkFrames_TransactionIdle())
        s_frames.lifecycle = NETWORK_FRAMES_STOPPED;
}

//撤销需求和未借出的副本，已交给消费者的数据保持有效
static void NetworkFrames_Withdraw(void)
{
    s_frames.demand = false;
    s_frames.retry_pending = false;
    s_frames.ready = false;
    s_frames.copied = false;
    //已有借用时保留视图，消费者仍须用原token归还
    if (!s_frames.pinned)
        s_frames.frame = (NetworkFrameView_t){0};
    //在途事务不能丢弃，迟到OFFER转入归还路径
    if (s_frames.state != NETWORK_FRAME_IDLE)
        s_frames.withdrawn = true;
}

//建立新帧会话，开始时关闭消费者准入
SysResult_t NetworkFrames_Begin(void)
{
    if (!NetworkFrames_Retired())
        return SYS_ERR_INVALID_STATE;
    s_frames.lifecycle = NETWORK_FRAMES_PAUSED;
    s_frames.retry_pending = false;
    return SYS_OK;
}

//暂停新需求，保留旧Camera事务和私有借用的退休路径
void NetworkFrames_Pause(void)
{
    if (!eth_execution_allowed() || s_frames.lifecycle != NETWORK_FRAMES_ACTIVE)
        return;
    s_frames.lifecycle = NETWORK_FRAMES_PAUSED;
    NetworkFrames_Withdraw();
}

//旧事务和借用都退出后才能重新开放消费
SysResult_t NetworkFrames_Resume(void)
{
    if (!eth_execution_allowed() || s_frames.lifecycle != NETWORK_FRAMES_PAUSED)
        return SYS_ERR_INVALID_STATE;
    if (!NetworkFrames_TransactionIdle())
        return SYS_ERR_BUSY;
    s_frames.lifecycle = NETWORK_FRAMES_ACTIVE;
    return SYS_OK;
}

//关闭当前会话并等待实际归还，不分配新帧
void NetworkFrames_BeginStop(void)
{
    if (!eth_execution_allowed() || s_frames.lifecycle == NETWORK_FRAMES_STOPPED ||
        s_frames.lifecycle == NETWORK_FRAMES_STOPPING)
        return;
    s_frames.lifecycle = NETWORK_FRAMES_STOPPING;
    NetworkFrames_Withdraw();
    NetworkFrames_AdvanceStop();
}

//同时核对生命周期、旧事务、借用和未发布需求
bool NetworkFrames_Retired(void)
{
    return eth_execution_allowed() && s_frames.lifecycle == NETWORK_FRAMES_STOPPED &&
        NetworkFrames_TransactionIdle() && !s_frames.demand && !s_frames.ready && !s_frames.copied;
}

//只查询所有权是否排空，不改变会话准入状态
bool NetworkFrames_Drained(void)
{
    return eth_execution_allowed() && NetworkFrames_TransactionIdle();
}

//向唯一消费者借出只读副本，成功时才发放新token
NetworkFrameAcquire_t NetworkFrames_AcquireView(NetworkFrameView_t *view, uint32_t *token)
{
    //失败路径也清空可用输出，避免调用者沿用旧视图
    if (view != NULL)
        *view = (NetworkFrameView_t){0};
    if (token != NULL)
        *token = 0U;
    if (!eth_execution_allowed() || view == NULL || token == NULL)
        return NETWORK_FRAME_INVALID;
    if (s_frames.lifecycle != NETWORK_FRAMES_ACTIVE || s_frames.pinned)
        return NETWORK_FRAME_UNAVAILABLE;
    //不发放回绕后的token，防止旧归还凭据命中新借用
    if (s_frame_token == UINT32_MAX)
        return NETWORK_FRAME_INVALID;
    //没有成品时只登记需求，由Poll完成Camera消息交接
    if (!s_frames.ready)
    {
        s_frames.demand = true;
        return NETWORK_FRAME_UNAVAILABLE;
    }
    //借出后撤销ready，当前副本在匹配token归还前不可覆盖
    s_frames.pinned = true;
    s_frames.ready = false;
    *view = s_frames.frame;
    *token = ++s_frame_token;
    return NETWORK_FRAME_ACQUIRED;
}

//验证唯一token后结束私有借用，并检查停止是否完成
SysResult_t NetworkFrames_ReleaseView(uint32_t token)
{
    if (!eth_execution_allowed() || !s_frames.pinned)
        return SYS_ERR_INVALID_STATE;
    if (token != s_frame_token)
        return SYS_ERR_INVALID_ARG;
    s_frames.pinned = false;
    s_frames.frame = (NetworkFrameView_t){0};
    NetworkFrames_AdvanceStop();
    return SYS_OK;
}

//将统一帧视图映射为HTTP帧源，不再建立第二份副本
static EthMjpegAcquire_t NetworkFrames_HttpAcquire(void *context, EthMjpegFrame_t *frame, uint32_t *token)
{
    NetworkFrameView_t view;
    NetworkFrameAcquire_t result;
    (void)context;
    if (frame == NULL)
    {
        if (token != NULL)
            *token = 0U;
        return ETH_MJPEG_INVALID;
    }
    *frame = (EthMjpegFrame_t){0};
    //底层成功后才填写HTTP视图，借用仍由同一token保护
    result = NetworkFrames_AcquireView(&view, token);
    if (result == NETWORK_FRAME_ACQUIRED)
    {
        frame->data = view.data;
        frame->length = view.length;
        frame->crc32 = view.crc32;
        return ETH_MJPEG_ACQUIRED;
    }
    return result == NETWORK_FRAME_UNAVAILABLE ? ETH_MJPEG_UNAVAILABLE : ETH_MJPEG_INVALID;
}

//帧复制到HTTP发送环后或中止时归还统一私有视图
static void NetworkFrames_HttpRelease(void *context, uint32_t token)
{
    (void)context;
    (void)NetworkFrames_ReleaseView(token);
}

static const EthMjpegSource_t s_source =
{
    NULL, NetworkFrames_HttpAcquire, NetworkFrames_HttpRelease
};

//返回常驻回调表，取得表本身不会申请Camera帧
const EthMjpegSource_t *NetworkFrames_Source(void)
{
    return eth_execution_allowed() ? &s_source : NULL;
}

//归还确认必须匹配命令、实例和租约三项身份
static bool NetworkFrames_Matches(const AppMessage_t *message)
{
    return message->command_id == s_frames.identity.command_id &&
        message->stream_epoch == s_frames.identity.stream_epoch &&
        message->lease_id == s_frames.identity.lease_id;
}

//先接管合法原租约的归还责任，再决定是否生成私有副本
static void NetworkFrames_ReceiveOffer(const AppMessage_t *message)
{
    const CameraFrame_t *frame = &message->frame;
    EthJpegView_t view;
    if (message->result != SYS_OK)
    {
        //取消或拒绝的终结回复没有原始租约，仍须提交 ACK_CONSUMED。
        if (message->stream_epoch == 0U && message->lease_id == 0U)
        {
            s_frames.state = NETWORK_FRAME_CONSUMED_PENDING;
            if (s_frames.lifecycle == NETWORK_FRAMES_ACTIVE && !s_frames.withdrawn)
            {
                //先完成终结消费确认，再按期限重试，避免 READY 拒绝形成消息忙循环。
                s_frames.retry_started = Platform_TimeGetMs();
                s_frames.retry_pending = true;
            }
        }
        return;
    }
    //成功OFFER必须携带真实租约身份，缺失时不能读取帧地址
    if (message->stream_epoch == 0U || message->lease_id == 0U)
        return;
    //只保存事务凭据，函数结束后不保留SDRAM帧指针
    s_frames.identity.stream_epoch = message->stream_epoch;
    s_frames.identity.lease_id = message->lease_id;
    s_frames.state = NETWORK_FRAME_RETURN_PENDING;
    //暂停、撤回或格式不符时不复制，仍继续归还有效原租约
    if (s_frames.lifecycle != NETWORK_FRAMES_ACTIVE || s_frames.withdrawn ||
        frame->format != CAMERA_PIXEL_FORMAT_JPEG)
        return;
    //复制器验证两段数据均在Camera FIFO内，跨尾第二段从FIFO首开始
    view.data = frame->data;
    view.data2 = frame->data2;
    view.length = frame->size_bytes;
    view.tail = frame->size_bytes2;
    view.fifo = (const uint8_t *)CAMERA_MJPEG_FIFO_BASE;
    view.fifo_size = CAMERA_MJPEG_FIFO_BYTES;
    if (eth_jpeg_copy(&view, s_jpeg, sizeof(s_jpeg), NetworkFrames_Barrier, &s_frames.frame.crc32))
    {
        s_frames.frame.data = s_jpeg;
        s_frames.frame.length = (uint16_t)frame->size_bytes;
        //保留Camera发送OFFER的时刻，不将复制完成时间冒充采集时间
        s_frames.frame.offer_ms = message->timestamp_ms;
        s_frames.copied = true;
    }
}

//仅推进当前命令的预期回复，忽略旧事务或不匹配的确认
static void NetworkFrames_Receive(const AppMessage_t *message)
{
    if (message->command_id != s_frames.command)
        return;
    if (s_frames.state == NETWORK_FRAME_WAIT_OFFER && message->type == APP_MESSAGE_FRAME_OFFER)
        NetworkFrames_ReceiveOffer(message);
    else if (s_frames.state == NETWORK_FRAME_WAIT_RETURN && message->type == APP_MESSAGE_RETURN_ACK &&
        NetworkFrames_Matches(message) && message->result == SYS_OK)
        s_frames.state = NETWORK_FRAME_CONSUMED_PENDING;
}

//只提交一个按值帧请求；队列背压时保留需求，后续由所属任务重试。
static void NetworkFrames_SubmitRequest(void)
{
    //记录提交前的时刻，消息通知可能先唤醒 CameraTask。
    uint32_t requested = Platform_TimeGetMs();
    AppMessage_t message = {.type = APP_MESSAGE_FRAME_REQUEST,
        .source = RUNTIME_TARGET_NETWORK, .command_id = s_frames.command + 1U};
    //负向回复的终结消费后仍留出冷却，不连续请求READY相机
    if (s_frames.retry_pending)
    {
        if (requested - s_frames.retry_started < NETWORK_FRAME_RETRY_MS)
            return;
        s_frames.retry_pending = false;
    }
    //只有请求已入队才提交新命令身份，队满不消费编号
    if (App_MessagesSend(APP_CHANNEL_NETWORK_TO_CAMERA, &message) == SYS_OK)
    {
        ++s_frames.command;
        s_frames.identity = message;
        s_frames.requested = requested;
        s_frames.cancel_sent = false;
        s_frames.withdrawn = false;
        s_frames.demand = false;
        s_frames.state = NETWORK_FRAME_WAIT_OFFER;
    }
}

//连续流完成一帧后及时接续需求，旧资源存在时不重复申请
void NetworkFrames_RequestNext(void)
{
    if (!eth_execution_allowed() || s_frames.lifecycle != NETWORK_FRAMES_ACTIVE ||
        !NetworkFrames_TransactionIdle() || s_frames.ready || s_frame_token == UINT32_MAX ||
        s_frames.command == UINT32_MAX)
        return;
    s_frames.demand = true;
    NetworkFrames_SubmitRequest();
}

//限量接收回复并推进取消、归还和终结消费，不阻塞等待Camera
void NetworkFrames_Poll(void)
{
    AppMessage_t message;
    uint32_t count;

    if (!eth_execution_allowed())
        return;
    //先撤回已到期限的请求。即使 OFFER 已排队，也只允许归还。
    if (s_frames.state == NETWORK_FRAME_WAIT_OFFER && !s_frames.withdrawn &&
        Platform_TimeGetMs() - s_frames.requested >= NETWORK_FRAME_WAIT_MS)
        s_frames.withdrawn = true;
    //每轮最多处理四条消息，给网络和生命周期推进保留时间
    for (count = 0U; count < 4U &&
        App_MessagesReceive(APP_CHANNEL_CAMERA_TO_NETWORK, &message); ++count)
    {
        NetworkFrames_Receive(&message);
        message.frame = (CameraFrame_t){0};
    }

    if (s_frames.state == NETWORK_FRAME_IDLE && s_frames.lifecycle == NETWORK_FRAMES_ACTIVE &&
        s_frames.demand && !s_frames.pinned && !s_frames.ready && s_frames.command != UINT32_MAX)
    {
        NetworkFrames_SubmitRequest();
    }
    //请求已撤回时只发送一次取消，队满则保留状态再试
    else if (s_frames.state == NETWORK_FRAME_WAIT_OFFER && s_frames.withdrawn && !s_frames.cancel_sent)
    {
        message = s_frames.identity;
        message.type = APP_MESSAGE_FRAME_CANCEL_REQUEST;
        if (App_MessagesSend(APP_CHANNEL_NETWORK_TO_CAMERA, &message) == SYS_OK)
            s_frames.cancel_sent = true;
    }
    //原帧归还和终结消费都按值重发，队满不跳过相应阶段
    else if (s_frames.state == NETWORK_FRAME_RETURN_PENDING || s_frames.state == NETWORK_FRAME_CONSUMED_PENDING)
    {
        message = s_frames.identity;
        message.type = s_frames.state == NETWORK_FRAME_RETURN_PENDING ?
            APP_MESSAGE_FRAME_RETURN : APP_MESSAGE_RETURN_ACK_CONSUMED;
        if (App_MessagesSend(APP_CHANNEL_NETWORK_TO_CAMERA, &message) == SYS_OK)
        {
            if (s_frames.state == NETWORK_FRAME_RETURN_PENDING)
                s_frames.state = NETWORK_FRAME_WAIT_RETURN;
            else
            {
                s_frames.state = NETWORK_FRAME_IDLE;
                //终结消费已入队后才发布副本，不能提前接受下一原始事务
                s_frames.ready = s_frames.copied;
                s_frames.copied = false;
                s_frames.identity = (AppMessage_t){.command_id = 0U};
                NetworkFrames_AdvanceStop();
            }
        }
    }
}
