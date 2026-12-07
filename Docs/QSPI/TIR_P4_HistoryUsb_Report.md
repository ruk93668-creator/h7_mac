# P4 History / USB：原生对照与逐例证据闭合

状态：`NOT_VERIFIED`。本报告提供完整逐例对照、原断言保留证据及重新执行的原入口观察，不宣称完整输入等价或历史回归全通过。实板 `NOT_RUN`。

## 冻结输入与执行

- 产品 main：`ad559e33c7bb9985be1f5d968069dd32b50ab237`。
- 产品 candidate / 同一份历史测试覆盖层：`3f02925785c0dfda3fadbd155b01abcf46fd0e32`。
- 严格 typed H2/U2 框架：`74f5efc1d670760c674deec8c2ab165a71d110d3`。
- 原入口控制框架：`6d10e4a8937f68d03c0f67e5baa3d960a4371f5b`。
- 本次逐例报告生成框架：`bc63166c12cdb117655d8b5a91aabe66f157bc34`。

所有控制均经 `Tests/QspiMainlineR1/run.py` 新入口调用。History 原封不动执行 `Tests/QspiFlashQ1/Integration/run_history.py`；USB 原封不动执行支持显式 `--optimization` / `--dependency-profile` 的 F01 `run_tests.py`，以及它真实启动的嵌套 Core 子进程。没有执行字符串替换后的旧 Runner，没有修改任何旧断言或生产源。

原入口进程由 Windows 调试观察器记录真实 PID、argv、工具原字节 SHA、stdout/stderr 和退出码。所有控制树的生产输入、同一测试覆盖层、Python / Unicorn / pyelftools 原字节及实际导入路径都有执行前后的绑定。运行前的 `subprocess.Popen` 审计还保留了原测试产生的临时负例头文件；这是显式 Include 根的超集捕获，不冒充编译器真实头文件依赖表。

## 本次重新独立验证的封存包

|包|本机原始目录（TIR 根下）|文件 / 记录|Manifest SHA-256|
|---|---|---|---|
|严格 History|`H2/p3h-fbcef61c1b574bf6`|6185 / 908|`0cf5b8bcdeab894ffa613a15187dd05e8abd32c39253e718aa04fd4c6fd6261f`|
|严格 USB|`U2/p3u-2f9fcbd636434e3f`|5924 / 620|`1764bd4a179471558b92c1986201be63d679a8e2d9e9cc63eea9ec80f897ca3f`|
|原 History 控制|`RH2/rh-bc0ccaf2e11f4d50`|4505 / 1|`2ad9a167b605fa682b1efe427666060652ef23322ae892d67b1919361424eeb5`|
|原 USB 控制|`RU2/ru-2e86596c687e4d5b`|5055 / 8|`4146f793c79f0cb23fa3bc84aff95dba7a3490cd06c1e3d1392877ed1d0acadd`|

TIR 根：`C:/Users/29062/.codex/visualizations/2026/11/21/01a1fcf5-07d2-7c73-a084-675937fec051/TIR`。完整封存包留在本机；Git 审计子集不能替代包含工具、依赖和镜像原字节的完整包。

本轮从 `9ffcd65a905f53a84529d4293971b3384bdbda82` 冻结框架，通过正式 `export-review --metadata-only` 生成两个 Git 审计子集。History 位于 `Tests/QspiMainlineR1/evidence/p4/history_reference`，含 93 个原字节文件、5,376,112 B，`review_selection.json` SHA-256 为 `8b9f28467813db207190d9ca1e2dcc16fde7b03062d05d9602d2bdd680eb7c61`；USB 位于 `Tests/QspiMainlineR1/evidence/p4/usb_reference`，含 202 个原字节文件、9,524,503 B，selection SHA-256 为 `5ee4a4b186e62253955194eb09967d5498068635af08a5e120439b864a9b397f`。这两个文件数量与字节数均不含新增的 selection 文件本身。

导出后逐项重新核对 included 原字节 SHA，且确认没有任何文件处在已声明的 product / driver 快照根或运行包原字节集合内。`trees/*.snapshot.json`、`driver.snapshot.json` 等声明仍保留用于重建来源。原始 stdout/stderr、旧入口日志和命令响应文件保留；本机工具、AXF 和生产快照不提交。每个 selection 明确标为 `TEXT_REVIEW_SUBSET_NOT_STANDALONE_SEAL`，不能在远端把子集当成完整封存包。

