# P2 核心 BSP 迁移执行报告

状态：NOT_VERIFIED（执行与封存 PASS，运行时包输入仍需补齐）；完整 P2：NOT_VERIFIED；实板：NOT_RUN。

冻结执行器 `3640378e015369733bec7b290f9c13a9f698573b` 从 Git 物化后执行，当前并行开发文件不参与这批输入。产品输入为批准 P0 `3f02925785c0dfda3fadbd155b01abcf46fd0e32`，原测试 C/断言为 `3a5c942dfd1420788102b11cc5271b188f319bf2`。

| 专项 | 优化 | 用例 | 运行时断言 | 结果 |
| --- | --- | ---: | ---: | --- |
| q11 | O0 | 51/51 | 989 | PASS |
| q11 | O2 | 51/51 | 989 | PASS |
| q12 | O0 | 516/516 | 285723 | PASS |
| q12 | O2 | 516/516 | 285723 | PASS |
| q13 | O0 | 48/48 | 25971 | PASS |
| q13 | O2 | 48/48 | 25971 | PASS |
| q14 | O0 | 45/45 | 12757 | PASS |
| q14 | O2 | 45/45 | 12757 | PASS |
| r2 | O0 | 11/11 | 1349 | PASS |
| r2 | O2 | 11/11 | 1349 | PASS |

共 1342 个用例、653578 条运行时断言。原始 ID、名称、逐例结果、首错、终止标记、实际命令、对象/链接输入、Attempt 及原字节 SHA 记录见 `Tests/QspiMainlineR1/evidence/p2/core/`。没有把断言站点数当运行时计数。

本地完整 run：`D:\32\STM32H7\h7_mac_qflash\output\QspiMainlineR1\worktree\output\QspiMainlineR1Full\p2-core-frozen\20261207T024128Z-2d4049b6a3a4-2d14a32d2c954feca6f592e8f09f4b31`。全量清单 SHA256：`ddd3ae699a912d37bee9efebb52f2bb28ca23afd44ec10e9ade4d944f0597d02`；清单完整性通过不表示完整 P2/P3/P4 或硬件验收通过。Git 审计子集明确列出排除的本地二进制及可重建快照，不能将该子集冒充独立完整封存包。

原始构建和执行使用新 Runner、ArmToolchain、Unicorn；不执行旧 Python Runner。唯一 C include 路径迁移及每个输入前后摘要有独立绑定。Q1.4-R2 边界保持原故障契约，没有生产行为修改。

HAL、SFDP/Quad/H1/H2、PC 及完整迁移映射仍单独验收。最初 HAL 12 个探针通过但 seal 失败、SFDP/Quad 长路径编译错误记录均保留；它们不计入此核心 PASS，也不以本报告覆盖失败。P4 新旧等价性尚未证明。

本轮没有改生产 C/H、正式工程、旧断言、main 或实板。

后续输入审计发现，本批次有 Python 解释器与 ARM 工具身份，但没有 Unicorn/pyelftools 包文件的运行前后全量字节绑定。1,342 个用例的实际执行结果与封存不变；本批次降为观察证据，正式接受须补齐包输入并使用新 Attempt 重跑，不追认未知的历史包字节。
