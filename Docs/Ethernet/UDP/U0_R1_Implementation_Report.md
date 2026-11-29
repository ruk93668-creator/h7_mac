# U0-R1 整改设计与实施报告

状态 **READY_FOR_REVIEW**。范围为离线设计与验证。

## 基线和证据

U0-R1 分支为 codex/ethernet-udp-rtp-u0-r1。直接父提交为 82a840f1604f7be7b14341aec04d9a7107bad9b3，其父提交为 4cb476eef970f0b5a04eefd722adcf72255a94cc。R1 文件只新增到 Docs/Ethernet/UDP 和 Tests/Ethernet/RtpJpegAudit/R1。U0 原报告、代码、结果和原始抓包全部沿用冻结内容。最终自指提交 SHA 以 Git 元数据与远端核对报告为准。

| 项目 | 结果 | 关闭证据 |
| --- | --- | --- |
| R1-A / P1 容量 | 设计关闭，离线 PASS | 完整 JPEG 61440/61441 B、H4 Scan 60815/60816 B、不同 Marker 开销、越界/截断/非法 Marker。根据实际 Scan 端点计算预算。 [容量约束](U0_R1_JPEG_Capacity.md) |
| R1-B / P1 控制载荷 | 设计关闭，离线 PASS | 32 B 包络、16 B 配置、队列复制与调用者存储失效、旧入口、版本、子网和随机会话种子边界。 [控制契约](U0_R1_Network_Control_Contract.md) |
| R1-C / P1 PCB 退休 | 设计关闭，离线 PASS | DHCP 两槽、ARP 等待与失效、分配失败、STOP/RESTART、私有副本归还、Camera 原租约、ARP PBUF 与 DMA 分阶段退休，超时保留所有权。 [PCB 生命周期](U0_R1_RTP_PCB_Lifecycle.md) |
| R1-D 互斥门禁 | 设计关闭，离线 PASS | HTTP/TCP 80、RTP/独立 TX PCB、Echo/UDP 5005 加 TCP 5003 显式选择。仅 Echo 可 CONNECT TCP 5004。验证重复 START、忙时切换和无效 RESTART。 [模式矩阵](U0_R1_RTP_PCB_Lifecycle.md) |

冻结 21 项 U0 全部回归通过。R1 新增 26 项测试、570 次显式执行断言，含 100 帧逐帧范围检查。独立 ARMCC Cortex-M7 编译探针通过 12 项 ABI 编译期断言，0 Error / 0 Warning。一次独立 TShark/Pillow 重跑恢复了原始 H4 的 100 帧，其中 100 帧为 Type 0，DQT/DHT 一致，无 DRI/RST，既有离线重组像素一致 100/100。重跑 JSON 与冻结归档逐字节一致。

| SHA-256 对象 | 值 |
| --- | --- |
| H4 原始 PCAPNG | cedb850db5d17e737db6b43b0b5908a26ff87448cd1adbc44282b4057dbdc05b |
| H4 冻结 JSON 和重跑 JSON | 46351e36a3b7bc557269726025ca770470ec5da3ea6dabcd3a5f1ff1c2a8e369 |

测试详情、文件路径和复现命令见离线仓库证据。 [R1 测试 JSON](../../../Tests/Ethernet/RtpJpegAudit/R1/test_results.json) · [ARM ABI 结果](../../../Tests/Ethernet/RtpJpegAudit/R1/mailbox_abi_results.json) · [SHA256SUMS](../../../Tests/Ethernet/RtpJpegAudit/R1/SHA256SUMS) · [复现说明](../../../Tests/Ethernet/RtpJpegAudit/R1/README.md)

## 余项

| 项目 | 状态与下一门禁 |
| --- | --- |
| 生产 Mailbox 变体及 ARM ABI | U1 待实施。需要在实际实现中复用已验证的编译断言，并测试终结结果背压、请求落空回收、旧 API 回归 |
| 随机源 | 当前 HAL 未启用。硬件 RNG 可用性、所有者和失败期限未经验证 |
| lwIP、Camera 与 DMA 资源 | R1 为离线模型。U1 验证实际 ARP PBUF、UDP PCB、借用归还、MAC/DMA 退出、故障中已提交数据 |
| 时延和吞吐 | 发送轮次、IP/ARP 等待、250 ms 帧 Lease 和内存峰值需要用真实任务验证 |
| RTP 终端互通、完整 RTP/RTCP 能力与硬件验收 | NOT_RUN。互通和硬件项须另行授权 |
| 图像验收边界 | 61440 B 等极限向量只证明完整 JPEG Marker/容量准入。任意合法 Marker 的熵编码正确性未验证 |

U1 候选顺序为先落地 ABI 与模式门禁，再验证真实 lwIP TX PCB/ARP 以及全 STOP。只有这些门禁完成后接入有界 JPEG Parser、Packetizer 和真实 Frame Lease。R1 停在独立审核。
