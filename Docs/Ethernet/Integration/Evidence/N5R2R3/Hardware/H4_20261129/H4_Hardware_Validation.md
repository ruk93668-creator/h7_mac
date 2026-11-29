# H4 JPEG 数据完整性验收

**状态：READY_FOR_REVIEW。** H4-1 工具检查、H4-2 数据传输与 H4-3 会话退出均已取得证据，等待独立审核。H5～H7 为 NOT_RUN。

## 验收环境

- STM32H747 V1、OV5640，验收软件候选 5768c9f9afaf248cdcf4e1d155dce11c69a71b2c。
- PC「以太网 3」192.168.137.1，板卡本轮 DHCP 地址 192.168.137.163。Wireshark dumpcap 在 GET 前打开抓包文件。
- [H1 冻结验收固件 AXF、HEX、MAP](../H0_H1_H2_20261128/firmware/) 和 [固件 SHA-256 清单](../H0_H1_H2_20261128/H0_Firmware_SHA256.json)。
- 启动前实际 Flash 读回 [发现 CM7 身份不符](H4_CM7_Flash_Comparison_20261129_162150_829091.json)，共 212,718/217,992 字节不同。操作者执行的 [首次补烧失败](CM7_reflash_attempt_20261129_162229_828411/H1_program_verify.json)，异常发生于擦除阶段，记录 IPSR=3。具体触发原因仍为 NOT_VERIFIED。
- [补烧成功证据](CM7_reflash_attempt_20261129_162500_653886/H4_0_CM7_Flash_Recheck.json)显示第二次尝试的实际 CM7 读回与原验收 HEX 的 217,992 字节全部一致，CM4 首扇区在该次操作前后哈希一致。失败原件保留。
- [冻结收帧工具](e6_peer.py)来自 38e1e478640c5b2de9f17cebd162ef7d44ee4b83，工具帮助、源码 SHA-256 和 9 项主机回归见 [H4-1 核验](H4_1_ToolAudit_20261129_163455_276073/H4_1_ToolAudit.json)。

## 100 帧和资源退出

| 项目 | 实测结果 |
| --- | --- |
| TCP 连接 | 1 次建连，1 次 GET /stream.mjpg，HTTP 200，双方 FIN，无 RST |
| 目标 JPEG | 100/100 完整，SOF 100/100 为 320×240，实际解码 100/100 成功 |
| 帧身份 | 序号 1～100 连续，无序号缺失、重复、乱序或截断 |
| CRC32 | 每帧的板端报头 CRC 与 PC 原始负载 100/100 匹配 |
| 负载 | 964,025 字节，最小 8,678 字节，最大 12,090 字节 |
| 实测速率 | 30.657 秒从首帧到第 100 帧，3.23 FPS |
| 原始 PCAPNG | 1,458 包，捕获报告丢包 0，文件 1,104,012 字节 |
| 收流前 | phase=2，flags=7，frames=0，closed=0 |
| 收流后 | phase=2，frames=100，conn=0，closed=1，pbuf=0，seg=0 |
| 整轮结束 | phase=4，done=1，fault=0 |

原始抓包与逐帧统计保留在本轮运行目录。PC 工具和离线 TCP 重组独立得到相同的帧数和 JPEG 字节数。[PCAPNG 原件](H4_2_JPEG100_20261129_163644_350288/H4_JPEG100_original.pcapng) · [工具原始 JSON](H4_2_JPEG100_20261129_163644_350288/H4_JPEG100.json) · [逐帧复核](H4_2_JPEG100_20261129_163644_350288/H4_PCAP_Reassembly.json) · [JPEG 解码](H4_2_JPEG100_20261129_163644_350288/H4_JPEG_Decode_Verify.json)

板端证据来自操作者逐次粘贴的 Keil Command 原始文字，未采集本轮 Watch 截图。[收流前](H4_2_JPEG100_20261129_163644_350288/H4_Watch_Before.log) · [收流后](H4_2_JPEG100_20261129_163644_350288/H4_Watch_After.log) · [整轮结束](H4_2_JPEG100_20261129_163644_350288/H4_Watch_Done.log)

CRC 结论覆盖板端 multipart 帧头与 PC 收到的 JPEG。Camera FIFO、AXI 私有副本和 TCP 发送环内部的逐点 CRC 未独立观测，状态为 NOT_VERIFIED。本次序号连续性只覆盖 TCP 传输目标帧。H5 长稳、H6 并行和 H7 多轮生命周期需要分别验收。
