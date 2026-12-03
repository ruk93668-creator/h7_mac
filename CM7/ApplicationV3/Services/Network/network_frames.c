#include "network_frames.h"
#include "../../Core/app_messages.h"
#include "eth_execution.h"
#include "eth_jpeg_copy.h"
#include "camera_mjpeg_fifo.h"
#include "platform_time.h"
#include "stm32h7xx.h"

#define NETWORK_JPEG_CAPACITY 61440U
#define NETWORK_FRAME_WAIT_MS 2000U
#define NETWORK_FRAME_RETRY_MS 10U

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
    NetworkFramesLifecycle_t lifecycle;
    NetworkFrameState_t state;
    AppMessage_t identity; //只保存 Camera 事务凭据，不保存 SDRAM 帧地址
    NetworkFrameView_t frame;
    uint32_t command;
    uint32_t requested;
    uint32_t retry_started; //负向 OFFER 后的本地冷却起点，不使用远端时间戳
    bool retry_pending;
    bool demand;
    bool ready;
    bool pinned;
    bool copied;
    bool cancel_sent;
    bool withdrawn; //当前 Camera 请求已经撤回，迟到 OFFER 只做归还
} s_frames;

//从 SDRAM FIFO 分段读取，每最多八字节执行一次 DSB。
static void NetworkFrames_Barrier(void)
{
    __DSB();
}

static bool NetworkFrames_TransactionIdle(void)
{
    return s_frames.state == NETWORK_FRAME_IDLE && !s_frames.pinned;
}

static void NetworkFrames_AdvanceStop(void)
{
    if (s_frames.lifecycle == NETWORK_FRAMES_STOPPING && NetworkFrames_TransactionIdle())
        s_frames.lifecycle = NETWORK_FRAMES_STOPPED;
}

static void NetworkFrames_Withdraw(void)
{
    s_frames.demand = false;
    s_frames.retry_pending = false;
    s_frames.ready = false;
    s_frames.copied = false;
    if (!s_frames.pinned)
        s_frames.frame = (NetworkFrameView_t){0};
    if (s_frames.state != NETWORK_FRAME_IDLE)
        s_frames.withdrawn = true;
}

SysResult_t NetworkFrames_Begin(void)
{
    if (!NetworkFrames_Retired())
        return SYS_ERR_INVALID_STATE;
    s_frames.lifecycle = NETWORK_FRAMES_PAUSED;
    s_frames.retry_pending = false;
    return SYS_OK;
}

void NetworkFrames_Pause(void)
{
    if (!eth_execution_allowed() || s_frames.lifecycle != NETWORK_FRAMES_ACTIVE)
        return;
    s_frames.lifecycle = NETWORK_FRAMES_PAUSED;
    NetworkFrames_Withdraw();
}

SysResult_t NetworkFrames_Resume(void)
{
    if (!eth_execution_allowed() || s_frames.lifecycle != NETWORK_FRAMES_PAUSED)
        return SYS_ERR_INVALID_STATE;
    if (!NetworkFrames_TransactionIdle())
        return SYS_ERR_BUSY;
    s_frames.lifecycle = NETWORK_FRAMES_ACTIVE;
    return SYS_OK;
}

void NetworkFrames_BeginStop(void)
{
    if (!eth_execution_allowed() || s_frames.lifecycle == NETWORK_FRAMES_STOPPED ||
        s_frames.lifecycle == NETWORK_FRAMES_STOPPING)
        return;
    s_frames.lifecycle = NETWORK_FRAMES_STOPPING;
    NetworkFrames_Withdraw();
    NetworkFrames_AdvanceStop();
}

bool NetworkFrames_Retired(void)
{
    return eth_execution_allowed() && s_frames.lifecycle == NETWORK_FRAMES_STOPPED &&
        NetworkFrames_TransactionIdle() && !s_frames.demand && !s_frames.ready && !s_frames.copied;
}

bool NetworkFrames_Drained(void)
{
    return eth_execution_allowed() && NetworkFrames_TransactionIdle();
}

NetworkFrameAcquire_t NetworkFrames_AcquireView(NetworkFrameView_t *view, uint32_t *token)
{
    if (view != NULL)
        *view = (NetworkFrameView_t){0};
    if (token != NULL)
        *token = 0U;
    if (!eth_execution_allowed() || view == NULL || token == NULL)
        return NETWORK_FRAME_INVALID;
    if (s_frames.lifecycle != NETWORK_FRAMES_ACTIVE || s_frames.pinned)
        return NETWORK_FRAME_UNAVAILABLE;
    if (s_frame_token == UINT32_MAX)
        return NETWORK_FRAME_INVALID;
    if (!s_frames.ready)
    {
        s_frames.demand = true;
        return NETWORK_FRAME_UNAVAILABLE;
    }
    s_frames.pinned = true;
    s_frames.ready = false;
    *view = s_frames.frame;
    *token = ++s_frame_token;
    return NETWORK_FRAME_ACQUIRED;
}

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

static void NetworkFrames_HttpRelease(void *context, uint32_t token)
{
    (void)context;
    (void)NetworkFrames_ReleaseView(token);
}

static const EthMjpegSource_t s_source =
{
    NULL, NetworkFrames_HttpAcquire, NetworkFrames_HttpRelease
};

const EthMjpegSource_t *NetworkFrames_Source(void)
{
    return eth_execution_allowed() ? &s_source : NULL;
}

static bool NetworkFrames_Matches(const AppMessage_t *message)
{
    return message->command_id == s_frames.identity.command_id &&
        message->stream_epoch == s_frames.identity.stream_epoch &&
        message->lease_id == s_frames.identity.lease_id;
}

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
    if (message->stream_epoch == 0U || message->lease_id == 0U)
        return;
    s_frames.identity.stream_epoch = message->stream_epoch;
    s_frames.identity.lease_id = message->lease_id;
    s_frames.state = NETWORK_FRAME_RETURN_PENDING;
    if (s_frames.lifecycle != NETWORK_FRAMES_ACTIVE || s_frames.withdrawn ||
        frame->format != CAMERA_PIXEL_FORMAT_JPEG)
        return;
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
        s_frames.frame.offer_ms = message->timestamp_ms;
        s_frames.copied = true;
    }
}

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
    if (s_frames.retry_pending)
    {
        if (requested - s_frames.retry_started < NETWORK_FRAME_RETRY_MS)
            return;
        s_frames.retry_pending = false;
    }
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

void NetworkFrames_RequestNext(void)
{
    if (!eth_execution_allowed() || s_frames.lifecycle != NETWORK_FRAMES_ACTIVE ||
        !NetworkFrames_TransactionIdle() || s_frames.ready || s_frame_token == UINT32_MAX ||
        s_frames.command == UINT32_MAX)
        return;
    s_frames.demand = true;
    NetworkFrames_SubmitRequest();
}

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
    else if (s_frames.state == NETWORK_FRAME_WAIT_OFFER && s_frames.withdrawn && !s_frames.cancel_sent)
    {
        message = s_frames.identity;
        message.type = APP_MESSAGE_FRAME_CANCEL_REQUEST;
        if (App_MessagesSend(APP_CHANNEL_NETWORK_TO_CAMERA, &message) == SYS_OK)
            s_frames.cancel_sent = true;
    }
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
                s_frames.ready = s_frames.copied;
                s_frames.copied = false;
                s_frames.identity = (AppMessage_t){.command_id = 0U};
                NetworkFrames_AdvanceStop();
            }
        }
    }
}
