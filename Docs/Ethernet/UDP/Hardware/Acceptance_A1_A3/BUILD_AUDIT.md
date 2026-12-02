# A3 独立验收工程构建与配置审计

本次独立验收工程执行 ARMCC5 全量重编，0 Error、0 Warning。该结果对应最终验收源码及原 67307d1 生产输入。原正式产品目标本轮未重新构建，精确 ROM/RAM 增量为 NOT_VERIFIED。实板、下载与动态栈高水位为 NOT_RUN。

## 构建身份

| 项目 | 结果 |
| --- | --- |
| 生产基线 | 67307d1729fdc1643179705f6d746cad047d63bf |
| 目标 | U1C_UDP_Acceptance_CM7 |
| 编译器 | ARMCC V5.06 update 7 build 960 |
| 模式 | UV4 -j0 -r，全新目录、完整 137 个 C/汇编编译输入 |
| 完整运行目录 | D:\32\STM32H7\h7_mac_wk\output\udp_a3_build_final_comment_20261202_200851_644579 |
| 操作系统临时目录 | 本轮运行目录对应的 D 盘 _tmp 路径 |
| Code / RO / RW / ZI，B | 217882 / 6466 / 1668 / 237008 |

完整日志、输入清单、工程字段审计和实际编译响应参数已归档。 [构建日志](Evidence/Build/build.log) · [原生产与验收输入哈希](Evidence/Build/input_manifest.json) · [工程配置审计](Evidence/Build/project_audit.json) · [实际 ARMCC/汇编参数](Evidence/Build/compiler_commands.json)

## Target、Group、File 配置

- 原正式 h7_mac.uvprojx、Scatter 和生产 C/H 的 1496 项哈希在构建前后相符。另有 7 个显式验收交付输入，经复制及实际构建后逐项核对。
- 独立目标保留原 CM7 的所有生产 Group/File 与文件级设置，加入一个验收组的两个 C 文件和一个头文件。原 service_tasks.c 只独立编译一次。
- 只有 service_tasks.__i 含 ControlTask_Create=UdpAcceptance_ProductControlTaskCreate。其他实际 C 编译响应文件包含原 CORE/HAL/include/preinclude、JPEG=1、ETH_NETWORK_SERVICE 和 APP_NETWORK_BOOT=0，均没有该改名宏。
- 原 CMSIS CORE 组件和 package 选择保留，生成工程只将其目标关联映射到独立 CM7 目标。
- 生成工程 Flash4 为空，自动 Flash 更新和 Before/After Make 用户程序均关闭。原正式工程和 program_cm4.ini 沿用冻结字节。
- 批处理归档提取实际编译/链接调用，保留 ARMCC5 专用选项，剔除机器 PATH 等无关环境，原始批处理 SHA 与全部响应文件内容保存在 compiler_commands.json。

目标、组、文件及 RTE 的非允许项执行原始 XML 语义精确比较，不能以只读 Target 配置代替 File/Group 审计。 [生成工程原始副本](Evidence/Build/generated_h7_mac_udp_acceptance.uvprojx)

## Control 唯一性和静态栈

| 符号 | 定义数 | 地址 | 尺寸 B |
| --- | ---: | --- | ---: |
| ControlTask_Create | 1 | 0x800880d | 10 |
| AppV3_CreateThread | 1 | 0x80028f9 | 128 |
| AppV3_ServiceRun | 1 | 0x8002dcd | 216 |
| NetworkService_RequestConfig | 1 | 0x8016e3d | 60 |

MAP 确认 App_TasksCreate 调用验收 ControlTask_Create，该创建入口继续调用原 AppV3_CreateThread。原 UdpAcceptance_ProductControlTaskCreate 已移除。Control 使用原 RUNTIME_TARGET_CONTROL 身份、优先级 2、原 s_task_controls 中的 TCB 和同规格 768 个字的活动栈。

必须保留一项实测修正。原 service_tasks.o 的合并 .bss/.constdata 使旧 s_control_stack 的 3072 B 及旧静态 ControlRun 仍被链接保留。旧栈与所有活动任务栈不重叠，旧创建函数已移除，实际登记入口仍只有一个。此前“旧栈会剔除”的设计假设被 MAP 证伪，不能据此减少预算。

