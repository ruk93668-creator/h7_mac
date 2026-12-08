#include "product_network.h"
#include <stddef.h>

//始终保留NUL，长度来自本模块固定行宽。
static void ProductNetwork_Append(char *line, const char *text);

//完整转换32位无符号值，不分配内存。
static void ProductNetwork_Number(char *line, uint32_t value);

//格式化真实错误，支持最小有符号值而不产生取负溢出。
static void ProductNetwork_Result(char *line, SysResult_t result);

//只有有效且新鲜的事实才能解释为开启或关闭。
static const char *ProductNetwork_Flag(const IpcProductNetworkStatus_t *status,
    bool fresh, uint32_t flag, const char *yes, const char *no);

//本地文本追加不触碰OLED、Mailbox或IPC共享区。
static void ProductNetwork_Append(char *line, const char *text)
{
    uint32_t used = 0U;

    while (used < PRODUCT_NETWORK_LINE_BYTES - 1U && line[used] != '\0')
        used++;
    while (used < PRODUCT_NETWORK_LINE_BYTES - 1U && *text != '\0')
        line[used++] = *text++;
    line[used] = '\0';
}

//反向保存最多十位数字，再按顺序提交到有界行缓冲区。
static void ProductNetwork_Number(char *line, uint32_t value)
{
    char digits[10];
    char next[2] = {'\0', '\0'};
    uint32_t count = 0U;

    do
    {
        digits[count++] = (char)('0' + value % 10U);
        value /= 10U;
    } while (value != 0U);
    while (count != 0U)
    {
        next[0] = digits[--count];
        ProductNetwork_Append(line, next);
    }
}

//先转无符号再取负，避免INT32_MIN的有符号溢出。
static void ProductNetwork_Result(char *line, SysResult_t result)
{
    uint32_t magnitude = (uint32_t)result;

    if (result < 0)
    {
        ProductNetwork_Append(line, "-");
        magnitude = 0U - magnitude;
    }
    ProductNetwork_Number(line, magnitude);
}

//缺失有效位与过期快照都表示未知，不推断为断线或停止。
static const char *ProductNetwork_Flag(const IpcProductNetworkStatus_t *status,
    bool fresh, uint32_t flag, const char *yes, const char *no)
{
    if (!fresh || (status->service.valid_flags & flag) == 0U)
        return "N/A";
    return (status->service.flags & flag) != 0U ? yes : no;
}

//按既有IPv4打包顺序显示地址，速率仅表示本机UDP提交而非对端交付。
SysResult_t ProductNetwork_Render(const IpcProductNetworkStatus_t *status,
    bool fresh, bool pending, ProductNetworkView_t *view)
{
    ProductNetworkView_t rendered = {0};
    uint32_t i;
    char digit[2] = {'\0', '\0'};

    if (status == NULL || view == NULL)
        return SYS_ERR_INVALID_ARG;

    //首屏先呈现重要状态，旋钮浏览速率和故障详情。
    if (fresh && (status->service.flags & status->service.valid_flags & IPC_PRODUCT_FAULT) != 0U)
        ProductNetwork_Append(rendered.lines[0], "NET FAULT");
    else if (fresh && (status->service.flags & status->service.valid_flags & IPC_PRODUCT_RECOVERING) != 0U)
        ProductNetwork_Append(rendered.lines[0], "NET RECOVERING");
    else if (pending)
        ProductNetwork_Append(rendered.lines[0], "PROCESSING");
    else
    {
        ProductNetwork_Append(rendered.lines[0], "NET ");
        ProductNetwork_Append(rendered.lines[0], ProductNetwork_Flag(status, fresh, IPC_PRODUCT_ENABLED, "ON", "OFF"));
        ProductNetwork_Append(rendered.lines[0], " INIT ");
        ProductNetwork_Append(rendered.lines[0], ProductNetwork_Flag(status, fresh, IPC_PRODUCT_READY, "OK", "WAIT"));
    }
    ProductNetwork_Append(rendered.lines[1], "LINK ");
    ProductNetwork_Append(rendered.lines[1], ProductNetwork_Flag(status, fresh, IPC_PRODUCT_CONNECTED, "UP", "DOWN"));
    ProductNetwork_Append(rendered.lines[1], " EP ");
    ProductNetwork_Append(rendered.lines[1], ProductNetwork_Flag(status, fresh, IPC_PRODUCT_SESSION_READY, "READY", "WAIT"));
    ProductNetwork_Append(rendered.lines[2], "IP ");
    if (fresh && status->ipv4_valid != 0U)
    {
        for (i = 0U; i < 4U; i++)
        {
            if (i != 0U)
                ProductNetwork_Append(rendered.lines[2], ".");
            ProductNetwork_Number(rendered.lines[2], (status->ipv4 >> (24U - 8U * i)) & 255U);
        }
    }
    else
        ProductNetwork_Append(rendered.lines[2], "N/A");

    ProductNetwork_Append(rendered.lines[3], "UDP FPS ");
    ProductNetwork_Append(rendered.lines[4], "B/s ");
    if (fresh && status->rate_valid != 0U)
    {
        ProductNetwork_Number(rendered.lines[3], status->fps_milli / 1000U);
        ProductNetwork_Append(rendered.lines[3], ".");
        for (i = 100U; i != 0U; i /= 10U)
        {
            digit[0] = (char)('0' + (status->fps_milli / i) % 10U);
            ProductNetwork_Append(rendered.lines[3], digit);
        }
        ProductNetwork_Number(rendered.lines[4], status->bytes_per_second);
    }
    else
    {
        ProductNetwork_Append(rendered.lines[3], "N/A");
        ProductNetwork_Append(rendered.lines[4], "N/A");
    }
    ProductNetwork_Append(rendered.lines[5], "ERR ");
    if (fresh)
        ProductNetwork_Number(rendered.lines[5], status->error_count);
    else
        ProductNetwork_Append(rendered.lines[5], "N/A");
    ProductNetwork_Append(rendered.lines[5], " F");
    ProductNetwork_Append(rendered.lines[5], ProductNetwork_Flag(status, fresh, IPC_PRODUCT_FAULT, "!", "-"));
    ProductNetwork_Append(rendered.lines[5], " R");
    ProductNetwork_Append(rendered.lines[5], ProductNetwork_Flag(status, fresh, IPC_PRODUCT_RECOVERING, "Y", "N"));
    if (fresh)
    {
        ProductNetwork_Append(rendered.lines[6], "RC ");
        ProductNetwork_Result(rendered.lines[6], status->service.result);
        ProductNetwork_Append(rendered.lines[6], " F ");
        ProductNetwork_Result(rendered.lines[6], status->service.first_fault);
    }
    else
        ProductNetwork_Append(rendered.lines[6], "RESULT: N/A");

    *view = rendered;
    return SYS_OK;
}

