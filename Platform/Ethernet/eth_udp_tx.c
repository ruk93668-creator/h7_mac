#include "eth_udp_tx.h"
#include "eth_execution.h"
#include "lwip/etharp.h"
#include "lwip/pbuf.h"
#include "lwip/sys.h"
#include "lwip/udp.h"
#include <stdbool.h>

//lwIP 2.2.1 的 pending ARP 每秒推进，五个 tick 后过期。
//公开 API 只能查到稳定映射。查询之间保留完整的 pending 生命周期。
#define ETH_UDP_TX_ARP_QUERY_MS (6U * ARP_TMR_INTERVAL)

static struct
{
    struct udp_pcb *pcb;
    struct netif *netif;
    ip4_addr_t peer;
    uint16_t port;
    uint32_t probe_tick;
    uint32_t local_ip;
    uint32_t local_mask;
    bool probed;
} s_tx;

static EthUdpTxStats_t s_stats;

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

static bool EthUdpTx_ArpResolved(void)
{
    struct eth_addr *ethernet;
    const ip4_addr_t *resolved;
    return etharp_find_addr(s_tx.netif, &s_tx.peer, &ethernet, &resolved) >= 0;
}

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
    result = udp_bind(pcb, IP_ADDR_ANY, 0U);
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
    if (local != s_tx.local_ip || mask != s_tx.local_mask)
    {
        s_tx.probed = false;
        s_tx.local_ip = local;
        s_tx.local_mask = mask;
    }
    if (EthUdpTx_ArpResolved())
        return ERR_OK;
    now = sys_now();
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

static err_t EthUdpTx_Submit(const void *data, uint16_t length)
{
    struct pbuf *packet = pbuf_alloc(PBUF_TRANSPORT, length, PBUF_RAM);
    err_t result;
    if (packet == NULL)
    {
        ++s_stats.tx_no_memory;
        return ERR_MEM;
    }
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
    pbuf_free(packet);
    return result;
}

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
