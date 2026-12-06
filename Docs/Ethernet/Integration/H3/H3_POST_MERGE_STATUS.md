# H3 Post-Merge 状态报告

日期：2026-12-06（Asia/Shanghai）。代码基线为主线合并提交 `e5c99ff274b5f99792a9a8d31dffc21deee6ac09`，两个父提交为 main `851c1115fe097f7fd2e0bdcaa5f7b3f8c03feb71` 和来源 `9f266106beee218f7713cc9e53c9ca3de1de5164`。

Git 状态为 **MERGED_WITH_KNOWN_ISSUES**。用户批准了带已知问题合并；这没有把 H3 FAIL 改为 PASS，也没有证明正式产品固件已经完成实板验收。

## 1. 软件、接收器与实板状态必须分开

| 对象和范围 | 真实状态 | 证据及限制 |
|---|---|---|
| 合并提交上的正式 CM7 JPEG、CM7 Raw、CM4 完整构建 | **PASS：三目标均 0 Error / 0 Warning** | 来自该提交的实际新鲜构建及完整消费输入绑定，不是本轮重新构建 |
| Supervisor、NetworkCameraAdvance、Performance25、H3 软件路径及共享资源专项 | **PASS（仅各自已执行范围）** | 与硬件传输或物理端到端延迟不是同一证据等级 |
| 完整已执行软件用例矩阵 | **FAIL 保留：514 次，512 PASS、2 历史 FAIL** | scenario143 的 O0/O2 与 M1 原结果逐字节一致；另四个 E 系列原生 runner 通过。测试夹具的 6 次 ARMCC #111-D 警告保留，不属于正式固件构建警告 |
| 历史 H3 固定首 300 帧窗口 | **PASS（部分结果）** | ID 1–300，25.3454268034 FPS，CRC/解码及该窗口顺序检查通过；不能替代整轮 H3 结果 |
| 历史 H3 接收/显示及收尾结果 | **FAIL 保留** | 原 CAPTURE_SUMMARY 记录关闭事件导致整体 FAIL；全日志缺六个完整帧、3 次 timeout、2 次 evict |
| 合并后正式产品固件的实板验收 | **NOT_RUN** | 历史 H3 使用独立派生验收固件，不能当作正式 main 固件的联合实板验收 |
| 本轮 Post-Merge 收尾的实板操作与新正式构建 | **NOT_RUN** | 本轮只新增报告、更新整改清单并离线核验已有数据/输入；未烧录、复位、接收真实视频或重跑硬件测试 |

因此，“软件构建 PASS”“接收器 FAIL”“当前正式固件实板 NOT_RUN”可以同时成立。这里的 NOT_RUN 不抹去已经发生的历史 H3 实板运行及失败。

正式构建的 MAP ROM/RAM：CM7 JPEG 与 Raw 均为 224580 / 235404 字节；CM4 为 62100 / 4752 字节。JPEG 与 Raw 实际宏分别为 1 和 0，不能仅凭体积相同认定镜像相同。

## 2. 六帧和 25 包：本轮只读复核

原 PCAP：`H3_V3_20261205_02_session/H3_VIDEO_02_original.pcapng`，170146908 字节，SHA256：

`601e8fffc11ae691e6a3d35b62156606eec51c2c3dd78c1aa36516ce6b9f00e4`

| 原 PCAP 包号（1 基） | 原接收记录缺包数 | 缺失完整 Frame ID |
|---|---:|---|
| 53621–53625 | 5 | 5841、5842 |
| 65042–65051 | 10 | 7109、7110 |
| 74912–74921 | 10 | 8205、8206 |

原接收日志为 76075 包；它们均可在原 PCAP 按完整 payload、源端口和顺序匹配。同一首末包锚点内 PCAP 为 76100 包，额外 25 包补齐上述六帧；六帧可以重组、核对长度/CRC 并解码为 320×240。第 7110 帧所有分片均未进入接收日志，因此不能由 timeout+evict=5 推算缺帧总数。

这些事实定位到 **PC 抓包点至接收持久化记录之间**。不能据此声称数据已由 recvfrom 返回、被 JPEG 解析器丢弃，或证明 Windows/Socket 缓冲、线程调度、磁盘、MDIO 中某一个就是根因。具体丢记机制仍为 **NOT_PROVEN**。

全 PCAP 为 123030 包，目标 UDP 为 121820 包；其中 45720 个目标包在原日志最后一包之后，不属于该日志的已记录区间。不能把不同范围相减后全部称为丢包。原件与旧 ZIP 内 PCAP 字节相同，旧 ARCHIVE_REPORT 的 `NOT_PROVIDED` 字段错误仍保留，未修改原档消除矛盾。

