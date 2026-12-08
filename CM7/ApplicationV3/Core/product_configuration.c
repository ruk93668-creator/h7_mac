#include "product_configuration.h"
#include "app_messages.h"
#include "video_config.h"
#include "platform_sync.h"
#include "../../Service/Configuration/config_qflash.h"
#include <stdbool.h>

//双槽读取共享一个毫秒预算，硬件初始化沿用BSP期限。
#define PRODUCT_CONFIG_LOAD_MS 1000U

//防止显示偏好在两核间引用不同字段。
typedef char ProductConfigPreferenceCheck[(IPC_PRODUCT_OLED_PREFERENCE_COUNT == CONFIG_OLED_OPTIONS &&
    IPC_PRODUCT_PREF_LAST_MENU == CONFIG_PREF_LAST_MENU &&
    IPC_PRODUCT_PREF_LAST_PAGE == CONFIG_PREF_LAST_PAGE) ? 1 : -1];

//底层管理器仅驻留内部静态RAM，启动后由Control独占。
static ConfigManager_t s_config;
//本轮物理适配仅允许读取已保留的配置槽。
static ConfigQflash_t s_storage;
//只在双核启动门闩放行前的短窗口开放加载入口。
static bool s_boot_loading;

static SysResult_t ProductConfig_Check(void *context, ConfigAccess_t access);

//持久化准入通过前禁止提交到物理Flash；RAM暂存仅由Control执行。
static SysResult_t ProductConfig_Check(void *context, ConfigAccess_t access)
{
    (void)context;
    if (access == CONFIG_ACCESS_LOAD)
    {
        if (s_boot_loading && Platform_SyncGetException() == 0U && Platform_SyncGetPrimask() == 0U)
            return SYS_OK;
        return SYS_ERR_INVALID_STATE;
    }
    if (!App_MessagesIsOwner(RUNTIME_TARGET_CONTROL))
        return SYS_ERR_INVALID_STATE;
    return access == CONFIG_ACCESS_STAGE ? SYS_OK : SYS_ERR_NOT_SUPPORTED;
}

//先完成只读后端加载，失败采用已校验的编译默认值。
SysResult_t AppV3ProductConfig_EarlyLoad(void)
{
    const VideoConfig_t *video = VideoConfig_GetDefault();
    const AppStorageConfig_t *storage = VideoConfig_GetStorage();
    const ConfigGuard_t guard = {NULL, ProductConfig_Check};
    ConfigBackend_t backend;
    ConfigValues_t defaults;
    SysResult_t result;

    if (video == NULL || storage == NULL)
        return SYS_ERR_INVALID_STATE;

    Config_ModelDefaults(&defaults, video->camera.format == CAMERA_PIXEL_FORMAT_JPEG);
    defaults.storage_partition = storage->partition;
    defaults.record_fps = storage->record_fps;
    defaults.segment_bytes = storage->segment_bytes;
    defaults.segment_ms = storage->segment_ms;
    result = ConfigQflash_Init(&s_storage, QflashNor_GetBsp(), NULL, NULL, &backend);
    if (result != SYS_OK)
        return result;
    result = ConfigManager_Init(&s_config, &defaults, &backend, &guard);
    if (result != SYS_OK)
        return result;
    s_boot_loading = true;
    //CM4尚未放行，先串行建立QSPI控制器所有权。
    if (ProductConfig_Check(NULL, CONFIG_ACCESS_LOAD) == SYS_OK)
        (void)QflashNor_OpenBsp();
    result = ConfigManager_Load(&s_config, PRODUCT_CONFIG_LOAD_MS);
    s_boot_loading = false;
    return result;
}

//从已验证的持久副本取四个录像字段，其余字段沿用正式默认值。
SysResult_t AppV3ProductConfig_FreezeStorage(AppStorageConfig_t *storage)
{
    const AppStorageConfig_t *defaults = VideoConfig_GetStorage();
    ConfigValues_t values;

    if (storage == NULL || defaults == NULL)
        return SYS_ERR_INVALID_ARG;
    *storage = *defaults;
    if (ConfigManager_GetPersisted(&s_config, &values) == SYS_OK)
    {
        storage->partition = values.storage_partition;
        storage->record_fps = values.record_fps;
        storage->segment_bytes = values.segment_bytes;
        storage->segment_ms = values.segment_ms;
    }
    return SYS_OK;
}

