# QSPI 主线候选软件回归

当前状态：`PREPARED / NOT_RUN`。本文仅说明新候选的软件检查；原 TIR 总体 `BLOCKED` 和历史失败保持原结论。本入口不下载固件，不访问实板，不改变 Flash 内容。

## 输入和职责

`Tests/QspiAcceptance/run_bsp.py` 接收完整候选 Git SHA，从该提交物化生产源码和 Keil 配置，并核对实际工作目录中的三个 BSP 文件、工程文件与该提交一致。候选版本不会伪装为旧 `3f029257`。

执行器从 Git `745e73cbcf93aeb4e68d0bd4180228e9a5a05006` 导出 `tir/` 和 `fixtures/` 的 Python 原字节；逐文件保存 Git blob、SHA256 和长度，实际执行副本在前后复核。旧工作树的未提交 Python 文件不参与执行。Unicorn、pyelftools、Python 解释器及实际加载模块沿用原字节运行时绑定。

`prepare_candidate.py` 显式准备候选快照、机械 include 重定位和编译参数，不在运行期替换旧引擎函数或修改其全局变量。旧 `3f029257` 仅提供原逐例清单及 COEX 测试来源；`3a5c942d` 提供原 BSP C 断言和 HAL 探针。原测试源码、用例选择器、断言和期望值保持原样。实际 ARMCC 参数、链接记录、逐例终止标记、断言计数、退出码和原始双流保存于独立 Run。

COEX 的原编译/执行函数在新测试辅助文件中静态适配，仅更新模块命名空间和实际候选版本字段；原 C 夹具及 Python 仿真 worker 未改变。候选生产文件不会增加任务、测试 Hook 或诊断专项宏。

## 范围

| 范围 | 每优化级别原用例 | O0/O2 合计 |
| --- | ---: | ---: |
| Q1.1 | 51 | 102 |
| Q1.2 | 516 | 1032 |
| Q1.3 | 48 | 96 |
| Q1.4 | 45 | 90 |
| R2 | 11 | 22 |
| 真实 HAL 链接/门禁/恢复探针 | 6 | 12 |
| 独立 COEX Mock | 16 | 32 |
| SFDP / Quad30 / Quad120 测试覆盖层 | 6 + 11 + 11 | 56 |

上述总计 1,442 个用例上下文是待执行规模，不是已通过结果。核心旧计数基线为每优化级别 326,789 条动态断言；COEX 为每优化级别 385 条。HAL 未建立动态计数器的探针不虚构断言数量。

## 诊断测试剥离

正式 BSP 不含 `QSPI_SFDP_DIAGNOSTIC`、`QSPI_QUAD_ID_DIAGNOSTIC`、`QspiDiagnostic_ReadSfdp` 或 `QspiDiagnostic_ReadQuadId`。历史专项原字节保存在 `Tests/QspiAcceptance/diagnostic_overlay/`，其 `extraction.json` 绑定旧生产来源 SHA、偏移和片段 SHA。

只有 `--suite diagnostics` 在隔离翻译单元中重新插入 Quad 命令片段，并追加两个专项函数；时钟和原诊断头文件通过历史测试 prologue 配置。逆向撤销全部声明覆盖后必须精确恢复本轮候选原字节。测试函数仍与 BSP 静态内部函数处于同一翻译单元，不暴露产品 API，不增加生产 Hook。这些模型结果不代替硬件波形或非均匀数据实板证据。

## 执行入口

```powershell
$qsRepo = 'D:/32/STM32H7/h7_mac_qflash/output/QflashMainlineMerge/worktree'
$qsInfra = 'D:/32/STM32H7/h7_mac_qflash/output/QspiMainlineR1/worktree'
$qsDeps = "$qsInfra/output/QspiMainlineR1Full/deps"
python -B "$qsRepo/Tests/QspiAcceptance/run_bsp.py" `
  --repo $qsRepo --revision <完整候选SHA> `
  --output 'D:/32/STM32H7/h7_mac_qflash/output/QFA' `
  --infrastructure-root $qsInfra --dependencies $qsDeps `
  --suite core --suite hal --suite coex --suite diagnostics `
  --optimization O0 --optimization O2
```

省略 `--suite` 时只执行核心、HAL、COEX。省略优化参数时执行 O0 和 O2。每次使用独立 Run 和 Attempt，不覆盖旧失败或旧封存。正式构建与加载镜像等价性由独立构建审计负责；本报告不将链接器含 Unknown 的数字宣称为完整栈上界，也不重复完整 V3/历史矩阵。

## 本轮执行记录

待候选源码提交后实际执行并填写。当前只有新入口 AST 解析及 `--help` 检查通过，不能据此宣称 BSP 回归通过。
