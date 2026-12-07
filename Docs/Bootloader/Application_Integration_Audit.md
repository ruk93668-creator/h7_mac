# BL0 — ApplicationV3 启动与确认接入审计

源码输入为 `745e73cbcf93aeb4e68d0bd4180228e9a5a05006`。本轮只读审计和接口设计，未修改生产/Keil、未下载或运行实板。当前已有行为、计划新增行为和硬件假设不可混为一谈。

## 已核验的实际启动顺序

|位置|实际行为|Boot 接入含义|
|---|---|---|
|`CM7/Core/Src/main.c:119–143`|MPU 后先 EnableBootCore(C2)，等待其 STOP，再 HAL_Init/时钟|不能把现有 main 直接当作独立 Boot 主入口；否则 Boot 会提前放行 CM4|
|同文件`:149–168`|DCMI/Camera EarlyInit、IPC EarlyInit 成功后，只释放一次 HSEM0 并等 D2 就绪|应用真正唤醒点应保留；immutable CM4 gate 与 CM4 App 跳过旧 STOP 必须由双核设计配套验证|
|`CM4/Core/Src/main.c:82–107`|先 HSEM 通知及 STOP；唤醒后 HAL_Init、500 ms Delay、Framework|新 gate 已 STOP 后，CM4 App 不能再次进入这段旧 STOP 等第二次 Release|
|`CM7/Core/Src/main.c:172–203`|先 App_TasksCreate，再 Framework_InitRuntime，记录成功，最后启动调度器|不能把服务 Initcall 当作任务创建之前的配置/Boot 准备点|
|`CM7/Framework/framework_init.c:40–63`|PLATFORM→BUS→DEVICE→MEDIA→SERVICE→APPLICATION，首错即返回|Boot 核心不能直接依赖整个 Framework；产品显式准备点需单独固定|
|`CM7/ApplicationV3/Core/app_main.c:11–28`|App_Init 仅绑定只读 video/storage 指针并初始化 Record，位于 APPLICATION 等级|进入 App_Init 或返回 main 成功都不足以 Confirm|
|`app_tasks.c:17–61`|创建四个业务服务、Control、IPC；静态分配，部分失败禁止重试|不新增 Boot Task，不改优先级、栈和任务集合|
|`app_events.c:101–157`|main 仅准备屏障；运行中的 Control 验证所有接收端后广播一次 BOOT|BootControl 不能从 main 直接发布 BOOT，也不能伪造服务 ACK|

`CM7/ApplicationV3/Core/app_context.h:7–13` 的上下文只含 const Video/Storage 指针。Boot 集成不修改运行中的配置、帧 Lease、队列或服务对象。

## 服务已就绪与业务已工作是不同事实

服务登记表为 `app_services.c:39–95`：Camera 1536 words/prio3、USB 2048/prio4、Storage 2048/prio1、Network 2048/prio2；Control 为 768 words/prio2（`Tasks/service_tasks.c:23–28,953–960`），IPC 为 512 words/prio1（`Tasks/ipc_task.c:10–22`）。这些均是现有固定资源，不因 Boot 增加任务或改序。

每个服务任务在 BOOT 后、其自身上下文中仅初始化一次并通过原专用 startup 通道报告（`service_tasks.c:31–84`）。Control 先建立接收循环，再 ReleaseBoot；1000 ms 启动期限按 Tick 差、100 ms 轮询推进，先检查期限再接受报告（`:16–21,88–105,876–922`）。

`app_services.c:207–225,229–260,283–287` 聚合四个真实发布结果；全部成功且未有首错后，BusinessReady 才为 true。它不包括 IPC 运行期握手，也不证明服务正处理真实业务：

- Camera Init 检查配置并建立邮箱，状态为 HW_READY（`Services/Camera/camera_service.c:636–656`），不是采集帧成功。
- USB Init 明确保持端点关闭，只检查输出选择及邮箱（`Services/USB/usb_service.c:704–724`），不是主机枚举通过。
- Storage Init 明确不访问 SD，只检查采样参数及邮箱（`Services/Storage/storage_service.c:598–619`），不是卡存在、卷已挂载或录制成功。

健康配置应区分“固件启动健康”和“外部设备业务验收”。不能为了 Confirm 自动启动 Camera/USB/录像/网络，改变现有生命周期；也不能把 idle 但初始化成功的产品说成实板媒体通路验收通过。

## 可复用的真实只读接口与所有权

