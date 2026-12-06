# M0 逐文件架构复核

基线与候选同 `M0_ARCHITECTURE_AUDIT.md`。下表覆盖 main→生产候选在 CM7/Common/Platform 的全部新增/变化 C/H 文件（第三方 lwIP 由总分类单独管理）。行号指候选；`1` 表示文件模块边界入口，不代表该文件只有一行变化。`PASS_SCOPE_ONLY` 仅表示目录/依赖职责检查未发现当前禁用架构方向，不是功能、硬件、完整代码质量或合并PASS。`REVIEW_REQUIRED` 为当前M0明确待集成决定/验证项。整改均未执行。

| 文件 | 定位 | 审核结果 | 实际职责、影响与整改/验证要求 | 已执行整改 |
|---|---|---|---|---|
| `CM7/ApplicationV3/Core/app_messages.c` | 58–168 | REVIEW_REQUIRED | Network 双向通道的拥有者/消息校验与唤醒；公共消息路由回归，见 M0-ARCH-02。 | 本轮不修改；后续按 allowlist 独立验证 |
| `CM7/ApplicationV3/Core/app_messages.h` | 18–25 | REVIEW_REQUIRED | 追加帧通道，旧编号保持；验证边界常量和队列配额。 | 本轮不修改；后续按 allowlist 独立验证 |
| `CM7/ApplicationV3/Core/app_services.c` | 27–35,84–108 | REVIEW_REQUIRED | 正式注册常驻 NetworkTask，8 KiB 栈与启动屏障变化；M0-ARCH-02。 | 本轮不修改；后续按 allowlist 独立验证 |
| `CM7/ApplicationV3/Runtime/queue_pool.c` | 7–13 | REVIEW_REQUIRED | 静态池 12→16，正式关闭传输仍占配额；M0-ARCH-02。 | 本轮不修改；后续按 allowlist 独立验证 |
| `CM7/ApplicationV3/Runtime/service_mailbox.c` | 91–147,194–231 | REVIEW_REQUIRED | 按值 Network 载荷与身份/终结预留共用路径；其他服务全回归。 | 本轮不修改；后续按 allowlist 独立验证 |
| `CM7/ApplicationV3/Runtime/service_mailbox.h` | 8,28–37,68–94 | REVIEW_REQUIRED | Network 独占32B命令，旧普通命令不扩容；编译期/运行期ABI验证。 | 本轮不修改；后续按 allowlist 独立验证 |
| `CM7/ApplicationV3/Services/Camera/camera_service.c` | 218–305,332–335 | REVIEW_REQUIRED | 追加消费者；共享分发轮换与网络同轮JPEG快速交接；M0-ARCH-03。 | 本轮不修改；后续按 allowlist 独立验证 |
| `CM7/ApplicationV3/Services/Network/network_frames.c` | 23–26,75–155,205–338 | REVIEW_REQUIRED | 单私有缓冲/Token和Camera原事务分离；两种视频互斥与所有异常退休回归。 | 本轮不修改；后续按 allowlist 独立验证 |
| `CM7/ApplicationV3/Services/Network/network_frames.h` | 10–57 | REVIEW_REQUIRED | 公共统一帧视图和Pause/Resume/Stop契约；不允许消费者直接归还Capture Lease。 | 本轮不修改；后续按 allowlist 独立验证 |
| `CM7/ApplicationV3/Services/Network/network_service.c` | 248–321,351–487,695–775 | REVIEW_REQUIRED | 唯一拥有者/三模式/配置快照/完整STOP；生产控制与MDIO未关闭。 | 本轮不修改；后续按 allowlist 独立验证 |
| `CM7/ApplicationV3/Services/Network/network_service.h` | 54–116 | REVIEW_REQUIRED | 公开API具类型配置；产品Supervisor尚未接typed入口，见 M0-ARCH-01。 | 本轮不修改；后续按 allowlist 独立验证 |
| `CM7/ApplicationV3/Tasks/service_tasks.c` | 109–168,441–463,517–524 | REVIEW_REQUIRED | Supervisor仅legacy DHCP HTTP；BOOT默认0不取消NetworkTask；M0-ARCH-01/02。 | 本轮不修改；后续按 allowlist 独立验证 |
| `CM7/ApplicationV3/Tasks/supervisor.h` | 11,35–38 | REVIEW_REQUIRED | 追加Network组件和状态；正式UDP配置生命周期缺口。 | 本轮不修改；后续按 allowlist 独立验证 |
| `CM7/Core/Src/main.c` | 185–195,325–326 | REVIEW_REQUIRED | 常驻MPU和DCache变化，即使未START也可达；M0-ARCH-04。 | 本轮不修改；后续按 allowlist 独立验证 |
| `CM7/Service/Ethernet/eth_http.c` | 1 | PASS_SCOPE_ONLY | Service HTTP请求/连接生命周期，经MJPEG Source取帧，不直接访问相机硬件。 | 本轮不修改；后续按 allowlist 独立验证 |
| `CM7/Service/Ethernet/eth_http.h` | 1 | PASS_SCOPE_ONLY | Service HTTP请求/连接生命周期，经MJPEG Source取帧，不直接访问相机硬件。 | 本轮不修改；后续按 allowlist 独立验证 |
| `CM7/Service/Ethernet/eth_jpeg_copy.c` | 1 | PASS_SCOPE_ONLY | 纯复制/CRC范围校验；Application传入DSB回调，保留8字节分段。 | 本轮不修改；后续按 allowlist 独立验证 |
| `CM7/Service/Ethernet/eth_jpeg_copy.h` | 1 | PASS_SCOPE_ONLY | 纯复制/CRC范围校验；Application传入DSB回调，保留8字节分段。 | 本轮不修改；后续按 allowlist 独立验证 |
| `CM7/Service/Ethernet/eth_mjpeg.c` | 1 | PASS_SCOPE_ONLY | Service MJPEG状态机；异步发送与Source归还区分，回归ACK/背压/STOP。 | 本轮不修改；后续按 allowlist 独立验证 |
| `CM7/Service/Ethernet/eth_mjpeg.h` | 1 | PASS_SCOPE_ONLY | Service MJPEG状态机；异步发送与Source归还区分，回归ACK/背压/STOP。 | 本轮不修改；后续按 allowlist 独立验证 |
| `CM7/Service/Ethernet/eth_udp_video.c` | 189–298 | REVIEW_REQUIRED | 自定义UDP V1，2尝试/5ms/250ms租约；短测FPS不能推成长稳。 | 本轮不修改；后续按 allowlist 独立验证 |
| `CM7/Service/Ethernet/eth_udp_video.h` | 1 | REVIEW_REQUIRED | 公开Source/统计/分片契约；不是RFC2435。 | 本轮不修改；后续按 allowlist 独立验证 |
| `Common/Inc/runtime_event.h` | 15 | REVIEW_REQUIRED | 尾部追加Network身份，COUNT扩容影响公共数组；IPC wire ABI须独立核验。 | 本轮不修改；后续按 allowlist 独立验证 |
| `Platform/Ethernet/arch/bpstruct.h` | 1 | PASS_SCOPE_ONLY | 第三方编译器/结构体打包适配头，局限于lwIP边界；不进行风格重写。 | 本轮不修改；后续按 allowlist 独立验证 |
| `Platform/Ethernet/arch/cc.h` | 1 | PASS_SCOPE_ONLY | 第三方编译器/结构体打包适配头，局限于lwIP边界；不进行风格重写。 | 本轮不修改；后续按 allowlist 独立验证 |
| `Platform/Ethernet/arch/epstruct.h` | 1 | PASS_SCOPE_ONLY | 第三方编译器/结构体打包适配头，局限于lwIP边界；不进行风格重写。 | 本轮不修改；后续按 allowlist 独立验证 |
| `Platform/Ethernet/eth_board.h` | 1 | PASS_SCOPE_ONLY | Platform板级抽象契约，硬件实现不依赖Service/Application。 | 本轮不修改；后续按 allowlist 独立验证 |
| `Platform/Ethernet/eth_board_stm32h747.c` | 1 | PASS_SCOPE_ONLY | Platform板级GPIO/时钟/RMII适配；复用现有时钟，不加重复Initcall。 | 本轮不修改；后续按 allowlist 独立验证 |
| `Platform/Ethernet/eth_dma.c` | 1 | PASS_SCOPE_ONLY | Platform描述符及环所有权；Application/HTTP不得触碰。 | 本轮不修改；后续按 allowlist 独立验证 |
| `Platform/Ethernet/eth_dma.h` | 1 | PASS_SCOPE_ONLY | Platform描述符及环所有权；Application/HTTP不得触碰。 | 本轮不修改；后续按 allowlist 独立验证 |
| `Platform/Ethernet/eth_execution.c` | 1 | PASS_SCOPE_ONLY | Platform执行拥有者门禁；正式宏下未绑定拒绝Raw调用。 | 本轮不修改；后续按 allowlist 独立验证 |
| `Platform/Ethernet/eth_execution.h` | 1 | PASS_SCOPE_ONLY | Platform执行拥有者门禁；正式宏下未绑定拒绝Raw调用。 | 本轮不修改；后续按 allowlist 独立验证 |
| `Platform/Ethernet/eth_lwip_assert.c` | 1 | PASS_SCOPE_ONLY | Platform lwIP断言适配，不在ISR做阻塞日志。 | 本轮不修改；后续按 allowlist 独立验证 |
| `Platform/Ethernet/eth_lwip_time.c` | 1 | PASS_SCOPE_ONLY | Platform lwIP时间适配，原HAL时基仍由唯一拥有者使用。 | 本轮不修改；后续按 allowlist 独立验证 |
| `Platform/Ethernet/eth_mac.c` | 317–319,456,620–631 | REVIEW_REQUIRED | Platform拥有MAC/IRQ/MDIO；未关闭MDIO超时根因不允许调阈值。 | 本轮不修改；后续按 allowlist 独立验证 |
| `Platform/Ethernet/eth_mac.h` | 1 | REVIEW_REQUIRED | 公共硬件状态/首次故障快照；与正式诊断和旧硬件证据分离。 | 本轮不修改；后续按 allowlist 独立验证 |
| `Platform/Ethernet/eth_memory.c` | 14–43,47–94 | REVIEW_REQUIRED | MPU4/5/6；valid只重点核对DMA4，不能替代全区域实板证明。 | 本轮不修改；后续按 allowlist 独立验证 |
| `Platform/Ethernet/eth_memory.h` | 5–13 | REVIEW_REQUIRED | DMA窗口地址与早期调用约束；须与scatter一致。 | 本轮不修改；后续按 allowlist 独立验证 |
| `Platform/Ethernet/eth_netif.c` | 1 | PASS_SCOPE_ONLY | Platform RX/TX与pbuf/驱动转换；不归Application直接调用。 | 本轮不修改；后续按 allowlist 独立验证 |
| `Platform/Ethernet/eth_netif.h` | 1 | PASS_SCOPE_ONLY | Platform RX/TX与pbuf/驱动转换；不归Application直接调用。 | 本轮不修改；后续按 allowlist 独立验证 |
| `Platform/Ethernet/eth_network.c` | 1 | PASS_SCOPE_ONLY | Platform netif/地址/全局lwIP与MAC生命周期；drain不得重新启动MAC。 | 本轮不修改；后续按 allowlist 独立验证 |
| `Platform/Ethernet/eth_network.h` | 1 | PASS_SCOPE_ONLY | Platform netif/地址/全局lwIP与MAC生命周期；drain不得重新启动MAC。 | 本轮不修改；后续按 allowlist 独立验证 |
| `Platform/Ethernet/eth_phy.c` | 1 | PASS_SCOPE_ONLY | Platform PHY寄存器和链路状态；M0不得改PHY时序。 | 本轮不修改；后续按 allowlist 独立验证 |
| `Platform/Ethernet/eth_phy.h` | 1 | PASS_SCOPE_ONLY | Platform PHY寄存器和链路状态；M0不得改PHY时序。 | 本轮不修改；后续按 allowlist 独立验证 |
| `Platform/Ethernet/eth_tcp.c` | 1 | PASS_SCOPE_ONLY | Platform应用发送环、lwIP COPY与连接回收；不是业务视频策略。 | 本轮不修改；后续按 allowlist 独立验证 |
| `Platform/Ethernet/eth_tcp.h` | 1 | PASS_SCOPE_ONLY | Platform应用发送环、lwIP COPY与连接回收；不是业务视频策略。 | 本轮不修改；后续按 allowlist 独立验证 |
| `Platform/Ethernet/eth_transport.c` | 1 | PASS_SCOPE_ONLY | Platform TCP/UDP端点协调；STOP等待PCB退休，不拥有Camera帧。 | 本轮不修改；后续按 allowlist 独立验证 |
| `Platform/Ethernet/eth_transport.h` | 1 | PASS_SCOPE_ONLY | Platform TCP/UDP端点协调；STOP等待PCB退休，不拥有Camera帧。 | 本轮不修改；后续按 allowlist 独立验证 |
| `Platform/Ethernet/eth_types.h` | 1 | PASS_SCOPE_ONLY | Platform硬件公共值类型与统计，不能作为跨核wire ABI未经审核发布。 | 本轮不修改；后续按 allowlist 独立验证 |
| `Platform/Ethernet/eth_udp.c` | 1 | PASS_SCOPE_ONLY | Platform UDP Echo接收/发送PCB；与Video互斥避免占满DHCP+业务双槽。 | 本轮不修改；后续按 allowlist 独立验证 |
| `Platform/Ethernet/eth_udp.h` | 1 | PASS_SCOPE_ONLY | Platform UDP Echo接收/发送PCB；与Video互斥避免占满DHCP+业务双槽。 | 本轮不修改；后续按 allowlist 独立验证 |
| `Platform/Ethernet/eth_udp_tx.c` | 1 | PASS_SCOPE_ONLY | Platform独立UDP TX PCB与ARP门禁；复制PBUF，不借用私有JPEG。 | 本轮不修改；后续按 allowlist 独立验证 |
| `Platform/Ethernet/eth_udp_tx.h` | 1 | PASS_SCOPE_ONLY | Platform独立UDP TX PCB与ARP门禁；复制PBUF，不借用私有JPEG。 | 本轮不修改；后续按 allowlist 独立验证 |
| `Platform/Ethernet/lwipopts.h` | 5–8,19,30–37,57–71 | REVIEW_REQUIRED | NO_SYS=1唯一任务；静态PCB/PBUF预算、Raw断言；不任意扩大池。 | 本轮不修改；后续按 allowlist 独立验证 |

