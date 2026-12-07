#ifndef CM4_PRODUCT_NETWORK_H
#define CM4_PRODUCT_NETWORK_H

#include "ipc_product.h"
#include <stdbool.h>

//概览、地址、UDP速率和独立错误共七行，不直接操作显示设备。
#define PRODUCT_NETWORK_LINE_COUNT 7U
//每行包含末尾NUL，固定大小避免字符串越界。
#define PRODUCT_NETWORK_LINE_BYTES 32U
//地址模式与NetworkServiceConfig的V1定宽字段一致。
#define PRODUCT_NETWORK_STATIC 0U
//仅申请DHCP租约，不隐式使用静态回退。
#define PRODUCT_NETWORK_DHCP 1U
//允许已登记的192.168.50.2/24静态回退策略。
#define PRODUCT_NETWORK_DHCP_FALLBACK 2U
//Echo、HTTP和单目标UDP视频模式互斥。
#define PRODUCT_NETWORK_ECHO 0U
//安全菜单默认模式，目标主机字段必须全零。
#define PRODUCT_NETWORK_HTTP 1U
//UDP视频必须显式指定目的主机、端口和已认可的视频配置。
#define PRODUCT_NETWORK_UDP_VIDEO 2U
//目前唯一已登记的UDP JPEG分片配置。
#define PRODUCT_NETWORK_UDP_PROFILE_V1 1U

//本核纯显示模型，身份、新鲜度和命令提交由唯一IPC客户端负责。
typedef struct
{
    char lines[PRODUCT_NETWORK_LINE_COUNT][PRODUCT_NETWORK_LINE_BYTES]; //有界ASCII文本。
} ProductNetworkView_t;

//fresh按CM4本地接收时间判断；陈旧或未知字段显示N/A，pending不改变实际状态。
SysResult_t ProductNetwork_Render(const IpcProductNetworkStatus_t *status,
    bool fresh, bool pending, ProductNetworkView_t *view);

//仅构造明确开启或关闭意图，身份留零，由IPC客户端绑定后提交。
SysResult_t ProductNetwork_MakeEnabledIntent(uint32_t enabled, IpcProductCommand_t *intent);

//按冻结协议顺序构造五字配置；不停止旧实例，不访问协议栈或修改当前配置。
//peer_ipv4按IPv4字节打包；DHCP下的实际同网段检查仍由NetworkTask执行。
SysResult_t ProductNetwork_MakeProfileIntent(uint32_t address_mode, uint32_t service_mode,
    uint32_t peer_ipv4, uint32_t peer_port, uint32_t profile, IpcProductCommand_t *intent);

#endif
