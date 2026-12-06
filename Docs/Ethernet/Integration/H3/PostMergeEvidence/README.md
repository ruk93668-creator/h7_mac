# Post-Merge 证据索引

本目录为 2026-12-06 收尾核验的小型文档/审计证据快照，代码基线是 `e5c99ff274b5f99792a9a8d31dffc21deee6ac09`。不包含新的正式固件、实板测试或接收会话。

子审计 JSON 中的 `head_after=e5c99ff`、`git_write=NONE` 描述各只读子任务执行时的状态；主任务随后正常提交、推送本次新增文档。正式构建和输入一致性结论仍绑定上述代码基线，不宣称该文档提交重新执行了构建。

| 目录/文件 | 内容和证据范围 |
|---|---|
| `Packet/PACKET_RECHECK_REPORT_R1.md` | 最终复核说明；离线审计 PASS，历史 H3 接收器 FAIL 保留 |
| `Packet/PACKET_RECHECK_SUMMARY_R1.json` | 原 PCAP/ZIP SHA、76075 包记录逐字节复核、25 包与六帧的结果摘要 |
| `Packet/attempt_03/TWENTY_FIVE_PACKET_RECHECK.json` | 每包 Wireshark 编号、Frame ID、偏移、UDP/JPEG 长度、两种 SHA 和原 journal 匹配数 0 |
| `Packet/attempt_03/SIX_FRAME_RECHECK.json` | 六帧覆盖、缺片、CRC、320×240 解码与旧重组 JPEG SHA |
| `Packet/ZIP_PCAP_MEMBER_RECHECK.json` | 实际 ZIP 中 PCAP 成员存在、长度/SHA/CRC 核验；不是用旧状态字段推断内容 |
| `Packet/attempt_03/PROTECTED_SHA256_BEFORE.json` / `AFTER.json` | 25 个关键原件、失败记录与 Temp 五文件的保护清单 |
| `M1Inputs/BUILD_INPUT_CONSISTENCY.md` / `.json` | 三个正式配置与 M1 的消费源码/头文件、工程、Scatter、响应参数及 HEX 一致性，含明确限制 |
| `M1Inputs/CONSUMED_INPUT_SHA256_COMPARISON.json` | 351/351/116 个仓库消费输入及外部头文件逐项绑定 |
| `M1Inputs/FREEZE_PROVENANCE_AND_ROOT_TREES.json` | 清单来源、构建报告冻结、最终交付和合并提交四阶段来源 |
| `M1Inputs/FORMAL_CONFIGURATION_AND_SCATTER_COMPARISON.json` / `PROFILE_COMPARISON.json` | 完整配置、实际参数及产物的逐配置对照 |
| `M1Inputs/PROVENANCE_BINDING_SUPPLEMENT.md` / `.json` | 保留的 M1 项目/命令/BAT/响应文件的补充溯源及限制 |
| `Status/STATUS_MATRIX.json` | 软件正式构建、软件总矩阵、接收器和硬件 NOT_RUN 的分范围状态 |
| `Status/INPUT_SHA256_BEFORE.json` / `AFTER.json` | 203 项状态复核输入保护，包含旧证据、Temp 和用户 RTE |
| `FILE_PROVENANCE.json` | 本目录逐文件来源、字节数、SHA 及未上传内容说明 |

## 原件及历史保留

原件位于 `D:/32/STM32H7/h7_mac_wk/output/Ethernet/hardware/` 下的 `H3_V3_20261205_02`、同名 `_session` 和 `H3_FAIL_20261205_archive_01`。原 PCAP 为 170146908 字节，SHA256 `601e8fffc11ae691e6a3d35b62156606eec51c2c3dd78c1aa36516ce6b9f00e4`；原 ZIP 为 620438538 字节，SHA256 `bf50ee567d9f828e5f6824f71032eb835a13537be81a4c7c06aa507c4d09b854`。

ZIP 内实际有同一 PCAP 成员，旧 `ARCHIVE_REPORT.json` 的 `NOT_PROVIDED` 是错误元数据。其生成原因仍 NOT_PROVEN；不能从这个字段推断 ZIP 生成与 PCAP 交付的先后顺序。原件和旧报告都没有改写。

本目录没有新增上传 PCAP、ZIP、原 JPEG/视频、原接收二进制或 AXF/HEX/MAP。JSON/哈希是索引和核验事实，不代替原件，也不是原采集时 manifest。

本次本机完整输出保留在 `D:/32/STM32H7/h7_mac_wk/output/H3_post_merge_closure_20261206_01/`。两次新审计工具的封装/旧字段读取错误、原未发布草稿和哈希均保留。原草稿曾从 `NOT_PROVIDED` 无依据推断 ZIP 不含/早于 PCAP，交叉复核后按实际 ZIP 成员更正为 R1；该草稿及错误生成器不作为本次提交的最终材料。更正发生在新审计报告，不是修改历史抓包、验收结果或原归档报告。

## 重放和工具边界

`M1Inputs` 中的只读脚本用于复核冻结输入，需要本机保留的原构建证据；应指定新的空输出目录，不能在历史证据目录原地重跑。脚本不编译、不烧录、不修改 Git。报告中的本机绝对路径是来源位置，不表示这些原件已在 GitHub 提供。

本轮只新增主线文档和核验证据，未修改生产 C/H、正式工程、原测试断言或 Temp。核验完成不关闭 Windows/Socket 具体丢记机制、MDIO 根因、物理延迟或正式产品实板 NOT_RUN。
