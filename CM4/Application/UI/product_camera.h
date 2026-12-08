#ifndef CM4_PRODUCT_CAMERA_H
#define CM4_PRODUCT_CAMERA_H

#include "ipc_product.h"
#include "oled_ui_status.h"

//只格式化已取得的状态副本；fresh为假时不显示历史业务状态和帧率。
bool ProductCamera_BuildStatus(const IpcProductCameraStatus_t *camera, bool fresh,
    OledUiStatus_t *status);
//显示已登记的固定模式，目标FPS和实际FPS分别标明。
bool ProductCamera_BuildProfile(const IpcProductCameraStatus_t *camera, bool fresh,
    OledUiStatus_t *status);
//构造预期开关值的命令体；只接受零或一，身份仍由唯一IPC执行者填写。
SysResult_t ProductCamera_SetEnabledIntent(uint32_t enabled, IpcProductCommand_t *command);

//使用产品相机枚举解释像素格式。
const char *ProductCamera_Format(uint32_t format);

#endif
