# TIR P1 基础设施实施与内部验收

批准输入：`3f02925785c0dfda3fadbd155b01abcf46fd0e32`。分支：`codex/qspi-mainline-integration`。本报告只关闭 P1 软件内部门槛，不代表 P2–P6 或 Mainline R1 整体 PASS。

P1 状态：**PASS（本机 Windows x64、ARMCC5 已验证范围）**。P2/P3 适配器有待执行准备，未纳入本次产品验收；P4/P5/P6 仍 NOT_RUN。后续按 Master Plan 连续实施，不因本报告停等新指令。

## 实际结果

| 项目 | 本轮实际结果 | 原始位置 |
| --- | --- | --- |
| 正式 Runner 自测 | 117/117 PASS，0 FAIL/ERROR/NOT_RUN；源码前后相同 | `output/QspiMainlineR1Full/selftests/20261206T150338Z-e7a27886d454-ba31ded2a48e4f58b069335b46aeeed2` |
| 真实编译/汇编/链接/转换与 ARM 执行 | O0、O2 两条链路均成功；返回标记到达，返回值0，汇编结果7；AXF/HEX加载字节相等 | `output/QspiMainlineR1Full/vertical/20261206T142838Z-24ade1ff0ca0-b14ba594abcc4174919016e0fdcf9785` |
| 真实 UV4 Rebuild | 最小隔离工程 C+ASM+Link+fromelf，0 Error/0 Warning；实际子命令、退出、原始双流齐全；Typed Models/闭合/封存核验通过 | `output/QspiMainlineR1/P1/keil-minimal/20261206T145026Z-3fd5955dd68e-db94c7a8bb3e4538a4a245f2bd39f66c` |
| 输入保护 | P0清单8个成员、生产/工程1629个输入与四套旧证据原摘要未变化 | `run.py audit`，`output/QspiMainlineR1Full/audits/` |

自测方法数不等于 BSP 产品用例数；unittest 没有运行时断言计数器，数量保持 null/NOT_RECORDED。真实工具失败的负向测试保留 ERROR 原始工具记录，以原设计断言证明拒绝行为，不伪造成功对象或链接结果。

正式 JPEG、Raw、CM4 全工程 Rebuild 属于 P3，本次最小 Keil 纵向链路不替代这些构建。跨格式 AXF/HEX 对照只证明加载字节，容器、入口与内存布局的不可比项明确为 NOT_VERIFIED；没有把其相等结果扩大成产品镜像完全验收。

## 交付模块

独立源码位于 `Tests/QspiMainlineR1/`：模型/16份schema、Plan/Cell/CaseSpec、完整 ExpectedUnit/ExpectedLink 绑定、Git 输入快照、工具身份、确定性摘要、唯一 Run/Attempt、EventLog、进程树、真实工具适配、镜像/逐例比较、严格记录与证据封存、只读审计及报告导出。

正式入口为 `run.py`。`selftest`、`vertical`、`audit`、`audit-records`、`verify`、`report`、`export-review` 已实际使用；`keil` 为阶段依赖满足后的正式构建编排。COEX 在独立入口尚未登记之前显式拒绝，不能将普通 JPEG 改名算成共存验收。

## 十二类故障门槛

| 需求 | 实际覆盖 |
| --- | --- |
| 编译 / 汇编 / 链接失败 | RealToolchainTests 的真实 ARMCC/ARMASM/armlink 失败，原始退出与无有效产物断言 |
| 子进程及协调器崩溃 | ProcessTests 的真实退出、os._exit、锁释放及旧 Attempt ABORTED，不恢复原事务 |
| 超时 | 真实嵌套进程树超时及回收，共享预算和后续 NOT_RUN |
| 日志缺失 | EvidenceTests 缺失原始日志后核验拒绝 |
| OBJ篡改 | 真实链接前对象篡改拒绝，Attempt闭合与封存摘要二次核验 |
| 输入改变 | SnapshotTests 的变化、缺失、多余文件和声明 overlay 拒绝/核对 |
| ExpectedUnit缺失 | 规划器、实际工具入口和 Attempt.finish 均拒绝缺失单元 |
| ExpectedLink不闭合 | 模型关系、实际顺序、角色、来源及对象摘要逐项核对 |
| 跨Attempt复用 | 实际工具输入拒绝，版本/Cell/源归属与闭合验证 |
| 悬空证据 | 必需记录、引用、原始文件与摘要缺失的拒绝路径 |

完整方法名与真实结果在 selftest 原 JSON，不通过本表推算测试总数。较早的 3 FAIL、Git 信任环境错误、字段缺口与未封存纵向运行全部保留，未删除、改名或覆写成成功；`TIR_ExecutionProgress.md` 提供早期记录导航。

## 证据与复验

本地完整包包含原始工具字节和构建产物，`manifest.sha256` 为独立文件。Git 不提交本机运行库、exe、DLL、AXF、OBJ 或固件；`Tests/QspiMainlineR1/evidence/p1/` 提供实际 Runner 导出的文本审计子集，`review_selection.json` 逐项列出包含/排除及原始摘要，明确标为 **TEXT_REVIEW_SUBSET_NOT_STANDALONE_SEAL**。它不是少文件仍声称完整的封存包；完整核验应针对上述本地原包，或使用相应工具和冻结源复现。

确认完整封存可使用 `run.py verify <原始run目录>`；报告从验证后的记录产生。源、日志原字节不因展示编码或空白检查而改写。新的 P2/P3 执行将另建 run 及证据树，不覆盖本次包。

## 已知边界

- Windows 主机调试事件只用于观测构建工具，绝不连接 MCU。支持本机64位 Python及经验证的 WOW64布局；未知布局、响应编码或不完整捕获为 INVALID。
- 通用 Job 管理只保证受控进程树与根命令，轮询不冒充完整子命令；UV4 必须使用专用事件观察与原始流 tee。
- 干净持久化日志的协调器崩溃只收束旧 Attempt，再显式创建新 Attempt。撕裂/篡改尾记录保留并拒绝恢复，不声称自动修复。
- 正式软件的实时性、实际 GPIO/时钟、烧录范围、Quad波形、写入/擦除恢复与板上稳定性没有因 P1 通过而取得新实板证据，全部留给后续阶段。
- 实际调用必须使用完整 `bind_build_plan` 和冻结 BuildSpec。独立通用数据模型不是替代文件摘要/真实工具输入核验的安全证明。

P1 未修改 main、生产 C/H、正式 Keil、原始测试断言或 H1/H2。未运行产品级 QSPI 迁移、实板下载、擦写或物理退役删除。
