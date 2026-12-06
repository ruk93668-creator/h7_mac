//HTTP 服务的初始化、轮询和状态查询在同一 lwIP Raw API 上下文串行执行。
#ifndef ETH_HTTP_H
#define ETH_HTTP_H

#include "eth_mjpeg.h"
#include "eth_transport.h"

#define ETH_HTTP_REQUEST_MAX 512U

typedef struct
{
    uint32_t sessions;//已接受的HTTP连接数
    uint32_t requests;//已收到完整头部的请求数
    uint32_t home;//首页请求数
    uint32_t health;//健康检查请求数
    uint32_t streams;//MJPEG流请求数
    uint32_t favicon;//图标请求数
    uint32_t bad_request;//语法错误请求数
    uint32_t method_rejected;//不支持的方法请求数
    uint32_t not_found;//未知路径请求数
    uint32_t headers_too_large;//头部超过接收缓冲的次数
    uint32_t request_timeout;//等待完整请求头超时的次数
    uint32_t peer_fin;//收到对端FIN的次数
    uint32_t closed;//已确认退出的连接数
    uint32_t connection_errors;//连接退出时报告TCP错误的次数
    //响应提交时发送环空间不足的次数
    uint32_t response_busy;
    uint32_t response_errors;//响应格式化或发送失败次数
    uint32_t extra_rx;//首个请求头之后继续消费的接收字节数
    EthMjpegState_t stream_state;//当前或最近一次MJPEG流状态
    //MJPEG发送和整帧确认计数
    EthMjpegStats_t stream;
} EthHttpStats_t;

//借用已初始化的 network 和静态帧表，表及数据须在整个服务期间有效。
//周期单位 ms。ERR_OK 表示接受配置，监听由 Transport 轮询建立。
err_t eth_http_init(
    EthNetwork_t *network,
    const EthMjpegFrame_t *frames,
    uint16_t frame_count,
    uint16_t frame_period_ms
);

//在 Network 和 Transport 轮询后推进请求解析、响应提交和清理。
void eth_http_poll(void);

//复制 source 回调表并借用 context。周期与返回值含义同静态初始化。
err_t eth_http_init_source(
    EthNetwork_t *network,
    const EthMjpegSource_t *source,
    uint16_t frame_period_ms
);

//初始化后设置，供后续MJPEG连接选择提交节奏
#if defined(ETH_MJPEG_FAST_SEND_TEST)
void eth_http_set_stream_fast_send(int enabled);
#endif

//在服务上下文读取请求和流的计数快照，空输出指针无操作。
void eth_http_get_statistics(EthHttpStats_t *stats);

//关闭新帧准入并归还当前 JPEG 私有租约，Transport 负责连接排空。
void eth_http_begin_stop(void);
//Transport 全部退休后解除旧服务配置；否则返回 ERR_INPROGRESS。
err_t eth_http_finish_stop(void);

//唯一 Raw API 拥有者读取：只有实际打开的 MJPEG 连接才返回 1。
//用于撤销已断开客户端的帧需求，不借出连接或帧指针。
int eth_http_stream_active(void);

#endif
