# M0 架构审计

审计对象：main `851c1115fe097f7fd2e0bdcaa5f7b3f8c03feb71` → 生产候选 `78278968afafe881f8bda2584c490206ef9a191a`。验收证据提交 `85353f47c2ded5f393ef2f3c9b7eeb5128d6b6eb`。日期：2026-12-05。本文行号均指生产候选，除非显式标注 main。M0 不修改生产文件、不构建、不操作硬件；以下“已核对”是源码静态结论，不是新固件 PASS。

## 1. 实际依赖与职责

```mermaid
flowchart TD
  Control[生产 ControlTask / Supervisor] --> MB[Runtime Mailbox / Registry / Events]
  MB --> NT[NetworkTask / NetworkService]
  NT --> NF[NetworkFrames: Camera 事务与单个私有副本]
  NF --> MSG[既有 FRAME_REQUEST / OFFER / RETURN / ACK]
  MSG --> CT[CameraTask / CameraService]
  CT --> CAP[CameraCapture / JPEG FIFO]
  NT --> HTTP[HTTP / MJPEG Service]
  NT --> UV[UDP Video Service]
  HTTP --> TCP[Platform TCP / Transport]
  UV --> UTX[Platform 独立 UDP TX]
  TCP --> LW[lwIP Raw API]
  UTX --> LW
  NT --> NET[Platform Network / Netif]
  NET --> LW
  NET --> MAC[MAC / PHY / DMA / Board]
```

- `Platform/Ethernet` 拥有 PHY、MAC、DMA、专用内存、netif、lwIP 端口、TCP/UDP 与 TX PCB。`eth_execution.c:7–23` 绑定拥有者，正式宏下未绑定即拒绝执行；`lwipopts.h:68–71` 将 Raw API 核心断言连接到同一检查。
- `CM7/Service/Ethernet` 拥有 HTTP、MJPEG 状态机、通用 JPEG 复制与 UDP Video 分片。HTTP/MJPEG 经帧源回调借用数据，不直接调用 OV5640/DCMI/DMA。UDP Video 当前是自定义 H7 UDP V1 完整 JPEG 分片协议，**不是 RFC 2435 RTP/JPEG**（`eth_udp_video.c:9–12,63–82`）。不得因历史支线名将其称为已实现 RTP。
- `ApplicationV3/Services/Network` 拥有业务模式、地址/配置快照、错误升级、生命周期、Camera 消息交接。`network_frames.c` 对 FIFO 地址/容量常量的依赖用于复制范围校验，不修改 FIFO 算法，也不直接释放 CameraCapture Lease。
- 通过 Source 回调返回到 Application 是依赖倒置，不表示 Service 可以任意调用 Camera 硬件。正式配置未定义 ETH_MAC_HOST_TEST 时，Platform 的有效依赖未引入 Application/测试头文件；源码中的 eth_board_stm32h747.c、eth_mac.c 保留该宏下的 fake_hal.h 主机测试适配，必须核对 Target/Group/File 宏与 include。当前未发现 HTTP 直接操作相机寄存器或 Application 修改 Ethernet Descriptor 的上述禁用路径。此结论限本次差异边界，不能替代所有函数行为验收。

## 2. 正式任务、BOOT 与默认行为

`app_services.c:27–35,84–92` 新增静态 Network 栈 2048 个 `StackType_t`（ARM32 为 8192 B），优先级 2；Camera 1536 字/优先级 3、USB 2048 字/优先级 4、Storage 2048 字/优先级 1 保持原值。`service_tasks.c:23–25` 的既有 Control 栈 768 字保持原值，TCB 数组随 `RUNTIME_TARGET_COUNT` 扩大。

Network 通过原 `AppV3_StartServices()` → `AppV3_CreateThread()`，随后 `AppV3_ServiceRun()` 等待原 BOOT、`AppV3_NetworkInit()` 创建专用 Mailbox，绑定唯一执行上下文，沿用 Record 发布和初始化结果。它不是验收专用任务（`service_tasks.c:30–83`; `network_service.c:532–549,773–775`）。新增任务的初始化失败会参与全局 BusinessReady，因此即使不启用传输也影响原启动成功条件。

