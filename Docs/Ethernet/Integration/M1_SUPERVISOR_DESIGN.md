# M1 Supervisor 网络管理设计

本文件描述正式 ApplicationV3 ControlTask 中的网络业务管理。实现位于 `CM7/ApplicationV3/Tasks/service_tasks.c`，公共契约位于同目录 `supervisor.h`。它复用现有 Supervisor、Service Record、Business Event、Mailbox 和 BOOT 屏障，不增加任务、队列或第二套生命周期框架。

## 正式调用路径与默认行为

```mermaid
flowchart LR
    A[Application / ControlTask] --> S[AppV3Supervisor]
    S -->|按值配置及唯一事务身份| M[Network Mailbox]
    M --> N[NetworkTask / NetworkService]
    N --> L[Ethernet / lwIP]
    L --> H[HTTP MJPEG 或 UDP Video]
    N -->|真实业务终结 / QUERY| S
    S -->|先启动依赖 / 后停止依赖| C[CameraService]
```

`AppV3_ControlRun()` 只释放原 BOOT 屏障、消费初始化和业务结果、调用 Supervisor Poll。删除原自动 Network START 逻辑。BOOT 可以创建并登记 NetworkTask/静态软件资源；不会自动启动 MAC/DMA、DHCP、HTTP 或 UDP Video。上层必须先提交配置，再明确请求 START。

NetworkTask 仍是唯一 lwIP Raw API 执行者。NetworkService 对资源请求执行 CONTROL 所有者检查，消费邮箱时再次检查 requester；QUERY 可由其他已登记任务取得真实只读业务结果。正式产品内的业务启动/停止调用由 Supervisor 集中发出，验收控制器不进入产品工程。

## 配置与状态所有权

| 数据 | 所有者及更新条件 |
| --- | --- |
| Desired Config | Control 中的 Supervisor。`ConfigureNetwork(config)` 按值复制 16B `NetworkServiceConfig_t`，校验成功才递增 desired_revision；不启动、不重启资源。 |
| Pending Config | Supervisor 的当前 START/RESTART 步骤私有快照。提交到真实 32B Network Mailbox 时再次按值复制；后续 Desired 更新不能改变在途配置。 |
| Session Config | START/RESTART 真实成功 ACK 后保存的实例依据；尚不等于端点就绪。自动恢复后仍据此确认实际配置，而非使用后来更新的 Desired。 |
| Confirmed Active Config | 只有独立 QUERY 的真实终结同时满足当前模式就绪条件后确认。命令入队成功和 START ACK 均不能直接确认。 |
| NetworkService Active/Pending/Recovery | NetworkTask 私有，分别持有配置快照；Supervisor 不读其私有状态，仅消费业务结果。 |

公共 `AppV3SupervisorNetworkStatus_t` 同时提供 desired/active/pending 配置、各自 revision、实际 pending command_id/operation、上层 requested_operation、结果、所有权和就绪事实。`SYS_OK` 的请求返回只证明协调计划已受理；结果通过 `ReadNetwork()`/`Read()` 观察。配置或重启遇在途步骤/计划返回 BUSY，原身份和快照不被覆盖。

## 公共入口

| API | 行为 |
| --- | --- |
| `AppV3Supervisor_ConfigureNetwork(config)` | CONTROL 中纯配置；版本、长度、保留字节、目标、端口、Profile 由生产纯校验器核对。非法值不修改旧 Desired。 |
| `AppV3Supervisor_StartNetwork()` | 采用当前 Desired，先确保 Camera 依赖 ACTIVE，再提交 typed START，并等待独立 QUERY 就绪。已有不同配置的实例需显式 RESTART。 |
| `AppV3Supervisor_StopNetwork()` | 立即撤销运行/自动恢复意图，可加入当前计划，但不清除任何已入队事务身份。按真实终结推进 Network→无其他消费者需要时的 Camera STOP。 |
| `AppV3Supervisor_RestartNetwork()` | 在停止旧实例前完成静态配置/相机格式校验；冻结本次 Desired，真实 RESTART 完整退休旧实例，再等待新端点 QUERY。 |
| `AppV3Supervisor_Recover(NETWORK)` | 等同 StopNetwork；不会把停止称为恢复运行。重新运行必须明确调用 START/RESTART。其他组件保留原 Recover 契约。 |
| `AppV3Supervisor_Set(mask, file_number)` | 保留 USB/Storage/Camera 原组件计划 API；加入 NETWORK 必须已有有效配置。网络失败时不取消已确认的其他消费者。 |

