# 连续执行现场记录

工作分支 `codex/qspi-mainline-integration`，批准输入 `3f02925785c0dfda3fadbd155b01abcf46fd0e32`。此文件是进度与证据导航，不是最终验收报告。

## 当前阶段

P1 已完成内部软件验收，状态 PASS；正式 Runner 最终 117/117 自测、真实工具链与 Keil 纵向链路及封存核验通过，详见 TIR_P1_Report.md。P2/P3 有独立适配器与完整待执行映射，迁移执行仍 NOT_RUN；P4/P5/P6 均 NOT_RUN。没有生产源码、正式工程或历史测试改动，没有实板操作或物理退役删除。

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

P1 最新完整模型调用、严格 schema、最终 selftest 与闭合封存已完成；P1 证据/源码独立提交推送后，连续执行 P2 核心 Mock、真实 HAL、H1/H2/PC 与映射，随后执行 P3、P4、非破坏性 P5 和 P6 准备。任何阻塞必须记录具体失败与依赖范围，不把部分交付宣布全项目 PASS。

最终 P1 自测：output/QspiMainlineR1Full/selftests/20261206T150338Z-e7a27886d454-ba31ded2a48e4f58b069335b46aeeed2，117/117 PASS，摘要 bb8b73126a1c0c8a5c7a304799a4c64c1b200b357a4071fb3775b5983ed558d9。较早记录仍保留，不将其说成最新源码版本证明。
