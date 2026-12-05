# M1 软件回归报告

## 记录范围与当前状态

本报告只记录已经实际执行的软件检查。最终正式/独立矩阵已在独立干净工作区完成；原始失败仍保留，不把待完成硬件或旧提交PASS当作本轮通过。

- 冻结 main：`851c1115fe097f7fd2e0bdcaa5f7b3f8c03feb71`。
- 已冻结生产实现：`ed90b85c98eeb0643d7114329d878c80be9e795a`。
- 首轮完整软件矩阵源码：`3fb11ace71932a0faee1525a903828942c34f97e`，各文件 SHA256 保存在原始 results 中。
- 首轮运行目录：`output/ethernet_m1_validation_20261205_01/`，其整体 FAIL 原样保留。
- 本轮所有硬件项目：`NOT_RUN`。未烧录、复位、操作板卡。

首轮矩阵存在验证脚本将生成 BAT/命令记录计入源码变化的采集问题，因此即使某些目标 0 Error/0 Warning，也不将该轮整体结果改为 PASS。修正采集后需要在新目录重新运行，原失败记录保留。

## Supervisor 与真实生产消息路径

新增 `Tests/ApplicationV3/NetworkSupervisor/` 使用实际 Supervisor、NetworkService、NetworkFrames、Camera/USB/Storage Service、Registry、Mailbox、Queue Pool、lwIP 与 FreeRTOS queue/list；ARMCC5 O0/O2 编译后在 Cortex-M7 指令模拟器运行。没有 Python 生命周期模型、生产 Hook、新任务或测试专用资源绕过。

最终本地专项：`output/M1NetworkSupervisor_10_Final/results.json`。

| 项目 | 实际结果 |
|---|---|
| 场景 | 26 个，O0/O2 共 52 次运行 |
| 断言执行 | 1172 次 |
| 结果 | 52/52 PASS |
| 编译与链接 | 114 条命令，0 Error、0 Warning |
| 构建输入 | 675 个 C/H 及 runner 输入前后 SHA256 相同 |
| Config / Network Command | ARMCC5 实测 16B / 32B |
| Supervisor Network Status / 全状态 | ARMCC5 实测 84B / 284B |
| 结果 SHA256 | `509875a485e2e34c69c208ec949e1cf4f86b98d964affcedc9e0c3bc5616a9cf` |

覆盖 Desired/Active/Pending 分离、配置值复制、版本/长度校验、DHCP/Static、HTTP/UDP 模式互斥、无配置默认禁用、RAW 拒绝、真实命令与终结背压、非 CONTROL 入口及消费侧拒绝、STOP/RESTART、自动恢复快照、显式 STOP 取消恢复、恢复配额耗尽后实际收尾、Camera 依赖失败与迟到 ACK、30s / 140s 截止后先 Drain 再 Poll 的真实迟到结果。过期成功只更新资源事实，不能确认活动，随后必须执行真实 STOP。

首轮干净矩阵 `host/supervisor/results.json` 同样为 52/52 PASS、1172 次断言、source_tree_stable=true。

## 原 ApplicationV3 断言与准入契约

原完整 runner 实际执行 258 次，保留原场景及断言。最终本地结果 `output/M1_AppV3_Production_258_Final02/results.json`：**256 PASS，2 FAIL**；两项 FAIL 均为 scenario143 的 O0/O2，不能写成全 258 PASS。

结果 SHA256：`4d3f2dcb26d6ae3fc8932da6b34a81ab6bf17fe1c7292a212055d24b2296f3a4`。

旧 scenario143 允许 IPC START / Camera RESTART 改变 NetworkService 资源，与 M1 的 CONTROL 独占生命周期要求冲突。因此保留为真实 FAIL / `CONTRACT_SUPERSEDED`，而不是删除、跳过、修改预期或静默分派新场景。其 24 个 CHECK 站点完全保留，逐项迁移见 `Tests/ApplicationV3/NetworkSupervisor/LEGACY_CONTRACT_MIGRATION.md`：Mailbox 值复制、队满、结果预留、恰好取回一次由新 case17 接续；生产越权拒绝由 case10 验证；合法 CONTROL 的 HTTP/Echo 真实路径继续由原 scenario141/144 验证，正式 HTTP→UDP 模式切换由新 case5 验证。

