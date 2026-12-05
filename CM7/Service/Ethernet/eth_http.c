#include "eth_execution.h"
//解析单连接请求，由轮询上下文推进响应及 MJPEG 流。
#include "eth_http.h"
#include "lwip/sys.h"
#include <stdio.h>
#include <string.h>

typedef enum
{
    HTTP_IDLE,
    HTTP_REQUEST,
    HTTP_RESPONSE,
    HTTP_STREAM,
    HTTP_DRAIN
} HttpState_t;
enum
{
    HTTP_ROUTE_STREAM = 1000,
    HTTP_ROUTE_HEALTH,
    HTTP_FRAME_PERIOD_MIN_MS = 50,
    HTTP_FRAME_PERIOD_MAX_MS = 5000,
    HTTP_REQUEST_TIMEOUT_MS = 5000
};

static struct
{
    EthNetwork_t *network;
    const EthMjpegFrame_t *frames;
    EthMjpegSource_t source;
    EthTcpHandle_t handle;
    EthMjpeg_t mjpeg;
    EthHttpStats_t stats;
    HttpState_t state;
    unsigned events;
    uint32_t started;
    uint16_t count;
    uint16_t period;
    uint16_t used;
    uint16_t response_length;
#if defined(ETH_MJPEG_FAST_SEND_TEST)
    uint8_t stream_fast_send;
#endif
    char request[ETH_HTTP_REQUEST_MAX];
    char response[1024];
} s_http;

static const char s_home[] = "<!doctype html><html lang=en><meta charset=utf-8>"
    "<meta name=viewport content=\"width=device-width,initial-scale=1\">"
    "<link rel=icon href=\"data:,\"><title>STM32H747 Ethernet Camera</title>"
    "<h1>STM32H747 Ethernet Camera</h1><p>IPv4 %s | Connected</p>"
    "<img src=\"/stream.mjpg\" width=320 height=240 alt=\"MJPEG test stream\" "
    "onerror=\"if((this.n=this.n+1||1)&lt;=3)setTimeout(()=>{this.removeAttribute('src');this.src='/stream.mjpg'},500)\">";

//检查HTTP方法和字段名允许的单字节字符
static int EthHttp_Token(char ch)
{
    return (ch >= '0' && ch <= '9') || (ch >= 'A' && ch <= 'Z') ||
        (ch >= 'a' && ch <= 'z') || (ch && strchr("!#$%&'*+-.^_`|~", ch) != NULL);
}

//按已知范围比较完整关键字，不依赖接收区以零结尾
static int EthHttp_Equal(const char *text, size_t len, const char *word)
{
    return strlen(word) == len && memcmp(text, word, len) == 0;
}

//只在已收取范围内查找CRLF，末尾不足两字节时返回空
static const char *EthHttp_LineEnd(const char *p, const char *end)
{
    for (; end - p >= 2; ++p)
        if (p[0] == '\r' && p[1] == '\n')
            return p;
    return NULL;
}

//request 到 end 是完整请求头，end 指向末尾后一字节。返回路由或 HTTP 状态码。
static unsigned EthHttp_Parse(const char *request, const char *end)
{
    //先解析请求行，再逐行验证头字段，任何越界或语法错误均拒绝
    const char *line = EthHttp_LineEnd(request, end);
    const char *method, *path, *p, *next;
    if (!line)
        return 400U;
    //请求方法和路径分别以空格分隔，禁止空方法
    method = memchr(request, ' ', (size_t)(line - request));
    if (!method || method == request)
        return 400U;
    for (p = request; p < method; ++p)
        if (!EthHttp_Token(*p))
            return 400U;
    //只接受绝对路径以及HTTP/1.0或HTTP/1.1请求行
    path = memchr(method + 1, ' ', (size_t)(line - method - 1));
    if (!path || method[1] != '/' ||
        (!EthHttp_Equal(path + 1, (size_t)(line - path - 1), "HTTP/1.1") &&
         !EthHttp_Equal(path + 1, (size_t)(line - path - 1), "HTTP/1.0")))
        return 400U;
    //路径只开放本服务需要的字符，不处理转义或查询参数
    for (p = method + 1; p < path; ++p)
        if (!((*p >= '0' && *p <= '9') || (*p >= 'a' && *p <= 'z') ||
            (*p >= 'A' && *p <= 'Z') || *p == '/' || *p == '.' || *p == '-' || *p == '_'))
            return 400U;

    //逐行校验头字段，调用者已经确认末尾的空行。
    for (p = line + 2; p < end - 2; p = next + 2)
    {
        const char *colon;
        next = EthHttp_LineEnd(p, end);
        if (!next || next == p)
            return 400U;
        colon = p;
        while (colon < next && EthHttp_Token(*colon))
            ++colon;
        if (colon == p || colon == next || *colon != ':')
            return 400U;
        for (++colon; colon < next; ++colon)
            if (((unsigned char)*colon < 32U && *colon != '\t') || *colon == 127)
                return 400U;
    }
    //语法校验通过后分派GET路由，其他方法返回405
    if (!EthHttp_Equal(request, (size_t)(method - request), "GET"))
        return 405U;
    ++method;
    if (EthHttp_Equal(method, (size_t)(path - method), "/"))
        return 200U;
    if (EthHttp_Equal(method, (size_t)(path - method), "/stream.mjpg"))
        return HTTP_ROUTE_STREAM;
    if (EthHttp_Equal(method, (size_t)(path - method), "/health"))
        return HTTP_ROUTE_HEALTH;
    if (EthHttp_Equal(method, (size_t)(path - method), "/favicon.ico"))
        return 204U;
    return 404U;
}

