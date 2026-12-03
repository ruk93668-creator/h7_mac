# U1-C 实板验收 H0/H1

## 判定

H0 PASS，H1 实时首个完整 JPEG PASS，同帧原始抓包复核 PASS。H2、H3、H4、H5 均为 NOT_RUN。

本报告仅覆盖已执行项目。软件基线为 5795db9a772e335ae1411f1968f8744b734ac2df，固件沿用已冻结的 A1–A3 AXF，SHA-256 为 087feb7ade0af696a256fff9bdff4c5f2a558c32e683cbf24cdab897f661493d。本轮没有重建或修改固件。用户执行板卡下载、运行、断点及调试命令；助手执行电脑侧抓包、接收、解析和归档。

验收日期：2026-12-03。分支：codex/ethernet-udp-video-acceptance-a0-a3。证据提交号由包含本报告的 Git 提交及最终交付消息确定，软件基线继续固定为上述 SHA。

## H0

| 项目 | 实际证据与结果 |
| --- | --- |
| 固件 | AXF/HEX/MAP 与冻结清单及实际构建目录逐一 SHA 核对一致 |
| 下载器校验 | 用户 Keil 原始日志 Erase Done、Programming Done、Verify OK，完成时间 09:42:56 |
| 独立 Flash Readback | NOT_RUN |
| PC | 以太网 3，192.168.50.10/24，直连路由，100 Mbps |
| 板端 | 192.168.50.2，MAC 02:47:47:00:00:01 |
| 控制器 | 初始 state=0、heartbeat=48、first_fault=0；启动后 state=4、fault=0 |
| 网络状态 | flags=0x13，Link、IPv4、UDP Video 就绪，HTTP/TCP listener/client 标志关闭 |
| DCache/内存 | dc=1、memory_valid=1，完整 MPU 原始区域读回 NOT_RUN |
| MAC/UDP | MAC state=2、UDP PCB used=1 |
| ARP | 原始包7：板卡查询电脑192.168.50.10；包8：电脑回应 |
| Ping | PC 从192.168.50.10发送4次，收到4次，丢失0 |
| Camera READY 边界 | H0 原始抓包内板端目标UDP5600视频数据报为0 |

H0 原始 PCAPNG 为 Evidence/H0/H0_NETWORK_01.pcapng，SHA-256 为 c76e074af5566caf9e800ba9aeea5206c270aa779ddfe3c1a7620409a9d0c500。原始 Keil 文字和用户“符合预期”类确认分别标明来源，不将确认文字改写成伪造的逐行原始输出。

## H1 最终实时结果

| 指标 | 实测 |
| --- | --- |
| 协议与模式 | 项目 H7 UDP Video V1，STATIC，Profile 1 |
| 地址/端口 | 192.168.50.2:49153 → 192.168.50.10:5600 |
| 结果 | PASS，原接收进程退出码0 |
| Frame ID | 9778 |
| 发送端 timestamp_ms 原值 | 1360540 |
| JPEG 长度 | 8632 B |
| 分辨率/解码 | JPEG RGB 320×240，Pillow verify 和 load 通过 |
| CRC32 | 5761f15f |
| JPEG SHA-256 | 9b887ff3ef587faa7d884ace81fb709bd62cc57588e1ced6af7f453111ca1aa8 |
| 实时数据报数 | 7 |
| invalid/foreign/duplicate/conflict/CRC errors | 全部0 |
| timed_out/evicted frames | 全部0 |
| 完整帧数 | 1 |
| 接收器启动至首个完整帧 | 0.172秒；端到端延迟留待H3测量 |

[原始实时 JSON](Evidence/H1_ATTEMPT_04/H1_FIRST_FRAME_04.json) · [原始实时 JPEG](Evidence/H1_ATTEMPT_04/H1_FIRST_FRAME_04.jpg)

这里验收首个完整接收帧，strict_single_wire_frame=false。Camera 已在同一运行会话持续发送；Frame ID 9778 前的帧发生在本次 Socket 启动前，不能据此计算丢帧。本轮没有验证标准 RTP/JPEG 或 RTSP 兼容性。

## 同一帧的原始抓包复核

最终原始 PCAPNG 为 Evidence/H1_ATTEMPT_04/H1_FIRST_FRAME_04.pcapng，长度3664468 B，SHA-256：

1dac708ddaf16f5a973357bf3126c05d4a291c1af99145ceb3014b39f98abbeb

TShark 完整解析2742个包，退出码0，无解析错误。独立复核与可复现脚本均使用冻结的 Receiver 和原 JPEG 校验函数。

| PCAP 包号 | 完整 JPEG 内字节偏移 | JPEG 有效载荷 B |
| --- | ---: | ---: |
| 1359 | 0 | 1364 |
| 1360 | 1364 | 1364 |
| 1361 | 2728 | 1364 |
| 1362 | 4092 | 1364 |
| 1363 | 5456 | 1364 |
| 1364 | 6820 | 1364 |
| 1365 | 8184 | 448 |

偏移对应本项目完整 JPEG 的分片位置；不将其描述为 RFC 2435 Scan 偏移。7个数据报重组8632 B，逐字节等于实时保存的 JPEG，CRC32及SHA-256与同一帧头部和实时结果一致。UDP length 最大1400 B，目标7包均无IP分片。抓包在所有分析前后哈希不变。

回放从抓包首包到目标帧共经过195个完整帧，错误计数为0。该前缀回放用于定位同一帧，H2 连续100帧的正式实时统计仍为 NOT_RUN。

