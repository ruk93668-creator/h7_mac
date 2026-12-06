# TIR-P0：独立测试与证据架构设计

状态：DESIGN_REVIEW_PENDING。仅设计，未创建 Runner、Adapter 或执行 P1。

冻结输入：`codex/qspi-mainline-integration@c2bbe8c4fdaa38b23e7044bc3427bd9d4e50618e`；main 对照：`ad559e33c7bb9985be1f5d968069dd32b50ab237`。本设计不修改生产 BSP、正式工程、测试断言或旧证据。

P0-R1 Architecture Closure 基线：`1584c5059f018559ac538d01eec5efe1a78c893f`。本次只补充第 10–13 节契约及相关接口引用，不实现基础设施；新增契约尚待 GPT 独立审核。

## 1. 边界与原则

测试体系独立于 `Tests/QspiFlashQ1/Integration/`。旧框架是待迁移的证据和测试资产，不再作为新 Runner 的运行依赖。不把 Python `import` 当作无副作用操作：现有脚本有模块顶层编译行为，新模块导入不得启动工具、创建输出或访问板卡。

产品源码、测试源码、历史适配层、编译环境分别冻结。main 与 candidate 使用相同的测试、断言、适配层、工具和优化策略，只有声明的产品输入可以不同。历史诊断 BSP 包装层及 BoardProfiles 补丁属于独立 profile，不能把其结果表述成正式产品源码的原样执行。

主线没有 QSPI BSP，不能伪造 main 的 QSPI API 测试 PASS。QSPI 专项比较冻结 QSPI 输入与迁移候选；main/candidate 产品共存、历史模块和加载镜像比较使用 main 基线。矩阵显式记录两类比较对象，缺失能力记为 NOT_APPLICABLE，不补造实现。

## 2. 拟议目录图

以下全部是未来目录设计，本轮没有实现这些文件。

```text
Tests/QspiMainlineR1/
  README.md
  plans/
    r1.json                       # 冻结版本、profile、矩阵、预期覆盖
    known_failures.json            # 已知失败指纹；不改写实际状态
  schemas/
    plan.schema.json
    event.schema.json
    result.schema.json
    manifest.schema.json
  tir/
    cli.py                        # 入口，导入无副作用
    planner.py                    # 展开并验证矩阵与依赖 DAG
    snapshot.py                   # 物化冻结输入，验证允许的覆盖层
    model.py                      # 类型、版本、状态与不变量
    runner.py                     # 调度、超时、取消、最终收束
    process.py                    # 唯一子进程入口、进程树日志
    toolchain.py                  # 编译/链接代理及优化策略核验
    adapters/
      base.py                     # 纯接口
      qspi_mock.py                # QSPI 原有场景与原断言
      qspi_hal.py                 # 真实 HAL 独立链接与模型运行
      coexistence.py              # 独立空闲共存
      v3_product.py               # 无 BoardProfiles 补丁
      v3_legacy.py                # 隔离历史补丁，单独绑定
      fifo.py
      sdram.py
      dcmi.py
      usb_descriptors.py          # 父进程与 Core 子进程
      pc_tools.py
      keil_build.py               # 构建，不调用下载工具
    compare.py                    # 逐用例、逐镜像对比
    hashes.py                     # 内容索引与验证
    evidence.py                   # 封存证据
    report.py                     # 仅从已验证证据生成报告
  tests/                          # 基础设施自身单元测试，独立于产品断言
```

输出另放 `output/QspiMainlineR1/<run_id>/`，不写源测试目录。输出分为 `inputs/`、`journal/`、`processes/`、`artifacts/`、`results/`、`report/` 和 `manifest.json`。H1/H2 原始现场归档不迁移至临时输出目录。

## 3. 模块 API 与依赖

下列为接口契约，非已实现 API。

| 模块 / API | 输入 | 输出与失败约束 |
| --- | --- | --- |
| `planner.expand(plan)` | schema 验证后的版本化计划 | 排序后的 Cell 与依赖 DAG；重复 ID、未知 profile、缺失能力直接 PLAN_ERROR |
| `snapshot.materialize(input_set)` | 完整提交、显式 overlay 清单与 SHA256 | 只读产品/测试快照与 InputManifest；拒绝工作区隐含覆盖、未声明路径变更 |
| `toolchain.identify(config)` | 工具绝对路径与许可环境引用 | exe SHA256、版本原始输出、宿主/Python/依赖版本；不保存凭据 |
| `adapter.discover(input_set, profile)` | 已验证测试源码 | CaseSpec 列表及源位置；不运行编译器，不从旧 PASS 数反推计划 |
| `adapter.prepare(cell, workspace)` | Cell、固定断言与依赖 | BuildSpec 与产物期望；包含头文件路径、宏、预包含、Scatter、入口与指令预算 |
| `process.spawn(spec, parent_id)` | argv 数组、cwd、受控环境、期限 | ProcessRecord 与原始 stdout/stderr；禁止 shell 拼接，必须等待并回收子进程树 |
| `toolchain.compile(spec, context)` | 不可变 CompileSpec | CompileRecord 与目标文件；优化冲突或未申报源文件使证据 INVALID |
| `toolchain.assemble(spec, context)` | AssemblySpec、ExpectedUnit、实际汇编及预处理输入 | AssemblyRecord 与对象文件；汇编优化等级标为 NOT_APPLICABLE，不计入 C 的 O0/O2 覆盖 |
| `toolchain.link(spec, context)` | LinkSpec、同一 BuildAttempt 内成功且验证有效的 CompileRecord/AssemblyRecord 及其对象；外部对象/库的完整 provenance 与文件摘要、实际库成员；Scatter/包含文件、入口、响应文件及有序输入绑定 | LinkRecord；逐项核对 ExpectedLink、生产者与实际输入字节。外部输入须为冻结计划显式声明，不伪造本次编译/汇编记录；任何来源不明、跨 attempt 偷用内部对象或缺少实际命令均 INVALID，不把链接失败映射成用例 FAIL |
| `keil_build.rebuild(spec, context)` | 冻结工程、Target、模式、工具链、独立输出目录 | KeilBuildRecord，引用全部编译/链接记录；UV4 退出 0 不能替代完整性及零警告证明 |
| `adapter.execute(context)` | 已链接镜像、CaseSpec、统一期限 | 每例 CaseResult；未到达结束标记不算 PASS |
| `adapter.collect(context)` | 已完成的进程与产物 | 原始输出到规范记录的映射，保留源 JSON 与解析器版本 |
| `compare.cells(left, right, policy)` | 完整且验证有效的两侧结果 | 等价性、新增失败、覆盖缺口、输入差异；不根据汇总 PASS 数判等 |
| `evidence.seal(run)` | 关闭写入的产物与完整事件流 | 不可变 manifest 与独立 digest；缺文件、重复路径、未结束进程使封存失败 |
| `hashes.verify(package)` | manifest、根 digest、实际文件 | 逐字节验证报告；拒绝漏列、多列、内容不匹配及越界路径 |
| `report.render(verified_run)` | 验证报告与规范结果 | 人类报告、机器摘要；不重新执行测试或依据旧 Markdown 补结果 |

