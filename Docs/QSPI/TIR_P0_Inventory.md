# TIR-P0：测试资产盘点与旧体系问题

日期：2026-12-06。状态：INVENTORY_COMPLETE / DESIGN_REVIEW_PENDING；不是测试验收 PASS。

## 1. 冻结范围与方法

| 输入 | 完整版本 |
| --- | --- |
| 本轮冻结 HEAD | `c2bbe8c4fdaa38b23e7044bc3427bd9d4e50618e` |
| main 基线 | `ad559e33c7bb9985be1f5d968069dd32b50ab237` |
| 历史 R1 产品候选 | `f814e1b0582e30470afa54a508c8e5121ac88e3e` |
| 原 QSPI 测试资产 | `3a5c942dfd1420788102b11cc5271b188f319bf2` |
| 原 Q1.5-A 输入 | `4f1ab41fa31ffe0bb219c8c9107f8f67564a94bb` |

审计工作树：`D:\32\STM32H7\h7_mac_qflash\output\QspiMainlineR1\worktree`，分支 `codex/qspi-mainline-integration`。开始时 HEAD 与冻结输入一致，Git 工作区、暂存区无修改。原用户工作目录与其 Keil / H1 本地修改保留。

本轮读取实际 Python、C/H、INC、历史补丁和 Git 对象，使用 AST、源码符号/调用/断言位置索引、旧原始 JSON 与编译命令相互核对。没有 import 测试模块，没有编译、测试执行、下载或操作实板。旧报告仅作为导航，不作为测试发现的唯一依据。

机器可复核附件：

- `TIR_P0_SourceAndCaseInventory.json`：252 个源码版本记录，包含 path、revision、Git blob、SHA256、源码长度、Python 函数/类、C 导航符号、执行/断言/优化相关行；3,204 条历史观察记录，另列 15 个 PC unittest 方法。
- 每条历史观察有独立 evidence path + case/component ID + 优化信息、原始记录、来源文件、入口及原执行行序号。同名 DCMI 场景以执行序号区分。相同用例在不同优化、变体、profile、父/子证据中重复出现，全部保留，**3,204 不是独立用例数或本轮执行数**。
- C 导航符号使用静态模式匹配，不是 C 语义解析；测试选择器、原 C 条件/断言位置及执行观察共同确定矩阵，不把静态断言位置数量冒充运行时断言数。
- `TIR_P0_TestMatrix.md` 提供 suite/profile 级索引及实际计数；JSON 是逐例和逐文件明细。

## 2. 实际调用图与资产范围

```text
Integration/build.py ── git archive(main) + live FILES ── UV4 Rebuild
Integration/regression.py
  ├─ BSP: legacy Git fixtures → 路径/参数适配 → Q1.1～Q1.4/H2/PC
  │       再给隔离 BSP 加历史诊断包装 → SFDP / Quad ID / H1
  └─ V3: 正式 product profiles
          + BoardProfiles/prepare.py 隔离补丁 → startup / trace / joint / smoke
Integration/run_mock.py → CameraLifecycleC1 harness → coexistence_mock.c
Integration/run_history.py → SDRAM / DCMI / USB 原入口 + FIFO ARM wrapper
旧 Closure replay → 内存改写父 run_tests.py；不是完整优化传递
Integration/f01_replay.py → USB parent → 显式优化参数 → Core child
Integration/collect.py → 硬编码输出树复制 → sha256.json / 交付 ZIP
```

关键路径与 source inventory 的归属：

