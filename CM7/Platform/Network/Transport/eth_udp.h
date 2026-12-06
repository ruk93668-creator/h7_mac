//单实例UDP接收/发送通道，pbuf与用户数据采用复制隔离
#ifndef ETH_UDP_PORT_H
#define ETH_UDP_PORT_H

#include "lwip/netif.h"

#define ETH_UDP_MAX 1472U

typedef struct
{
    //发送计数只表示lwIP接纳，接收计数只包含回调接纳的数据报
    uint32_t tx_packets, tx_bytes, tx_errors, tx_no_memory;
    uint32_t rx_packets, rx_bytes, rx_errors, rx_invalid, rx_no_memory, peer_errors;
} EthUdpStats_t;

//数据和地址只在回调期间借用；返回错误则记录丢弃原因，不保留重试。
//回调沿用唯一lwIP拥有者上下文，不得等待其他任务归还暂存区。
typedef err_t (*EthUdpReceive_t)(const ip4_addr_t *ip, uint16_t port,
    const uint8_t *data, uint16_t length, void *arg);

//在拥有 lwIP Raw API 的上下文绑定端口，netif 和回调参数须保持有效至停止。
err_t eth_udp_start(struct netif *netif, uint16_t port, EthUdpReceive_t receive, void *arg);
//同步撤销 PCB 和接收回调，由同一拥有者调用。
void eth_udp_stop(void);
//同步复制length字节，函数返回后不再借用data。
//ERR_OK只表示lwIP接纳，不保证对端收到或按序交付。
err_t eth_udp_send(const ip4_addr_t *ip, uint16_t port, const void *data, uint16_t length);
//由同一拥有者获取累计统计，空输出指针不执行写入。
void eth_udp_get_statistics(EthUdpStats_t *stats);

#endif
