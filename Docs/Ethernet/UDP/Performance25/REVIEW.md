# UDP 25 FPS 候选独立静态复审

复审对象：`78278968afafe881f8bda2584c490206ef9a191a`，直接父提交 `12f57ddc0f9cfac440de890ff7a78bde4f2417cf`。本复审只读生产实现与测试，不操作开发板，不改变生产文件。本页与 Evidence 目录是报告和原始软件证据归档。

## 结论与范围

最终六个生产文件的静态复审未发现剩余 P0/P1/P2 实现问题。此结论不是实板性能 PASS，也不替代正式构建和完整回归的总报告。真实 25 FPS、FreeRTOS 实际调度耗时、任务栈水位以及多外设并行性能仍待硬件验收。

- NetworkFrames_RequestNext 仅在 ACTIVE、旧事务 IDLE、无 pinned、无 ready 副本、编号未耗尽时提交。私有 JPEG 正在发送时不会取得下一 Camera 帧或覆盖同一缓冲。
- 成功帧完成后及时申请下一帧；释放失败保持 pinned，阻止新请求。完整 FRAME_RETURN、RETURN_ACK、RETURN_ACK_CONSUMED 和事务身份匹配保留。
- Camera Ethernet JPEG 的成功 OFFER 与成功归还 ACK 可同轮提交；物理借还每槽每轮至多一次。发送队列满保留原回复，归还失败不发布成功 ACK。USB、Storage 及 Ethernet Raw 交接保持原路径。
- 三消费者联合回归覆盖 USB、Ethernet、Storage 同轮挂起时的 PUBLISHED 快路径和轮换顺序，不以单消费者测试替代公平性检查。
- UDP 每轮最多两次发送尝试，窗口由 10 ms 改为 5 ms；重试计入预算。自适应等待使用 unsigned 差值，非零等待上限时不会返回零忙轮询，预算和借用期限回绕已列入测试。
- 负向 OFFER 的 10 ms 本地冷却只约束重新 FRAME_REQUEST；消费确认、取消和归还不受该期限阻塞。Pause、STOP、Begin 清除旧冷却，不引入停止等待。
- Ethernet JPEG 同时服务 HTTP 和 UDP，因此 Camera 快路径的影响范围包括 HTTP。HTTP 对外 API 与原 50 ms 周期不变；仍须通过正式 HTTP 回归。

## 失败发现与纠正

首次静态复审未发现负向请求热循环，随后 performance_01 的实际测试推翻这一判断。只限制 Camera REQUESTED 成功快路径仍不足，performance_02 再次失败；进一步定位发现 CameraFrame_Receive 的原 READY 拒绝路径已经可直接进入 TERMINAL_PENDING，消费者缺少带期限的重新申请节流。不能把全部根因归咎于新增 Camera 快路径。随后基线探针已在旧基线 `12f57dd` 的六项实际编译输入下复现相同 READY 场景失败；该结果为 EXPECTED_FAIL，原始 runner 仍记录 FAIL。

最终在 NetworkFrames 共享 SubmitRequest 路径增加负向 OFFER 冷却。performance_03 与最终冻结源匹配的 performance_04 均为 20/20 PASS；严格同一受控毫秒推进轮数限制没有提高。新测试覆盖 0/9/10 ms 边界、冷却中 STOP、tick 回绕与预算重试。performance_01/02 的原始 FAIL JSON 和命令完整保留，后续 PASS 不替换失败。

CameraNetworkAdvance 的最终测试为 O0/O2 共 20/20 PASS、458 次断言，覆盖正常借还、队列背压、归还失败、停止撤回、身份不匹配、空 FIFO、负向回复及多消费者公平性。

## case113 测试时序调整审查

旧测试按固定第几轮注入过期 RETURN_ACK，依赖旧 OFFER 发布延迟。新测试在真实 OFFER 已处理、RETURN 已排队而 Camera 尚未物理归还的协议边界注入旧身份 ACK，保留“未退休、物理归还次数为零”原断言，并增加 FrameSource acquire 仍 UNAVAILABLE 的断言。未降低身份或所有权门槛。旧失败日志和旧源历史仍保留。

## 原始证据使用规则

[归档索引](Evidence/ARCHIVE_INDEX.json) 给出逐文件原路径、大小、SHA-256 与字节一致性；完整原始日志不改写。中间运行只对应自身记录的源哈希，不因归档位置而成为最终候选证据。acceptance_01 等较早结果必须结合其源哈希及当时稳定性判断，最终冻结结果优先引用 acceptance_02、host_matrix_02、performance_04。

本地 AXF/HEX/MAP、对象文件与完整合成 wire JSON 不复制进本归档；索引记录原路径、大小及 SHA-256，原文件留存。正式构建与镜像清单由总报告单独归档。基线 READY 探针的实际输入以 baseline_probe_manifest.json 的 effective_source_sha256 和原始 commands.json 为准，不能误用 runner 中当前源文件名对应的 source_sha256。归档时逐项比较了六个覆盖编译输入、旧 Git blob 与清单 SHA，全部一致；未使用的新 API 仅作链接兼容，compat_calls 为零。

## 未验证项

真实 25 FPS 为 NOT_PROVEN；新固件 H0/H1/H2、长期稳定与异常恢复均为 NOT_RUN。原验收控制器 QUERY/BUSY 缺陷未在本轮修改，继续 NEEDS_FIX，不能通过断点清 pending 进行正式 H5 验收。历史 IPC Status 缺少 app_status.h 的原失败不得写成 PASS。
