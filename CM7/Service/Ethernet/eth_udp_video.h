#ifndef ETH_UDP_VIDEO_H
#define ETH_UDP_VIDEO_H

#include "lwip/err.h"
#include "lwip/ip4_addr.h"
#include <stdbool.h>
#include <stdint.h>

struct netif;

//固定头与负载总长小于以太网MTU对应的UDP有效负载上限
#define UDP_VIDEO_HEADER_SIZE       28U
#define UDP_VIDEO_MAX_DATAGRAM      1392U
#define UDP_VIDEO_MAX_JPEG_PAYLOAD  1364U
#define UDP_VIDEO_MAX_JPEG_SIZE     61440U

//数据源结果只描述私有视图借用，不代表网络交付
typedef enum
{
    ETH_UDP_VIDEO_ACQUIRED,    //本次取得 JPEG 视图及私有 token
    ETH_UDP_VIDEO_UNAVAILABLE, //尚无可用帧，可在后续轮询重试
    ETH_UDP_VIDEO_INVALID     //数据源拒绝本次申请
} EthUdpVideoAcquire_t;

typedef struct
{
    //单帧只读视图，数据由上层保持至匹配token归还
    const uint8_t *data; //JPEG 私有副本，仅借用期间可读
    uint16_t length;    //完整 JPEG 字节数
    uint32_t crc32;     //完整 JPEG 的 CRC-32/ISO-HDLC
    uint32_t offer_ms;  //Camera OFFER 保留的毫秒时间戳
} EthUdpVideoFrame_t;

typedef struct
{
    void *context; //由提供方持有，必须在整个会话期间有效
    //只有ACQUIRED交出有效视图和token，其他结果不取得所有权
    EthUdpVideoAcquire_t (*acquire)(void *context, EthUdpVideoFrame_t *frame, uint32_t *token);
    //只有 ERR_OK 确认归还，失败时仍由 UDP Video 保留原 token。
    err_t (*release)(void *context, uint32_t token);
} EthUdpVideoSource_t;

typedef struct
{
    uint32_t frames_sent;    //全部分片均由 lwIP 接纳的帧
    uint32_t frames_dropped; //取得视图后未完成发送的帧
    uint32_t datagrams_sent; //lwIP 接纳的分片数
    uint32_t bytes_sent;     //lwIP 接纳的应用数据字节数，含视频头
    uint32_t send_attempts;  //含失败的 UDP 发送尝试
    uint32_t send_retries;   //对明确未提交的分片再次尝试
    uint32_t send_errors;    //UDP 发送返回错误次数
    uint32_t frame_timeouts; //借用达到 250 ms 而中止的帧
    uint32_t source_errors;  //无效视图或数据源返回 INVALID
    uint32_t release_errors; //归还尝试失败次数
    bool frame_pinned;       //私有视图仍由本服务借用
    bool running;           //上层已开启本服务的发送准入
} EthUdpVideoStats_t;

//由 NetworkTask 串行调用。创建 TX PCB，按值复制 source，初始暂停。
err_t eth_udp_video_init(struct netif *netif, const ip4_addr_t *peer,
    uint16_t port, const EthUdpVideoSource_t *source);
//由 NetworkService 验证地址、ARP 与 NetworkFrames 准入后调用。
void eth_udp_video_resume(void);
//暂停新申请与发送，丢弃剩余分片并归还当前视图。
void eth_udp_video_pause(void);
//推进归还与限速发送，不等待网络或同步阻塞。
void eth_udp_video_poll(void);
//NetworkTask 查询下一发送或借用期限，返回不大于 maximum_ms 的等待毫秒数。
//不推进状态；上限非零且有待发送帧时至少返回 1 ms，暂停、停止及无帧时保留上限。
uint32_t eth_udp_video_wait_ms(uint32_t maximum_ms);

//停止后不再接受 resume。finish_stop 等待视图归还后退休 TX PCB。
void eth_udp_video_begin_stop(void);
err_t eth_udp_video_finish_stop(void);
//读取开机累计统计。发送成功只表示 lwIP 已接纳。
void eth_udp_video_get_statistics(EthUdpVideoStats_t *stats);

#endif
