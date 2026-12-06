//TCP 监听端和主动端各保留一条连接，使用角色和代次隔离旧句柄。
#include "eth_tcp.h"
#include "../LwIP/eth_execution.h"
#include "lwip/tcp.h"
#include "lwip/priv/tcp_priv.h"
#include "lwip/sys.h"
#include <string.h>

#define ETH_TCP_RETRY_MS 20U
#define ETH_TCP_CONNECT_MS 10000U
#define ETH_TCP_CLOSE_MS 5000U

typedef struct
{
    //PCB由本角色持有，错误回调时lwIP已释放，不再解引用
    struct tcp_pcb *pcb;
    //应用尚未读取的数据保存在本地接收环，读出后才归还接收窗口
    uint8_t rx[ETH_TCP_QUEUE_BYTES];
    //待复制给 lwIP 的应用发送环。
    uint8_t tx[ETH_TCP_QUEUE_BYTES];
    uint16_t rx_head;
    uint16_t tx_head;
    uint32_t generation;
    uint32_t activity;
    //连接或排空的截止时间，以及允许再次尝试发送的时间。
    uint32_t deadline;
    uint32_t attempt;
    //事件位由回调累计，仅在eth_tcp_poll末尾通知上层
    unsigned events;
    uint8_t peer_fin;
    uint8_t output_pending;
    uint8_t fast_send;
    EthTcpStats_t stats;
} EthTcpConnection_t;

static struct tcp_pcb *s_listener;
static EthTcpConnection_t s_connections[ETH_TCP_ROLES];
static EthTcpEvent_t s_notify;
static void *s_notify_arg;
static uint32_t s_idle_ms;

//按半个无符号时钟周期判断截止时间，允许毫秒计数自然回绕
static int EthTcp_Due(uint32_t now, uint32_t due)
{
    return (uint32_t)(now - due) < UINT32_C(0x80000000);
}

//按角色和代次查找连接
static EthTcpConnection_t *EthTcp_Connection(EthTcpHandle_t handle)
{
    if ((unsigned)handle.role >= ETH_TCP_ROLES ||
        s_connections[handle.role].generation != handle.generation)
        return NULL;
    return &s_connections[handle.role];
}

//PCB退出后清除本地排队与句柄状态，保留累计诊断并发布关闭事件
static void EthTcp_Clear(EthTcpConnection_t *connection, err_t error)
{
    connection->pcb = NULL;
    connection->stats.state = ETH_TCP_IDLE;
    connection->stats.tx_pending = 0U;
    connection->stats.rx_pending = 0U;
    connection->stats.unacked = 0U;
    connection->stats.last_error = error;
    connection->rx_head = 0U;
    connection->tx_head = 0U;
    connection->peer_fin = 0U;
    connection->output_pending = 0U;
    ++connection->stats.closes;
    if (error != ERR_OK)
        ++connection->stats.errors;
    connection->events |= ETH_TCP_EVENT_CLOSED;
}

static void EthTcp_Error(void *arg, err_t error)
{
    //错误回调进入时旧 PCB 已失效
    EthTcp_Clear(arg, error);
}

