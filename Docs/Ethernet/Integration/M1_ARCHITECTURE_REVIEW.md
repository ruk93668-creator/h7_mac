# M1 生产架构独立复审

## 范围和结论边界

复审工作树：`output/ethernet_main_integration_m1_20261205`；M0 父基线 `e7c4e2904418d652e4972f772b556ae71367b6d4`，main `851c1115fe097f7fd2e0bdcaa5f7b3f8c03feb71`，选择性生产来源 `78278968afafe881f8bda2584c490206ef9a191a`。本次仅复审实际生产调用关系、生命周期和正式工程配置，不以验收控制器或独立网络工程代替产品接入。

源码静态复审完成。发现的三个可达 P1 已在 Supervisor 代码中整改；通用 Recover 的网络语义及 fallback 配置边界也已闭合。最终正式构建、全量回归、MAP 和最终提交关联由 `M1_BUILD_REPORT.md`、`M1_REGRESSION_REPORT.md`、`M1_MEMORY_AUDIT.md` 和最终 SHA 清单出具。本文件不将尚未完成的验证记为 PASS，不构成合并或烧录授权。

## 实际依赖及唯一执行者

```mermaid
flowchart TD
    Control[正式 ControlTask] --> Sup[ApplicationV3 Supervisor]
    Sup --> API[NetworkService 公共 API]
    API --> MB[32B Network Mailbox]
    MB --> NT[正式 NetworkTask]
    NT --> NS[NetworkService 生命周期]
    NS --> HTTP[HTTP / MJPEG Service]
    NS --> UDP[自定义 UDP Video Service]
    NS --> NF[NetworkFrames 单一 JPEG 视图]
    NF <-->|FRAME_REQUEST / OFFER / RETURN / ACK| Camera[CameraService]
    Camera --> Capture[CameraCapture / JPEG FIFO]
    HTTP --> Port[TCP / UDP / Transport / Network / Netif]
    UDP --> Port
    Port --> LW[lwIP Raw API]
    Port --> MAC[MAC / DMA / PHY Platform]
```

- 生产目录内 `NetworkService_Request()` / `NetworkService_RequestConfig()` 的资源操作调用点只有 `service_tasks.c:Supervisor_Submit()`。没有验收 ControlTask、测试 main、JPEG Fixture 或测试 BSP 进入正式源列表。
- Supervisor 保存业务期望、已确认配置及在途身份。其 API 只能在 CONTROL 登记任务上下文调用。NetworkService 入口与邮箱消费侧均拒绝非 CONTROL 的非 QUERY 操作；其他合法登记任务仍可取得只读 QUERY 终结。
- `NetworkService_IsOwner()` 绑定 `eth_execution`；身份检查拒绝 ISR、PRIMASK/BASEPRI 临界区、未运行调度器及外来任务。`NO_SYS=1` 保持 Raw API 单拥有者模型，不创建 `tcpip_thread` 或第二个网络执行者。
- `AppV3_NetworkAdvance()` 调用 `eth_network_poll()`、超时轮询、Transport、HTTP/UDP 及帧消息处理。排空状态使用 `eth_network_drain_poll()`，不再进入正常 MAC 拉起路径。
- HTTP/MJPEG 和 UDP Video 仅通过 Source 回调借用网络私有 JPEG，不调用 DCMI、CameraCapture 或 OV5640 寄存器。Platform 通过可注入的执行检查回调识别拥有者，不依赖 ApplicationV3 的结构体。
- `AppV3_ServiceRun()` 是 main 已有的常驻服务循环模式；NetworkRun 复用该调度器和原 BOOT 屏障，不另建生命周期框架。

## Supervisor 配置与生命周期

`NetworkServiceConfig_t` 保持 16B，`AppV3MailboxNetworkCommand_t` 保持 32B。配置版本、长度、保留位、目的地址、端口和 Profile 均在停止旧实例前校验；配置通过真实 FreeRTOS 邮箱按值复制。没有调用者栈指针进入队列。

