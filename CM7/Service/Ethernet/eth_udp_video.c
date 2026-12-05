//将完整JPEG按自定义UDP协议分片发送，不解析JPEG，也不保证可靠交付。
#include "eth_udp_video.h"
#include "eth_execution.h"
#include "eth_udp_tx.h"
#include "lwip/sys.h"
#include <stddef.h>
#include <string.h>

#define UDP_VIDEO_MAGIC           0x4837U
#define UDP_VIDEO_VERSION         1U
#define UDP_VIDEO_FIRST           0x01U
#define UDP_VIDEO_LAST            0x02U
//每轮和任意五毫秒滑动窗口均最多两次尝试，失败发送也占预算。
#define UDP_VIDEO_ATTEMPTS         2U
#define UDP_VIDEO_WINDOW_MS        5U
#define UDP_VIDEO_LEASE_MS        250U

typedef char UdpVideoDatagramFits[
    (UDP_VIDEO_HEADER_SIZE + UDP_VIDEO_MAX_JPEG_PAYLOAD == UDP_VIDEO_MAX_DATAGRAM &&
     UDP_VIDEO_MAX_DATAGRAM <= ETH_UDP_TX_MAX_PAYLOAD) ? 1 : -1];

typedef enum
{
    UDP_VIDEO_IDLE,
    UDP_VIDEO_PAUSED,
    UDP_VIDEO_RUNNING,
    UDP_VIDEO_STOPPING
} UdpVideoState_t;

static struct
{
    EthUdpVideoSource_t source;
    EthUdpVideoFrame_t frame;
    UdpVideoState_t state;
    uint32_t token;
    uint32_t borrowed_ms;
    uint32_t offset;
    bool pinned;
    bool release_pending;
    bool retry_pending;
} s_video;

static EthUdpVideoStats_t s_stats;
static uint8_t s_datagram[UDP_VIDEO_MAX_DATAGRAM];
//会话切换不重置编号和限速窗口。32 位 Frame ID 允许自然回绕。
static uint32_t s_video_frame_id;
static uint32_t s_attempt_ms[UDP_VIDEO_ATTEMPTS];
static uint8_t s_attempt_next;
static bool s_attempt_history_full;

//按网络字节序写入16位头字段
static void UdpVideo_Write16(uint8_t *dst, uint16_t value)
{
    dst[0] = (uint8_t)(value >> 8);
    dst[1] = (uint8_t)value;
}

//按网络字节序写入32位头字段
static void UdpVideo_Write32(uint8_t *dst, uint32_t value)
{
    UdpVideo_Write16(dst, (uint16_t)(value >> 16));
    UdpVideo_Write16(dst + 2, (uint16_t)value);
}

//从当前完整JPEG生成一包，帧编号、时间戳和CRC在同帧保持不变
static uint16_t UdpVideo_Format(void)
{
    uint32_t remaining = s_video.frame.length - s_video.offset;
    uint16_t payload = remaining > UDP_VIDEO_MAX_JPEG_PAYLOAD ?
        UDP_VIDEO_MAX_JPEG_PAYLOAD : (uint16_t)remaining;
    //首尾标志由当前偏移和有效负载确定，偏移以完整JPEG为基准
    uint8_t flags = s_video.offset == 0U ? UDP_VIDEO_FIRST : 0U;
    if (payload == remaining)
        flags |= UDP_VIDEO_LAST;

    //先构造固定头，再复制当前片段；发送接口不会借用原JPEG指针
    UdpVideo_Write16(s_datagram, UDP_VIDEO_MAGIC);
    s_datagram[2] = UDP_VIDEO_VERSION;
    s_datagram[3] = flags;
    UdpVideo_Write32(s_datagram + 4, s_video_frame_id);
    UdpVideo_Write32(s_datagram + 8, s_video.offset);
    UdpVideo_Write32(s_datagram + 12, s_video.frame.length);
    UdpVideo_Write16(s_datagram + 16, payload);
    UdpVideo_Write16(s_datagram + 18, 0U);
    UdpVideo_Write32(s_datagram + 20, s_video.frame.offer_ms);
    UdpVideo_Write32(s_datagram + 24, s_video.frame.crc32);
    memcpy(s_datagram + UDP_VIDEO_HEADER_SIZE, s_video.frame.data + s_video.offset, payload);
    return (uint16_t)(UDP_VIDEO_HEADER_SIZE + payload);
}

