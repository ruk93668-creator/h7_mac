//流状态只在 HTTP 所属的 Raw API 上下文推进。
#ifndef ETH_MJPEG_H
#define ETH_MJPEG_H

#include "eth_tcp.h"

typedef struct
{
    //有效的完整JPEG数据
    const uint8_t *data;
    //JPEG有效字节数
    uint16_t length;
    //该帧有效数据的CRC32
    uint32_t crc32;
} EthMjpegFrame_t;

typedef enum
{
    ETH_MJPEG_ACQUIRED,
    ETH_MJPEG_UNAVAILABLE,
    ETH_MJPEG_INVALID
} EthMjpegAcquire_t;

typedef struct
{
    void *context;//回调上下文由提供方保持至停止和最后一次归还
    //仅 ACQUIRED 交出可读的帧和租约，release 后不得访问帧数据。
    EthMjpegAcquire_t (*acquire)(void *context, EthMjpegFrame_t *frame, uint32_t *lease);
    void (*release)(void *context, uint32_t lease);
} EthMjpegSource_t;

typedef enum
{
    ETH_MJPEG_IDLE,
    ETH_MJPEG_RESPONSE_HEADER,
    ETH_MJPEG_FRAME_HEADER,
    ETH_MJPEG_FRAME_DATA,
    ETH_MJPEG_FRAME_TRAILER,
    ETH_MJPEG_WAIT_NEXT_FRAME,
    ETH_MJPEG_STOPPING,
    ETH_MJPEG_CLOSED,
    ETH_MJPEG_ERROR
} EthMjpegState_t;

typedef struct
{
    //完整提交到TCP发送环的帧数
    uint32_t frames_submitted;
    //收到整帧累计TCP确认的帧数
    uint32_t frames_completed;
    uint32_t bytes_submitted;//累计复制到TCP应用环的响应字节数
    uint32_t send_busy;//应用发送环空间不足的累计次数
    uint32_t send_errors;//提交失败或传输停滞的累计次数
    //因调度滞后或无可用帧跳过的次数
    uint32_t frame_skipped;
    //已确认帧率乘以1000
    uint32_t current_fps_milli;
    //从选帧到整帧确认的最大耗时，单位ms
    uint32_t max_send_latency_ms;
} EthMjpegStats_t;

typedef struct
{
    EthMjpegState_t state;//当前HTTP响应或分帧发送阶段
    EthMjpegStats_t stats;
    const EthMjpegFrame_t *frames;//借用的常驻静态帧表，动态源模式不使用
    const EthMjpegSource_t *source;//借用的动态帧源回调表
    EthMjpegFrame_t current;//当前只读视图；动态源受borrowed和lease保护
    uint32_t lease;//当前动态源借用的归还凭据
    uint32_t ack_base;//本响应开始时连接累计ACK值，按uint32_t回绕
    uint32_t submitted;//本响应已提交到应用环的累计字节数
    uint32_t frame_end;//当前帧尾在submitted计数域中的位置
    uint32_t frame_started;//当前帧取得时刻，用于统计确认耗时
    uint32_t next_frame;//下一选帧时隙，单位毫秒
    uint32_t fps_started;//本次帧率统计窗口的起点
    uint32_t fps_frames;//统计窗口内已收到帧尾ACK的帧数
    uint32_t last_progress;//最近提交或ACK前进的时刻
    uint32_t last_ack;//减去ack_base后的最近累计确认字节数
    uint32_t sequence;//已提交帧的序号，允许自然回绕
    uint32_t retry_due;//发送环背压后的最早重试时刻
    uint16_t count;//静态帧表元素数
    uint16_t period_ms;//选帧周期，调用者保证非零
    uint16_t offset;//当前阶段已复制到应用环的字节数
    uint16_t header_length;//当前分段头的有效字节数
    //已提交整帧，等待帧尾字节确认
    uint8_t waiting_ack;
    //当前仍持有私有帧租约
    uint8_t borrowed;
    char header[128];//当前帧的分段头，发送完前不得改写
} EthMjpeg_t;

//初次调用前清零 stream，由 HTTP 所在的同一上下文串行调用。
//period_ms 必须非零；轮询选帧前须提供常驻的有效帧数组和非零 count，或绑定动态帧源。
//ack_base 取当前连接已确认字节数，作为本轮视频响应的累计确认基准。
void eth_mjpeg_start(
    EthMjpeg_t *stream,
    const EthMjpegFrame_t *frames,
    uint16_t count,
    uint16_t period_ms,
    uint32_t now,
    uint32_t ack_base
);

//用 TCP 累计 ACK 判定整帧完成，源缓冲可能已经在复制后归还。
void eth_mjpeg_ack(EthMjpeg_t *stream, uint32_t now, uint32_t total_acked);

//尝试提交一段。发送环不足时保留偏移，并延迟重试。
void eth_mjpeg_poll(EthMjpeg_t *stream, EthTcpHandle_t handle, uint32_t now);

//在首帧获取前绑定动态帧源；回调表和上下文须有效至停止并归还租约。
void eth_mjpeg_set_source(EthMjpeg_t *stream, const EthMjpegSource_t *source);

//有租约时同步归还一次，随后提供方可复用缓冲。
void eth_mjpeg_release_frame(EthMjpeg_t *stream);

#endif