依赖顺序：Plan → Snapshot / Toolchain → Discover → Prepare（冻结 BuildSpec、ExpectedUnit/ExpectedLink）→ 分配并持久化 BuildAttempt → 按单元分支执行 `C 源 → Compile → 对象`、`汇编源 → 必要时 Preprocess → Assemble → 对象`，并验证显式外部输入来源 → 所有必需输入有效后 Link → Execute → Collect → Compare → Seal / Verify → Report。Compile 与 Preprocess/Assemble 是可独立调度的对象生产分支，不要求所有汇编先经过 C 编译；预处理产物不是可链接对象。Link 必须等待其 ExpectedLink 声明的所有分支及外部输入就绪；前置失败时链接/用例记 NOT_RUN 并保留阻塞原因，object-only 计划按第 14 节处理。架构自测验证各边界；比较和报告不得反向调用执行模块。第 16 节定义 attempt 的产生与归属。

## 4. 统一数据模型

所有 JSON 使用 UTF-8、显式 schema_version。ID 不能来自临时绝对路径或执行时长。

```text
CaseSpec:
  suite_id, case_id, display_name, test_revision, test_path, source_line,
  assertion_sources[], profile, required_capabilities[], expected_terminal_marker

Cell:
  cell_id = suite/profile/variant/optimization
  variant, product_revision, test_revision, overlay_set_id,
  optimization_requested, compiler_policy_id, case_ids[], deadline_ms

InputManifest:
  product_files[], test_files[], adapter_files[], generated_sources[],
  project_inputs[], actual_dependency_files[], toolchain, environment_allowlist
  # 每项均有 path、size、SHA256、来源提交/blob 或确定的生成规则及生成器 SHA

ProcessRecord:
  process_id, parent_process_id, cell_id, role,
  argv[], cwd, allowed_environment, executable_sha256,
  utc_started, monotonic_started, monotonic_elapsed,
  exit_code, termination_reason, stdout_artifact, stderr_artifact

CompileRecord:
  process_id, translation_unit, dependency_manifest_id, compiler_sha256,
  requested_optimization, observed_optimization, argv[], response_files[],
  exit_code, output_artifacts[], validation_status

CaseResult:
  cell_id, case_id, lifecycle, status, cause_stage,
  assertion_count: integer | null, assertion_count_kind,
  first_failure, exit_observation, terminal_marker_seen,
  raw_artifact_refs[], process_ids[], compile_record_ids[], assembly_record_ids[], link_record_ids[],
  build_record_id: id | null

Comparison:
  left_cell_id, right_cell_id, input_compatibility,
  case_pairs[], outcome_equivalence, new_failures[], missing_cases[],
  known_failure_matches[], coverage_verdict, image_byte_comparison
```

`assertion_count_kind` 为 EXECUTED_COUNTER、STATIC_SITES 或 NOT_RECORDED。只有第一种参与运行时断言总数；部分 UDP 子路径有计数而同一 suite 其他例没有，不能以部分和冒充整套计数。Python unittest 方法数、C `assert` 源码数量、失败行号都不是运行时断言数。

## 5. 状态与统计

状态至少分两层：构建/执行的生命周期和用例结果。suite 的编译失败不是 32 个断言 FAIL。

| 状态 | 含义 | 统计规则 |
| --- | --- | --- |
| PASS | 到达结束标记、返回与断言均满足、证据完整 | 可计成功用例 |
| FAIL | 实际执行后产品/协议断言失败 | 保留原断言、失配值和源位置 |
| ERROR | 工具、模拟器、解析、缺依赖等执行环境错误 | 指明 COMPILE / LINK / EMULATE / PARSE，不与 FAIL 混算 |
| NOT_RUN | 已发现但因前置错误、取消或依赖阻塞未执行 | 明确原因及阻塞记录，不计 PASS |
| TIMEOUT | 编译、进程或模拟执行期限耗尽 | 独立原因，不能当作正常返回或预期产品超时 |
| NOT_APPLICABLE | 经计划批准的能力不适用 | main 没有 QSPI API 等；不从分母静默删除 |
| INVALID | 输入不一致、优化未经证明、hash/进程记录缺失 | 不可出具对应覆盖结论 |

退出码另外记录；suite 退出 1 可以来自断言 FAIL、编译 ERROR 或历史脚本统计错误，不直接映射为所有用例 FAIL。发现数 = PASS + FAIL + ERROR + NOT_RUN + TIMEOUT + NOT_APPLICABLE + INVALID（每例唯一最终状态）；构建错误只在构建层记录一次，受阻用例记 NOT_RUN，避免重复统计。

已知失败采用源版本、case ID、优化、失配/错误指纹匹配。命中后实际状态仍为 FAIL/ERROR，另加 `known_baseline=true`。两侧失败相同只能得到 EQUIVALENT_WITH_FAILURES；不能产生 FULL_PASS。编译/链接受阻得到 INCOMPLETE_COVERAGE。新增失败、缺例、失败指纹变化分别列出。