//明确的0/1意图不读取旧快照，因此不会因超时或迟到结果反向切换。
SysResult_t ProductNetwork_MakeEnabledIntent(uint32_t enabled, IpcProductCommand_t *intent)
{
    IpcProductCommand_t command = {0};

    if (intent == NULL || enabled > 1U)
        return SYS_ERR_INVALID_ARG;
    command.target = IPC_PRODUCT_NETWORK;
    command.operation = IPC_PRODUCT_SET_ENABLED;
    command.argument_words = 1U;
    command.arguments[0] = enabled;
    *intent = command;
    return SYS_OK;
}

//这里只做静态参数校验，完整资源与动态同网段约束仍由NetworkTask负责。
SysResult_t ProductNetwork_MakeProfileIntent(uint32_t address_mode, uint32_t service_mode,
    uint32_t peer_ipv4, uint32_t peer_port, uint32_t profile, IpcProductCommand_t *intent)
{
    IpcProductCommand_t command = {0};
    uint32_t first = peer_ipv4 >> 24;
    uint32_t host = peer_ipv4 & 255U;

    if (intent == NULL || address_mode > PRODUCT_NETWORK_DHCP_FALLBACK ||
        service_mode > PRODUCT_NETWORK_UDP_VIDEO)
        return SYS_ERR_INVALID_ARG;
    if (service_mode != PRODUCT_NETWORK_UDP_VIDEO)
    {
        if (peer_ipv4 != 0U || peer_port != 0U || profile != 0U)
            return SYS_ERR_INVALID_ARG;
    }
    else
    {
        if (first == 0U || first == 127U || first >= 224U || peer_port == 0U ||
            peer_port > UINT16_MAX || profile != PRODUCT_NETWORK_UDP_PROFILE_V1)
            return SYS_ERR_INVALID_ARG;
        if (address_mode == PRODUCT_NETWORK_STATIC &&
            ((peer_ipv4 & UINT32_C(0xFFFFFF00)) != UINT32_C(0xC0A83200) ||
             host == 0U || host == 255U || host == 2U))
            return SYS_ERR_INVALID_ARG;
    }
    command.target = IPC_PRODUCT_NETWORK;
    command.operation = IPC_PRODUCT_SET_PROFILE;
    command.argument_words = IPC_PRODUCT_ARGUMENT_WORDS;
    command.arguments[0] = address_mode;
    command.arguments[1] = service_mode;
    command.arguments[2] = peer_ipv4;
    command.arguments[3] = peer_port;
    command.arguments[4] = profile;
    *intent = command;
    return SYS_OK;
}
