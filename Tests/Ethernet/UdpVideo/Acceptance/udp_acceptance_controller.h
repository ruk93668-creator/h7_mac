#ifndef UDP_ACCEPTANCE_CONTROLLER_H
#define UDP_ACCEPTANCE_CONTROLLER_H

#include "../../../../CM7/ApplicationV3/Services/Network/network_service.h"

//验收专用命令，revision最后发布；CPU暂停时修改载荷，恢复后由Control按值锁存。
//发布区保持不变，直到同编号出现在accepted_revision或rejected_revision；BUSY不是终结。
//BUSY不需要新revision，后续轮询自动重试；已接纳后再改发布区不影响固定前台副本。
typedef enum
{
    UDP_ACCEPTANCE_H0_START = 1,
    UDP_ACCEPTANCE_STREAM_START,
    UDP_ACCEPTANCE_STOP,
    UDP_ACCEPTANCE_RESTART,
    UDP_ACCEPTANCE_QUERY
} UdpAcceptanceOperation_t;

typedef enum
{
    UDP_ACCEPTANCE_IDLE,
    UDP_ACCEPTANCE_CAMERA_QUERY_WAIT,
    UDP_ACCEPTANCE_NETWORK_START_WAIT,
    UDP_ACCEPTANCE_NETWORK_READY_WAIT,
    UDP_ACCEPTANCE_H0_READY,
    UDP_ACCEPTANCE_CAMERA_START_WAIT,
    UDP_ACCEPTANCE_STREAMING,
    UDP_ACCEPTANCE_NETWORK_STOP_WAIT,
    UDP_ACCEPTANCE_CAMERA_STOP_WAIT,
    UDP_ACCEPTANCE_DONE,
    UDP_ACCEPTANCE_UNCERTAIN,
    UDP_ACCEPTANCE_FAULT
} UdpAcceptanceState_t;

typedef struct
{
    uint32_t revision;//非零递增发布编号，不随生命周期重置
    uint32_t operation;//UdpAcceptanceOperation_t
    NetworkServiceConfig_t config;//固定静态 UDP Video 配置的按值输入
} UdpAcceptanceCommand_t;

//前台意图与生产命令分开记账。DISPATCHED只证明已创建实际命令身份，不代表硬件完成。
typedef enum
{
    UDP_ACCEPTANCE_FOREGROUND_NONE,
    UDP_ACCEPTANCE_FOREGROUND_QUEUED,
    UDP_ACCEPTANCE_FOREGROUND_DISPATCHED,
    UDP_ACCEPTANCE_FOREGROUND_CANCELLED,
    UDP_ACCEPTANCE_FOREGROUND_FAILED
} UdpAcceptanceForegroundState_t;

typedef struct
{
    uint32_t state;//UdpAcceptanceState_t，只描述验收进度
    uint32_t heartbeat;//Control 已完成的验收轮询次数
    uint32_t accepted_revision;//最近已接纳的调试意图，可能仍在等待QUERY终结
    uint32_t rejected_revision;//最近终结拒绝的调试命令，不包含可重试BUSY
    SysResult_t command_result;//最近接纳结果；SYS_OK不等于生产服务已入队或硬件完成
    SysResult_t first_fault;//本次启动以来首个验收故障，不被清理覆盖
    SysResult_t cleanup_result;//最近完整清理或清理失败结果
    uint32_t pending_service;//RuntimeEventTarget_t
    uint32_t pending_operation;//实际生产服务操作编号
    uint32_t pending_id;//已分配的单调生产命令编号
    uint32_t pending_accepted;//命令已真实入队，禁止重复提交
    uint32_t uncertain;//已超时但仍保留在途身份或资源
    uint32_t network_owned;//本控制器已成功入队过 Network START
    uint32_t camera_owned;//本控制器已成功入队过 Camera START
    uint32_t terminal_count;//接纳的匹配真实硬件终结数
    uint32_t callback_rejected;//匹配身份但格式或序号不符
    uint32_t callback_foreign;//不属于当前命令的合法结果
    AppV3ServiceEvent_t network;//最近匹配的 Network 硬件终结副本
    AppV3ServiceEvent_t camera;//最近匹配的 Camera 硬件终结副本
    //尾部追加诊断，旧状态字段偏移保持不变。
    uint32_t queued_revision;//固定前台槽的发布编号，零表示槽空
    uint32_t queued_operation;//等待QUERY终结的START或RESTART，槽空时为零
    uint32_t queued_started_ms;//前台按值接纳时刻，槽空时为零
    uint32_t foreground_revision;//最近接纳的前台意图编号，派发或取消后仍保留
    uint32_t foreground_operation;//最近前台操作，不代表在途生产操作
    uint32_t foreground_state;//UdpAcceptanceForegroundState_t
    SysResult_t foreground_result;//派发接纳结果或取消原因，不替代异步硬件终结
    uint32_t busy_revision;//最近暂态BUSY的发布编号；该编号未消耗且会自动重试
} UdpAcceptanceStatus_t;

extern volatile UdpAcceptanceCommand_t g_udp_acceptance_command;
//只读验收快照；不得通过修改pending字段或清除首次故障改变控制流程。
extern volatile UdpAcceptanceStatus_t g_udp_acceptance_status;

//返回唯一允许配置，192.168.50.2 -> 192.168.50.10:5600，Profile 1。
NetworkServiceConfig_t UdpAcceptance_DefaultConfig(void);
//仅真实 ControlTask 在业务 BOOT 就绪后调用一次。订阅 context 为模块静态存储。
//SYS_OK 表示已登记；重复返回 ALREADY_EXISTS，未就绪返回 BUSY，不启动硬件。
SysResult_t UdpAcceptance_Init(void);
//仅 Control 调用，先由调用者 Drain 业务结果，再推进本状态机。
//本函数不阻塞、不调用 Raw API，不直接持有 Frame Lease、PCB 或 DMA 资源。
//QUERY在途时，单个合法START/RESTART可按值排队；必须等原身份真实终结后才派发。
//SYS_ERR_BUSY不消耗revision，保留同一发布则后续轮询自动重试；STOP优先取消未派发意图。
//非法载荷、状态或重放为终结拒绝。停止、故障、QUERY超时或Abort后不会偷偷派发旧意图。
void UdpAcceptance_Poll(void);
//仅 Control 记录外层错误并请求有序清理；在途命令身份保留至真实终结。
//未初始化时只登记失败，不初始化或访问生产资源。
void UdpAcceptance_Abort(SysResult_t reason);


//验收 Control 的 BOOT 对象属于调用者，必须覆盖所有启动回调的存续期。
typedef struct
{
    AppV3EventLoop_t loop;
    AppV3Queue_t startup_queue;
    TickType_t started;
    bool prepared;
    bool controller_attempted;
    bool controller_initialized;
} UdpAcceptanceBoot_t;

//只在真实 Control 上下文运行，先订阅原启动队列，再释放原 BOOT 屏障。
//失败保留原错误，不创建第二个服务、任务、TCB 或消息队列。
SysResult_t UdpAcceptance_ControlBootPrepare(UdpAcceptanceBoot_t *boot);
//执行一个原 Control 调度轮次，包含结果消费、验收推进、等待与启动期限检查。
//BOOT 对象及其 started 回调上下文在返回后仍必须有效。
SysResult_t UdpAcceptance_ControlStep(UdpAcceptanceBoot_t *boot);

#endif