## 6. 嵌套进程与优化传播

根 Runner 的 O0/O2 是请求，不是证明。每个会编译的入口必须显式接收配置，子入口通过 argv `--optimization O2 --context <id>` 接收同一策略；父子 PID/逻辑 process_id 绑定到同一 Cell。优先使用 `sys.executable`，不依赖 PATH 中另一份 Python。

统一 Adapter 不执行 `read_text().replace('-O0',...)`、`exec(compile(...))` 或动态修改别的模块 `cc` 来宣称覆盖。旧入口没有参数接口时：P0 标记现状；P1 审核后新增显式 Adapter 或只修改测试驱动的参数边界，保留测试 C/H 与断言 SHA。未改造前 O2 为 UNSUPPORTED_CONFIG / NOT_RUN，不沿用旧文件夹标签。

所有真实编译由编译代理启动。代理记录 exe、版本、argv、响应文件原始字节、预处理宏、include/preinclude 和实际依赖文件 hash。对嵌套脚本约定：编译器路径必须注入代理路径，不能再次硬编码 armcc；无法控制或观察的入口不准纳入优化覆盖。Keil 构建的实际命令需通过完整 build batch/log 与对象映射采集，不能把 GUI Target 的配置值当作全部 translation unit 的实际等级。

每个 Cell 必须验证：所有声明的 C translation unit 均有成功或失败的真实 CompileRecord；每条编译命令只有一个有效优化值，响应文件也展开核验；所有 nested compiler 都能追溯父进程；旧产物不复用为本次编译；链接输入来自本 Cell 对象。工具 `--vsn` 不算编译。汇总同时列 declared / attempted / successful / optimization_verified，编译失败可以证明参数传递，但不能证明该用例执行覆盖。

USB 是首个贯穿用例：父 descriptor Adapter 与 Core 子 Adapter 都记录实际命令，分别区分 historical 与 current-layout 依赖 profile。F-01 已修复的显式传参思想必须迁移，不能把旧 Closure 内存替换恢复为正式机制。

## 7. 一致输入与比较

冻结完整 Git SHA，禁止从 live ROOT 静默复制 FILES。测试与适配器来自独立审定的同一提交，即使产品 baseline 缺少新 Runner，也通过同一套只读测试输入物化。每个 overlay 列出 before/after SHA、用途与白名单；两个变体使用同一规则。若旧 layout 必须重定位，保留独立生成文件与映射，不修改断言；非机械变更重新审核。

project-derived IncludePath 只是输入的一部分，还需绑定宏、预包含、逐文件/组设置、链接配置、RTE 与工具链。实际编译依赖是覆盖证明，宽泛的全目录 SHA 是补充证据，两者并存。模拟器依赖 unicorn/pyelftools、内存映射、指令限额、栈、返回标记和 stub 均入输入清单。

逐例比较使用 `(suite_id, profile, case_id, optimization)`，对故障行、错误码、完成长度、首错、清理状态和关键寄存器按 suite schema 比较。路径/时间仅在声明的非语义字段规范化，保存原值与规范化规则；禁止对整段 JSON 做全局字符串替换后宣称语义相等。

正式 JPEG、Raw、CM4 加载镜像以 ELF/Intel HEX 地址→字节集合比较，同时验证 HEX 校验和、重复/冲突记录、实际段范围；AXF 的调试路径或时间戳不同不等于加载字节不同。比较结果与工具自身文件 SHA 都保存。不得由本工具下载镜像。

## 8. 不覆盖的证据管理

run_id 在构建前由计划/input digest、唯一运行标识与时间组成并分配；它是 BuildAttempt 的父命名空间，不依赖尚未产生的 attempt_id，目录创建要求不存在。事件流 append-only，每次进程开始/结束立即落盘，异常时仍有部分日志；最终报告只能由封存后的记录产生。stdout/stderr 分开按原始字节保存，编码作为元数据；显示用 UTF-8 文本另存，不改写历史 GB18030 原日志。

文件内容可用 SHA256 内容寻址减少副本。manifest 中路径、大小、hash、角色、producer、process_id、input_set_id 显式绑定；不只列一串孤立的 digest。manifest 不把自身纳入自身 hash，封存后生成独立 `manifest.sha256`；SHA 清单不是签名，不能声称拥有来源认证能力。

封存验证包括丢失/额外文件、摘要失配、路径穿越、重复 ID、悬空引用、未结束子进程和结果分母不守恒。保留原始失败证据，不用新摘要覆盖旧摘要。旧证据迁移时同时保存旧 manifest 的原始字节和验证结果；旧清单没有列出自身是正常现象，未列的其他文件必须解释。

## 9. P1 准入及基础设施自测要求

本轮只交设计。P1 必须另获审核批准，先在新目录实现最小 vertical slice，再扩展 Adapter，不能继续在旧框架上叠补丁。

P1 首批自测应证明：嵌套子进程 O2 漏传会被拒绝；响应文件隐藏 O0 会被发现；编译失败不产生 PASS；模拟器未到结束标记/指令耗尽不产生 PASS；计数器缺失为 null；双方同样 FAIL 不等于 PASS；失去子日志/篡改文件使证据 INVALID；旧 run 不能被覆盖；生产/断言变更能被白名单阻断；main 缺少 QSPI 不被伪造；历史 profile 与 product profile 不混淆。

迁移完成标准：本轮盘点所有实际调用入口和 case 都有 Adapter 归属；原用例/断言完整保留；四组输入 main/candidate × O0/O2 实际命令可核对；QSPI 独立输入比较另列；JPEG/Raw/CM4 构建及加载字节对照完整；所有历史 FAIL/ERROR 原样保留并分类。达到覆盖等价并通过独立审核后，才可依据 RetirementManifest 对旧执行入口及重复生成产物提出下一次清理申请。

H1/H2 现场验证、实板故障注入、下载准入、生产功能验收均不由软件 Runner 自动放行。本设计不启动任何实板操作。

## 10. P0-R1：LinkRecord 与 KeilBuildRecord