正式 Supervisor 支持 HTTP/MJPEG 与 UDP Video，地址模式仅为 STATIC、DHCP。STATIC 本机固定 `192.168.50.2/24`、网关0；V1 不支持任意本机静态 IPv4 参数。底层旧接口的 Echo 与 DHCP_FALLBACK 仍保留兼容性，正式 Supervisor 不接纳 fallback：底层30秒才回退，不能误称能在相同30秒的独立 QUERY 就绪门禁内完成。

| 对象 | 真实拥有者及提交条件 |
|---|---|
| Desired Config | Supervisor 按值保存；配置成功本身不启动网络 |
| Pending Config / ID / Operation | 当前真实邮箱步骤独占，终结或明确未入队失败前不可复用 |
| Service Active Config | NetworkTask 在接口和模式绑定成功后提交；部分失败仍保留资源退休责任 |
| Supervisor Active Config | 成功 START/RESTART 终结后，还需新的匹配 QUERY 确认端点就绪才提交 |
| Session Config | Supervisor 冻结本次成功建立实例的配置，后续 Desired 更新不能改写其依据 |
| Recovery Snapshot | NetworkTask 首次可恢复故障捕获完整 Active Config；后续请求不能覆盖 |

START/RESTART 的旧 Service ACK 表示实例资源建立，不能视为 DHCP、Link、ARP 或 Listener 已就绪。Supervisor 随后的独立 QUERY 门禁为 HTTP `0x07`、UDP Video `0x13`，就绪前只保留实例拥有及依赖事实，不提前宣告业务 Active。

`NETWORK_SERVICE_RECOVERING=0x20` 是业务回执中的只读事实，覆盖自动退休、冷却、重新就绪等待，无 ABI 扩容。正常 ready flags 不变。自动恢复成功后保留历史 `first_fault` 与首次 MDIO 现场；当前状态、结果及就绪位与历史首错分别解释。Supervisor 不跨任务读取 `g_network_status` 来决定业务状态。

- 显式 STOP 撤销运行意图、取消自动恢复；已有真实在途身份保留至终结，不清 Pending 制造成功。
- RESTART 先完整退休旧资源，再使用独立配置快照建立新实例。
- NetworkService 原有整体退休上限130秒、冷却500ms、重建就绪30秒不变；Supervisor 给出162秒恢复观察预算。
- 正常 Link Down 且硬件仍 ACTIVE 时保留会话并等待链路；非 recovering 的 QUIESCING/FAULT/READY 触发真实 STOP 回退。
- 通用 `AppV3Supervisor_Recover(NETWORK)` 明确等同 `StopNetwork()`，不暗中执行 Restart。
- Camera 依赖提交失败、超时及迟到终结均沿同一回退计划；迟到成功只能补充实际资源事实，不能复活已经取消的启动。

## 资源所有权及退休证明

| 资源 | 持有与完成条件 |
|---|---|
| Camera 原始 FIFO Lease | CameraService 为唯一底层归还者；Network 经 OFFER 取得只读视图后复制，再完成 FRAME_RETURN / RETURN_ACK / RETURN_ACK_CONSUMED 身份闭环 |
| 网络 JPEG 副本 | `network_frames.c:s_jpeg` 唯一61440B；NetworkTask 管理 ready、pinned、token；HTTP与UDP严格互斥，不并发借用 |
| TCP 应用发送环 | `eth_tcp_send()` 成功表示同步复制进应用环。JPEG数据全部复制后即可释放私有视图；TCP帧完成统计仍等待累计ACK覆盖帧尾，ACK与私有视图回收不是同一事件 |
| UDP PBUF | 独立TX PCB；`pbuf_take()` 同步复制当前数据报，发送后释放本地PBUF引用；不把原JPEG指针交给lwIP长期保存 |
| Ethernet DMA | Netif整理PBUF后，MAC同步复制进独立DMA TX Buffer；原PBUF及JPEG不作为DMA目标 |
| STOP | 先关闭新帧/新分片，推进私有视图和Camera事务归还，再退UDP PCB、HTTP/TCP端点及TIME_WAIT，最后清DHCP/ARP/netif与MAC/DMA；失败保留未证明退休资源 |