|接口|可证明的事实/调用限制|
|---|---|
|`AppV3_BusinessReady()`|四个初始化结果聚合成功，不是连续任务活性或硬件业务证明|
|`AppV3Record_Query(owner,&result)`|合法任务侧取得已发布服务的结果；READY/FAILED 与尚未发布 BUSY 区分（`Runtime/service_record.c:296–313`）|
|`AppV3Supervisor_Read()`|仅 Control 可读；active/uncertain/pending/first_fault/planning/timed_out（`Tasks/supervisor.h:39–75`、`service_tasks.c:703–710`）|
|`App_EventsReadStackWatermarks()`|仅 BOOT 后 Control；核验既有句柄并取历史最小剩余栈（`app_events.c:282–296`），不能单凭水位证明持续健康|
|`IPC_Service_GetRuntimeStatus()`|线程侧一致复制运行期状态，不写共享区（`CM7/Service/IPC/ipc_service.c:98–123`），可供 Control 健康适配器读|
|`App_StatusGetSnapshotAt()`|只允许唯一 IPC Task 编号/采样（`app_status.c:149–193`）；Control 不能绕过 owner 调用或直接读 Watch 结构冒充一致快照|
|`App_EventsIsOwner()`|要求 IPSR/PRIMASK/BASEPRI 均合法、调度器运行且为登记任务（`app_events.c:299–305`）；比 BSP 的 TIM6 可运行门禁更严格|

Supervisor 在 Control 中沿既有业务事件流 Drain 后 Poll（`service_tasks.c:897–911`）。Set 只是受理计划，真实终结按命令身份确认；stop 必须等待 `active=0, uncertain=0, pending_id=0, !planning` 等真实退休条件，不能将 Set(0) 返回 OK 直接当作业务静止（`:599–661,834–872`）。升级暂存/请求应复用该协调路径，不偷取邮箱、跨任务直改服务状态或引入新的生命周期组件。

## CM4 握手不能只看 READY 或旧快照

IPC Task 等 BOOT 后 RuntimeStart，再以 100 ms 周期发布/读取，保留真实本地年龄（`Tasks/ipc_task.c:77–116`）。`IPC_Service_*` 的运行期写入仍只属于 IPC Task（`Service/IPC/ipc_service.c:126–174,194–221`）；Boot 集成不能另设发布者。

`Common/IPC/Src/ipc_runtime.c:173–197` 明确首次 Ready 心跳只建基线，只有后续心跳变化才 `progress_seen=1`。1000 ms 无进展超时，历史 fault 保留（`:100–128`；`Inc/ipc_config.h:10–18`）。`ipc_runtime.h:7` 还明确运行期状态不证明对端属于新的启动会话。

**设计依赖：** M7 Boot 必须先核验选中 CM7/CM4 映像的同一事务与槽位配对，immutable gate 只按该选择启动 CM4；再观察本次启动后的 IPC 进展。仅凭旧 SRAM 的 READY、ONLINE 或 `g_ipc_*_debug` 不能确认正确的新 CM4。该关联应由 Boot 自身 handoff/metadata 与 gate 保证，不往现有 80 B IPC payload 塞版本/事务字段。

`Common/IPC/Inc/ipc_application.h:23,88–110` 锁定 80 B 与所有偏移。AppMessage 52 B、ServiceCommand 16 B 的既有 ABI 同样不因 Boot 修改；后续构建需再次实测，而不是只引用旧报告。

## BootControl_Confirm 的最小接入建议

新增产品适配逻辑可以位于 `CM7/ApplicationV3/Core/app_boot.c/.h`；只在 Boot Application A/B 目标启用，通用 Boot 核心不包含 V3/FreeRTOS 头。Control 原循环完成 Drain/Poll 后以非阻塞方式推进一个小的 BootHealth 观察状态，不增加任务、队列、消息或新的 Supervisor 成员。

建议确认条件全部成立：