本节为第 3–4 节的补充。所有记录包含 `schema_version`、唯一 `record_id`、`cell_id`、`input_set_id`；引用必须解析到同一封存包中的具体记录和原始文件。真实链接即使失败也发布记录；未启动链接发布 NOT_RUN 原因，禁止从旧 AXF 推断已完成链接。

```text
LinkRecord:
  schema_version, record_id, cell_id, input_set_id, process_id,
  linker: {logical_tool_id, executable_artifact, sha256, version_artifact},
  argv_raw[], cwd_raw, response_files[], effective_argv[],
  ordered_inputs[]: {kind, logical_path, artifact_ref, sha256,
                    producer_kind: COMPILE | ASSEMBLE | EXTERNAL,
                    producer_record_id | external_provenance},
  resolved_libraries[]: {logical_path, artifact_ref, sha256, selected_members[]},
  scatter: {artifact_ref, sha256, included_files[], resolved_symbols},
  entry: {requested, resolved_symbol, resolved_address},
  output_artifacts[]: {role, logical_path, artifact_ref, sha256, bytes},
  map_artifact, symbol_report_artifact, diagnostics_artifacts[],
  started, exit_code, termination_reason, warning_count, error_count,
  count_evidence_refs[], status, validation_status

KeilBuildRecord:
  schema_version, record_id, cell_id, input_set_id, process_id,
  uv4: {executable_artifact, sha256, version_artifact},
  project: {artifact_ref, sha256, target_name, target_options_digest},
  mode: JPEG | RAW | CM4 | COEX,
  invocation: {argv_raw[], cwd_raw, requested_action: REBUILD},
  effective_config: {defines[], includes[], preincludes[], file_overrides[],
                     toolchain_ref, rte_inputs[], scatter_ref},
  snapshot_digest_before, snapshot_digest_after, isolated_output_root,
  expected_units[], observed_compile_record_ids[], assembly_record_refs[],
  link_record_ids[], build_batch_artifacts[], build_log_artifacts[],
  output_artifacts[], resource_report,
  exit_code, termination_reason, warning_count, error_count,
  count_evidence_refs[], coverage_status, status, validation_status
```

`ordered_inputs` 保留实际对象、静态库及相关输入顺序，不按文件名重排；每个内部对象 hash 必须与对应 CompileRecord 或 AssemblyRecord 的产物一致。外部预编译对象、运行库必须绑定实际版本及文件 hash；库成员由 MAP/链接信息确认。响应文件递归展开，保存每层原字节及解释顺序，循环引用、缺文件或无法解释的参数使记录 INVALID。Scatter 本体、包含文件、符号定义和 entry 均属于链接输入；不得只保留命令中的路径。

`selected_members`、resolved entry、MAP 等仅在工具确实生成相应信息后填写；链接失败时可为 null 并记录原因，不捏造成功产物。旧文件须与本次输出隔离；失败后遗留 AXF/MAP 不能标为本次成功输出。链接成功还必须证明实际输出存在、来源匹配且可解析；工具执行成功与记录验证有效分开。

Keil 必须使用独立目录执行完整 Rebuild，冻结并绑定项目/RTE、逐组及逐文件覆盖、Target 模式、Scatter、工具和宏。`expected_units` 从有效 Target 配置展开，区分源文件、头文件登记、排除组/文件及汇编；头文件不计为 translation unit。JPEG、RAW、CM4、COEX 各有独立 BuildRecord；不得共享未认证的旧对象。汇编有独立实际命令记录，不虚构 C 优化等级。

UV4 的进程树、build batch/response、实际编译器/汇编器/链接器命令及输出对象共同建立 `BuildRecord → CompileRecord/AssemblyRecord/LinkRecord → artifact` 链。若只能取得 Target 配置或摘要日志，无法证明完整实际命令和对象来源，`coverage_status=INCOMPLETE`、`validation_status=INVALID`；不可宣称 O0/O2 完整覆盖或正式构建通过。本设计不假定 UV4 已具备某种命令捕获能力，具体采集方案在 P1 另行验证。

构建成功要求：完整 Rebuild 已观察、所有应编译单元/汇编与链接都有对应成功记录、UV4/子工具无异常退出、原始日志证明 0 Error / 0 Warning、产物绑定有效。警告/错误数保留原始日志位置及解析器版本；无法解析时为 null，不能默认 0。资源报告记录 MAP 来源 SHA、ROM/RAM/ZI/静态栈的单位与计算规则；不可推导的动态栈高水位保持 NOT_RUN。编译失败归 COMPILE ERROR、链接失败归 LINK ERROR，未执行用例为 NOT_RUN；证据缺失归 INVALID，均不转换成产品断言 FAIL 或 PASS。

## 11. P0-R1：确定性 SHA256 规范

定义两个不同用途的摘要，禁止混用：

1. **原始文件摘要** `raw_sha256 = SHA256(file_bytes)`，读取原字节，不转换换行、BOM、编码、路径、时间戳或空白；输出 64 位小写十六进制。源码、工具、AXF/HEX/MAP、原始日志、响应文件和已存在证据均使用此规则。
2. **结构摘要** 用于计划/逻辑输入/比较策略等明确的语义对象，按下列 `TIR-CJSON-1` 编码；禁止对任意历史 JSON 自动规范化后冒充原文件 hash。manifest 自身仍另记原始文件摘要。

`TIR-CJSON-1` 的精确字节规则：

- 只接受对象、数组、Unicode 字符串、布尔、null 及 `[-9223372036854775808, 9223372036854775807]` 整数；拒绝浮点、NaN/Infinity、重复对象键、非法 UTF-8、BOM 和孤立 surrogate。时间/小数测量在 schema 中采用整数单位或明确的字符串，不隐式四舍五入。
- 对象键必须是字符串，按其 Unicode scalar value 序列递增排序；数组顺序保留。集合型数组只有 schema 明确规定时，才按声明的唯一键排序；重复键拒绝。链接对象/库、include 搜索路径、argv、overlay 应用顺序均为有序数组，不能排序。
- UTF-8，无 BOM；无缩进，无空格，无末尾换行。字符串只转义引号和反斜线，以及控制码 U+0000–U+001F；退格、制表、换行、换页、回车分别用 `\b`、`\t`、`\n`、`\f`、`\r`，其他控制码用小写 `\u00xx`。`/` 不转义，其他合法字符直接 UTF-8；不做 Unicode NFC/NFD 转换。
- 整数十进制表示，无前导零、加号或负零；true/false/null 使用小写。结构摘要的输入为 `CJSON({"domain": domain, "schema_version": version, "value": value})`，domain 与 version 必须随记录保存，禁止把多个字段直接拼接再 hash。

