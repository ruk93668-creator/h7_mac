# U1-C 实施报告

U1-C 在现有 NetworkTask 内增加单目标 UDP JPEG 模式。发送端按 28 B 网络序头分片并透传完整 JPEG。原始 Camera OFFER 的毫秒时间戳和完整 JPEG CRC32 随每片发送。PC 端按帧号重组，校验 CRC 后输出原始 JPEG 字节。

## 基线与变更

| 项目 | Git 对象 |
| --- | --- |
| 分支 | codex/ethernet-udp-video-u1-c |
| U1-A | 96698abaa1810b02b11af50ea0d83d0ac00b690f |
| U1-B，首个分支提交的直接父提交 | 8d77d085be431e57960adc29d93cedc8f689156e |
| 协议与历史文档声明 | 00edd58f0c37ec99e6120fcb51e960c885f11430 |
| 生产源码与 Keil 接入 | d329365e3fbaeccc860223330ec01e8cf09435e8 |

| 文件 | 职责 |
| --- | --- |
| CM7/ApplicationV3/Services/Network/network_service.c、.h | 模式分派、配置检查、地址与 ARP 准入、资源退休、统计快照 |
| CM7/Service/Ethernet/eth_udp_video.c、.h | 帧源适配接口、协议封包、发送预算、Token 归还 |
| Platform/Ethernet/eth_udp_tx.c、.h | 独立 UDP TX PCB、ARP 检查、单次数据 PBUF 分配与归还 |
| MDK-ARM/h7_mac.uvprojx | 在正式 CM7 配置中加入两个编译单元 |
| Tests/Ethernet/e4_sources.py | 将新增单元列入 AppV3 测试源文件 |
| Tests/ApplicationV3/startup_test.c、run_tests.py、network_fixture.c | 正式生产路径的 Cortex-M 回归与链路故障注入 |
| Tests/Ethernet/UdpVideo/udp_video_receiver.py、test_udp_video_receiver.py | PC 重组器与边界回归 |
| Docs/Ethernet/UDP/U0_RTP_JPEG_Protocol_Design.md | 顶部添加历史状态声明，正文按字节保留 |
| Docs/Ethernet/UDP/U1_C_UDP_Video_Protocol_Design.md | 生产协议和生命周期约束 |
| Docs/Ethernet/UDP/U1_C_Implementation_Report.md、U1_C_Validation.md、U1_C_Build.md、U1_C_Test_Results.json | 实施、验证、构建和机器可读结果 |

远端 main 基线为 851c1115fe097f7fd2e0bdcaa5f7b3f8c03feb71，原 codex/ethernet-udp-rtp-u1 指向 8d77d085be431e57960adc29d93cedc8f689156e。原始工作区继续位于 codex/ethernet-bringup 的 67a4271dcb41e4c3d4075a23e786400ed0352cd5。用户修改的 RTE_Components.h 前后 SHA-256 均为 270b61dded9e5eeb243f633224ced83b1c81bc11f38abf5bc68e9d03d072ba8d。

配置结构及 Mailbox 的 16 B/32 B 布局保持原定义。NetworkFrames、Camera、BSP、MAC/DMA、lwIP、FreeRTOS、MPU、Scatter 与 CM4 源码沿用冻结基线。

## 调用与资源顺序

| 运行模式 | HTTP/MJPEG | UDP 视频 | UDP Echo | TCP 5003 | TCP 5004 |
| --- | --- | --- | --- | --- | --- |
| ECHO | 关闭 | 关闭 | 5005 | 控制监听 | 显式命令连接 |
| HTTP | 开启 | 关闭 | 关闭 | 关闭 | 关闭 |
| UDP_VIDEO | 关闭 | 开启 | 关闭 | 关闭 | 关闭 |

1. 仍通过 `NetworkService_RequestConfig()` 按值提交 START 或 RESTART。模式 2、Profile 1 配置一个 IPv4 和非零目的端口。静态模式在入队前检查本机 `192.168.50.2/24` 对应的合法目标。DHCP 与回退模式的同网段检查在获得实际地址和掩码后执行。
2. `NetworkService_BindMode()` 创建一个绑定到当前 netif 的 UDP TX PCB。帧源从暂停态开始。DHCP 获得地址、MAC 链路可用且 ARP 映射稳定后，`NetworkService_VideoSync()` 依次恢复 NetworkFrames 与 UDP 发送。查询状态的 ready 位为 `0x10`。
3. `NetworkFrames_AcquireView()` 只借用已有的 AXI 私有 JPEG。Camera Frame 仍通过原有 Mailbox 归还协议退休。每个分片复制到 1392 B 静态暂存区，再由 `eth_udp_tx_send()` 复制到同次调用的 PBUF_RAM。Raw API 返回后释放调用者的 PBUF 引用。UDP 模块从未把指向 JPEG 视图的指针交给 lwIP 或 DMA。
4. `AppV3_NetworkAdvance()` 先处理 RX、定时器、停止流程和待处理命令，再推进视频。每 10 ms 滑动窗口至多两次发送尝试。仅明确未提交的 `ERR_MEM` 在后续轮询重试一次，保留原分片编号和偏移。达到 250 ms 时取消剩余分片并归还同一 Token。归还未确认时保留 Token，暂停态仍可推进归还。
5. 链路、地址或 ARP 就绪条件丢失时撤销请求、放弃当前帧剩余片并归还 Token。地址变化清理原 ARP 映射。已获地址但目的端不再合法时进入现有网络故障及资源退休流程。链路暂失后按当前地址重新验证及恢复，已经取消的帧不重发。
6. STOP 先关闭帧申请及视频发送，再等待 Token 归还并移除 TX PCB，随后等待 NetworkFrames 退休并停止 netif/MAC。RESTART 与自动恢复仍走同一停止屏障；恢复读取故障时保存的配置快照，显式 STOP 取消自动恢复。

lwIP 2.2.1 公开 API 只返回已稳定的 ARP 映射。应用初次发出空载荷 ARP 查询后至少间隔 6 个 1 秒 ARP tick 再查询，同一 Pending 生命周期内由 lwIP 推进重试。视频数据不会挂到未解析的 ARP 项上。发送统计表示本机接纳。

## 范围与待审核风险

- IPv4 单播限同一普通子网，当前静态配置沿用 `192.168.50.2/24`。动态地址获得前，START 回执与网络端点就绪分开观察。
- 一帧最多 46 个数据报。满帧按两次每 10 ms 的预算，最少占用 23 个发送轮次。实际调度延迟、背压或重试可能触发 250 ms 截止时间。
- UDP 可能丢包或乱序。PC 同时保存最多两帧，缺片帧默认 500 ms 超时。晚到、冲突、CRC 错误和资源回收按协议文档处理。
- 首次分片前的 CRC 来自同一 JPEG 私有副本。实板 UDP 抓包、真实 PC 收包重组、实时显示、吞吐、长稳和 NetworkTask 栈高水位均为 `NOT_RUN`。

软件证据见 [验证报告](U1_C_Validation.md)、[构建报告](U1_C_Build.md) 和 [测试数据](U1_C_Test_Results.json)。
