#ifndef CM7_CAMERA_PRODUCT_STATUS_H
#define CM7_CAMERA_PRODUCT_STATUS_H

#include "ipc_product.h"
#include "video_config.h"
#include <stdbool.h>

//帧率至少跨越此采样时间，单位毫秒，避免短轮询放大计数误差。
#define CAMERA_PRODUCT_SAMPLE_MS 500U
//已发布的采集事实超过此时间后失效，单位毫秒。
#define CAMERA_PRODUCT_MAX_AGE_MS 1000U

//只有Camera任务持有采样器，不向其他任务暴露可修改的运行状态。
typedef struct
{
    uint32_t tick; //当前有效采样区间起点，允许毫秒计数自然回绕。
    uint32_t completed; //同一采集实例中已完成的帧计数。
    uint32_t fps_milli; //最近一个完整区间内的实际帧率乘以一千。
    bool baseline_valid; //已有同一活动实例的首个采样点。
    bool fps_valid; //最近完整区间内的帧率可以发布。
} CameraProductSampler_t;

//只处理完成帧和单调毫秒数；停止、错误或计数重置立即撤回旧帧率。
void CameraProduct_Sample(CameraProductSampler_t *sampler, bool active,
    uint32_t completed, uint32_t now);

//仅接受本Target静态VideoConfig登记的完整模式，不改变任何设备配置。
SysResult_t CameraProduct_ValidateProfile(uint32_t width, uint32_t height,
    uint32_t format, uint32_t fps);

#endif