编码说明向量（不预填未经验证的摘要）：空对象 value/domain=`tir.example`/version=`1` 的待 hash 字节恰为 UTF-8 字符串 `{"domain":"tir.example","schema_version":1,"value":{}}`，末尾无 LF；数组 `[2,1]` 与 `[1,2]` 的摘要输入不同。具体实现与摘要向量自测属于 P1，本轮没有实现或运行这些测试。

路径规范只适用于**结构摘要的逻辑路径字段**：以 `product/`、`tests/`、`adapters/`、`tools/`、`artifacts/` 为根，分隔符 `/`；禁止绝对路径、盘符、UNC、空段、`.`、`..`、NUL、冒号及根外引用。保留大小写和 Unicode 原值；在 Windows 上解析到同一文件的大小写/平台别名碰撞必须拒绝，不能静默覆盖。重解析点/符号链接不得绕过输入根；外部依赖显式物化并绑定内容和来源。文件清单按逻辑路径的 UTF-8 字节序排序，并验证路径唯一。

进程原始 argv/cwd/宿主路径照原值保存并按原字节归档，不能抹去取证信息。可重复的 `logical_input_digest` 另取 schema 白名单投影：完整版本、逻辑路径与内容 hash、工具/配置/适配层及有序参数。只在已知 path 类型的字段中映射根，不对整段 JSON 或任意 argv 子串全局替换。run_id、时间、PID、物理输出根不进入此投影，排除字段清单和投影 schema 必须版本化；影响语义的宏、顺序、入口、地址、大小、Scatter、工具与依赖 hash 不得排除。

相同逻辑输入可得到相同 `logical_input_digest`，不同现场日志/时间则可使原始封存包摘要不同；不要求整个 run 字节相同。输入在编译前与封存前均验证，变化使证据 INVALID，不以重新计算摘要追认已污染输入。

本轮 `TIR_P0_SHA256.json` 的 `files` 按仓库相对路径 UTF-8 字节序排序，每项记录 path/bytes/raw SHA256；文件本身采用 UTF-8 无 BOM、LF、两空格缩进和一个末尾 LF，**不是** TIR-CJSON-1。它只绑定本轮其他文档，不绑定自己；其自身摘要由 Git 提交及交付时的独立校验值提供。`TIR_P0_UnchangedInputs.json` 原有 `index_sha256` 算法作为历史格式保留，不静默升级为新结构摘要。旧四套证据清单同样保留原始语义与字节，不重写为新规范。

## 12. P0-R1：镜像比较契约

每次比较发布独立 `ImageComparisonRecord`：`schema_version`、comparison_id、左右 BuildRecord/LinkRecord ID、JPEG/RAW/CM4 模式、原始 AXF/HEX/MAP SHA、解析工具/版本/hash、解析策略 digest、允许地址域、规范加载映射摘要、入口/启动元数据、段与总字节数、逐区间差异、首失配地址、缺失区间、结果及 approval_ref。两侧必须同模式、同目标、同工具条件；COEX 不是正式相机镜像，不能混配。

比较按以下次序执行，任一步无效即 INVALID / INCOMPLETE，不进入“内容相等”结论：

1. 核对构建与链接来源、产物原始摘要和范围；缺记录、残留产物或任一侧构建失败不得与另一侧作有效通过比较。
2. Intel HEX 校验每条记录长度/校验和、类型、扩展地址状态、唯一 EOF 及地址溢出；支持的地址记录为 00/02/04，入口元数据为 03/05，01 为 EOF。拒绝未知类型、EOF 后数据、重复或重叠数据记录（即使字节相同），不默认填洞为 FF/00。保存入口记录；入口类型/值不一致单独列差异。
3. ELF 仅从有效 PT_LOAD 的 `p_filesz` 取实际加载字节，加载地址使用已审定策略的 LMA/`p_paddr`；校验段在文件内、地址不溢出且不重叠。`p_memsz - p_filesz` 的 ZI 不作为 Flash 加载字节填零；VMA/RAM 执行或初始化范围作为独立内存布局信息检查。无法明确 LMA 的解析方式拒绝猜测，禁止临时退回另一地址规则。
4. 同一构建的 AXF 加载字节集合与 HEX 必须相同；地址域、入口、向量表及 MAP 布局按该 Target 的冻结规则交叉核对。MAP 不能替代实际字节；额外加载段、跨核区间、未解释配置区域即使两侧相同也必须阻断。允许地址域来自已审核软件计划，绝不等同于实板擦除/下载授权。
5. 把加载映射化为按起始地址递增的最大连续区间，每项为 `{start: integer, length: integer, bytes_hex: lowercase_hex}`；空洞不合并。以第 11 节 domain=`tir.load-image`、version=`1` 的结构编码计算摘要，并记录该模式/地址策略 digest。相等判据为实际地址集合及每个字节完全相等，摘要是索引/复核手段，不替代逐字节比较。
6. 对 baseline/candidate 输出所有差异区间及左右字节/对应内容引用；大差异可分块但必须完整覆盖，不只保存首失配。分别记录 raw_file_equal、load_bytes_equal、entry_metadata_equal、memory_layout_equal 和 comparison_valid，不合并成单一含糊布尔值。

AXF 调试信息、容器时间戳、非加载节/文件顺序等差异只能解释 `raw_file_equal=false`，不得据此屏蔽任何 PT_LOAD 数据。初始化数据即使 VMA 在 RAM，其 Flash LMA 字节仍参与比较。未存储的 ZI、栈/堆、段布局与 ABI 另按冻结资源规则比较；“加载字节相同”不证明这些项目相同或运行行为已验收。