| 资产 | 实际入口 / 源文件 | 编译与嵌套情况 |
| --- | --- | --- |
| QSPI 专项 | legacy `Tests/QspiFlashQ1/run_*.py`；behavior/read/write/recovery C | 共用 run_tests.py ARMCC5 + Unicorn；多个入口以 exec/string replacement 派生 |
| 真实 HAL | legacy run_hal_link / run_q13_hal / run_q14_hal / h2/run_hal | 继承固定 O2 的真实 HAL harness；不是每个外层 O0 目录都意味着 O0 |
| SFDP / Quad ID / H1 | legacy 专项 C、hardware/qspi_h1.inc | 测试树中恢复历史 BSP 包装，必须单列源码 profile |
| H2 / 备份 PC 工具 | legacy h2/test_verify_report.py、test_h1_backup.py | CPython unittest；读取模拟/保存的报告，不代表再次实板验收 |
| 空闲共存 | Integration/run_mock.py、coexistence_mock.c | import CameraLifecycleC1 harness，真实 ARMCC5 O0/O2 模拟执行 |
| V3 product / historical | ApplicationV3/run_tests.py、startup_test.c、hardware_fixture.c、network_fixture.c | 正式与隔离 BoardProfiles 不同；内部循环 O0/O2，不以外层一次调用作为一个用例 |
| MediaLease / Dispatcher / StorageFS | 各子目录 run_tests.py 与 C fixture | Dispatcher、StorageFS 复用 MediaLease Python harness |
| UVC Reader | ApplicationV3/UvcReader/run_tests.py、reader_test.c | 生成 CameraMjpegStage03B/run_usb.py 的变体后启动子进程 |
| FIFO | MjpegSdramFifo/fifo_test.c；Integration/run_history.py wrapper | ARMCC5；原独立 C main 与 ARM wrapper 两种入口，不能重复统计为两套断言 |
| SDRAM | SdramRange/run_tests.py、layout_probe.c | ARMCC 编译 ELF 对象，Python 检查布局；没有 Unicorn 执行 |
| DCMI | DcmiReplaceTarget/run_tests.py、dcmi_test.c | ARMCC5 + Unicorn；固定 O0，历史 O2 由 Closure 内存替换实现 |
| USB descriptor / Core | UsbUvcDescriptors/run_tests.py、run_string_tests.py、string_control_test.c | 当前 F-01 父子显式传参；historical/current-layout 两种依赖配置 |
| 其他传递依赖 | CameraLifecycleC1、CameraMjpegStage03B、Ethernet、OledAsyncAcceptance/python_deps、CameraStreamState/stubs | harness、网络 fixture、stub、unicorn/pyelftools；不是全部各自的独立回归均被 R1 调用 |

ApplicationV3/NetworkSupervisor、NetworkCameraAdvance 等目录已纳入源码索引，但 `Integration/regression.py:71–76,93–100` 没有调用其独立入口。Ethernet 中被 V3 引入的 fixture/source lists 与独立 Ethernet 测试也须区分。不能因为目录被盘点就宣称该目录全部测试已执行。

实际历史工具证据：`evidence_f01/runs/current-layout/candidate/O2/commands.json` 中 `--vsn` 为 ARM Compiler 5.06 update 7 (build 960)，MDK Plus 5.32，路径 `D:/32/ARM/ARMCC/Bin/armcc.exe`；构建入口为 `D:/32/UV4/UV4.exe`。本轮没有重新运行工具，宿主当前工具哈希/版本未重新认证；未来 Runner 必须绑定 exe SHA、版本与依赖环境。

## 3. 问题清单与源码依据

位置均以本轮冻结 HEAD 为准；标注 legacy 的位置以 `3a5c942d` 为准。行号是源码依据，不是已经实施的修改。