C/H 文件总数：54。正式 Keil/scatter 改动还需按 `M0_ARCHITECTURE_AUDIT.md` 第7节及集成计划逐配置处理，禁止用整文件覆盖解决。

当前阻止直接集成的架构门：M0-ARCH-01正式UDP控制配置，M0-ARCH-02共享运行时和BOOT副作用，M0-ARCH-03多消费者公平性/生命周期回归，M0-ARCH-04常驻MPU/DCache/内存及外围联合验证。四项不因本报告完成而自动关闭。

## 正式配置与不引入项

| 文件 | 候选定位 | 审核结果 | 集成要求 | 本轮整改 |
|---|---|---|---|---|
| `MDK-ARM/h7_mac.uvprojx` | 3578–3580,3625–3627,4920–4927,5375–5575 | REVIEW_REQUIRED | 按Target/Group/File三级核对宏、路径、链接保留符号、137等历史计数不得代替最终产品计数；不复制验收Control替换配置。正式CM7 JPEG/Raw及CM4必须重新完整构建。 | 无 |
| `MDK-ARM/h7_mac_CM7_custom.sct` | 31–69 | REVIEW_REQUIRED | 新增AXI/MDIO区与DTCM缩减是正式常驻影响；使用最终MAP证明唯一归属、容量和无重叠。 | 无 |
| `MDK-ARM/h7_mac_udp_acceptance.uvprojx` | 全文件 | TEST_ONLY | 独立验收项目仅作历史证据/回归入口，禁止替代产品Keil配置。 | 无 |
| `Tests/Ethernet/UdpVideo/Acceptance/acceptance_control_tasks.c` | 验收证据树 | EXCLUDE_FROM_PRODUCT | 测试可调用公开Service API，但产品不得反向include、链接或依赖该Control入口。 | 无 |
| `MDK-ARM/RTE/_h7_mac_CM7/RTE_Components.h` | 用户原工作区 | PROTECTED | 不是候选变更来源；不得覆盖、携入或将其当作未提交构建依赖。 | 无 |

本次仅生成审计文档；未实施任何架构、行为、配置或格式整改。最终 `READY_FOR_USER_CODE_REVIEW` 和用户人工通过发生在后续整改及完整回归之后，不能由M0材料代替。
