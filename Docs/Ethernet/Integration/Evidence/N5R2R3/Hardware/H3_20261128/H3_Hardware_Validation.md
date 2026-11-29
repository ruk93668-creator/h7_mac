# H3 链路恢复与 MDIO 首故障验收

**H3 PASS。** 本轮验证 V1 板拔插恢复、DHCP 二次获取、新地址 HTTP 响应、现场 MDIO 首故障锁存及操作者使用 Keil RST 后的记录保留。候选固件 SHA 为 5768c9f9afaf248cdcf4e1d155dce11c69a71b2c。

## 拔插与 HTTP

- 拔线前板卡地址为 192.168.137.228，GET /health 的请求和 200 响应见第 17/18 帧，响应体为 6F 6B 0A。
- PC 网口在 19:32:58.785 观察到 Link Down。断开期间 HTTP 探测超时，保留 curl 退出码 28 和原始错误。
- PC 网口在 19:34:12.943 观察到 Link Up，约 1.581 秒后新 DHCP ACK 分配 192.168.137.130。新一轮 Discover/Offer/Request/ACK 为第 23–26 帧。恢复后 GET /health 和 200 响应为第 39/40 帧，响应体仍为 6F 6B 0A。
- 本轮会话按 600000 ms 设置正常到期，终结时 phase=4、elapsed=600090 ms、fault=0。停止后板端地址清零。

[原始 PCAPNG](H3_Link_Recovery.pcapng) · [PC 网口事件](H3_pc_link.csv) · [报文核验](H3_Link_HTTP_Packet_Review.json) · [会话终结记录](H3_Pre_Reset_Terminal.json)

## 自然 MDIO 故障与复位保留

锁存阶段为 ETH_MDIO_WAIT_TIMEOUT。采样时 MDIO Busy-on-entry 为 0，等待超时累计 8 次，DMA 和 MAC 错误计数均为 0。本轮自动网络重建计数 attempts=0、successes=0，自动重建路径在本次实板中未触发。

MACMDIOAR 解码为 PHY 0 的寄存器 1 读取，HCLK 240 MHz，MDC 分频 /102，计算约 2.353 MHz。寄存器锁存时 MB=0。驱动等待分支可由 10 ms 或自旋上限触发，现场只给出了返回后的寄存器快照和 HAL Tick。实际故障触发时机与根因保持 NOT_PROVEN。

Keil RST 前会话为 DONE。RST 后操作者读到 phase=2、completed=0、cmd=1，处于新的运行轮次。首次故障下列九个字段与 RST 前完全一致。

| 字段 | RST 前 | RST 后 |
| --- | --- | --- |
| 故障阶段 | 2 | 2 |
| HAL Tick（ms） | 230104 | 230104 |
| MACMDIOAR | 0x0001040C | 0x0001040C |
| MACMDIODR | 0x00007809 | 0x00007809 |
| HCLK（Hz） | 240000000 | 240000000 |
| MDC CR 编码 | 0x00000400 | 0x00000400 |
| PHY 地址 | 0 | 0 |
| PHY 寄存器 | 1 | 1 |
| 写操作标志 | 0 | 0 |

[MDIO 计数原始输出](H3_Keil_MDIO_Initial.log) · [完整首故障前值](H3_MDIO_First_Before_Reset.json) · [完整首故障后值](H3_MDIO_First_After_Reset.json) · [最终结构化结果](H3_Final_Summary.json)

H3 之前截断的 Keil 长命令保存在 [调试命令记录](H3_Keil_Command_Error.log)。后续硬件阶段保持 NOT_RUN。
