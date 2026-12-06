# M0 集成回归计划

日期：2026-12-05。计划状态：`M0_READY_FOR_REVIEW`。本轮仅审计和编制计划；下列构建、软件回归及硬件项目均未在本轮执行，执行状态统一为 **NOT_RUN**。不得把历史候选的 PASS 作为未来集成树的 PASS。

源码目标：从 main `851c1115fe097f7fd2e0bdcaa5f7b3f8c03feb71` 中保留既有业务，以生产候选 `78278968afafe881f8bda2584c490206ef9a191a` 为按文件选择的输入。审计证据冻结 `85353f47c2ded5f393ef2f3c9b7eeb5128d6b6eb`。回归工具的存在只说明可用入口，不代表已经运行。

## 执行前提与证据规则

1. M0 独立审核通过后，才进入 M1。生产架构/行为整改与纯注释/格式整改分开提交；禁止直接 merge 原 Ethernet 支线。
2. 所有执行在新的、干净的集成候选 Worktree，固定完整 Git SHA、文件 SHA-256、Keil Target/Group/File 宏与 include/Scatter。不得依赖用户工作区未提交的 RTE、项目配置或本机临时 Hook。
3. 每次使用未存在的新输出目录；记录命令、原始 stdout/stderr、原生退出码、源文件和工具哈希、结果 JSON、MAP、AXF/HEX 哈希。旧日志、失败记录及 output 不删除、不原位覆盖。
4. 一些历史脚本会写回 `Tests/**/results.json` 或固定 `output/`；必须在隔离副本执行，运行前后核对输入哈希并把新输出归档到本轮目录。主工作区和历史证据保持原样。
5. 环境固定 ARMCC5.06u7 build960、uVision、Python、Unicorn、pyelftools、Pillow、VS 编译器等具体版本及依赖 SHA。依赖安装缺失标 BLOCKED，不放宽断言。
6. FAIL、BLOCKED、NOT_RUN、NOT_VERIFIED 单列；运行器退出 0 不足以覆盖丢失用例、断言减少、缺日志、未生成 MAP、编译被取消等情况。

## 构建矩阵

| ID | 目标 / 实际入口 | 必须保存和核验 | M0 执行 |
| --- | --- | --- | --- |
| B01 | 正式 `MDK-ARM/h7_mac.uvprojx` / `h7_mac_CM7`，`APP_VIDEO_MJPEG_MODE=1` | ARMCC5 全量 Rebuild，0 Error / 0 Warning，所有生产模块链接闭包，AXF/HEX/MAP、ROM/RAM、入口/IRQ/任务和默认网络策略 | NOT_RUN |
| B02 | 同一正式 CM7 Raw 配置，`APP_VIDEO_MJPEG_MODE=0` | 配置除视频模式外逐项对照，Raw Camera/UVC 不受 JPEG 网络依赖破坏；0 Error / 0 Warning | NOT_RUN |
| B03 | 正式 `h7_mac_CM4` | 0 Error / 0 Warning；保留 HAL 初始化后 500 ms 延时和原注释、OLED/UI/IPC 输入及布局，不因 CM7 更改误加入网络依赖 | NOT_RUN |
| B04 | `Tests/Ethernet/build_firmware.py --e35` | 独立 E3.5，不代替产品构建 | NOT_RUN |
| B05 | `build_firmware.py --e4` | 静态 IPv4 | NOT_RUN |
| B06 | `build_firmware.py --e42` | DHCP | NOT_RUN |
| B07 | `build_firmware.py --e5` | TCP/UDP | NOT_RUN |
| B08 | `build_firmware.py --e6` | HTTP/MJPEG Fixture | NOT_RUN |
| B09 | `build_firmware.py --e7` | E7 原板独立 Camera | NOT_RUN |
| B10 | `build_firmware.py --e7-v1` | V1 独立测试 BSP 保持 Tests 内 | NOT_RUN |
| B11 | `build_firmware.py --e7-v1-axi` | AXI 对照配置保持实验隔离 | NOT_RUN |
| B12 | `build_firmware.py --e7-v1-qvga` | QVGA 独立配置 | NOT_RUN |

九个独立目标均要求完整构建 0 Error / 0 Warning，并逐项关联集成候选 SHA；不能用其中一个通过替代其余或正式目标。正式构建必须在最终生产工程上完成，不能以验收控制器工程替代。

