#include "product_usb.h"
#include <stddef.h>

//仅在固定行宽内追加，始终保留末尾NUL。
static void ProductUsb_Append(char *line, const char *text);

//在固定局部缓冲区内转换完整的32位无符号十进制值。
static void ProductUsb_AppendNumber(char *line, uint32_t value);

//在已知有效位中解释状态；未采样与陈旧信息统一显示N/A。
static const char *ProductUsb_Flag(const IpcProductUsbStatus_t *status,
    bool fresh, uint32_t flag, const char *yes, const char *no);

//格式化真实结果码，不把尚未收到的结果替换为成功。
static void ProductUsb_AppendResult(char *line, SysResult_t result);

//逐字符保留容量边界，不调用动态内存或可变参数格式化函数。
static void ProductUsb_Append(char *line, const char *text)
{
    uint32_t used = 0U;

    //先找到行末，再在剩余宽度内追加并保留结束符。
    while (used < PRODUCT_USB_LINE_BYTES - 1U && line[used] != '\0')
        used++;
    while (used < PRODUCT_USB_LINE_BYTES - 1U && *text != '\0')
        line[used++] = *text++;
    line[used] = '\0';
}

//十进制转换最多十位，局部缓冲区不依赖显示器状态。
static void ProductUsb_AppendNumber(char *line, uint32_t value)
{
    char reversed[10];
    char digit[2] = {'\0', '\0'};
    uint32_t count = 0U;

    //先取低位，随后按高位在前的顺序写入显示行。
    do
    {
        reversed[count++] = (char)('0' + value % 10U);
        value /= 10U;
    } while (value != 0U);

    while (count != 0U)
    {
        digit[0] = reversed[--count];
        ProductUsb_Append(line, digit);
    }
}

//只解释生产者声明有效的位，不利用其他状态猜测线缆、枚举或传输。
static const char *ProductUsb_Flag(const IpcProductUsbStatus_t *status,
    bool fresh, uint32_t flag, const char *yes, const char *no)
{
    //快照过期或字段未发布时返回未知，避免把缺失状态显示为关闭。
    if (!fresh || (status->service.valid_flags & flag) == 0U)
        return "N/A";
    return (status->service.flags & flag) != 0U ? yes : no;
}

//先转换为无符号再取负，避免最小有符号值的未定义行为。
static void ProductUsb_AppendResult(char *line, SysResult_t result)
{
    uint32_t magnitude = (uint32_t)result;

    //先输出负号，再按无符号幅值格式化，覆盖最小负数。
    if (result < 0)
    {
        ProductUsb_Append(line, "-");
        magnitude = 0U - magnitude;
    }
    ProductUsb_AppendNumber(line, magnitude);
}

//格式化接收副本，任何陈旧状态均不作为当前硬件事实显示。
SysResult_t ProductUsb_Render(const IpcProductUsbStatus_t *status, bool fresh,
    bool pending, ProductUsbView_t *view)
{
    ProductUsbView_t rendered = {0};

    if (status == NULL || view == NULL)
        return SYS_ERR_INVALID_ARG;

    //概览分别呈现请求等待、物理连接、枚举和 UVC 传输。
    ProductUsb_Append(rendered.lines[0], fresh ? "USB START: " : "USB STALE: ");
    ProductUsb_Append(rendered.lines[0], ProductUsb_Flag(status, fresh,
        IPC_PRODUCT_ENABLED, "ON", "OFF"));
    if (pending)
        ProductUsb_Append(rendered.lines[0], " PENDING");
    ProductUsb_Append(rendered.lines[1], "LINK:");
    ProductUsb_Append(rendered.lines[1], ProductUsb_Flag(status, fresh,
        IPC_PRODUCT_CONNECTED, "YES", "NO"));
    ProductUsb_Append(rendered.lines[1], " ENUM:");
    ProductUsb_Append(rendered.lines[1], ProductUsb_Flag(status, fresh,
        IPC_PRODUCT_SESSION_READY, "YES", "NO"));
    ProductUsb_Append(rendered.lines[2], "UVC:");
    ProductUsb_Append(rendered.lines[2], ProductUsb_Flag(status, fresh,
        IPC_PRODUCT_STREAMING, "ACTIVE", "IDLE"));
    ProductUsb_Append(rendered.lines[2], " FAULT:");
    ProductUsb_Append(rendered.lines[2], ProductUsb_Flag(status, fresh,
        IPC_PRODUCT_FAULT, "YES", "NO"));
    //诊断页只有在计数有效时显示完成帧数。
    ProductUsb_Append(rendered.lines[3], "FRAMES:");
    if (fresh && status->frames_valid != 0U)
        ProductUsb_AppendNumber(rendered.lines[3], status->completed_frames);
    else
        ProductUsb_Append(rendered.lines[3], "N/A");
    ProductUsb_Append(rendered.lines[4], "RECOVERY:");
    ProductUsb_Append(rendered.lines[4], ProductUsb_Flag(status, fresh,
        IPC_PRODUCT_RECOVERING, "YES", "NO"));
    //并列显示最近操作结果和首次故障，便于识别恢复后的历史错误。
    if (fresh)
    {
        ProductUsb_Append(rendered.lines[5], "R:");
        ProductUsb_AppendResult(rendered.lines[5], status->service.result);
        ProductUsb_Append(rendered.lines[5], " F:");
        ProductUsb_AppendResult(rendered.lines[5], status->service.first_fault);
    }
    else
        ProductUsb_Append(rendered.lines[5], "RESULT: N/A");

    //完整本地模型成功后才更新输出，不影响设备或任何实际启停状态。
    *view = rendered;
    return SYS_OK;
}

//提交明确预期状态，拒绝把过期快照中的ON/OFF转换成TOGGLE。
SysResult_t ProductUsb_MakeEnabledIntent(uint32_t enabled, IpcProductCommand_t *intent)
{
    IpcProductCommand_t command = {0};

    //接受明确的零或一，构造由 CM7 执行的 USB 启停命令。
    if (intent == NULL || enabled > 1U)
        return SYS_ERR_INVALID_ARG;

    command.target = IPC_PRODUCT_USB;
    command.operation = IPC_PRODUCT_SET_ENABLED;
    command.argument_words = 1U;
    command.arguments[0] = enabled;
    *intent = command;
    return SYS_OK;
}
