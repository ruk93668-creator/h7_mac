//正式网络服务复用 ApplicationV3 的启动屏障、Record 和 Mailbox。
#ifndef APP_V3_NETWORK_SERVICE_H
#define APP_V3_NETWORK_SERVICE_H

#include "app_context.h"
#include "ipc_product.h"
#include "eth_http.h"
#include "eth_udp_video.h"
#include "eth_udp_tx.h"
#include "../../Runtime/service_mailbox.h"

//调试只读快照由 NetworkTask 更新；跨字段一致性请暂停 CPU 后读取。
//业务方通过 QUERY 的原有终结消息取得状态，不得写此镜像或读取 PCB。
typedef struct
{
    uint32_t used;//当前占用项数或字节数
    uint32_t peak;//运行期间峰值
    uint32_t errors;//分配失败累计值
} NetworkPoolStatus_t;

typedef struct
{
    uint32_t heartbeat;//网络任务轮询次数，不代表协议已就绪
    uint32_t ccr;//实际 SCB CCR，DCache 位为 0x10000
    uint32_t memory_valid;//最近 START 对 DMA MPU 窗口的检查结果
    uint32_t lifecycle;//AppV3HardwareState_t 的值
    uint32_t flags;//Link/IP/listener/client-open/UDP Video ready/recovering：1/2/4/8/16/32
    EthNetworkAddressStatus_t address;//DHCP 及当前地址，由唯一拥有者采样
    EthStatistics_t driver;//实际 MAC/DMA 统计，不能把 RBU 当作丢帧数
    EthTransportStats_t transport;//连接状态、发送环及 UDP 统计
    EthHttpStats_t http;//HTTP/MJPEG 状态与完整帧确认统计
    NetworkPoolStatus_t pbuf;//CPU 管理的 PBUF_POOL
    NetworkPoolStatus_t heap;//lwIP 静态 heap，单位字节
    NetworkPoolStatus_t tcp_pcb;//活动与 TIME_WAIT 共用的 PCB 池
    NetworkPoolStatus_t tcp_listen;//监听 PCB 池
    NetworkPoolStatus_t tcp_seg;//lwIP TCP 段池
    NetworkPoolStatus_t udp_pcb;//DHCP 与业务 UDP 共用池
    NetworkPoolStatus_t timers;//协议超时条目池
    EthResult_t last_driver_result;//最近链路采样或接口关闭的结果
    EthResult_t fault_driver;//当前运行事务首个故障的驱动分类
    SysResult_t first_fault;//自动恢复后仍保留首个运行故障
    SysResult_t stop_result;//最近一次资源退休的进行中或终结结果
    uint32_t mdio_streak;//连续失败的实际链路采样次数
    uint32_t recovery_attempts;//本次开机的自动重建次数
    uint32_t recovery_successes;//达到Link、IPv4和当前模式端点就绪的次数
    bool draining;//资源仍归本服务所有，禁止链路管理
    bool recovering;//等待退休、冷却或端点就绪
    EthUdpVideoStats_t udp_video;//视频分片与帧计数，以本机提交为准
    EthUdpTxStats_t udp_tx;//独立 TX PCB 与 ARP/PBUF 发送统计
} NetworkServiceStatus_t;

extern volatile NetworkServiceStatus_t g_network_status;

//普通任务复制NetworkTask发布的产品事实，不访问lwIP、MAC或调试镜像。
//未发布、ISR或超过一秒采样期限时拒绝，失败不修改调用者输出。
SysResult_t NetworkService_ReadProductStatus(IpcProductNetworkStatus_t *status);

//只有 NetworkTask 可以初始化、轮询和清理协议栈。
//初始化只发布软件服务，不把 PHY Link 或 DHCP 租约作为启动屏障。
SysResult_t AppV3_NetworkInit(const AppV3Context_t *context);
//仅用于 Record 发布前失败的回收，不代表运行中的网络停止。
void AppV3_NetworkDiscard(void);
//Registry 登记的常驻网络任务入口。
void AppV3_NetworkRun(void *argument);
//网络任务逐轮处理邮箱和资源，返回有界等待毫秒数。
uint32_t AppV3_NetworkAdvance(void);

