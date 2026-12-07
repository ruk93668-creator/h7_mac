# Camera 产品状态与纯显示适配

状态：`SOFTWARE_MODULE_TESTED / INTEGRATION_PENDING / HARDWARE_NOT_RUN`。

输入为 `80dba0c5bb4a7f2428f5ac9eebcf7fccf125c5fd`，独立分支为 `codex/h7mac-product-camera`。本模块没有修改公共 IPC、Control、页面表、app_oled、Keil、CM4 启动或采集硬件配置。

## 已实现的接口

| 接口 | 约束 |
| --- | --- |
| `CameraService_ReadProductStatus(IpcProductCameraStatus_t *)` | 普通线程读取 CameraTask 整体发布的值副本；NULL 返回 INVALID_ARG，ISR 返回 INVALID_STATE，未发布返回 NOT_FOUND，超过 1000 ms 返回 TIMEOUT。失败不改写输出。不取得帧、不操作设备、不发命令。 |
| `CameraService_ValidateProductProfile(width,height,format,fps)` | 纯验证。只接受当前 Target 的 `VideoConfig_GetDefault()` 完整模式；零尺寸/零 FPS 返回 INVALID_ARG，其余不支持的模式返回 NOT_SUPPORTED。不重配传感器。 |
| `ProductCamera_BuildStatus(camera,fresh,status)` | CM4 纯文本映射。缺副本、过期、未知位分别显示 NO DATA、STALE、N/A；实际 FPS 与目标 FPS 分开。 |
| `ProductCamera_BuildProfile(camera,fresh,status)` | 只显示登记模式及 TARGET FPS FIXED；不创建配置写请求。 |
| `ProductCamera_SetEnabledIntent(enabled,command)` | 只接受明确的 0/1；填 Camera、SET_ENABLED、一个参数，清零其余字段。代次/会话/请求号由唯一 IPC 执行者填写，不直接提交或执行。 |

`CM7/ApplicationV3/Services/Camera/camera_service.h` 声明服务接口，`CM4/Application/UI/product_camera.h` 声明显示接口。Root 集成需登记新增 `camera_product_status.c` 与 `product_camera.c`，并由原 Control/Supervisor 路径执行命令，不在显示回调调用 Camera 硬件。

## 状态事实与所有权

`camera_service.c` 仅在原 Camera 所属任务初始化、推进、Discard 路径发布。原推进函数主体保留为私有 `CameraService_Advance()`，公开的原同名入口完成一次原推进后发布快照。除保存本次统计有效性与操作结果外，没有改变传感器、Media 或消费者借还流程，也没有新增外设读取。

| 字段 | 已核验的软件来源 |
| --- | --- |
| READY | 原 `sensor_configured` 成功事实，且真实 Device 为 READY 或 RUNNING；邮箱初始化成功本身不构成 Sensor READY。 |
| ENABLED | 原 `sensor_started`，停止真实成功后才撤回。 |
| STREAMING | 原 ACTIVE、sensor_started、capture_attempted、已确认取得并归还首帧以及本轮成功的 Media 统计。尚未首帧、停止处理中或 ACTIVE 统计失败时撤回该位的有效性，避免把未知当作停止。 |
| RECOVERING | 原请求 pending 且操作为 CAMERA_SERVICE_RECOVER。 |
| FAULT / first_fault | 原硬件状态及原首错；当前产品结果单独记录，不改写原故障处理。 |
| profile | 初始化传入的只读 `VideoConfig_t`，并通过当前固件固定模式验证。JPEG 为 320×240/JPEG/25，Raw 为 160×120/YUV422/10；两者来自不同 Target 选择，不开放运行期切换。 |
| fps | `CameraCapture_GetStats()` 成功取得的 completed_frames 差，除以 `Platform_TimeGetMs()` 差；不使用 OLED 刷新、消费者取帧次数或 output_fps 伪造。 |

单写者私有采样器和状态副本分开保存。发布/读取仅在短 PRIMASK 保存恢复区内复制固定对象和同次时间戳，调用 `Platform_SyncMemoryBarrier()`；临界区内不调用硬件或 RTOS。消费者不直接访问 `s_camera`。本软件测试核对临界区原值恢复与副本行为，真实抢占与中断延迟仍需集成及实板检查。

## 采样规则