//只接收当前服务端代次的事件，连接更新时先归还上一帧。
static void EthHttp_Event(EthTcpHandle_t handle, unsigned events, void *arg)
{
    (void)arg;
    //拒绝旧连接代次的迟到事件，不能影响当前流
    if (handle.role != ETH_TCP_SERVER || handle.generation != eth_tcp_handle(ETH_TCP_SERVER).generation)
        return;
    if (events & ETH_TCP_EVENT_OPEN)
    {
        eth_mjpeg_release_frame(&s_http.mjpeg);
        //新连接覆盖状态前先归还上一连接持有的私有帧
        s_http.handle = handle;
        s_http.events = 0U;
        s_http.used = 0U;
        s_http.started = sys_now();
        s_http.state = HTTP_REQUEST;
        s_http.mjpeg.state = ETH_MJPEG_IDLE;
        ++s_http.stats.sessions;
    }
    if (s_http.state != HTTP_IDLE && handle.generation == s_http.handle.generation)
        s_http.events |= events;
}

//登记80端口和连接回调，实际监听由Transport轮询建立
static err_t EthHttp_Init(EthNetwork_t *network, uint16_t frame_period_ms)
{
    EthTransportConfig_t config = {0};
    err_t result;
    if (frame_period_ms < HTTP_FRAME_PERIOD_MIN_MS || frame_period_ms > HTTP_FRAME_PERIOD_MAX_MS)
        return ERR_ARG;
    //此模式只登记HTTP服务端，不启用UDP Echo或主动TCP Client
    config.listen_port = 80U;
    config.tcp_event = EthHttp_Event;
    result = eth_transport_init(network, &config);
    if (result != ERR_OK)
        return result;
    s_http.network = network;
    s_http.period = frame_period_ms;
#if defined(ETH_MJPEG_FAST_SEND_TEST)
    s_http.stream_fast_send = 0U;
#endif
    return ERR_OK;
}

//绑定常驻静态帧表，初始化失败时不发布新的帧配置
err_t eth_http_init(EthNetwork_t *network, const EthMjpegFrame_t *frames,
    uint16_t frame_count, uint16_t frame_period_ms)
{
    if (!eth_execution_allowed())
        return ERR_IF;

    uint16_t i;
    err_t result;
    if (!frames || !frame_count)
        return ERR_ARG;
    //先检查所有静态帧的基本视图，表和数据由调用者保持有效
    for (i = 0U; i < frame_count; ++i)
        if (!frames[i].data || frames[i].length < 4U)
            return ERR_ARG;
    result = EthHttp_Init(network, frame_period_ms);
    if (result == ERR_OK)
    {
        s_http.frames = frames;
        s_http.count = frame_count;
    }
    return result;
}

//按值保存动态帧源回调，context仍由提供方持有
err_t eth_http_init_source(EthNetwork_t *network, const EthMjpegSource_t *source,
    uint16_t frame_period_ms)
{
    if (!eth_execution_allowed())
        return ERR_IF;

    err_t result;
    //借出和归还接口必须同时存在，防止留下无法释放的帧
    if (!source || !source->acquire || !source->release)
        return ERR_ARG;
    result = EthHttp_Init(network, frame_period_ms);
    if (result == ERR_OK)
        s_http.source = *source;
    return result;
}

//归还当前帧并中止TCP连接，HTTP状态继续等待退休
static void EthHttp_Abort(void)
{
    eth_mjpeg_release_frame(&s_http.mjpeg);
    eth_tcp_abort(s_http.handle);
    s_http.state = HTTP_DRAIN;
}

