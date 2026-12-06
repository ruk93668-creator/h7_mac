# H3 原始25包与六帧复核 R1

## R1 更正：原ZIP确实包含PCAP

此前未发布草稿错误地由`ARCHIVE_REPORT.pcap_status=NOT_PROVIDED`推断ZIP早于PCAP交付；该推断没有证据，现明确撤回。本次只读ZIP中央目录有8504项/8504文件，精确PCAP成员仅一项；流式读取170146908 B，SHA-256为`601e8fffc11ae691e6a3d35b62156606eec51c2c3dd78c1aa36516ce6b9f00e4`，与外部原件及原归档索引一致。整个ZIP前后SHA-256保持`bf50ee567d9f828e5f6824f71032eb835a13537be81a4c7c06aa507c4d09b854`。原档报告字段错误的机械生成原因仍NOT_PROVEN，不推测时间先后。详见`ZIP_PCAP_MEMBER_RECHECK.json`。未重跑25包审计，以下逐包/六帧事实继续引用原成功`attempt_03`JSON。

原未发布草稿及其SHA保留，禁止作为最终报告复制：`PACKET_RECHECK_REPORT.md`、`PACKET_RECHECK_SUMMARY.json`；`finalize_packet_recheck.py`含同样错误生成语句，保留为历史工具记录，不应重新执行生成最终材料。原先`OUTPUT_SHA256*`仅索引当时草稿，R1以新清单为准。

本次离线审计执行 **PASS**；历史 H3 验收仍为 **FAIL**，没有修改任何原始证据、接收器或原结论。

原始 PCAP：`H3_VIDEO_02_original.pcapng`，170146908 B，SHA-256 `601e8fffc11ae691e6a3d35b62156606eec51c2c3dd78c1aa36516ce6b9f00e4`。
原始 ZIP：`H3_FAIL_20261205_ORIGINALS_01.zip`，620438538 B，SHA-256 `bf50ee567d9f828e5f6824f71032eb835a13537be81a4c7c06aa507c4d09b854`。

## 逐包事实

直接流式读取原PCAPNG共123030个EPB，协议/地址筛选121820个视频UDP数据报；未重复导出巨型tshark文本。
复用旧76075行映射中的PCAP包号，但**重新从原PCAP读取每个payload**，核对原journal的peer、长度、SHA及原bin的实际字节。76075/76075按序完全匹配。重建的“4B大端长度前缀+UDP payload”记录链SHA与整个原`datagrams.bin`完全一致。旧映射与实际数据链均通过复核，绝非仅相信旧报告。

原接收首尾锚点为PCAP包400至76742。其间恰有25包存在PCAP、却不存在76075行journal的任何payload SHA，也不在对应持久化bin记录中：

| PCAP包号（Wireshark frame.number） | 包数 | 对应帧 |
|---|---:|---|
| 53621–53625 | 5 | 5841、5842 |
| 65042–65051 | 10 | 7109、7110 |
| 74912–74921 | 10 | 8205、8206 |

`attempt_03/TWENTY_FIVE_PACKET_RECHECK.json`逐包列出PCAP包号、Frame ID、JPEG偏移、UDP payload长度、JPEG片段长度、完整UDP payload SHA-256、JPEG片段SHA-256和`journal_sha256_match_count=0`。完整UDP payload包含28B H7头，JPEG片段SHA不包含该头；两种长度和哈希明确区分。

## 六帧重组

每帧均从原PCAP取9个分片，偏移覆盖完整、无重复，长度、CRC32及Pillow完整320×240解码通过。重建JPEG的SHA与上次独立审计保存的六份JPEG实际文件一致。

| Frame ID | JPEG B | journal缺片数 | 缺少JPEG偏移 | CRC32 | PCAP重组/解码 |
|---|---:|---:|---|---|---|
| 5841 | 11548 | 4 | 6820, 8184, 9548, 10912 | `dc08baf6` | PASS |
| 5842 | 11558 | 1 | 0 | `3faa37b6` | PASS |
| 7109 | 11531 | 1 | 10912 | `25eeec09` | PASS |
| 7110 | 11533 | 9 | 0, 1364, 2728, 4092, 5456, 6820, 8184, 9548, 10912 | `797a73cc` | PASS |
| 8205 | 11496 | 4 | 6820, 8184, 9548, 10912 | `c24d9559` | PASS |
| 8206 | 11545 | 6 | 0, 1364, 2728, 4092, 5456, 6820 | `5f71b058` | PASS |

上述“PASS”仅指PCAP内重组的数据完整性，**不是原接收器成功收到六帧**。原接收完成帧中这六帧仍缺失。7110的全部9片都未进入journal；其余五帧各有部分片段记录。

## 失败与根因边界

固定首300帧结果仍为25.3454268034 FPS；全应用流仍为8401帧/359.094秒，诊断23.3922037127 FPS，不能用固定窗覆盖全流和closure失败。原closure的3次超时、2次淘汰及6个缺失Frame ID保持原记录。
`CAPTURE_SUMMARY.json`仍有`operator_closed_before_stop_evidence`，记录时间2026-12-05T11:00:38.546344+00:00，整体FAIL未变。该工具事件名称不构成实际Windows故障、操作者动作或硬件STOP时刻的独立证明。

**已证明边界**：这25个具体UDP payload已到达PC抓包点，却未进入原接收应用的持久化journal/bin。因此，用“板端没发出”或“这25包都未到PC抓包点”解释它们，与原件不符。
**NOT_PROVEN**：具体Windows驱动、socket接收缓冲、调度停顿或持久化故障。未独立复现真实OS故障。PCAP不能单独定位接收链路各层，也不能将一般链路/抓包丢包机制整体排除。MDIO根因仍NOT_PROVEN；未制造物理延迟或STOP验收结果。

## 原件与Temp5保护

`attempt_03/PROTECTED_SHA256_BEFORE.json`和`AFTER.json`覆盖25份关键原件：PCAP、ZIP、原bin/jsonl/帧日志、原FAIL和STOP记录、旧映射/六帧报告、归档索引/报告、冻结解析器及Temp5。前后字节数/SHA全部一致。
Temp恰好五C/H均仍存在，且与既有`TEMP_FIVE_PRESERVATION.json`冻结SHA逐项相同；本次没有删除或改动Temp。ZIP只重核整个文件SHA，本次没有重复做全部8504成员核验。原ZIP实际包含`H3_V3_20261205_02_session/H3_VIDEO_02_original.pcapng`，成员170146908 B、SHA-256与原PCAP完全相同；原`ORIGINAL_INPUT_INDEX.json`也已列出该成员。原`ARCHIVE_REPORT.json`的`pcap_status=NOT_PROVIDED`字段与实际内容矛盾，属于错误元数据，保持原样。错误字段的生成原因NOT_PROVEN，撤回旧草稿的交付先后推断。

新审计工具的两次失败也保留：attempt01遗漏原bin每包4B长度前缀；attempt02读取旧报告时未兼容7110的`journal=null`整帧缺失分支。两次均为新审计脚本错误，未改生产、测试或原件；attempt03按冻结格式成功完成全部核验。原脚本、前置哈希和FAIL JSON均保留。

可提交的小型结果：本报告、`PACKET_RECHECK_SUMMARY.json`及`attempt_03`内三个逐包/逐帧/完整映射摘要、前后保护清单、代码输入、执行结果。未复制PCAP或ZIP到新目录，也未生成庞大重复导出。