候选正式 `h7_mac.uvprojx:3578` 定义 `ETH_NETWORK_SERVICE`。`APP_NETWORK_BOOT` 未在正式目标定义，在 `service_tasks.c:109–114` 默认 0；因此不会自动向 Network 发布 START。**但不是“网络相关代码完全未运行”**：NetworkTask、队列、Record、10 ms Advance 常驻；首次 START 之前 `eth_network_timers_poll()` 受 `s_lwip_initialized` 门禁，不调用 `lwip_init()` 或 `sys_check_timeouts()`（`eth_network.c:194–235,330–333`）。首次启动后的全局 lwIP 定时器继续存在，STOP 只退休实例资源。

禁止将 `acceptance_control_tasks.c`、验收文件级 Control 替换宏、Keil Watch 命令、验收状态机引入产品。验收 `85353f` 是证据来源，不是生产控制方案。

## 3. 生产启动方式与未闭合部分

现有生产可达路径是登记的 ControlTask 调用 `AppV3Supervisor_Set(APP_V3_PIPE_NETWORK, 0)`，Supervisor 展开 Camera 依赖后启动 Camera，再启动 Network，关闭时反序（`service_tasks.c:163–168,299–337,341–373`）。`Supervisor_Submit():441–444` 固定调用旧入口 `NetworkService_Request(..., 0x101U)`，其含义为 **DHCP + HTTP**。

UDP Video 的公开类型化入口 `NetworkService_RequestConfig()` 已存在（`network_service.c:760–770`）；配置由登记调用任务按值送入 Network Mailbox。但当前生产 Supervisor **不能传递或持有该类型化配置，也不能将 UDP Video 目标、Profile、模式切换纳入自身 desired/active 计划**。直接从其他任务发 typed START 技术上可达，却会绕开 Supervisor 的 Camera 依赖和组件状态协调，不应被当作正式产品集成完成。

**M0-ARCH-01 / P1 / REVIEW_REQUIRED**：在 M1 先由用户确认正式产品的启动入口与配置归属。建议沿用生产 Control/Supervisor 维护配置快照、依赖和真实终结，不另造控制框架；具体接口变更需单独评审。M0 只登记缺口，不实现。此项阻止宣称“UDP Video 已完成正式产品启动集成”。默认不得启用自动网络视频启动。

## 4. Mailbox、Queue Pool 与事件 ABI

- `Common/Inc/runtime_event.h:15` 在旧成员尾部新增 Network，旧任务数值不移位，COUNT 增加；会扩大所有按 COUNT 分配的静态状态。它是任务身份枚举，不等于 IPC wire ABI 改版；仍须运行 IPC ABI/双核回归，不能仅凭旧枚举序号不变判 PASS。
- `app_messages.h:18–25` 在既有通道后新增 Network 双向帧通道；`app_messages.c:58–105,118–168` 限定生产者/消费者与消息种类，唤醒只是通知，不转移所有权。
- `queue_pool.c:7–13` MESSAGE_SLOTS 从 9→12、SIGNAL_SLOTS 从 3→4：静态池从 12→16。旧 Service 命令大小不扩大；Network 独占 32 B Command，含 16 B 配置值载荷（`service_mailbox.h:8,28–37`）。
- `service_mailbox.c:91–147` 由已登记任务身份建立 requester、预留终结位置、同步复制 payload 后零等待入队；失败取消预留。命令队列禁止保存调用者配置指针。`194–210,223–231` 保留逐来源单调 ID 和实际结果背压；此代码是共享基础设施改动，需生产 FreeRTOS Queue 路径验证，不能仅运行离线模型。
- `network_service.c:56–58,305,430–431,518,523–525` 分离 Active/Pending/Recovery 配置。非法 RESTART 在 BeginStop 前被 Decode/Validate 拒绝。STOP 取消自动恢复。重启必须等旧资源退休；不得只清状态字段。

**M0-ARCH-02 / P1 / REVIEW_REQUIRED**：共享 Mailbox、静态队列与 BOOT 扩容是当前产品即使传输默认关闭也可达的变化；M1 必须执行原 ApplicationV3、启动超时、结果背压、其他消费者契约回归及实际 RAM/栈审计后再决定可引入。

## 5. 三类资源、Token 与时序

