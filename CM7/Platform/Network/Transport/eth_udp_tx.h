//单一单播对端的 Ethernet UDP 发送通道，由 NetworkTask 独占。
#ifndef ETH_UDP_TX_H
#define ETH_UDP_TX_H

#include "lwip/netif.h"

#define ETH_UDP_TX_MAX_PAYLOAD 1392U

typedef struct
{
    uint32_t tx_packets;   //lwIP 已接受的数据报数
    uint32_t tx_bytes;     //lwIP 已接受的 UDP Payload 字节数
    uint32_t tx_errors;    //参数、就绪或提交失败的数据报数
    uint32_t tx_no_memory; //数据报 PBUF 分配或复制内存不足次数
    uint32_t tx_busy;      //已解析直连路径中 MAC 返回忙的次数
    uint32_t arp_queries;  //应用启动的 ARP 解析次数
    uint32_t arp_errors;   //应用 ARP 查询返回失败次数
} EthUdpTxStats_t;

//唯一拥有者启动独立IPv4 PCB并申请本地临时端口，禁止ISR调用。
//按值保存对端，netif借用至stop；ERR_OK后仍须等待peer_ready。
err_t eth_udp_tx_start(struct netif *netif, const ip4_addr_t *peer, uint16_t port);
//有效直连且 ARP 已解析返回 ERR_OK，待解析返回 ERR_INPROGRESS。
//链路或地址不可用时返回 ERR_RTE 并清除探测节奏，由 NetworkTask 继续轮询。
err_t eth_udp_tx_peer_ready(void);
//同步复制UDP Payload到PBUF_RAM，未解析时不分配PBUF或启动查询。
//ERR_MEM 表示未提交。ERR_OK 仅表示 lwIP 接受，调用者可立即复用 data。
err_t eth_udp_tx_send(const void *data, uint16_t length);
//同一拥有者同步移除PCB，允许重复调用；累计统计保留，不销毁netif。
//上层须先停止新分片和归还私有帧视图，再确认整个网络实例退休。
void eth_udp_tx_stop(void);
//同一拥有者读取累计统计，空指针时不写入。
void eth_udp_tx_get_statistics(EthUdpTxStats_t *stats);

#endif