保留512KiB Camera JPEG FIFO、唯一 AXI JPEG副本、8字节 SDRAM 分段复制、DSB、完整JPEG CRC32及旧令牌/代次检查。UDP Video 使用当前自定义28B头、完整JPEG分片，不是RTP/JPEG；每包最多1392B、每5ms窗口最多两次尝试、单私有视图250ms借用预算，成功提交不代表PC收到。

## 正式 Keil 双 Target 审核

基于 XML 的 Target/Group/File 有效配置逐级解析；不是仅检查界面文件名。

| 项目 | 正式 CM7 | 正式 CM4 |
|---|---|---|
| Target | `h7_mac_CM7` | `h7_mac_CM4` |
| 有效C/汇编单元 | 135 | 50 |
| 网络相关编译单元 | 43 | 0 |
| 网络分组 | 驱动5、移植9、Service4、lwIP23；另Network应用2 | 网络分组及Network应用文件明确排除 |
| 编译宏 | 保留原CORE/芯片/HAL设置，含 `APP_VIDEO_MJPEG_MODE=1,ETH_NETWORK_SERVICE` | CORE_CM4及原HAL/芯片宏；无ETH_NETWORK_SERVICE |
| Scatter | `h7_mac_CM7_custom.sct` | 原 `h7_mac_CM4_custom.sct` |
| Tests/acceptance源 | 0 | 0 |
| 重复有效编译单元 | 0 | 0 |

CM7无测试文件级宏替换；唯一文件覆盖为排除CM4启动汇编。CM4同时按组和文件排除新增网络单元，不因共用工程的Include Path就编入网络代码。JPEG/Raw软件矩阵仍须各自正式构建；仅修改 `APP_VIDEO_MJPEG_MODE=0` 的Raw验证输入不能冒充JPEG结果。Raw产品Supervisor在纯配置入口拒绝网络视频，不强改Camera格式。

RTE用户配置不在本次架构整改范围；最终前后哈希和原工作区保护证据以主报告为准。CM4 HAL后的500ms延时、OLED/IPC源均保留，公共任务身份仅在枚举尾部增加NETWORK，旧任务与消息通道编号不变。此静态结论不代替CM4构建及IPC ABI回归。

## 默认未 START 的实际影响

默认未请求网络业务不等于编译关闭Ethernet。正式CM7定义 `ETH_NETWORK_SERVICE`，下列变化在任何显式 START 之前已经存在，必须作为产品集成影响交付。

| 影响 | 源码事实与边界 |
|---|---|
| 任务与启动屏障 | 新建NetworkTask，2048个StackType_t静态栈（ARM32为8192B），优先级2；原Camera3、USB4、Storage1不变；Network Init发布软件Record/Mailbox，不初始化MAC |
| 静态队列 | 业务槽9→12，信号槽3→4，增加网络双向帧通道和服务邮箱；不使用动态队列绕过预算 |
| MPU | main启动配置Region4/5/6；Region2仍为原8MiB SDRAM，Region3仍由SDMMC Initcall配置 |
| DCache | Framework完成SDMMC窗口准备后执行DSB、EnableDCache、DSB/ISB；即使从未START网络也会开启，不可声称对旧CPU访存毫无变化 |
| Scatter | 预留AXI DMA/lwIP/JPEG窗口及DTCM首故障64B，静态容量随产品链接存在，不因业务未启动归还给其他模块 |
| 硬件与协议 | 无显式START时不调用Ethernet Board/MAC初始化，不创建netif/DHCP/UDP/TCP/HTTP端点，不申请Camera Lease；网络超时入口在lwIP全局初始化前有门禁 |

