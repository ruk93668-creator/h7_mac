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
    //业务回调共用本地事务状态，只允许登记的 ControlTask 推进。
    return App_MessagesIsOwner(RUNTIME_TARGET_CONTROL);
}

//只读挂载与录像采用同一Storage服务的不同正式动作。
static uint32_t ProductControl_Component(const IpcProductCommand_t *command)
{
    //按产品目标选择监督器组件，SD 挂载和录像在监督器中分别跟踪。
    switch (command->target)
    {
    case IPC_PRODUCT_CAMERA:
        return APP_V3_PIPE_CAMERA;
    case IPC_PRODUCT_USB:
        return APP_V3_PIPE_USB;
    case IPC_PRODUCT_STORAGE:
        //文件浏览交给挂载组件，录像命令以及录制期间的查询按录像组件处理。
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
    //挂载与录像共用 Storage 的完成事件，其余组件各自读取所属服务的事件。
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

    //Camera 配置由采集服务校验，Storage 配置先暂存为期望值。
    if (command->target == IPC_PRODUCT_CAMERA)
        return CameraService_ValidateProductProfile(value[0], value[1], value[2], value[3]);
    if (command->target == IPC_PRODUCT_STORAGE)
        return AppV3ProductConfig_StageProfile(command, Platform_TimeGetMs());
    if (command->target != IPC_PRODUCT_NETWORK)
        return SYS_ERR_NOT_SUPPORTED;
    //共享协议使用 32 位字，转换为网络服务的窄字段前先检查可表示范围。
    if (value[0] > UINT8_MAX || value[1] > UINT8_MAX || value[3] > UINT16_MAX || value[4] > UINT8_MAX)
        return SYS_ERR_INVALID_ARG;

    network.version = NETWORK_SERVICE_CONFIG_VERSION;
    network.size = NETWORK_SERVICE_CONFIG_BYTES;
    network.address_mode = (uint8_t)value[0];
    network.service_mode = (uint8_t)value[1];
    network.peer_ipv4 = value[2];
    network.peer_port = (uint16_t)value[3];
    network.profile = (uint8_t)value[4];
    //监督器接受配置后才将该网络配置暂存为用户偏好。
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
    //System 与配置查询直接使用快照，业务尚未就绪时也可回应。
    if (command->operation == IPC_PRODUCT_QUERY &&
        (command->target == IPC_PRODUCT_SYSTEM || command->target == IPC_PRODUCT_CONFIG))
        return SYS_OK;
    if (!AppV3_BusinessReady())
        return SYS_ERR_INVALID_STATE;
    //保存、偏好和配置参数由各自入口同步受理，其余动作走监督器。
    if (command->operation == IPC_PRODUCT_SAVE_CONFIG && command->target == IPC_PRODUCT_CONFIG)
        return AppV3ProductConfig_Save(command);
    if (command->target == IPC_PRODUCT_CONFIG)
        return AppV3ProductConfig_StagePreference(command, Platform_TimeGetMs());
    if (command->operation == IPC_PRODUCT_SET_PROFILE)
        return ProductControl_Configure(command);
    result = AppV3Supervisor_Read(&s_control.supervisor);
    if (result != SYS_OK)
        return result;

    //记下本次操作的目标、期望状态与开始时间，后续轮询据此判定是否完成。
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
        //监督器尚无期望配置时，首次启动先读取产品网络配置，再交给监督器校验。
        NetworkServiceConfig_t network = {0};

        network.version = NETWORK_SERVICE_CONFIG_VERSION;
        network.size = NETWORK_SERVICE_CONFIG_BYTES;
        result = AppV3ProductConfig_GetNetwork(&network);
        if (result == SYS_OK)
            result = AppV3Supervisor_ConfigureNetwork(network);
        if (result != SYS_OK)
            return result;
    }
    //把菜单动作交给对应监督器入口，后续通过同一笔事务查询实际结果。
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

    //监督器受理后才暂存启停偏好，实际状态仍须等服务报告。
    if (command->operation == IPC_PRODUCT_SET_ENABLED)
        (void)AppV3ProductConfig_StageEnabled(command->target, s_control.enabled, Platform_TimeGetMs());
    *pending = true;
    if (command->operation == IPC_PRODUCT_QUERY || command->operation == IPC_PRODUCT_BROWSE_FILE ||
        (command->operation == IPC_PRODUCT_RECOVER && s_control.component != APP_V3_PIPE_NETWORK))
    {
        //单步操作必须拿到命令号，才能在后续轮询中识别属于它的完成事件。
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
    //单步命令按邮箱编号跟踪，超时或缺少匹配事件都不能判为成功。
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
        //只接收对应硬件命令的事件，恢复成功还要求硬件回到 READY。
        if (event != NULL && event->real_hardware && event->command_id == s_control.command_id)
        {
            if (event->result == SYS_OK && s_control.recovering && event->hardware.state != APP_V3_HW_READY)
                return SYS_ERR_PROTOCOL;
            return event->result;
        }
        return status->first_fault != SYS_OK ? status->first_fault : SYS_ERR_PROTOCOL;
    }
    //多步启停先等待监督器执行完依赖计划，再检查故障和组件当前状态。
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

        //录像启动还要等实际文件打开；显式选号时核对文件号，自动选号接受有效文件。
        result = StorageService_ReadProductStatus(&storage);
        if (result == SYS_OK)
        {
            if ((storage.service.valid_flags & storage.service.flags & IPC_PRODUCT_FAULT) != 0U)
                return storage.service.first_fault != SYS_OK ? storage.service.first_fault : SYS_ERR_IO;
            if (storage.file_valid != 0U)
                return s_control.file_number == 0U || storage.file_number == s_control.file_number ? SYS_OK : SYS_ERR_PROTOCOL;
        }
        //尚未看到文件时保留在途标志，超过录像启动时限则报告超时。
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
    //系统状态与配置可在业务初始化期间采样，供菜单显示启动进度。
    (void)ProductSystem_Sample(Platform_TimeGetMs(), &s_control.system);
    snapshot->system = s_control.system;
    AppV3ProductConfig_ReadStatus(&snapshot->config);
    if (!AppV3_BusinessReady())
        return;

    //按服务读取各自发布的副本，控制任务不直接访问设备或查询硬件。
    (void)CameraService_ReadProductStatus(&snapshot->camera);
    (void)UsbService_ReadProductStatus(&snapshot->usb);
    (void)StorageService_ReadProductStatus(&snapshot->storage);
    (void)NetworkService_ReadProductStatus(&snapshot->network);
}

//仅推进一次异步协调，不在IPC轮次阻塞Control。
void AppV3_ProductControlPoll(void)
{
    //使用 IPC 服务最近的对端状态决定是否接收新命令，本轮只推进一次。
    if (IPC_Service_GetRuntimeStatus(&s_control.ipc) != SYS_OK)
        return;
    (void)IPC_ProductServer_Poll(&s_business, Platform_TimeGetMs(), s_control.ipc.peer_state == IPC_PEER_ONLINE);
}
