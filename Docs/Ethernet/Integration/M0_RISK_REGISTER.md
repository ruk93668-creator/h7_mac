# M0 未关闭风险与 MDIO 历史审计

审计日期：2026-12-05。状态：`M0_READY_FOR_REVIEW`；本表不是合并批准或硬件 PASS。

源码基线：main `851c1115fe097f7fd2e0bdcaa5f7b3f8c03feb71`；生产候选 `78278968afafe881f8bda2584c490206ef9a191a`；已提交验收证据 `85353f47c2ded5f393ef2f3c9b7eeb5128d6b6eb`。下列源码行号均属于生产候选。本轮只读 Git、源码与已有日志，重新计算所列文件 SHA-256；没有运行编译、回归、网络接收、板卡操作或改动计时阈值。

## 风险登记

| ID | 等级 / 状态 | 证据位置 | 实际影响 | 后续关闭条件 / 合并影响 |
| --- | --- | --- | --- | --- |
| M0-R01 | P1 / NOT_PROVEN | `Platform/Ethernet/eth_mac.c:491–563`；本地 H2 `POST_COUNTERS_RECORD_01.json` | MDIO 等待超时由 67 增至 133，新增 66 次。现有数据不能证明触发原因，也不能宣称本轮网络硬件无故障。 | 保留全部计数及首故障；经独立批准的定位需区分 Busy、硬件真正未完成、等待路径抢占及记录时序。不得通过改阈值、MDC、PHY 时序或增加重试隐藏问题；M0 不关闭此 P1，产品启用/合并取舍需人工审核。 |
| M0-R02 | P1 / NOT_VERIFIED | H2 `RESULTS_01/H2_TIMING.json`；`LIVE_01/H2_100_FRAMES_01.pcapng` | 25.673127 FPS 只覆盖连续 100 帧的 3.856172200 秒完成窗口，不能证明 30 分钟稳定性、复杂场景、端到端延迟或并行外设性能。 | 按 H3/H4/H5 分阶段验收，不把短测改写为长稳 PASS；正式产品尚无本轮联合实板结论。 |
| M0-R03 | P1 / NOT_RUN | H2 `POST_COUNTERS_RECORD_01.json`：`orderly_stop_revision8=NOT_RUN` | H2 最后一次观测仍为 STREAMING=6，尚无本轮最终 STOP 及资源退休读数。先前 BUSY 复验的成功 STOP 不能代替此轮。 | 只有用户另行批准操作后才允许完成新的 STOP；不得补写结果或清首次故障。本轮 M0 不操作板卡。 |
| M0-R04 | P1 / EVIDENCE_PENDING | H2 本地运行目录；Git 证据冻结点 `85353f4` | H2 原始 PCAPNG、100 JPEG、分析及计数保存在本地，尚未成为本次指定证据提交中的完整远端归档；报告可读不等同远端可复核。 | 原字节归档、完整文件清单及 SHA-256、远端提交核对后关闭。本 M0 仅登记，不移动或覆盖原始目录，也不把 85353f4 标成已包含此 H2。 |
| M0-R05 | P1 / NOT_RUN | 当前 UDP BUSY 修复/25FPS 复验范围 | 本轮 H3 实时显示、H4 至少 30 分钟、H5 异常恢复未完成；早期 N5 HTTP 的同名 H3/H4/H5 与当前 UDP 方案不是同一验收。 | 在软件审核及用户授权后独立执行；保留本轮和历史范围，禁止混用 PASS。 |
| M0-R06 | P1 / REVIEW_REQUIRED | `CM7/ApplicationV3/Tasks/service_tasks.c:109–114,491–522`；独立验收 `Tests/Ethernet/UdpVideo/Acceptance/` | 产品默认 `APP_NETWORK_BOOT=0`。现有 BOOT 可请求网络，但验收 ControlTask 发布的固定静态 IP、目标 UDP 和 Camera 启动序列不构成产品 Supervisor 配置策略。 | M1 必须设计正式控制入口、模式、地址/目标配置、Camera 联动及错误上报；不得把验收 ControlTask、命令全局量或硬件脚本引入产品。具体架构问题见 `M0_ARCHITECTURE_AUDIT.md`。 |
| M0-R07 | P1 / NOT_VERIFIED | `MDK-ARM/h7_mac.uvprojx`、Scatter、MPU 与静态网络资源 | 从候选选入依赖后，正式 CM7 JPEG/Raw、CM4 的链接内存、任务预算、禁用副作用及并行外设行为需要基于最终集成树重新证明。旧候选构建 PASS 不能迁移到新树。 | 完成 `M0_REGRESSION_PLAN.md` 的构建、MAP、任务/所有权和联合硬件门禁；不得仅证明开关为 0。 |
| M0-R08 | P2 / HISTORICAL_FAIL | `Tests/IpcStatus/run_tests.py`，Q11/R1 原 main 与候选失败日志 | 旧 IPC Status 测试缺失 `app_status.h` 的历史 FAIL 不能改为 PASS，也不能据此修旧测试或更改 IPC ABI。 | 在隔离基线及集成树保留相同失败原因和原始日志，单独标 `BASELINE_FAIL`；其余回归必须逐项判断。 |
| M0-R09 | P2 / REVIEW_REQUIRED | 风格、注释及逐文件审计报告 | 阶段编号、旧接口描述、不一致命名/组织等问题须在后续授权阶段整改，不能为满足统一风格重写 lwIP 或格式化无关主线。 | 架构/行为与纯风格分别提交；纯格式/注释需 C/H 有效记号和 Flash 有效代码/数据段对照，等待用户亲自审核。 |
| M0-R10 | P2 / NOT_VERIFIED | `MDK-ARM/h7_mac.uvprojx` CM4 TargetCommonOption/AfterMake | main 与候选均有 RunUserProg2=1、UserProg2Name为空的既有配置；M0 未执行构建，不能判断是否在当前工具环境触发空命令。 | 后续正式CM4构建记录原生退出及Hook行为；若需修正，单列工程配置变更审核，不能覆盖整个项目或改动CM4业务源码。 |

