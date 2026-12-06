# M1 生命周期复审

审核对象：正式 `CM7/ApplicationV3/Tasks/service_tasks.c` 的 Supervisor、`supervisor.h` 配置契约，以及 NetworkService 的公开请求/真实结果边界。生产逻辑复用现有 ApplicationV3 事务和资源机制。

## 状态与证据

```mermaid
stateDiagram-v2
    [*] --> Disabled
    Disabled --> DependencyStart: 显式有效 START
    DependencyStart --> InstanceStart: Camera 真实 ACTIVE
    InstanceStart --> WaitReady: Network START 真实 ACK
    WaitReady --> Running: 独立 QUERY 满足当前模式就绪
    WaitReady --> Stopping: 错误 / 30s 截止 / STOP
    Running --> Recovering: QUERY recovering=1
    Recovering --> Running: 当前 QUERY 真正就绪
    Recovering --> Stopping: 162s 截止 / 不可恢复 / STOP
    Running --> Stopping: STOP / 不可恢复状态
    Running --> InstanceRestart: 预校验通过的显式 RESTART
    InstanceRestart --> WaitReady: 旧资源退休且新实例真实 ACK
    Stopping --> Disabled: Network 真正 READY 且依赖完成
    DependencyStart --> Stopping: 依赖失败 / 超时 / STOP
    InstanceStart --> Stopping: 失败 / 超时 / STOP
```

图中步骤属于同一 Supervisor 的 existing pending 身份及内部阶段，不新增任务或生命周期框架。

## START / RESTART

1. Configure 同步按值保存 Desired；配置版本、长度、保留值和模式不合法时保持旧配置。
2. START 请求先检查 Camera JPEG 格式和已知所有权。Camera 未启动时通过原 Mailbox 启动，并等待身份匹配的真实终结。
3. Network START/RESTART 使用 `NetworkService_RequestConfig()`；在真正提交前冻结 Pending Config/Revision。NetworkTask 持有自己的 Active/Pending/Recovery 值快照。
4. Network START ACK 只证明实例建立，Supervisor 记录 instance_owned，不设置 active_valid。
5. 独立 QUERY 的本次真实结果、HW_ACTIVE、模式就绪位和非 recovering 才确认 Active Config。
6. RESTART 的静态配置校验先于旧服务停止；动态地址检查仍由 NetworkTask 执行，运行失败按真实资源状态回退，不能提前承诺新配置生效。

## STOP / 故障回退

- 用户 STOP 立即撤销 desired_running 和自动恢复意图，且可加入已有流程；不覆盖 command_id、不清 pending、不伪造终结。
- 若依赖 START 已入队，继续等待其真实终结。迟到成功仅更新真实资源事实，然后沿既定 STOP 计划回收。
- 按反向依赖先退 Network，再退不再被 USB/Storage/显式 Camera 需要的 Camera。
- NetworkService STOP 负责生产 HTTP、TCP、UDP Video、FrameSource、Lease、netif、MAC/DMA 的真实退休。Supervisor 只在其真实 READY 终结后撤销实例事实。
- 清理失败保留首错和 uncertain 所有权，不通过清空变量继续启动；需要明确 STOP/恢复处理。未确认所有权的组件禁止直接 START。
- 故障回退只保留已确认 active 的其他显式消费者，避免重新启动尚未确认的 Camera/USB/Storage。显式 StopNetwork 保留其余业务目标。
- 稳定期 QUERY 发现非 recovering 的非 ACTIVE 状态（包括 QUIESCING/FAULT/READY），转为真实停止协调；不能永久停留在反复 QUERY 的假运行状态。

## 期限、背压与迟到结果

| 等待项 | 上限及处理 |
| --- | --- |
| Camera / USB / Storage 单步 | 10s；保留已入队身份；Network 相关依赖转回退。 |
| Network Mailbox 单步 | 140s，覆盖底层130s退役预算；超时不清已入队身份。 |
| START/RESTART 后独立端点就绪 | 30s；超时请求真实 STOP。 |
| 一次服务自动恢复观察 | 162s，覆盖130s退休+500ms冷却+30s就绪；不另启无限重试。 |
| 后台查询 | 每100ms且单在途；全部走真实 Mailbox/Business Event。 |

Poll 与匹配真实结果回调使用同一截止判断。Control 的实际循环先 Drain 后 Poll，因此回调在更新成功状态前也必须先判截止；期限之后到达的 START/QUERY/依赖 ACK 不能把 timeout 改写为成功。

Mailbox 请求 BUSY/NO_RESOURCE 时保留同一未提交步骤并在期限内重试。结果队列背压由原 Mailbox 暂存/Flush 推进，Supervisor 不制造替代回执。结果必须同时匹配 real_hardware、CONTROL requester、service、command_id；旧事务、重复事件或其他 requester 不能推进当前计划。

## 自动恢复及历史首错

NetworkService 自己执行一次有界恢复并发布 recovering 位。Supervisor 不读取调试镜像、不修改 PCB/DMA，只保留原 Session 配置、Camera 依赖并通过 QUERY 确认恢复状态。新 Desired 配置不会替换恢复快照。

恢复后 hardware.first_fault 保留故障证据；只要当前 result/HW_ACTIVE/ready/recovering 满足契约，就可以确认恢复完成。用户 STOP 取消自动恢复；通用 Recover(NETWORK) 同样是完整停止，明确 RESTART 才重新运行。

## 既有系统与未验证项

- BOOT 默认不自动启动网络；Supervisor整改相对冻结网络候选保留ControlTask、静态栈、TCB和BOOT屏障。相对main新增NetworkTask及其TCB/8KiB栈和必要队列配额，原有任务配置不变，见内存预算。
- USB、Storage 的原公开契约和组件表保留；网络流程使用同一 Camera 依赖协调。
- 正式 Raw 相机拒绝视频配置，不以改变相机格式隐藏不兼容。
- Camera Lease、单 JPEG 私有缓冲、8字节分段复制、DSB/CRC、TCP/UDP buffer 所有权仍由原生产模块管理。
- 未执行本轮实板烧录、复位或联合测试；MDIO新增66次根因NOT_PROVEN、25.673FPS仅100帧短测、H2最终STOP及H3/H4/H5缺项继续保留。

真实软件回归结果和完整失败记录由最终 `M1_REGRESSION_REPORT.md` 关联，不以本设计文字替代测试证据。