//将普通响应写入连接暂存区，由后续轮询提交发送环。
static void EthHttp_Respond(unsigned code)
{
    const char *status, *body, *type = "text/plain; charset=utf-8", *allow = "";
    char page[512];
    char ip[16];
    int length;
    //普通路由和错误状态都使用同一个有界响应缓冲
    switch (code)
    {
    case 200U:
        ++s_http.stats.home;
        ip4addr_ntoa_r(netif_ip4_addr(&s_http.network->interface), ip, sizeof(ip));
        length = snprintf(page, sizeof(page), s_home, ip);
        if (length < 0 || (size_t)length >= sizeof(page))
        {
            ++s_http.stats.response_errors;
            EthHttp_Abort();
            return;
        }
        status = "200 OK";
        body = page;
        type = "text/html; charset=utf-8";
        break;
    case HTTP_ROUTE_HEALTH:
        ++s_http.stats.health;
        status = "200 OK";
        body = "ok\n";
        break;
    case 204U:
        ++s_http.stats.favicon;
        status = "204 No Content";
        body = "";
        break;
    case 405U:
        ++s_http.stats.method_rejected;
        status = "405 Method Not Allowed";
        body = "GET only\n";
        allow = "Allow: GET\r\n";
        break;
    case 404U:
        ++s_http.stats.not_found;
        status = "404 Not Found";
        body = "not found\n";
        break;
    case 408U:
        ++s_http.stats.request_timeout;
        status = "408 Request Timeout";
        body = "timeout\n";
        break;
    case 431U:
        ++s_http.stats.headers_too_large;
        status = "431 Request Header Fields Too Large";
        body = "header too large\n";
        break;
    default:
        ++s_http.stats.bad_request;
        status = "400 Bad Request";
        body = "bad request\n";
        break;
    }
    //204不发送正文，其余响应填写真实正文长度
    if (code == 204U)
        length = snprintf(s_http.response, sizeof(s_http.response),
            "HTTP/1.1 204 No Content\r\nConnection: close\r\nCache-Control: no-store\r\n\r\n");
    else
        length = snprintf(s_http.response, sizeof(s_http.response),
            "HTTP/1.1 %s\r\nConnection: close\r\nCache-Control: no-store\r\n%s"
            "Content-Type: %s\r\nContent-Length: %u\r\n\r\n%s",
            status, allow, type, (unsigned)strlen(body), body);
    //格式化失败或截断时中止，不能提交不完整的HTTP响应
    if (length <= 0 || (size_t)length >= sizeof(s_http.response))
    {
        ++s_http.stats.response_errors;
        EthHttp_Abort();
        return;
    }
    s_http.response_length = (uint16_t)length;
    s_http.state = HTTP_RESPONSE;
}

//在测试入口初始化后配置，仅用于后续MJPEG连接
#if defined(ETH_MJPEG_FAST_SEND_TEST)
void eth_http_set_stream_fast_send(int enabled)
{
    if (!eth_execution_allowed())
        return;

    s_http.stream_fast_send = enabled != 0;
}
#endif

//累计读取请求头，头部完整后只处理一次路由
static void EthHttp_Request(uint32_t now, uint32_t acked)
{
    uint16_t old = s_http.used, i;
    unsigned code;
    //读取后由TCP层归还接收窗口，本缓冲只保存请求头
    s_http.used += eth_tcp_read(s_http.handle, s_http.request + old,
        (uint16_t)(sizeof(s_http.request) - old));
    //回看三个字节，覆盖跨两次读取的头部结束符。
    for (i = old < 3U ? 0U : (uint16_t)(old - 3U); i + 4U <= s_http.used; ++i)
    {
        if (memcmp(s_http.request + i, "\r\n\r\n", 4U) != 0)
            continue;
        ++s_http.stats.requests;
        s_http.stats.extra_rx += s_http.used - i - 4U;
        code = EthHttp_Parse(s_http.request, s_http.request + i + 4U);
        if (code == HTTP_ROUTE_STREAM)
        {
            ++s_http.stats.streams;
#if defined(ETH_MJPEG_FAST_SEND_TEST)
            if (s_http.stream_fast_send)
                (void)eth_tcp_enable_fast_send(s_http.handle);
#endif
            //确认流路由后建立响应ACK基准，再绑定可选动态帧源
            eth_mjpeg_start(&s_http.mjpeg, s_http.frames, s_http.count, s_http.period, now, acked);
            if (s_http.source.acquire)
                eth_mjpeg_set_source(&s_http.mjpeg, &s_http.source);
            s_http.state = HTTP_STREAM;
        }
        else
            EthHttp_Respond(code);
        return;
    }
    //没有结束符时，缓冲耗尽与等待超时分别返回431和408
    if (s_http.used == sizeof(s_http.request))
        EthHttp_Respond(431U);
    else if ((uint32_t)(now - s_http.started) >= HTTP_REQUEST_TIMEOUT_MS)
        EthHttp_Respond(408U);
}

