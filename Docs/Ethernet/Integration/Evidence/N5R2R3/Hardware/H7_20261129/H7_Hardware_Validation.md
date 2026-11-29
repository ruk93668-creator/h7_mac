# H7-A 100 轮 START/STOP 实板结果

**H7-A 为 READY_FOR_REVIEW。** 本轮使用已经核验身份的 V1 CM7 验收固件，mode 1 运行了 100 轮 Camera 与 Network 的启动和停止。

| 证据 | 实测 |
| --- | --- |
| 板端终态 | phase=4、completed=100、first_fault=0 |
| 停止后 | cmd=0、active=0、uncertain=0 |
| Network 最终快照 | flags=0、MAC=1（READY），TCP PCB、TCP SEG、PBUF_POOL 占用均为 0 |
| DHCP | 两段原件合并分析后有 100 次完整 Discover、Offer、Request、ACK |
| DHCP 地址及时间 | 192.168.137.163，第一到最后一条 ACK 相隔 803.150 秒 |
| 原始 PCAPNG | 第一段 673 包，续卷 262 包，两个抓包进程都报告丢包为 0 |
| 抓包重叠 | 抓包交接时的 16 个重复 DHCP 观测只在分析中去重 |
| 有载 HTTP/TCP 退出 | PCAPNG 没有 TCP 80 端口流量，此项 NOT_RUN |

在冻结验收源码中，只有监督器证实当轮组件退出且 active 与 uncertain 都为 0，completed 才递增。原始 DHCP 记录提供了独立的网络重新获取 IPv4 证据。100 轮每次 START/STOP 的独立返回值、STOP 耗时、租约和栈详细历史无现成逐轮日志，保持 NOT_VERIFIED。

完整 H7 为 BLOCKED。当前验收入口在 DONE 后不接收同会话的新 START，也没有批准的板端入口提交独立 NETWORK_SERVICE_RESTART。独立 RESTART、第 100 轮后同一次运行再启动和有载 TCP Drain 仍待补证。H5 为 NOT_RUN。H6 仍为 NEEDS_FIX，退场确认见 18c6af5aa08447a93a6a12a4549a17eaaa0228cb。

软件候选为 5768c9f9afaf248cdcf4e1d155dce11c69a71b2c，沿用 H4 Flash Verify 确认的镜像。Keil 实板证据为操作者提供的原始命令文字。TShark 4.6.9 只读分析两份 PCAPNG，捕获原件和复核工具 SHA-256 记录在文件清单。

[板端终态](H7_A_Run_20261129_173537_798121/H7_Watch_Completed_100.log) · [DHCP 逐事务证据](H7_A_Run_20261129_173537_798121/H7_PCAP_DHCP_Review.json) · [原始首段](H7_A_Run_20261129_173537_798121/H7_original_00001_20261129173537.pcapng) · [原始续卷](H7_A_Run_20261129_173537_798121/H7_continuation_original_00001_20261129174644.pcapng)