//把接收pbuf复制到应用环，资源不足则交回lwIP保留并稍后重投
static err_t EthTcp_Receive(void *arg, struct tcp_pcb *pcb, struct pbuf *packet, err_t error)
{
    EthTcpConnection_t *connection = arg;
    uint16_t tail;
    uint16_t first;
    uint16_t length;
    (void)pcb;

    if (error != ERR_OK)
        return error;
    connection->activity = sys_now();
    //空pbuf表示对端FIN，先记录关闭期限，已有应用数据仍需排空
    if (!packet)
    {
        connection->peer_fin = 1U;
        connection->events |= ETH_TCP_EVENT_FIN;
        connection->deadline = connection->activity + ETH_TCP_CLOSE_MS;
        return ERR_OK;
    }
    length = packet->tot_len;
    if (length > ETH_TCP_QUEUE_BYTES - connection->stats.rx_pending)
    {
        ++connection->stats.recv_full;
        return ERR_MEM; //由 lwIP 保留 pbuf，稍后重新交付。
    }
    //跨环尾分成两次复制，完整复制后才提交接收计数
    tail = (uint16_t)((connection->rx_head + connection->stats.rx_pending) % ETH_TCP_QUEUE_BYTES);
    first = (uint16_t)(ETH_TCP_QUEUE_BYTES - tail);
    if (first > length)
        first = length;
    if (pbuf_copy_partial(packet, connection->rx + tail, first, 0U) != first ||
        pbuf_copy_partial(packet, connection->rx, (uint16_t)(length - first), first) != length - first)
        return ERR_MEM;
    connection->stats.rx_pending += length;
    if (connection->stats.rx_pending > connection->stats.rx_peak)
        connection->stats.rx_peak = connection->stats.rx_pending;
    connection->stats.received += length;
    connection->events |= ETH_TCP_EVENT_READ;
    //本地已取得完整副本，释放pbuf；窗口在应用真正read后归还
    pbuf_free(packet);
    return ERR_OK;
}

//累计对端确认，应用发送环空间已在 tcp_write 复制成功时归还。
static err_t EthTcp_Sent(void *arg, struct tcp_pcb *pcb, u16_t length)
{
    EthTcpConnection_t *connection = arg;
    (void)pcb;
    if (length > connection->stats.unacked)
        length = connection->stats.unacked;
    connection->stats.unacked -= length;
    connection->stats.acked += length;
    connection->activity = sys_now();
    connection->attempt = connection->activity;
    connection->events |= ETH_TCP_EVENT_ACK;
    return ERR_OK;
}

//由lwIP定时回调允许下一轮重试，本回调不递归执行发送
static err_t EthTcp_RawPoll(void *arg, struct tcp_pcb *pcb)
{
    EthTcpConnection_t *connection = arg;
    (void)pcb;
    connection->attempt = sys_now();
    return ERR_OK;
}

//统一绑定或撤销PCB回调，终止前避免回调再次访问旧角色状态
static void EthTcp_Callbacks(EthTcpConnection_t *connection, int attach)
{
    struct tcp_pcb *pcb = connection->pcb;
    tcp_arg(pcb, attach ? connection : NULL);
    tcp_recv(pcb, attach ? EthTcp_Receive : NULL);
    tcp_sent(pcb, attach ? EthTcp_Sent : NULL);
    tcp_err(pcb, attach ? EthTcp_Error : NULL);
    tcp_poll(pcb, attach ? EthTcp_RawPoll : NULL, 2U);
}

//撤销回调后立即中止PCB，再清理应用状态，防止重复终结
static void EthTcp_Abort(EthTcpConnection_t *connection, err_t error)
{
    if (connection->pcb)
    {
        EthTcp_Callbacks(connection, 0);
        tcp_abort(connection->pcb);
        EthTcp_Clear(connection, error);
    }
}

//分配新连接并更新代次，清除前一连接的发送策略
static void EthTcp_Assign(EthTcpConnection_t *connection, struct tcp_pcb *pcb, EthTcpState_t state)
{
    connection->pcb = pcb;
    connection->fast_send = 0U;
    ++connection->generation;
    if (!connection->generation)
        ++connection->generation;
    connection->stats.state = state;
    connection->stats.last_error = ERR_OK;
    connection->activity = sys_now();
    connection->attempt = connection->activity;
    connection->deadline = connection->activity + ETH_TCP_CONNECT_MS;
    connection->events = 0U;
    EthTcp_Callbacks(connection, 1);
}

//确认连接建立，OPEN事件随后由统一轮询交付
static void EthTcp_Opened(EthTcpConnection_t *connection)
{
    connection->stats.state = ETH_TCP_OPEN;
    connection->activity = sys_now();
    ++connection->stats.opens;
    connection->events |= ETH_TCP_EVENT_OPEN;
}

