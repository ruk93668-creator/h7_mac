//由 lwIP Raw API 的唯一拥有者串行调用本接口和统计查询。
#ifndef ETH_TCP_PORT_H
#define ETH_TCP_PORT_H

#include "lwip/netif.h"

#define ETH_TCP_QUEUE_BYTES 2920U

typedef enum
{
    ETH_TCP_SERVER = 0,
    ETH_TCP_CLIENT,
    ETH_TCP_ROLES
} EthTcpRole_t;

typedef enum
{
    ETH_TCP_IDLE = 0,
    ETH_TCP_CONNECTING,
    ETH_TCP_OPEN,
    ETH_TCP_DRAINING
} EthTcpState_t;

typedef struct
{
    //监听接入和主动连接分开占用角色，句柄只在对应代次内有效
    EthTcpRole_t role;
    //连接分配时更新，旧句柄不能操作新连接
    uint32_t generation;
} EthTcpHandle_t;

enum
{
    ETH_TCP_EVENT_OPEN = 1,
    ETH_TCP_EVENT_READ = 2,
    ETH_TCP_EVENT_ACK = 4,
    ETH_TCP_EVENT_FIN = 8,
    ETH_TCP_EVENT_CLOSED = 16
};

//在 TCP 轮询末尾交付事件位，回调不得递归轮询。
typedef void (*EthTcpEvent_t)(EthTcpHandle_t handle, unsigned events, void *arg);
//同一角色的开机累计与当前环占用快照，累计字节数允许自然回绕
typedef struct
{
    uint32_t opens;
    uint32_t closes;
    uint32_t errors;
    uint32_t timeouts;
    uint32_t rejected;
    uint32_t submitted;   //已复制到应用环的累计字节数
    uint32_t queued_lwip; //已复制到 lwIP 的累计字节数
    //对端确认的累计字节数
    uint32_t acked;
    //接收进应用环与应用读出的累计字节，窗口在读出后归还
    uint32_t received;
    uint32_t read;
    uint32_t send_full;
    uint32_t write_mem;
    uint32_t recv_full;
    uint32_t close_mem;
    uint32_t output_errors;
    //应用发送环待提交字节数
    uint16_t tx_pending;
    //应用尚未读出的接收环字节数
    uint16_t rx_pending;
    //已交给lwIP但仍待确认的字节数
    uint16_t unacked;
    uint16_t tx_peak;
    uint16_t rx_peak;
    uint16_t unacked_peak;
    //最近终结错误和当前连接状态，不表示底层TIME_WAIT是否已退休
    err_t last_error;
    EthTcpState_t state;
} EthTcpStats_t;

//无活动PCB时配置连接事件回调和空闲超时，单位ms，0禁用空闲策略。
//callback与arg不复制其指向对象，调用者保证所有连接退出前仍有效。
err_t eth_tcp_configure(EthTcpEvent_t callback, void *arg, uint32_t idle_timeout_ms);

//在当前IPv4地址上建立监听，netif须存续至监听和连接全部退休
err_t eth_tcp_server_start(struct netif *netif, uint16_t port);

//发起异步连接。ERR_OK 表示已发起，结果以 OPEN 或关闭事件为准。
err_t eth_tcp_client_connect(struct netif *netif, const ip4_addr_t *peer, uint16_t port);

//停止监听并立即终止现有连接；不等同于TIME_WAIT等全栈PCB已退休
void eth_tcp_stop(void);

//推进发送、关闭及超时，在网口轮询的同一上下文调用
void eth_tcp_poll(void);

//读取当前连接代次，连接重建后旧句柄失效
EthTcpHandle_t eth_tcp_handle(EthTcpRole_t role);

//读取连接状态，旧句柄返回空闲
EthTcpState_t eth_tcp_get_state(EthTcpHandle_t handle);

//允许当前连接在成功提交后继续发送，资源不足时保留重试间隔
#if defined(ETH_MJPEG_FAST_SEND_TEST)
err_t eth_tcp_enable_fast_send(EthTcpHandle_t handle);
#endif

//成功时同步复制整段，调用者可立即复用缓冲；ERR_MEM 时可重试整段。
//累计 ACK 通过独立事件和统计报告。
err_t eth_tcp_send(EthTcpHandle_t handle, const void *data, uint16_t length);

//复制可用数据并归还接收窗口，返回实际读取字节数
uint16_t eth_tcp_read(EthTcpHandle_t handle, void *data, uint16_t capacity);

//申请有序关闭，以 CLOSED 事件判定句柄关闭。
//该事件不代表 lwIP 的 TIME_WAIT PCB 已回收。
err_t eth_tcp_close(EthTcpHandle_t handle);

//立即终止有效连接
void eth_tcp_abort(EthTcpHandle_t handle);

//读取指定角色的计数快照
void eth_tcp_get_statistics(EthTcpRole_t role, EthTcpStats_t *stats);

//查询服务端是否已有监听PCB
int eth_tcp_listening(void);

//拒绝新连接并申请排空已有连接，只能由拥有者调用。
void eth_tcp_begin_stop(void);
//返回非零表示所属独占栈的 active/bound/listen/TIME_WAIT PCB 均已退休。
//该确认必须在继续推进 lwIP 定时器的同时轮询。
int eth_tcp_retired(void);

#endif
