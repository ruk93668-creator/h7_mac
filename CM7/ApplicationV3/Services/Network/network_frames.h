//由 NetworkTask 持有的 Camera 帧消息与网络私有 JPEG 副本。
#ifndef APP_V3_NETWORK_FRAMES_H
#define APP_V3_NETWORK_FRAMES_H

#include "eth_mjpeg.h"
#include "sys_result.h"
#include <stdbool.h>
#include <stdint.h>

//帧会话生命周期与Camera事务阶段分开管理
typedef enum
{
    NETWORK_FRAMES_STOPPED,  //没有活动会话及未退休资源
    NETWORK_FRAMES_PAUSED,   //关闭准入，继续处理旧 Camera 事务
    NETWORK_FRAMES_ACTIVE,   //允许消费者借用与申请新帧
    NETWORK_FRAMES_STOPPING  //关闭当前会话，等待 Camera 事务及私有借用退休
} NetworkFramesLifecycle_t;

typedef enum
{
    NETWORK_FRAME_ACQUIRED,
    NETWORK_FRAME_UNAVAILABLE,
    NETWORK_FRAME_INVALID
} NetworkFrameAcquire_t;

typedef struct
{
    const uint8_t *data; //AXI SRAM 私有 JPEG 副本，仅借用期间可读
    uint16_t length;    //完整 JPEG 有效字节数
    uint32_t crc32;     //完整 JPEG 的 CRC32
    uint32_t offer_ms;  //Camera FRAME_OFFER.timestamp_ms，按 uint32_t 回绕
} NetworkFrameView_t;

//以下入口由NetworkTask串行调用，不能从ISR或其他任务直接借帧。
//取得常驻HTTP回调表无需开启帧会话。
const EthMjpegSource_t *NetworkFrames_Source(void);
//仅在已退休时建立新会话，初始暂停。错误调用返回 SYS_ERR_INVALID_STATE。
SysResult_t NetworkFrames_Begin(void);
//停止新借用，撤回尚未发布的帧并取消待完成的请求。现有借用仍需归还。
void NetworkFrames_Pause(void);
//仅从暂停恢复。旧事务或借用未完全退休时返回 SYS_ERR_BUSY。
SysResult_t NetworkFrames_Resume(void);
//每轮限量推进 Camera 消息。仅 ACTIVE 可以发出新请求。
void NetworkFrames_Poll(void);
//连续消费者归还私有视图后及时申请下一帧；仅 ACTIVE 且无借用、成品及旧事务时提交。
//由 NetworkTask 调用，不等待 Camera；队列满时保留需求，不会覆盖正在发送的副本。
void NetworkFrames_RequestNext(void);
//关闭当前会话。所有原始帧及私有借用归还后才进入 STOPPED。
void NetworkFrames_BeginStop(void);
//仅 STOPPED 且没有帧资源或待发需求时返回 true。
bool NetworkFrames_Retired(void);
//仅检查 Camera 事务及私有借用是否归还，可在会话进行中查询。
bool NetworkFrames_Drained(void);

//仅ACTIVE可以借用，HTTP与UDP Video共用唯一副本，不能并发借用。
//成功时返回单一只读视图及匹配token，归还前数据保持有效。
//失败清空可用输出。到达 UINT32_MAX 后拒绝新的借用，编号不会回绕。
NetworkFrameAcquire_t NetworkFrames_AcquireView(NetworkFrameView_t *view, uint32_t *token);
//归还当前匹配的 token。错值返回 SYS_ERR_INVALID_ARG，无借用时返回 SYS_ERR_INVALID_STATE。
SysResult_t NetworkFrames_ReleaseView(uint32_t token);

#endif
