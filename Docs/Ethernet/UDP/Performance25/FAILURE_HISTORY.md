# 本轮原始失败与修正记录

历史硬件失败、H0/H1/H2 原始证据与旧固件不改写。本页仅追加当前软件优化发现的问题；最终通过结果不能替换失败记录。

## PERF-001 / P1：Camera READY 负向消息热循环

首次运行：`output/udp_25fps_software_20261203/performance_01`，ARMCC5 O2，新增场景305失败。7项中其余6项通过；失败断言为同一受控毫秒内最多32轮生产任务推进后必须静止。没有增大该阈值或删除断言。

原始优化把 Ethernet JPEG 的 REQUESTED 分支同时推进到 OFFER/TERMINAL 回复。当 Camera READY 拒绝请求时，负向 OFFER、消费确认和下一次需求形成同一时刻的消息唤醒链。NetworkService 仅在 frames_sent 增长时调用 RequestNext 也不足以阻断这条旧 Acquire/demand 路径。

修正位于 `CM7/ApplicationV3/Services/Camera/camera_service.c`：只有成功取得 JPEG 且当前状态为 OFFER_PENDING 时，才允许 REQUESTED 分支同轮投递。READY/停止拒绝、Acquire 错误保持旧逐轮节奏，空 FIFO BUSY 保持等待。成功归还后同轮提交 ACK 的路径仍保留，背压时不得再次物理释放。

该项必须由新增 READY 无帧请求有界性测试、负向 Camera 测试和完整软件回归共同关闭。初次静态复审未发现该问题，随后被测试推翻；以实际失败和复测证据为准。

## SNAPSHOT-001：构建输入复制期间变化

首次候选构建快照 `output/udp_25fps_build_20261203_01` 在复制期间发现上述 Camera 修正，输入前后哈希不同，因此在任何 UV4 编译前中止。该目录保留，不作为最终候选构建证据。最终构建必须重新取得完整且稳定的输入快照。

## 历史基线问题

原 IPC Status 测试缺失 app_status.h 的失败继续保留，不修复、不标记 PASS。原 MediaLease 测试编译中的 ARMCC #111-D unreachable 警告来自已有 CHECK(false)，不删除断言或隐藏警告。正式固件构建仍要求零错误、零警告。

验收控制器 QUERY/BUSY 问题不属于本轮性能整改，继续保留 NEEDS_FIX；后续 H5 仍须先单独整改、回归和审核。

## PERF-002 / P1：READY 重试缺少期限，第一次修正不足

`performance_02` 使用稳定源码，O0/O2 的场景305均再次失败，其余场景通过。进一步审计发现 CameraFrame_Receive 在 admission=false 时已经把拒绝回复置为 TERMINAL_PENDING，因此仅限制新 REQUESTED 快路径并不能关闭负向消息循环。先前将问题完全归因于新增快路径的判断不完整，正式结论以本次进一步定位为准。

消费者在收到无原始 Lease 的负向 OFFER 后，仍须立即完成 RETURN_ACK_CONSUMED；但重新 FRAME_REQUEST 必须有明确本地期限。整改在 NetworkFrames 的共享 SubmitRequest 中加入 10 ms 非阻塞冷却，仅作用于负向 OFFER 重试；正常成功帧不增加该等待。暂停、STOP 与新会话清除旧冷却，取消/归还事务仍按原协议继续。

必须以 O0/O2 场景305及新增 0/9/10 ms 边界、冷却中 STOP、tick 回绕和全部旧回归通过作为关闭依据，不能提高同一毫秒推进轮数阈值掩盖循环。旧基线是否也能由相同真实唤醒模型复现，需另列证据；源码可达性不冒充基线实测。