全部入口限 CONTROL、业务 BOOT 已完成上下文。快照读 API 也限 CONTROL，无跨任务共享可变状态或局部变量指针。

## 配置范围

正式视频配置支持明确 Static IPv4 或 DHCP，HTTP/MJPEG 或自定义 UDP Video。当前 16B V1 配置没有本机静态地址字段；Static 使用既有板级 `192.168.50.2/24`、gateway 0，不在本轮扩展 ABI。UDP 目的 IPv4 为主机序整数，端口和 Profile 必须合法；DHCP 场景的当前子网等动态条件仍由 NetworkTask 校验。

Supervisor 不接纳 Echo 或 DHCP_FALLBACK 视频配置：Echo 保留在底层兼容接口；fallback 底层 30s 定时器不与 Supervisor 30s 就绪门禁争用。正式 CM7 Raw 相机格式拒绝网络视频配置，不修改 Camera 模式或借用底层 Capture。UDP Video 沿用自定义分片协议，不引入 RTP。

## 就绪与自动恢复

HTTP 必须由 QUERY 证明 HW_ACTIVE 且 Link/IP/listener 位为 7；UDP Video 必须证明 HW_ACTIVE 且 Link/IP/UDP ready 位为 0x13。START ACK 只记录实例所有权，随后每 100ms 通过真实邮箱 QUERY 确认。

`NETWORK_SERVICE_RECOVERING=0x20` 使业务结果明确区分 NetworkService 自有的退休/冷却/重建过程。Supervisor 保留 Camera 依赖、清除网络 active 事实并有界观察，不额外发起第二轮重启。恢复后历史 first_fault 可以仍非零；判断依据是本次 QUERY 的结果、当前硬件状态、就绪位和 recovering 位，不将历史首错误判为恢复失败。

稳定期每 100ms 仍通过真实 QUERY 观察状态。Link 暂失而 HW_ACTIVE 时保留实例，不伪造退役或自动重复 START；重新满足就绪位可再次确认。非 recovering 的 FAULT/QUIESCING/READY 导致撤销网络目标并推进完整 STOP。

## 资源与隔离

Supervisor 整改相对冻结网络候选不改变既有任务优先级、栈、TCB、队列容量或 IPC ABI。相对 main，本轮新增 NetworkTask 的2048字栈、静态TCB及必要邮箱/事件配额，既有任务的配置保持不变，完整增量见内存审计。ARMCC5 真实编译得到 Network Config 16B、Network Mailbox Command 32B、Supervisor Network Status 84B、完整 Supervisor Status 284B；这些后两项是 Control 本地快照，不扩展消息 ABI。Supervisor 新增的配置和计划状态是静态值对象；精确 RAM 增量以最终 ARMCC5 MAP 为准。它不访问 PCB、DMA Descriptor、Camera Frame Lease 或 JPEG 指针，资源退役只接受生产服务的真实硬件终结。

Camera 依赖由原组件表展开。停止网络时仍活动的 USB/Storage 保留 Camera；故障回退只保留已经确认 active 的其他显式消费者，不能重试尚未完成或所有权 uncertain 的 START。显式 STOP 保留其他既定业务目标。

软件测试、最终构建与已知未验证硬件风险分别见 `M1_REGRESSION_REPORT.md`、`M1_BUILD_REPORT.md`、`M1_RISK_REGISTER.md`；本设计不声明硬件或长期稳定性 PASS。
