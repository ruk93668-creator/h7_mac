# QSPI Mainline R1 全量执行交付报告

最终审核状态：**BLOCKED**。本轮已完成实际基础设施实现、软件执行、正式构建、迁移与证据交付；以下证明缺口阻止宣布完整等价或总体 PASS。实板状态：**NOT_RUN**。没有合并 main。

## 冻结输入与范围

- 分支：`codex/qspi-mainline-integration`。
- P0 冻结输入：`3f02925785c0dfda3fadbd155b01abcf46fd0e32`。
- main 比较输入：`ad559e33c7bb9985be1f5d968069dd32b50ab237`。
- 生产 QSPI 原输入：`4f1ab41fa31ffe0bb219c8c9107f8f67564a94bb`；历史夹具输入：`3a5c942dfd1420788102b11cc5271b188f319bf2`。
- 最新基础设施完整自测版本：`b8dfd4b1447287e9daf725112859485a3dd9fc2c`。最终交付提交还包括文档和审计包，完整远端 SHA 以推送核对记录为准。
- 本轮相对 P0 只修改 `Tests/QspiMainlineR1/` 与 `Docs/QSPI/TIR_*`；生产 C/H、正式 Keil、原测试断言和四套历史证据保持原字节。原工作树的用户 Keil/RTE/HEX 未被覆盖。

P0 清单原计划状态不改写；实际结果来自独立记录与本报告索引。封存完整性通过、软件功能通过、原生观察一致、输入等价和硬件验收属于不同结论。

## 执行结果

| 范围 | 实际结果 | 限制 |
| --- | --- | --- |
| 最终基础设施自测 | 191/191 PASS，0 FAIL/ERROR/NOT_RUN | 方法数不是原始 C 断言数 |
| P2 主接受矩阵 | 1,511 个唯一上下文全部映射；1,509 PASS、2 NOT_RUN | 原跳过结果保留，另有真实 AXF 补充 |
| H1 真实历史 AXF 离线补充 | 原类 10/10 PASS，无 skip | 实际新增逻辑覆盖只有原两个条件 ID；其余八项不重复累计 |
| P2 有计数器的断言 | 合计 694,410 | 其他 HAL/PC 方法没有完整动态计数器，不宣称全系统断言总数 |
| History/USB | 1,020 项：628 PASS、230 FAIL、2 TIMEOUT、160 NOT_RUN | 历史失败、超时及编译/链接非执行全部保留 |
| V3 main | 19×O0/O2，656 项：652 PASS、4 历史 FAIL | 1616 C 编译、38 链接，0 Error、4 原夹具 Warning |
| V3 candidate | 同样 656 项：652 PASS、4 历史 FAIL | 同样 0 Error、4 原夹具 Warning |
| 正式 JPEG/Raw/CM4 | 两侧共六次完整 Rebuild，均 0 Error/0 Warning | 不把原生历史夹具告警混入正式构建结论 |
| 独立 COEX 固件 | 完整 Rebuild 0 Error/0 Warning | 独立任务仅存在测试镜像 |
| 三种正式加载镜像 | 加载字节、布局、入口和 HEX 均一致 | 不要求含调试路径的 AXF 原始文件相同；无差异掩码 |
| 正式资源与 ABI | ROM/RAM/ZI/已知栈增量为 0；CM7 52/16/80 B，CM4 IPC 80 B | 完整静态栈仍包含链接器 Unknown |

V3 两侧相同的四项失败为 `product/143`（源码行 3877）与 `history_startup/31`（行 4990），各自 O0/O2；没有改旧断言。每侧四条原生编译告警均为原 `MediaLease/media_lease_test.c:541` 的不可达语句，Lease/Dispatcher 包含该夹具时出现。每侧只有 104 项具有原动态计数，共 13,820；552 项为 NOT_RECORDED，不估算。

## P4 等价性与明确阻塞

1. **原 V3 比较清单不规范。** 50 个侧组合中共 200 组生成观察器出现重复 logical_path；字节、角色和 SHA 相同，但严格比较器正确拒绝。原比较保留 BLOCKED。新生产者只合并经过实际字节核验的同身份别名，冲突仍拒绝；六项正反检查覆盖别名、角色/长度/内容冲突、篡改及用例集合不变。
2. **派生证明不能追认原清单。** 独立新根复制 76 份原输入清单并保留完整别名账本，未改原 CaseResult。规范视图的 38 组合取得 34 PASS、4 NOT_VERIFIED（原失败），656 观察差异为 0、输入/CaseResult 证明错误为 0。原清单格式仍 NEEDS_FIX，原比较仍 BLOCKED，等待独立审核。
3. **原生编译内部命令覆盖不完整。** 两侧各 1616 个 root ARMCC 参数、UID、配置域及依赖绑定独立审计通过；但 ProcessRecord 如实标记 ROOT_ONLY/POLLED_INCOMPLETE。每侧有 214 次编译观察到内部 armasm/armlink 进程而没有完整子命令。不能用正式 Keil 的完整捕获去追认这些 native 记录；该部分保持 NOT_VERIFIED。
4. **旧原生覆盖缺口没有消失。** SDRAM/DCMI 原入口只支持固定 O0，318 个旧 O2 上下文没有原生入口覆盖；新 O2 只算扩展。160 项 USB 历史布局的编译/链接前置失败继续 NOT_RUN。FIFO O0 两条原 false/FAIL 有限观察在新体系中明确分类为指令预算 TIMEOUT，原记录仍保存。
5. **旧 V3 不能全部新鲜复现。** 对 candidate 的 656 项逐例桥中，348 项通过限定的观察/源字节/实际优化核对，304 项旧入口缺依赖而未执行；另四条 USB trace 虽观察相同，但历史覆盖 patch 的目录适配不是原文件同一字节，保持 NOT_VERIFIED。完整参数、期限和适配器语义仍需独立审核。

