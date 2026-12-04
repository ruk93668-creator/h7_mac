# BUSY 专项实板复验报告

本轮专项结果为 **PASS_SAMPLED / READY_FOR_REVIEW**：在已观察的 QUERY 窗口完成 START 与 H0_READY 状态的 RESTART，三次取得真实 JPEG 首帧，并完成两次有资源采样的有序 STOP。此结论仅覆盖下述现场样本，UDP 视频整体验收与 25 FPS 实板性能尚未通过本报告验收。

软件候选为 `codex/ethernet-udp-acceptance-busy-fix@15cfc755967809430b4d7c5077b4df146b4b9845`。用户操作开发板和 Keil；助手仅运行 PC 工具、离线完整性分析及证据整理。本轮报告不修改生产源码、固件、用户 RTE 或原始证据。

## 现场边界与结果

| 项目 | 结果 | 证据与界限 |
| --- | --- | --- |
| 下载 | 首次失败、第二次 Verify OK 为用户提供文本 | 首次 Internal DLL Error 原因 NOT_PROVEN；独立 Flash readback NOT_RUN |
| H0 网络就绪 | PASS_SAMPLED | state4、fault0、flags0x13，静态地址 192.168.50.2；PC目标192.168.50.10:5600、Profile1 |
| QUERY 窗口 START | PASS_SAMPLED | QUERY id2177/service5/op19、pending_accepted0；随后 START rev2 接纳并 DISPATCHED，无清 pending 操作 |
| QUERY 窗口 RESTART | PASS_SAMPLED | 在 H0_READY 观察 QUERY id非零后 RESTART rev5 回到 H0_READY；精确QUERY ID与pending_accepted未提供 |
| 首次 STOP | PASS_SAMPLED | DONE9、fault0、owner/uncertain0、MAC READY，UDP PCB及后补采样 TCP PCB/SEG/PBUF/MEM均0 |
| 新会话 STOP5 | PASS_SAMPLED | 明确ok5/r0、DONE9/fault0，owner/uncertain/cleanup及全部已采样池0、MAC1 |
| 图像闭环 | 3/3首帧 PASS | 320×240，CRC与JPEG解码通过，live JPEG与独立PCAP重组逐字节一致 |

[下载失败与成功记录](Evidence/H1_DOWNLOAD_RECORD_01.json)、[H0采样](Evidence/H0_NETWORK_READY_RECORD_01.json)、[QUERY2177窗口](Evidence/H1_PRESTART_QUERY_RECORD_01.json)、[START确认](Evidence/H1_CONTROL_RECORD_02.json)、[QUERY窗口RESTART](Evidence/RESTART_RECORD_01.json)均保留原始采样范围。START的这次前置QUERY尚未入Mailbox，不能据此宣布“已入Mailbox QUERY”的硬件边界也通过。DISPATCHED表示前台命令身份已建立，不等同于所有物理操作或异步清理已经完成。

## 三次首帧

| 样本 | Frame ID | 完整JPEG | 首帧UDP包数 | CRC32 | 分辨率 |
| --- | ---: | ---: | ---: | --- | --- |
| Session A 首次START | 1 | 6690 B | 5 | bb1e5b7c | 320×240 |
| Session A RESTART后另行START | 10774 | 2554 B | 2 | b8d8a031 | 320×240 |
| Session B RESTART后START | 1 | 10877 B | 8 | a84e4b1d | 320×240 |

对应独立报告：[A首帧](Evidence/H1_01/H1_PCAP_REASSEMBLY_01.json)、[A重启后首帧](Evidence/H1_AFTER_RESTART_01/AFTER_RESTART_PCAP_REASSEMBLY_01.json)、[B重启后首帧](Evidence/RESET_RECOVERY_01/FRAME_01/PCAP_REASSEMBLY_01.json)。每份报告对应完整原始PCAP、live JPEG与独立重组JPEG，均已按SHA复核。复位后的Frame ID重新从1开始，两个会话不能混为同一序列。

这里只证明每轮首个完整帧，不是严格只发送一帧。三个PCAP均保留额外流量，没有裁剪成只含目标帧的文件。接收器启动到首帧的等待包含人工发布命令/F5等时间，不作为端到端延迟或FPS。

## 必须保留的历史与纠正