//主动连接完成回调，仅成功时改变角色连接状态
static err_t EthTcp_Connected(void *arg, struct tcp_pcb *pcb, err_t error)
{
    (void)pcb;
    if (error == ERR_OK)
        EthTcp_Opened(arg);
    return error;
}

//服务端只接纳一个活动连接，额外连接立即中止并返回ERR_ABRT
static err_t EthTcp_Accept(void *arg, struct tcp_pcb *pcb, err_t error)
{
    EthTcpConnection_t *connection = &s_connections[ETH_TCP_SERVER];
    (void)arg;
    if (error != ERR_OK || !pcb)
        return error;
    if (connection->pcb)
    {
        ++connection->stats.rejected;
        tcp_abort(pcb);
        return ERR_ABRT;
    }
    EthTcp_Assign(connection, pcb, ETH_TCP_OPEN);
    EthTcp_Opened(connection);
    return ERR_OK;
}

//在无活动PCB时登记事件接收端，arg由调用者保持到连接退出
err_t eth_tcp_configure(EthTcpEvent_t callback, void *arg, uint32_t idle_timeout_ms)
{
    if (!eth_execution_allowed())
        return ERR_IF;

    if (s_listener || s_connections[ETH_TCP_SERVER].pcb || s_connections[ETH_TCP_CLIENT].pcb)
        return ERR_USE;
    //超时必须小于半个计数周期，0表示关闭空闲超时策略
    if (idle_timeout_ms >= UINT32_C(0x80000000))
        return ERR_ARG;
    s_notify = callback;
    s_notify_arg = arg;
    s_idle_ms = idle_timeout_ms;
    return ERR_OK;
}

//建立当前接口地址上的监听，绑定或监听失败回收本次PCB
err_t eth_tcp_server_start(struct netif *netif, uint16_t port)
{
    if (!eth_execution_allowed())
        return ERR_IF;

    struct tcp_pcb *pcb;
    err_t result;
    if (!netif || !port)
        return ERR_ARG;
    if (s_listener)
        return ERR_USE;
    pcb = tcp_new_ip_type(IPADDR_TYPE_V4);
    if (!pcb)
        return ERR_MEM;
    //链路恢复或地址变化后重新绑定监听，旧连接可能仍处于TIME_WAIT
#if SO_REUSE
    ip_set_option(pcb, SOF_REUSEADDR);
#endif
    tcp_bind_netif(pcb, netif);
    result = tcp_bind(pcb, netif_ip4_addr(netif), port);
    if (result == ERR_OK)
        s_listener = tcp_listen_with_backlog_and_err(pcb, 1U, &result);
    //转为监听PCB失败时原PCB仍归本层负责，不能留下半初始化对象
    if (!s_listener)
    {
        tcp_abort(pcb);
        return result;
    }
    tcp_accept(s_listener, EthTcp_Accept);
    return ERR_OK;
}

//发起异步连接并分配新代次，同步发起失败则立即退回空闲
err_t eth_tcp_client_connect(struct netif *netif, const ip4_addr_t *peer, uint16_t port)
{
    if (!eth_execution_allowed())
        return ERR_IF;

    struct tcp_pcb *pcb;
    err_t result;
    EthTcpConnection_t *connection = &s_connections[ETH_TCP_CLIENT];
    if (!netif || !peer || !port || ip4_addr_isany(peer))
        return ERR_ARG;
    if (connection->pcb)
        return ERR_ISCONN;
    pcb = tcp_new_ip_type(IPADDR_TYPE_V4);
    if (!pcb)
        return ERR_MEM;
    tcp_bind_netif(pcb, netif);
    EthTcp_Assign(connection, pcb, ETH_TCP_CONNECTING);
    result = tcp_connect(pcb, peer, port, EthTcp_Connected);
    if (result != ERR_OK)
        EthTcp_Abort(connection, result);
    return result;
}

