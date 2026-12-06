# TIR-P0：独立测试与证据架构设计

状态：DESIGN_REVIEW_PENDING。仅设计，未创建 Runner、Adapter 或执行 P1。

冻结输入：`codex/qspi-mainline-integration@c2bbe8c4fdaa38b23e7044bc3427bd9d4e50618e`；main 对照：`ad559e33c7bb9985be1f5d968069dd32b50ab237`。本设计不修改生产 BSP、正式工程、测试断言或旧证据。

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
| `adapter.execute(context)` | 已链接镜像、CaseSpec、统一期限 | 每例 CaseResult；未到达结束标记不算 PASS |
| `adapter.collect(context)` | 已完成的进程与产物 | 原始输出到规范记录的映射，保留源 JSON 与解析器版本 |
| `compare.cells(left, right, policy)` | 完整且验证有效的两侧结果 | 等价性、新增失败、覆盖缺口、输入差异；不根据汇总 PASS 数判等 |
| `evidence.seal(run)` | 关闭写入的产物与完整事件流 | 不可变 manifest 与独立 digest；缺文件、重复路径、未结束进程使封存失败 |
| `hashes.verify(package)` | manifest、根 digest、实际文件 | 逐字节验证报告；拒绝漏列、多列、内容不匹配及越界路径 |
| `report.render(verified_run)` | 验证报告与规范结果 | 人类报告、机器摘要；不重新执行测试或依据旧 Markdown 补结果 |

依赖顺序：Plan → Snapshot / Toolchain → Discover → Prepare → Compile → Link → Execute → Collect → Compare → Seal / Verify → Report。架构自测验证各边界；比较和报告不得反向调用执行模块。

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
  raw_artifact_refs[], process_ids[], compile_record_ids[]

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

run_id 由计划/input digest、唯一 attempt 与时间组成；目录创建要求不存在。事件流 append-only，每次进程开始/结束立即落盘，异常时仍有部分日志；最终报告只能由封存后的记录产生。stdout/stderr 分开按原始字节保存，编码作为元数据；显示用 UTF-8 文本另存，不改写历史 GB18030 原日志。

文件内容可用 SHA256 内容寻址减少副本。manifest 中路径、大小、hash、角色、producer、process_id、input_set_id 显式绑定；不只列一串孤立的 digest。manifest 不把自身纳入自身 hash，封存后生成独立 `manifest.sha256`；SHA 清单不是签名，不能声称拥有来源认证能力。

封存验证包括丢失/额外文件、摘要失配、路径穿越、重复 ID、悬空引用、未结束子进程和结果分母不守恒。保留原始失败证据，不用新摘要覆盖旧摘要。旧证据迁移时同时保存旧 manifest 的原始字节和验证结果；旧清单没有列出自身是正常现象，未列的其他文件必须解释。

## 9. P1 准入及基础设施自测要求

本轮只交设计。P1 必须另获审核批准，先在新目录实现最小 vertical slice，再扩展 Adapter，不能继续在旧框架上叠补丁。

P1 首批自测应证明：嵌套子进程 O2 漏传会被拒绝；响应文件隐藏 O0 会被发现；编译失败不产生 PASS；模拟器未到结束标记/指令耗尽不产生 PASS；计数器缺失为 null；双方同样 FAIL 不等于 PASS；失去子日志/篡改文件使证据 INVALID；旧 run 不能被覆盖；生产/断言变更能被白名单阻断；main 缺少 QSPI 不被伪造；历史 profile 与 product profile 不混淆。

迁移完成标准：本轮盘点所有实际调用入口和 case 都有 Adapter 归属；原用例/断言完整保留；四组输入 main/candidate × O0/O2 实际命令可核对；QSPI 独立输入比较另列；JPEG/Raw/CM4 构建及加载字节对照完整；所有历史 FAIL/ERROR 原样保留并分类。达到覆盖等价并通过独立审核后，才可依据 RetirementManifest 对旧执行入口及重复生成产物提出下一次清理申请。

H1/H2 现场验证、实板故障注入、下载准入、生产功能验收均不由软件 Runner 自动放行。本设计不启动任何实板操作。