P1 均保留原等级，不能因默认关闭、离线模型通过或短测 PASS 擅自降级。本阶段只完成范围及风险审计，不产生 `READY_FOR_MERGE`。

## H2 已有证据的准确边界

本地原始目录：`D:/32/STM32H7/h7_mac_wk/output/Ethernet/hardware/UDP_BUSY_FIX_H2_20261204_01/`。所引文件按原始字节核对，未覆盖任何报告。

- 预计数：MDIO=67、sent=36380、drop=2、DMA/MAC=0；后计数：MDIO=133、sent=52080、drop=2、send_errors=0、frame_timeouts=0、DMA/MAC=0。
- MCU 计数区间发送了 15700 帧，长于选定的 100 帧窗口；不能说 66 次超时全部发生在这 3.856 秒内。
- 既有离线分析 JSON：100 帧，794 数据报，1045715 JPEG 字节；100 帧 CRC/解码/文件与抓包逐字节一致，320×240，Frame ID 36383–36482，缺失为 0。其 `PASS` 作用域明确是 `OFFLINE_H2_FIXED_100_SAVED_FRAMES`。
- FPS 使用 `99 / (1796392986.529144600 - 1796392982.672972400)`；不是进程启动等待时长、发送端时钟差或端到端延迟。
- `DATA_WINDOW_RESULT_01.json` 中旧 `mcu_post_counters=PENDING_USER_SAMPLE` 是当时快照；之后已有 `POST_COUNTERS_RECORD_01.json`，后者明确 `NEW_MDIO_TIMEOUTS_REQUIRE_INVESTIGATION`。保留两者，不改写旧文件来消除阶段差异。
- H2 记录的验收软件为 `15cfc755967809430b4d7c5077b4df146b4b9845`，AXF SHA-256 为 `310fa6cd0ccf2e1b45dd34e01ddd2ac67c0dbe321af813e0775c799cacce3359`；它是验收控制器修复构建，不能与新产品集成构建混为一谈。

| 本地相对文件 | 本轮重新计算 SHA-256 |
| --- | --- |
| `H2_PLAN_01.json` | `b5d1e23b37355801ff4b25e5f05d8e9a568f5f052c3e21d07757ba7d8c159165` |
| `PRE_COUNTERS_RECORD_01.json` | `e60a862d8c6c75f70d148cd0e354493c1cce21f953b9eeb99bb38220b98be718` |
| `POST_COUNTERS_RECORD_01.json` | `ed66e889f85575097c0ca193d2e6e7ee4ba717a1a39783343f2dc732dfb879fa` |
| `COUNTER_SEMANTICS_01.json` | `f3c30ce684bebb4b4c5635da48b18c914b57bd0c4b3026769bbc039db2ff7df6` |
| `RESULTS_01/H2_ANALYSIS.json` | `04d6655ae5a08ea62eae2c17da8634e05af7330401e940379b31fbc553869624` |
| `RESULTS_01/H2_TIMING.json` | `6372bbe58ec3577fed8ae47d62c6a72297159a436be08dfe169751714aa67ac2` |
| `LIVE_01/H2_RECEIVER_SUMMARY_01.json` | `a8551d5bf84daf7cc37bfe7b08f265f8e64104b07b0179d28256d76b90bba103` |
| `LIVE_01/H2_100_FRAMES_01.pcapng` | `d07f73da412c6771d2c0abdc42f02c14a1e3c4da67e3ab508c9eebf46261ab8d` |