`camera_product_status.c` 在同一活动实例取得两个有效采样点、至少间隔 500 ms 后计算 `frames * 1,000,000 / elapsed_ms`，以 64 位中间值避免乘法溢出，超出 32 位结果时无效。零增量是有效的实际零帧率。停止、采集错误、本轮统计无效、计数下降或超过 1000 ms 的区间均撤回旧帧率并重新建立基线。无符号相减支持短间隔毫秒回绕；逆行或跨长间隔不产生新帧率。计数回绕按重建基线保守处理。

应用初始化与初始首帧自检不报告已测 FPS。服务任务持续正常推进也不会把目标 25 FPS 当成真实采集结果。

`target_fps` 的来源明确是既有 `VideoConfig_t.output_fps`，表示当前固件登记的业务输出目标；原 Sensor `configure` 只接收 `CameraConfig_t`，本模块没有把该值宣称为已写入或读回的 Sensor 帧率寄存器。

## 软件验证

最终运行：`output/ProductCamera/attempt06`。可提交的原始文本在 `Tests/ProductIntegration/Camera/evidence/final/`，首次夹具依赖缺失保留在 `evidence/attempt01_error/`。原 output 中各次尝试不删除或覆盖。

```text
python Tests/ProductIntegration/Camera/run_tests.py --output <new-output> --deps <unicorn-and-pyelftools-directory>
```

| 组合 | 用例 | 结果 |
| --- | ---: | --- |
| JPEG / ARMCC5 O0 | 35 | 35 PASS |
| JPEG / ARMCC5 O2 | 35 | 35 PASS |
| Raw / ARMCC5 O0 | 35 | 35 PASS |
| Raw / ARMCC5 O2 | 35 | 35 PASS |
| 合计 | 140，852 条运行断言 | 140 PASS，0 FAIL |

20 次真实 ARMCC5 编译、4 次 armlink 链接均为 0 Error、0 Warning。CM7 源使用 Cortex-M7、CORE_CM7；显示源使用 Cortex-M4、CORE_CM4 和当前 CM4 IncludePath。四个链接测试在 Unicorn Cortex-M 模式执行实际生成的生产函数；每个用例重新建立模拟机内存。

| 用例 | 覆盖 |
| --- | --- |
| 0–4 | 未发布、NULL、错误任务初始化/推进、登记配置尚无硬件、发布超时、错误任务不能刷新时效。 |
| 5–12 | 经公开 Request 与登记邮箱回调驱动真实 Camera 服务；首帧、24 FPS 实测、短区间、停止、Media 故障、统计 BUSY、计数重置、重启、Recover 保留原首错。 |
| 13–15 | ISR 拒绝、PRIMASK 保存恢复、Discard、非法初始化。 |
| 16–25 | 纯采样器回绕、零帧、区间不足/过期、停止、计数下降、64 位运算及结果范围、逆行时间、完整固定模式验证。 |
| 26–32 | 纯显示状态/格式、STALE/UNKNOWN/FAULT、目标与实际 FPS 分离、明确 0/1 intent、非法 2 不改写输出、NULL。 |
| 33–34 | 未首帧不能宣称 STREAMING；读取副本不重复配置/启动硬件；START 失败立即保留错误并沿原停止回退完成。 |

夹具只模拟底层硬件、时钟、消息 FIFO 和 Mailbox，生产 Camera 私有 static 从未被测试写入。使用真实 V3、Media、Device、公共 IPC 类型头；未在生产源添加测试宏或 Hook。该专项不代替完整 FreeRTOS 调度/真实 Mailbox、Supervisor、IPC 往返或采集实板验证。首次运行唯一错误为测试自己的 Tasks IncludePath 缺失，保留原编译命令及退出码；未修改生产代码或断言规避该错误。

## 集成与待验收项目

- Root 负责新源登记、Control 调用、跨核状态与命令执行、已有 Camera 页面路由，当前分支未修改这些共享所有者文件。
- 不增加任务、互斥量、队列、动态内存、运行期分辨率、媒体租约或 ABI；本模块新增私有状态、纯计算及固定副本。产品全量 ROM/RAM/调用链栈增量需在正式 JPEG/Raw/CM4 集成 Map 中记录，本专项 Map 仅属于隔离夹具，不能当作正式镜像资源证明。
- Sensor READY、完成帧计数和 FPS 的真实硬件正确性、启动/停止命令真实终结、OLED 可见性与按键交互、Camera/USB/SD/Network 共存和长期运行均为 `NOT_RUN`。
- 本模块没有改变 main，没有下载、烧录、擦写或操作实板。提交只代表模块软件证据，不代表完整 S3 产品验收。
