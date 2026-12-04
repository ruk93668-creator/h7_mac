# 验收控制器 BUSY 整改契约

本轮基线为 `29ae20f4cb521a121610d4be38939b0d7ea7efa7`，生产代码保持 `78278968afafe881f8bda2584c490206ef9a191a` 所对应内容。只修改独立验收控制器、夹具、运行器和新工程生成辅助工具。原产品工程不依赖测试工程。

## 根因及改动

原控制器每 100 ms 自动 QUERY；QUERY 在途时普通命令返回 BUSY，但读取命令时已推进 observed_revision 和 revision_watermark。相同 revision 因此不能重试，形成真实硬件 H1 无法接纳 Camera START 的窗口问题。历史 H1 超时、0 UDP/0 帧和 PCAP 保持原样，不能改记为传输 PASS。

`udp_acceptance_controller.c` 新增单个固定前台槽，完整复制 24 B 调试命令，不保存发布区指针。H0_READY/STREAMING 中合法 START/RESTART 可以在后台 QUERY_ONLY 在途时排队。QUERY 的真实 ID、Requester、入队事实、截止期和终结回调全部保留；正常终结后同一个 Control 轮次优先派发前台，再考虑后续自动 QUERY。

STOP 优先取消未派发槽。Abort、QUERY 错误、硬件 first_fault 或超时取消尚未派发意图；已真实提交的 QUERY 仍保留至真实终结，再按原 Network → Camera 次序清理。没有新增任务、FreeRTOS 队列、动态分配或生产生命周期。

## 发布与观察

| 条件 | 结果与 revision |
|---|---|
| 合法命令已本地接纳 | SYS_OK，accepted_revision 更新；可能仍在暂存槽 |
| 暂态背压、槽满、其他生命周期事务在途 | BUSY，busy_revision 记录；不更新 observed、水位、accepted 或 rejected |
| 非法载荷、非法状态、未知操作或重放 | 终结拒绝，rejected_revision 更新；水位不回退 |
| 已接纳的同一发布保持不变 | 不重复执行生产命令 |

调试写入时暂停 CPU，先填写载荷和 operation，最后发布递增的非零 revision；恢复后不需要通过断点争抢 QUERY 窗口。BUSY 期间保持发布不变，控制器自动重试。STATUS 为只读诊断，禁止清 pending 或伪造终结。不得将该发布区当作无锁跨任务通道。

`queued_revision/operation/started_ms` 表示当前槽；`foreground_revision/operation/state/result` 保留最近前台意图。QUEUED、DISPATCHED、CANCELLED、FAILED 分开记账。DISPATCHED 只证明创建了实际命令 ID；pending_accepted 才表示真实 Mailbox 入队，随后匹配异步硬件终结才能证明完成。SYS_OK、accepted_revision 或 foreground_result 都不能单独证明视频已经运行。

调试命令保持 24 B。status 从 156 B 尾加 32 B 至 188 B，原 pending_id/network/camera 等偏移不变。私有槽为 32 B，具体总静态 RAM 与调用栈增量以本轮 MAP/调用图为准。

## 保持的边界

- 已 DISPATCHED、但实际 Mailbox 仍 BUSY 的生命周期事务不再属于暂存槽。STOP 保留该 ID，沿用原提交期限与真实终结后收尾，不能声称它撤销所有尚未入队的命令。
- QUERY_ONLY 保留原错误/FAULT 检查策略，不新增 flags=0x13 的逐次强制校验；网络准入仍由生产 NetworkService 负责。
- 调试 revision 与生产 Command ID 均不回绕。生产 ID 耗尽与 STOP 预留继续回归；调试 revision 不应人为推进至 UINT32_MAX，该既有发布边界本轮未重新设计。
- 实板调度、实际下载后 BUSY 交互、25 FPS、H2–H5 均不由软件模拟 PASS 代替。没有自动烧录、复位、联网测试或操作板卡。
