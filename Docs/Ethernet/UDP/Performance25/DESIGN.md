# UDP Video 25 FPS 软件优化设计

本轮以验收分支提交 `12f57ddc0f9cfac440de890ff7a78bde4f2417cf` 为直接开发基线，新分支为 `codex/ethernet-udp-video-25fps`。只进行软件实施与回归，不烧录、复位或操作实板；正式结论为待审核的软件候选，25 FPS 实板性能尚未验证。

## 目标与测量依据

H2 真实抓包已经归档且不改写：100 帧 320×240 JPEG，964017 B，756 包，完成间隔帧率 13.078158 FPS。每帧平均 9640.17 B、7.56 包；首片至末片平均约 40.09 ms，前一帧末片至后一帧首片平均约 36.34 ms。抓包仅证明接收时序，不能把全部帧间空隙归因于某一 CPU 阶段。

25 FPS 的平均周期为 40 ms；按本次样本需约 189 包/s、1.928034 Mbit/s JPEG 数据。旧两次/10 ms 的 200 次/s 预算几乎没有余量，因此同时缩短发送窗口与消息推进等待。目标不等于任意 61440 B 最大帧都保证 25 FPS，也不代表已经测到 25 FPS。

## 生产调用顺序

原路径仍由唯一 NetworkTask 调用 `AppV3_NetworkAdvance()`，先推进 MAC/PHY、收包和 lwIP 定时器，再处理服务状态、Camera 消息、停止及控制命令，最后进行有界 UDP 视频发送。其他任务不取得 Raw API 所有权，不增加任务、栈、队列、PCB 或 JPEG 缓冲。

1. `eth_udp_video_poll()` 每轮最多两次发送尝试，滑动窗口由 10 ms 改为 5 ms，最多约 400 次/s。ERR_MEM 的一次后续重试也计入相同预算；250 ms 私有视图借用期限、数据报头、1364 B JPEG 分片、1392 B 应用数据报上限均不变。
2. 新增 `eth_udp_video_wait_ms(maximum_ms)`，纯查询下一预算/借用期限；有待发帧时缩短 NetworkTask 常规 10 ms 等待。上限非零时返回至少 1 ms，不通过零等待忙循环占用 CPU。消息仍可提前唤醒。FreeRTOS tick 1000 Hz、任务优先级和原栈配置不变。
3. 一帧成功提交之后，NetworkService 比较本轮 `frames_sent`，调用 `NetworkFrames_RequestNext()`。只有 ACTIVE、旧 Camera 事务 IDLE、无 pinned、无 ready 副本及编号未耗尽时，才按现有消息协议及时提交下一请求。队列满保留需求，由后续原 Poll 重试。释放失败仍 pinned 时不会发新请求。
4. 仅成功发送后的连续接续采用新入口。负向 OFFER 先按原协议完成终结消费确认，再经过 10 ms 本地冷却才允许重试；冷却不阻塞任务，不延迟 STOP，不改变成功帧的快速路径。暂停/停止撤销冷却；新会话也清除旧冷却。该保护由 READY 有界唤醒回归发现并验证。
5. Camera 的 Ethernet JPEG 消费者可在一次槽推进中完成一次成功物理借用并提交准备好的 OFFER，或完成一次物理归还并提交 RETURN_ACK。READY 拒绝、借用失败及尚无完整帧时保持原有逐轮行为。队列背压保留原身份，不重借、不重复归还。USB、Storage 以及 Ethernet Raw 保留原有逐轮行为。Ethernet JPEG 同时服务 HTTP/UDP，因此 HTTP 的消息交接时序可能更快，需保留 HTTP/MJPEG 回归；HTTP 的 50 ms 帧周期及对外 API 不变。

## 所有权与停止约束

只有一个 `s_jpeg`，固定 AXI SRAM `0x24020000`、61440 B。Camera 原始 FIFO、跨尾复制、最多八字节一次 DSB、CRC32 算法和内存布局不变。FRAME_RETURN → RETURN_ACK → RETURN_ACK_CONSUMED 完整保留；收到匹配 RETURN_ACK 且 RETURN_ACK_CONSUMED 成功入队后才发布 ready 副本；Camera 仍由原状态机消费终结确认。同一消息队列保留旧确认与下一请求的先后顺序。

UDP 借用期间 pinned 门禁仍禁止复制新帧；全部分片同步拷入独立 PBUF 并被 lwIP 接纳后，才归还私有视图。ERR_OK 不代表 MAC 完成或 PC 收到；本轮没有新增协议重传。停止先关闭准入、取消剩余分片、归还视图，再退休 Camera 消息、PCB、netif 和 MAC/DMA。无第二套生命周期、无跨任务释放、无提前覆盖、无双缓冲或预取 Camera Lease。

## 与冻结验收版本的关系

旧 AXF/HEX/MAP、独立 Keil 工程快照和 H0–H2 原始证据保留，另建输出目录。本候选新固件不能继承旧固件 H0/H1 的硬件 PASS；H2 的独立审核状态也不因软件优化改变。验收控制器自动 QUERY/BUSY 缺陷未在本任务修复，控制器源码保持原样，H5 继续等待独立整改与审核，不使用断点清 pending 作为正式验收手段。

旧协议文档和历史结果中的两次/10 ms 是历史预算，不回写删除。新候选以本文和生产代码的两次/5 ms 为当前预算；相关新测试直接验证真实生产 C 实现，不用 Python 模型代替。

## 后续硬件验证

审核通过后另行授权烧录。先复核新固件 SHA 与 MPU/DCache，随后重新执行首帧与连续接收、CRC/JPEG 解码、实际 FPS、丢失/乱序、MAC/DMA/MDIO、PBUF/MEM 峰值及任务栈水位。应确认当前并行负载下采集端也达到至少 25 FPS，不能仅沿用历史约 31 FPS。保持原分辨率和质量，对照相同场景；长期测试和异常恢复均需新固件实际执行，不以 Host 控制时钟结果代替。