//仅在源确认归还后清除token，失败保留原凭据供后续重试
static err_t UdpVideo_Release(void)
{
    err_t result = s_video.source.release(s_video.source.context, s_video.token);
    if (result != ERR_OK)
    {
        ++s_stats.release_errors;
        return result;
    }
    s_video.pinned = false;
    s_video.release_pending = false;
    s_video.frame.data = NULL;
    s_video.token = 0U;
    return ERR_OK;
}

//对取得的帧只计一次终结结果，并推进私有视图归还
static void UdpVideo_EndFrame(bool sent)
{
    //归还重试期间，帧已终结且统计只能记录一次。
    if (s_video.release_pending || !s_video.pinned)
        return;
    if (sent)
        ++s_stats.frames_sent;
    else
        ++s_stats.frames_dropped;
    s_video.release_pending = true;
    (void)UdpVideo_Release();
}

//取得唯一私有视图并建立借用截止，非法视图也必须归还
static bool UdpVideo_BeginFrame(uint32_t now)
{
    EthUdpVideoAcquire_t result = s_video.source.acquire(s_video.source.context, &s_video.frame, &s_video.token);
    if (result != ETH_UDP_VIDEO_ACQUIRED)
    {
        if (result != ETH_UDP_VIDEO_UNAVAILABLE)
            ++s_stats.source_errors;
        return false;
    }
    //ACQUIRED已经取得读取借用，先登记持有再验证数据范围
    s_video.pinned = true;
    s_video.borrowed_ms = now;
    s_video.offset = 0U;
    s_video.retry_pending = false;
    ++s_video_frame_id;
    if (s_video.frame.data == NULL || s_video.frame.length == 0U ||
        s_video.frame.length > UDP_VIDEO_MAX_JPEG_SIZE)
    {
        ++s_stats.source_errors;
        UdpVideo_EndFrame(false);
        return false;
    }
    return true;
}

//以最近两次尝试维护五毫秒滑动窗口，允许计时自然回绕
static bool UdpVideo_BudgetAvailable(uint32_t now)
{
    return !s_attempt_history_full ||
        now - s_attempt_ms[s_attempt_next] >= UDP_VIDEO_WINDOW_MS;
}

//发送前消耗尝试预算，失败和成功占用相同窗口
static void UdpVideo_ChargeAttempt(uint32_t now)
{
    s_attempt_ms[s_attempt_next] = now;
    if (++s_attempt_next == UDP_VIDEO_ATTEMPTS)
    {
        s_attempt_next = 0U;
        s_attempt_history_full = true;
    }
    ++s_stats.send_attempts;
}

//创建独立TX PCB后保存回调表，等待上层地址和ARP就绪再恢复
err_t eth_udp_video_init(struct netif *netif, const ip4_addr_t *peer,
    uint16_t port, const EthUdpVideoSource_t *source)
{
    err_t result;
    if (!eth_execution_allowed())
        return ERR_IF;
    //旧PCB或帧尚未退休时，禁止覆盖当前会话
    if (s_video.state != UDP_VIDEO_IDLE)
        return ERR_USE;
    if (source == NULL || source->acquire == NULL || source->release == NULL)
        return ERR_ARG;

    //底层启动失败不发布新的源配置和会话状态
    result = eth_udp_tx_start(netif, peer, port);
    if (result != ERR_OK)
        return result;
    s_video.source = *source;
    s_video.state = UDP_VIDEO_PAUSED;
    return ERR_OK;
}

//仅由上层就绪门禁将暂停实例恢复为运行
void eth_udp_video_resume(void)
{
    if (eth_execution_allowed() && s_video.state == UDP_VIDEO_PAUSED)
        s_video.state = UDP_VIDEO_RUNNING;
}

//暂停发送并终结当前帧，归还失败仍由后续轮询推进
void eth_udp_video_pause(void)
{
    if (eth_execution_allowed() && s_video.state == UDP_VIDEO_RUNNING)
    {
        s_video.state = UDP_VIDEO_PAUSED;
        UdpVideo_EndFrame(false);
    }
}