机器审计：冻结候选原 1381 条 CHECK/VIDEO_CHECK 全部按序保留；当前 1384 条，仅新增三个显式配置前提断言。原 scenario143 指纹为 `41174d5596d1eed0864943b26171545f37104976c1254f1faf86920c0f564e57`，保持不变。

原 N5 Producer 增加 DHCP/HTTP 显式配置并同步推进 RTOS tick，保留所有原 CHECK、循环及时间常量。新增就绪轮询使离线执行触及主机指令保护预算：scenario121 O0 实测3,151,773条，scenario127 O0/O2实测4,107,598 / 3,533,058条；只扩主机 guard，不改变 C 超时或断言。详见 `EMULATOR_GUARD_AUDIT.md`。旧控制器自身1秒检查受新的30秒 Supervisor planning 屏障影响，**不声称1秒精准截止已通过**；生产30秒截止由新增 case11/22直接验证。

## ApplicationV3 覆盖边界补查

默认生产258项不含RAW UVC场景75–82及历史私有BoardProfiles，不能当作全部专项覆盖。

最初bf5efb5原prepare的上下文失败与NOT_VERIFIED快照原样保留。随后按授权仅改测试补丁一行定位注释，637行+/-原始字节完全一致，原补丁另存；生产C/H、测试断言和期望均未修改。新冻结 `728c652715c4037237d2b6f16e3f4838babdf4a8` 的prepare实际成功。

新提交13组补充命令全部实际执行，共 **294次：292 PASS / 2 FAIL**。其中原样生产RAW UVC为16/16 PASS；12个一次性私有测试补丁树profile为278次、276 PASS / 2 FAIL。default为146次中的144 PASS / 2 FAIL，均是原scenario31硬编码“最后创建entry仍为Storage”的旧观测假设；真实Registry新增Network为最后创建。未改Registry顺序、未改夹具伪装通过，原FAIL保留。其后Storage入口检查未到达，不宣称已执行。

所有13组共1482条ARMCC5编译链接命令，0编译错误/0 Warning；源clone2062项输入SHA前后不变。私有树按原补丁修改11个C/H目标并加入2个测试头，全部隔离于一次性树，**其PASS不等于未修改生产树PASS**。新结果与旧失败分目录归档，详 `M1_APPV3_PROFILE_COVERAGE.md`、`M1_Evidence/AppV3Profiles/ContextR1/`。

原生产scenario5/15/16/17/18双优化实际10次PASS，联合证明NETWORK真实登记/入口执行、2048字栈与优先级2、重复创建拒绝、BOOT门禁及四服务Record/队列。M1 case0另外证明业务默认禁用。源码与结果映射见 `NETWORK_TASK_COVERAGE_MAP.json`；没有新增源或伪造一个不存在的函数指针CHECK。

## Ethernet 与 UDP 软件矩阵

以下数字来自 `output/ethernet_m1_validation_20261205_01/host/` 与 `mainline/` 的实际 JSON 和原始日志，逐项文件 SHA256 见 `M1_Evidence/REGRESSION_COUNTS.json`，该计数文件 SHA256：`d88f59278adeee05fb17b0ee7f9bcddbcfb138569f5e426589f0be8d00fdb260`。该快照对应 `3fb11ace71932a0faee1525a903828942c34f97e`，不替代后续正式构建重放。

六组 Ethernet 使用 MSVC x64 编译实际 lwIP、移植及服务源码，MAC/PHY 由确定性夹具替代。既有日志没有运行时 C 断言计数器，因此准确列出可执行场景调用次数和日志明确打印的 PASS 分组，不把 PASS 分组当成断言数量。

| 回归 | 可执行场景调用 | 明确PASS分组 | 实际结果 | 断言计数 |
|---|---:|---:|---|---|
| E4.1 | 1（Static） | 4 | PASS | 现有输出未计数 |
| E4.2 | 5（Static/lease/no_server/fallback/resources） | 8 | PASS | 现有输出未计数 |
| E5 | 1 | 4 | PASS | 现有输出未计数 |
| E6 | 1 | 4 | PASS | 现有输出未计数 |
| E7 | 4（默认/dynamic/dynamic-fast/provider） | 15 | PASS | 现有输出未计数 |
| E7 QVGA | 4（同上，QVGA provider） | 15 | PASS | 现有输出未计数 |

