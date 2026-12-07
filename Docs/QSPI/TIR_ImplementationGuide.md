# 新测试体系实现与复核说明

本实现以冻结 P0 规范为输入，代码位于 `Tests/QspiMainlineR1/`，唯一正式入口为 `run.py`。P0 设计清单保留原样；实际执行映射、封存与缺口另行交付。以下说明不将尚未闭合的 P4 或未执行的 P6 标成 PASS。

## 实际模块

| 模块 | 输入与职责 | 输出/边界 |
| --- | --- | --- |
| `model.py`、`planner.py`、`case_specs.py` | 类型、CaseSpec、ExpectedUnit/ExpectedLink、依赖图 | 工具启动前冻结完整单元、链接输入与用例集合 |
| `hashes.py`、`snapshot.py` | Git 原字节、生成输入、结构身份、严格 JSON | 文件 SHA256 与 domain/schema/value 结构摘要分别计算 |
| `events.py`、`attempts.py` | 独占日志、分配 Attempt、状态迁移 | 先持久化 Attempt 再启动进程；失败后不拼接旧对象 |
| `process.py`、`runner.py` | Windows Job、进程与统一期限 | 实际命令、退出码、双流、启动/结束与执行身份；不操作 MCU |
| `toolchain.py` | ARMCC、ARMASM、armlink、fromelf | Compile/Assembly/Link 记录及源码、头文件、库、对象、Scatter 来源 |
| `adapters/keil_capture.py`、`keil_build.py` | UV4 Rebuild 与真实子进程树 | 主机 DEBUG_PROCESS 观测、响应文件及临时文件原字节，非板上 Debug |
| `compiler_internal.py` | 编译器内部汇编/部分链接关系 | 不将内部 helper 误记为缺失的用户单元；每次进程 CREATE 有 capture_id |
| `runtime_inputs.py` | Python、实际包、DLL、工具来源 | 调用前复制并绑定，worker 实际导入路径/摘要核验，调用后复核 |
| `adapters/qspi_mock.py`、`qspi_hal.py`、`qspi_diagnostics.py` | 原 QSPI C、HAL 与诊断/PC 测试 | 新适配执行，保留原断言；Mock 与真实 HAL/实板类别分开 |
| `adapters/history.py`、`usb_descriptors.py`、`v3_product.py` | 原 C、原观察器、独立历史覆盖层 | O0/O2、原生 ID、原首错、原 FAIL/ERROR/NOT_RUN 全保留 |
| `native_config_audit.py` | 冻结配置域、每文件配置与实际 argv | 独立重算配置摘要和编译参数；Keil 隐式默认值语义仍有明确限制 |
| `images.py`、`p3_builds.py` | 封存 AXF/HEX/MAP 与实际转换 | 比较完整加载字节、布局、入口、ABI、资源；不以掩码隐藏差异 |
| `compare.py`、`p4_*` | 输入身份、原始 CaseResult、独立旧控制 | 逐项对照；总数相同不构成等价，旧缺执行不能追认 |
| `schema_audit.py`、`evidence.py` | 记录图、完整文件集与哈希 | 不可覆盖 seal、fresh verify、审计子集导出 |
| `verification_cache.py` | 一次验证作用域内的已读原字节 | 只消除同一作用域重复读；结束时完整重核，不信时间戳或跨运行缓存 |

## 冻结与执行顺序

```mermaid
flowchart LR
  G[冻结 Git 原字节与覆盖层] --> I[源码/工具/运行时清单]
  I --> C[CaseSpec 与 ExpectedUnit/Link]
  C --> A[独占分配 BuildAttempt]
  A --> P[Compile 或 Preprocess/Assembly]
  P --> L[Link 全来源闭合]
  L --> X[fromelf / ARM 模拟执行]
  X --> R[规范 CaseResult + 原始双流]
  R --> S[文件集与记录图封存]
  S --> V[独立 fresh verify]
  V --> E[逐例/镜像/新旧对照]
```

真实编译器内部 helper 另有完整来源模型，不凭日志中出现一行 ARMCC 就认定单元完成。Windows PID 可复用，因此树关系采用实际 CREATE 对应的 capture_id，而不是仅按 PID 合并。工具失败、短传输、超时、无终结标记和原生断言失败分别记录。