//立即终止活动连接及监听，用于链路或地址失效后的端点撤销
void eth_tcp_stop(void)
{
    if (!eth_execution_allowed())
        return;

    unsigned role;
    for (role = 0; role < ETH_TCP_ROLES; ++role)
        EthTcp_Abort(&s_connections[role], ERR_RTE);
    if (s_listener)
    {
        tcp_close(s_listener);
        s_listener = NULL;
    }
}

//先处理截止时间和关闭，再尝试把一段连续环数据复制给 lwIP。
static void EthTcp_PollConnection(EthTcpConnection_t *connection, uint32_t now)
{
    EthTcpStats_t *stats = &connection->stats;
    struct tcp_pcb *pcb = connection->pcb;
    err_t result;
    uint16_t count;
    int retry = 0;

    if (!pcb)
        return;
    //连接尚未建立时只推进连接期限，不能发送应用数据
    if (stats->state == ETH_TCP_CONNECTING)
    {
        if (EthTcp_Due(now, connection->deadline))
        {
            ++stats->timeouts;
            EthTcp_Abort(connection, ERR_TIMEOUT);
        }
        return;
    }
    //排空或对端FIN使用关闭期限，普通连接按最近活动判断空闲
    if ((stats->state == ETH_TCP_DRAINING || connection->peer_fin) ?
        EthTcp_Due(now, connection->deadline) :
        (s_idle_ms && (uint32_t)(now - connection->activity) >= s_idle_ms))
    {
        ++stats->timeouts;
        EthTcp_Abort(connection, ERR_TIMEOUT);
        return;
    }
    if (!EthTcp_Due(now, connection->attempt))
        return;
    connection->attempt = now + ETH_TCP_RETRY_MS;
    //应用收发环和对端ACK都排空后才提交FIN关闭
    if ((stats->state == ETH_TCP_DRAINING || connection->peer_fin) &&
        !stats->tx_pending && !stats->unacked && !stats->rx_pending)
    {
        EthTcp_Callbacks(connection, 0);
        result = tcp_close(pcb);
        if (result == ERR_OK)
            EthTcp_Clear(connection, ERR_OK);
        else
        {
            //关闭失败时恢复回调，ERR_MEM留待后续重试
            EthTcp_Callbacks(connection, 1);
            if (result == ERR_MEM)
                ++stats->close_mem;
            else
                EthTcp_Abort(connection, result);
        }
        return;
    }
    //单次只提交连续环区、lwIP发送缓冲及MSS都容纳的一段
    count = stats->tx_pending;
    if (count > tcp_sndbuf(pcb))
        count = tcp_sndbuf(pcb);
    if (count > ETH_TCP_QUEUE_BYTES - connection->tx_head)
        count = (uint16_t)(ETH_TCP_QUEUE_BYTES - connection->tx_head);
    if (count > TCP_MSS)
        count = TCP_MSS;
    if (count && tcp_sndqueuelen(pcb) < TCP_SND_QUEUELEN)
    {
        result = tcp_write(pcb, connection->tx + connection->tx_head,
            count, TCP_WRITE_FLAG_COPY);
        if (result == ERR_OK)
        {
            //COPY成功即释放应用环空间，lwIP副本仍等待对端ACK
            connection->tx_head = (uint16_t)((connection->tx_head + count) % ETH_TCP_QUEUE_BYTES);
            stats->tx_pending -= count;
            stats->queued_lwip += count;
            stats->unacked += count;
            if (stats->unacked > stats->unacked_peak)
                stats->unacked_peak = stats->unacked;
            connection->output_pending = 1U;
        }
        else if (result == ERR_MEM)
        {
            ++stats->write_mem;
            retry = 1;
        }
        else
        {
            EthTcp_Abort(connection, result);
            return;
        }
    }
    else if (stats->tx_pending)
        retry = 1;
    //tcp_write接纳与实际输出分开，输出失败不再次复制同一段数据
    if (connection->output_pending)
    {
        result = tcp_output(pcb);
        if (result == ERR_OK)
            connection->output_pending = 0U;
        else
        {
            ++stats->output_errors;
            retry = 1;
        }
    }
    //成功提交后允许下一轮继续，发送缓冲或队列受限时保留重试间隔
    if (connection->fast_send && !retry &&
        stats->state == ETH_TCP_OPEN && !connection->peer_fin)
        connection->attempt = now;
}

