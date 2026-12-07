#ifndef APP_V3_NETWORK_PRODUCT_H
#define APP_V3_NETWORK_PRODUCT_H

#include "ipc_product.h"
#include <stdbool.h>

//采样超过一秒不能再作为当前硬件状态，单位为毫秒。
#define NETWORK_PRODUCT_MAX_AGE_MS 1000U
//速率至少覆盖半秒，避免把同一Tick或一次突发当作稳定速率。
#define NETWORK_PRODUCT_RATE_WINDOW_MS 500U

//NetworkTask私有采样输入，不通过IPC传递指针或协议栈对象。
typedef struct
{
    bool initialized; //本服务已经登记并绑定唯一协议栈所有者。
    bool instance; //当前网络实例已经建立，可能仍等待链路或退休。
    bool link_valid; //最近PHY轮询成功且没有超过采样期限。
    bool link_up; //已核验的netif物理链路状态。
    bool ipv4_valid; //本实例的实际地址有静态或有效租约依据。
    bool endpoint_ready; //当前模式的真实端点及协议准入已经成立。
    bool udp_mode; //活动配置选择独立UDP JPEG发送。
    bool udp_running; //UDP实例和帧源均已通过准入，未在排空。
    bool recovering; //正在退休、冷却或等待自动恢复端点。
    bool current_fault; //当前故障，不能仅从历史first_fault推导。
    uint32_t ipv4; //按高位到低位保存四个IPv4字节，例如C0A83202。
    uint32_t frames_sent; //开机累计被lwIP接纳的完整UDP帧。
    uint32_t bytes_sent; //开机累计被lwIP接纳的UDP数据字节，包含视频头。
    uint32_t send_errors; //开机累计UDP发送错误，不等同于MAC丢包数。
    SysResult_t result; //最近一次明确结果或当前采样错误。
    SysResult_t first_fault; //现有Service保留的运行事务首错。
} NetworkProductFacts_t;

//只允许NetworkTask在开始新实例前绑定累计错误起点并撤销旧速率基线。
SysResult_t NetworkProduct_BeginInstance(uint32_t send_errors);

//只允许NetworkTask发布实际采样；不得从Control或ISR伪造事实。
SysResult_t NetworkProduct_Publish(const NetworkProductFacts_t *facts);

//服务发布失败时撤销读取资格，不改变网络资源生命周期。
void NetworkProduct_Invalidate(void);

#endif