| ID | 事实 / 风险 | 文件与位置 | 新架构处理 |
| --- | --- | --- | --- |
| TIR-01 | 同一 suite 被 history、regression、Closure replay、F-01 多入口调度，结果位置及含义不同 | `Integration/regression.py:43–49,71–76`；`run_history.py:21–29`；`f01_replay.py:25–36` | suite/profile/variant/opt 唯一 Cell，统一计划展开 |
| TIR-02 | 旧 Closure 用内存 replace + exec，仅作用于父脚本，子脚本另行启动，历史 O2 标签不足以证明 Core O2 | `Integration/evidence_closure_r1/replay_legacy_configs.py:12–15`；当前 USB 父子边界 `UsbUvcDescriptors/run_tests.py:385–388` | 全进程显式配置、实际命令核验；保留旧缺陷证据 |
| TIR-03 | QSPI Mock 只改共享 run_tests 的 O0；真实 HAL harness 固定 O2 | `Integration/paths.py:99–105`；legacy `run_tests.py:23`、`run_hal_link.py:23` | 各 translation unit 分别证明优化；不根据输出目录推断 |
| TIR-04 | 多个 QSPI 派生入口改写脚本文字并 exec，脆弱且脱离可直接 hash 的执行脚本 | legacy `run_read_tests.py:4–31`、`run_q14_tests.py:4–26`、`h2/run_mock.py:4–26` | 显式 Adapter 复用执行引擎，原断言不变 |
| TIR-05 | V3 UvcReader 也以字符串替换生成子驱动 | `ApplicationV3/UvcReader/run_tests.py:18–36`；`CameraMjpegStage03B/run_usb.py:17,22–29` | 独立受审 Adapter / 编译参数接口，追踪生成文件及子进程 |
| TIR-06 | main 从冻结 SHA 提取，候选 FILES 却来自 live ROOT，可能混入未提交修改 | `Integration/build.py:15–19,108–113`；`regression.py:33–37` | 两侧显式冻结 source set；工作区 overlay 必须单独 hash 和声明 |
| TIR-07 | 一次 BSP 回归内部改变隔离生产 BSP，后半部不再是原样产品源码 | `Integration/regression.py:53–68` | core 与 diagnostic-overlay 分 profile，独立 before/after SHA |
| TIR-08 | V3 历史场景对源码应用 test_only.patch；正式 product 与其输入不同 | `Integration/regression.py:80–100`；`ApplicationV3/BoardProfiles/prepare.py:16–37` | 两类结果分离，不因历史模拟通过宣称生产相同路径通过 |
| TIR-09 | 子进程没有统一 timeout、父子 ID、实时持久化事件；异常时末尾 runs.json 可能缺失 | `Integration/regression.py:14–19,101–102`；`f01_replay.py:36–58` | 唯一 process API，阶段日志、期限、退出及异常收束 |
| TIR-10 | history 可比较两侧失败而正常退出，缺乏覆盖判定；老 USB 汇总出现 passed=-1 | `Integration/run_history.py:90–104`；`evidence_closure_r1/legacy_all/candidate/O0/UsbUvcDescriptors/results.json` 的 summary | 等价性与通过率分离；编译/链接 ERROR + 用例 NOT_RUN，不保留负计数作为有效统计 |
| TIR-11 | IncludePath 部分来自 Keil，仍有额外 Runtime 路径；tests 各自宏、预包含、源列表分散 | `Integration/paths.py:15–24`；`CameraLifecycleC1/run_tests.py:19–21`；`ApplicationV3/run_tests.py:60–108` | 明确项目输入与实际编译依赖，两者一起绑定 |
| TIR-12 | history 复用既有 build_tree，未在入口重新核验输入；源目录 results.json 会被原入口写回隔离 snapshot | `Integration/run_history.py:16–27`；`DcmiReplaceTarget/run_tests.py:65` | 只读输入、单独输出、无隐含缓存复用 |
| TIR-13 | collect 固定 build01/build02 等目录和文件后缀，证据树复制重复，不是完整生产者清单 | `Integration/collect.py:18–44` | 事件/产物引用收集，run_id 不变，内容寻址去重 |
| TIR-14 | 单独源哈希在 collect 时产生，不直接证明它等于每次实际编译输入；已有 build binding 是可迁移的改进 | `Integration/collect.py:46–54`；`build.py:62`；`paths.py:28–59` | 编译前冻结 + 实际依赖 + 编译后校验，而非仅交付时再 hash |
| TIR-15 | FIFO 只能捕获失败 assert，成功断言无动态计数；O2 abort 丢失源行 | `Integration/run_history.py:65–86`；`MjpegSdramFifo/fifo_test.c:147,179,194,199,273` | counter=null；保留 case/abort 证据，不捏造断言数量或 O2 行号 |
| TIR-16 | 原始 stderr/stdout 拼接失去流来源；旧脚本 decode replacement 可能丢编码信息 | `Integration/regression.py:17`；`CameraLifecycleC1/run_tests.py:13–16` | 原字节双流保存，编码元数据和展示文本分离 |
| TIR-17 | 脚本使用 PATH 的 python、固定 ARMCC 安装路径与继承环境，主机条件没有统一声明 | `Integration/regression.py:38,51,78`；`run_history.py:24,47` | 指定 interpreter/toolchain、环境 allowlist，记录版本/hash |
| TIR-19 | DCMI 历史有两个同名 Invalid target，显示名称不能作为唯一用例 ID | `Integration/evidence_closure_r1/legacy_all/candidate/O0/DcmiReplaceTarget/results.json` 的 cases 数组（名称重复）；对应 `DcmiReplaceTarget/run_tests.py:36–43` 执行序号 | case ID 使用执行选择器/稳定序号，保留显示名称 |
| TIR-18 | F-01 的比较已有逐例和相同 runner hash，但对序列化 JSON 全局替换路径，语义字段不够明确 | `Integration/f01_replay.py:65–79` | 类型化字段比较，仅规范化声明的非语义字段 |