| 当前链接栈 | 容量 B | 身份或用途 |
| --- | ---: | --- |
| s_camera_stack | 6144 | Camera，0x20000508 |
| s_usb_stack | 8192 | USB，0x20001d08 |
| s_storage_stack | 8192 | Storage，0x20003d08 |
| s_network_stack | 8192 | Network，0x20005d08 |
| s_ipc_stack | 2048 | IPC，0x2000a548 |
| s_udp_acceptance_control_stack | 3072 | 验收 Control，0x20013980 |
| s_control_stack | 3072 | 原未登记 Control 的静态预留，0x2000ad60 |

原业务身份数量为 6，新增任务和 FreeRTOS Queue 均为 0。六个活动业务栈共 35840 B，另有原未使用 Control 栈 3072 B。验收输入、状态、内部 pending/config 和命令编号当前链接容量分别为 g_udp_acceptance_command 24 B、g_udp_acceptance_status 156 B、s_acceptance 136 B、s_acceptance_command_id 4 B。

上述唯一性由 MAP/ELF、真实编译命令及原任务创建路径核对。实际调度及命令生命周期的软件回归由独立 A3 Cortex 测试记录，实板任务栈高水位仍为 NOT_RUN。 [符号与调用链证据](Evidence/Build/symbol_audit.json)

## 内存区域

| Region | 执行地址 | 实际 B | 上限 B | 剩余 B |
| --- | --- | ---: | ---: | ---: |
| RW_IRAM1 | 0x20000000 | 88328 | 131008 | 42680 |
| RW_ETH_MDIO_FAULT | 0x2001ffc0 | 44 | 64 | 20 |
| RW_SDMMC_DMA | 0x24000000 | 32768 | 32768 | 0 |
| RW_ETHERNET_CPU | 0x24010000 | 43232 | 65536 | 22304 |
| RW_NETWORK_JPEG | 0x24020000 | 61440 | 61440 | 0 |
| RW_ETHERNET_DMA | 0x24078000 | 12544 | 32768 | 20224 |
| RW_SHARED | 0x38000000 | 320 | 4096 | 3776 |

DTCM 通用区域剩余 42680 B，额外旧 Control 静态预留已计入实际使用量。JPEG 只有原 61440 B 区，位于 0x24020000；UDP 数据报暂存区为 1392 B。原 lwIP、DMA、SDMMC、共享区和 MDIO 首故障区沿用原 Scatter。

| 链接器调用图 | 直接帧 B | 已知最大深度 B | 提示 |
| --- | ---: | ---: | --- |
| Acceptance_ControlRun | 40 | 504 | 静态估计 |
| UdpAcceptance_ControlStep | 24 | 464 | 静态估计 |
| UdpAcceptance_Poll | 16 | 440 | 静态估计 |
| AppV3_NetworkAdvance | 16 | 1280 | 含 Unknown Stack Size |

链接器调用图不替代动态高水位。MPU/DCache 的实板读回、外设并行运行及长稳仍待 H0 后阶段验收。

## 构建产物与历史证据

| 产物 | SHA-256 |
| --- | --- |
| h7_udp_acceptance_cm7.axf | 087feb7ade0af696a256fff9bdff4c5f2a558c32e683cbf24cdab897f661493d |
| h7_udp_acceptance_cm7.hex | 753bc13340eb3d2310c911471b0dcf009b32d49903ea76270be70737b662f736 |
| h7_udp_acceptance_cm7.map | 1c4720dc7286a98ddd3c05359353de07caa94b3b8d56df5f4139af469525be5c |
| build.log | 3de2e4a801b15569950cc44f81f9b905db9005d5b3f1f7258aa9406dc439d26c |

仅修正错误栈注释前后，AXF 的 PT_LOAD 段地址、内存大小与装载数据哈希逐项比较结果为 一致。

首次快照因测试输入并发变化被安全拒绝，未启动编译。另一轮 C 盘耗尽导致 ARMCC #1507，失败目录原样迁移到 D 盘并保留日志。随后源码修订中的预备编译主动停止。修正注释前的完整 0/0 构建保存在 Historical_Full_PreComment，最终交付以本报告对应的最后一次干净全量构建为准。

归档不包含 .o、.crf、依赖运行库或 358 MB 源归档。最终构建证据文件逐项 SHA-256 见 [哈希清单](Evidence/Build/SHA256SUMS.json)，早期失败记录见 [历史失败](Evidence/Build/Historical_Failures)。

本轮完成软件构建与配置审计。Flash Verify、实板 UDP/JPEG、PC 实际显示和性能验收均为 NOT_RUN。
