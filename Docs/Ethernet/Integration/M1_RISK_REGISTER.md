# M1 风险登记

## 基线与结论边界

登记日期：2026-12-05。当前候选 `37d2a36dafb8ae53d1c79c42c640664f1acd8d3c`，生产C/H冻结在 `ed90b85c98eeb0643d7114329d878c80be9e795a`，main为 `851c1115fe097f7fd2e0bdcaa5f7b3f8c03feb71`。本表延续M0风险，不因默认网络关闭、离线回归或短测PASS降低原P1等级。

`M1_READY_FOR_REVIEW`只表示本阶段软件交付可供审核，不是全部测试PASS、硬件验收通过、用户源码认可或 `READY_FOR_MERGE`。最终正式三目标、九独立目标构建及MAP审计已完成；所有实际输入关联SHA，历史FAIL和合同冲突仍逐项保留。

## 持续风险与关闭条件

| ID / 来源 | 等级 / 当前状态 | 实际证据与影响 | 关闭条件及审核门 |
| --- | --- | --- | --- |
| M1-R01 / M0-R01 | P1 / NOT_PROVEN | 既有H2 MDIO等待超时67→133，新增66次；DMA/MAC计数0并不能证明MDIO无故障。首现场可能跨暖复位保留，阶段2不能区分实际硬件未完成、时间判定抢占窗口或记录时序。 | 保留首故障和全部计数；另行批准的定位须复核Busy/Timeout/等待现场。禁止改阈值、MDC、PHY时序或增加重试掩盖问题。产品启用/合并取舍须人工审核。 |
| M1-R02 / M0-R02 | P1 / NOT_VERIFIED | 25.673127FPS来自100帧3.856172200s完成窗口；100帧CRC/解码一致不证明长稳、复杂场景或端到端延迟。MCU15700帧计数区间更长，不能说66次MDIO都发生在该100帧窗口。 | 完成独立H3/H4/H5和正式产品联合实板；不得把短测称30分钟稳定25FPS。 |
| M1-R03 / M0-R03 | P1 / NOT_RUN | 本轮H2后计数仍STREAMING=6，记录orderly_stop_revision8=NOT_RUN；早期BUSY复验的成功STOP属于另一轮。 | 用户单独授权后取得该轮STOP及Camera/UDP/PCB/Pbuf/DMA真实退休证据；本M1禁止板卡操作，不能补写成功。 |
| M1-R04 / M0-R04 | P1 / EVIDENCE_PENDING | 指定证据基线85353f4不保证包含后续UDP H2本地PCAP、100JPEG及计数完整原字节；当前N5 HTTP历史证据不能替代该UDP轮。 | 独立核对完整文件清单、原字节SHA、远端归档可访问性后关闭；不以报告摘要替代原始文件。 |
| M1-R05 / M0-R05 | P1 / NOT_RUN | 当前UDP H3实时显示、H4至少30分钟、H5异常恢复未完成；早期HTTP同名阶段不属于本方案。 | 软件审核和用户授权后逐阶段执行，保留失败记录；未经授权不复位、重烧或继续实板。 |
| M1-R06 / M0-R06 | P1 / SOFTWARE_IMPLEMENTED_REVIEW_REQUIRED | 原验收控制器不能代替生产Supervisor。M1已实现Desired/Active/Pending、typed配置、独立QUERY就绪、停止取消恢复和异常回退；真实生产26场景双优化52/52、1172断言通过。 | 用户亲自检查正式控制入口、配置所有权、Raw拒绝和生命周期。实现及软件专项不能替代正式固件实板，原等级不自行降级。 |
| M1-R07 / M0-R07 | P1 / NOT_VERIFIED | Network默认不启动业务，但BOOT仍建立新MPU窗口、开启DCache并占静态/链接资源；开关为0不能证明无副作用。正式产品MPU/DCache读回与Camera/USB/Storage/Ethernet并行本轮NOT_RUN。 | 最终CM7 JPEG/Raw/CM4构建、MAP、任务栈/静态资源检查及独立批准的正式实板读回/并行验证；旧独立E7/N5不能代替。 |
| M1-R08 / M0-R08 | P2 / HISTORICAL_FAIL | 旧IpcStatus仍缺app_status.h；main与候选同源同位置失败，历史失败保留。 | 作为BASELINE_FAIL明确审阅，不修改IPC ABI或改旧测试制造PASS；本轮不宣称该组通过。 |
| M1-R09 / M0-R09 | P2 / REVIEW_REQUIRED | 55文件局部风格/中文契约已复审；17文件行首缩进token/PP/spacing等价，旧eth_*和兼容类型保留。4C include重排、HTTP字符串与功能变更不属纯注释。17文件CM7 JPEG实际Flash等价已由输入绑定比较证实；Raw未另建格式前镜像。 | 完成限定纯格式前后实际装载段比较并由用户亲自认可架构、风格和中文注释。GPT审核不能代替用户。 |
| M1-R10 / M0-R10 | P2 / CONFIG_FIXED_BUILD_VERIFIED | 旧CM4 AfterMake启用空UserProg2可能报failed-to-execute。37d2已以单ASCII字节1→0修正，未改编译源/宏/链接配置；见EMPTY_BUILD_HOOK_FIX。 | 修订后双Target正式项目CM4已完整构建0Error/0Warning，MAP与main增量0；原元记录FAIL仍保留，等待用户配置审阅。 |
| M1-R11 | P1 / CONTRACT_REVIEW_REQUIRED，实际FAIL保留 | 原ApplicationV3 scenario143允许IPC START / Camera RESTART，违反M1 CONTROL独占资源命令要求。原258运行256PASS/2FAIL（O0/O2的143），所有原断言原样保留。 | 人工明确认可准入政策变化。新case17验证Mailbox值复制/背压/终结，case10验证真实越权拒绝，原141/144验证合法HTTP/Echo；仍不得将143写成PASS、删除或降低断言。 |
| M1-R12 | P2 / MATCHING_PRE_EXISTING_FAILURES | main干净clone复现5组旧失败：IpcRuntime 212/48；IpcStatus缺头；UvcLifecycle/UvcStreaming缺4个Platform_Sync符号；SdramRange26项8FAIL。失败用例/原因与候选一致。 | 保留LEGACY_BASELINE_COMPARISON及原始日志，逐组标FAIL；证明非本轮新增不等于测试PASS。是否独立修旧测试须另授权。 |
| M1-R13 | P1 / SOFTWARE_EVIDENCE_READY_REVIEW_REQUIRED | 首轮矩阵将生成BAT/记录计入输入变化而overall FAIL；另有旧断言冲突及基线失败。正式最终构建/九目标已在新目录完成0E/0W及冻结输入校验，内存审计PASS；两类旧合同断言及五组main历史失败仍未改成PASS。 | 上述软件证据已齐全，见BUILD/REGRESSION/MEMORY报告；按真实失败和源码差异提交独立及用户审核，不能称全部测试PASS。 |
| M1-R14 | P2 / CONFIGURATION_LIMIT_REVIEW | V1配置16B只选择Static/DHCP和HTTP/UDP；Static本机固定192.168.50.2/24 gateway0。Supervisor不支持Echo或DHCP_FALLBACK视频配置，也不修改Raw相机格式。 | 文档/上层使用者认可该明确边界；任意本机静态地址或fallback需独立设计和测试，不能扩展ABI隐藏加入。 |

