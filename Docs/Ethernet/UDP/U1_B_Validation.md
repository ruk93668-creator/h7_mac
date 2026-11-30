# U1-B 验证矩阵

基线 96698abaa1810b02b11af50ea0d83d0ac00b690f。Cortex-M 仿真运行真实的 NetworkFrames、CameraService、NetworkService、HTTP/MJPEG、lwIP 和 FreeRTOS queue.c。任务轮次、相机采集、MAC、浏览器对端沿用既有夹具。现有资源清空检查移至语义相同的 Drained；服务实际停止时另核对严格 Retired。既有约束、业务超时和场景 121 的 3,100,000 指令上限沿用 U1-A。

| 场景 | 核验点 | O0 | O2 |
| --- | --- | --- | --- |
| 147 | Source 返回同一回调表，不隐式开始、恢复或结束会话 | PASS | PASS |
| 148 | ACTIVE 下实际申请、复制、归还并借用只读视图 | PASS | PASS |
| 149 | Camera OFFER 的接近回绕时间值在结束原事务后仍准确 | PASS | PASS |
| 150 | 暂停阻止新申请，取消和迟到的实际 OFFER 完整推进 | PASS | PASS |
| 151 | 恰好 2 秒时已排队的旧 OFFER 不发布，恢复后可使用新帧 | PASS | PASS |
| 152 | HTTP 与通用视图指向同一 AXI 副本，同一时间只能一方持有 | PASS | PASS |
| 153 | 错误、重复和过期 token 不能使当前借用失效 | PASS | PASS |
| 154 | Network→Camera 四槽队列满，STOP 等到归还握手完成且只返回一次 | PASS | PASS |
| 155 | 通用视图仍被借用时 STOP 保持 BUSY，匹配 Release 后才退休 | PASS | PASS |
| 156 | 完整 STOP 后重新 Begin，帧事务和 token 按新会话推进 | PASS | PASS |
| 157 | 最后一个 token 可用，耗尽后拒绝借用及回绕 | PASS | PASS |
| 158 | 多次 Pause/Resume 和 START/STOP，资源最后完全退休 | PASS | PASS |

新增 12 项各执行两次。场景 157 由 Unicorn 写入 ELF 中生产计数器的近上限初值，再执行真实借用与归还路径。源码中没有测试宏或耗尽绕过。首次矩阵的场景 154 在成功 STOP 后仍执行了测试夹具的未退休断言，失败行已保留。修正该新增检查点为严格 Retired 后，完整矩阵通过。原有场景全部保留。

从仓库根目录执行。输出目录须全新，Cortex-M 使用 ARMCC 5、Python unicorn 2.1.4 与 pyelftools 0.32。E5/E6 使用 x64 Visual Studio 开发者环境。

~~~powershell
python -B Tests/ApplicationV3/run_tests.py "$env:TEMP/u1_b_appv3" --production
python -B Tests/Ethernet/run_e5_host.py
python -B Tests/Ethernet/run_e6_host.py
python -B Tests/Ethernet/RtpJpegAudit/R1_1/run_r11.py --tshark 'C:/Program Files/Wireshark/tshark.exe'
~~~

E5 Echo 与 E6 HTTP/MJPEG 主机套件均通过。U0 21 项、R1 26 项/570 断言、R1.1 11 项/102 断言及固定指纹均通过，H4 原始归档 100/100 帧通过 Profile 1。实板为 NOT_RUN。

[逐次结果与失败证据](U1_B_Test_Results.json) · [实现说明](U1_B_Implementation.md) · [正式构建与 MAP](U1_B_Build.md)
