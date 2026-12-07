# 连续执行现场记录

工作分支 `codex/qspi-mainline-integration`，批准输入 `3f02925785c0dfda3fadbd155b01abcf46fd0e32`。此文件是进度与证据导航，不是最终验收报告。

## 当前阶段

完整任务仍为 NOT_VERIFIED，尚未交付最终验收。P1 原始 117/117 结果保留；后续真实大工程发现编译器内部汇编、PID 复用及包输入绑定缺口，已修复并增加专项，完整门禁已先后取得 127/127、147/147、151/151 PASS（各自只证明其冻结源码版本）。P2/P3 已实际编译、执行并保存原始结果；P4 正在逐例对照，P5 未执行退役，P6 实板 NOT_RUN。没有生产源码、正式工程、旧断言或历史证据改动，没有实板操作，没有删除P0资产、历史数据或用户文件。

## 2026-12-07 接受批次进展

- 新冻结执行器的 P2 核心10个组合：1,342/1,342 PASS、653,578运行时断言；真实HAL共12 probes PASS；SFDP/Quad/H1/H2共110 native cases PASS。每包均已封存，实际Python/包/DLL字节、CaseSpec、编译器/链接输入均有绑定。先前缺包绑定的成功批次只保留为观察，不追认。
- PC工具：H2五方法PASS；H1八方法PASS、两项实际AXF条件未满足而NOT_RUN。原skip不改成PASS，全部15个方法均保留原ID与断言。
- 严格typed主线history：700 cases＝476 PASS、222既有FAIL、2 O0指令预算TIMEOUT；USB：320 cases＝152 PASS、8既有FAIL、160编译/链接前置失败NOT_RUN。两侧所有比较无新增观察差异；超时/NOT_RUN仍造成覆盖不完整，不能宣称全套PASS。
- V3的19个profile正在实际执行；已观察到原product case143、history启动case31失败。Reader/USB trace曾发现冻结源选择遗漏递归测试依赖，原编译失败保留，正在补齐冻结源选择并使用统一新版本复跑；不修改C/H或原断言。
- JPEG/Raw/CM4的main/candidate共六个正式Rebuild均已独立封存，0 Error/0 Warning。独立COEX镜像已封存0 Error/0 Warning；运行时绑定的六镜像逐字节、布局、入口、HEX和ABI比较全部一致。三种正式镜像ROM/RAM/ZI及已知栈数字差值均0；早期未绑定包的比较仍只保留为观察。
- 原静态栈报告含Unknown项，只比较已知数字，不宣称完整栈上界已证明。
- C盘空间不足造成一次COEX/比较环境失败，原目录保留。仅对本任务C工作区TIR输出执行普通NTFS压缩（无/EXE、无重解析点、无删除移动）：102,249文件，原逻辑12,579,731,695字节存储为6,365,932,468字节；后续使用封存SHA重新核验，不能因存储恢复覆盖旧失败。

阶段源码和观察证据已按独立提交持续推送。最终提交、全部清单与未关闭门槛以最终报告为准；main、原用户Keil配置及H1/H2历史现场记录未被本任务覆盖。

## 已取得的软件证据

- 新正式入口 `Tests/QspiMainlineR1/run.py`，提供 selftest、vertical、audit、audit-records、verify、report；keil 子命令仅在阶段依赖满足后执行正式构建。
- 105/105 基础设施自测：`output/QspiMainlineR1Full/selftests/20261206T105714Z-7893e7022f3e-050f5dd72da145e9b1be992ec0d1b73a`。这是该次源码版本的结果，后续模型与适配器修改需要最终再跑，不能当作最终最新代码证明。
- 严格 schema 通过的真实 O0/O2 Compile/Assemble/Link/fromelf + Unicorn 纵向链路：`output/QspiMainlineR1Full/vertical/20261206T110740Z-24ade1ff0ca0-cf2d9c330ceb49278d68e1a13ebdc527`；6/6 构建记录字段审计位于 `output/QspiMainlineR1Full/audits/vertical-strict.json`。该次输入为当时版本；之后完整 ExpectedUnit/ExpectedLink 绑定增强需要重新运行。
- P1 Keil 最小工程已有真实 UV4 Rebuild、编译/汇编/链接/转换及完整子进程命令、退出和原始双流捕获。早期不完整运行及严格 schema 缺口均保留在 `output/QspiMainlineR1/P1/keil-minimal/`、`output/QspiMainlineR1Full/p1_core_schema_audit/`。
- 初始集成失败保留在 `output/QspiMainlineR1Full/selftests/20261206T104541Z-887d8fc3710c-eaafce89b0a048b9a7548712fa620c2d`；不得删除或覆盖。包含 Git 只读信任环境、Job 辅助进程计数、输入在开发中改变等情况，不能当作最终覆盖通过。
- P0 8 个清单成员、生产/工程 1,629 个输入及四套历史证据摘要核对通过，入口 audit 已保存 `output/QspiMainlineR1Full/audits/before-p1.json`。