源码未发现新增网络 Initcall 或 Device Export；初始化只通过固定Service Registry发生。`eth_mac_get_statistics()` 在未START阶段仅复制静态统计和短临界区快照，不开启时钟或IRQ。

### 内存与缓存边界

| 区域 | 覆盖范围/属性 | 原系统关系 |
|---|---|---|
| Region1 / IPC | `0x38000000–0x38000FFF`，共享、不可缓存、XN | 原区域保留 |
| Region2 / SDRAM | `0xD0000000–0xD07FFFFF`，共享、不可缓存、XN | Camera FIFO/Raw池所在原8MiB窗口；未扩大 |
| Region3 / SDMMC | `0x24000000–0x24007FFF`，共享、不可缓存、XN | 原32KiB专用IDMA缓冲；HAL DMA实际只使用该缓冲，其他调用者buffer由CPU复制 |
| Region4 / Ethernet DMA | `0x24078000–0x2407FFFF`，共享、不可缓存、XN | 新增专用DMA窗口，无其他链接输出段重叠 |
| Region5 / lwIP CPU | `0x24010000–0x2401FFFF`，TEX1/C1/B1、不共享、XN | 仅CPU协议对象，MEM/PBUF池不直接交给MAC DMA |
| Region6 / JPEG CPU | MPU覆盖`0x24020000–0x2402FFFF`，同Region5；实际缓冲`0x24020000–0x2402EFFF` | 固定61440B副本，余4KiB不宣称可自由复用 |
| DTCM首故障 | `0x2001FFC0–0x2001FFFF`，UNINIT64B | 通用DTCM上限相应收窄至`0x2001FFC0`，不能遗漏静态容量影响 |

USB BSP明确 `dma_enable=DISABLE`，使用CPU/PIO访问USB FIFO；Camera DMA仍落在不可缓存SDRAM窗口；SDMMC IDMA只用其不可缓存AXI私有窗口。因此源码层没有把原外设DMA缓冲迁入新增可缓存JPEG/lwIP区域的路径。全局DCache使能后的正式Camera+USB+Storage+Ethernet并行实板行为仍是 NOT_RUN，不能用布局静态正确代替硬件证明。`eth_memory_valid()` 当前运行时检查专用DMA Region4及高优先级覆盖，不等于已读回并验收所有Region与DCache。

## 逐文件复审记录

同名头文件和实现一起审核；下面列出生产C文件/共享配置，完整清单由 `M1_PRODUCTION_FILE_LIST.md` 提供。

