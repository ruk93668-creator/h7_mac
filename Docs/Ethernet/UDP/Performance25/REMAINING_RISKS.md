# 剩余门禁与验收范围

| ID | 状态 | 影响与后续验证 |
|---|---|---|
| HW-FPS25 | NOT_PROVEN / NOT_RUN | 新候选未烧录。真实CPU、中断、采集、链路和PC显示下的25 FPS尚未测量；受控时钟的30.229 FPS只是软件等待预算结果。 |
| HW-LONG | NOT_RUN | 新固件长稳、并行USB/SD/Camera与资源峰值、错误计数必须另行实板验收。旧固件的PASS不自动继承。 |
| HW-STACK | NOT_VERIFIED | NetworkAdvance局部栈帧增加40 B，CameraAdvanceSlot增加8 B。静态栈分配不变，链接器仍含Unknown Stack Size，不能据1320 B推导完整任务栈上界；需新固件硬件水位。 |
| CTRL-BUSY | NEEDS_FIX，H5 BLOCKED | 冻结验收控制器100 ms QUERY与普通命令BUSY/revision问题未修复，源码原样保留。正式H5前须独立整改、软件回归和审核，不能用断点清pending绕过。 |
| FRAME-SIZE | 范围限制 | 25 FPS目标针对当前320×240场景。每5 ms最多两次尝试并不保证所有61440 B极限帧都达到25 FPS；最大容量测试只证明46片与250 ms借用期限内的有界行为。 |
| IPC-LEGACY | BASELINE_FAIL | 旧IPC Status缺app_status.h的原失败继续保留，未修改主线IPC或旧测试来制造PASS。 |

本轮已经关闭新增回归暴露的READY负向请求循环，并保留两次失败、旧基线复现和最终同门槛通过证据。静态复审“未发现新P0/P1/P2实现问题”仅指本轮六个生产文件及相关测试设计，不代表上述历史控制器问题或未执行硬件项目已关闭。

Camera FIFO、8字节分段复制/DSB/CRC、AXI私有缓冲、DMA/MPU/DCache生产配置、任务优先级和栈、网络协议及重试上限不改变。HTTP和UDP共用Ethernet JPEG交接快路径，HTTP原50 ms周期与公开接口保持，软件HTTP回归已执行。

审核代码可进入人工独立审核；未经新的用户授权不自动烧录、开始硬件验收、合并main或创建PR。
