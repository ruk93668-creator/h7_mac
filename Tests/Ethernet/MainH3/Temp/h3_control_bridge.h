#ifndef H3_CONTROL_BRIDGE_H
#define H3_CONTROL_BRIDGE_H

#include "supervisor.h"
#include "h3_test_service.h"

#define H3_CONTROL_VERSION 1U

typedef enum
{
    H3_COMMAND_NONE = 0,
    H3_COMMAND_START,
    H3_COMMAND_STOP,
    H3_COMMAND_RESTART
} H3ControlOperation_t;

//先填写operation/run_id/config，最后发布递增revision；只在测试镜像存在。
typedef struct
{
    uint32_t version;
    uint32_t revision;
    uint32_t operation;
    uint32_t run_id;
    NetworkServiceConfig_t config;
} H3ControlCommand_t;

typedef enum
{
    H3_PHASE_IDLE = 0,
    H3_PHASE_QUEUE_ARM,
    H3_PHASE_WAIT_ARM,
    H3_PHASE_SUPERVISOR_REQUEST,
    H3_PHASE_WAIT_SUPERVISOR,
    H3_PHASE_QUEUE_MARKER,
    H3_PHASE_WAIT_MARKER,
    H3_PHASE_COMPLETE,
    H3_PHASE_FAULT,
    H3_PHASE_ABORT_REQUEST,
    H3_PHASE_WAIT_ABORT
} H3ControlPhase_t;

typedef struct
{
    uint32_t heartbeat;
    uint32_t phase;
    uint32_t accepted_revision; //真实测试邮箱接受后的前台命令
    uint32_t completed_revision; //前台事务已终结，不表示资源已经退休
    uint32_t rejected_revision; //已终结的非法输入，不包括BUSY
    uint32_t deferred_revision; //在途时的新命令，未消耗其revision
    uint32_t active_revision;
    uint32_t operation;
    uint32_t run_id;
    uint32_t test_pending_id; //仅匹配真实事件后才能退休
    uint32_t test_pending_operation;
    uint32_t test_events;
    uint32_t stale_events;
    uint32_t timeout_events;
    SysResult_t command_result;
    SysResult_t test_result; //真实测试邮箱的最近终结，不代表硬件状态
    SysResult_t cleanup_result; //超时后的Supervisor STOP结果，未完成保持BUSY
    SysResult_t first_fault; //整个测试会话的首错，不被新命令清除
    bool timed_out;
    bool cleanup_requested;
    NetworkServiceConfig_t frozen_config;
    AppV3SupervisorStatus_t supervisor; //Control公开API取得的值快照
} H3ControlStatus_t;

extern volatile H3ControlCommand_t g_h3_command;
extern volatile H3ControlStatus_t g_h3_status;

//仅Control且V3 BOOT已完成后订阅真实测试服务终结；重复调用返回ALREADY_EXISTS。
SysResult_t H3Control_Init(void);
//包含测试接入和原Supervisor Poll；实际ControlTask及其栈/TCB均保持原实现。
//只由Control短时调用，不等待硬件，不发NetworkService内部命令。
void H3Control_Poll(void);

#endif
