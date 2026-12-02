# 验收控制器状态机与 API 顺序

以下定义拟实现的测试控制器。当前未生成控制器 C/H，状态转换为待审核设计。

## 测试输入和静态所有权

调试输入拟采用一个值类型结构，包含 uint32_t revision、uint32_t operation 和原 16 B NetworkServiceConfig_t，共 24 B。它属于验收固件，独立于生产 Mailbox ABI。用户在 CPU 暂停时填写 operation/config，最后写入递增 revision，再恢复运行。Control 按值锁存一次完整请求，公开只读 accepted_revision、state、first_fault、cleanup_result 和 pending 身份。

同一时刻最多一个生命周期或 QUERY 命令在途。请求被实际入队后配置快照不变。测试配置含 version=1、size=16、service_mode=2、profile=1 和五个零保留字节。peer_ipv4 是主机序整数。DHCP 示例 PC 192.168.137.1 对应 0xC0A88901；实际采用值必须由后续 H0 读取的真实网卡地址决定。

初始状态只等待，不能默认开启 Camera、USB、录像或 UDP。BOOT 完成与 Record 发布只代表软件服务就绪。

## 状态图

~~~mermaid
stateDiagram-v2
    [*] --> BOOT_WAIT
    BOOT_WAIT --> IDLE: 业务就绪并订阅成功
    IDLE --> NET_START_WAIT: 显式 H0 命令已入队
    NET_START_WAIT --> NET_READY_WAIT: 匹配 START 终结成功
    NET_READY_WAIT --> H0_READY: QUERY Link+IPv4+ARP 就绪
    H0_READY --> CAMERA_START_WAIT: 后续流测试另行授权
    CAMERA_START_WAIT --> STREAM_OBSERVE: Camera START 终结成功
    STREAM_OBSERVE --> NET_STOP_WAIT: 显式停止或异常收尾
    H0_READY --> NET_STOP_WAIT: 显式停止
    NET_STOP_WAIT --> CAMERA_STOP_WAIT: Network 已确认退休
    CAMERA_STOP_WAIT --> DONE: Camera 已确认退休
    DONE --> IDLE: 证据封存后显式新命令
    NET_START_WAIT --> CLEANUP: 启动失败
    NET_READY_WAIT --> CLEANUP: 地址错误或超时
    CAMERA_START_WAIT --> CLEANUP: Camera 失败
    STREAM_OBSERVE --> CLEANUP: 故障
    CLEANUP --> NET_STOP_WAIT: 按原 API 继续退休
    NET_STOP_WAIT --> UNCERTAIN: 超时或未退休
    CAMERA_STOP_WAIT --> UNCERTAIN: 超时或未退休
    UNCERTAIN --> CLEANUP: 保留旧身份并获准继续清理
~~~

状态名只是测试控制器的进度，生产服务仍用 APP_V3_HW_*。SOURCE_EVIDENCE.json 中的源码检查结果不证明本状态机已经运行。

## H0 的公开 API 顺序

| 步骤 | 调用或观察 | 判定 |
| --- | --- | --- |
| 1 | AppV3_BusinessReady，AppV3Business_Subscribe | Registry 已发布，验收回调成功登记 |
| 2 | CameraService_Request(id, HARDWARE_QUERY, 0) | Camera 保持 READY |
| 3 | NetworkService_RequestConfig(id, START, snapshot) | SYS_OK 只表示配置已入队 |
| 4 | 消费匹配业务终结 | result=SYS_OK，实际硬件报告符合 START 接纳语义 |
| 5 | NetworkService_Request(id, QUERY, 0) | 每次 QUERY 等其终结后再发下一条 |
| 6 | 匹配的真实 QUERY | requester/service/id 匹配，real_hardware，result=SYS_OK、state=ACTIVE、hardware.first_fault=SYS_OK，(flags & 0x13)==0x13，且 listener/client 位 0x0C 均为零 |
| 7 | 板端只读诊断、PC 原始网络快照 | 核对实际地址、Mask、目标端口、PHY/MAC 和首故障记录 |

H0 期间 Camera 不启动采集。UDP 帧源可能申请帧，Camera 的拒绝 OFFER 携带 INVALID_STATE 和零 epoch/lease，NetworkFrames 继续发送 RETURN_ACK_CONSUMED 结束该拒绝事务。不能把该状态描述成没有 Camera 消息交互。该组合需后续生产路径测试和实板核验。

NetworkServiceStatus 的 config 不全部公开。验收控制器锁存配置只能证明命令已提交；配置按值复制由现有 ABI 测试和后续真实结果/数据报共同证明。禁止修改 s_network 或 Mailbox 内存来补齐只读快照。

## 后续流启动和收尾

H0 就绪后，CameraService_Request(id, START, 0) 启动实际采集，等待匹配 Camera START 终结。Camera 只有看到并归还首个完整帧后才报告 ACTIVE。NetworkTask 后续通过原 NetworkFrames 路径取得 JPEG。

完成或失败时，先 NetworkService_Request(id, STOP, 0)。等待该命令的匹配终结且清理 result=SYS_OK。生产 NetworkService_Stop 内部已等待 UDP Token、PCB、NetworkFrames_Retired 和 netif/MAC 退出。若尚有不确定资源，Camera 保持运行，以便完成租约归还。

Network 退休后，再 CameraService_Request(id, STOP, 0)，等待真实停止及帧握手退休。收尾成功与本轮 first_fault 分开记录，成功清理不会把失败验收改为 PASS。H5 RESTART 使用锁存完整配置的 RequestConfig(RESTART)，只能在该阶段单独审核通过后执行。

## 命令、迟到结果和背压

Command ID 从非零递增水位分配，STOP 不重置。到 UINT32_MAX 后拒绝新事务。只对明确未入队的 BUSY/NO_RESOURCE 保留同一 ID 和配置后续再提交，成功入队后禁止重发。记录 pending 的 service、operation、command_id、提交时刻、deadline 和配置引用的静态副本。

Mailbox 或 CONTROL 队列背压时继续 Drain、事件等待和正常服务调度。结果以原身份保留，不能把入队成功当终结。每服务 sequence 只要求递增，不假设恰好加一，因为还可能有其他合法请求者的结果。

外层等待超时后保留 pending 和 uncertain，继续消费迟到终结。新 START/RESTART 被拒绝，不直接清空旧身份、租约或池计数。旧终结明确到达并完成收尾后才能新建事务。

Camera START 阶段上限为 3000 ms，失败时还会重置 started_ms 并进入另一个最多 3000 ms 的 QUIESCING 回滚阶段。Camera START 的外层终结等待拟定为 8000 ms，覆盖启动、回滚及投递余量；显式 Camera STOP 外层等待拟定为 5000 ms。Network STOP 生产上限为 130000 ms，外层拟定为 135000 ms。上述余量仍需后续调度及背压测试验证，不能承诺在任意背压下必达。外层超时只能形成诊断和阻塞，不能替代退休证据。

## 严格单帧阻塞

现有 UDP Video 自动请求下一帧，Network 每 10 ms 推进，Control 默认以 100 ms 回查。公开 API 没有单帧配额、帧源暂停或精确发送截止入口。

PC limit=1 能证明收到、重组并校验一张帧。Control 在观察 frames_sent 后 STOP 可能已经发出了后续帧。若 H1 必须证明线上恰好一张完整 JPEG，则当前范围为 BLOCKED_SCOPE_DECISION，需要独立审核明确验收语义或批准后续最小接口设计。本轮不通过生产 Hook、改调度周期或直接操作 NetworkFrames 来实现单帧门禁。
