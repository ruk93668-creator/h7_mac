#include "product_configuration.h"
#include "app_messages.h"
#include "../Tasks/supervisor.h"
#include <string.h>
#include "video_config.h"
#include "platform_sync.h"
#include "platform_time.h"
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
//物理后端独占配置双槽，擦除前追加完整原件。
static ConfigQflash_t s_storage;
//只在双核启动门闩放行前的短窗口开放加载入口。
static bool s_boot_loading;
//启动时冻结OLED参数，保存新版本不会改写已发布的启动快照。
static uint32_t s_boot_oled[CONFIG_OLED_OPTIONS];
static bool s_boot_oled_valid;
#if QFLASH_CONFIG_FIELD_ADMITTED
//追加日志独占内部RAM，128份记录用尽后拒绝新事务。
static QflashBackup_t s_journal;
static const QflashBackupPool_t s_pool = {
    QFLASH_CONFIG_BACKUP_BASE, QFLASH_CONFIG_BACKUP_BYTES, QFLASH_CONFIG_BACKUP_VOLUME
};
#endif

static SysResult_t ProductConfig_Check(void *context, ConfigAccess_t access);

//加载仅限双核放行前；暂存和静止提交仅限Control。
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
    if (access == CONFIG_ACCESS_STAGE)
        return SYS_OK;
#if QFLASH_CONFIG_FIELD_ADMITTED
    if (access == CONFIG_ACCESS_COMMIT)
        return AppV3Supervisor_CheckConfigIdle();
#endif
    return SYS_ERR_NOT_SUPPORTED;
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
    //与产品首次显式启动网络时的直连UDP配置一致。
    defaults.address_mode = ETH_ADDRESS_STATIC;
    defaults.network_mode = NETWORK_SERVICE_MODE_UDP_VIDEO;
    defaults.peer_ipv4 = 0xC0A8320AU;
    defaults.peer_port = 5600U;
    defaults.network_profile = NETWORK_SERVICE_UDP_VIDEO_PROFILE_V1;
#if QFLASH_CONFIG_FIELD_ADMITTED
    result = ConfigQflash_Init(&s_storage, QflashNor_GetConfigBsp(), &s_pool, &s_journal, &backend);
#else
    result = ConfigQflash_Init(&s_storage, QflashNor_GetConfigBsp(), NULL, NULL, &backend);
#endif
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
    if (result == SYS_OK && ConfigManager_GetPersisted(&s_config, &defaults) == SYS_OK)
    {
        memcpy(s_boot_oled, defaults.oled, sizeof(s_boot_oled));
        s_boot_oled_valid = true;
    }
    return result;
}

//浏览与录像统一使用板级分区（H747_CAM 在 MBR 第 3 分区），旧配置只恢复录像参数。
SysResult_t AppV3ProductConfig_FreezeStorage(AppStorageConfig_t *storage)
{
    const AppStorageConfig_t *defaults = VideoConfig_GetStorage();
    ConfigValues_t values;

    if (storage == NULL || defaults == NULL)
        return SYS_ERR_INVALID_ARG;
    *storage = *defaults;
    if (ConfigManager_GetPersisted(&s_config, &values) == SYS_OK)
    {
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
        //拒绝切换到保留分区，不能确认一个重启后不会生效的配置。
        if (argument[0] != VideoConfig_GetStorage()->partition)
            return SYS_ERR_NOT_SUPPORTED;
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

//按同一次OLED确认消息构造完整偏好，避免保存尚未送达的旧值。
SysResult_t AppV3ProductConfig_Save(const IpcProductCommand_t *command)
{
    static const uint8_t nibble_index[] = {0U, 1U, 2U, 3U, 4U, 7U, 8U};
    ConfigDiagnostics_t diagnostics;
    ConfigValues_t values;
    uint32_t i;
    SysResult_t result = ProductConfig_Check(NULL, CONFIG_ACCESS_COMMIT);

    if (result != SYS_OK)
        return result;
    result = ConfigManager_GetCurrent(&s_config, &values);
    if (result != SYS_OK)
        return result;
    for (i = 0U; i < sizeof(nibble_index); ++i)
        values.oled[nibble_index[i]] = (command->arguments[0] >> (4U * i)) & 15U;
    values.oled[5] = command->arguments[1];
    values.oled[6] = command->arguments[2];
    values.last_menu = command->arguments[3];
    values.last_page = command->arguments[4];
    //只在用户显式保存时更新旧分区号，启动时保留 QFLASH 原始副本。
    values.storage_partition = VideoConfig_GetStorage()->partition;
    result = ConfigManager_GetDiagnostics(&s_config, &diagnostics);
    if (result == SYS_OK)
        result = ConfigManager_Stage(&s_config, &values, diagnostics.revision, Platform_TimeGetMs());
    return result == SYS_OK ? ConfigManager_Commit(&s_config, CONFIG_MAX_BUDGET_MS) : result;
}

//下次显式启动网络时使用配置值，启动阶段不创建网络实例。
SysResult_t AppV3ProductConfig_GetNetwork(NetworkServiceConfig_t *network)
{
    ConfigValues_t values;
    SysResult_t result = ConfigManager_GetCurrent(&s_config, &values);

    if (result == SYS_OK)
    {
        network->address_mode = (uint8_t)values.address_mode;
        network->service_mode = (uint8_t)values.network_mode;
        network->peer_ipv4 = values.peer_ipv4;
        network->peer_port = (uint16_t)values.peer_port;
        network->profile = (uint8_t)values.network_profile;
    }
    return result;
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
    status->boot_oled_valid = s_boot_oled_valid ? 1U : 0U;
    memcpy(status->boot_oled, s_boot_oled, sizeof(s_boot_oled));
    status->schema_version = CONFIG_SCHEMA_VERSION;
    status->saved_sequence = diagnostics.sequence;
    status->pending_save = diagnostics.dirty ? 1U : 0U;
    status->using_defaults = diagnostics.using_defaults ? 1U : 0U;
}
