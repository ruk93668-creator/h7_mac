# 25 FPS候选实板验收：H0采样通过，H1被控制器阻塞

本轮状态：**H0已采样基础项目符合要求，H1 BLOCKED_CONTROLLER_BUSY，视频与25 FPS NOT_RUN**。正常STOP收尾的已采样字段符合预期。报告供独立审核，不宣布UDP Video整体验收通过。

## 固件身份与下载历史

软件代码78278968afafe881f8bda2584c490206ef9a191a，交付dcdf1e60fa6ee69c6a7b3319dcfdb7906af69545。用户最初仍打开旧A3工程并下载087feb7…镜像，记录保留。随后用户打开正确25 FPS工程，执行了中止的手工重编译；首次下载Internal DLL Error失败，第二次12:09:41报告Programming Done / Verify OK。

当前AXF全文件SHA为f6bc2b33a145cd1e47434260bfc634508176d93f411b353671988faf82285afd，与原交付af9d…不同，不把它记成同一AXF。官方fromelf重新提取HEX后SHA仍为ec254a6cc9ec51ceca850c1a99f7afd8555333ae234c953e03751c570047c094；独立ELF/IntelHEX比较确认0x08000000–0x08037037共225336 B装载字节完全相同，入口0x08000299一致，MAP仍为e9bb4360…；六个生产文件与7827896一致。

因此本轮按“新AXF身份、与审核HEX的Flash装载字节等价”记录。AXF文件变化的具体原因NOT_PROVEN；不能仅因HEX等价就推测一定是调试元数据。板端独立Flash读回NOT_RUN，下载Verify依据用户粘贴日志。旧交付清单保留原样，中止重编译不记作一次新的完整构建PASS。

## H0观测

| 检查 | 实际观测 |
|---|---|
| 控制器 | state4、fault0 |
| 网络 | flags0x13，192.168.50.2；PC192.168.50.10/24 |
| DCache/内存 | dc1、memory_valid1（固件内存窗口检查） |
| 驱动/UDP | MAC2 RUNNING，UDP PCB1 |
| 错误基线 | MDIO首故障stage0、timeout0、DMA0、MAC0 |
| PC网络 | 4/4 Ping；抓包4请求、4匹配应答、2ARP |

H0_CONNECTIVITY_03.pcapng原文件SHA345fd07c8e3d6f2a5222aaea489c87a94c5c72288cb9902d50f079a8d0df9e38，1528 B，10包，完整解析成功。01/02抓包为空的中断历史原样保留，不当作成功线缆数据。heartbeat仅收到一次71，不伪造两次数值增长；state0→4→9说明控制器确实推进。

完整MPU Region2–6原始寄存器快照尚未采集，不将memory_valid1扩大为全部MPU实测证据。用户状态输出属于明确标注的Keil printf转录，不冒充原始仪器导出文件。

## H1实际失败与范围

普通发布STREAM_START（预定operation2、revision2）后，用户观测state4、result=-5。命令未被接纳，未确认Camera START。原接收器真实结果FAIL，180.047 s超时，0数据报、0完整帧；原JSON不改写为PASS或NOT_RUN。H1_FIRST_FRAME_01.pcapng原文件SHAe194e07a13e11c8253c96f478ed5b1c32d7d3e67e8f1905642cdc8eca9ea1ab6，1212 B，9ARP、0UDP，可完整解析。

阶段归类为控制器准入阻塞，视频数据路径和25 FPS均NOT_RUN。零CRC计数来自零帧，不代表CRC验收通过。未清私有pending，未用断点制造准入窗口，未重用被消耗的revision；没有绕过现有生命周期。

## 正常收尾

用户按公开STOP（预定operation3、revision3）执行后：state9、result0、MAC1 READY、UDP PCB0。支持此次停止和UDP PCB释放的已采样判断，不冒充全部PBUF/Heap/Camera Lease实时统计，也不记作H5异常恢复或100轮生命周期通过。本助手只操作PC工具，未连接调试探针、复位或烧录开发板。当前PC接收/抓包工具已结束。

## 后续范围

H2/H3/H4/H5均NOT_RUN。继续前需要独立验收控制器整改、真实Mailbox/Queue软件回归和新验收包审核；不需要为此更改生产UDP、NetworkService、Camera或内存配置。设计范围见CONTROLLER_REMEDIATION_PROPOSAL.md，本归档没有实施软件整改，也没有生成或自动烧录新镜像。

所有原始PCAPNG、工具JSON、输出/错误日志及明确标注的用户转录按字节复制；文件大小和SHA见ARCHIVE_INDEX.json与SHA256SUMS。AXF/HEX/MAP等生成产物留本地，由索引列出完整路径和SHA，不提交构建对象或依赖运行库。历史失败不删除。
