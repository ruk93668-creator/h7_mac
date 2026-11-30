# U0-R1.1 离线整改与复审

**READY_FOR_REVIEW**。直接基线 37f0e40cdcbe531518c2ecb03bed63f532904af7。此文更新 R1 中关于帧门禁、时间戳、ARP、Profile 1 和自动恢复的设计。R1 的原始报告、结果和哈希由基线提交保全。

## NetworkFrames 启动、暂停和停止

现有 NetworkFrames_Source() 在 idle 且无 pin 时顺带解除 stopping，NetworkFrames_Poll(false) 又调用 BeginStop。若把 RTP 的 WAIT_IP 或 WAIT_ARP 直接接到 Poll(false)，帧源将被错误地锁在停止。U1 应拆开帧需求门禁与队列推进。只由 NetworkTask 操作下表中的状态，Source 查询不改变状态。 [network_frames.c](../../../CM7/ApplicationV3/Services/Network/network_frames.c) · [AppV3_NetworkAdvance](../../../CM7/ApplicationV3/Services/Network/network_service.c)

| 动作 | 准入及所有权 |
| --- | --- |
| START / Begin | 上个服务已完整退休后，从 STOPPED 进入 PAUSED。只初始化服务会话，不发送 FRAME_REQUEST。HTTP 在实际 MJPEG 会话可用后 resume，RTP 在 IPv4、ARP、PCB、时钟和 Profile 均有效后 resume。Echo 无帧消费者。 |
| PAUSE | 拒绝新请求和 Acquire，撤回 demand 并废弃未发布或未借用的副本。保留已有私有 pin 直至正确 token Release。仍收取 OFFER、推进 RETURN/ACK/CONSUMED。仍等待 OFFER 时请求取消，队列满可继续推进，同一取消成功入队后不重复发送。迟到的有效 OFFER 只归还，取消终结无原始租约，仍消费其终结回复。 |
| RESUME | 仅当前服务的 PAUSED 状态可恢复，须先完成旧帧握手和私有 pin 归还，才回到 ACTIVE。下一次 Acquire/请求需由消费者重新提出。命令号、私有 token 不因暂停或恢复回零。 |
| STOP / RESTART | STOP 关闭当前帧会话并持续推进归还。NetworkFrames_Retired 须同时确认原始 Camera 握手和私有 pin 退出。已 STOPPED 只能由新 START 执行 Begin。Link、地址/掩码、ARP 或时钟失效导致 RTP epoch 作废时，走完整 STOP 及新的恢复事务。 |

帧队列在 PAUSED 和 STOPPED 仍处理旧归还，只有 ACTIVE 可依据新需求发 FRAME_REQUEST。旧命令和旧 (stream_epoch, lease_id) 的回复不能发布数据。关闭期间等待既有链路退役，不能借暂停清空占用或延长 NetworkService 的 STOP 上限。

## Camera OFFER 至 RTP 时钟

[CameraService](../../../CM7/ApplicationV3/Services/Camera/camera_service.c) 将 Platform_TimeGetMs() 写到 FRAME_OFFER.timestamp_ms。NetworkFrames 收到匹配 OFFER 并复制 JPEG 时，须把该毫秒值按值复制到同一个私有帧槽的元数据，跟随副本及 CRC 的发布条件。只有 RETURN_ACK_CONSUMED 成功入队且副本未被撤回才发布。随后即使 identity 被清零，私有帧元数据仍随该帧保存，直到消费或丢弃。

U1 采用 NetworkFrames 内部私有描述及 RTP 专用 Acquire 视图，同一私有 token 交付 JPEG、长度与 offer_ms，两个消费者继续共用原 s_jpeg 和 pin。HTTP 的 EthMjpegFrame_t 和回调契约原样保留。时间戳来源是 Camera 发布 Offer 的时刻，CameraFrame_t 与 FIFO 无需增加字段。R1.1 模型在 Network.consume_offer 将带时标的 PrivateFrame 交给该 epoch 专用 RtpOfferClock，再把同一个 RTP Timestamp 用于逻辑帧。同一帧分片和重试都复用该值，完成或弃帧沿同一 token 释放。

首个准入帧用当前会话的随机初值。后续用 uint32 OFFER 差值乘 90，按 uint32 回绕，值 0 有效。相同毫秒只丢后帧并归还 pin。首版离线门槛为 30 秒，差值超过门槛按时序不连续处理，停止旧 epoch 并重新种子化。被拒绝的 JPEG 不推进时钟。ARM 板端随机源与 30 秒门槛的运行表现仍需 U1 验证。

## ARP 单一重试路径

[etharp_query](../../../ThirdParty/lwip/src/core/ipv4/etharp.c) 在已有 pending 条目且 q == NULL 时也会重发，成功时还会重置条目年龄。etharp_tmr 已按 1 秒 Tick 重试 pending 条目，ARP_MAXPENDING 为 5 个 Tick。etharp_find_addr 只能判断可用映射，无法区分 pending 与 absent。