当前 R1 正式 JPEG、RAW、CM4 的默认要求仍是各自与 main 加载字节完全一致，且入口/布局规则有效。任何实际加载字节差异都为 DIFFERENT / REVIEW_REQUIRED，不自动忽略链接地址、常量、padding、宏或库选择的变化。本轮没有比较/生成任何新镜像；历史结果不能补填新 ImageComparisonRecord。

## 13. P0-R1：差异审批与停止规则

审批记录独立于比较结果，包含：decision_id、明确的审核者/授权来源与原文引用、状态 PENDING/APPROVED/REJECTED、适用的左右完整 Git SHA、输入/计划/工具/镜像摘要、模式、精确地址区间及变更值/内容引用、原因、风险、影响、要求的复验和失效条件。不可使用未审核的候选报告自身作为批准来源，也不接受无范围通配放行。

| 差异类别 | 默认处理 | 可继续的条件 |
| --- | --- | --- |
| 仅容器/调试元数据不同，加载字节及入口/布局一致 | 保留原始差异，标记 LOAD_EQUIVALENT；不是 RAW_IDENTICAL | 明确字段级解释，证据有效；无需伪造逐文件相等 |
| 真实加载字节、入口、地址域或布局变化 | REVIEW_REQUIRED；当前 R1 不满足镜像相同准入 | 提交完整差异、来源与复验方案，GPT 独立审核；若要更改用户冻结的验收要求，必须取得用户明确授权 |
| 工具、优化、测试输入/profile 或断言来源不一致 | INVALID / INCOMPARABLE | 先纠正输入或提交新的同条件计划并重新取证；不能用结果豁免代替缺失证据 |
| 缺编译/链接记录、HEX/ELF解析失败、摘要失配 | INVALID，停止相应轨道 | 修复证据链后重新验证，不将失败计入 PASS |
| main 缺少 QSPI 能力 | NOT_APPLICABLE，转冻结 QSPI 输入对照轨 | 不编造 main BSP；不顺势修改生产范围 |

批准差异后原始结果仍为 DIFFERENT，另记录 `approval_status=APPROVED` 与 `ACCEPTED_DIFFERENCE`，不改写为 BYTE_IDENTICAL；若用户仍要求逐字节相同，批准说明不能使该检查成为 PASS。所有未受影响轨道仍需满足原要求。任意输入 SHA、工具、优化、模式、地址区间或实际差异改变，旧审批立即失效；禁止自动扩大范围或沿用旧批准重跑到成功。

本次补充的设计验收点为：LinkRecord/BuildRecord 可追溯、结构摘要确定且与原字节摘要分离、加载镜像比较无填洞/掩码、差异审批不会改写事实。其实现、自测、构建、回归、实板及任何 P1 活动均保持 NOT_RUN。P0-R1 提交推送后停止，等待 GPT 独立审核；不由本报告自行宣布 Architecture Closure PASS。

## 14. 汇编与预期单元闭合补充

本次补充基线为 `0559b6d9bc7f5a611bc12aa44097fd8b233fe061`，沿用原分支和仅文档限制。以下是第 4、10 节的规范补充，未实现记录采集或执行任何构建/测试。

```text
AssemblyRecord:
  schema_version, record_id, cell_id, input_set_id, build_record_id,
  expected_unit_id, attempt_id, process_id,
  assembler: {logical_tool_id, executable_artifact, sha256, version_artifact},
  original_source: {logical_path, artifact_ref, sha256},
  assembled_source: {logical_path, artifact_ref, sha256},
  preprocessing: {required, process_record_ids[], tool_refs[], argv_raw[],
                  response_files[], dependency_manifest_id,
                  generated_source_artifact, generated_source_sha256} | null,
  argv_raw[], cwd_raw, response_files[], effective_argv[],
  effective_config: {cpu, instruction_set, fpu, abi, endianness,
                     defines[], includes[], extra_flags[]},
  dependency_manifest_id, requested_optimization: NOT_APPLICABLE,
  observed_optimization: NOT_APPLICABLE,
  output_artifacts[]: {role, logical_path, artifact_ref, sha256, bytes},
  listing_artifact, diagnostics_artifacts[], count_evidence_refs[],
  exit_code, termination_reason, warning_count, error_count,
  status, validation_status

ExpectedUnit:
  schema_version, unit_id, cell_id, input_set_id, target, mode,
  kind: COMPILE | ASSEMBLE | EXTERNAL_OBJECT | EXTERNAL_LIBRARY,
  source: {logical_path, sha256}, effective_config_digest,
  project_origin: {project_artifact, group, file_entry, selection_evidence} | null,
  build_spec_ref,
  expected_outputs[]: {role, logical_path},
  required_auxiliary_steps[], expected_link_memberships[]:
    {expected_link_id, input_role, occurrences},
  provenance_ref: id | null

UnitRealization:
  expected_unit_id, attempt_id,
  state: SUCCEEDED | FAILED | NOT_RUN | INVALID,
  producer_record_id: id | null, output_refs[], blocked_by[], reason

ExpectedLink:
  expected_link_id, cell_id, input_set_id, entry, scatter_digest,
  ordered_unit_inputs[]: {expected_unit_id, output_role, occurrence},
  expected_output_roles[]
```

AssemblyRecord 与实际工具独立：不根据 `.s/.S` 后缀猜测汇编器或预处理方式，必须从有效 Target/文件配置和实际进程确认。原始源、所有 INCLUDE/宏依赖、响应文件、工具、有效参数与对象分别绑定 hash。若预处理存在，绑定真实预处理进程及生成汇编字节，`assembled_source` 指向生成文件；没有预处理则与 original_source 指向同一源。必需步骤未观察或依赖不完整时 INVALID，不能用原源摘要替代生成输入。失败不伪造对象；listing 未生成时为 null 并说明原因。

