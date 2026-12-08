#include "product_control.h"
#include "product_system.h"
#include "supervisor.h"
#include "ipc_product_server.h"
#include "ipc_service.h"
#include "platform_time.h"
#include "../Core/app_services.h"
#include "../Core/product_configuration.h"
#include "../Services/Camera/camera_service.h"
#include "../Services/Storage/storage_service.h"
#include "../Services/USB/usb_service.h"
#include <stddef.h>

//录像启动含文件实际打开，使用单一毫秒期限等待可核验身份。
#define PRODUCT_RECORD_START_MS 10000U

//Control独占当前业务身份，响应必须等待对应服务的真实终结。
static struct
{
    AppV3SupervisorStatus_t supervisor; //当前轮使用的本地监督状态。
    IpcRuntimeStatus_t ipc; //原IPC服务已发布的连接观察。
    IpcProductSystemStatus_t system; //低频采样，不随每次产品发布重复扫描任务。
    uint32_t component; //当前协调的业务组件位。
    uint32_t command_id; //单步查询或恢复在原邮箱中的真实命令号。
    uint32_t file_number; //录像开始时必须看到这一实际文件。
    uint32_t started_ms; //业务受理的本核时刻。
    bool record_start; //实际文件打开后才确认录像启动。
    bool enabled; //生命周期动作的预期结果。
    bool recovering; //成功恢复只依赖本次结果及真实READY。
} s_control;

static bool ProductControl_IsOwner(void);
static SysResult_t ProductControl_Begin(const IpcProductCommand_t *command, bool *pending);
static SysResult_t ProductControl_Poll(bool *pending);
static void ProductControl_Snapshot(IpcProductSnapshot_t *snapshot);
static uint32_t ProductControl_Component(const IpcProductCommand_t *command);
static const AppV3ServiceEvent_t *ProductControl_Event(uint32_t component);
static SysResult_t ProductControl_Configure(const IpcProductCommand_t *command);

//端口永久绑定现有ControlTask，不创建独立执行者。
static const IpcProductServerPort_t s_business = {
    ProductControl_Begin, ProductControl_Poll, ProductControl_Snapshot, ProductControl_IsOwner
};

//只允许已登记的Control任务驱动命令和采样。
static bool ProductControl_IsOwner(void)
{
    return App_MessagesIsOwner(RUNTIME_TARGET_CONTROL);
}

//只读挂载与录像采用同一Storage服务的不同正式动作。
static uint32_t ProductControl_Component(const IpcProductCommand_t *command)
{
    switch (command->target)
    {
    case IPC_PRODUCT_CAMERA:
        return APP_V3_PIPE_CAMERA;
    case IPC_PRODUCT_USB:
        return APP_V3_PIPE_USB;
    case IPC_PRODUCT_STORAGE:
        if (command->operation == IPC_PRODUCT_BROWSE_FILE)
            return APP_V3_PIPE_SD_MOUNT;
        if (command->operation == IPC_PRODUCT_SET_RECORDING ||
            (command->operation != IPC_PRODUCT_SET_ENABLED &&
             ((s_control.supervisor.active | s_control.supervisor.uncertain) & APP_V3_PIPE_RECORD) != 0U))
            return APP_V3_PIPE_RECORD;
        return APP_V3_PIPE_SD_MOUNT;
    case IPC_PRODUCT_NETWORK:
        return APP_V3_PIPE_NETWORK;
    default:
        return 0U;
    }
}

//只取与原命令所属目标一致的事件槽。
static const AppV3ServiceEvent_t *ProductControl_Event(uint32_t component)
{
    switch (component)
    {
    case APP_V3_PIPE_CAMERA:
        return &s_control.supervisor.camera;
    case APP_V3_PIPE_USB:
        return &s_control.supervisor.usb;
    case APP_V3_PIPE_RECORD:
    case APP_V3_PIPE_SD_MOUNT:
        return &s_control.supervisor.storage;
    case APP_V3_PIPE_NETWORK:
        return &s_control.supervisor.network;
    default:
        return NULL;
    }
}