首次下载的 DLL 失败和后续成功均在[原始转录](Evidence/H1_DOWNLOAD_USER_TRANSCRIPT_01.txt)中，未删除失败。最初出现 accepted1/result0、foreground0，随后又见state6/fault0的[不一致采样](Evidence/H1_CONTROL_RECORD_01.json)缺少逐次时间戳，其精确采样时序与原因仍为 NOT_PROVEN；后来[重新采样](Evidence/H1_CONTROL_RECORD_02.json)确认 accepted2、foreground_revision2、DISPATCHED。

Session A 在 RESTART 后 START rev6并收到首帧，随后用户意外复位，最终 STOP rev7 没有取得终结证据。[复位事件](Evidence/ACCIDENTAL_RESET_RECORD_01.json)及[复位后清单](Evidence/PRE_RESET_FILE_INVENTORY_01.json)均保留。复位后的零值、新会话的 STOP5，均不能追认旧 STOP7 成功。

Session B 的[早期 STOP_ADMISSION_RECORD_01](Evidence/RESET_RECOVERY_01/STOP_ADMISSION_RECORD_01.json)曾把当前输入op3/rev4与旧accepted_revision4/result0结合，**按意图错误推断了新的STOP接纳**。该解释已被[后续诊断](Evidence/RESET_RECOVERY_01/STOP_DIAGNOSIS_RECORD_01.json)替代：现场为fr4/fo4（RESTART）、stop_requested0；改op3而复用已观察的rev4没有发布新的STOP。原摘要和等待/心跳调查记录保留原样，不作为STOP4通过，也不据其认定生产服务无法退休。现场与冻结源码的revision契约相容；精确操作顺序和时刻仍为 NOT_PROVEN。

之后使用新revision5，用户确认ok5/r0、DONE9/fault0，并补齐[最终资源采样](Evidence/RESET_RECOVERY_01/STOP_REV5_RESOURCES_RECORD_01.json)。这是独立的新STOP证据，不替换旧rev4或rev7的结论。

## 资源与保全

[首次STOP](Evidence/STOP_RECORD_01.json)加[后补池采样](Evidence/STOP_POOLS_AND_H0_RESTART_PREP_RECORD_01.json)，以及[新STOP5终结](Evidence/RESET_RECOVERY_01/STOP_REV5_DONE_RECORD_01.json)加[资源采样](Evidence/RESET_RECOVERY_01/STOP_REV5_RESOURCES_RECORD_01.json)，分别支持两次采样退休。最后一次：network_owned、camera_owned、uncertain、cleanup_result、UDP PCB、TCP PCB、TCP SEG、PBUF、MEM均0，MAC为READY(1)。这是软件状态采样；Camera DMA寄存器直接读回未执行，不能扩展成完整硬件DMA停机证明。

[保全报告](Evidence/FIRMWARE_AND_TOOL_PRESERVATION_01.json)核对A3、25FPS、BUSY三套AXF/HEX/MAP共9文件以及用户RTE，共10项保护文件；源工具SHA不变，旧run PC helper在检查时已退出。保全核验当时软件仓库HEAD为15cfc755且干净；之后只新增本归档和派生报告，不把文档新增误称为源码改动。AXF SHA为 `310fa6cd0ccf2e1b45dd34e01ddd2ac67c0dbe321af813e0775c799cacce3359`，用户RTE SHA为 `270b61dded9e5eeb243f633224ced83b1c81bc11f38abf5bc68e9d03d072ba8d`。

[完整原件索引](Evidence/ARCHIVE_INDEX.json)记录 **79个原件、6,857,468 B**；加索引共 **80个归档文件**。其中3 PCAP、6 JPEG、21对转录哈希核对及旧43项清单均通过完整性检查，空日志也保留。原件与归档逐字节一致，Git ignore排除0，未复制AXF/HEX/MAP或依赖库。

## 后续状态

用户已经明确授权进入H2，H2在独立输出目录准备/进行，另行形成连续100帧报告。本报告等待专项独立审核的状态不撤销这一授权，也不要求再次获得H1审核才可按最新授权推进H2。H2结果不会反写到本H1专项报告；25FPS、H3实时显示、H4长稳和H5异常恢复均不由本报告宣布通过。

逐步经过见[会话时间线](SESSION_TIMELINE.md)，未覆盖范围见[后续验证清单](REMAINING_TESTS.md)，机器可读结果见[FINAL_SUMMARY.json](FINAL_SUMMARY.json)。
