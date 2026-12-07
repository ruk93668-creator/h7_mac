#ifndef CM4_PRODUCT_STORAGE_H
#define CM4_PRODUCT_STORAGE_H

#include "ipc_product.h"
#include "oled_ui_status.h"

//只格式化已发布的卡、卷和真实空间查询，未知项明确显示N/A。
bool ProductStorage_BuildStatus(const IpcProductStorageStatus_t *storage, bool fresh,
    OledUiStatus_t *status);
//只显示当前文件和已成功写入帧，不从挂载状态推断正在录像。
bool ProductStorage_BuildRecording(const IpcProductStorageStatus_t *storage, bool fresh,
    OledUiStatus_t *status);
//提交明确的只读挂载预期值，零和一以外的值拒绝。
SysResult_t ProductStorage_SetMountedIntent(uint32_t enabled, IpcProductCommand_t *command);
//录像开始须给出非零文件号，停止严格使用{0,0}；不分配文件号或自动重试。
SysResult_t ProductStorage_SetRecordingIntent(uint32_t enabled, uint32_t file_number,
    IpcProductCommand_t *command);

#endif
