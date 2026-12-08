#ifndef CM7_V3_PRODUCT_CONFIGURATION_H
#define CM7_V3_PRODUCT_CONFIGURATION_H

#include "ipc_product.h"
#include "../Services/Network/network_service.h"
#include "video_config.h"
#include <stdbool.h>

//M7放行CM4前建立默认值和只读加载结论。
SysResult_t AppV3ProductConfig_EarlyLoad(void);

//只在启动期冻结Storage使用的配置，保存期望不会改写该快照。
SysResult_t AppV3ProductConfig_FreezeStorage(AppStorageConfig_t *storage);

//由Control按当前修订暂存一个显示偏好或默认值。
SysResult_t AppV3ProductConfig_StagePreference(const IpcProductCommand_t *command, uint32_t now_ms);

//由Control暂存启停期望，录像不属于开机自动启动策略。
SysResult_t AppV3ProductConfig_StageEnabled(uint32_t target, bool enabled, uint32_t now_ms);

//仅中继配置模型已登记的录像或网络字段，启动快照不在线改写。
SysResult_t AppV3ProductConfig_StageProfile(const IpcProductCommand_t *command, uint32_t now_ms);

//向Control返回配置诊断；已暂存与已保存分别显示。
void AppV3ProductConfig_ReadStatus(IpcProductConfigStatus_t *status);

//显式提交已确认的产品期望。
SysResult_t AppV3ProductConfig_Save(const IpcProductCommand_t *command);
//取得下次显式启用网络时的配置。
SysResult_t AppV3ProductConfig_GetNetwork(NetworkServiceConfig_t *network);

#endif
