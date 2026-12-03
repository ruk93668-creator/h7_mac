# U1-C H2 连续100帧实板验收

## 结果与审核边界

READY_FOR_REVIEW。执行及内部数据复核满足用户列出的H2门槛，等待用户独立审核正式判定。没有执行H3，H4为NOT_RUN，H5仍等待控制器BUSY整改、软件回归和独立审核。

本轮沿用H0/H1已运行的Camera会话、原验收固件和临时防火墙规则，未重编译、烧录、重启Camera/NetworkService，未通过Keil修改控制器变量。没有新增或修改生产源码、接收器代码或控制器代码。

| 身份 | 值 |
| --- | --- |
| 验收日期 | 2026-12-03 |
| 软件冻结提交 | 5795db9a772e335ae1411f1968f8744b734ac2df |
| H0/H1证据父提交 | 359f8846aed6b84b3a3eaa1d2e4a591ad0683e0f |
| 固件AXF SHA-256 | 087feb7ade0af696a256fff9bdff4c5f2a558c32e683cbf24cdab897f661493d |
| 数据流 | 192.168.50.2:49153 → 192.168.50.10:5600 |
| 网口 | 以太网3，100 Mbps，192.168.50.10/24 |
| 接收器SHA-256 | 43b3ad78f02d97530fb6d5f381819bfe99d400bbb8100a8b93f59546b60a4edd |
| Frame timeout / MAX_PENDING | 原值500 ms / 2，未改变 |
| 自动QUERY | 原验收固件配置100 ms仍保留；未关闭，实际QUERY次数未采样 |

## 原接收器执行

在冻结候选根目录执行现有udp_video_receiver.py，参数与用户指令一致，工作目录输出路径是全新的UDP_U1C_H2_20261203_01。

~~~powershell
python -B Tests/Ethernet/UdpVideo/udp_video_receiver.py --bind 192.168.50.10 --peer-ip 192.168.50.2 --port 5600 --output-dir "$run/frames" --limit 100 2>&1 | Tee-Object "$run/H2_RECEIVER_SUMMARY.json"
~~~

接收器达到100个完整帧后自行退出，原退出码0。本轮未追加启动残帧过滤、没有重置接收过程中的统计，也没有增加重试或修改Socket缓冲区。原工具不直接解码保存的JPEG，解码由同一冻结JPEG验证函数在接收结束后逐张执行。

[原始接收统计](Evidence/H2_RECEIVER_SUMMARY.json)：

~~~json
{
  "datagrams_received": 756,
  "invalid_datagrams": 0,
  "foreign_datagrams": 0,
  "duplicate_fragments": 0,
  "retired_fragments": 0,
  "conflicting_frames": 0,
  "crc_errors": 0,
  "timed_out_frames": 0,
  "evicted_frames": 0,
  "completed_frames": 100,
  "completed_bytes": 964017,
  "display_rejected": 0
}
~~~

## 逐项门槛

| 检查 | 结果 |
| --- | --- |
| 完整帧与保存文件 | 100帧，100张JPEG |
| CRC errors | 0 |
| invalid datagrams | 0 |
| conflicting frames | 0 |
| timed_out frames | 0 |
| evicted frames | 0 |
| foreign datagrams | 0 |
| duplicate fragments | 0，原计数独立保留 |
| retired fragments | 0，原迟到/退休片段计数独立保留 |
| JPEG完整解码 | 100/100，全部JPEG 320×240 |
| 同帧字节与PCAP | 100/100完全一致，逐帧CRC32及SHA-256记录 |
| Frame ID | 37689–37788，99个相邻差值均为1 |
| 缺失Frame ID | 0 |
| 完整帧重复/逆序/重置迹象 | 均为0 |
| 所选帧内片段偏移乱序 | 0，由原始PCAP偏移顺序推导 |
| IP分片 | 所选756包均无IP分片 |
| UDP length | 最大1400 B，含8 B UDP头 |

[逐帧结果CSV](Evidence/H2_FRAME_RESULTS.csv)列出接收顺序、Frame ID、发送端timestamp_ms、JPEG长度、CRC32、SHA-256、解码、对应PCAP包号及接收时间。100张原始JPEG保存在Evidence/frames，原字节均未改变。

原CLI没有暴露最终pending_count，也不会在limit100退出后再expire。100帧恰需756个唯一分片，与实际收到756包完全相等；其它分类计数均为0，未核算片段为0。对相同100帧的PCAP回放也得到pending_count=0。因此本轮没有用忽略起始残帧或清空统计的方式制造零错误。

