#ifndef H3_TEST_SERVICE_H
#define H3_TEST_SERVICE_H

#include "app_context.h"
#include "service_tasks.h"

//只记录测试事务与Control已确认的运行标记，不代表网络硬件ACK。
typedef enum
{
    H3_TEST_ARM = 16,
    H3_TEST_MARK_RUNNING,
    H3_TEST_MARK_STOPPED,
    H3_TEST_MARK_FAILED
} H3TestOperation_t;

typedef enum
{
    H3_TEST_IDLE = 0,
    H3_TEST_ARMED,
    H3_TEST_RUNNING,
    H3_TEST_STOPPED,
    H3_TEST_FAILED
} H3TestMarker_t;

typedef struct
{
    uint32_t heartbeat; //测试任务独立推进次数
    uint32_t commands; //真实邮箱取出的命令数
    uint32_t run_id; //当前按值保存的测试轮次
    uint32_t marker; //软件测试标记，不代替Supervisor资源事实
    uint32_t last_command_id;
    SysResult_t last_result;
    SysResult_t first_fault; //本次开机首错，后续成功不清除
} H3TestServiceStatus_t;

extern volatile H3TestServiceStatus_t g_h3_test_service;

//由验收Registry在测试任务内初始化，Record仍由原V3流程发布。
SysResult_t H3Test_Init(const AppV3Context_t *context);
//只回收Record发布前的未公开邮箱，不能用于取消在途网络操作。
void H3Test_Discard(void);
//复用原V3的BOOT、Mailbox和EventLoop，不直接访问任何硬件。
void H3Test_Run(void *argument);
uint32_t H3Test_Advance(void);

//仅Control提交16B普通命令，SYS_OK只表示入队，run_id按值保存。
//终结经真实V3 Business Event返回；忙时调用者保留相同command_id重试。
SysResult_t H3TestService_Request(uint32_t command_id, H3TestOperation_t operation, uint32_t run_id);

#endif