| 文件 | 责任、实际依赖及尚存事项 |
|---|---|
| `Platform/Ethernet/eth_phy.c` | PHY状态解释；未为消除MDIO计数改变时序/阈值。实际超时根因仍NOT_PROVEN |
| `Platform/Ethernet/eth_dma.c` | 描述符和DMA缓冲独占；同步复制和OWN切换，与JPEG/PBUF所有权分开 |
| `Platform/Ethernet/eth_memory.c` | MPU4/5/6与DMA地址校验；默认静态副作用已明确，正式硬件读回未完成 |
| `Platform/Ethernet/eth_mac.c` | MAC/MDIO、IRQ、首故障现场；无ISR阻塞日志，历史MDIO风险未关闭 |
| `Platform/Ethernet/eth_board_stm32h747.c` | Board GPIO/时钟/PHY reset仅由MAC初始化到达；未注册自动Initcall |
| `Platform/Ethernet/eth_netif.c` | lwIP与MAC之间同步复制，PBUF不成为DMA长期借用 |
| `Platform/Ethernet/eth_network.c` | netif、DHCP/static、链路及最终退出；正常poll与drain分开 |
| `Platform/Ethernet/eth_udp.c` | Echo单PCB，HTTP/视频不走Echo分支 |
| `Platform/Ethernet/eth_udp_tx.c` | 独立TX PCB、ARP门禁、PBUF副本与退休；ARP等待不重复排队真实JPEG |
| `Platform/Ethernet/eth_tcp.c` | 应用环、Raw TCP PCB及TIME_WAIT；发送成功与ACK/退休分开 |
| `Platform/Ethernet/eth_transport.c` | 地址变化时退出旧端点，STOP禁止重连；全部TCP退休后解除绑定 |
| `Platform/Ethernet/eth_lwip_time.c` | 唯一轮询上下文的时间适配，不创建新任务 |
| `Platform/Ethernet/eth_lwip_assert.c` | 执行者错误保持明确断言策略，不切换拥有者掩盖错误 |
| `Platform/Ethernet/eth_execution.c` | 启动后只绑定一次合法拥有者；独立测试单循环兼容路径不用于正式编译绕过 |
| `CM7/Service/Ethernet/eth_http.c` | HTTP解析、连接和Source会话；无Camera硬件接口依赖 |
| `CM7/Service/Ethernet/eth_mjpeg.c` | 私有视图复制完即释放；帧统计独立等待TCP ACK |
| `CM7/Service/Ethernet/eth_jpeg_copy.c` | 完整JPEG跨FIFO段复制、边界与CRC；8B/DSB策略保留 |
| `CM7/Service/Ethernet/eth_udp_video.c` | 自定义UDP分片与发送预算；单副本，无双缓冲，无RTP实现 |
| `CM7/ApplicationV3/Services/Network/network_service.c` | 唯一执行者、配置快照、模式绑定和真实退休；新增纯Validator/CONTROL双门禁/RECOVERING业务位 |
| `CM7/ApplicationV3/Services/Network/network_frames.c` | Camera消息租约、私有JPEG与token；原FIFO算法不变，跨任务不直接归还底层帧 |
| `CM7/ApplicationV3/Services/Camera/camera_service.c` | 新Ethernet消费者沿现有OFFER/RETURN协议；原USB/Storage身份及归还契约保留，公平性须继续回归 |
| `CM7/ApplicationV3/Tasks/service_tasks.c` | 正式Supervisor统一入口；三项可达P1已整改，完整迟到/背压/联合回归由测试报告给出 |
| `CM7/ApplicationV3/Tasks/supervisor.h` | Desired/Pending/Active、拥有/就绪及恢复事实显式分离，值类型快照 |
| `CM7/ApplicationV3/Core/app_services.c` | 固定Network任务/Record/BOOT登记；增加静态资源但不自动START业务 |
| `CM7/ApplicationV3/Core/app_messages.c/.h` | 追加Network双向通道，旧通道编号不变；沿用租约代次/请求身份校验 |
| `CM7/ApplicationV3/Runtime/queue_pool.c` | 固定静态容量扩展，旧代次/引用/背压规则不变 |
| `CM7/ApplicationV3/Runtime/service_mailbox.c/.h` | Network32B专用载荷，其他Service原命令尺寸不扩大；真实身份、结果预留和终结背压保留 |
| `Common/Inc/runtime_event.h` | 只在尾部增加NETWORK；旧任务编号及IPC线协议未重定义，仍需CM4/IPC回归 |
| `CM7/Core/Src/main.c` | 提前配置网络MPU，Framework后启DCache；默认静态副作用与并行硬件门禁必须保留 |
| `MDK-ARM/h7_mac.uvprojx` | 按Target/Group/File审核；CM4排除、无测试源、无重复有效单元；正式构建结果待主报告 |
| `MDK-ARM/h7_mac_CM7_custom.sct` | 地址不重叠且JPEG唯一归属；最终实际占用/ROM/RAM增量待MAP报告 |
| `ThirdParty/lwip/` | 官方库保留来源与许可；仅23个正式C单元，未做项目风格重写 |

