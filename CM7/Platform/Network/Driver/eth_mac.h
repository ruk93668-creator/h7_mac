//STM32H747 原始以太网帧收发后端
#ifndef ETH_MAC_H
#define ETH_MAC_H

#include "eth_types.h"
#include <stddef.h>
typedef enum
{
    ETH_MAC_OFF = 0,
    ETH_MAC_READY,
    ETH_MAC_RUNNING,
    ETH_MAC_FAULT
} EthMacState_t;
typedef struct
{
    //当前物理链路状态
    uint8_t up;
    //自动协商完成标志
    uint8_t autoneg_complete;
    //全双工标志
    uint8_t full_duplex;
    //协商或强制模式速率
    uint16_t speed_mbps;
} EthLinkState_t;

typedef enum
{
    ETH_MDIO_NONE = 0,
    ETH_MDIO_BUSY_ON_ENTRY,
    ETH_MDIO_WAIT_TIMEOUT
} EthMdioStage_t;

typedef struct
{
    uint32_t stage;//EthMdioStage_t，NONE 表示尚未记录
    uint32_t tick_ms;//记录故障时的HAL时基，暖复位后可能保留前一轮值
    uint32_t macmdioar;//失败现场，保留 MB、命令和时钟范围字段
    uint32_t macmdiodr;//失败现场，访问失败时不可视为有效 PHY 数据
    uint32_t hclk_hz;//失败时读取的 HCLK
    uint32_t mdc_clock_range;//配置的 MACMDIOAR.CR 编码
    uint32_t phy_address;//本次访问的PHY地址
    uint32_t phy_register;//本次访问的PHY寄存器编号
    uint32_t write;//0 读，1 写
} EthMdioFault_t;

typedef struct
{
    //MAC/DMA 软件运行状态
    EthMacState_t state;
    //收发环统计，不等同 IRQ 事件数
    EthRingStatistics_t ring;
    //发送完成中断事件数
    uint32_t irq_tx;
    //接收完成中断事件数
    uint32_t irq_rx;
    //发送描述符不足事件数
    uint32_t irq_tbu;
    //接收缓冲区不足事件数
    uint32_t irq_rbu;
    //DMA 总线、描述符或停止异常事件数
    uint32_t irq_dma_error;
    //MAC 收发状态异常事件数
    uint32_t irq_mac_error;
    //最近一次 DMACSR 状态快照
    uint32_t last_dma_status;
    //最近一次 MACRXTXSR 状态快照
    uint32_t last_mac_status;
    //初始化失败次数
    uint32_t init_errors;
    //启动失败次数
    uint32_t start_errors;
    //MDIO 访问失败次数
    uint32_t mdio_errors;
    //实际读取的 PHY 标识
    uint32_t phy_id;
    uint32_t mdio_busy_on_entry;//发布命令前MB已置位的次数
    uint32_t mdio_wait_timeouts;//命令发出后达到时间或自旋上限的次数
    uint32_t phy_register_read_errors;//MDIO 读失败，包含在 mdio_errors 中
    uint32_t phy_status_errors;//寄存器读取成功，但协商结果不合法
    EthMdioFault_t first_mdio_fault;//驱动复位前锁存，CM7 正式构建使用 UNINIT
} EthStatistics_t;

//仅由同一任务串行调用，HAL 毫秒时基必须正常运行
//显式初始化，不注册 Application；板级须提供 50 MHz 和专用 MPU/链接配置
EthResult_t eth_mac_init(const uint8_t mac[6]);

//同一串行调用者显式恢复初始化失败；先停止 DMA，失败保留 FAULT。
//不得在ISR或仍有上层协议资源时调用；mac在调用中复制，返回后无需保留输入。
EthResult_t eth_mac_recover(const uint8_t mac[6]);

//READY状态下核对PHY与链路后启动；失败返回具体错误，不自动重试
EthResult_t eth_mac_start(void);

//有界复位并确认 DMA 停止后才能归还内部缓冲区
//未完成 ticket 计为中止，不计成功发送
EthResult_t eth_mac_stop(void);

//读取链路快照；协商未结束返回BUSY，断链成功返回时up为0
EthResult_t eth_mac_get_link(EthLinkState_t *link_state);

//复制已保存的本站地址，调用者提供6字节可写空间
EthResult_t eth_mac_get_address(uint8_t mac[6]);

//复制累计统计和有效首故障，读取不清计数，也不推进资源回收
EthResult_t eth_mac_get_statistics(EthStatistics_t *snapshot);

//运行时同步复制一帧到内部DMA缓冲；成功填写ticket，不代表对端已收到
EthResult_t eth_mac_tx_submit(
    const void *data,
    size_t length,
    uint32_t *ticket
);

//每次按序回收一个发送ticket，EMPTY表示暂无可回收完成
EthResult_t eth_mac_tx_reclaim(uint32_t *ticket);

//复制一个完整接收帧；容量不足返回所需长度并保留该帧
EthResult_t eth_mac_rx_poll(
    void *data,
    size_t capacity,
    size_t *length
);

//同一任务定期检查链路，掉线或模式变化时停止 DMA
//故障后显式 stop/start，不自动重发
EthResult_t eth_mac_service(void);

//ISR 仅记录硬件事件，不处理描述符或调用 FreeRTOS
void ETH_IRQHandler(void);

//保留已有类型名，避免破坏现有 PHY 和收发调用接口
typedef EthMacState_t eth_mac_state;
typedef EthLinkState_t eth_link_state;
typedef EthStatistics_t eth_statistics;

#endif
