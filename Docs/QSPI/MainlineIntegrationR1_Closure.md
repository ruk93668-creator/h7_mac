# QSPI Mainline Integration R1 — Final Closure

状态：**SOFTWARE_REVIEW_READY**。实板：**NOT_RUN**。main冻结基线 `ad559e33c7bb9985be1f5d968069dd32b50ab237`；整改输入 `f814e1b0582e30470afa54a508c8e5121ac88e3e`；沿用 `codex/qspi-mainline-integration`，不合并main。

## 最小修改

仅修改 `Tests/QspiFlashQ1/Integration/run_history.py` 的路径组装与日志输出。移除手写的Common/Inc及CM7/Media/Inc、CM7/BSP、CM7/Service、CM7/Platform五项：Media/Inc已不存在，三个模块父目录不再承载平铺头文件，Common/Inc已由工程提供。产品路径统一由当前Keil项目解析的include_options(tree)提供。

保留两项必要的手工优先路径：生成的宿主sys/mman.h所在目录，以及Tests/MjpegSdramFifo/stubs。它们用于执行原PC FIFO夹具，不是产品头文件路径，不能用真实硬件头替换。共享路径辅助函数继续提供现存Runtime路径及候选的QSPI私有预包含配置；本轮不修改其对其他专项的契约。

新增每个FIFO优化级的run.log，仅输出已生成的逐例结果。16个用例、输入、assert、标准assert失败捕获、返回判据、100000000指令限制和基线比较逻辑未改变。用例执行块SHA及编译IncludePath检查见 [scope.json](../../Tests/QspiFlashQ1/Integration/evidence_closure_r1/scope.json)。

生产源码、共享HAL配置、CM7/CM4工程、Scatter、RTE、MPU、IRQ、任务及历史测试源文件均未改动。未重建/下载正式固件，未触碰实板。

## 完整O0/O2回归

FIFO使用清理后的run_history.py，main与候选均执行O0/O2全16项。新结果还与整改前已归档结果逐项相同，证明路径清理没有改变观测行为。

另外三组历史脚本原本固定-O0。为完整覆盖O2，在各自冻结源码的隔离树中执行同一原脚本，只在内存中把编译参数字符串'-O0'换为'-O2'，不改脚本文件、C测试、断言或期望值。O0也完整重跑作为对照。重放脚本、原脚本SHA、实际命令、退出值、原始输出均归档，失败退出仍保持1。

|组别|main O0 / 候选O0|main O2 / 候选O2|比较|
|---|---|---|---|
|FIFO|均13 PASS / 3 FAIL|均13 PASS / 3 FAIL|每例一致；FAIL仍为5、7、8|
|SDRAM|均18 PASS / 8 FAIL，共26项|均18 PASS / 8 FAIL，共26项|每例及编译布局值一致|
|DCMI|均88 PASS / 45 FAIL，共133项，5475断言|均88 PASS / 45 FAIL，共133项，5475断言|每例及汇总一致|
|旧USB|均保留summary.errors=9、summary.passed=-1|均保留summary.errors=9、summary.passed=-1|汇总、Core用例及规范化原始输出一致|

USB保留原脚本的异常统计，不能将其解释为“-1个真实通过用例”或篡改为正常PASS汇总。输出比较只规范化隔离根目录、临时目录随机名及unittest耗时，不删除错误类型、缺失符号、行号或FAIL内容。O2标准库只保留abort时仍不伪造FIFO失败源码行号。

结论是**前后结果一致、无新增回归**，不是全套历史用例PASS。所有原有FAIL与ERROR完整保留；原Q1.5-A及R1证据目录和SHA清单未覆盖。

## 原始证据与SHA256

本轮新证据目录为 [evidence_closure_r1](../../Tests/QspiFlashQ1/Integration/evidence_closure_r1/)，主要入口：

- [FIFO O0/O2比较](../../Tests/QspiFlashQ1/Integration/evidence_closure_r1/history01/comparison.json)，每个baseline/candidate优化目录都有results.json和run.log，commands.json包含实际ARMCC及链接器输出。
- [三组完整O0/O2比较](../../Tests/QspiFlashQ1/Integration/evidence_closure_r1/legacy_all/comparison.json)，12次执行各保留run.log、results.json及原脚本提供的commands.json。
- [命令及原脚本身份](../../Tests/QspiFlashQ1/Integration/evidence_closure_r1/legacy_all/commands.json)、[重放驱动](../../Tests/QspiFlashQ1/Integration/evidence_closure_r1/replay_legacy_configs.py)。重放仅切换优化参数，不修改断言。
- [本轮SHA256清单](../../Tests/QspiFlashQ1/Integration/evidence_closure_r1/sha256.json)。旧证据清单保持原样，未以新值覆盖历史。

所有文本保留原始错误与换行，不提交AXF、HEX、目标文件或本机运行库。完整Git差异为 `git diff f814e1b0582e30470afa54a508c8e5121ac88e3e HEAD`，完整提交号及远端核对结果随交付回复提供。

本轮在提交推送后停止，等待GPT独立审核；不修改main，不执行合并，不下载固件。