[同帧复核JSON](Evidence/H1_ATTEMPT_04/H1_MATCHED_FRAME_04.json) · [片段明细](Evidence/H1_ATTEMPT_04/H1_MATCHED_FRAME_04.tsv) · [复现脚本](Evidence/H1_ATTEMPT_04/H1_RECHECK_PCAP_04.py)

## 全部尝试与失败保留

| 尝试 | 原工具结果 | 实际发现 | 当前解释 |
| --- | --- | --- | --- |
| 01 | FAIL，300秒超时，接收0报文 | state4、result=-5、accepted_revision1；发布编号2未接纳；原始抓包无视频 | Camera START未执行，JPEG校验 NOT_RUN |
| 02 | FAIL，300秒超时，接收0报文 | op2/rev3，accepted1/rejected3，pending4991/state4；原始抓包无视频 | 临时断点流程尚未证实清空已执行；保留未接纳记录 |
| 03 | FAIL，300秒超时，Socket接收0报文 | 用户F10越过清空后pending0/state4，停在242行，再发布op2/rev4；真实抓包出现视频 | Python Public UDP显式Block阻止入站；离线首帧5553 B、CRC92606d47、320×240通过；当轮实时结果仍为FAIL |
| 04 | PASS，接收7报文、1完整JPEG | 用户仅调整PC防火墙，Camera/固件/网络地址均未重启或修改 | 当前报告的实时首帧通过，并与同帧PCAP字节匹配 |

所有原 FAIL JSON、原始 PCAPNG、用户调试输出、stdout/stderr 均按原字节复制到各 Evidence/H1_ATTEMPT 目录。没有用离线通过覆盖尝试03的实时失败，也没有删除失败记录。

临时抓包由终端Ctrl+C停止时，最后一轮宿主返回码为1；保存的PCAPNG完整解析无错误且目标7包完整。记录该停止方式，不能伪称所有采集进程均以0退出。

## 控制器交互问题

NEEDS_FIX / 待独立审核：验收控制器的周期QUERY占用单个pending时会拒绝人工非STOP命令；被读取过的revision不能重复发布。普通发布编号2、3均返回SYS_ERR_BUSY。

本轮采用已记录的调试窗口：用户在Acceptance_Finish第240行停住、移除临时断点、F10执行ClearPending，确认pending=0、state4、uncertain=0、first_fault=0、network first_fault=0，且黄色执行行242，然后发布编号4。没有修改源码、内部pending字段、服务所有权或生产行为。

首次仅依赖断点位置的操作没有获得接纳，不能声称该窗口当时已经被验证。此交互问题应作为软件问题独立整改/审核；本轮数据路径通过不代表该问题已经修复。H5 生命周期/恢复也没有执行。

## 电脑防火墙与会话状态

以太网3是Public。原有效策略启用Public防火墙，默认入站Block，另有针对Python311的显式Public UDP Block。抓包确认板卡报文目标正确，抽查首包的IPv4/UDP校验和复算正确，冻结接收器离线重组解码通过，而当时实时Socket收到0报文。

用户在管理员PowerShell停用该精确UDP Block，并新增 H747_H1_UDP5600_20261203：仅允许Python311、以太网3、本地192.168.50.10:5600、远端192.168.50.2、UDP、Public。公共防火墙仍启用，原TCP Block未安排修改。核对前后策略后，原接收工具在同一Camera运行会话立即成功。

原策略和实际放行范围见 Evidence/H1_ATTEMPT_03/H1_FIREWALL_BEFORE_03.json、H1_FIREWALL_AFTER_03.json。临时允许规则目前保留用于后续验收；整体验收结束需由用户管理员恢复原UDP Block并删除临时允许规则。当前助手会话不具备Windows管理员身份，未代为更改规则。

整体验收结束时，用户可在管理员PowerShell恢复原规则：

~~~powershell
Enable-NetFirewallRule -Name 'UDP Query User{3DF951C1-0CC0-464D-9EE5-E5F2D79381CA}C:\users\29062\appdata\local\programs\python\python311\python.exe'
Remove-NetFirewallRule -Name 'H747_H1_UDP5600_20261203'
~~~

板卡按用户指令保持运行；网络/Camera有序STOP和资源退休为 NOT_RUN，留待后续生命周期阶段。所有助手创建的本轮接收进程已经退出，相关抓包会话已经停止，不终止用户自行启动的其他Wireshark进程。

## 软件与Git保护

核对1496个原生产输入及7个验收shipping输入，SHA与冻结构建清单完全一致。生产C/H、原Keil、Scatter、MPU/DMA、Camera、NetworkService、USB/Storage、CM4源文件均未修改；没有重建、合并main或创建PR。

原工作区用户RTE_Components.h前后SHA保持：

270b61dded9e5eeb243f633224ced83b1c81bc11f38abf5bc68e9d03d072ba8d

本次只新增验收报告、原始数据副本和复现用的离线分析脚本。RUN_FILE_LIST.json和SHA256SUMS为最终完整索引；原运行目录中的历史清单按原样保留，不回写其早期状态。

## 复现同帧核验

在有Python、Pillow和TShark的环境中，使用本仓库源码与归档的H1_ATTEMPT_04目录运行H1_RECHECK_PCAP_04.py，传入 --repo、--run、--output。输出目录须已存在，JSON/JPEG/TSV输出文件须为全新路径；可用 --tshark 指定其他安装位置。

该脚本只读取原PCAP、实时JSON/JPEG和冻结协议接收实现，重新保存同帧副本及核验JSON，不打开Socket、不操作板卡，也不修改原始抓包。
