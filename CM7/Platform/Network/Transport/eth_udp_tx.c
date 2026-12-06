#include "eth_udp_tx.h"
#include "../LwIP/eth_execution.h"
#include "lwip/etharp.h"
#include "lwip/pbuf.h"
#include "lwip/sys.h"
#include "lwip/udp.h"
#include <stdbool.h>

//lwIP 2.2.1 的 pending ARP 每秒推进，五个 tick 后过期。
//公开 API 只能查到稳定映射。查询之间保留完整的 pending 生命周期。
#define ETH_UDP_TX_ARP_QUERY_MS (6U * ARP_TMR_INTERVAL)

//独立TX通道按值保存目标，netif借用到停止完成
static struct
{
    struct udp_pcb *pcb;
    struct netif *netif;
    ip4_addr_t peer;
    uint16_t port;
    uint32_t probe_tick;
    //ARP探测对应的本地地址身份，地址变化后重新建立解析节奏
    uint32_t local_ip;
    uint32_t local_mask;
    bool probed;
} s_tx;

static EthUdpTxStats_t s_stats;

//只允许当前有效接口上的直连单播对端，不经过网关转发
static bool EthUdpTx_RouteUsable(void)
{
    uint32_t local, peer, mask, host;
    if (!netif_is_up(s_tx.netif) || !netif_is_link_up(s_tx.netif))
        return false;
    local = ip4_addr_get_u32(netif_ip4_addr(s_tx.netif));
    mask = ip4_addr_get_u32(netif_ip4_netmask(s_tx.netif));
    peer = ip4_addr_get_u32(&s_tx.peer);
    host = peer & ~mask;
    return local != 0U && mask != 0U && local != peer && host != 0U &&
        host != ~mask && (local & mask) == (peer & mask);
}

//仅稳定ARP映射才允许提交视频数据，pending状态不算就绪
static bool EthUdpTx_ArpResolved(void)
{
    struct eth_addr *ethernet;
    const ip4_addr_t *resolved;
    return etharp_find_addr(s_tx.netif, &s_tx.peer, &ethernet, &resolved) >= 0;
}

//创建独立IPv4发送PCB，不与UDP Echo共用接收通道
err_t eth_udp_tx_start(struct netif *netif, const ip4_addr_t *peer, uint16_t port)
{
    struct udp_pcb *pcb;
    uint32_t first_octet;
    err_t result;
    if (!eth_execution_allowed())
        return ERR_IF;
    if (netif == NULL || peer == NULL || port == 0U)
        return ERR_ARG;
    first_octet = lwip_ntohl(ip4_addr_get_u32(peer)) >> 24;
    if (first_octet == 0U || first_octet == 127U || first_octet >= 224U)
        return ERR_ARG;
    if (s_tx.pcb != NULL)
        return ERR_USE;
    pcb = udp_new_ip_type(IPADDR_TYPE_V4);
    if (pcb == NULL)
        return ERR_MEM;
    //显式分配本地临时端口，发送重试不再隐式触发端口分配
    result = udp_bind(pcb, IP_ADDR_ANY, 0U);
    //本次绑定未完成即回收PCB，旧实例不得被覆盖
    if (result != ERR_OK)
    {
        udp_remove(pcb);
        return result;
    }
    udp_bind_netif(pcb, netif);
    s_tx.pcb = pcb;
    s_tx.netif = netif;
    s_tx.peer = *peer;
    s_tx.port = port;
    s_tx.probed = false;
    return ERR_OK;
}

//异步推进ARP准入，只查询或发起无载荷探测，不等待应答
err_t eth_udp_tx_peer_ready(void)
{
    uint32_t now, local, mask;
    if (!eth_execution_allowed() || s_tx.pcb == NULL)
        return ERR_IF;
    if (!EthUdpTx_RouteUsable())
    {
        s_tx.probed = false;
        return ERR_RTE;
    }
    local = ip4_addr_get_u32(netif_ip4_addr(s_tx.netif));
    mask = ip4_addr_get_u32(netif_ip4_netmask(s_tx.netif));
    //本地地址身份改变后，旧探测窗口不能限制新地址解析
    if (local != s_tx.local_ip || mask != s_tx.local_mask)
    {
        s_tx.probed = false;
        s_tx.local_ip = local;
        s_tx.local_mask = mask;
    }
    if (EthUdpTx_ArpResolved())
        return ERR_OK;
    now = sys_now();
    //保留lwIP pending重试窗口，避免每轮查询重复发出ARP请求
    if (!s_tx.probed || (uint32_t)(now - s_tx.probe_tick) >= ETH_UDP_TX_ARP_QUERY_MS)
    {
        s_tx.probed = true;
        s_tx.probe_tick = now;
        ++s_stats.arp_queries;
        //NULL 不挂载数据包，后续 pending 重试由 lwIP 定时器执行。
        if (etharp_query(s_tx.netif, &s_tx.peer, NULL) != ERR_OK)
            ++s_stats.arp_errors;
    }
    return ERR_INPROGRESS;
}

//用协议栈自有副本提交一条数据报，原JPEG缓冲不会被lwIP借用
static err_t EthUdpTx_Submit(const void *data, uint16_t length)
{
    struct pbuf *packet = pbuf_alloc(PBUF_TRANSPORT, length, PBUF_RAM);
    err_t result;
    if (packet == NULL)
    {
        ++s_stats.tx_no_memory;
        return ERR_MEM;
    }
    //只有完整复制成功才发送，失败时调用者仍持有原数据
    result = pbuf_take(packet, data, length);
    if (result == ERR_OK)
    {
        result = udp_sendto_if(s_tx.pcb, packet, &s_tx.peer, s_tx.port, s_tx.netif);
        //已绑定端口且头部空间充足。直连 ARP 路径的 ERR_MEM 来自 MAC 忙。
        if (result == ERR_MEM)
            ++s_stats.tx_busy;
    }
    else if (result == ERR_MEM)
        ++s_stats.tx_no_memory;
    //释放本次本地引用，不等待DMA；内部持有的引用由lwIP退休
    pbuf_free(packet);
    return result;
}

//校验数据与当前路由，未解析时拒绝提交并交给上层后续轮询
err_t eth_udp_tx_send(const void *data, uint16_t length)
{
    err_t result;
    if (!eth_execution_allowed())
        return ERR_IF;
    if (data == NULL || length == 0U || length > ETH_UDP_TX_MAX_PAYLOAD)
        result = ERR_ARG;
    else if (s_tx.pcb == NULL || !EthUdpTx_RouteUsable())
        result = ERR_RTE;
    else if (!EthUdpTx_ArpResolved())
        result = ERR_INPROGRESS;
    else
        result = EthUdpTx_Submit(data, length);
    if (result == ERR_OK)
    {
        ++s_stats.tx_packets;
        s_stats.tx_bytes += length;
    }
    else
        ++s_stats.tx_errors;
    return result;
}

//同步退休TX PCB，不销毁netif，也不清除累计统计
void eth_udp_tx_stop(void)
{
    if (!eth_execution_allowed() || s_tx.pcb == NULL)
        return;
    udp_remove(s_tx.pcb);
    s_tx.pcb = NULL;
    s_tx.netif = NULL;
}

void eth_udp_tx_get_statistics(EthUdpTxStats_t *stats)
{
    if (eth_execution_allowed() && stats != NULL)
        *stats = s_stats;
}
