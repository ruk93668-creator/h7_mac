# Network JPEG Camera handoff regression

此测试使用真实 `camera_service.c`、`camera_capture.c` 和 `camera_mjpeg_fifo.c`。
复用 FrameDispatcher/MediaLease 的软件 DMA 夹具和 ARMCC5 Cortex-M7 执行器，
在 O0/O2 各验证十个场景：网络 JPEG 同轮 OFFER/ACK、有界队列背压、失败归还、
停止撤回、身份匹配、三消费者同轮公平性、否定回复分轮推进，
以及 USB/Storage JPEG 和 Ethernet Raw 原有两轮交接。

~~~powershell
python -B Tests/ApplicationV3/NetworkCameraAdvance/run_tests.py <新的输出目录>
~~~

Python 运行环境需要原工程使用的 `unicorn` 和 `pyelftools`；编译器路径沿用既有
MediaLease 测试配置。结果 JSON 记录每个场景的真实断言计数和生产源码 SHA-256。
软件测试不证明实板帧率，也不代替真实 FreeRTOS 邮箱联合回归。