## 实施衔接

- core 模型、Snapshot、严格 JSON/schema、比较器、Planner；`bind_build_plan` 用于实际调用前补齐完整 ExpectedUnit/ExpectedLink，不以少量 ID 字段代替批准模型。
- `freeze_build_spec` 封存完整计划的 domain/schema/value 包装，Attempt 分配前持久化，验证器可重新计算结构摘要。
- `ArmToolchain` 真实运行 ARMCC5 四工具并绑定依赖、对象、库及 Scatter；`KeilRebuildAdapter` 使用主机 DEBUG_PROCESS 事件与原始流 tee，区别于 MCU Debug，绝不下载。
- `qspi_mock` 为 q11/q12/q13/q14/r2 的待执行适配器；`usb_descriptors` 为 32+8 原断言迁移，历史缺依赖轨道不得捏造输入 SHA 或 PASS。
- `history` 保存 FIFO/SDRAM/DCMI 的原始断言及观察器；`v3_product` 保存正式/Raw/Media/Storage 等源及观察器。未执行的代码不称为迁移验收完成。
- Q2/Q3/Q4 未实施的产品资产仍是设计/资产条目，不是测试通过。P5 没有任何物理删除许可；P6 实体操作到达时须给用户步骤并停止依赖现场的工作。

## 下一步实际工作

继续完成V3统一版本接受批次、完整逐例P4对照、可复核审计子集和资产清单。P5只能按证明结果做非破坏性停用，未等价项目保持阻塞；P6仅准备准入资料，需要用户实际硬件操作时停止。任何阻塞必须记录具体失败与依赖范围，不把部分交付宣布全项目PASS。

最终 P1 自测：output/QspiMainlineR1Full/selftests/20261206T150338Z-e7a27886d454-ba31ded2a48e4f58b069335b46aeeed2，117/117 PASS，摘要 bb8b73126a1c0c8a5c7a304799a4c64c1b200b357a4071fb3775b5983ed558d9。较早记录仍保留，不将其说成最新源码版本证明。

## 后续闭合证据

- 完整基础设施157/157 PASS（源码7ed7bf1），封存包 `C:/Users/29062/.codex/visualizations/2026/11/21/01a1fcf5-07d2-7c73-a084-675937fec051/TIR/GFinal/20261207T052153Z-0839fe386acf-96c6a5c947334160bc4e23eba2a9287e`，manifest `a27f707ea723c294058d32803efdb32816c265c6bcd4dec21840df1284b11056`。后续新增透明旧控制头文件观测自测由独立159项批次补证，不把157项追认为后续全部源码。
- 最终三镜像比较包 `C:/Users/29062/.codex/visualizations/2026/11/21/01a1fcf5-07d2-7c73-a084-675937fec051/TIR/M/Bee1e1d858a47`，manifest `1c61eb74d4b56f63a14b0b0c08e9939640fe3eb5db7782285b443011040f7754`。全部六个原封包在NTFS压缩后重新核验，0掩码、0批准差异。
- COEX构建包 `C:/Users/29062/.codex/visualizations/2026/11/21/01a1fcf5-07d2-7c73-a084-675937fec051/TIR/K/Bf9a3040afebd`，manifest `42009be07aab0e08966aefac90d1bab58594f83652d593d1e493a9cb6499aff7`。只读固件下载资料单独封存，准入仍需人工，见 `TIR_P6_HardwareAcceptance.md`。
- P4旧V3控制保留FrameDispatcher、Reader和历史Profile的缺依赖编译错误；不能用新适配器成功结果追认旧执行。SDRAM/DCMI旧入口固定O0，其派生O2档案不等于原O2覆盖，P4完整等价仍为阻塞项。
- 本轮没有D盘清理或压缩。后续观察到D可用空间自行增加，来源未验证，未据此推断任何文件或证据变化。完整性仍依据实际SHA和封存核验。

## 最终交付状态

整体 BLOCKED；最终全部基础设施191/191 PASS（b8dfd4b源码）。V3每侧完整656=652PASS+4旧FAIL；派生输入规范视图38组合为34PASS+4NOT_VERIFIED，观察和输入证明差异0，但原清单仍NEEDS_FIX、原比较BLOCKED。每侧1616 root编译配置闭合；214个native内部helper/侧没有完整子命令，仍NOT_VERIFIED。旧新完整等价、318旧O2非执行、304旧V3未执行及4个patch输入差异均保留。1155资产路径未退役/未删，P6实板NOT_RUN。见TIR_FinalMainlineR1_Report.md。

两份129MB日志以32MiB原字节片交付并正式还原验全SHA；原完整输出留在忽略观察目录。首次整批推送HTTP408、HTTP/1.1小批重试TLS EOF，远端SHA核验明确未完成；默认HTTP+单次postBuffer的分批重推已恢复（3937061已独立核验）。最终完整备份结果以后续实际SHA为准。