现有 `Tests/Ethernet/run_production_matrix.py` 已列三种正式配置、九个独立配置和主机矩阵。但其 `--section build` 还额外执行 `build_production.py` 的生产网络和 hardware_acceptance 两个专用 profile；`--formal-only` 仍包含这两者。它会生成临时 Keil 项目并写 RTE，且 host 部分会临时改历史报告。因此不能不审计便将运行器汇总当作正式产品合格证明。后续需保留各配置日志、保护隔离树 RTE，并单独审查需要执行的 profile；本轮不修改脚本。

## 网络与 ApplicationV3 软件矩阵

以下命令从允许的测试文件已纳入后的集成候选根目录执行；`<new-output>` 代表从未存在的新目录，并非现成 PASS。

| ID | 实际工具 / 参数 | 覆盖与门槛 | M0 执行 |
| --- | --- | --- | --- |
| S01 | `python -B Tests/Ethernet/run_e4_host.py` | E4.1 静态 IPv4、Netif、原断言 | NOT_RUN |
| S02 | 同脚本 `--dhcp` | E4.2 DHCP、短租约/状态机；实际 ACK/T1/T2 属硬件/抓包门槛，软件通过不能替代 | NOT_RUN |
| S03 | `python -B Tests/Ethernet/run_e5_host.py` | E5 TCP Server/Client、UDP 和生命周期 | NOT_RUN |
| S04 | `python -B Tests/Ethernet/run_e6_host.py` | E6 HTTP 路由、请求解析、TCP 背压、Fixture；原回归兼容 160×120 | NOT_RUN |
| S05 | 同脚本 `--dynamic` | E7 动态 JPEG Provider；保持与产品 FrameSource 的界限 | NOT_RUN |
| S06 | 同脚本 `--dynamic --qvga` | E7 QVGA；不修改历史测试判定 | NOT_RUN |
| S07 | VS Developer 环境 `Tests/Ethernet/run_host.cmd` | 实际 PHY/DMA/MAC 代码、初始化故障、`mdio_timeout`、首故障跨外设 reset、MDC 12 边界等；新增诊断不得通过禁用错误检测实现 | NOT_RUN |
| S08 | `python -B Tests/ApplicationV3/run_tests.py <new-output> --production` | 真实 Mailbox、FreeRTOS Queue、服务、NetworkFrames、网络协议实现；候选当前 O0/O2 合计 258 个场景。核对逐用例集合/断言，N1–N5/U1 历史失败保留 | NOT_RUN |
| S09 | `python -B Tests/ApplicationV3/NetworkCameraAdvance/run_tests.py <new-output>` | Camera FIFO、网络分段复制和持续采集配合，不能以受控调度证明总线实板时序 | NOT_RUN |
| S10 | `python -B Tests/Ethernet/RtpJpegAudit/test_protocol.py` | U0 原 21 项离线协议检查 | NOT_RUN |
| S11 | `python -B Tests/Ethernet/RtpJpegAudit/R1/run_r1.py` | R1 26 项 / 570 次断言固定门槛；配置值复制、容量、ARP、模式和资源模型 | NOT_RUN |
| S12 | `python -B Tests/Ethernet/RtpJpegAudit/R1_1/run_r11.py --tshark <tshark-path>` | R1.1 冻结 11 项 / 102 次计数断言、逐用例指纹与原测试字节；原 H4 Profile1 回放保留 | NOT_RUN |
| S13 | `python -B Tests/Ethernet/UdpVideo/Performance25/run_tests.py <new-output>` | O0/O2 20 个场景 301–310；2 次/5 ms 预算、46 包/61440 B、250 ms Lease、READY 拒绝、队列背压、负 OFFER 冷却、回绕/错误/STOP；原断言不减少 | NOT_RUN |
| S14 | `python -B Tests/Ethernet/UdpVideo/test_udp_video_receiver.py` | PC 重组乱序/重复/超时/CRC/冲突/非法包和容量边界，不以 PC 接收到 UDP 等同可靠交付 | NOT_RUN |
| S15 | `python -B Tests/Ethernet/test_e6_peer.py` 及原 peer/lease 工具测试 | JPEG 160×120/320×240 正负路径、CRC/长度/SOF 异常；E5/E4.2 peer 与 lease 测试保持原断言 | NOT_RUN |
| S16 | 仅测试隔离层：证据分支 `85353f4` 的 `Tests/Ethernet/UdpVideo/Acceptance/run_tests.py <new-output>`、`test_tools.py` 与 `BusyFix/test_build_busy_fix.py` | BUSY 修复历史 74/74、8242 断言及构建工具 fail-closed 作为来源基线；该控制器不可进入产品目标。生产候选 `7827896` 本身不包含之后的 BUSY 修复，必须显式选入测试文件并保留来源 | NOT_RUN |

