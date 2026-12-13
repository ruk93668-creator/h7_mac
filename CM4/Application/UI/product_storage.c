#include "product_storage.h"
#include <stddef.h>
#include <string.h>

//在固定行宽内追加文字，保留末尾NUL。
static void ProductStorage_Append(char *line, const char *text);
//输出十进制计数，不使用格式化库。
static void ProductStorage_Number(char *line, uint32_t value);
//按原录像命名规则显示八位十六进制文件号。
static void ProductStorage_FileNumber(char *line, uint32_t value);
//初始化纯显示副本，过期或无数据时不显示旧业务状态。
static bool ProductStorage_Prepare(const IpcProductStorageStatus_t *storage, bool fresh,
    OledUiStatus_t *status);

//卡检测、卷挂载和可用空间各自依赖对应有效位。
bool ProductStorage_BuildStatus(const IpcProductStorageStatus_t *storage, bool fresh,
    OledUiStatus_t *status)
{
    if (status == NULL)
        return false;
    if (!ProductStorage_Prepare(storage, fresh, status))
        return true;
    //卡检测与卷挂载分别看各自的有效位。
    if ((storage->service.valid_flags & IPC_PRODUCT_CONNECTED) == 0U)
        ProductStorage_Append(status->lines[0], "CARD N/A");
    else
        ProductStorage_Append(status->lines[0], (storage->service.flags & IPC_PRODUCT_CONNECTED) != 0U ?
            "CARD PRESENT" : "CARD ABSENT");
    if ((storage->service.valid_flags & IPC_PRODUCT_SESSION_READY) == 0U)
        ProductStorage_Append(status->lines[1], "VOLUME N/A");
    else
        ProductStorage_Append(status->lines[1], (storage->service.flags & IPC_PRODUCT_SESSION_READY) != 0U ?
            "VOLUME MOUNTED" : "VOLUME UNMOUNTED");
    //故障优先显示，有可信的容量读数时才报告可用空间。
    if ((storage->service.valid_flags & IPC_PRODUCT_FAULT) != 0U &&
        (storage->service.flags & IPC_PRODUCT_FAULT) != 0U)
        ProductStorage_Append(status->lines[2], "STORAGE FAULT");
    else if (storage->capacity_valid == 1U)
    {
        ProductStorage_Append(status->lines[2], "FREE ");
        ProductStorage_Number(status->lines[2], storage->available_kib);
        ProductStorage_Append(status->lines[2], " KiB");
    }
    else
        ProductStorage_Append(status->lines[2], "FREE N/A");
    return true;
}

//录像准入和首帧落入AVI是不同事实，不能用卷已挂载代替成功写帧。
bool ProductStorage_BuildRecording(const IpcProductStorageStatus_t *storage, bool fresh,
    OledUiStatus_t *status)
{
    if (status == NULL)
        return false;
    if (!ProductStorage_Prepare(storage, fresh, status))
        return true;
    //使用录像状态判断是否在录制。
    if ((storage->service.valid_flags & IPC_PRODUCT_STREAMING) == 0U)
        ProductStorage_Append(status->lines[0], "RECORD N/A");
    else
        ProductStorage_Append(status->lines[0], (storage->service.flags & IPC_PRODUCT_STREAMING) != 0U ?
            "RECORD RUN" : "RECORD IDLE");
    //只有文件身份有效才展示文件号和已写帧数。
    if (storage->file_valid == 1U)
    {
        ProductStorage_Append(status->lines[1], "FILE ");
        ProductStorage_FileNumber(status->lines[1], storage->file_number);
        ProductStorage_Append(status->lines[1], ".AVI");
        ProductStorage_Append(status->lines[2], "FRAMES ");
        ProductStorage_Number(status->lines[2], storage->written_frames);
    }
    else
    {
        ProductStorage_Append(status->lines[1], "FILE N/A");
        ProductStorage_Append(status->lines[2], "FRAMES N/A");
    }
    return true;
}

//只表达只读挂载意图，实际执行仍由CM7 Control和Storage所有者负责。
SysResult_t ProductStorage_SetMountedIntent(uint32_t enabled, IpcProductCommand_t *command)
{
    IpcProductCommand_t value = {0};

    //挂载命令接受零或一，校验通过后再写入输出。
    if (command == NULL || enabled > 1U)
        return SYS_ERR_INVALID_ARG;
    value.target = IPC_PRODUCT_STORAGE;
    value.operation = IPC_PRODUCT_SET_ENABLED;
    value.argument_words = 1U;
    value.arguments[0] = enabled;
    *command = value;
    return SYS_OK;
}

//使用共享协议枚举，不把录像复用成挂载，也不产生隐式覆盖文件的行为。
SysResult_t ProductStorage_SetRecordingIntent(uint32_t enabled, uint32_t file_number,
    IpcProductCommand_t *command)
{
    IpcProductCommand_t value = {0};

    //停止命令要求文件号为零，校验后一起提交录像开关和文件号。
    if (command == NULL || enabled > 1U ||
        (enabled == 0U && file_number != 0U))
        return SYS_ERR_INVALID_ARG;
    value.target = IPC_PRODUCT_STORAGE;
    value.operation = IPC_PRODUCT_SET_RECORDING;
    value.argument_words = 2U;
    value.arguments[0] = enabled;
    value.arguments[1] = file_number;
    *command = value;
    return SYS_OK;
}

//完整重建三行文本，避免上一页面内容残留。
static bool ProductStorage_Prepare(const IpcProductStorageStatus_t *storage, bool fresh,
    OledUiStatus_t *status)
{
    //清空上一页显示，输入缺失或快照过期时保留诊断文字。
    memset(status, 0, sizeof(*status));
    status->first_row = 1U;
    if (storage == NULL || !fresh)
    {
        ProductStorage_Append(status->lines[0], storage == NULL ? "STORAGE NO DATA" : "STORAGE STALE");
        return false;
    }
    return true;
}

//固定行宽限制保证长数字也不越界。
static void ProductStorage_Append(char *line, const char *text)
{
    uint32_t offset = 0U;

    //按行内剩余空间追加，给结尾的 NUL 留出位置。
    while (offset + 1U < OLED_UI_STATUS_LINE_BYTES && line[offset] != '\0')
        ++offset;
    while (offset + 1U < OLED_UI_STATUS_LINE_BYTES && *text != '\0')
        line[offset++] = *text++;
    line[offset] = '\0';
}

//十位数字与一个结束符足够表示uint32_t。
static void ProductStorage_Number(char *line, uint32_t value)
{
    char digits[11];
    uint32_t offset = sizeof(digits) - 1U;

    //从数组尾部生成十进制表示，零值也占一位。
    digits[offset] = '\0';
    do
    {
        digits[--offset] = (char)('0' + value % 10U);
        value /= 10U;
    } while (value != 0U);
    ProductStorage_Append(line, &digits[offset]);
}

//不生成文件名请求，只以原固定命名规则显示服务提供的文件身份。
static void ProductStorage_FileNumber(char *line, uint32_t value)
{
    //录像文件使用大写十六进制，与StorageRecord_Path保持一致。
    static const char digits[] = "0123456789ABCDEF";
    char text[9];
    uint32_t index;

    for (index = 0U; index < 8U; ++index)
        text[index] = digits[(value >> (28U - index * 4U)) & 15U];
    text[8] = '\0';
    ProductStorage_Append(line, text);
}