//资源命令仅由Control中的Supervisor提交；登记任务可独立QUERY。
//START 参数低两位为 static/DHCP/fallback（0/1/2），0x100 选择 HTTP。
typedef enum
{
    NETWORK_SERVICE_START = 16,
    NETWORK_SERVICE_STOP,
    NETWORK_SERVICE_RESTART,
    NETWORK_SERVICE_QUERY,
    //Echo 服务向 argument 指定的网络字节序 IPv4 发起 TCP 5004 连接。
    //成功只表示发起；QUERY flags 的 0x08 表示已建立，连接错误由后续快照报告。
    NETWORK_SERVICE_CONNECT,
    //有序关闭 Client，实际退休仍由 STOP 的完整资源门禁确认。
    NETWORK_SERVICE_CLOSE_CLIENT
} NetworkServiceOperation_t;

//Supervisor仅在ControlTask提交资源操作，其他登记任务只允许QUERY。
//禁止ISR、临界区、NetworkTask自调度及阻塞等待；越权操作返回SYS_ERR_INVALID_STATE。
//command_id 必须非零，且在同一来源内单调递增；argument 复制为值，不借用调用者 Buffer。
//SYS_OK 仅表示入队，队满返回 SYS_ERR_BUSY；业务结果通过现有 Service Events 取得。
//STOP/RESTART 加入当前退休并取消自动重建，最多等待本轮 130 秒截止点。
//失败保留未退休资源，由显式 STOP/RESTART 开始新一轮有界退休。
//全局 lwIP 初始化和定时器持续存在；成功 STOP 只证明协议端点、netif、DMA 和帧租约已退出。
SysResult_t NetworkService_Request(uint32_t command_id,
    NetworkServiceOperation_t operation, uint32_t argument);

//三个业务模式互斥，切换模式必须先完整STOP
typedef enum
{
    NETWORK_SERVICE_MODE_ECHO = 0, //TCP 控制与 UDP 回送
    NETWORK_SERVICE_MODE_HTTP,    //HTTP/MJPEG
    NETWORK_SERVICE_MODE_UDP_VIDEO //单目标 UDP JPEG
} NetworkServiceMode_t;

#define NETWORK_SERVICE_CONFIG_VERSION 1U
#define NETWORK_SERVICE_CONFIG_BYTES 16U
#define NETWORK_SERVICE_UDP_VIDEO_PROFILE_V1 1U
#define NETWORK_SERVICE_UDP_VIDEO_READY 0x10U
//业务QUERY区分自动退休与恢复等待；历史first_fault不代表恢复后的当前状态
#define NETWORK_SERVICE_RECOVERING 0x20U

//实例配置属于NetworkTask；Active、Pending与Recovery各保存独立快照。
//Active表示成功建立的实例配置，Link/IP/当前模式端点就绪仍由QUERY确认。
//Network 邮箱按值保存的 V1 配置。字段宽度独立于编译器枚举大小。
typedef struct
{
    uint8_t version;      //NETWORK_SERVICE_CONFIG_VERSION
    uint8_t size;         //NETWORK_SERVICE_CONFIG_BYTES
    uint8_t address_mode; //EthNetworkAddressMode_t
    uint8_t service_mode; //NetworkServiceMode_t
    uint32_t peer_ipv4;   //UDP Video 目的 IPv4 的主机序整数，Echo/HTTP 为零
    uint16_t peer_port;   //UDP Video 目的 UDP 端口，Echo/HTTP 为零
    uint8_t profile;      //UDP Video 使用 NETWORK_SERVICE_UDP_VIDEO_PROFILE_V1，Echo/HTTP 为零
    uint8_t reserved[5];  //V1 必须为零
} NetworkServiceConfig_t;

//纯配置校验，不访问lwIP、不分配资源或改变当前实例，NULL返回INVALID_ARG。
//允许Supervisor在ControlTask中先校验；DHCP同网段等动态条件仍由NetworkTask检查。
SysResult_t NetworkService_ValidateConfig(const NetworkServiceConfig_t *config);

//仅Supervisor在ControlTask按值提交START/RESTART；SYS_OK只表示入队，结果沿用Service Events。
//结构或操作非法时返回 SYS_ERR_INVALID_ARG。动态地址的同网段检查由 NetworkTask 完成。
//入队前失败不产生回执，不改变当前服务。有效 RESTART 等旧资源退休后应用自己的配置。
SysResult_t NetworkService_RequestConfig(uint32_t command_id,
    NetworkServiceOperation_t operation, NetworkServiceConfig_t config);

#endif