//串行推进两种角色并合并事件，上层回调不可递归进入轮询
void eth_tcp_poll(void)
{
    if (!eth_execution_allowed())
        return;

    unsigned role;
    for (role = 0; role < ETH_TCP_ROLES; ++role)
    {
        EthTcpConnection_t *connection = &s_connections[role];
        unsigned events;
        EthTcp_PollConnection(connection, sys_now());
        //先取走并清空本轮事件，回调产生的新事件留给下一轮
        events = connection->events;
        connection->events = 0;
        if (events && s_notify)
            s_notify(eth_tcp_handle((EthTcpRole_t)role), events, s_notify_arg);
    }
}

EthTcpHandle_t eth_tcp_handle(EthTcpRole_t role)
{
    if (!eth_execution_allowed())
        return (EthTcpHandle_t){ETH_TCP_ROLES, 0U};

    EthTcpHandle_t handle;
    handle.role = role;
    handle.generation = (unsigned)role < ETH_TCP_ROLES ? s_connections[role].generation : 0U;
    return handle;
}

EthTcpState_t eth_tcp_get_state(EthTcpHandle_t handle)
{
    if (!eth_execution_allowed())
        return ETH_TCP_IDLE;

    EthTcpConnection_t *connection = EthTcp_Connection(handle);
    return connection ? connection->stats.state : ETH_TCP_IDLE;
}

#if defined(ETH_MJPEG_FAST_SEND_TEST)
err_t eth_tcp_enable_fast_send(EthTcpHandle_t handle)
{
    if (!eth_execution_allowed())
        return ERR_IF;

    EthTcpConnection_t *connection = EthTcp_Connection(handle);
    if (!connection || !connection->pcb || connection->stats.state != ETH_TCP_OPEN)
        return ERR_CONN;
    connection->fast_send = 1U;
    connection->attempt = sys_now();
    return ERR_OK;
}
#endif

//整段复制到应用发送环，容量不足时保持原数据和环状态不变
err_t eth_tcp_send(EthTcpHandle_t handle, const void *data, uint16_t length)
{
    if (!eth_execution_allowed())
        return ERR_IF;

    EthTcpConnection_t *connection = EthTcp_Connection(handle);
    uint16_t tail;
    uint16_t first;
    if (!data || !length || length > ETH_TCP_QUEUE_BYTES)
        return ERR_ARG;
    if (!connection || !connection->pcb || connection->stats.state != ETH_TCP_OPEN)
        return ERR_CONN;
    if (length > ETH_TCP_QUEUE_BYTES - connection->stats.tx_pending)
    {
        ++connection->stats.send_full;
        return ERR_MEM;
    }
    tail = (uint16_t)((connection->tx_head + connection->stats.tx_pending) % ETH_TCP_QUEUE_BYTES);
    first = (uint16_t)(ETH_TCP_QUEUE_BYTES - tail);
    if (first > length)
        first = length;
    //跨环尾时分两段复制，全部完成后统一提交待发送长度
    memcpy(connection->tx + tail, data, first);
    memcpy(connection->tx, (const uint8_t *)data + first, length - first);
    connection->stats.tx_pending += length;
    if (connection->stats.tx_pending > connection->stats.tx_peak)
        connection->stats.tx_peak = connection->stats.tx_pending;
    connection->stats.submitted += length;
    return ERR_OK;
}

