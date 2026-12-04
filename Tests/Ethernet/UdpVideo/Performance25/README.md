# UDP Video 25 FPS 软件回归

这些测试执行 ARMCC5 编译的真实 CameraService、NetworkFrames、NetworkService、Mailbox、FreeRTOS Queue/List、lwIP 和 UDP Video。设备、任务调度及时间由 Cortex-M 软件夹具控制，不访问调试器、网卡或开发板。

在仓库根目录运行：

~~~powershell
python -B Tests/Ethernet/UdpVideo/Performance25/run_tests.py <新的输出目录>
~~~

需要 ARMCC5、Unicorn、pyelftools 和 Pillow。输出目录必须不存在；不覆盖旧运行结果。`--optimization O0`、`--optimization O2` 和 `--case <编号>` 可缩小定位范围，默认执行两种优化级别的全部用例。

## 执行边界

- `performance_fixture.c` 只包含原测试夹具 `Tests/ApplicationV3/startup_test.c`，不包含任何生产 `.c` 文件。生产文件各自编译，测试文件不会进入产品工程。
- 不删除原断言或重写历史结果。原场景113的错误ACK注入点从固定轮数改为RETURN已排队且物理释放前，保留原断言并增加UNAVAILABLE检查；失败记录保留。队列及事件故障接缝沿用原夹具；新增MAC Busy只表示明确未提交的数据包。
- 调度器记录真实消息代码发出的 `RuntimeEvent_Post`，按消息唤醒或生产 Advance 返回的等待期限执行对应任务。不是每毫秒无条件调用两个任务。
- 每个模拟毫秒最多允许 32 轮同时间推进；耗尽预算立即 FAIL，不能靠增大阈值隐藏拒绝帧反馈循环。每次 Network Advance 最多两次发送尝试。
- JPEG 输入是 H2 原始证据中 SHA-256 已冻结的 9,610 B、320×240 帧。复制横跨模拟 Camera FIFO 尾部，经过生产 CRC 和私有缓冲区，再由真实 lwIP 提交分片。该场景属于历史帧的软件回放，不属于新实拍。
- 100 帧场景模拟每 33 ms 才有一帧可供 Camera 借出，并检验完成帧间隔支持至少 25 FPS。它验证协议和等待预算，不模拟 CPU 指令耗时、总线仲裁或真实任务抢占，不能证明实板达到 25 FPS。
- 捕获 MAC 提交的每个分片，检验任意相邻第三次发送与第一次间隔至少 5 ms。失败尝试也计入预算，不只检查成功包。

## 新用例

| 编号 | 断言重点 |
|---|---|
| 301 | 2 次/5 ms，重复同一时间调用不能增加发送；4 ms 拒绝、5 ms 允许；空闲不积攒突发额度 |
| 302 | 完整 JPEG 容量 61,440 B、46 包重组一致、250 ms 内结束，STOP 完整退休 |
| 303 | 自适应等待不改变发送状态；保留调用者上限及所有者检查；暂停归还视图 |
| 304 | 同一张 H2 JPEG 的100个独立帧事务、800包、逐帧 CRC/字节/320×240 解码、零残帧与完整退休 |
| 305 | Camera READY 拒绝申请，不借出帧、不发送数据、不出现同时间消息空转，STOP 排空 |
| 306 | 私有副本 pinned 时不能申请下一帧；错误 token 不归还；成功归还后立即申请，队列满可重试且无重复请求 |
| 307 | 5 ms 发送节拍仍严格执行 250 ms 私有视图期限，超时丢弃并归还 |
| 308 | `uint32_t` 毫秒时钟回绕前后，4/5 ms 边界、预算与视图归还正确 |
| 309 | 未提交 MAC Busy 的一次重试消耗同一 2 次/5 ms 预算，不能重复提交或绕过限速 |
| 310 | 拒绝 OFFER 后立即完成消费确认，0/9 ms 不重试、10 ms 才重试；覆盖时钟回绕和冷却期间 STOP |

报告 `results.json` 保存每项 C 断言数量、实际源文件 SHA-256、接收端统计、发送数据报及受控时钟结果。构建命令与编译输出另存 `commands.json`；相关场景保存完整软件数据报 `*_wire.json`。

历史硬件 H0–H2、旧验收 AXF/HEX/MAP 和 PCAPNG 均不由此工具改写。实板帧率、CPU/总线占用、资源峰值、长稳和并行外设验收保持 `NOT_RUN` / `NOT_PROVEN`，由后续人工批准的验收执行。