//当前Camera只接受已登记的编译模式；Network复用正式配置校验与启动策略。
static SysResult_t ProductControl_Configure(const IpcProductCommand_t *command)
{
    const uint32_t *value = command->arguments;
    NetworkServiceConfig_t network = {0};
    SysResult_t result;

    if (command->target == IPC_PRODUCT_CAMERA)
        return CameraService_ValidateProductProfile(value[0], value[1], value[2], value[3]);
    if (command->target == IPC_PRODUCT_STORAGE)
        return AppV3ProductConfig_StageProfile(command, Platform_TimeGetMs());
    if (command->target != IPC_PRODUCT_NETWORK)
        return SYS_ERR_NOT_SUPPORTED;
    if (value[0] > UINT8_MAX || value[1] > UINT8_MAX || value[3] > UINT16_MAX || value[4] > UINT8_MAX)
        return SYS_ERR_INVALID_ARG;

    network.version = NETWORK_SERVICE_CONFIG_VERSION;
    network.size = NETWORK_SERVICE_CONFIG_BYTES;
    network.address_mode = (uint8_t)value[0];
    network.service_mode = (uint8_t)value[1];
    network.peer_ipv4 = value[2];
    network.peer_port = (uint16_t)value[3];
    network.profile = (uint8_t)value[4];
    result = AppV3Supervisor_ConfigureNetwork(network);
    if (result == SYS_OK)
        (void)AppV3ProductConfig_StageProfile(command, Platform_TimeGetMs());
    return result;
}

//受理结果与业务终结分开，系统查询只刷新增量快照。
static SysResult_t ProductControl_Begin(const IpcProductCommand_t *command, bool *pending)
{
    SysResult_t result;

    *pending = false;
    if (command->operation == IPC_PRODUCT_QUERY &&
        (command->target == IPC_PRODUCT_SYSTEM || command->target == IPC_PRODUCT_CONFIG))
        return SYS_OK;
    if (!AppV3_BusinessReady())
        return SYS_ERR_INVALID_STATE;
    if (command->target == IPC_PRODUCT_CONFIG)
        return AppV3ProductConfig_StagePreference(command, Platform_TimeGetMs());
    if (command->operation == IPC_PRODUCT_SET_PROFILE)
        return ProductControl_Configure(command);
    result = AppV3Supervisor_Read(&s_control.supervisor);
    if (result != SYS_OK)
        return result;

    s_control.component = ProductControl_Component(command);
    s_control.command_id = 0U;
    s_control.file_number = command->operation == IPC_PRODUCT_SET_RECORDING ? command->arguments[1] : 0U;
    s_control.started_ms = Platform_TimeGetMs();
    s_control.enabled = command->arguments[0] != 0U;
    s_control.record_start = command->operation == IPC_PRODUCT_SET_RECORDING && s_control.enabled;
    s_control.recovering = command->operation == IPC_PRODUCT_RECOVER;
    if (command->operation == IPC_PRODUCT_SET_ENABLED && s_control.component == APP_V3_PIPE_NETWORK &&
        s_control.enabled && !s_control.supervisor.network_config.desired_valid)
    {
        //首次显式启动向板卡直连电脑 192.168.50.10:5600 发送 UDP JPEG。
        NetworkServiceConfig_t network = {0};

        network.version = NETWORK_SERVICE_CONFIG_VERSION;
        network.size = NETWORK_SERVICE_CONFIG_BYTES;
        network.address_mode = ETH_ADDRESS_STATIC;
        network.service_mode = NETWORK_SERVICE_MODE_UDP_VIDEO;
        network.peer_ipv4 = 0xC0A8320AU;
        network.peer_port = 5600U;
        network.profile = NETWORK_SERVICE_UDP_VIDEO_PROFILE_V1;
        result = AppV3Supervisor_ConfigureNetwork(network);
        if (result != SYS_OK)
            return result;
    }
    switch (command->operation)
    {
    case IPC_PRODUCT_SET_ENABLED:
    case IPC_PRODUCT_SET_RECORDING:
        result = AppV3Supervisor_SetProductComponent(s_control.component, s_control.enabled, command->arguments[1]);
        break;
    case IPC_PRODUCT_BROWSE_FILE:
        result = AppV3Supervisor_Browse(command->arguments[0]);
        break;
    case IPC_PRODUCT_QUERY:
        result = AppV3Supervisor_Query(s_control.component);
        break;
    case IPC_PRODUCT_RECOVER:
        s_control.enabled = false;
        result = AppV3Supervisor_Recover(s_control.component);
        break;
    default:
        return SYS_ERR_NOT_SUPPORTED;
    }
    if (result != SYS_OK)
        return result;

    if (command->operation == IPC_PRODUCT_SET_ENABLED)
        (void)AppV3ProductConfig_StageEnabled(command->target, s_control.enabled, Platform_TimeGetMs());
    *pending = true;
    if (command->operation == IPC_PRODUCT_QUERY || command->operation == IPC_PRODUCT_BROWSE_FILE ||
        (command->operation == IPC_PRODUCT_RECOVER && s_control.component != APP_V3_PIPE_NETWORK))
    {
        result = AppV3Supervisor_Read(&s_control.supervisor);
        if (result == SYS_OK)
            s_control.command_id = s_control.supervisor.pending_id;
        return s_control.command_id != 0U ? SYS_OK : SYS_ERR_PROTOCOL;
    }
    return SYS_OK;
}