//复制应用可读数据，只有实际读出的字节才归还TCP接收窗口
uint16_t eth_tcp_read(EthTcpHandle_t handle, void *data, uint16_t capacity)
{
    if (!eth_execution_allowed())
        return 0U;

    EthTcpConnection_t *connection = EthTcp_Connection(handle);
    uint16_t first;
    if (!connection || !connection->pcb || !data || !capacity)
        return 0U;
    if (capacity > connection->stats.rx_pending)
        capacity = connection->stats.rx_pending;
    first = (uint16_t)(ETH_TCP_QUEUE_BYTES - connection->rx_head);
    if (first > capacity)
        first = capacity;
    memcpy(data, connection->rx + connection->rx_head, first);
    memcpy((uint8_t *)data + first, connection->rx, capacity - first);
    connection->rx_head = (uint16_t)((connection->rx_head + capacity) % ETH_TCP_QUEUE_BYTES);
    connection->stats.rx_pending -= capacity;
    connection->stats.read += capacity;
    //接收窗口的归还与pbuf释放不同步，防止未消费数据无限流入
    if (capacity)
        tcp_recved(connection->pcb, capacity);
    return capacity;
}

//只提交有序关闭请求，后续轮询负责排空、超时和关闭事件
err_t eth_tcp_close(EthTcpHandle_t handle)
{
    if (!eth_execution_allowed())
        return ERR_IF;

    EthTcpConnection_t *connection = EthTcp_Connection(handle);
    if (!connection || !connection->pcb)
        return ERR_CONN;
    if (connection->stats.state == ETH_TCP_DRAINING)
        return ERR_ALREADY;
    if (connection->stats.state != ETH_TCP_OPEN)
        return ERR_INPROGRESS;
    //进入排空后send拒绝新数据，已有数据继续发送与等待ACK
    connection->stats.state = ETH_TCP_DRAINING;
    connection->deadline = sys_now() + ETH_TCP_CLOSE_MS;
    return ERR_OK;
}

void eth_tcp_abort(EthTcpHandle_t handle)
{
    if (!eth_execution_allowed())
        return;

    EthTcpConnection_t *connection = EthTcp_Connection(handle);
    if (connection)
        EthTcp_Abort(connection, ERR_ABRT);
}

void eth_tcp_get_statistics(EthTcpRole_t role, EthTcpStats_t *stats)
{
    if (!eth_execution_allowed())
        return;

    if (stats && (unsigned)role < ETH_TCP_ROLES)
        *stats = s_connections[role].stats;
}

int eth_tcp_listening(void)
{
    if (!eth_execution_allowed())
        return 0;

    return s_listener != NULL;
}

//先撤销监听，再取消未连通连接并让已连通连接进入有序关闭
void eth_tcp_begin_stop(void)
{
    unsigned role;
    if (!eth_execution_allowed())
        return;
    //监听关闭未成功时仍保留指针，下一轮继续确认而非伪造退休
    if (s_listener != NULL)
    {
        if (tcp_close(s_listener) != ERR_OK)
            return;
        s_listener = NULL;
    }
    for (role = 0U; role < ETH_TCP_ROLES; ++role)
    {
        EthTcpConnection_t *connection = &s_connections[role];
        if (connection->stats.state == ETH_TCP_CONNECTING)
            EthTcp_Abort(connection, ERR_ABRT);
        else if (connection->stats.state == ETH_TCP_OPEN)
            (void)eth_tcp_close(eth_tcp_handle((EthTcpRole_t)role));
    }
}

//同时核对本地句柄和lwIP全部PCB链，TIME_WAIT未退出仍不算退休
int eth_tcp_retired(void)
{
    return eth_execution_allowed() && s_listener == NULL &&
        s_connections[ETH_TCP_SERVER].pcb == NULL &&
        s_connections[ETH_TCP_CLIENT].pcb == NULL &&
        tcp_active_pcbs == NULL && tcp_tw_pcbs == NULL &&
        tcp_bound_pcbs == NULL && tcp_listen_pcbs.pcbs == NULL;
}