原生动态断言计数器、静态断言源数量、Python unittest 方法数属于不同口径。没有运行时计数器的用例记录 `null/NOT_RECORDED`；NOT_RUN 不进入 PASS，HAL 链接/初始化超时探针不能替代真实完整事务或实板通信。

## 正式命令族

在独立集成工作树使用以下入口；每次选择新输出目录，具体参数由 `--help` 获取。Git 外的冻结框架运行时必须显式传 `--repo`。

| 命令 | 用途 |
| --- | --- |
| `audit` | 核对冻结生产/工程输入和历史证据原字节 |
| `selftest`、`vertical` | 基础设施故障注入与真实 O0/O2 工具纵向链 |
| `p2-core`、`p2-hal`、`p2-diagnostics` | Q1.1～Q1.4-R2、真实 HAL、SFDP/Quad/H1/H2 软件测试 |
| `p2-h1-supplement` | 显式冻结真实历史AXF输入，独立补充原条件测试，不追认旧skip |
| `p2-pc` | 原 H1/H2 PC 工具方法；不把合成输入称为现场数据 |
| `p2-complete` | 冻结 P0 的 1,511 上下文逐项绑定到规范 CaseResult |
| `p3-product` | 19 个 V3 profile 的独立 main/candidate O0/O2 |
| `p3-history`、`p3-usb` | 历史原生回归及 USB 历史/当前布局双轨 |
| `p3-alias-closure` | 生成有全别名账本的独立规范视图，保留原BLOCKED，不改原执行 |
| `p3-product-compare` | 完整19×O0/O2双侧严格记录与实际输入比较 |
| `p3-coex-firmware` | 只准备并绑定共存HEX/配对CM4与下载范围，绝不下载 |
| `p3-builds` | 正式六构建、独立共存构建、共存 Mock 和封存镜像比较 |
| `p4-reference` | 只作为独立旧 BSP/V3/COEX 控制，执行原入口并透明记录 |
| `p4-history-reference`、`p4-usb-reference` | 原历史/USB 控制，实际捕获嵌套编译与临时头文件 |
| `p4-coex-pc-bridge` | 32个共存Mock与15个PC逻辑方法的独立旧新桥 |
| `p4-p2-bridge`、`p4-v3-bridge`、`p4-history-closure` | 保留缺口的逐项语义、原源码与实际优化对照 |
| `audit-config`、`audit-records` | 配置域及严格 schema/图审计 |
| `package-review`、`verify-review-package`、`restore-review` | 对超大原始日志无损分片并验证重组，独立scope不冒充全封包 |
| `verify`、`report`、`export-review` | 全封包复核、报告与非独立审计子集导出 |

新适配器不调用旧 Runner 来取得产品测试结果。旧 Runner 只在标识明确的 P4 独立控制中执行；不会把这类 raw 控制记录伪装成新体系的 typed 编译链。

## 文件与摘要复核

完整 Run 留在本地，包含全部工具、包、输入、对象、镜像及原始流。Git 审计子集明确标记 `TEXT_REVIEW_SUBSET_NOT_STANDALONE_SEAL`，`review_selection.json` 逐文件列出包含/排除项、原全包清单摘要和本地定位，不能拿子集冒充可独立执行的完整封包。工具、依赖 DLL、编译镜像不提交 Git，原始进程双流虽然扩展名为 `.bin`，仍属于证据。

复核时先重算 `manifest.json` 原字节 SHA256，再核对规范序列化、完整文件集、无路径逃逸/重解析点、逐记录引用与 ExpectedUnit/Link 闭合，最后重新读取完整文件集。原始字节不做换行或编码归一化。新报告清单不纳入自身递归摘要；清单自身另用 sidecar，生成器版本和排除规则必须明确。

P4 结果要同时说明：原断言源是否完整、原观察是否相同、实际工具/包/参数是否一致、旧入口是否真正执行。旧固定 O0 入口没有原生 O2 证据时，新增 O2 仅为覆盖扩展。P5 只能按独立等价结论做非破坏性停用；本轮始终没有物理删除授权。P6 见 `TIR_P6_HardwareAcceptance.md`，现场仍 NOT_RUN。
