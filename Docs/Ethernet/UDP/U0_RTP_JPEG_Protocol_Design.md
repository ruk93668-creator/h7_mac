> **SUPERSEDED**
>
> 本设计已被 U1-C UDP Video 协议取代。原文保留为历史设计和审核依据。
>
> 当前唯一生产协议依据为 [U1-C UDP Video 协议](U1_C_UDP_Video_Protocol_Design.md)。

# U0 RTP/JPEG 第一版协议设计

**READY_FOR_REVIEW**。设计范围为 STM32H747 V1 通过同一 IPv4 网段向单个 PC 单播。由合法控制者给出对端 IP、UDP 目标端口和运行模式。HTTP MJPEG、RTP 和普通 TCP/UDP echo 各占独立模式，切换时先完成 STOP。

## 数据包格式

| 字段 | 首版规则 |
| --- | --- |
| RTP 头 | 12 B，V=2，P/X/CC=0，PT=26。网络字节序。16 bit sequence 按已交给栈的每个 RTP 包递增，按模 65,536。初始 sequence、32 bit timestamp 和 32 bit SSRC 由经审核的随机源初始化。SSRC 在会话内恒定，变更对端、地址、接口会话或重新启动时产生新会话。 |
| JPEG 主头 | 8 B。Type-specific=0，Fragment Offset 为 24 bit 网络字节序，Type=0，Q=255，Width=40，Height=30。宽高单位为 8 像素。除 Offset 外，同一帧字段保持一致。 |
| Quantization Table 头 | 只在 Offset=0。4 B 为 MBZ=0、Precision=0、Length=128，后接 Q0/Y 与 Q1/CbCr 的两组 64 B 系数，保持 JPEG DQT zigzag 顺序。量化数据不含 DQT marker/selector。Q=255 要求每帧第一片携带本帧表，接收端不借用旧表。 |
| JPEG Scan | 起始是 SOS 头后第一个熵字节，结束于 EOI 前，保留 FF00。由完整 Marker 长度与熵字节规则定位。原 SOI、APP/COM、DQT、DHT、SOF、SOS、EOI 不进入 Scan。 |
| 分片与 M | 从 Scan 内偏移 0 起，Offset 按实际 Scan 字节累加，不含任何头。片间无需对齐 MCU。同一帧所有分片 timestamp 相同，只有最后一片 M=1。单片帧同时 Offset=0、M=1。Offset 加片长不得越过 24 bit RFC 上限或本实现 61,440 B 上限。 |