这里只核对已有日志和哈希，没有重新运行分析脚本，亦未制造新的硬件 PASS。完整 H2 归档仍是独立待办。

## MDIO 历史基线与实际函数差异

| 历史点 | `Platform/Ethernet/eth_mac.c` SHA-256 | 差异及行号 |
| --- | --- | --- |
| E5 实板长测源码 `68e1df73dd61b6d876546b3220596f03972f5ae4`；后续 `67a4271dcb41e4c3d4075a23e786400ed0352cd5` | `de68f3d997fd67b82846ba41ccc0da08c534b67ed563f4581f410071222d6521` | `EthMac_WaitClear:433`，10 ms / 2000000 自旋；`eth_mac_service:338` 对读取失败会进入停止路径，仅累计 mdio_errors。该点不能称作“从无 MDIO 故障”的已证明基线。 |
| N5 正式集成 `90263e5522264eb0b37a79668f86e1b1f40fe02c` | `fe945fa805d31cd3fa6f37feb565e87614761781a7cbc434c28e0d1eece736da` | `EthMac_WaitClear:455` 的等待条件未变；恢复入口/初始化路径有新增，但不能由旧硬件结果推断当前 RTOS 抢占条件等价。 |
| R2 诊断/退休 `8b27465f6bc55ba15393d4ee3798f940f2204c9c` | `74660ef0cdd9ad8e233e548d1a6a445b6f0b18b9d090b108740f726b16528fee` | `eth_mac_service:376` 区分 `ETH_MDIO` 并保留上次状态；`EthMac_RecordMdioFault:508` 分类 Busy/Wait、读失败及首故障；`EthMac_AccessPhyRegister:540` 统一诊断。等待公式、MDC 策略未因此修改。 |
| R2/R3 软件候选 `5768c9f9afaf248cdcf4e1d155dce11c69a71b2c` | `9b9b956100d2609a8c1256dc579b1f509b0c143d03d5c65149761663bb6153c9` | 对上行只修正首故障保留区的注释，不改变有效 C 语句。 |
| 本轮生产 `78278968afafe881f8bda2584c490206ef9a191a` / 证据 `85353f47c2ded5f393ef2f3c9b7eeb5128d6b6eb` | 同为 `9b9b956100d2609a8c1256dc579b1f509b0c143d03d5c65149761663bb6153c9` | `eth_mac.c` 原始字节与 5768c9f 完全一致；Performance25 和 BUSY 控制器修复没有修改此文件。`eth_phy.c`、`eth_network.c` 从 5768c9f 到生产候选亦无 Diff。 |

E5 历史来源 `Docs/Ethernet/E5_HARDWARE_VALIDATION.md` 记录该轮源码 68e1df7、600 秒三通道与单独有序关闭复验；当时板端 Flash Verify 未执行，旧统计只有总 MDIO 错误而无当前分阶段/保留首现场能力。E5 实板 PASS 是当时范围，不能推导当前 RTOS 视频负载中的 MDIO 根因已关闭。

候选 `EthMac_WaitClear:491–505` 在 `while (MB != 0)` 内检查 `HAL_GetTick()-start >= 10` **或**自旋上限，阶段 2 只能证明函数返回超时分类，不能证明具体是哪条条件。任务可能在读取 MB 后、检查时钟前被抢占；硬件也可能在返回与首现场读取之间完成。因此首现场 MB 为 0 不足以否定记录，也不足以证明根因就是抢占。以上是源码可达时间窗口分析，均非实板根因结论。

候选 `EthMac_RecordMdioFault:508–536` 先增加累计计数；已存在有效首记录时不覆盖。首记录位于 `.eth_mdio_fault` UNINIT 区，带 magic/check，暖复位后有效记录可能来自旧轮次；不能把其 stage=2 自动归因到新增 66 次。普通统计属于本次 C 启动累计，Network STOP/START/RESTART 不清零。

上层实际路径：`eth_mac_service:376` → `EthNetwork_Service`（`eth_network.c:146–191`）保留 MDIO 时的 Link 状态并推进 streak → `AppV3_NetworkAdvance`（`network_service.c:707–714`）在连续三次时故障升级 → `NetworkService_Fault:424–433` 最多一次自动恢复快照，先退休后冷却 500 ms，等待端点就绪最多 30000 ms。该策略解释为什么累计超时可以增加而 `first_fault=0`，但不能证明这 66 次一定是非连续，也不能代替具体 streak/恢复计数现场。

M0 不修改 MDIO、MAC、PHY、等待阈值、任务优先级或恢复策略；后续任何修复须有独立根因证据、故障注入与用户批准。
