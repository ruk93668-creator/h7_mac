# M1 Network Supervisor 生产路径回归

本专项编译实际 `service_tasks.c`、NetworkService、NetworkFrames、Camera/USB/Storage Service、Registry、Mailbox、Event Loop、Queue Pool、lwIP 及 FreeRTOS `queue.c` / `list.c`，在 Cortex-M7 指令模拟器中执行。Python 只负责 ARMCC5 编译、装载、结果采集，不实现生命周期模型。

`network_supervisor_test.c` 复用 `startup_test.c` 的测试夹具；没有包含任何生产 `.c` 文件。硬件边界沿用既有 `hardware_fixture.c`、`network_fixture.c`，模拟 DMA 出帧及 MAC/PHY 寄存器、ARP/DHCP 对端。没有新增生产 Hook、任务、消息队列、业务协议或实板操作。M1_ServiceRound 按正式 AppV3_ServiceRun 的顺序主动 Flush 暂存终结，再推进队列和硬件；这一步对结果队列背压验证不可省略。

## 执行

ARMCC5、Python、Unicorn、pyelftools 需要可用；与既有 ApplicationV3 runner 使用同一依赖环境：

```powershell
python -B Tests/ApplicationV3/NetworkSupervisor/run_tests.py output/M1NetworkSupervisor_Final
python -B Tests/ApplicationV3/NetworkSupervisor/audit_legacy_assertions.py output/M1_LegacyAssertionAudit.json
```

输出目录必须不存在，防止覆盖历史失败。可用 `--case <id>` / `--optimization O0` 单独复盘。默认执行以下 26 个场景的 O0/O2 共 52 次指令级运行。测试报告记录实际断言执行数、失败行、原始状态诊断、ARMCC ABI 尺寸、编译命令和源码 SHA256；不代表实板 PASS。

## 场景

| ID | 检验内容 |
|---|---|
| 0 | 默认不配置、不启动 MAC/DHCP/端点或消费 Camera 帧；未配置 START/旧 Set 拒绝 |
| 1 | Config 16B / Command 32B、偏移、NULL、版本/长度/保留字段/模式校验；按值保存且不自动生效；上层拒绝 fallback |
| 2 | Static HTTP START 入队不等于活动；真实 START 终结后还需独立 QUERY；STOP 全退休 |
| 3 | DHCP 等租约期间不确认活动；真实 Offer/ACK、IP 与 HTTP listener 齐备才通过 |
| 4 | UDP Video 配置值复制、ARP 就绪、HTTP/Echo 互斥、唯一 UDP PCB |
| 5 | Desired 与 Active 分离；配置更新后必须 RESTART，冻结在途配置，禁止覆盖 pending |
| 6 | 非法配置不改变原 Desired、Active 或停止旧实例 |
| 7 | START 就绪等待中 STOP 撤销期望但不清未终结身份 |
| 8 | 真实四槽命令队列背压后按原事务推进，不重复创建实例 |
| 9 | Control 终结队列满时保留真实 Camera 终结；未交付结果不能确认网络活动 |
| 10 | Camera/USB/Storage/IPC 无权直接改变资源；直接投递 Mailbox 也由 Network 消费侧拒绝 |
| 11 | 30 秒网络端点等待截止后实际 STOP、Camera 依赖回收和首错保留 |
| 12 | Raw Camera 不能配置网络视频；USB 原路径继续可用 |
| 13 | 六轮 STOP/START 全部执行资源退休与重新创建 |
| 14 | 自动恢复期间显式 STOP 取消恢复，不再重启 |
| 15 | 迟到/无匹配终结不改变当前 Active 配置或实例 |
| 16 | Camera + USB + Storage + Network 联合生命周期；只停网络保留已有消费者 |
| 17 | 真实 Mailbox 层：不同 requester 同 ID、值复制、队满、结果预留回滚、终结背压、恰好取回一次 |
| 18 | 自动恢复查询位、成功后保留历史首错；恢复沿用原 Active 快照，不采用新 Desired |
| 19 | 自动恢复配额耗尽后的运行期故障，转真实 STOP 并回收依赖 |
| 20 | Camera START 真实 IO 失败，不隐式启动网络，自动回退 |
| 21 | Camera 已入队 START 超时，保留身份；迟到真实 ACK 后实际停止，不丢资源事实 |
| 22 | 30s 后真实 ready QUERY 先进入 BusinessDrain，再 Poll；禁止迟到成功 |
| 23 | 140s 后真实 START ACK 先 Drain，再 Poll；保存资源事实后回退 |
| 24 | Supervisor Recover(Network) 明确执行 STOP，不隐式重新启动 |
| 25 | 140s 后真实 RESTART ACK 先 Drain，再 Poll；旧新实例均正确收尾 |