//等待真实邮箱身份或完整依赖计划；未证明目标状态时不得发布成功。
static SysResult_t ProductControl_Poll(bool *pending)
{
    AppV3SupervisorStatus_t *status = &s_control.supervisor;
    const AppV3ServiceEvent_t *event;
    SysResult_t result = AppV3Supervisor_Read(status);

    *pending = false;
    if (result != SYS_OK)
        return result;
    if (s_control.command_id != 0U)
    {
        if (status->pending_id == s_control.command_id && !status->timed_out)
        {
            *pending = true;
            return SYS_ERR_BUSY;
        }
        if (status->timed_out)
            return SYS_ERR_TIMEOUT;
        event = ProductControl_Event(s_control.component);
        if (event != NULL && event->real_hardware && event->command_id == s_control.command_id)
        {
            if (event->result == SYS_OK && s_control.recovering && event->hardware.state != APP_V3_HW_READY)
                return SYS_ERR_PROTOCOL;
            return event->result;
        }
        return status->first_fault != SYS_OK ? status->first_fault : SYS_ERR_PROTOCOL;
    }
    if (status->planning && !status->timed_out)
    {
        *pending = true;
        return SYS_ERR_BUSY;
    }
    if (status->first_fault != SYS_OK)
        return status->first_fault;
    if ((status->uncertain & s_control.component) != 0U ||
        ((status->active & s_control.component) != 0U) != s_control.enabled)
        return SYS_ERR_PROTOCOL;
    if (s_control.record_start)
    {
        IpcProductStorageStatus_t storage;

        result = StorageService_ReadProductStatus(&storage);
        if (result == SYS_OK)
        {
            if ((storage.service.valid_flags & storage.service.flags & IPC_PRODUCT_FAULT) != 0U)
                return storage.service.first_fault != SYS_OK ? storage.service.first_fault : SYS_ERR_IO;
            if (storage.file_valid != 0U)
                return s_control.file_number == 0U || storage.file_number == s_control.file_number ? SYS_OK : SYS_ERR_PROTOCOL;
        }
        if (Platform_TimeGetMs() - s_control.started_ms >= PRODUCT_RECORD_START_MS)
            return SYS_ERR_TIMEOUT;
        *pending = true;
        return SYS_ERR_BUSY;
    }
    return SYS_OK;
}

//各模块提供所属任务发布的本地副本，查询失败时有效位保持空。
static void ProductControl_Snapshot(IpcProductSnapshot_t *snapshot)
{
    (void)ProductSystem_Sample(Platform_TimeGetMs(), &s_control.system);
    snapshot->system = s_control.system;
    AppV3ProductConfig_ReadStatus(&snapshot->config);
    if (!AppV3_BusinessReady())
        return;

    (void)CameraService_ReadProductStatus(&snapshot->camera);
    (void)UsbService_ReadProductStatus(&snapshot->usb);
    (void)StorageService_ReadProductStatus(&snapshot->storage);
    (void)NetworkService_ReadProductStatus(&snapshot->network);
}

//仅推进一次异步协调，不在IPC轮次阻塞Control。
void AppV3_ProductControlPoll(void)
{
    if (IPC_Service_GetRuntimeStatus(&s_control.ipc) != SYS_OK)
        return;
    (void)IPC_ProductServer_Poll(&s_business, Platform_TimeGetMs(), s_control.ipc.peer_state == IPC_PEER_ONLINE);
}