//每轮最多两次发送尝试，不在网络任务内等待资源或对端
void eth_udp_video_poll(void)
{
    unsigned attempt;
    uint32_t now;
    if (!eth_execution_allowed())
        return;

    if (s_video.release_pending)
    {
        //本轮只推进归还，保留同一 token 直到源确认。
        (void)UdpVideo_Release();
        return;
    }
    if (s_video.state != UDP_VIDEO_RUNNING)
        return;

    for (attempt = 0U; attempt < UDP_VIDEO_ATTEMPTS; ++attempt)
    {
        uint16_t length;
        err_t result;
        now = sys_now();
        //租约超时优先于新分片，防止背压长期占用私有副本
        if (s_video.pinned && now - s_video.borrowed_ms >= UDP_VIDEO_LEASE_MS)
        {
            ++s_stats.frame_timeouts;
            UdpVideo_EndFrame(false);
            return;
        }
        //没有预算时不申请新帧，避免无谓占用源缓冲
        if (!UdpVideo_BudgetAvailable(now) || (!s_video.pinned && !UdpVideo_BeginFrame(now)))
            return;
        //格式化也消耗CPU时间，提交前再次检查借用期限
        length = UdpVideo_Format();
        now = sys_now();
        if (now - s_video.borrowed_ms >= UDP_VIDEO_LEASE_MS)
        {
            ++s_stats.frame_timeouts;
            UdpVideo_EndFrame(false);
            return;
        }

        if (s_video.retry_pending)
            ++s_stats.send_retries;
        UdpVideo_ChargeAttempt(now);
        result = eth_udp_tx_send(s_datagram, length);
        if (result != ERR_OK)
        {
            ++s_stats.send_errors;
            //仅对明确未接纳的ERR_MEM保留一次重试，其余失败结束该帧
            if (result == ERR_MEM && !s_video.retry_pending)
                s_video.retry_pending = true;
            else
                UdpVideo_EndFrame(false);
            return;
        }
        s_video.retry_pending = false;
        ++s_stats.datagrams_sent;
        s_stats.bytes_sent += length;
        //只有本机发送接口接纳后才前进偏移，不代表PC已收到
        s_video.offset += length - UDP_VIDEO_HEADER_SIZE;
        if (s_video.offset == s_video.frame.length)
        {
            UdpVideo_EndFrame(true);
            return;
        }
    }
}

//只计算下一次有用推进的等待，不改发送状态或重新借帧
uint32_t eth_udp_video_wait_ms(uint32_t maximum_ms)
{
    uint32_t elapsed;
    uint32_t wait_ms;
    uint32_t now;
    if (!eth_execution_allowed() || s_video.state != UDP_VIDEO_RUNNING ||
        !s_video.pinned || s_video.release_pending || maximum_ms == 0U)
        return maximum_ms;

    now = sys_now();
    //预算窗口和帧借用截止取较早者，避免默认10ms轮询拖慢分片
    elapsed = now - s_attempt_ms[s_attempt_next];
    wait_ms = s_attempt_history_full && elapsed < UDP_VIDEO_WINDOW_MS ?
        UDP_VIDEO_WINDOW_MS - elapsed : 1U;
    elapsed = now - s_video.borrowed_ms;
    if (elapsed >= UDP_VIDEO_LEASE_MS)
        wait_ms = 1U;
    else if (wait_ms > UDP_VIDEO_LEASE_MS - elapsed)
        wait_ms = UDP_VIDEO_LEASE_MS - elapsed;
    //到期后至少让出一毫秒；消息通知仍可提前唤醒，不采用零等待忙轮询。
    return wait_ms < maximum_ms ? wait_ms : maximum_ms;
}

//先进入停止态禁止恢复，再终结尚未发送完的帧
void eth_udp_video_begin_stop(void)
{
    if (eth_execution_allowed() &&
        (s_video.state == UDP_VIDEO_PAUSED || s_video.state == UDP_VIDEO_RUNNING))
    {
        s_video.state = UDP_VIDEO_STOPPING;
        UdpVideo_EndFrame(false);
    }
}

//等私有视图归还后退休TX PCB，旧实例未退出前不能新建
err_t eth_udp_video_finish_stop(void)
{
    if (!eth_execution_allowed())
        return ERR_IF;
    if (s_video.state == UDP_VIDEO_IDLE)
        return ERR_OK;
    if (s_video.state != UDP_VIDEO_STOPPING)
        return ERR_INPROGRESS;
    if (s_video.pinned && UdpVideo_Release() != ERR_OK)
        return ERR_INPROGRESS;

    //源已不再被发送路径引用，此时可解除回调表和PCB
    eth_udp_tx_stop();
    s_video.source = (EthUdpVideoSource_t){0};
    s_video.state = UDP_VIDEO_IDLE;
    return ERR_OK;
}

//读取开机累计提交统计与当前借用状态
void eth_udp_video_get_statistics(EthUdpVideoStats_t *stats)
{
    if (eth_execution_allowed() && stats != NULL)
    {
        *stats = s_stats;
        stats->frame_pinned = s_video.pinned;
        stats->running = s_video.state == UDP_VIDEO_RUNNING;
    }
}