## FPS与吞吐量

| 指标 | 实测及口径 |
| --- | --- |
| 帧率 | 13.078158 FPS，99个帧完成间隔 / 7.569873300 s |
| JPEG有效载荷 | 964017 B |
| JPEG统计窗 | 首帧首片至末帧末片，7.606439000 s |
| JPEG有效载荷速率 | 126736.966 B/s，约1.013896 Mbit/s |
| H7 UDP载荷 | 985185 B，包含H7分片头 |
| UDP长度总和 | 991233 B，包含UDP头 |
| IP长度总和 | 1006353 B，包含IPv4头 |

这些是本次短时间100帧窗口的接收/载荷统计，端到端延迟尚未测量。没有把接收器进程启动耗时或Sender MCU uptime当成网络帧率、H3延迟或H4长稳时长。

原始PCAP精确边界：

- 包1866，首帧首片：1796269390.715922900。
- 包1873，首帧完成：1796269390.752488600。
- 包2621，末帧完成：1796269398.322361900。

[十进制精确计算](Evidence/H2_TIMING_EXACT.json)保留原始epoch字符串及计算公式。初步H2_ANALYSIS使用二进制浮点epoch，仅在亚微秒表示的末位有差异；正式呈现使用上述原始时间的十进制差值。

## 原始抓包与同帧闭环

[H2原始PCAPNG](Evidence/H2_100_FRAMES_01.pcapng)：

- 长度：19569640 B。
- SHA-256：e9d5cded61d3f14fbaf81c59c9b5f2b23b1ef85797f18ebccb9b2adc46d80db3。
- TShark完整解析14187包，退出0、stderr空。
- 100张保存JPEG对应包1866–2621，是连续的756个包，没有其它Frame ID混入该目标窗口。
- 原始抓包包含接收器启动前后的持续流；原文件不裁剪。H2统计只使用保存的100个Frame ID对应窗口。
- 每张JPEG均由冻结Receiver从原包重组，随后调用原validate_first_frame完成CRC、JPEG verify、load及320×240检查，并与实时保存文件逐字节比较。
- 所有分析及归档前后，原PCAP SHA保持一致。

[目标包CSV](Evidence/H2_TARGET_PACKETS.csv)保留756片的包号、偏移、有效载荷、UDP/IP长度与IP分片标志。[分析JSON](Evidence/H2_ANALYSIS.json)保留全部原计数和100帧记录。报告中的缺帧结论限定于37689–37788；开始Frame ID较大反映沿用既有会话，不视为历史丢帧。相机采集总丢帧、MAC/DMA错误计数和池/栈高水位未在本H2窗口采集，不扩展为全系统零错误结论。

抓包停止使用终端Ctrl+C，宿主返回码1；原始文件完整解析无错误，目标100帧全部可复核。保留该实际停止方式，不把它改写成采集进程退出0。

## 环境和保护

原配置每100 ms自动QUERY仍在验收控制器内，BUSY调度/命令接纳问题尚未整改。本轮完全不发布新生命周期命令、不使用断点窗口、不暂停Camera会话以配合测试，不关闭QUERY来提升性能。

临时允许规则H747_H1_UDP5600_20261203保持原范围，未新增或修改防火墙规则。Camera会话按用户要求继续运行；本轮电脑接收和抓包进程均已退出。

[源文件保护记录](Evidence/H2_SOURCE_PROTECTION.json)核对1496个原生产输入及7个验收shipping输入与冻结清单相同，接收器和JPEG验证器SHA相同。用户原工作区RTE_Components.h前后SHA仍为：

270b61dded9e5eeb243f633224ced83b1c81bc11f38abf5bc68e9d03d072ba8d

本次Git仅新增H2原始数据副本和报告，不新增源码或重写H0/H1历史失败记录。完整文件和原运行目录副本逐项SHA见RUN_FILE_LIST.json与SHA256SUMS。

## 后续门禁

- H2：等待用户独立审核；当前READY_FOR_REVIEW。
- H3：NOT_RUN，须H2独立审核PASS后再执行实时显示。
- H4：NOT_RUN；沿用会话的总运行时长不计作30分钟长稳验收。
- H5：等待控制器整改、软件回归及独立审核。本轮不绕过该门禁。

没有修改main、合并分支、创建PR或进行固件重建/烧录。