发首片前校验完整帧。U1 准入固定 320×240、Type 0、单交织 SOF0 8 bit、两张 8 bit DQT 及已匹配的标准 DHT。非法尺寸、非规范 SOF/SOS、DRI/RST、未识别编码和损坏帧进入独立拒绝计数。离线模型也覆盖 Type 1 的 4:2:0 布局，首版板端只采用 H4 已证明的 Type 0。重组端重建 SOI、DQT、SOF0、标准 DHT、SOS、Scan、EOI，按 §4.1 的组件 1/2/3 约定。Appendix B 示例写入 0/1/2，U0 取其 Huffman 向量并以正文定义为组件编号依据。[RFC 2435 §3.1、§4.1–4.3](https://www.rfc-editor.org/rfc/rfc2435.html) · [RFC 3551 §6](https://www.rfc-editor.org/rfc/rfc3551.html) · [RFC 3550 §5.1、§8](https://www.rfc-editor.org/rfc/rfc3550.html)

首轮对接基于约定的地址、端口及 JPEG/90000 参数。完整 RTP/AVP 会话及 RTCP 报告、时钟关联和控制接入另定范围。U1 需验证解码器实际互通。[RFC 3550 §6](https://www.rfc-editor.org/rfc/rfc3550.html)

## MTU 和资源预算

| 项 | 上限或目标 |
| --- | --- |
| UDP 与 IP | **UDP Length ≤ 1,400 B，含 8 B UDP 头**。RTP 负载至多 1,392 B。无选项 IPv4 长度至多 1,420 B，低于 1,500 B MTU。无 VLAN、不含 FCS 的 L2 为 1,434 B，低于本驱动 1,522 B 上限。当前 IP_FRAG=0，不依赖 IP 分片。 |
| Scan 每片 | 续片 1,372 B；首片再扣量化头 4 B 与两表 128 B，剩 1,240 B。 |
| H4 数据预算 | 100 帧 Scan 8,053～11,465 B，平均 9,015.25 B。每帧 6～9 包。6/7/8/9 包的帧数分别 2/86/8/4，平均 7.14 包。20 FPS 对应约 143 包/s，按 H4 样本最大 180 包/s。25 FPS 分别约 179/225 包/s。这些是包数预算，H4 实测 HTTP 为 3.23 FPS。 |
| 极限容量 | 以 61,440 B Scan 保守估算，最多 45 包。连续极限帧在 20 FPS 约 900 包/s。首版不能按此速率接纳，记录拥塞丢帧。 |
| 任务公平性 | 每 Poll 最多 2 次尝试，每 10 ms 窗口最多 2 次，不累计令牌，约 200 次尝试/s。TX 环有 4 个描述符、3 个可用槽，给其他流量预留一槽作为设计目标。优先推进 RX、TX 回收、DHCP/ARP、Mailbox 与 STOP，实际 busy 由驱动和 U1 实测核验。 |
| 最大租约 | 私有副本从 Acquire 起最多 **250 ms**。45 包无阻塞需 23 个发送窗口。达到时限取消剩余片并归还副本。原 Camera 借用仍走现有握手，超时不可强行清除。 |
| 帧缓存 | 一个 61,440 B Network JPEG 副本，任一时刻至多一个发送帧。Camera SDRAM FIFO 512 KiB 与其丢弃块按原设计。无需第二份静态 JPEG 或跨轮保存一串 PBUF。 |
| PBUF / PCB | 每次尝试最多一个 PBUF_TRANSPORT/PBUF_RAM。1,392 B 净荷加 lwIP 传输层预留 20 B、IPv4 20 B、Ethernet 14 B，再计入 pbuf/heap 元数据和对齐，约 1.5 KiB 单包量级。直接拷贝头、量化表和 Scan 片进 pbuf。现有 MEM_SIZE=12 KiB、RX PBUF_POOL_SIZE=24、ETH_UDP_MAX=1472、MEMP_NUM_UDP_PCB=2，分别容纳 DHCP 及 RTP TX。在 U1 实测 Heap/PCB 峰值与释放，未预先扩大内存。 |

ARP 对未解析地址可能保存独立 pbuf 引用。本配置默认每个未解析地址保留最新一包，应用引用释放与 ARP 引用寿命分别核对。准入前以有界频率探测同网段对端并确认动态 ARP 已解析。若竞争下仍出现排队，跳过新帧并按现有 ARP 清理契约完成 STOP。MAC/DMA 持有其内部复制，应用包释放不等于线路发送完成。

## Timestamp

沿用 FRAME_OFFER.timestamp_ms，CameraTask 取得帧准备投递时由 Platform_TimeGetMs 填写。复制时将时标附在 Network 私有帧元数据，原 CameraFrame_t 与 Camera FIFO 不增字段。每个会话首次已准入帧使用随机初值。后续按无符号毫秒差更新，公式为 rtp_ts += uint32(offer_ms - previous_offer_ms) × 90，按模 2^32 存储。重试保留原时标；丢帧保留时间间隔。两帧落在同一毫秒时丢弃后帧。明显退回或异常长间隔终止旧会话，重新建立 SSRC，以便区分回绕与会话重置。U1 需对两种回绕及变速调度测试。

该时间反映软件选帧，包含采集及调度延迟，可作为单路原型的采样时标近似。曝光、DCMI 边界的实际时间和跨媒体同步不能由此推出。若以后需要精确延迟、抖动或多媒体同步，应在采集边界记录可追踪的时标，再讨论新增元数据与 Camera/FIFO 接口。 [RFC 3550 §5.1](https://www.rfc-editor.org/rfc/rfc3550.html) · [RFC 2435 §3](https://www.rfc-editor.org/rfc/rfc2435.html)

## NetworkService 生命周期和发送错误

~~~mermaid
flowchart LR
    A[合法任务设置 RTP 模式] --> B[网络地址与 ARP 就绪]
    B --> C[独立 TX PCB 生效]
    C --> D[借用并校验一张私有 JPEG]
    D --> E[按预算逐片发送]
    E --> F[成功或丢帧后归还副本]
    F --> D
    C --> G[STOP 或链路地址变化]
    D --> G
    E --> G
    G --> H[关闭发包并退还借用]
    H --> I[移除 PCB 并清理 ARP]
    I --> J[确认帧链路和 MAC 退出]
    J --> K[允许重新启动]
~~~

1. 在现有 Raw API 所有者 NetworkTask 内创建独立 IPv4 TX PCB。绑定本地端口（默认申请临时端口）与指定 netif，仅单播，选择配置的 peer。新会话等待有效 link、IPv4 和 ARP。启动中途失败按已取得的所有权清理并传播错误，不启用 HTTP/UDP echo。地址或链路变化时取消片与旧会话。恢复后重新准入。
2. HTTP 和 RTP 只能有一个持有 NetworkFrames 副本。保留原两段复制与 FRAME_RETURN→RETURN_ACK→RETURN_ACK_CONSUMED 握手。RTP Acquire 只借一张，分片过程中 pinned 禁止覆盖，直到最后一包同步提交、失败取消或 250 ms 到期后用匹配令牌返还。每次已经复制的包都独立于原缓存，无需等待 PC ACK。
3. STOP 先禁止新帧、发包与旧会话重试。完成已有同步调用后释放副本，继续驱动原帧的归还握手。在同一 Raw API 线程 udp_remove 并置空，验证 pending 均空和租约已清。现有 eth_network_stop 清除 ARP 和 DHCP、停止 MAC 及撤销 netif。只有应用与驱动均退出才报告成功。若网卡退休失败，保留所有权与首故障，拒绝新会话。重复 STOP 不重复释放。
4. ERR_MEM/TX Busy 每片最多首次尝试加 **1 次** 后续 Poll 重试。只重试明确未提交的失败，计入窗口预算且不延长持有时限。重试使用相同序号、偏移和时标，在本地接受后递增序号。ERR_RTE、链路变化或提交事实不明确时立即弃帧。ERR_OK 只表示栈接受，既不证明 PC 收到，也不触发应用重传。分别记录堆申请失败、栈接受、DMA/TX 完成与 PC 端结果。DHCP + RTP 活动时核对 UDP PCB 峰值为两槽以内，STOP 后核对 UDP PCB 回到停服基线并且没有残留的待发引用。

## 接收端

- 按来源 IP/端口、SSRC、timestamp 归组。验证 V/PT、Type/Q/尺寸、量化头和 Scan 范围，按 16 bit 回绕跟踪序号。首版最多两个未完成帧，每帧 45 片、61,440 B。Offset 决定组装顺序。缓存有限时优先保留新帧。
- 一致重复片静默吸收并计数。冲突重复、重叠、不一致末端或元数据错误使该帧无效。M=1 给出候选总长度，仅在收到首片有效量化表和 0 至总长连续完整数据后交给解码器。
- 从第一片起建议 300 ms 截止。超时、缺片、超容量即丢弃，迟到片不得复活已退场帧。下一帧不等待前帧补洞。统计区分 seq gaps、乱序与重复、损坏帧、帧超时和成功解码。RTP/UDP 无可靠交付保证。接收端通过原始抓包或对称的 Scan 摘要证明真正实收。

## U1 实施计划

1. 在批准的 NetworkService 边界实现有界 Marker 守卫和封包。以 U0 的 100 帧、完整参考字节及包化边界作 C 与 PC 模型差分测试。附格式拒绝、最大帧、偏移、回绕和超限样本。
2. 实现互斥模式、独立 PCB、流量预算和 STOP。注入 PCB 耗尽、PBUF_RAM 失败、TX Ring Busy、ARP 失效、link/IP 改变、启动中途失败、STOP/RESTART 与旧令牌。验收 PCB/ARP/Frame/MAC 退出，检查 HTTP 回归和轮询的最大实际占用。
3. 在经批准的 V1 隔离网验证 1,400 B UDP 长度、IP 无分片、PT/SSRC/M/Offset/量化表、时间间隔、实收与解码、资源峰值和链路恢复。主机模型不替代这一步。

未验证风险包括其他 JPEG 配置、时标误差、实际接收器互通、内存峰值和 20 FPS 在目标板的可实现性。U1 等待独立审核与另行授权。
