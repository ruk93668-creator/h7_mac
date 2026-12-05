# R1.1 联合停止与回归门槛

基线 457e2811b33cccf05253b322fa95e4ec79cb2db1。补充测试使用 ARMCC Cortex-M7 O0/O2，在 Unicorn 中执行现有 NetworkService、NetworkFrames、HTTP/MJPEG、CameraService 和 FreeRTOS queue.c。任务轮次、相机采集、浏览器对端及 MAC 由夹具控制。三个帧队列满场景实际填满静态队列的四个槽位。 [场景入口](../../../ApplicationV3/startup_test.c) · [测试结果](followup_results.json)

| 场景 | 检查点 |
| --- | --- |
| 136 | HTTP 仅监听时没有帧需求。浏览器开始 MJPEG 时取得私有副本，RST 后退出旧借用，空闲期间不会取得新帧。下一次连接可以重新借用。 |
| 137 | 已发布的 Camera OFFER 在 STOP 后仍需归还。FRAME_RETURN 遇满队列时 STOP 保持 BUSY，腾出一个槽位后提交待办，Camera 原租约恰好归还一次。 |
| 138 | 原帧已归还，RETURN_ACK 已发出。STOP 等待 RETURN_ACK_CONSUMED 成功入队才退出。提交前无终结回执，保留原已归还计数。 |
| 139 | 尚未发布 OFFER 时，满队列阻塞 FRAME_CANCEL_REQUEST。腾出槽位后推进取消和终结握手，整个过程不产生原帧归还。 |
| 140 | HTTP 正在发送 JPEG 时显式 STOP 释放私有 pin，继续等待 TCP 退休。最终仅一次 MAC 停止，PCB、SEG 和 PBUF 回到基线。 |

ARMCC O0/O2 生产路径仿真合计 196/196 PASS，其中新增五个场景各跑两次。既有 126 邮箱满场景继续检查四条命令 FIFO、第五条 BUSY 和取出后可再次提交。初次 138 的夹具未预留 Camera 发布 OFFER 与归还 ACK 各自的推进轮次，停在预条件断言。修正测试轮次后从完整矩阵重跑，两种优化均通过。实板项目保持 NOT_RUN。

R1.1 运行器固定 11 项和 102 次计数断言。逐用例断言数按排序的紧凑 JSON 计算 SHA-256。另核对冻结的 test_r11.py 原始字节，防止断言表达式改变但计数一致。临时副本中分别隐藏用例、少计断言、改用例名、将有效检查改成恒真，四种情况均以退出码 1 被拒绝。U0 21 项与 R1 26 项 / 570 次断言继续通过，归档 H4 的 100 帧重新通过 Profile 1 检查。

从仓库根目录执行。第二条使用现有的 Keil ARMCC 5 与 Python unicorn 2.1.4、pyelftools 0.32，输出目录必须未存在。

~~~powershell
python -B Tests/Ethernet/RtpJpegAudit/R1_1/run_r11.py --tshark 'C:/Program Files/Wireshark/tshark.exe'
python -B Tests/ApplicationV3/run_tests.py "$env:TEMP/u0_r11_followup" --production
~~~

原 R1.1 SHA256SUMS 对应基线提交中的冻结证据，固定门槛运行器的更新见本轮 Git Diff。