RTP 等待阶段先查稳定条目。已有 pending 时加入等待，不重新 query，不重置年龄。确认 absent 时才允许一次 etharp_query(netif, destination, NULL)，建立 pending 且不携带视频 pbuf。此后只有 lwIP timer 重试。Network Poll 只观察状态和 3 秒业务截止点，系统调度跳过若干 Poll 时也不补发。该窗从 NetworkService 进入 WAIT_ARP 时计时，ARP timer 的相位独立，不能把重试的绝对时刻当作应用承诺。采用单次准入，即使 pending 在窗内过期也不重新引导。初次 query 的硬错误走现有 STOP 回退。找到可用映射后才能申请帧，STOP 完成仍通过 eth_network_stop 清理 netif ARP 和 pbuf。

U1 门禁是落实 pending-aware 的 Raw API 适配，或以可验证的等价条件证明首次调用前不存在 pending。盲用 etharp_find_addr miss 作为 etharp_query 条件会和 DHCP 等已有解析叠加。当前 R1.1 模型单独模拟 pending age、query 与 timer，实板出包数量仍为 NOT_RUN。

## Profile 1、端口与恢复快照

**Profile 1 固定 H4 源 JPEG 布局。** 配置字节为 1 时，消费前校验 320×240、SOF0、Type 0、单 Scan、标准 DHT、两张 8 位 DQT 及无 DRI/RST。前缀 Marker 顺序和偏移严格对应 H4，依次为 SOI、JFIF APP0、两张 DQT、四张 DHT、SOF0、SOS，Scan 固定从 623 开始，末尾是 2 B EOI。与约束不同的 Marker 序列、相同偏移但非 JFIF 的 APP0、缺少 APP0 或多余 Marker 均拒绝。当前布局允许动态 DQT 字节，Q=255 每帧传表。完整 JPEG 仍上限 61,440 B，Profile 1 Scan 上限 60,815 B。通用离线容量校验和接收方自建 JPEG 头各自按实际开销计算。 [H4 冻结报告](../../../Tests/Ethernet/RtpJpegAudit/h4_100_frames.json)

| 模式 | 视频/回声路径 | TCP 5003 | TCP 5004 CONNECT 与 CLOSE_CLIENT |
| --- | --- | --- | --- |
| HTTP | HTTP TCP 80 | OFF | 拒绝 |
| RTP | 独立 RTP TX PCB | OFF | 拒绝 |
| Echo | UDP Echo 5005 | ON | 仅 Echo 已就绪且未在 STOP 时接受；按需建立出站 TCP 5004 |

RTP 恢复快照包含版本、长度、地址模式、服务模式、目标 IPv4、目标 UDP 端口、Profile 和保留位，按值保存经校验的整个 v1 配置。必要的本机 static/fallback 设置仍从现行本机策略取得。Mailbox 入口、活动配置、显式 RESTART 待办和自动恢复快照均不引用调用者内存。停止开始时捕获活动配置，释放旧资源后可清活动配置，但恢复快照保留到消费或取消。当前 NetworkService_AdvanceRecovery 使用 s_network.mode 的单值重建，U1 必须改为完整快照，禁止从新排队但尚未受理的请求读取目标。复用一次自动恢复预算及 500 ms 冷却，显式 STOP 取消自动恢复。只有旧 PCB、ARP、Frame 和 MAC/DMA 全部退休才可消费快照。重新取得有效本机地址后复核目标、重新解析 ARP、生成新 SSRC/Sequence/Timestamp 和 epoch，不继承旧 PCB、旧影像或旧序号。RTP 恢复以 RTP_READY 判定，保持 HTTP/Echo 自身就绪条件。 [NetworkService_AdvanceRecovery](../../../CM7/ApplicationV3/Services/Network/network_service.c)

## 验证与 U1 门禁

| 检查 | 结果 |
| --- | --- |
| U0 原回归 | 21 项 PASS |
| R1 固定门槛 | 26 项 / 570 次断言 PASS。额外比对原逐用例计数。离线副本少计一次断言，以及仅修改测试名且保持总数，两种情况均返回 FAIL 和退出码 1。 |
| R1.1 补充回归 | 11 项 / 102 次断言 PASS，覆盖状态分离与归还、时钟回绕和重复、严格 Profile、ARP 重试所有权、TCP 5004 互斥和快照恢复 |
| 原始 H4 PCAPNG | Profile 1 严格准入 100/100，逐帧 SHA-256 与冻结分析一致，Scan 8053–11465 B |
| ARMCC 离线 ABI 探针复跑 | 12 项编译期断言 PASS，0 Error / 0 Warning |
| 新实板与生产实现 | NOT_RUN |

独立审核批准后，U1 才设计落地生产帧门禁、RTP 帧视图、pending-aware ARP 检查及完整配置恢复。随后需要实际 Mailbox 和 owner 回归、真实 lwIP 资源退休、随机源验证和板端互通。 [R1.1 结果](../../../Tests/Ethernet/RtpJpegAudit/R1_1/test_results.json) · [复现说明与清单](../../../Tests/Ethernet/RtpJpegAudit/R1_1/README.md)
