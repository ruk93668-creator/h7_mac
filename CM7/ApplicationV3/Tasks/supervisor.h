#ifndef CM7_V3_SUPERVISOR_H
#define CM7_V3_SUPERVISOR_H

#include "../Runtime/service_events.h"
#include "../Services/Network/network_service.h"

//监督器中Camera采集组件的活动位
#define APP_V3_PIPE_CAMERA  1U
//监督器中USB视频组件的活动位
#define APP_V3_PIPE_USB     2U
//监督器中录像组件的活动位
#define APP_V3_PIPE_RECORD  4U
//网络视频消费者依赖Camera，启动先相机、停止先网络
#define APP_V3_PIPE_NETWORK 8U
//只读挂载独占Storage实例，不持有Camera依赖。
#define APP_V3_PIPE_SD_MOUNT 16U

//网络配置和状态均由Control持有，快照不借用调用者的存储
//active仅在START/RESTART真实终结且当前模式端点就绪后确认
typedef struct
{
    NetworkServiceConfig_t desired_config; //下次显式启动或重启采用的期望值
    NetworkServiceConfig_t active_config; //最近已确认生效的实例配置
    NetworkServiceConfig_t pending_config; //当前网络事务独立持有的配置
    uint32_t desired_revision; //每次成功配置后递增，不随入队提前生效
    uint32_t active_revision; //已确认实例对应的期望配置代号
    uint32_t pending_revision; //当前事务采用的配置代号
    uint32_t pending_id; //当前Network邮箱命令的真实身份
    uint32_t pending_operation; //当前实际邮箱操作，门禁阶段为QUERY
    uint32_t requested_operation; //本次上层请求的START、STOP或RESTART
    SysResult_t result; //上层流程进行中为BUSY，结束后保留实际结果
    bool desired_valid; //上层已经提交了通过版本和模式校验的配置
    bool active_valid; //active_config仍有当前实例的确认依据
    bool pending_valid; //当前网络命令或就绪门禁持有配置快照
    bool desired_running; //上层仍期望网络运行，STOP立即撤销此意图
    bool instance_owned; //真实结果表明网络尚未证明完整退休
    bool ready; //最近匹配QUERY确认了Link、IP及当前模式端点
    bool recovering; //真实业务快照表明服务正在推进一次自动恢复
} AppV3SupervisorNetworkStatus_t;

//由Control发布的组件状态与当前业务进展
typedef struct
{
    //已确认处于活动状态的组件集合
    uint32_t active;
    //还缺少终结证据的组件集合，保留对其依赖
    uint32_t uncertain;
    //当前步骤等待的命令号
    uint32_t pending_id;
    //当前步骤的目标组件位
    uint32_t pending_component;
    //本事务首个错误，后续清理结果不得覆盖
    SysResult_t first_fault;
    //有多组件依赖计划正在推进
    bool planning;
    //标记真实结果等待已超时，仍需处理迟到结果
    bool timed_out;
    //录像使用的采集配置或监督器观察到的Camera结果
    AppV3ServiceEvent_t camera;
    //监督器最后收到的USB业务终结
    AppV3ServiceEvent_t usb;
    //最近收到的Storage终结结果及真实卷状态
    AppV3ServiceEvent_t storage;
    //最近收到的Network真实终结，不以命令入队代替资源退休
    AppV3ServiceEvent_t network;
    //业务配置与真实运行结果分开保存，只有Control可读写
    AppV3SupervisorNetworkStatus_t network_config;
} AppV3SupervisorStatus_t;

//仅ControlTask调用。Set返回计划已受理；实际启停结果通过Read取得。
SysResult_t AppV3Supervisor_Set(uint32_t components, uint32_t file_number);
//只修改一个明确业务组件的期望值，保留其他业务及现有录像编号。
SysResult_t AppV3Supervisor_SetProductComponent(uint32_t component, bool enabled, uint32_t file_number);
//由Control请求显式恢复；Network等同StopNetwork，重新启动须显式Restart
SysResult_t AppV3Supervisor_Recover(uint32_t component);
//由Control请求刷新指定组件的真实状态
SysResult_t AppV3Supervisor_Query(uint32_t component);
//由Control发起只读目录查询，沿用Storage回执。
SysResult_t AppV3Supervisor_Browse(uint32_t index);
//复制监督器当前只读状态，供协调调用者查询
SysResult_t AppV3Supervisor_Read(AppV3SupervisorStatus_t *status);
//仅Control调用，按值保存期望配置，不创建资源或隐式重启。
//支持明确Static/DHCP和HTTP/UDP Video；Static沿用板级192.168.50.2/24。
//DHCP回退和Echo不作为正式视频配置，Raw相机返回NOT_SUPPORTED。
//版本、长度、目的地址/Profile非法时不改变旧配置；有在途计划返回BUSY。
SysResult_t AppV3Supervisor_ConfigureNetwork(NetworkServiceConfig_t config);
//按当前期望配置启动，先确认Camera依赖；SYS_OK仅表示协调计划受理。
//已有不同配置的实例必须显式Restart，不能以Start静默替换。
SysResult_t AppV3Supervisor_StartNetwork(void);
//撤销运行和自动恢复意图，保留在途身份，网络退休后才移除Camera依赖。
SysResult_t AppV3Supervisor_StopNetwork(void);
//校验并冻结当前期望配置，旧资源完整退休后再启动新实例。
SysResult_t AppV3Supervisor_RestartNetwork(void);
//仅Control复制配置及事务快照；不读取NetworkTask内部PCB或跨任务可变状态。
SysResult_t AppV3Supervisor_ReadNetwork(AppV3SupervisorNetworkStatus_t *status);
//由Control按依赖顺序推进业务计划和等待结果
void AppV3Supervisor_Poll(void);

//仅Control可证明当前没有在途事务或活动组件。
SysResult_t AppV3Supervisor_CheckConfigIdle(void);

#endif
