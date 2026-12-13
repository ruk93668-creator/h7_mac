#include "product_camera.h"
#include "camera_config.h"
#include <stddef.h>
#include <string.h>

//有界追加，所有显示行始终保留末尾NUL。
static void ProductCamera_Append(char *line, const char *text);
//以十进制输出固定宽度无符号值，不依赖格式化库的大栈缓存。
static void ProductCamera_Number(char *line, uint32_t number);
//共用状态对象初始化，过期或缺少副本时只显示不可用原因。
static bool ProductCamera_Prepare(const IpcProductCameraStatus_t *camera, bool fresh,
    OledUiStatus_t *status);

//从最新服务事实显示采集状态；未知位不会被当作停机。
bool ProductCamera_BuildStatus(const IpcProductCameraStatus_t *camera, bool fresh,
    OledUiStatus_t *status)
{
    if (status == NULL)
        return false;
    if (!ProductCamera_Prepare(camera, fresh, status))
        return true;
    //先显示有效的相机故障，再从采集位判断运行状态。
    if ((camera->service.valid_flags & IPC_PRODUCT_FAULT) != 0U &&
        (camera->service.flags & IPC_PRODUCT_FAULT) != 0U)
        ProductCamera_Append(status->lines[0], "CAMERA FAULT");
    else if ((camera->service.valid_flags & IPC_PRODUCT_STREAMING) == 0U)
        ProductCamera_Append(status->lines[0], "CAPTURE N/A");
    else
        ProductCamera_Append(status->lines[0],
            (camera->service.flags & IPC_PRODUCT_STREAMING) != 0U ? "CAPTURE RUN" : "CAPTURE STOPPED");
    //仅在有实测样本时把毫帧每秒换算成一位小数。
    if (camera->fps_valid == 1U)
    {
        ProductCamera_Append(status->lines[1], "ACTUAL ");
        ProductCamera_Number(status->lines[1], camera->fps_milli / 1000U);
        ProductCamera_Append(status->lines[1], ".");
        ProductCamera_Number(status->lines[1], camera->fps_milli % 1000U / 100U);
        ProductCamera_Append(status->lines[1], " FPS");
    }
    else
        ProductCamera_Append(status->lines[1], "ACTUAL FPS N/A");
    //传感器就绪位单独显示，未知值保留为 N/A。
    if ((camera->service.valid_flags & IPC_PRODUCT_READY) == 0U)
        ProductCamera_Append(status->lines[2], "SENSOR N/A");
    else
        ProductCamera_Append(status->lines[2], (camera->service.flags & IPC_PRODUCT_READY) != 0U ?
            "SENSOR READY" : "SENSOR NOT READY");
    return true;
}

//固定配置只展示，不在OLED渲染过程中请求设备重配。
bool ProductCamera_BuildProfile(const IpcProductCameraStatus_t *camera, bool fresh,
    OledUiStatus_t *status)
{
    if (status == NULL)
        return false;
    //准备页面并检查配置是否已发布。
    if (!ProductCamera_Prepare(camera, fresh, status))
        return true;
    if (camera->profile_valid != 1U)
    {
        ProductCamera_Append(status->lines[0], "PROFILE N/A");
        return true;
    }
    //依次显示尺寸、格式和目标帧率，便于与实测帧率区分。
    ProductCamera_Number(status->lines[0], camera->width);
    ProductCamera_Append(status->lines[0], "x");
    ProductCamera_Number(status->lines[0], camera->height);
    ProductCamera_Append(status->lines[1], ProductCamera_Format(camera->format));
    ProductCamera_Append(status->lines[2], "TARGET ");
    ProductCamera_Number(status->lines[2], camera->target_fps);
    ProductCamera_Append(status->lines[2], " FPS FIXED");
    return true;
}

//只表达明确的预期状态，禁止把读取旧状态后取反当作跨核Toggle命令。
SysResult_t ProductCamera_SetEnabledIntent(uint32_t enabled, IpcProductCommand_t *command)
{
    IpcProductCommand_t value = {0};

    //仅接收明确的启停值，校验后才写调用方的命令。
    if (command == NULL || enabled > 1U)
        return SYS_ERR_INVALID_ARG;
    value.target = IPC_PRODUCT_CAMERA;
    value.operation = IPC_PRODUCT_SET_ENABLED;
    value.argument_words = 1U;
    value.arguments[0] = enabled;
    *command = value;
    return SYS_OK;
}

//清空三行和滚动起点，避免旧页面文字残留为新的状态。
static bool ProductCamera_Prepare(const IpcProductCameraStatus_t *camera, bool fresh,
    OledUiStatus_t *status)
{
    //清空旧页面，缺少快照或快照过期时只显示原因。
    memset(status, 0, sizeof(*status));
    status->first_row = 1U;
    if (camera == NULL || !fresh)
    {
        ProductCamera_Append(status->lines[0], camera == NULL ? "CAMERA NO DATA" : "CAMERA STALE");
        return false;
    }
    return true;
}

//固定行宽内追加文字，超长内容按显示缓冲边界截断。
static void ProductCamera_Append(char *line, const char *text)
{
    uint32_t offset = 0U;

    //找到现有文本末尾，为行结束符保留一个位置。
    while (offset + 1U < OLED_UI_STATUS_LINE_BYTES && line[offset] != '\0')
        ++offset;
    while (offset + 1U < OLED_UI_STATUS_LINE_BYTES && *text != '\0')
        line[offset++] = *text++;
    line[offset] = '\0';
}

//局部十位数字缓存足够表示所有uint32_t，含末尾NUL。
static void ProductCamera_Number(char *line, uint32_t number)
{
    char digits[11];
    uint32_t offset = sizeof(digits) - 1U;

    //从个位向前填充数字，零值也要产生一个字符。
    digits[offset] = '\0';
    do
    {
        digits[--offset] = (char)('0' + number % 10U);
        number /= 10U;
    } while (number != 0U);
    ProductCamera_Append(line, &digits[offset]);
}

//产品协议直接使用Camera配置枚举，不能套用旧IPC_IMAGE的编号。
const char *ProductCamera_Format(uint32_t format)
{
    //把协议格式映射为菜单使用的简称，未知格式显示 N/A。
    switch (format)
    {
        case CAMERA_PIXEL_FORMAT_Y8: return "Y8";
        case CAMERA_PIXEL_FORMAT_RGB565: return "RGB565";
        case CAMERA_PIXEL_FORMAT_YUV422: return "YUY2";
        case CAMERA_PIXEL_FORMAT_JPEG: return "MJPEG";
        default: return "FORMAT N/A";
    }
}
