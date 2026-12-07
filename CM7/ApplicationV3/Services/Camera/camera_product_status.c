#include "camera_product_status.h"
#include <stddef.h>

//停止或采集结果无效时丢弃旧区间，重启必须重新取得两个有效采样点。
void CameraProduct_Sample(CameraProductSampler_t *sampler, bool active,
    uint32_t completed, uint32_t now)
{
    uint32_t elapsed;
    uint32_t frames;
    uint64_t rate;

    if (sampler == NULL)
        return;
    if (!active || (sampler->baseline_valid && completed < sampler->completed))
    {
        *sampler = (CameraProductSampler_t){0};
        if (!active)
            return;
    }
    if (!sampler->baseline_valid)
    {
        sampler->tick = now;
        sampler->completed = completed;
        sampler->baseline_valid = true;
        return;
    }

    //只允许有界的正向时间差；跨越半圈或停止推进不能产生新帧率。
    elapsed = now - sampler->tick;
    if (elapsed > CAMERA_PRODUCT_MAX_AGE_MS)
    {
        *sampler = (CameraProductSampler_t){.tick = now, .completed = completed,
            .baseline_valid = true};
        return;
    }
    if (elapsed < CAMERA_PRODUCT_SAMPLE_MS)
        return;
    frames = completed - sampler->completed;
    rate = (uint64_t)frames * 1000000U / elapsed;
    if (rate > UINT32_MAX)
    {
        sampler->fps_valid = false;
        sampler->fps_milli = 0U;
    }
    else
    {
        sampler->fps_milli = (uint32_t)rate;
        sampler->fps_valid = true;
    }
    sampler->tick = now;
    sampler->completed = completed;
}

//按当前固件选择的产品模式核验，不能把另一Target的模式当作运行期能力。
SysResult_t CameraProduct_ValidateProfile(uint32_t width, uint32_t height,
    uint32_t format, uint32_t fps)
{
    const VideoConfig_t *config = VideoConfig_GetDefault();

    if (width == 0U || height == 0U || fps == 0U)
        return SYS_ERR_INVALID_ARG;
    if (config == NULL || width != config->camera.width || height != config->camera.height ||
        format != (uint32_t)config->camera.format || fps != config->output_fps)
        return SYS_ERR_NOT_SUPPORTED;
    return SYS_OK;
}
