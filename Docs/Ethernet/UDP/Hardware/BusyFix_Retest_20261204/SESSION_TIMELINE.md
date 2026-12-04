# BUSY 专项复验会话时间线

以下按归档事件的相对先后排列。除下载转录给出的时间外，不补造精确时刻；两次会话以意外复位分界。不同revision属于不同会话的编号空间，不能跨复位推断同一命令身份。

## Session A：首次下载、QUERY窗口与两轮首帧

| 顺序 | 现场记录 | 结论及边界 |
| --- | --- | --- |
| A01 | [下载转录](Evidence/H1_DOWNLOAD_USER_TRANSCRIPT_01.txt)：20:02:42 DLL失败，20:03:11 Verify OK | 失败保留；确切下载器根因NOT_PROVEN，独立Flash readback NOT_RUN |
| A02 | [IDLE](Evidence/H0_IDLE_RECORD_01.json)：state0/fault0，heartbeat156→223 | 用户Keil文本采样，未启动相机 |
| A03 | [H0](Evidence/H0_NETWORK_READY_RECORD_01.json)：revision1、state4、flags0x13 | 静态192.168.50.2就绪 |
| A04 | [QUERY窗口](Evidence/H1_PRESTART_QUERY_RECORD_01.json)：id2177、service5/op19、in0 | 存在控制器QUERY意图，尚未入Mailbox |
| A05 | [原不一致读数](Evidence/H1_CONTROL_RECORD_01.json)：accepted1/fr0，后state6 | 缺少逐次时间边界，原因不猜测 |
| A06 | [START确认](Evidence/H1_CONTROL_RECORD_02.json)：accepted2、fr2、DISPATCHED | 已接纳rev2；未人工清pending |
| A07 | [首帧](Evidence/H1_01/H1_PCAP_REASSEMBLY_01.json)：6690 B、CRC bb1e5b7c | live与PCAP重组一致、320×240 |
| A08 | [首次STOP](Evidence/STOP_RECORD_01.json)与[池补采样](Evidence/STOP_POOLS_AND_H0_RESTART_PREP_RECORD_01.json) | DONE9、fault0、owner/池0、MAC READY；STOP实际revision未在该STOP采样记录给出 |
| A09 | 同一[补采样记录](Evidence/STOP_POOLS_AND_H0_RESTART_PREP_RECORD_01.json)确认H0 rev4 | 新一轮Network就绪，仍未启动相机 |
| A10 | [QUERY窗口RESTART rev5](Evidence/RESTART_RECORD_01.json) | QUERY id非零；精确ID及in未采样；回到H0_READY、UDP PCB1 |
| A11 | [相机START rev6](Evidence/AFTER_RESTART_STREAM_CONTROL_RECORD_01.json) | accepted6、fr6/DISPATCHED、STREAMING6/fault0 |
| A12 | [第二首帧](Evidence/H1_AFTER_RESTART_01/AFTER_RESTART_PCAP_REASSEMBLY_01.json)：2554 B、CRC b8d8a031 | 与live逐字节相同 |
| A13 | [意外复位](Evidence/ACCIDENTAL_RESET_RECORD_01.json) | 旧STOP rev7未观察；不以复位后清零追认 |
| A14 | [保全清单](Evidence/PRE_RESET_FILE_INVENTORY_01.json) | 在复位事件后创建，43个已有原件逐SHA保留；文件名不表示复位前已生成 |

## Session B：新会话、revision误复用及最终STOP5

| 顺序 | 现场记录 | 结论及边界 |
| --- | --- | --- |
| B01 | [新IDLE](Evidence/RESET_RECOVERY_01/IDLE_RECORD_01.json) | state0、op/rev0、fault0；与旧STOP7无退休证明关系 |
| B02 | [H0 rev1](Evidence/RESET_RECOVERY_01/H0_READY_RECORD_01.json) | state4、flags0x13、192.168.50.2 |
| B03 | [RESTART rev2](Evidence/RESET_RECOVERY_01/RESTART_RECORD_01.json) | accepted2/fr2、回H0_READY；此次QUERY窗口未采样 |
| B04 | [Camera START rev3](Evidence/RESET_RECOVERY_01/STREAM_RECORD_01.json) | accepted3/fr3、STREAMING6/fault0 |
| B05 | [第三首帧](Evidence/RESET_RECOVERY_01/FRAME_01/PCAP_REASSEMBLY_01.json)：10877 B、CRC a84e4b1d | live与PCAP重组一致、320×240 |
| B06 | [早期STOP接纳摘要](Evidence/RESET_RECOVERY_01/STOP_ADMISSION_RECORD_01.json) | 原摘要按当前op3/rev4和历史ok4/r0推断接纳；该解释后来被替代，原件不改 |
| B07 | [等待调查](Evidence/RESET_RECOVERY_01/STOP_PROGRESS_RECORD_02.json)、[心跳/HAL时钟进展](Evidence/RESET_RECOVERY_01/STOP_CLOCK_PROGRESS_RECORD_01.json) | state6/fault0持续，最初原因未知；不是STOP通过证据 |
| B08 | [编号诊断](Evidence/RESET_RECOVERY_01/STOP_DIAGNOSIS_RECORD_01.json)：fr4/fo4、stop0 | rev4已用于RESTART，改op3但保持rev4没有新STOP；现场符合源码契约，精确操作时序NOT_PROVEN |
| B09 | [新STOP rev5](Evidence/RESET_RECOVERY_01/STOP_REV5_DONE_RECORD_01.json) | 用户确认ok5/r0、DONE9/fault0 |
| B10 | [最终资源](Evidence/RESET_RECOVERY_01/STOP_REV5_RESOURCES_RECORD_01.json) | owner/uncertain/cleanup、UDP/TCP PCB/SEG/PBUF/MEM全0，MAC READY1 |
| B11 | [最终保全](Evidence/FIRMWARE_AND_TOOL_PRESERVATION_01.json) | 保护文件与工具SHA、原PCAP/JPEG/报告、旧43项均不变；旧run助手进程检查时已退出 |

本次两份会话资料只支持专项SAMPLED结论。用户随后授权的H2使用新输出目录和独立报告，不归入上述两会话的首帧计数。