//由唯一Raw API上下文推进请求、响应与连接退休
void eth_http_poll(void)
{
    if (!eth_execution_allowed())
        return;

    char discard[128];
    EthTcpStats_t tcp;
    err_t result;
    //本轮取走已累计事件，回调后续产生的事件留到下一轮
    unsigned events = s_http.events;
    uint32_t now = sys_now();
    s_http.events = 0U;
    if (s_http.state == HTTP_IDLE)
        return;
    eth_tcp_get_statistics(ETH_TCP_SERVER, &tcp);
    if (s_http.mjpeg.state >= ETH_MJPEG_RESPONSE_HEADER && s_http.mjpeg.state <= ETH_MJPEG_STOPPING)
        eth_mjpeg_ack(&s_http.mjpeg, now, tcp.acked);
    //对端半关闭后停止新帧并归还借用，TCP继续有序排空
    if (events & ETH_TCP_EVENT_FIN)
    {
        eth_mjpeg_release_frame(&s_http.mjpeg);
        ++s_http.stats.peer_fin;
        if (s_http.state == HTTP_STREAM)
            s_http.mjpeg.state = ETH_MJPEG_STOPPING;
        s_http.state = HTTP_DRAIN;
    }
    //连接已实际退出后再重置HTTP会话，保留累计统计
    if ((events & ETH_TCP_EVENT_CLOSED) || eth_tcp_get_state(s_http.handle) == ETH_TCP_IDLE)
    {
        eth_mjpeg_release_frame(&s_http.mjpeg);
        ++s_http.stats.closed;
        if (tcp.last_error != ERR_OK)
            ++s_http.stats.connection_errors;
        if (s_http.mjpeg.state != ETH_MJPEG_IDLE && s_http.mjpeg.state != ETH_MJPEG_ERROR)
            s_http.mjpeg.state = ETH_MJPEG_CLOSED;
        s_http.mjpeg.stats.current_fps_milli = 0U;
        s_http.state = HTTP_IDLE;
        return;
    }
    if (s_http.state == HTTP_REQUEST)
    {
        EthHttp_Request(now, tcp.acked);
        return;
    }
    //每个连接只处理一次请求，继续归还接收窗口以完成TCP排空
    s_http.stats.extra_rx += eth_tcp_read(s_http.handle, discard, sizeof(discard));
    if (s_http.state == HTTP_RESPONSE)
    {
        result = eth_tcp_send(s_http.handle, s_http.response, s_http.response_length);
        if (result == ERR_OK)
        {
            //响应已复制进应用环即可发起关闭，TCP仍负责发送和ACK
            eth_tcp_close(s_http.handle);
            s_http.state = HTTP_DRAIN;
        }
        else if (result == ERR_MEM)
            ++s_http.stats.response_busy;
        else
        {
            ++s_http.stats.response_errors;
            EthHttp_Abort();
        }
    }
    else if (s_http.state == HTTP_STREAM)
    {
        eth_mjpeg_poll(&s_http.mjpeg, s_http.handle, now);
        if (s_http.mjpeg.state == ETH_MJPEG_ERROR)
            EthHttp_Abort();
    }
}

//读取HTTP与MJPEG累计快照，不向调用者暴露内部缓冲
void eth_http_get_statistics(EthHttpStats_t *stats)
{
    if (!eth_execution_allowed())
        return;

    if (stats)
    {
        *stats = s_http.stats;
        stats->stream_state = s_http.mjpeg.state;
        stats->stream = s_http.mjpeg.stats;
    }
}

//停止新帧并归还当前借用，连接资源由Transport继续退休
void eth_http_begin_stop(void)
{
    if (!eth_execution_allowed() || s_http.network == NULL)
        return;
    eth_mjpeg_release_frame(&s_http.mjpeg);
    s_http.mjpeg.state = ETH_MJPEG_STOPPING;
    s_http.state = HTTP_DRAIN;
}

//确认TCP和私有借用都已退休后解除旧配置引用
err_t eth_http_finish_stop(void)
{
    if (!eth_execution_allowed())
        return ERR_IF;
    if (!eth_tcp_retired() || s_http.mjpeg.borrowed)
        return ERR_INPROGRESS;
    //PCB 和借用均已退休，此处只撤销剩余配置引用。
    s_http.network = NULL;
    s_http.frames = NULL;
    s_http.source = (EthMjpegSource_t){0};
    s_http.count = 0U;
    s_http.state = HTTP_IDLE;
    s_http.mjpeg.state = ETH_MJPEG_IDLE;
    return ERR_OK;
}

//只把当前已打开的MJPEG连接作为新的帧需求
int eth_http_stream_active(void)
{
    return eth_execution_allowed() && s_http.state == HTTP_STREAM &&
        eth_tcp_get_state(s_http.handle) == ETH_TCP_OPEN;
}