PHY/DMA/MAC 原生回归另有10个明确PASS分组，其中MDC边界为12个子用例；其PC脚本另执行3项Python测试全部通过。没有把这些不同计数单位拼成一个虚假的断言总数。

| 回归 | 实际执行数 | 输出的断言计数 | 证据类型与实际结果 |
|---|---:|---:|---|
| ApplicationV3 | 129场景×O0/O2＝258 | 全集未提供执行计数器 | ARMCC5实际生产Service/Mailbox/FreeRTOS：256 PASS、scenario143两项FAIL |
| M1 Supervisor | 26场景×O0/O2＝52 | 1172 | ARMCC5实际生产路径：52 PASS；计数为M1_CHECK，不另加继承夹具CHECK |
| Performance25 | 10场景×O0/O2＝20 | 25252 | ARMCC5实际生产路径：20 PASS；计数为PERF_CHECK，受控时钟不是实板FPS |
| UDP接收器工具 | 17 tests | 204 checks | Python PC工具单测：17 PASS |
| E6工具 | 3 tests | 现有输出未计数 | Python PC工具单测：3 PASS |
| U0 | 21 tests | 现有输出未计数 | Python协议离线测试：21 PASS，不是生产实现验证 |
| R1 | 新增26 tests；该次还重跑U0 21项 | R1固定570；U0未计数 | 离线协议/生命周期模型：本次47项执行通过，不能当作真实Mailbox/NetworkService证明 |
| R1.1 | 补充11 tests；该次还重跑R1 26项和U0 21项 | 补充102，重复R1为570 | 离线模型：本次58项执行通过；重复门槛不计为新增独立用例 |

R1.1 另从原始 H4 PCAPNG 离线重组、复核100张历史JPEG，全部通过Profile1布局与帧哈希核对，Scan长度8053–11465字节。该证据是历史抓包复核，本轮新硬件仍为NOT_RUN。ApplicationV3保留两项真实FAIL，因此首轮host整体仍为FAIL，不因其他分项退出0而改为全PASS。

独立固件 `independent/results.json` 的九个目标分项均实际 PASS：E3.5、E4、E4.2、E5、E6、E7、E7 V1、E7 V1 AXI、E7 V1 QVGA。该轮 overall 因生成文件被误计源码变化仍为 FAIL；等待修正采集后的独立重放结果，不改写旧记录。

正式 CM7 JPEG 首轮原生构建退出0、0 Error、0 Warning，并生成 AXF/HEX/MAP；但 source_stable=false，因此该记录状态为 FAIL，不能代替最终正式构建验收。正式 CM7 JPEG、Raw、CM4 的最终构建及 MAP/资源增量由 `M1_BUILD_REPORT.md`、`M1_MEMORY_AUDIT.md` 以新运行记录补齐。

## 主线专项与独立基线复现

主线专项逐组读取真实计数如下；ARMCC5项目编译实际生产模块，硬件设备仍由夹具替代。未计数表示现有输出没有执行计数器，不表示断言没有运行。

| 专项 | 独立场景 / 实际执行 | 输出的断言计数 | 实际结果 |
|---|---|---:|---|
| MediaLease | 35场景×O0/O2＝70 | 9784 g_checks | 70 PASS |
| FrameDispatcher | 2场景×O0/O2＝4 | 436 g_checks | 4 PASS |
| NetworkCameraAdvance | 10场景×O0/O2＝20 | 458 g_checks | 20 PASS |
| StorageFs | 2场景×O0/O2＝4 | 90 g_checks | 4 PASS |
| UvcReader | 11场景×O0/O2＝22 | 现有输出未计数 | 22 PASS |
| OLED异步 | 50项 | 11156 | 50 PASS，源码变化0 |
| OLED UI | 92场景×O0/O2＝184 | 460204 | 184 PASS |
| IPC V2 | 128场景×CM7/CM4×O0/O2＝512 | 现有输出未计数 | 512 PASS |

