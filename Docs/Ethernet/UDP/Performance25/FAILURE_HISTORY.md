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

## PERF-002 关闭证据与基线复现

`performance_04` 基于代码提交 78278968afafe881f8bda2584c490206ef9a191a，O0/O2 共20/20通过，25,252次C断言，包含真实消息唤醒模型中的 READY 有界性、10 ms冷却边界、回绕与 STOP。保留32轮同一毫秒静止阈值，未增大该阈值。

`baseline_ready_probe_01` 使用12f57dd的六个生产文件原始字节重新编译，相同场景305得到 EXPECTED_FAIL（原始执行结果仍为FAIL），兼容新增API的链接占位函数调用次数为0。实际旧源码与该Git提交逐字节核验一致。这补证了旧负向请求反馈循环的可达性。该负向对照的原执行器常规source_sha列表不是覆盖编译输入的身份清单，必须以baseline_probe_manifest.json中的effective源码SHA、真实编译路径和commands.json共同核验。

原两轮失败不删除；最终候选在相同门槛下通过，闭合软件问题，不扩展为硬件或FreeRTOS实际调度时延验收。

## TEST-113：旧测试的固定轮数失效

`host_matrix_01` 的ApplicationV3场景113在O0/O2失败：它固定第2轮才注入伪造RETURN_ACK，但成功的快速交接已提前完成物理归还，因此 releases==0 的测试前提不再成立。整改仅改变注入时点：明确先让真实OFFER被消费、RETURN排队，暂不调用Camera物理释放，再注入相同错误身份ACK。原 !Drained 和 releases==0 断言全部保留，增加提前Acquire必须UNAVAILABLE的检查。`host_matrix_02` 的258项生产回归全部通过。原失败与旧测试Git版本保留，不通过删除断言制造PASS。

## ENV-CL：主机C编译器环境

`host_matrix_01` 的六组Ethernet及PHY/DMA/MAC工具因当前PATH中无cl而失败。保留日志；随后通过已安装Visual Studio的VsDevCmd建立x64编译环境，在相同代码提交执行host_matrix_02，相关项目全部通过。没有安装或替换生产依赖，没有修改旧测试逻辑。

## BUILD-INTERRUPTED：跨日期中断

最终构建02的验收固件、正式CM7 JPEG/Raw、CM4及e35/e4已完成；会话中断时e42未完成且原日志为空。保留原部分结果，通过resume_20261204新目录只补执行未完成目标，不重写旧日志或重跑已经通过的目标。最终结果以追加的合并清单为准。

## BUILD-RTE-GUARD：中断临时树的RTE字节漂移

第一次恢复发现旧临时源树的RTE已被中断的独立工程生成步骤改变，字节不符合起始清单，保护脚本在UV4前拒绝继续。此FAIL_ENV、漂移报告、部分e42日志及原始树均保留。实际差异为生成注释和行结束，但仍不把哈希不一致当成通过。

第二次在新的retry_02目录从7827896恢复准确RTE/工程模板，2170/2170输入哈希一致，只补执行未完成目标，15项最终构建全部零错误、零警告。没有回写旧临时树、原始工作区或用户RTE；旧矩阵整体source_stable不成立的事实继续标注，不用新结果覆盖。