UDP 的离线 ARP 对端使用既有夹具支持的 192.168.50.1，目的端口 5600；本机仍为生产 Static 192.168.50.2。真实 PC 192.168.50.10 的硬件证据继续保留，测试夹具对端不改生产配置默认值。

## 历史断言与契约迁移

原 fixture 的全部 1381 个 CHECK / VIDEO_CHECK 表达式保留且顺序不变，scenario116 新增两条前提断言，显式提供 Static/HTTP 配置、Link 和真实时钟推进；原 N5 Producer 仅新增一条 DHCP/HTTP 配置前提断言，并同步推进 RTOS tick。`audit_legacy_assertions.py` 以冻结生产候选 78278968afafe881f8bda2584c490206ef9a191a 为准逐项检查。

旧 scenario143 的 24 个断言原样保留，继续真实执行。其 IPC START / Camera RESTART 允许成功的旧业务准入契约，被 M1 要求的 CONTROL 独占生命周期替代。因此该场景的当前结果必须标注 `CONTRACT_SUPERSEDED`，实际运行仍为 FAIL，不计作 PASS，不删除、不改为跳过、不静默分派新用例。Mailbox 原覆盖由新 case17 接续，资源越权拒绝由 case10 验证；具体逐项映射见 `LEGACY_CONTRACT_MIGRATION.md`。

case17 直接调用真实已发布 Mailbox 的公开 Request/Receive/Complete API，显式只测传输层。测试产生的硬件报告是该层终结载荷，不是 NetworkService 的实际启动证据；不得拿它替代 case2/3/4 的实际生产就绪证明。

## 限制

该专项不模拟完整 FreeRTOS 抢占调度、中断时序、PHY 电气故障、真实 DMA/MPU/DCache 或 25 FPS 性能。使用真实静态队列和生产消息路径可验证值复制、事务身份和背压；抢占、硬件并行、MDIO 根因与长稳仍属于后续正式固件实板门禁。

## 原 N5 Producer 的时钟与执行预算

原 scenario121/123/127 的控制器仍使用 Supervisor_Set，不会直接启动 NetworkService。M1 取消隐式网络配置后，测试必须显式 Configure(DHCP,HTTP)，并同时推进 `g_hardware.now_ms` 与 `test_tick`；原控制器、全部原 CHECK、400轮上限及 `g_n5_ready_ms=1000` 均未改变。

旧控制器自己的 1 秒检查只在 Supervisor 计划结束后运行，M1 的独立 QUERY 门禁会先等待 30 秒。因此这些历史场景继续验证最终 TIMEOUT 和完整回收，**不证明原 1 秒精确截止仍生效**；该测试控制器的时间契约需单独登记，不能用于产品硬件验收。新 case11/22 明确验证正式 Supervisor 的 30 秒门禁及迟到结果处理。

新增就绪 QUERY 增加了实际 Cortex-M 指令数；只将实际耗尽的离线模拟器保护预算扩至有限的20,000,000条，未修改任何 C 时间窗口或断言。旧/新预算及实际指令计数见 `EMULATOR_GUARD_AUDIT.md`，原耗尽结果保留。