//预期配置经完整模型校验后整体更新，当前业务配置不被在线改写。
SysResult_t AppV3ProductConfig_StagePreference(const IpcProductCommand_t *command, uint32_t now_ms)
{
    ConfigDiagnostics_t diagnostics;
    ConfigValues_t values;
    SysResult_t result;

    if (command == NULL || !App_MessagesIsOwner(RUNTIME_TARGET_CONTROL))
        return SYS_ERR_INVALID_STATE;
    result = ConfigManager_GetDiagnostics(&s_config, &diagnostics);
    if (result != SYS_OK)
        return result;
    if (command->operation == IPC_PRODUCT_RESTORE_DEFAULTS)
        return ConfigManager_StageDefaults(&s_config, diagnostics.revision, now_ms);
    if (command->operation != IPC_PRODUCT_SET_PREFERENCE)
        return SYS_ERR_NOT_SUPPORTED;
    if (command->arguments[0] < CONFIG_PREF_LAYOUT || command->arguments[0] > CONFIG_PREF_LAST_PAGE)
        return SYS_ERR_INVALID_ARG;

    result = ConfigManager_GetCurrent(&s_config, &values);
    if (result == SYS_OK)
        result = Config_SetPreference(&values, (ConfigPreference_t)command->arguments[0], command->arguments[1]);
    if (result == SYS_OK)
        result = ConfigManager_Stage(&s_config, &values, diagnostics.revision, now_ms);
    return result;
}

//仅记录已受理的服务期望，Runtime状态仍以硬件报告为准。
SysResult_t AppV3ProductConfig_StageEnabled(uint32_t target, bool enabled, uint32_t now_ms)
{
    ConfigValues_t values;
    ConfigDiagnostics_t diagnostics;
    SysResult_t result;

    if (!App_MessagesIsOwner(RUNTIME_TARGET_CONTROL))
        return SYS_ERR_INVALID_STATE;
    result = ConfigManager_GetCurrent(&s_config, &values);
    if (result != SYS_OK)
        return result;
    result = ConfigManager_GetDiagnostics(&s_config, &diagnostics);
    if (result != SYS_OK)
        return result;

    switch (target)
    {
    case IPC_PRODUCT_CAMERA:
        values.camera_enabled = enabled ? 1U : 0U;
        break;
    case IPC_PRODUCT_USB:
        values.usb_enabled = enabled ? 1U : 0U;
        break;
    case IPC_PRODUCT_STORAGE:
        values.storage_enabled = enabled ? 1U : 0U;
        break;
    case IPC_PRODUCT_NETWORK:
        values.network_enabled = enabled ? 1U : 0U;
        break;
    default:
        return SYS_ERR_NOT_SUPPORTED;
    }
    return ConfigManager_Stage(&s_config, &values, diagnostics.revision, now_ms);
}

//独立校验并保存固定宽度参数，不能把未知字段加入持久格式。
SysResult_t AppV3ProductConfig_StageProfile(const IpcProductCommand_t *command, uint32_t now_ms)
{
    const uint32_t *argument;
    ConfigDiagnostics_t diagnostics;
    ConfigValues_t values;
    SysResult_t result;

    if (command == NULL || !App_MessagesIsOwner(RUNTIME_TARGET_CONTROL))
        return SYS_ERR_INVALID_STATE;
    result = ConfigManager_GetCurrent(&s_config, &values);
    if (result != SYS_OK)
        return result;
    result = ConfigManager_GetDiagnostics(&s_config, &diagnostics);
    if (result != SYS_OK)
        return result;

    argument = command->arguments;
    if (command->target == IPC_PRODUCT_STORAGE)
    {
        values.storage_partition = argument[0];
        values.record_fps = argument[1];
        values.segment_bytes = argument[2];
        values.segment_ms = argument[3];
    }
    else if (command->target == IPC_PRODUCT_NETWORK)
    {
        values.address_mode = argument[0];
        values.network_mode = argument[1];
        values.peer_ipv4 = argument[2];
        values.peer_port = argument[3];
        values.network_profile = argument[4];
    }
    else
        return SYS_ERR_NOT_SUPPORTED;
    return ConfigManager_Stage(&s_config, &values, diagnostics.revision, now_ms);
}

//独立输出最后存储错误和RAM待保存状态。
void AppV3ProductConfig_ReadStatus(IpcProductConfigStatus_t *status)
{
    ConfigDiagnostics_t diagnostics;
    SysResult_t result = ConfigManager_GetDiagnostics(&s_config, &diagnostics);

    status->last_result = result;
    if (result != SYS_OK)
        return;
    status->last_result = diagnostics.last_result;
    status->schema_version = CONFIG_SCHEMA_VERSION;
    status->saved_sequence = diagnostics.sequence;
    status->pending_save = diagnostics.dirty ? 1U : 0U;
    status->using_defaults = diagnostics.using_defaults ? 1U : 0U;
}