```mermaid
sequenceDiagram
  participant N as NetworkFrames / NetworkTask
  participant C as CameraService / CameraTask
  participant S as HTTP 或 UDP Video
  N->>C: FRAME_REQUEST(command_id)
  C->>C: Acquire JPEG Lease
  C-->>N: FRAME_OFFER(epoch,lease_id,frame,timestamp)
  N->>N: 校验范围并8字节分段复制到AXI私有缓冲，DSB、CRC32
  N->>C: FRAME_RETURN(完整事务身份)
  C->>C: 合法Camera拥有者归还原Lease
  C-->>N: RETURN_ACK
  N->>C: RETURN_ACK_CONSUMED
  N->>N: 消费确认入队成功后，私有副本ready
  S->>N: AcquireView → pinned token
  S->>S: TCP环复制或UDP PBUF复制提交
  S->>N: ReleaseView(同token)
```

- Camera 原始 Lease：`camera_service.c:114–119,171–182,197–213,250–274` 用 command/epoch/lease 三元身份核对，只有 CameraTask 调用 Capture Release。
- 私有 JPEG：`network_frames.c:9,23–26,205–244` 唯一 61440 B，跨 FIFO 尾部由通用复制器校验，两段各按至多 8 B 复制并 DSB，CRC 同次计算。`offer_ms` 来自 OFFER，**不是硬件曝光/采集完成时间**（`:242`）。
- 私有 Token：`:123–155` 唯一消费者 pinned，Token 不复用，达到 UINT32_MAX 拒绝；`:323–338` 完成 RETURN_ACK_CONSUMED 入队才发布副本。Pause/Stop 撤销准入但继续旧事务；pinned 归还前不能复用缓冲。HTTP 与 UDP Video 必须互斥，不能并行各借一帧。
- TCP 应用环：`eth_tcp.c:467–468` 复制应用数据，`:352` 向 lwIP 使用 `TCP_WRITE_FLAG_COPY`。应用缓冲可复用、lwIP 已复制、TCP peer ACK、TIME_WAIT PCB 退休是不同事件；不得将 `send=OK` 当作对端收到或完整 STOP。
- UDP：`eth_udp_tx.c:114–131` PBUF_RAM + pbuf_take，发送后释放本地引用；MAC/ARP 中若有数据其引用属于 lwIP/驱动副本，不是原 s_jpeg 指针。当前 ARP 就绪门禁和 NULL 探测避免帧数据挂载到未解析队列。`eth_udp_video.c:205–249` 每次最多两次发送尝试、5 ms 窗口，Lease 250 ms 截止；一次 ERR_MEM 延后重试，再失败结束帧。成功只证明本机提交。

**M0-ARCH-03 / P1 / REVIEW_REQUIRED**：25 FPS 优化改变共享 Camera 分发推进与轮换公平性（`camera_service.c:218–305`），网络 JPEG 可在同轮 Acquire 后投 OFFER、Release 后投 ACK；USB/Storage 原逐轮行为保留，但被同一轮换器调度。必须运行多消费者/队满/迟到/旧 Epoch/停止回归和 Camera+USB+SD+Network 联合实板验证，不能因 USB/Storage 文件无 diff 断言它们不受影响。

## 6. 完整 STOP 与恢复边界

`NetworkService_BeginStop():351–368` 先关闭 NetworkFrames 准入，再通知 UDP Video/HTTP/Transport，设置 draining。Advance draining 分支只接收/推进定时器，不走可重启 MAC 的正常链路服务（`:695–716`）。

`NetworkService_Stop():371–411` 顺序确认 Video pinned/PCB、Transport TCP/TIME_WAIT 与 UDP、HTTP Source、NetworkFrames 原事务及私有借用全部退休，最后 `eth_network_stop()` 清 DHCP、ARP、MAC/DMA、netif。未确认退休保留拥有者，不以清布尔值伪造释放。整体等待上限 130 s；失败保留 draining/资源供显式后续退休尝试，不应宣称所有故障都能自动恢复。

MDIO 达连续阈值 3 后才升级；首次符合条件可用完整 Recovery Snapshot 进行一次自动重建，先退旧资源、冷却 500 ms、再等 Link/IP/模式端点 30 s（`:424–487,707–713`）。不无限重启。H2 新增 66 次 MDIO 超时的根因未关闭，本文不修改阈值、MDC 或 PHY 时序。

