# U1-A Network 控制接口与配置生命周期

基线 8ee822f529c086b5e52b91155ae6f55187d877df。分支 codex/ethernet-udp-rtp-u1。实施范围为 Network 控制接口、Mailbox ABI 和配置所有权。

## ABI 与 Mailbox

[network_service.h](../../../CM7/ApplicationV3/Services/Network/network_service.h) 定义 16 B、4 B 对齐的 V1 配置。[service_mailbox.h](../../../CM7/ApplicationV3/Runtime/service_mailbox.h) 定义 Network 专用 32 B、4 B 对齐的命令。

| 对象 | 字段偏移（字节） |
| --- | --- |
| Network 私有命令 | command_id 0，operation 4，argument 8，requester 12，payload 16 |
| V1 配置 | version 0，size 1，address_mode 2，service_mode 3，peer_ipv4 4，peer_port 8，profile 10，reserved 11 |

两个生产模块均有 ARMCC 5 编译期尺寸、字段偏移与对齐检查。Network 命令尺寸受 AppMessage_t 52 B 上限约束。现有 Camera、USB、Storage 仍使用原来的 AppV3ServiceCommand_t 16 B 布局。使用四个静态槽，Network 命令实际占 4×32 B，原来为 4×16 B。队列池早已按 4×52 B 预留，无新增静态队列存储。FreeRTOS xQueueSend 在调用返回前按项宽复制，发起方的栈和配置对象可以随后复用。

NetworkService_Request 维持原签名和命令号。legacy START/RESTART 继续使用低两位地址模式及 0x100 HTTP 位，普通命令的 argument 保持原义。NetworkService_RequestConfig 只接受 START/RESTART，按值提交 16 B 配置，入队成功后使用原有 Service Events 异步终结。Requester 由实际已登记任务确定，拒绝自调度。两条入口共享原 Record、Command ID 单调校验、非 Control 请求结果预留及失败取消。队列满返回 BUSY，终结结果背压保留原身份并先于下一条读取。

## 明确的模式与验证顺序

| 模式 | 控制与服务 |
| --- | --- |
| Echo | TCP 5003 和 UDP 5005，CONNECT TCP 5004 仍按原命令发起。 |
| HTTP | TCP 80 与原动态 JPEG 源。保留旧 CLOSE_CLIENT 的活动服务幂等语义。 |
| RTP | 结构合法时同步返回 SYS_ERR_NOT_SUPPORTED。不会排队或启动任何端口。 |

V1 要求版本和长度命中、有效枚举、保留字节全零。HTTP/Echo 的 RTP 参数必须全零。RTP 结构校验包括单播范围、非零端口和 H4 Profile 号。RTP 同子网与本机地址的运行时校验留给接入传输的阶段。命令接受前检查操作类型，NetworkTask 解码时复核。非法类型化请求没有入队或终结回执，非法旧 RESTART 维持原异步错误回执，校验都发生在 BeginStop 前。旧 START 的生命周期与错误优先级保持原样。

## 配置所有权与退休

| NetworkTask 持有状态 | 取得与清除 |
| --- | --- |
| Active Config | Start 按值接纳，资源仍归本实例时保留，Stop 成功后清除。 |
| Pending Config | 从真实队列解码后按值保存。START 或 RESTART 使用其自身配置。RESTART 等现有 STOP 退休后再交给 Start，事务终结时清除。 |
| Recovery Snapshot | 符合原自动恢复条件的 MDIO 故障从 Active Config 完整复制，等待资源退休与 500 ms 冷却，仅消费一次。STOP/RESTART 接受时取消自动恢复并清除快照。失败退休也清除自动恢复资格。 |

原故障门槛、自动恢复次数、FrameSource/TCP 退休、HTTP/MJPEG 对外接口和地址策略继续沿用。NetworkTask 是唯一读写三份配置和执行 Raw API 的任务。U1-A 尚无生产 RTP 发送路径，故恢复快照由真实 HTTP/DHCP 与 Echo/static 模式组合证明隔离。

## 证据索引

- [正式 CM7 构建与链接段](U1_A_Build.md)
- [实际生产队列和回归结果](U1_A_Test_Results.json)
- [NetworkService 实现](../../../CM7/ApplicationV3/Services/Network/network_service.c) · [Mailbox 实现](../../../CM7/ApplicationV3/Runtime/service_mailbox.c) · [Cortex-M 场景](../../../Tests/ApplicationV3/startup_test.c)

本轮实板、RTP Packetizer、ARP、RNG 和生产 RTP 恢复互通为 NOT_RUN。类型化入口在正式应用出现实际调用前可能被链接器回收，Cortex-M 用例覆盖其实际生产函数和队列路径。正式任务栈配置保持原值，实板栈高水位等待后续硬件阶段。