新旧对照没有通过只比较总数来宣布等价。P2 原生桥、COEX/PC 桥及 H1 条件补充各自说明范围；完整 TIR 不能由其中局部通过推导。

## 证据导航

| 交付 | 路径 |
| --- | --- |
| 架构、模块、API、正式命令与信任边界 | `TIR_ImplementationGuide.md`、`Tests/QspiMainlineR1/README.md` |
| 原测试清单/矩阵 | 原 `TIR_P0_*`；独立 `plans/p2_inventory.json`、`plans/p3_inventory.json` |
| 完整 P2 迁移映射 | `TIR_P2_CompletionMapping.json`、`TIR_P2_FinalReport.md` |
| P2 原包及新审计子集清单 | `TIR_P2_AcceptedRuns.json`、`TIR_P2_ReviewExport.json`、`evidence/p2/accepted_v2/` |
| 真实 H1 AXF 补充 | `TIR_P4_H1_AxfSupplement.md`、`evidence/p4/h1_supplement/` |
| 正式六构建、共存构建、镜像和资源 | `TIR_P3_BuildReport.md/.json`、`evidence/p3/builds/accepted_v1/` |
| V3 全量执行、原比较、配置与辅助进程覆盖 | `TIR_P3_V3Report.md/.json`、`evidence/p3/v3_analysis/` |
| V3 无损审计包 | `evidence/p3/v3_main_chunked/`、`v3_candidate_chunked/` |
| History/USB 1020 项逐例、源码和新鲜控制 | `TIR_P4_HistoryUsb_Report.md`、`evidence/p4/history_usb_closure/`、`history_reference/`、`usb_reference/` |
| V3 旧新逐例 | `TIR_P4_V3_PerCaseMapping.json`、`TIR_P4_V3_Report.md` |
| 非破坏性退役清单 | `TIR_P5_HistoryUsb_Retirement.md`、P5 路径建议 JSON |
| 生产/历史输入完整性 | `TIR_FinalInputAudit*.json`、原 `TIR_P0_UnchangedInputs.json` |
| 当前 QSPI API/源冻结 | `TIR_QSPI_InterfaceFreeze.json` |
| P6 固件、范围、后续现场步骤 | `TIR_P6_HardwareAcceptance.md` |
| 全部文件 SHA256 | `TIR_FinalSHA256.json` 及独立 sidecar |

表中简写的文档位于 `Docs/QSPI/`，evidence/ 与 plans/ 位于 `Tests/QspiMainlineR1/`。完整本机 Run 定位、文件摘要和包含/排除规则在各 selection/报告中；Git 子集不是独立全源封包。

## 封存与交付包装

P2、H1 补充、六正式构建、COEX、历史/USB、V3 和派生比较均有独立 Run/Attempt/源字节及原始双流。先前失败、未绑定运行时的观察、捕获不完整、路径错误和磁盘不足记录均保留，没有用新成功覆盖旧失败。

两份 V3 原 journal 分别为 129,449,845 B、129,501,986 B。因 [GitHub 单文件上限](https://docs.github.com/en/repositories/working-with-files/managing-large-files/about-large-files-on-github?platform=windows)，新包装按 32 MiB 原字节分片。包保留原 selection、每片顺序/offset/长度/SHA 及整文件 SHA，正式还原后所有文件和完整 journal 摘要一致；原完整日志没有截断、归一化或删除。包装是独立子集范围，不冒充源 Run seal。

原始 CRLF 日志在 Git whitespace 检查中可能被标为行尾空白；它们按 `-text` 保留原字节，不能为了消除警告改写。源码/新设计文档的格式检查与原证据字节核验分开进行。

共享暂存区曾使 Keil 的 4305 个已暂存报告/证据文件与 V3 比较器共同进入 `f2155be6ce62a58b9fed4c7c19303d87e95a0fc3`。已逐项核对均为授权 P3 范围；保留真实历史，没有改写、强推或空提交。后续提交统一协调。

## P5/P6 与停止条件

P0 所有 deletion_authorized=false。1155 条精确路径建议均未删除、未标记已退役；因 P4 不完整，不能把旧执行器全部标为 RETIRED。只将新正式入口和迁移关系交付，不越过等价门槛。

P6 共存固件已经生成并审核范围，但没有下载许可或本轮现场结果。写策略仍 `{0,0}`，没有新实板 Program/Erase、WREN、状态改写、Flash Reset、故障注入、波形或掉电测试。历史 H1/H2 仅作历史，不追认曾取消内部 Flash 备份的 H2 下载准入。完整静态栈、实际供电/时序/长期共存继续 NOT_VERIFIED/NOT_RUN。

按 Full Execution Master Plan 的停止规则，本轮在无法证明完整 P4 等价和需要实体操作的边界停止相关工作，提交以上 BLOCKED/NOT_VERIFIED 原始证据，等待独立审核。没有降低断言、伪造输入或把 Mock 描述成实板通过。

用户另行授权的 A/B Bootloader 为后续独立任务。它可以先审计本次冻结接口与参考工程；当前 TIR 的阻塞状态、空写策略及未执行硬件条件不能被默认为已经通过。