## 1020 条对照结果

完整机器可读行、原始观察、各行原归档路径与 SHA、native ID、重复名称的 ordinal、CaseSpec、实际 CaseResult 引用、AST 保留证明及原因均位于：

`Tests/QspiMainlineR1/evidence/p4/history_usb_closure/P4_HistoryUsb_PerCaseMapping.json`

完整逐例表位于同目录 `P4_HistoryUsb_Closure.md`。共 1020 条唯一映射，不以总数相同替代逐例证明。

|新严格结果|数量|
|---|---:|
|PASS|628|
|FAIL|230|
|TIMEOUT|2|
|NOT_RUN|160|

- 旧归档存在有效原生观察的 860 行，共享原生字段逐项一致；160 条 USB 历史配置没有执行断言。
- 两个新旧状态差异均为 FIFO O0 native case 5：旧归档 `passed=false / FAIL` 没有完成标记与断言来源证明；新运行耗尽指令预算，无完成标记，保留 `TIMEOUT / INCOMPLETE`。不能把它算为明确断言失败，也没有隐藏原始 false。
- 本轮重新执行原入口后，542 条可执行原生观察的共享字段全部一致。318 条 SDRAM/DCMI O2 原入口不支持，因此原入口侧明确 `NOT_RUN`；160 条 USB 历史配置继续保留编译/链接阻塞。未将这些行计入原入口 PASS。
- 原断言与测试来源形成 13 个去重源证明。FIFO / USB Core 的原 C 字节完整相同；SDRAM 检查和负例判据、DCMI 整体观察循环、USB 的 32 个 Python 测试方法及 8 个 Core 观察场景通过原 AST 保留校验。源摘要与严格运行实际发布的断言 Artifact 逐项绑定。

## 原入口的实际优化链

History 控制的 92 个工具进程、44 条 ARMCC 调用完整捕获；44 条 ARMCC 调用与运行前审计逐项匹配，12 份临时头文件保留原字节。36 条含 `-O0`，2 条含 `-O2`，另 6 条为版本查询。SDRAM/DCMI 原入口硬编码 O0；仅 FIFO 的原 Integration 入口原生运行 O0/O2。原生 O2 不支持项如实保留。

USB 的两侧 × 两种优化 × 两种依赖配置共 8 次原生入口调用，捕获 200 个工具进程、84 条 ARMCC 调用；84 条 argv 与运行前审计逐项匹配。每次 historical 为 7 条相应优化的实际编译与 2 条版本查询；每次 current-layout 为 10 条实际编译与 2 条版本查询。所有真正编译均使用该次指定 O0/O2，嵌套 Core 也相同。8 次旧入口退出码均为 1，原失败没有因新框架被掩盖。

USB historical 的 32 个 descriptor 用例因 `video_config.h` 缺失而 `NOT_RUN`，8 个 Core 用例因未链接四个 `Platform_Sync*` 符号而 `NOT_RUN`。current-layout 保留双方相同的 30/32 descriptor 通过、2 个历史期望失败及 8/8 Core 通过。没有修改旧帧率断言使其迁就产品参数。

## 等价边界和保留记录

以下差异明确列入每个逐例包的总体契约，仍需独立审批，不能宣称自动完整等价：

1. 新工具链增加依赖与 Map 诊断参数。
2. FIFO 原生成 wrapper 使用绝对 C include；新 wrapper 使用原 C 文件名及显式 fixture Include 根，原 C 字节相同。
3. FIFO 原 candidate 从 Keil 选项带入 QSPI HAL preinclude；新 History 使用公共冻结 main Include 配置。
4. SDRAM/DCMI 原生 O2 不受原入口支持，新 O2 属于新增覆盖。

先前未绑定运行库、未 typed CaseSpec、Windows 字符串 argv 观察缺口，以及候选顶层 RTE 路径选择错误的批次都保留在原目录，不能被本轮结果追认。旧归档缺少完整工具/依赖身份时只作为观察。不存在任何生产修改、断言放宽、硬件动作或旧证据删除。

生成报告的原字节摘要保存在同目录 `sha256.json`；清单不包含自身。
