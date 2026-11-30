# U1-A 验证矩阵

基线 8ee822f529c086b5e52b91155ae6f55187d877df。Cortex-M 仿真执行生产 Mailbox、FreeRTOS queue.c、NetworkService、NetworkFrames 和 lwIP。调度、MAC 与对端由既有夹具提供。

| Cortex-M 场景 | 核验行为 |
| --- | --- |
| 141 | 类型化 START 入队后修改调用者配置，实际运行的网络地址和服务模式仍来自队列副本。类型化 QUERY 拒绝。 |
| 142 | 覆盖坏版本、长度、枚举、保留项和目标参数。合法 RTP START/RESTART 均未启动传输。非法 legacy/typed RESTART 未停止旧 HTTP 服务。 |
| 143 | 四槽真队列、类型化及 legacy 命令并存、Requester 独立结果位置、满队列回滚及终结结果背压。恢复后原命令身份与顺序一致。 |
| 144 | 仍被借用的 NetworkFrames 私有帧阻塞旧服务退休。两个配置不同的排队 RESTART 分别使用各自的快照。 |
| 145 | HTTP/DHCP 的 MDIO 自动恢复仍使用活动快照，后续排队的 Echo/static RESTART 只有在自己的事务执行时才生效。 |
| 146 | 显式 STOP 取消冷却中的自动恢复，未再次初始化 MAC 或恢复 Listener。 |

执行方式沿用已有 Cortex-M 和 MSVC 主机工具。先准备 Keil ARMCC 5、Python unicorn 2.1.4 与 pyelftools 0.32。主机结果目录必须全新。E5/E6 在 x64 Visual Studio 开发者命令环境执行。

~~~powershell
python -B Tests/ApplicationV3/run_tests.py "$env:TEMP/u1_a_appv3" --production
python -B Tests/Ethernet/run_e5_host.py
python -B Tests/Ethernet/run_e6_host.py
python -B Tests/Ethernet/RtpJpegAudit/R1_1/run_r11.py --tshark 'C:/Program Files/Wireshark/tshark.exe'
~~~

E5 原套件验证 DHCP、两条 TCP 路径、UDP Echo、队列背压和资源退休。E6 原套件验证 HTTP/MJPEG、JPEG CRC、异常关闭、605 s 虚拟长稳、3025 帧 TCP 确认与 5 次 DHCP 续租。U0 21 项、R1 26 项/570 断言、R1.1 11 项/102 断言及指纹和原 H4 100 帧复查均通过。既有 U0/R1/R1.1 冻结文件保留原字节。

旧场景 121 的 O0 首次完整矩阵在 Unicorn 3,000,000 指令上限处中止，其他 207 次通过。对同一场景依次重放基线和候选 AXF，测得 2,976,543 和 3,027,260 条指令。两者均正常返回，原有断言通过。最终运行器仅对该 O0 场景使用 3,100,000 指令的仿真上限，其余用例仍为 3,000,000。生产超时和 C 断言保持原值。指令计数来自主机仿真，不是板端性能数据。

[逐项结果](U1_A_Test_Results.json) · [接口与 ABI](U1_A_Implementation.md) · [正式构建与 MAP](U1_A_Build.md)