U0/R1/R1.1 的 RFC RTP/JPEG 离线模型是历史设计证据；当前 `eth_udp_video.h:12–15` 使用 28 B 自定义视频头、1392 B 数据报，不能把这些模型 PASS 当作当前 UDP Video 的 RFC 2435 合规证明。

`S08` 的真实生产实现回归优先于 Python 模型。候选 `Tests/ApplicationV3/startup_test.c:4778–4787` 的 159–171 为实际 UDP 分片、Link/IP 变化、RESTART、PBUF/TX Busy、Lease、恢复和浸泡等入口；136–140 包含 HTTP FrameSource 生命周期与联合停止；126 包含真实 Mailbox 背压。必须保存这些场景的逐项结果，不只保存总数。

还应逐条覆盖：非法 RESTART 不停止旧服务；STOP 取消恢复；Active/Pending/Recovery 配置不互相覆盖；旧 Epoch/Token/迟到 OFFER/RETURN_ACK_CONSUMED；应用环、TCP PCB/SEG/PBUF/UDP PCB 退休；DHCP+UDP Video 两槽 PCB 上限；HTTP、UDP Video、Echo 互斥；TCP 5003/5004 启用矩阵。缺用例时应在后续授权阶段补充真实生产路径测试，本轮不新增或弱化断言。

## 主线 Camera、USB、Storage、OLED、IPC 矩阵

| ID | 已存在工具 / 检查 | 覆盖与边界 | M0 执行 |
| --- | --- | --- | --- |
| C01 | `Tests/ApplicationV3/MediaLease/run_tests.py <new-output>`；`FrameDispatcher/run_tests.py <new-output>` | 多消费者 Token、Frame Lease、取消、终结 ACK 和恰好一次归还 | NOT_RUN |
| C02 | `Tests/ApplicationV3/UvcReader/run_tests.py <new-output>` | 实际 UVC 消费者退出、帧归还；网络不能改变 USB 契约 | NOT_RUN |
| C03 | `Tests/ApplicationV3/StorageFs/run_tests.py <new-output>` | V3 Storage/FatFS 服务行为；脚本使用 BSP/块层夹具，不能证明真实 SDMMC DMA/卡片时序 | NOT_RUN |
| C04 | `Tests/CameraI2cV1/run_tests.py <new-output> --optimization O0` / `O2`；`Tests/CameraStreamState/run_tests.py`；`Tests/Ov5640Lifecycle/run_tests.py` | 已有 Camera 初始化、连续采集/停止及所有者契约；历史基于旧应用的场景需标注基线兼容性 | NOT_RUN |
| C05 | `Tests/UvcPayload/run_tests.py`；`Tests/UvcLifecycle/run_tests.py`；`Tests/UvcEp1Lifecycle/run_tests.py`；`Tests/UvcStreaming/run_tests.py` | USB payload、生命周期、端点与连续流 | NOT_RUN |
| C06 | `Tests/UvcProbeCommit/run_tests.py`、`run_cancellation_tests.py`；`Tests/UsbUvcDescriptors/run_tests.py`、`run_string_tests.py` | Probe/Commit 取消与描述符 ABI；不能擅自修改 USB 原断言 | NOT_RUN |
| C07 | `Tests/OledMonitor/run_tests.py`、`Tests/OledAsyncAcceptance/run_tests.py`、`Tests/OledAppModuleAcceptance/run_tests.py` | OLED UI、异步通信、显示功能及 main 资源 | NOT_RUN |
| C08 | `Tests/IpcV2/run_tests.py`；`Tests/IpcRuntime/run_tests.py`、`run_task_tests.py` | CM7/CM4 O0/O2，IPC shared section 地址、消息布局、通知、双核角色和任务交互 | NOT_RUN |
| C09 | `Tests/IpcStatus/run_tests.py`、`run_kernel_tests.py` | 单列历史 `app_status.h` 缺失 FAIL；在 main 与集成树保留原日志和一致原因，不改预期制造 PASS | NOT_RUN |
| C10 | `Tests/SdramRange/run_tests.py`；`Tests/MjpegSdramFifo/static_audit.py`；相关 Camera/FIFO 软件回归 | 保留 FIFO 与 DMA 所有权算法、8 字节分段复制/DSB、跨 FIFO 尾部复制与容量边界 | NOT_RUN |
| C11 | SDMMC / FAT / Storage 差异、编译输入及后续硬件专项 | 未发现本候选中独立、完整验证 SDMMC 实物 DMA 时序的通用主机 runner。核对 `CM7/Platform/sd_block.c`、BSP、diskio/FatFS 输入和 IRQ；真实卡片读写/恢复/并行必须另行批准实板，不以 C03 或旧 StorageModuleB3 历史回放代替 | NOT_RUN |

