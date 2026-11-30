# U1-B NetworkFrames 生命周期与统一帧视图

基线 96698abaa1810b02b11af50ea0d83d0ac00b690f。继续使用 codex/ethernet-udp-rtp-u1。帧提供者归 NetworkTask 独占，继续使用 AXI SRAM 中一个 61,440 B 的私有 JPEG 缓冲区。

## 生命周期

~~~mermaid
stateDiagram-v2
    [*] --> STOPPED
    STOPPED --> PAUSED: Begin 且旧资源已退出
    PAUSED --> ACTIVE: Resume 且旧事务和 pin 已退出
    ACTIVE --> PAUSED: Pause 撤回帧需求
    ACTIVE --> STOPPING: BeginStop
    PAUSED --> STOPPING: BeginStop
    STOPPING --> STOPPED: 归还握手与私有 pin 完全退出
~~~

Begin 建立会话后保持暂停。ACTIVE 允许 Acquire 不足时登记帧需求，Poll 在空闲且未持有私有帧时向 Camera 发起一次申请。Pause 丢弃未借出的就绪帧、撤回未提交需求并推动在途请求取消。Resume 在旧协议事务或私有 pin 仍存在时返回 BUSY。BeginStop 关闭会话的准入，必要时继续处理相机消息和等待原持有者释放。Retired 校验 STOPPED 和完整退休条件，供 NetworkService 决定能否停止 MAC 或启动后继服务。用于观察旧测试中事务清空的 Drained 查询保持原 idle/无 pin 判据，即使当前服务仍活动也可返回 true。

Source 是只读查询。获取 HTTP 回调表不会建立、恢复或停止帧会话。HTTP 创建前显式 Begin。NetworkService 在推进 HTTP 前识别 RX 或 Transport 已关闭/换入的连接，在推进后据实际 MJPEG 状态打开或关闭准入。换入连接先进入请求解析，本轮解析完成后才可申请帧。若旧事务还未退出，新流保持暂停并在后续轮询尝试 Resume。Echo 不建立帧会话。

## 统一的借用契约

NetworkFrames_AcquireView 只允许 NetworkTask 在 ACTIVE 下借用，返回只读 data、完整 JPEG 长度、CRC32 和 Camera OFFER 的 offer_ms。失败时清空可写输出，任何时刻最多一个 pin。私有 token 单调递增，达到 uint32 上限后的申请被拒绝。ReleaseView 只释放匹配当前 pin 的完整 token，失配、重复或迟到调用不能释放当前帧。Pause 和 STOP 不改变仍有借用的视图。

HTTP 的常驻回调只转换 NetworkFrameView 为旧 EthMjpegFrame_t，并通过同一 token API 归还。旧 eth_mjpeg.c、eth_http.c、HTTP Source ABI 和 TCP 发送环保持原样。JPEG 最后一个字节复制进入 TCP 发送环后即可归还私有帧。累计 TCP ACK 仍决定整帧完成统计。通用帧视图与 HTTP 回调共用同一缓冲区和同一 pin。未来 RTP 消费者可使用该接口，当前无法启用 RTP 模式。

## Camera Lease 证明

| 阶段 | 数据所有权与完成条件 |
| --- | --- |
| FRAME_REQUEST | Network 只在成功入队后递增请求编号并记录在途身份。排队失败保留原需求。 |
| FRAME_OFFER | 按当前请求号和 Camera 来源接收。有效借用具备非零相机会话和 lease 标识。合法 JPEG 在该租约期间由既有边界检查与八字节 DSB 路径复制至私有区，并保存 CRC32 和原 OFFER 时间戳。 |
| FRAME_RETURN | Network 不再保存或读取原始帧地址，以同一命令编号、epoch 和 lease 标识请求归还。持有者是 CameraService。满队列保留待办，成功入队后进入下一阶段。 |
| RETURN_ACK | 只接受 Camera 的匹配成功回复。重复、错误代次或错误 lease 回复不能提前释放事务。 |
| RETURN_ACK_CONSUMED | 成功进入同一 FIFO 才能发布候选帧或确认退休。Camera 处理该消息后可接纳下一申请。同 FIFO 保证下一 FRAME_REQUEST 位于该确认之后。 |

Pause、超时取消或 STOP 撤销的在途申请仍需处理迟到 OFFER。若带有有效借用，继续归还并消费 ACK；若收到零租约终结，消费该终结。撤销的 JPEG 不会发布到后继消费者。命令号和私有 token 均跨暂停与服务重启保留，旧身份无法复用。现有 2 秒申请取消和 NetworkService 的 130 秒停止截止点保持原值。截止故障保留未退休资源。

[帧视图与所有权实现](../../../CM7/ApplicationV3/Services/Network/network_frames.c) · [HTTP 生命周期接入](../../../CM7/ApplicationV3/Services/Network/network_service.c) · [验证矩阵](U1_B_Validation.md) · [构建与 MAP](U1_B_Build.md)

本轮实板、RTP Packetizer 与 UDP 视频发送为 NOT_RUN。板端媒体时序、高水位和未来 RTP 传输依旧需要后续阶段的独立证据。