新增M1-R15（P1 / CONTRACT_REVIEW_REQUIRED）：旧私有BoardProfiles default的scenario31硬编码最后服务为Storage，而本轮正式增加NetworkTask。保留两项实际FAIL；真实Network启动、栈/优先级、唯一创建及BOOT由原生产5/15/16/17/18通过证明，见NETWORK_TASK_COVERAGE_MAP.json。不得篡改记录使最后入口看起来仍是Storage。

所有P1均作为真实审核/验收门保留。M1中已关闭的源码可达缺口有实际软件测试，但不能用来关闭上述硬件或人工审核项。

## 已整改的可达源码问题

以下问题为本轮内部交叉审计实际发现，不删除其失败复现：

| 问题 | 整改及实际软件证据 | 未外推的结论 |
| --- | --- | --- |
| 稳定期QUERY遇不可恢复FAULT只重复查询 | 非recovering的QUIESCING/FAULT/READY转完整STOP回退，新case19实际验证。 | 不证明真实MDIO根因关闭。 |
| Camera依赖失败/10s超时留下BUSY及资源 | 提交失败或超时记录回退且保留身份，迟到ACK只更新资源事实再STOP；case20/21。 | 不改变Camera底层所有权算法。 |
| Control先Drain导致迟到QUERY/START/RESTART ACK越过期限 | Result/Poll共用截止判定，case22/23/25先Drain验证不复活过期成功。 | 不把旧验收控制器的1s检查改写为生产精确1s。 |
| Recover(NETWORK)只停止却保留运行意图 | 明确等同StopNetwork取消恢复，case24。 | 自动恢复仍是NetworkService自己的有界流程。 |
| DHCP_FALLBACK与30s就绪期限竞争 | Supervisor预拒绝NOT_SUPPORTED；底层legacy mode2保持，case1。 | 不修改PHY/MAC/MDIO或DHCP阈值。 |

软件专项证据 `output/M1NetworkSupervisor_10_Final/results.json` 为52/52、1172断言、ARMCC5 0Error/0Warning；该专项与最终全矩阵、正式硬件是不同证据域。

## 历史FAIL与审阅停止点

保留250/8初始失败、258矩阵中的143两FAIL、N5显式配置/时钟前提适配及主机指令guard耗尽、夹具初期失败、原矩阵输入稳定性失败，以及5组main历史失败。不得覆写旧记录来消除版本差异。

最终软件报告必须逐项使用PASS / FAIL / BLOCKED / NOT_RUN / NOT_VERIFIED。完成软件资料后以 `M1_READY_FOR_REVIEW` 提交独立审核，并在 `READY_FOR_USER_CODE_REVIEW` 等待用户亲自认可；两者都不是 `READY_FOR_MERGE`。即使后续达到可合并状态，也需要用户单独授权，禁止自行创建PR、合并main、操作板卡或改写历史。