## 7. 内存与早期初始化影响

| 窗口 | 候选地址/范围 | 所有者、属性 | M0 结论 |
|---|---|---|---|
| IPC | 0x38000000–0x38000FFF | 原共享窗口、MPU1 非缓存 | 原地址未变；回归双核 ABI |
| SDRAM | 0xD0000000–0xD07FFFFF | 原 MPU2 8 MiB；FIFO 0xD0480000 起 512 KiB | 主线实现保留，不能把分支测试 BSP 覆盖过来 |
| SDMMC DMA | 0x24000000–0x24007FFF | 原 .sdmmc_dma、MPU3 非缓存 | 原地址保留 |
| lwIP/CPU | 0x24010000–0x2401FFFF | MPU5 64 KiB，CPU cacheable/bufferable、non-shareable | 新常驻保留区，不可只看 MEM_SIZE=12 KiB |
| JPEG 私有 | 0x24020000–0x2402EFFF（61440 B） | .network_jpeg；MPU6 覆盖64 KiB，cacheable/bufferable | 保持 R1 方案；后4 KiB不能被不兼容属性用户占用 |
| Ethernet DMA | 0x24078000–0x2407FFFF | .ethernet_dma，MPU4 32 KiB 非缓存、shareable、XN | Descriptor/收发缓冲独占 |
| MDIO 首故障 | 0x2001FFC0–0x2001FFFF | UNINIT64 B | DTCM普通区由128 KiB缩至0x1FFC0；首故障可跨暖复位保留 |

来源：`main.c:74–98,185–195,325–326`，`eth_memory.c:14–43`，`h7_mac_CM7_custom.sct:31–69`，`camera_mjpeg_fifo.h:7–9`。仅静态地址范围无重叠，不证明最终 MAP 符号实际大小、Cache 一致性和硬件安全。

**M0-ARCH-04 / P1 / REVIEW_REQUIRED**：早期 `eth_memory_configure()` 无条件建立 MPU4；`ETH_NETWORK_SERVICE` 下建立 MPU5/6并在 Framework 后启 DCache。候选正式目标已定义该宏，所以 `APP_NETWORK_BOOT=0` 仍改变 MPU、DCache、链接内存、任务及初始化资源。`eth_memory_valid()` 主要核对 DMA Region4及更高区覆盖，不是 MPU2/3/5/6和全部 Cache/并行外设的完整健康证明。必须将产品 JPEG/Raw、所有初始化顺序、USB/SD/Camera DMA 和实际读回列为门禁；不能靠功能开关跳过审计。

## 8. 外围与注册核对

main→候选的 `CM4/`、Camera BSP/Device/Media、USB/Storage Service、USB底层、IPC实现没有生产 diff；主线 CM4 HAL 后 500 ms 延时及注释不应改动。并不表示行为完全不受公共任务身份、队列池、Camera 分发、DCache 和新 IRQ 影响。

MAC 使用自有 ETH IRQ (`eth_mac.c:456`)，ISR 不执行阻塞日志或 FreeRTOS Raw API；其 NVIC 开启在真实 MAC 启动路径（`:317–319`），而不是模块 Initcall。M1 必须确认与 HAL_ETH/已有 ETH handler 不重复链接；不得为了链接成功复制 HAL 初始化。新增网络模块未要求另加 Device/Framework 自动注册，实际入口是 Registry→NetworkTask→START。

## 9. M0 结论与后续边界

职责分层可作为选择性集成基础，但上述 P1 仍是集成审核事项。生产 Supervisor 的 UDP 配置缺口、共享运行时副作用、MPU/DCache常驻影响与多消费者行为须逐项闭合。M0 完成的是审计材料，不是 `READY_FOR_MERGE`、硬件 PASS 或 M1 实施授权。

逐文件职责审查见 `ARCHITECTURE_REVIEW.md`。未来架构/行为整改与纯格式/注释整改必须分别提交；后者核对有效 C/H Token、预处理指令与实际 Flash 装载代码/数据。完成后状态只能先进入 `READY_FOR_USER_CODE_REVIEW`，独立 GPT 审核不替代用户批准，最终合并另需单独授权。
