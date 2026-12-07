# P2 迁移源码准备与首样本

状态：NOT_VERIFIED（完整 P2 未完成）。P1 独立提交 `e4b749efdd28cfaf498b488354167b8959da4fb7` 已推送。

核心 QSPI q11/q12/q13/q14/r2 与真实 HAL q11/q13/q14/h2 已使用新 Runner/Toolchain 准备，保留冻结 C 源、原生 ID 和断言，使用显式 O0/O2，不执行旧 Python Runner。完整 ExpectedUnit/ExpectedLink 和 BuildSpec 在 Attempt 分配前持久化，原字节和机械路径调整分别绑定。

首个实际产品迁移样本 q11/O0：51/51 PASS、989条运行时断言；原始run为 `output/QspiMainlineR1Full/p2-core/20261207T022224Z-3c63db994e22-3441e9a5dcd740909b0b8e4fc4ee96b3`。这不是完整 P2 通过；其他组合、诊断、H1/H2与PC尚需实际执行。

本次源码准备提交用于冻结新执行器的可复现版本，随后从该 Git 版本物化独立框架副本执行；避免并行开发其他未使用 Adapter 时改变已准备 Cell 的执行输入。运行仍由正式 run.py 入口进行，框架快照来源、文件摘要与实际源码随证据保存，不把 live 工作区静默混入输入。

旧真实 HAL 固定 O2 的事实保留，新 O0 属扩展覆盖；Q2/Q3/Q4 未实现资产保持设计/NOT_RUN。H1/H2历史现场与本轮软件合成记录分开。无生产、正式 Keil或实板改动。P2实际执行结果与后续整改另行提交，不改写本次准备状态为 PASS。