各实际记录的 build_record_id 在 Keil 构建时指向 KeilBuildRecord；非 Keil Cell 可为 null，但 cell_id、input_set_id、ExpectedUnit/ExpectedLink 与 BuildSpec 引用仍必需，不伪造 UV4 执行。ExpectedUnit 的 build_spec_ref 始终绑定有效构建计划；非 Keil 时 project_origin=null，由该计划提供选择依据。

汇编器的 CPU、指令集、FPU、ABI、大小端及原始其他选项必须照实保存，未知配置用 null 并指出证据缺口，不虚构默认值。汇编不套用 C 的 O0/O2；同一 O0/O2 Cell 内汇编可使用相同已绑定配置，单列汇编覆盖。若预处理工具收到优化相关选项，原样记录，但不据此将汇编算成 C 优化覆盖。汇编失败为 ASSEMBLE ERROR，依赖它的链接/用例为 NOT_RUN；预处理失败注明 PREPROCESS 阶段。

CompileRecord 增补 `build_record_id`、`expected_unit_id`、`attempt_id`；AssemblyRecord 使用同样关联键。LinkRecord 增补 `build_record_id`、`expected_link_id`、`attempt_id`，每个 ordered_inputs 条目增补 `expected_unit_id`、`output_role`、`occurrence`。KeilBuildRecord 的 `expected_units`、`expected_links` 引用本节对象，增补 `unit_realizations[]`，其 compile/assembly/link 引用均解析到完整实际记录，不只是数量。

对应和计数遵守以下规则：

1. **先计划后观察**：ExpectedUnit 从冻结的有效项目与 Target、模式和逐文件覆盖展开；非 Keil Adapter 则从已审核 BuildSpec 展开。头文件不列 unit，排除文件另记 `excluded_inputs[]` 及配置来源；生成源必须有显式生成步骤及其产物 hash。不得从实际编译日志倒推 expected_units 来隐藏漏编。
2. **标识无歧义**：unit_id 按逻辑 Target、模式、kind、源逻辑路径、有效配置摘要唯一绑定，不依赖 basename、PID、临时目录或执行时间。同一源以不同配置编译是不同 unit；同名对象输出路径必须隔离，不能覆盖。每个 unit 在每个声明的 attempt 中恰有一个 UnitRealization；重复执行需要独立 attempt 并保留此前结果，不允许后一次覆盖失败。
3. **类型一一对应**：COMPILE 对应一个实际 CompileRecord，ASSEMBLE 对应一个 AssemblyRecord；仅成功记录提供可链接对象，源、配置、预期输出角色与对象 hash 都必须一致。辅助预处理/生成进程独立引用，不重复计为一个成功 C 编译单元。外部对象/库不伪造编译或汇编记录，必须有已批准 provenance_ref、文件 hash 及 LinkRecord 引用；不能把本应本轮编译的源改列外部对象来绕过 Rebuild。
4. **链接逐项闭合**：ExpectedLink 的有序 unit/输出角色/occurrence 与实际 LinkRecord 输入逐项核对，producer_record_id 必须指向同一 Cell、input_set、attempt 的成功记录，且实际输入字节 hash 等于其产物 hash。外部库绑定文件及实际选择成员；有意重复的库/输入位置须在计划中声明次数。对象被链接器垃圾回收不等于漏编：仍验证其进入链接输入，并单独保留 MAP 的保留/丢弃信息，不要求每个对象均贡献加载字节。
5. **不静默补缺或复用**：多出的实际编译/汇编/链接记录、漏掉应执行的记录、输出覆盖、输入顺序/来源/摘要不匹配均阻断成功。未启动或被前置失败阻断时，UnitRealization 为 NOT_RUN，producer_record_id=null、附阻塞来源，不伪造实际工具记录。失败记录但证据完整可有效证明失败，不把它改为输入 INVALID；真实编译/汇编/链接错误与记录缺失分别报告。
6. **覆盖和成功分开**：按 COMPILE、ASSEMBLE、EXTERNAL 分类报告 expected / attempted / succeeded / failed / not_run / invalid 及链接输入闭合结果。每类 expected 等于 succeeded + failed + not_run + invalid（每 attempt），attempted 另按真实进程计，不能以总数相等证明对应正确。构建成功必须所有必需 unit 和 ExpectedLink 成功且输入闭合、证据有效；syntax-only/object-only 计划可显式声明无需链接及理由，不能因此宣称镜像构建或执行通过。

## 15. SHA256 文档清单的字段顺序与转义

本节精确定义第 11 节所述 `TIR_P0_SHA256.json` **原始文档清单格式**，不改变 TIR-CJSON-1 或历史证据的编码。当前 schema 无扩展字段；新增字段须先明确新 schema 版本与字段顺序，不能依赖字典插入顺序的偶然结果。

| 对象/数组 | 固定顺序和取值 |
| --- | --- |
| 顶层对象键 | `schema`、`algorithm`、`excluded`、`files`，不得缺失、重复或调换 |
| 顶层常量 | schema=`TIR-P0-document-hashes/1`，algorithm=`SHA256` |
| excluded 数组 | 仅字符串 `Docs/QSPI/TIR_P0_SHA256.json`，不扩展为忽略其他文件 |
| files 数组 | 当前 `Docs/QSPI/TIR_P0_*` 交付文件除清单自身之外的全部实际文件；按 path 的 UTF-8 字节序严格递增、路径唯一 |
| files 每个对象键 | `path`、`bytes`、`sha256`，顺序固定，不增加字段 |
| 字段类型 | path 为仓库相对逻辑路径；bytes 为非负十进制整数，无加号/前导零/负零；sha256 为原文件字节的 64 位小写十六进制字符串 |

序列化为 UTF-8 无 BOM；所有结构换行用 LF；每层缩进恰为两个 ASCII 空格，不使用 Tab；非空对象/数组每个成员/元素独占行，嵌套对象的左花括号紧随其冒号空格或数组元素缩进。对象冒号后恰一个 ASCII 空格，逗号紧接前项末尾后立即 LF，不允许尾逗号；右括号/花括号与对应左侧层级对齐。空数组/对象（若 schema 允许）写作 `[]`/`{}`。顶层闭合后恰一个 LF，无空行、行尾空格或 CRLF。此格式不做键排序；它遵循上表字段顺序，只有 files 数组按路径排序。