1. 当前确为本次 PENDING 的 M7 实际执行槽，Boot handoff/映像/事务身份与 metadata 相符；不可由普通调用者传任意 slot 地址确认。
2. Framework 准备成功、BOOT 已释放、BusinessReady 成立，四个 Record 已发布 SYS_OK。
3. Control 在有界观察窗实际推进至少两次，Tick 前进，现有静态任务句柄/栈检查通过；初始化 ACK 只能证明相应任务已执行过准备，不能宣传长期活性。
4. 如本包包含 CM4：已确认本次 gate/映像配对；IPC RuntimeStart 后观察到 ONLINE、progress_seen、后续心跳进展，年龄在现有期限内，无协议/发布错误或致命历史故障。BUSY 是既有正常读取竞争类别，不能伪造成功或直接视为永久失联。
5. Supervisor 无 first_fault、超时或未确定资源；必要的已请求业务按真实结果确认。默认 idle 产品不要求 SD 卡、USB 主机或网络链路人为出现。
6. 调用在 Control 合法线程上下文、非 critical section；确认写入只在预擦好的冗余 metadata 位置进行短编程和读回，不在 Control 同步擦 128 KiB 扇区。

`BootControl_Confirm()` 公开接口本身应核验当前身份与不可变健康适配结果，不能依赖任意传入的 `healthy=true`。只有完整持久提交及读回后返回成功；响应/写入结果未知时保留 UNKNOWN，不自动重试、重置次数或把正在运行当作已经 CONFIRMED。下一次 Boot 用统一 metadata 扫描器判定真实提交结果。

可先按现有 100 ms 周期观察至少两个有效样本；精确 trial 总期限、栈阈值和可允许的可恢复故障集合须由 BL0 主状态机统一确定并在 Mock/构建证明，不能将此建议直接称作板上健康验收。新私有观察变量可以证明 Control 自己多轮推进，不能把 debug 计数器当作全部任务证据。

## 未确认超时的自动回滚：现有缺项

全 CM7/CM4/Common 生产代码扫描没有 IWDG/WWDG 启动/喂狗、BootControl 或受控升级 Reset 路径。HAL IWDG 开关目前注释（`CM7/Core/Inc/stm32h7xx_hal_conf.h:64`）。main Error_Handler 与 `CM7/Platform/RTOS/platform_rtos.c:59–69` 的断言会关 IRQ 后永久停住。

因此仅持久增加启动次数，只能在**再次发生复位后**回滚，不能解决挂死后的自动复位。BL1–BL5 必须增加 M7 受控 watchdog 或等价独立复位监督机制；这是明确的软件缺项，不是现状已经支持。禁止为此自动改 Option Bytes。超时配置须按真实时钟/器件误差与安装最坏耗时核验；只在阶段有真实进展/健康证据时喂狗，不能在无进展 HAL 轮询中无限喂狗。若选用启动后不可关闭的 watchdog，CONFIRMED 应用也必须正确继承喂狗责任。

## 集成边界与验证清单

- Bootloader 独立初始化 Tick/时钟/QSPI，不启动 FreeRTOS，也不调用 App_Init、Control 或 V3 Framework。
- Application 的 QSPI 显式准备优先放在 HAL/时钟后、HSEM release 前，避免 CM4 HAL 初始化与共享 RCC/GPIO 访问交错；不给 BSP 加自动 Initcall。具体位置配合 immutable gate、CM4 App 跳过旧 STOP 的新目标方案，旧 standalone 行为保留。
- StageBegin/Write/Finish/RequestUpdate 经唯一维护所有者，确认业务真实静止；不在活跃录制/USB/Camera/网络会话中用长同步写入饿死原 Control/IPC。QSPI Init 可能 5200 ms，不能藏在原 1000 ms startup 报告期限中。
- 内部 metadata 擦除安排在 Boot，Confirm 使用预擦位置。短编程仍须验证同 Bank 执行、Tick/IRQ、Cache 和 CM4 活性；不以“短”免除实际构建/时序证据。
- 软件测试覆盖：任一 init 失败、迟到 ACK、IPC 首次 Ready/旧 heartbeat/失联、错误 CM4 配对、fatal fault、健康窗未到、重复 Confirm、错误槽、确认撕裂、watchdog reset 和前三次未确认回滚。断言和原生命周期回归不删除、不放宽。
- 真实 HSEM/gate、供电、IWDG 时限、两核跳转、媒体共存、断电与稳定性全部 NOT_RUN。软件可按 `ASSUMED_PASS_FOR_DEVELOPMENT` 准备，但最终必须独立实板验收。

本文件不存在通过新增任务、修改 IPC ABI 或把 QSPI HAL 直露到业务层才能解决的架构要求。需要落实的是明确的 product write/discard 契约、配对 gate/metadata 身份、受控 watchdog 与有限健康确认；这些应由 BL0 总设计固定后在已授权后续阶段实现。
