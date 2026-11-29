# U0-R1 NetworkService 控制接口契约

## 固定值类型

[network_service.h](../../../CM7/ApplicationV3/Services/Network/network_service.h) 保持 NetworkService_Request(command_id, operation, argument) 及命令号 16–21。普通 START/RESTART 仍以低两位选择 static、DHCP、fallback，0x100 选择 HTTP，无此位为 Echo。STOP、QUERY、CONNECT、CLOSE_CLIENT 的现有 argument 规则不变。拟新增 NetworkService_RequestConfig(command_id, operation, config)，其中 config 是按值参数，只接受现有 START/RESTART 编号。

只扩展 Network 的私有邮箱项为 32 字节，4 字节对齐，邮箱深度仍为 4。固定宽度的头字段顺序为 command_id、operation、argument、requester，各为 uint32_t。末 16 字节为值载荷。旧入口投递时把末 16 字节全部清零，原 argument 不变。类型化入口携带完整载荷并将 argument 置零。头部 requester 从已登记调用任务得出，应用方不能填写。下表偏移相对于 16 字节配置部分。

| 偏移 | 类型和字段 | 版本 1 规则 |
| --- | --- | --- |
| 0 | uint8_t version | 1。只有整段为零才表示旧命令 |
| 1 | uint8_t size | 16 |
| 2 | uint8_t address_mode | static=0，DHCP=1，fallback=2 |
| 3 | uint8_t service_mode | Echo=0，HTTP=1，RTP=2 |
| 4 | uint32_t peer_ipv4 | 规范整数 192.168.50.1 = 0xC0A83201。lwIP 边界用 lwip_htonl/ntohl，旧 CONNECT 参数不转换 |
| 8 | uint16_t peer_port | RTP 为 1–65535 |
| 10 | uint8_t profile | RTP 为 1，表示 H4 单流 Profile。HTTP/Echo 的地址、端口与 Profile 均为 0 |
| 11 | uint8_t reserved[5] | 必须全部为 0 |

当前正式 static/fallback 源地址、掩码与租约等待参数仍来自 NetworkService_Start 的既有配置。结构版、长度、保留值、枚举或操作不合法时命令入口返回 SYS_ERR_INVALID_ARG，队列格式二次检验失败时仍按已知 requester/id 完成现有 FAULT。运行时地址不符合子网策略时记录服务故障并进入统一 STOP。格式不合法的 RESTART 在停旧服务之前就应拒绝。RTP 配置只在所属任务内写入，恢复和 RESTART 分别持有自己的值快照。

## Mailbox 接入

- [AppV3Mailbox_Init、AppV3Mailbox_Request、AppV3Mailbox_Receive](../../../CM7/ApplicationV3/Runtime/service_mailbox.c) 目前按 AppV3ServiceCommand_t 的尺寸分配、投递和取出。U1 需要在同一模块内部提供匹配发送和接收缓冲长度的 Network 变体，复用队列代次、Record、本任务身份校验、单调编号、排队顺序及结果预留。保留其他服务当前项大小和初始化函数。不能将 16 字节对象交给按 32 字节复制的队列，也不能让 Receive 把 32 字节写回旧结构体。
- [queue_pool.c](../../../CM7/ApplicationV3/Runtime/queue_pool.c) 以四个 AppMessage_t 大小预留每个宽槽，xQueueCreateStatic 使用 item_bytes，实际队列按该尺寸复制。候选项每邮箱用 4 × 32 = 128 字节，旧设计每邮箱用 4 × 16 = 64 字节。复用已预留槽，队列池总内存不因项宽变化增长。候选 pending restart/活动设置增加 NetworkTask 自有值存储，实际 RAM、栈增量留给 U1 MAP。
- [AppMessage_t](../../../CM7/ApplicationV3/Core/app_messages.h) 含头字段及完整 CameraFrame_t。ARMCC 5 Cortex-M7 探针读回 AppMessage_t 52 B、CameraFrame_t 24 B、现有命令 16 B、候选命令 32 B 和候选配置 16 B。12 项编译期断言包括 4 字节对齐、字段偏移、深度 4 和命令 ≤ sizeof(AppMessage_t)。U1 将对应断言置于实际实现旁。离线 Python 独立核对编码尺寸和布局。
- 成功返回仍只表示入队。满队列用现有 SYS_ERR_BUSY 契约，并取消已预留的结果记录。NetworkService_Readable 按值存入 NetworkTask 持有的待处理请求。AppV3Mailbox_CompleteHardware 保留 command_id、requester、原 ACK/FAULT 格式、唯一终结和背压保留。类型化 START 仍以初始化受理为终结，RTP Ready 由 QUERY 状态确认。沿用现有 Link、IPv4、TCP Listener 和 Client Open 的 0x01/0x02/0x04/0x08，建议在 NetworkService_Observe 使用独立 0x10 表示 RTP_READY（旧位保持原义）。退出 RUNNING 时立即清除，不能用 TCP Listener 判定 RTP 就绪。RESTART 先完成旧 STOP，再初始受理新配置。若已 ACK 的事务在 DHCP/ARP 等待中失败，通过现有故障快照和 QUERY 暴露，不给同一 ID 再发布一次终结。
- STOP 在 NetworkTask 派发后取消等待，服从现有 FIFO 和单 pending 命令背压。运行时的自动恢复没有新申请者，也不能覆盖排队的终结结果。

## IPv4 与会话身份

NetworkTask 在具备 Link、netif up 及实际 local/mask 后验证。RTP v1 仅允许同一 IPv4 子网内的单播主机。目标需非零，拒绝 0/8、127/8、多播、保留的 240/4 和全局广播，并拒绝本机地址。源地址也必须是有效主机地址。掩码必须连续，首版接受 /1–/30。仅在本机与目标按掩码得出同一网络且两者的主机位既不全零也不全一时才建立。/31、/32 留给后续 Point-to-Point 设计。DHCP 暂未配置时等待，不能拿 0.0.0.0 做目标校验或建会话。地址、掩码、网口/Link 或地址有效性变化使旧 RTP epoch 失效。相同有效地址和掩码的 DHCP 续租保留会话。

Profile 1 固定 PT=26、90 kHz、Type 0、Q=255、320×240、1400 字节 UDP 数据报上限、同子网单目标。源端口通过 lwIP 自动选择，不开放 SSRC、初始序号、初始时间戳、TTL、MTU 或帧率覆盖。本轮 Profile 仅定义局域网 RTP 数据路径，完整 RTCP 会话能力仍需另行评审。

每次新 epoch 从经过验证的 RNG 抽取三个独立 32 位字，分别取 SSRC、Sequence 低 16 位、Timestamp。首版拒绝 0 及与上一会话相同的 SSRC，最多取四个 SSRC 候选，失败则经 STOP 回退。当前 [HAL 配置](../../../CM7/Core/Inc/stm32h7xx_hal_conf.h) 未启用 RNG，U1 必须先落实授权的平台 RNG 所有者及有界失败行为。禁止用 MAC、系统毫秒数或固定种子填补 RNG 失败。首帧用随机时间戳，后续以同一 epoch 的 FRAME_OFFER.timestamp_ms 增量乘 90，按 uint32 回绕。同帧所有 RTP 包共享时间戳。CameraTask 写入的是发出帧 Offer 的时钟，采集时刻仍是后续精度需求。序号每个本地成功提交的包加 1。 [RFC 3550 §5.1 和 §8](https://www.rfc-editor.org/rfc/rfc3550.html#section-5.1)