所有字符串使用双引号；引号为 `\"`、反斜线为 `\\`，控制码 U+0000–U+001F 按第 11 节相同规则转义：优先使用 `\b`、`\t`、`\n`、`\f`、`\r`，其余用小写 `\u00xx`。`/` 不转义；其他合法 Unicode scalar 直接 UTF-8，不使用可选的 `\uXXXX`、不执行 NFC/NFD，不转义 U+2028/U+2029。拒绝孤立 surrogate、重复键、非法 UTF-8 及 schema 不允许的值。路径仍须满足相对路径/唯一性和根内约束，不能通过替代转义产生同一路径的重复项。

每个 files 项始终 hash **目标文件的原始字节**，不会先按本节重新序列化目标 JSON 或转换其换行；只有清单本身按本节固定写法生成。清单不 hash 自己，交付中独立给出其原字节摘要，避免自引用。规范化清单格式不会授权重写任何历史证据。本次仅更新文档与其清单并静态核对，不实现规范化器、不执行格式测试、构建或回归。

## 16. BuildAttempt 的产生、归属与唯一性

本次补充基线为 `22f8096395232a41d30b6c52cfac2c94e4f4b7f9`。BuildAttempt 是一个 run 内、一个 Cell 的一次完整构建尝试，涵盖该 Cell 的 ExpectedUnit、辅助生成/预处理、ExpectedLink 及相应终结记录；它不是每个编译进程各自创建的编号。非 Keil Adapter 也使用 BuildAttempt，但不伪造 KeilBuildRecord。

```text
BuildAttempt:
  schema_version, attempt_id, run_id, cell_id, ordinal,
  input_set_id, build_spec_ref, build_spec_digest,
  expected_unit_ids[], expected_link_ids[],
  previous_attempt_id: id | null, allocation_event_id,
  build_record_id: id | null,
  process_record_ids[], compile_record_ids[], assembly_record_ids[],
  link_record_ids[], unit_realizations[],
  state: ALLOCATED | RUNNING | SUCCEEDED | FAILED | BLOCKED | ABORTED | INVALID,
  started_at: timestamp | null, finished_at: timestamp | null,
  terminal_event_id: id | null, reason
```

**产生**：Runner 协调器在 Prepare 冻结输入和预期矩阵后、启动任何构建工具进程前分配 BuildAttempt；同一 run/Cell 的 ordinal 从 1 开始，严格递增且永不回收。分配事件含完整逻辑身份和输入绑定，必须先以原子、持久的 append-only 记录提交，才允许启动子进程。并发分支共用该已分配 attempt；Adapter、子进程及工具不得自行生成或替换它。父 run_id/输出目录也必须已唯一分配，不允许并发写入同一 run。

**身份与唯一性**：逻辑身份为 `(run_id, cell_id, ordinal)`；attempt_id 为第 11 节 TIR-CJSON-1 domain=`tir.build-attempt`、version=`1`、value=`{"run_id": run_id, "cell_id": cell_id, "ordinal": ordinal}` 的完整 SHA256 小写十六进制。所有字段和算法版本都随记录保存；唯一性以逻辑元组和 ID 双重约束核验，发现重复或摘要碰撞即拒绝，不能只截取短 hash。ID 不以 PID、临时目录或墙钟时间推导；不同 run 即使使用相同输入也有不同父命名空间，而 logical_input_digest 仍可相同。

**归属与传播**：一个 attempt 只能属于一个 run、一个 Cell 和一套已冻结 input_set/BuildSpec；实际编译、汇编、辅助预处理、链接进程及其记录都必须继承同一 attempt_id。ProcessRecord 增补 attempt_id；Prepare 之前的工具版本识别等非构建探测可为 null，并以 run/input/toolchain 记录归属，不计为编译、汇编或链接。构建进程不得为 null。KeilBuildRecord 增补 run_id、attempt_id，并与 BuildAttempt 双向引用。CompileRecord/AssemblyRecord/LinkRecord、UnitRealization 使用第 14 节关联键；外部输入及生成产物通过本 attempt 的计划与来源清单绑定。记录 ID 和进程 ID 各自唯一，不能用 attempt_id 取代单条记录 ID。

**对应约束**：每个 attempt 对冻结计划中的每个 ExpectedUnit 恰有一条 UnitRealization；每个 ExpectedLink 要么有该 attempt 的实际 LinkRecord，要么有明确的 NOT_RUN/阻塞终结事件，不伪造实际调用。Link 只能消费本 attempt 成功且验证有效的内部对象；跨 attempt 复用内部对象不能满足完整 Rebuild。外部预编译对象/库可以是稳定输入，但必须从 Prepare 起显式列为 EXTERNAL 并绑定完整来源，不能在失败后将上一次对象改名为外部输入放行。

**终结与重试**：状态由同一协调器按持久事件更新。成功要求本 attempt 全部必需单元、链接、来源和产物闭合；真实工具失败保留 FAILED，前置阻塞保留 BLOCKED，取消/崩溃保留 ABORTED，证据不一致保留 INVALID。不得只因某次子进程退出 0 发布成功。恢复日志写入不能恢复或复用已可能启动工具的旧 attempt 来继续构建；崩溃后未知部分保留其事件和状态说明。确需再次构建时，必须由已审核计划/显式调度请求分配新 ordinal 和新 attempt_id、独立输出目录，并记录 previous_attempt_id；不自动重试到成功，不删除或覆盖此前失败。

任何输入、Target 模式、配置、工具或 BuildSpec 改变都需要新 Cell/输入绑定及新 attempt，不能修改已分配 attempt 的归属或期望清单。报告逐 attempt 展示原始结果与选用理由，不能拼接多个 attempt 的成功对象/记录制造一次成功构建。以上仅为设计契约，本轮没有分配或执行真实 BuildAttempt，也没有实现相关采集、自测或构建。
