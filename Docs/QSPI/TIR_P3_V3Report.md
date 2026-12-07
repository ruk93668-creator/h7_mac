# TIR P3 — V3 原生软件矩阵与 alias 出版闭合

本专项已实际执行同一冻结框架下 main/candidate 各 19 个 profile × O0/O2。每侧 656 个原生用例为 652 PASS、4 FAIL；四个 FAIL 如实保留。未执行实板操作。

当前交付为 `NEEDS_FIX / WAITING_INDEPENDENT_REVIEW`：原比较清单的重复逻辑身份仍保留规范缺口；显式派生视图的输入与观察证明已经闭合，不追认原清单合格。

## 冻结输入与执行身份

- main：`ad559e33c7bb9985be1f5d968069dd32b50ab237`。
- candidate：`3f02925785c0dfda3fadbd155b01abcf46fd0e32`。
- 实际测试框架：`19584995091b3b59eedf96609572cee4dbbdf231`。
- 仅出版修复和派生比较框架：`ad4bcb4b699951c2cb727391e49e34fcf98da0f0`。
- 原 C、原断言、原 Python 观察器 AST 保留；生产源码、正式 Keil 工程和原两侧封包未修改。
- 同一 `1958499` 冻结框架下，本轮最终矩阵每侧执行一次；更早观察、中断或失败批次保留，未计入本轮 656。alias 闭合没有重新编译、运行 C 用例或创建新的 CaseResult。

## 全部 profile 的实际结果

下表为原生用例数，不是断言数量。P/F 分别表示实际 PASS/FAIL。

|profile|每优化用例|main O0|main O2|candidate O0|candidate O2|
|---|---:|---|---|---|---|
|product|129|128P/1F|128P/1F|128P/1F|128P/1F|
|raw|8|8P|8P|8P|8P|
|media_lease|35|35P|35P|35P|35P|
|dispatcher|2|2P|2P|2P|2P|
|storage_fs|2|2P|2P|2P|2P|
|uvc_reader|11|11P|11P|11P|11P|
|usb_trace|2|2P|2P|2P|2P|
|history_startup|73|72P/1F|72P/1F|72P/1F|72P/1F|
|history_raw|8|8P|8P|8P|8P|
|history_joint|6|6P|6P|6P|6P|
|history_record|2|2P|2P|2P|2P|
|camera_smoke|5|5P|5P|5P|5P|
|camera_repeat|2|2P|2P|2P|2P|
|usb_smoke|12|12P|12P|12P|12P|
|usb_repeat|11|11P|11P|11P|11P|
|usb_recovery|10|10P|10P|10P|10P|
|storage_smoke|5|5P|5P|5P|5P|
|storage_repeat|2|2P|2P|2P|2P|
|storage_recovery|3|3P|3P|3P|3P|

- 两侧各 1616 个根 ARMCC 编译记录、38 个最终 Link 记录。无编译/链接 ERROR、无新 ERROR/NOT_RUN 测试结果。
- 每侧 104 个用例记录 EXECUTED_COUNTER，原始计数合计 13,820；另 552 个用例为 NOT_RECORDED，没有估算断言数。
- 每侧 native 夹具存在 4 个 Warning：原 `MediaLease/media_lease_test.c:541` 的 #111-D unreachable statement，在 Lease/Dispatcher 的 O0/O2 各出现一次。保留原 stderr；没有修改旧代码消警。
- 正式 Keil Rebuild 的 0 Error/0 Warning 证据由 `TIR_P3_BuildReport.md` 单独记录，不能把本 native 告警省略。

## 保留的基线失败

|profile|native ID|优化|原失败行|main/candidate|
|---|---:|---|---:|---|
|product|143|O0/O2|3877|均 FAIL|
|history_startup|31|O0/O2|4990|均 FAIL|

上述记录没有删除、改名、跳过、修改断言或计入 PASS。两侧观察相同仅说明所选输入下结果一致。

## 原比较与显式派生视图

原始严格比较为 BLOCKED：11 个 cell PASS、2 个 NOT_VERIFIED、25 个 BLOCKED。原因是 50 个 side-cell 的输入清单重复收集 4 个生成观察器逻辑路径，共 200 组；每组 role/length/SHA 与实际字节相同，但物理 alias 路径不同。严格比较器正确拒绝重复逻辑身份，原 BLOCKED 文件完整保留。

限定修复只在出版元数据中增加规范化和独立 ledger。只有逻辑路径、角色、长度、SHA 和实际字节全部一致，且物理来源不同，才合并 alias；角色、内容、长度冲突或篡改均拒绝。6 个新增正反检查通过。所有 alias 来源与原完整清单 SHA 均保留。

新派生根使用原封包的真实字节构造唯一身份视图；CaseResult 仍绑定原封包。严格比较器未修改。派生结果为 34 PASS / 4 NOT_VERIFIED，输入证明错误、CaseResult 证明错误、观察差异均为 0，coverage_complete=true、outcome_equivalence=true。四个 NOT_VERIFIED 对应保留的基线失败。派生根完整性通过不表示测试全部通过，也不追认原清单规范合格。

两侧原观察结构摘要均为 `6e306ee986f17bb08ec504ab62988e1752b5ea5254b0de1e2b2c2d1ff4966b91`。原 1616 份编译记录的 C 源、实际 argv、编译器、ExpectedUnit、依赖及原 656 份 CaseResult 身份另有独立摘要；源封包在闭合前后均 fresh verify。