本轮逐包/逐帧复核和前后 SHA 见 [PACKET_RECHECK_SUMMARY_R1.json](PostMergeEvidence/Packet/PACKET_RECHECK_SUMMARY_R1.json)、[25 包明细](PostMergeEvidence/Packet/attempt_03/TWENTY_FIVE_PACKET_RECHECK.json)、[六帧明细](PostMergeEvidence/Packet/attempt_03/SIX_FRAME_RECHECK.json) 及 [ZIP 成员复核](PostMergeEvidence/Packet/ZIP_PCAP_MEMBER_RECHECK.json)。没有新增或替换采集时 manifest；后补审计清单不冒充原采集清单。

## 3. 与 M1 冻结正式输入的一致性

需要分别引用这些真实来源，不能混写成同一个“冻结 SHA”：

- `M1_Evidence/FINAL_INPUTS.json` 声明的 source 为 `0ee86d81996c6f3bd835f4ffff89f62f7bc476c9`，product_reference 为 `37d2a36dafb8ae53d1c79c42c640664f1acd8d3c`。
- `M1_BUILD_REPORT.md` 记录的软件冻结为 `8ef538de2d31295d8104bf5e6f3d9f2ef0a9aed6`。
- M1 最终交付为 `50ed5bcdcd4e680ad551d7a8975dda7771dd9d07`。
- 合并后的代码基线为 `e5c99ff274b5f99792a9a8d31dffc21deee6ac09`。

本轮结论为 **PASS_WITH_LIMITATIONS**：正式仓库输入/配置一致性 PASS，历史外部工具二进制和完整 Pack 安装身份仍 NOT_PROVEN。逐项证据见 [BUILD_INPUT_CONSISTENCY.md](PostMergeEvidence/M1Inputs/BUILD_INPUT_CONSISTENCY.md) 和 [JSON](PostMergeEvidence/M1Inputs/BUILD_INPUT_CONSISTENCY.json)。

- 四阶段提交在 `CM7/CM4/Common/Board/Drivers/Middlewares/ThirdParty/Platform/MDK-ARM` 九个正式构建根的 tree ID 全部相同。M1 最终交付到合并提交的变化为 43 个 Docs、1164 个 Tests 路径，不进入该正式消费集合。
- JPEG、Raw、CM4 分别核对 351、351、116 个仓库实际消费输入，逐项 SHA/blob、每个编译单元依赖集合、当前 main 与实际构建快照均匹配 M1 清单。CM4 四个 OLED `.inc` 没有被遗漏。
- 正式工程完整 Target/Group/File 配置与 Scatter 已核对；实际 C/ASM/LINK 参数仅规范输出/源根路径，不忽略宏、优化、include 顺序或链接对象顺序。JPEG/Raw 有效宏仍为 1/0。三个配置的 10/10/5 个外部消费头文件与 M1 记录 SHA 一致。
- 三份完整 HEX 与已提交的 M1 产物记录 SHA 相同；AXF/MAP 调试文件哈希不同，没有宣称整个调试镜像等价。
- 未消费 RTE 工程名注释的自动重生不是用户 RTE 修改；原采集器 FAIL 未被改写。M1 本地保留响应文件仅作补充证据，其逐文件历史哈希没有在原 FINAL_INPUTS 中记录。版本号相同不能证明历史工具链二进制身份相同。

本次状态文档对应上述代码基线；本轮提交必须严格只增加文档/审计证据。提交前再次证明正式构建输入未因本次文档提交改变，不声称本轮重新执行了三目标构建。

## 4. 保留范围及旧报告适用性

- 原始 PCAP、接收日志、JPEG、外部视频、ZIP、错误的历史元数据和全部失败记录原样保留。
- `Tests/Ethernet/MainH3/Temp/` 五个 C/H 文件全部保留；正式产品工程未链接它们。暂留文件不等于已完成清理，后续也不能只删除 Temp 而留下失效的回归/生成器。
- 旧 `CURRENT_STATUS.md`、`H3_ACCEPTANCE_REPORT.md` 等记录的是硬件运行前的软件准备阶段；保留原文和冻结哈希。本报告是合并后的新状态入口，不改写旧报告来假造历史正确。
- 新报告只索引现存原始证据，原硬件大包仍在本机保存；本轮没有另行上传原 PCAP/ZIP，不声称原始大文件已新增远端备份。
- MDIO 历史新增 66 次、本次 H3 准备至收尾 0→3 的根因与首现场归属仍未证明；真实光学延迟仍 NOT_VERIFIED。未调 PHY/MDC/超时阈值，没有恢复被取消的 H4/H5 等硬件任务。

后续工作以 [H3_POST_MERGE_REMEDIATION.md](H3_POST_MERGE_REMEDIATION.md) 为当前整改清单。该清单是待审核计划，本轮不实施任何生产整改。

新证据的来源、文件 SHA、原件保留范围及未发布草稿纠正记录见 [PostMergeEvidence/README.md](PostMergeEvidence/README.md) 和 [FILE_PROVENANCE.json](PostMergeEvidence/FILE_PROVENANCE.json)。旧报告和原始失败记录均不修改。