`Tests/StorageModuleB3/run_regression.py` 固定旧应用基线 `d725a698...`，只叠加旧三份 Application 文件，不能直接证明 ApplicationV3 集成树正确；`Tests/OledMonitor/run_regressions.py` 也包含会回写历史结果的旧脚本。两者可保留历史对照，但必须声明运行输入和覆盖边界，不作为最终集成树的唯一回归。

## 静态配置、内存与等价性门禁

- Keil：Target/Group/File 三层 effective define、include、源文件排除、重复编译、文件级宏替换、HAL 初始化、Initcall/Device Registry、Task 唯一性；正式目标无 `Tests/**` main、Mock、JPEG Fixtures、验收 ControlTask 和测试 BSP。
- 内存：逐区核对 main 与最终产品 MAP 的起点、长度、UNINIT/ZI、对齐及区域重叠，特别是 SDMMC `0x24000000`、lwIP CPU `0x24010000`、JPEG `0x24020000/0xF000`、Ethernet DMA `0x24078000`、SDRAM/FIFO、MDIO 首故障区和双核 IPC `0x38000000`。这里的候选地址不是新产品 MAP 证明。
- MPU/DCache：Region 2/3/4/5/6、优先级覆盖、缓存属性、DCache 保持开启；新的保留区/静态资源即使不启动网络也影响可用内存，须计入预算。正式寄存器读回和 DMA 不再访问的实物证明仍 NOT_RUN。
- 任务：保留既有优先级/栈及 CM4 500 ms 延时；核对 NetworkTask 静态栈、TCB、队列、事件容量和 BOOT 注册。检查真实高水位、最大调用链和 ISR 栈，不能把链接器间接调用 Unknown 当作完整栈证明。
- 纯格式/注释提交：对前后全部受影响 C/H 做有效 Token 和预处理指令比较；构建配置完全相同，对 AXF/HEX Flash 有效代码及数据逐段比较。差异逐一解释，不能仅凭源码 Token 一致宣称二进制一致。
- 默认网络策略：用真实生产 Supervisor 配置验证默认禁用/按要求启用的行为、初始化次序与资源，验收 ControlTask 不参与正式控制。

## 后续硬件门禁（M0 一律 NOT_RUN）

用户另行批准后，从最终集成 SHA 的正式 AXF/HEX/MAP 开始：Flash Verify、MPU/DCache 原始读回、PHY/Link、静态 IP/DHCP 的实际 ACK/T1/T2、TCP/UDP、HTTP/MJPEG/UDP Video、同帧 CRC、100 轮生命周期、Link/IP/错误恢复、30 分钟 UDP、Camera+UVC+SD+Ethernet 并行、资源峰值和任务栈高水位。优先保留原 H0–H2 和新增 MDIO 超时现场；不重置故障以制造 PASS。

最终软件回归完成后，只能进入 `READY_FOR_USER_CODE_REVIEW`；用户亲自确认架构、风格、注释均通过并单独授权合并前，禁止合并 main。M0 完成则停在 `M0_READY_FOR_REVIEW`，不提前执行上述计划。

## 正式工程既有构建 Hook

Keil XML 静态核对显示 CM4 的 AfterMake RunUserProg2=1、UserProg2Name为空，main与候选一致；CM7该项为0。M0未执行Hook，不预判是否报错。未来正式构建须保留原生退出码、Hook输出和完整日志，若需修正作为单独配置变更审核；不要为了避错直接覆盖工程或附带改变CM4初始化和500ms延时。