## 复审发现及处理

| ID | 级别 | 源码位置 | 实际影响 | 整改与当前状态 |
|---|---|---|---|---|
| M1-ARCH-01 | P1 | `service_tasks.c:Supervisor_Result()` QUERY分支 | 稳定期非recovering硬件FAULT仅重复QUERY，Camera依赖及业务意图悬置 | 当前HW离开ACTIVE时沿真实STOP回退；SOURCE_FIXED，最终回归见主报告 |
| M1-ARCH-02 | P1 | `service_tasks.c:AppV3Supervisor_Poll()` 依赖提交/超时路径 | Camera START失败或迟到ACK可让网络永久BUSY或保留不再需要的Camera | 网络协调目标下统一锁回退意图，保留在途身份，真实终结只更新资源事实；SOURCE_FIXED |
| M1-ARCH-03 | P1 | `service_tasks.c:Supervisor_Result()/Supervisor_DeadlineExpired()` | Control先Drain后Poll，迟到ready/START结果可抢在期限判定前变成成功 | Result与Poll共用截止检查，先判期限后消费成功事实；SOURCE_FIXED |
| M1-ARCH-04 | P2 | `service_tasks.c:AppV3Supervisor_Recover()` | Network通用Recover执行STOP后仍保留运行意图，快照自相矛盾 | 显式映射StopNetwork并撤销运行/自动恢复意图；SOURCE_FIXED |
| M1-ARCH-05 | P2 | `service_tasks.c:Supervisor_NetworkConfigValid()` | 30秒fallback与30秒ready门禁相等，不能承诺有效fallback成功 | Supervisor仅接纳STATIC/DHCP，其余NOT_SUPPORTED；底层legacy模式2保留；SOURCE_FIXED |
| M1-ARCH-06 | P1风险保留 | `eth_mac.c` MDIO首故障及历史硬件证据 | 实板新增66次超时的触发原因仍NOT_PROVEN | 未修改时序/分频/阈值消除计数；保留后续根因和产品硬件验收门禁 |
| M1-ARCH-07 | P1硬件门禁 | `main.c:main()/MPU_Config()`、`eth_memory.c` | 全局DCache和MPU静态变化即使未START也影响CPU访存环境 | 软件已明确地址/所有权边界；正式MPU/DCache读回及并行实板NOT_RUN，禁止宣称零副作用或硬件PASS |

源码整改不代表历史硬件风险关闭。25.673FPS只为真实100帧短测；H2最终STOP证据核对、H3/H4/H5与正式产品本轮联合实板仍按风险登记保留，不因M1代码集成变为PASS。

## 本次复审配置快照

下列为写入本报告时的输入摘要；最终提交及全文件SHA以 `M1_SHA256SUMS` 为准，后续若有源码变化必须重新核对。

| 文件 | SHA-256 |
|---|---|
| `MDK-ARM/h7_mac.uvprojx` | `436e70e8ab2fd3ee6c4f580627b81596ee60680a71a3558c563479db339ff3f0` |
| `MDK-ARM/h7_mac_CM7_custom.sct` | `acafa7edb1fb1246d48606272265d57a19860a95e11031e4ca6d056472bb680b` |
| `CM7/Core/Src/main.c` | `1d2ec8e6e5c3ee204f3c571e0e05f8983d4472af936965273d6ae41d5d2e8b24` |
| `Platform/Ethernet/eth_memory.c` | `902a75dc700a91bbd9fa89ba09e51c8fadd50eeaf8222d5fa4b1b2b7c6f90dff` |
| `CM7/ApplicationV3/Tasks/service_tasks.c` | `57421915e628b63ef6ddb135a233af118f1163580c1fd0010c36a0c9dc799cb3` |
| `CM7/ApplicationV3/Services/Network/network_service.c` | `3145f823f23b691cfdf4823d657e43912fb9e255e9eeb9faf1cff5de502afb43` |
