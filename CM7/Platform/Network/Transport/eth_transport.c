#include "../LwIP/eth_execution.h"
#include "eth_transport.h"
#include "lwip/sys.h"

//单实例借用Network，停止完成前不能改绑其他接口
static EthNetwork_t *s_network;
//配置按值复制，回调函数和arg仍由调用者保证存续
static EthTransportConfig_t s_config;
static EthTransportStats_t s_stats;
static ip4_addr_t s_address;
static uint32_t s_service_tick, s_client_tick;
static uint8_t s_udp, s_server, s_client_wait;
static uint8_t s_stopping;

//校验配置并建立传输拥有关系，实际端点由就绪后的轮询启动
err_t eth_transport_init(EthNetwork_t *network, const EthTransportConfig_t *config)
{
    if (!eth_execution_allowed())
        return ERR_IF;

    err_t result;
    if (s_network)
        return ERR_USE;
    if (!network || !network->initialized || !config ||
        (config->udp_port && !config->udp_receive) ||
        (config->client_port && ip4_addr_isany(&config->client_ip)) ||
        (config->reconnect_ms && (config->reconnect_ms < 100U || config->reconnect_ms > 3600000U)))
        return ERR_ARG;
    //先确认TCP可重新配置，成功后才接纳新Network实例
    result = eth_tcp_configure(config->tcp_event, config->arg, config->idle_ms);
    if (result != ERR_OK)
        return result;
    s_config = *config;
    s_network = network;
    return ERR_OK;
}

//随地址和链路变化维护端点，停止期间只推进既有TCP排空
void eth_transport_poll(void)
{
    if (!eth_execution_allowed())
        return;

    struct netif *interface;
    uint32_t now;
    int ready;
    if (!s_network)
        return;
    //停止准入后不再进入下方端点创建或客户端重连路径
    if (s_stopping)
    {
        eth_tcp_begin_stop();
        eth_tcp_poll();
        return;
    }
    interface = &s_network->interface;
    now = sys_now();
    ready = netif_is_up(interface) && netif_is_link_up(interface) &&
        !ip4_addr_isany(netif_ip4_addr(interface));
    //旧地址上的会话不可跨地址复用，先退旧端点再按新地址重建
    if (s_stats.ready && (!ready || !ip4_addr_cmp(&s_address, netif_ip4_addr(interface))))
    {
        eth_udp_stop();
        eth_tcp_stop();
        s_udp = s_server = 0U;
        s_stats.ready = 0U;
        ++s_stats.link_lost;
    }
    eth_tcp_poll();
    if (!ready)
        return;
    if (!s_stats.ready)
    {
        s_stats.ready = 1U;
        s_address = *netif_ip4_addr(interface);
        ++s_stats.link_ready;
        s_service_tick = now - 1000U;
        s_client_wait = 0U;
    }
    //监听和UDP启动失败按秒重试，不在单轮中反复申请PCB
    if ((uint32_t)(now - s_service_tick) >= 1000U)
    {
        s_service_tick = now;
        if (s_config.udp_port && !s_udp)
        {
            s_stats.udp_start = eth_udp_start(interface, s_config.udp_port,
                s_config.udp_receive, s_config.arg);
            s_udp = (uint8_t)(s_stats.udp_start == ERR_OK);
        }
        if (s_config.listen_port && !s_server)
        {
            s_stats.server_start = eth_tcp_server_start(interface, s_config.listen_port);
            s_server = (uint8_t)(s_stats.server_start == ERR_OK);
        }
    }
    //客户端首次连接只尝试一次，非零reconnect_ms才允许后续重连
    if (s_config.client_port && eth_tcp_get_state(eth_tcp_handle(ETH_TCP_CLIENT)) == ETH_TCP_IDLE)
    {
        if (!s_client_wait)
        {
            ++s_stats.client_attempts;
            s_stats.client_start = eth_tcp_client_connect(interface, &s_config.client_ip,
                s_config.client_port);
            s_client_tick = now;
            s_client_wait = 1U;
        }
        else if (s_config.reconnect_ms && (uint32_t)(now - s_client_tick) >= s_config.reconnect_ms)
            s_client_wait = 0U;
    }
    else
        s_client_tick = now; //重连间隔从连接结束计算
}

//合并本层累计与底层快照，查询不推进连接状态
void eth_transport_get_statistics(EthTransportStats_t *stats)
{
    if (!eth_execution_allowed())
        return;

    unsigned role;
    if (!stats)
        return;
    *stats = s_stats;
    stats->listening = (uint8_t)eth_tcp_listening();
    for (role = 0U; role < ETH_TCP_ROLES; ++role)
    {
        eth_tcp_get_statistics((EthTcpRole_t)role, &stats->tcp[role]);
        if (stats->tcp[role].state != ETH_TCP_IDLE)
            ++stats->connections;
    }
    eth_udp_get_statistics(&stats->udp);
}

int eth_transport_ready(void)
{
    if (!eth_execution_allowed())
        return 0;

    return s_stats.ready != 0U;
}

//先关闭新端点准入，再撤销UDP并申请TCP有序排空
void eth_transport_begin_stop(void)
{
    if (!eth_execution_allowed() || s_network == NULL)
        return;
    s_stopping = 1U;
    s_stats.ready = 0U;
    eth_udp_stop();
    eth_tcp_begin_stop();
}

//确认全部TCP PCB含TIME_WAIT退休后，解除实例绑定
err_t eth_transport_finish_stop(void)
{
    if (!eth_execution_allowed())
        return ERR_IF;
    if (s_network == NULL)
        return ERR_OK;
    //关闭事件只代表应用句柄结束，协议栈定时器仍可能持有PCB
    if (!s_stopping || !eth_tcp_retired())
        return ERR_INPROGRESS;
    s_udp = 0U;
    s_server = 0U;
    s_client_wait = 0U;
    s_network = NULL;
    s_stopping = 0U;
    return ERR_OK;
}