以下五组失败未修改测试或生产源码，另建**单独**干净 clone `output/m1_legacy_baseline_20261205`，固定 main@851c111 原样复跑。编译中断的三个专项实际执行用例数为0，不能拿遗留results中的历史用例数宣称本轮运行。

| 专项 | 候选实际结果 | main 基线实际结果 | 证据结论 |
|---|---|---|---|
| IpcRuntime | 212 PASS / 48 FAIL | 相同212/48，角色/优化/用例/失败行逐项一致 | 预先存在的失败，保留 FAIL |
| IpcStatus | 编译缺少 app_status.h | 同一缺失头文件、同一源行 | 预先存在的构建失败，保留 FAIL |
| UvcLifecycle | 缺4个 Platform_Sync* 链接符号 | 同一4个符号 | 预先存在的构建失败，保留 FAIL |
| UvcStreaming | 缺4个 Platform_Sync* 链接符号 | 同一4个符号 | 预先存在的构建失败，保留 FAIL |
| SdramRange | 26项中8 FAIL | 同8个断言及编译布局值一致 | 预先存在的过期测试，保留 FAIL |

基线初始工作区干净，运行前后 C/H/Python/Scatter 哈希均未改变。五组测试输入哈希与候选相同。完整机器对照：`M1_Evidence/LEGACY_BASELINE_COMPARISON.json`，SHA256 `9d820c5090ab255a383c03c64968433c4bef3e58c2e10a054eba55c28e4edb40`；原始日志、命令、结果、输入清单在 `M1_Evidence/LegacyBaseline/`。

源码原因：

- `Common/Inc/ipc_config.h` 已为100ms×10=1000ms超时，旧 IpcRuntime 多个用例仍断言500ms超时；同样影响两核/两优化的48项。
- 旧 IpcStatus 仍从已移除的 CM7/Application 路径包含 app_status.h，而正式工程使用 ApplicationV3/Core。
- 两个旧 UVC 无标准库测试未链接 platform_sync.c，也没有提供实际 usb_device.c 调用的4个同步桩。
- SDRAM main 已为8MiB、七个600KiB缓冲；旧脚本仍断言4MiB、五个缓冲。其负例还只替换已不存在的0x00400000UL，因此没有改到当前8MiB定义。

这些复现证明失败并非本轮 Ethernet 新引入，**不代表相关旧测试 PASS，也不代表未执行的硬件行为通过**。不得自动更改旧测试或生产代码来清掉失败。编译中断前遗留的两个旧 results.json 已明确标成 HISTORICAL_PREEXISTING，不作为本轮结果使用；见 ARTIFACT_PROVENANCE.json。

## 证据保留与未验证项

保留原250 PASS/8 FAIL、N5前提适配后的指令保护耗尽、专项初期夹具失败、ABI只读探针被O2裁掉的runner错误，以及首轮完整矩阵所有原始FAIL。最终引用新的成功运行，旧记录不删除、不覆盖。

本轮没有验证正式产品固件的 MPU/DCache 实板读回、Camera/USB/Storage/Ethernet 并行硬件、MDIO实际触发原因、25FPS长稳、H3/H4/H5或最终实板STOP。MDIO新增66次、根因NOT_PROVEN；25.673 FPS仅为既有100帧短测，继续作为风险保留。

## 最终冻结与取证补齐

最终软件源冻结`8ef538de2d31295d8104bf5e6f3d9f2ef0a9aed6`。`ethernet_m1_validation_20261205_02/formal`正式3目标、`independent`九目标均overall PASS、0Error/0Warning、冻结输入稳定；完整日志和原始manifest见M1_Evidence/RawRuns。内存审计PASS，source/实际编译依赖SHA分别见SOURCE_BINDING和FINAL_INPUTS。形式修复前元FAIL和首次工具错误仍原样保留。

原始生产Host/mainline矩阵仍按逐项真实结果保留overall FAIL；旧143及default31共四次合同冲突、五类main历史失败都未变为PASS。294次补项的私有补丁树与原样生产RAW验证明确分开，不与258次统计混为无重复总数。最终状态M1_READY_FOR_REVIEW只表示证据可供独立/用户审核，不表示全部旧断言或硬件通过。
