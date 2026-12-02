# U1-C 软件验证

ApplicationV3 正式生产路径 O0 和 O2 各 129/129 通过。原有场景保留逐项结果，新增 13 个 C 场景，计数为 O0 2,055 次，O2 2,055 次。场景 160 另执行每种优化 3 次 Python 端到端断言。正式构建与链接见 [构建报告](U1_C_Build.md)。完整运行结果、输入 SHA-256 和首次失败现场见 [测试 JSON](U1_C_Test_Results.json)。

## 实际生产路径

ARMCC 5 分别以 O0 和 O2 编译 NetworkService、NetworkFrames、UDP Video、UDP TX、真实 lwIP 和 FreeRTOS Queue，在 Cortex-M 仿真执行。PHY、MAC 出口、Camera 输入与故障事件由夹具控制。出口核对 Ethernet/IPv4/UDP 和每片视频数据。场景 160 从 C 发送出口收集 46 片，以倒序喂给 PC 重组器并核对完整帧。

| 场景 | 验证内容 | O0 C 断言 | O2 C 断言 |
| --- | --- | ---: | ---: |
| 159 | 短帧、1364/1365 B、多片、字节序、标志位、原始时间戳、CRC | 132 PASS | 132 PASS |
| 160 | 61440 B / 46 片、末片 60 B，真实 C 出口乱序重组后逐字节比较 | 128 PASS | 128 PASS |
| 161 | 预置 Frame ID 临界值，生产代码从 0xFFFFFFFF 回绕到 0 | 83 PASS | 83 PASS |
| 162 | ARP 未解析禁止发送，解析后发送，Link Down 中断当前帧后恢复 | 297 PASS | 297 PASS |
| 163 | DHCP 和视频各占一个 PCB，同网段换址重新解析，跨网段故障退休 | 63 PASS | 63 PASS |
| 164 | 在途视频 RESTART 到 DHCP + Echo，核对 UDP Echo 回包及后继 STOP | 36 PASS | 36 PASS |
| 165 | 真实 PBUF_RAM 耗尽，恢复后重试原分片，释放全部池引用 | 63 PASS | 63 PASS |
| 166 | 模拟 TX Ring Busy，同偏移仅重试一次，连续忙丢帧并归还 | 85 PASS | 85 PASS |
| 167 | 250 ms 租约到期取消剩余片，后继帧继续 | 77 PASS | 77 PASS |
| 168 | 三次 MDIO 故障，自动 STOP 后按原 DHCP 和视频对端配置恢复 | 93 PASS | 93 PASS |
| 169 | 60 秒虚拟时钟，30 帧、60 个数据报，PCB/PBUF/Lease 回收 | 900 PASS | 900 PASS |
| 170 | 非法 JPEG 长度、超 1392 B 和 PCB 池耗尽，失败不遗留资源 | 42 PASS | 42 PASS |
| 171 | 显式 STOP 中断正在发送的帧，取消余片、归还 Token、退休资源 | 56 PASS | 56 PASS |

U1-A 的 142 保留非法 START/RESTART 及活动服务完整性的检查，输入改为静态模式的跨网段 UDP_VIDEO 配置。有效 UDP_VIDEO 在 159 起的场景接入生产路径。U1-B 的 147–158 和 O0/121 的 3,100,000 指令上限沿用。新 160、169 独立配置指令上限，以执行最大帧复制和长时间轮询。

第一次运行中 163 和 168 各在 O0/O2 失败。夹具触发换址或 MDIO 故障后只推进了 NetworkTask，未调度 Camera 取消和归还事务。更正夹具调度后重新执行原退休检查，另增加 DHCP Echo 回包与 C 到 PC 字节级验证。新增 171 的首轮取样推进了 10 ms，导致 STOP 前提前发送剩余两片。修正夹具为在同一个发送窗口取样后，再验证 STOP 中止剩余片。两次失败运行的行号、统计及结果哈希均保留在 JSON。

## PC 和历史回归

| 套件 | 结果 |
| --- | --- |
| PC 重组器 | PASS，17 项、204 次检查 |
| E5 Echo 主机 | PASS |
| E6 HTTP/MJPEG 主机 | PASS，含 3,025 帧 TCP 确认和 5 次虚拟 DHCP 续租 |
| U0 冻结协议回归 | PASS，21 项 |
| R1 冻结测试 | PASS，26 项、570 次断言 |
| R1.1 冻结测试 | PASS，11 项、102 次断言，指纹一致 |
| H4 历史 PCAPNG 离线复算 | PASS，100/100 帧 |

PC 重组器检查单片、最大帧、乱序、重复、冲突、非法头与偏移、缺片、超时、CRC 错误、双槽、帧号回绕与单发送者锁定。CLI 保存测试使用模拟 Socket。H4 数据来自历史 HTTP/MJPEG 硬件归档。

## 资源观测

| 场景 | Heap 峰值 B | PBUF_POOL 峰值 | UDP PCB 峰值 | TX Busy | 接纳帧 | 丢弃帧 | 接纳数据报 | 接纳字节 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 159 | 1472 | 1 | 1 | 0 | 4 | 0 | 8 | 7070 |
| 160 | 1472 | 1 | 1 | 0 | 1 | 0 | 46 | 62728 |
| 161 | 128 | 1 | 1 | 0 | 2 | 0 | 2 | 96 |
| 162 | 1472 | 1 | 1 | 0 | 1 | 1 | 3 | 2832 |
| 163 | 536 | 1 | 2 | 0 | 2 | 0 | 2 | 96 |
| 164 | 1472 | 1 | 2 | 0 | 0 | 1 | 2 | 2784 |
| 165 | 12096 | 1 | 1 | 0 | 1 | 0 | 1 | 1392 |
| 166 | 1472 | 1 | 1 | 3 | 1 | 1 | 2 | 1421 |
| 167 | 1472 | 1 | 1 | 0 | 1 | 1 | 3 | 2832 |
| 168 | 536 | 1 | 2 | 0 | 2 | 0 | 2 | 96 |
| 169 | 1472 | 1 | 1 | 0 | 30 | 0 | 60 | 61680 |
| 170 | 0 | 0 | 2 | 0 | 0 | 0 | 0 | 0 |
| 171 | 1472 | 1 | 1 | 0 | 0 | 1 | 2 | 2784 |

每个场景独立启动。表中统计由 O0/O2 分别核对，数值一致。发送帧数、数据报与字节数按 lwIP 本机接纳计，出口由模拟 MAC 另行检查。PBUF_POOL 统计池缓冲，视频 PBUF_RAM 计入 lwIP Heap。场景 165 的峰值含为故障注入而持有的 PBUF。163/164/168 验证 DHCP 与视频/回送共用两个槽位，STOP 完成后占用为 0。

## 复现

在含 ARMCC 5、Unicorn、pyelftools 的环境使用新运行目录。

~~~powershell
python -B Tests/ApplicationV3/run_tests.py "$env:TEMP/u1c_app_v3_new_run" --production
python -B Tests/Ethernet/UdpVideo/test_udp_video_receiver.py
~~~

实际 UDP 验收时由 PC 监听与 NetworkService 配置相同的目的端口。以下以 5600 为例，JPEG 保存只写入新文件。显示选项 --display 依赖 Tk 与 Pillow。

~~~powershell
python -B Tests/Ethernet/UdpVideo/udp_video_receiver.py --port 5600 --output-dir ./jpeg-frames --limit 100
~~~

## 实板状态

UDP 抓包、PC 实际收包重组、实时显示、实测吞吐、长稳和 NetworkTask 动态栈高水位均为 NOT_RUN。
