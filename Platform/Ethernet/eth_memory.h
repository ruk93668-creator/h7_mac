//Ethernet 专用 MPU 和链接窗口
#ifndef ETH_MEMORY_H
#define ETH_MEMORY_H

#include "eth_dma.h"
#define ETH_DMA_BASE UINT32_C(0x24078000)
#define ETH_DMA_WINDOW UINT32_C(0x8000)
//描述符和内部收发缓冲唯一实例，必须由Scatter放入专用DMA窗口
extern EthDmaMemory_t g_eth_dma_memory;

//仅在CM7早期启动、MPU和DCache禁用时配置，不负责启用它们
void eth_memory_configure(void);

//返回1表示DMA窗口地址、Region4属性及高优先级区域覆盖检查通过
//不校验全部CPU缓存窗口，也不代表外设并行访问已验证
int eth_memory_valid(void);
#endif