现有可保留优点：F-01 显式 parent/Core 参数与实际命令采集（USB parent `:25–45,385–407`，child `:14–42`）；输入绑定与镜像真实加载字节工具（Integration/paths.py、artifacts.py、verify_bindings.py）；原始失败未隐藏。新体系迁移这些逻辑，不抹去已经暴露的问题。

## 4. 旧证据真实性核对与退役边界

静态核对四份旧 sha256 清单的实际文件：

| 精确目录（`Tests/QspiFlashQ1/Integration/` 下） | 实际文件数 | 清单成员数 | 缺失 / hash 不符 | 清单之外 |
| --- | ---: | ---: | --- | --- |
| `evidence/` | 179 | 178 | 0 / 0 | 仅 sha256.json 本身 |
| `evidence_mainline_r1/` | 281 | 280 | 0 / 0 | 仅 sha256.json 本身 |
| `evidence_closure_r1/` | 60 | 59 | 0 / 0 | 仅 sha256.json 本身 |
| `evidence_f01/` | 61 | 60 | 0 / 0 | 仅 sha256.json 本身 |

因此没有发现这四套文件现存 hash 损坏。问题是不同 profile、重复副本与执行输入的语义绑定，不能据此说旧清单无效，也不能把 hash 一致当作测试正确。

`TIR_P0_RetirementManifest.json` 按 tracked、historical_git、local_untracked_output 分组，列出精确路径、数量、用途、来源提交、当前 SHA256/Git blob（tracked 文件）、建议动作及门禁。包括 10 个顶层旧 Integration Python 执行/辅助入口，52 个本机既存输出/保留条目。tracked 目录逐文件列出；本机组列精确目录及数量，生成中间文件另逐路径列出。另识别 71 组字节相同的 R1/Closure/F-01 文件（112 个重复候选），仅作为封存后去重候选；字节相同不表示运行来源可合并。

可退役的是旧调度/收集入口，不是原测试逻辑；可清理候选是可再生 `.o/.d/.crf/.lnp` 和经封存验证后的重复生成副本，不是所有 output。正式二进制、原始日志、备份及工作树都要额外核验，不能因后缀或目录名直接删除。局部输出只有路径/大小索引及可用 input_binding hash，**未完整 hash 本地全部二进制**，故没有追认整棵输出树可安全删除。

以下必须保留：H1/H2 现场原始数据及原 SHA/verified 文件、原 Q1.5-A 报告/证据、生产变更审计/patch、历史 FAIL/ERROR、用户 Keil 配置备份。原工作树 `output/QspiFlashQ1/h1/`、`h2/` 已按子项登记，候选镜像和 Mock 也保守保留；不向本次文档复制固件原始字节。Git 提交只能追溯已提交文件，不当作未跟踪现场二进制的备份证明。

本阶段删除数为 0，退役执行数为 0。清理需后续独立审核及 P1 替代覆盖证明，清单不是执行许可。

## 5. 未修改证明与交付范围

`TIR_P0_UnchangedInputs.json` 逐文件绑定 1,629 个冻结生产/工程输入：CM7、CM4、Common、Board、Drivers、Middlewares、ThirdParty、RTE、MDK-ARM 下相关 C/H、汇编、INC、Scatter、uvprojx/uvoptx；读取实际工作树字节计算 Git blob，与冻结 HEAD 一致，并记录 SHA256。该证明针对本轮 P0，不声称候选生产源码从未区别于 main。

最终变更白名单仅为 `Docs/QSPI/TIR_P0_*` 设计与静态盘点附件。提交前另以 `git diff --name-status` 与暂存差异确认生产代码、Keil、原测试与历史证据均无变化。`TIR_P0_UnchangedInputs.json` 的 index_sha256 为排序后输入绑定的摘要；它不是包含自身的清单。

本轮构建、回归、实板均为 NOT_RUN（任务限制）。检查只覆盖盘点完整性、现有 SHA 清单、引用行号、JSON 结构/计数与 docs-only Git 范围。完成提交推送后停止，等待 GPT 审核架构，不提前实施 P1。

静态核对结果另存 `TIR_P0_Validation.json`；`TIR_P0_SHA256.json` 绑定本轮另外七份交付文件的路径、大小和 SHA256，并明确排除自身。
