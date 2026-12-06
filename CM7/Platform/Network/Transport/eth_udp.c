#include "../LwIP/eth_execution.h"
#include "eth_udp.h"
#include "lwip/udp.h"
#include "lwip/pbuf.h"

//接收通道只保留一个PCB，回调和上下文由调用者持有
static struct udp_pcb *s_udp;
static struct netif *s_interface;
static EthUdpReceive_t s_receive;
static void *s_arg;
static EthUdpStats_t s_stats;
//回调期间借出的接收暂存区，下一条数据报会覆盖
static uint8_t s_receive_data[ETH_UDP_MAX];

//复制并交付一条数据报，所有返回路径都归还接收pbuf
static void EthUdp_Receive(void *arg, struct udp_pcb *pcb, struct pbuf *packet,
    const ip_addr_t *ip, u16_t port)
{
    err_t result = ERR_VAL;
    uint16_t length = packet->tot_len;
    (void)arg;
    (void)pcb;

    //拒绝无效发送端，完整复制成功后才进入用户回调
    if (!port || ip_addr_isany(ip) || ip_addr_ismulticast(ip))
    {
        ++s_stats.peer_errors;
    }
    else if (length && length <= ETH_UDP_MAX &&
        pbuf_copy_partial(packet, s_receive_data, length, 0) == length)
    {
        result = s_receive(ip_2_ip4(ip), port, s_receive_data, length, s_arg);
        if (result == ERR_OK)
        {
            ++s_stats.rx_packets;
            s_stats.rx_bytes += length;
        }
        else if (result == ERR_MEM)
            ++s_stats.rx_no_memory;
        else
            ++s_stats.rx_invalid;
    }
    else
        ++s_stats.rx_invalid;
    if (result != ERR_OK)
        ++s_stats.rx_errors;
    //回调不得保留暂存区或pbuf引用，UDP接收不提供稍后重试
    pbuf_free(packet);
}

//绑定单个接收端口，成功后才登记回调和借用上下文
err_t eth_udp_start(struct netif *netif, uint16_t port, EthUdpReceive_t receive, void *arg)
{
    if (!eth_execution_allowed())
        return ERR_IF;

    err_t result;
    if (!netif || !port || !receive)
        return ERR_ARG;
    if (s_udp)
        return ERR_USE;
    s_udp = udp_new_ip_type(IPADDR_TYPE_V4);
    if (!s_udp)
        return ERR_MEM;
    result = udp_bind(s_udp, IP_ADDR_ANY, port);
    //绑定失败立即回收本次PCB，不能留下半初始化通道
    if (result != ERR_OK)
    {
        udp_remove(s_udp);
        s_udp = NULL;
        return result;
    }
    s_interface = netif;
    s_receive = receive;
    s_arg = arg;
    ip_set_option(s_udp, SOF_BROADCAST);
    udp_bind_netif(s_udp, netif);
    udp_recv(s_udp, EthUdp_Receive, NULL);
    return ERR_OK;
}

//同步移除PCB并撤销接收路径，累计统计继续保留
void eth_udp_stop(void)
{
    if (!eth_execution_allowed())
        return;

    if (s_udp)
    {
        udp_remove(s_udp);
        s_udp = NULL;
    }
}

//把整条数据报复制到PBUF_RAM，提交结果不代表对端收到
err_t eth_udp_send(const ip4_addr_t *ip, uint16_t port, const void *data, uint16_t length)
{
    if (!eth_execution_allowed())
        return ERR_IF;

    struct pbuf *packet;
    err_t result;
    if (!ip || ip4_addr_isany(ip) || !port || !data || !length || length > ETH_UDP_MAX)
    {
        ++s_stats.tx_errors;
        return ERR_ARG;
    }
    if (!s_udp || !netif_is_link_up(s_interface) || !netif_is_up(s_interface) ||
        ip4_addr_isany(netif_ip4_addr(s_interface)))
    {
        ++s_stats.tx_errors;
        return ERR_RTE;
    }
    //协议栈只持有副本，函数返回后调用者可复用原数据
    packet = pbuf_alloc(PBUF_TRANSPORT, length, PBUF_RAM);
    if (!packet)
        result = ERR_MEM;
    else
    {
        result = pbuf_take(packet, data, length);
        if (result == ERR_OK)
            result = udp_sendto_if(s_udp, packet, ip, port, s_interface);
        //只释放本地引用，ARP等内部排队引用由lwIP管理
        pbuf_free(packet);
    }
    if (result == ERR_OK)
    {
        ++s_stats.tx_packets;
        s_stats.tx_bytes += length;
    }
    else
    {
        ++s_stats.tx_errors;
        if (result == ERR_MEM)
            ++s_stats.tx_no_memory;
    }
    return result;
}

void eth_udp_get_statistics(EthUdpStats_t *stats)
{
    if (!eth_execution_allowed())
        return;

    if (stats != NULL)
        *stats = s_stats;
}