出版修复前后，执行阶段 AST SHA 均为 `c5bdc3e906557d9c7d88971aa3e03a6ae3c89c4fd6136c3b063f43637a6cf0b7`；`v3_support.py` 原字节相同，SHA 为 `ad26a2ac6631a5799e126ee8c2c4ba8a74a9112d2b130ebf5cfdb565bfff608f`。整 adapter 文件 SHA 确实变化，没有把局部 AST 等价称作整文件相同。

## 实际配置闭合与范围限制

独立审计器对两侧各 1616 个实际根 ARMCC argv 验证完整 flag 顺序、逐源 override、源映射、ExpectedUnit UID 和配置摘要，均 PASS。原全配置摘要域没有放宽。优化仅先选择唯一实际源，再重算完整 UID；main 优化前后全部 1616 个审计单元结果完全相同。停止的旧 candidate 只读审计保留 NOT_RUN 记录，不计 PASS。

原 native ProcessRecord 明确为 ROOT_ONLY / POLLED_INCOMPLETE。每侧 214 个编译 job 还观察到 ARMASM/armlink 子进程，另外 1402 个只有 armcc/conhost；原运行没有这些内部子命令的完整 argv。该覆盖保持 NOT_VERIFIED，不能用 Keil 的完整内部 helper 捕获追认 native 原记录。这不改变根 ARMCC argv 的窄范围审计结论。

旧框架与新框架的全 V3 等价另见独立 P4 逐例映射；旧入口未运行或编译失败仍保留 NOT_RUN/BLOCKED。这里的 main/candidate 派生视图等价不代替该结论。

## 原始封包、审计子集与摘要

|内容|原完整 manifest SHA256|Git 审计子集|
|---|---|---|
|v3_main|`28c07435f9dd1a35966c1fe0ae66400373871e8cb2ca7740ddfa4d91529bdfce`|`Tests/QspiMainlineR1/evidence/p3/v3_main_chunked`|
|v3_candidate|`e144c044273f8832e21a56fc19c239980077ec5b585a2cb730ab85d3edcb0106`|`Tests/QspiMainlineR1/evidence/p3/v3_candidate_chunked`|
|v3_alias_derived|`7e66f8d31fe90bea8f4b1372b02d466584576bd2f8f7b7464b72b73b30d73f97`|`Tests/QspiMainlineR1/evidence/p3/v3_alias_derived`|

- 所有导出由正式 `export-review --metadata-only` 生成，`review_selection.json` 明确标为非独立完整封包。原始 stdout/stderr 保留；声明的产品/历史快照、工具、包、固件和编译二进制不纳入 Git 审计子集。
- main/candidate 每份保留 3536 条原双流，已按声明根及工具文件再次扫描，载荷泄漏为 0。原本机完整封包全部保留。
- `Tests/QspiMainlineR1/evidence/p3/v3_analysis/SHA256SUMS.json` 绑定原 BLOCKED、重复分析、出版证明、原生配置审计、告警统计和未验证子命令范围清单。
- 所有硬件项目为 NOT_RUN；没有下载、外部 Flash 访问、故障注入、擦写、Flash Reset 或 main 合并。


## 大原始日志的无损 Git 交付

原两份 metadata 导出的 journal/events.jsonl 分别为 129,449,845 / 129,501,986 B，超过 GitHub 单文件上限。原目录完整移至忽略的 output/QspiMainlineR1/ReviewSubsetObservation_V3_20261207/，没有删除日志或修改源封包。移动前已核验 source/target 均位于工作树、source 无重解析点、Git 未跟踪；移动后文件数与 selection SHA 不变。

正式 package-review 从原 metadata 子集生成独立 Git 包，未改变 export 选择规则。每侧 journal 以 32 MiB 原字节分为 4 片，其余文件直接复制；package_manifest.json 保存 index、offset、长度、逐片 SHA 和整文件 SHA，原 source_review_selection.json 原字节保留。没有截断、重新编码或改写 JSONL。每包 9,624 文件，最大 33,554,432 B；整个 evidence 树没有 >=100 MiB 文件。

|包|package manifest SHA256|还原|
|---|---|---|
|main|`a64369c68f8005a1527b3e325f6b5176a0ba621ab189d612d476a912ea753850`|9619 文件 PASS|
|candidate|`685d6ad0a7cc4d3aa58a300d9b96a4b6d57e175d6960ee97280bf3c217f692dc`|9619 文件 PASS|

正式 restore-review 在新 output 目录恢复全部 metadata 文件；包在恢复前后再次 verify。每侧完整 129 MB journal 已与原文件进行流式逐字节比较，原 selection 也逐字节相同。整文件 hash 与所有 selected 文件 hash 均复核；原记录、失败和完整日志均保留。10 个新增包装测试覆盖 UTF8 跨片、篡改、漏片、乱序、offset 重叠、路径逃逸及源选择锚错误。

复现入口使用冻结 b8dfd4b1447287e9daf725112859485a3dd9fc2c 的正式 run.py：

```text
run.py restore-review <v3_main_chunked 或 v3_candidate_chunked> --expected-manifest-sha256 <上表 SHA> --output <新的独立目录>
```

恢复后仍只是原 metadata 审计子集，不是完整本机源封包；工具、固件、产品快照仍按原 selection 排除。

等待 GPT 独立审核，不自行宣布 P3 或全部基础设施 Closure PASS。
