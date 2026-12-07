# SD Storage 产品状态与显示适配

状态：`SOFTWARE_MODULE_TESTED / INTEGRATION_PENDING / HARDWARE_NOT_RUN`。

生产输入为 `80dba0c5bb4a7f2428f5ac9eebcf7fccf125c5fd`，独立分支为 `codex/h7mac-product-sd`。本模块只修改 Storage Service 所属 C/H，新增 CM4 纯显示/意图适配、独立测试和本文档；不修改公共协议、Supervisor、Control、页面表、Keil、FatFS、SD 块设备或 BSP。

## 接口与登记

| 接口 | 实际行为 |
| --- | --- |
| `StorageService_ReadProductStatus(IpcProductStorageStatus_t *)` | 普通线程复制所属任务整体发布的产品状态，不执行卡检测、块设备查询、FatFS 或文件操作。NULL 为 INVALID_ARG，ISR 为 INVALID_STATE，未发布为 NOT_FOUND，失败不改写输出。已发布后以有效位表达过期/未知字段。 |
| `ProductStorage_BuildStatus(storage,fresh,status)` | 卡在位、卷挂载、可用 KiB 分别使用自己的有效位。未知不显示为无卡或零空间；全局过期只显示 STALE。 |
| `ProductStorage_BuildRecording(storage,fresh,status)` | 显示真实录像活动、当前八位十六进制文件号及成功写入帧数，不从已挂载推断已录到帧。 |
| `ProductStorage_SetMountedIntent(enabled,command)` | 明确 0/1 的只读挂载预期；目标为 Storage，动作 SET_ENABLED，一个参数。 |
| `ProductStorage_SetRecordingIntent(enabled,file_number,command)` | 动作 SET_RECORDING，两个参数。开始只接受 `{1,非零文件号}`，停止只接受 `{0,0}`。不分配文件号、覆盖旧文件、提交命令或自动重试。 |

Root 只需登记新增 `CM4/Application/UI/product_storage.c`，CM7 继续使用原 `storage_service.c`。两个纯 Presenter 的返回值为 `bool`，Intent helper 返回 `SysResult_t`。所有 intent 清零代次、会话、请求号及未使用参数；这些身份由唯一 IPC 执行者填写。

`IPC_PRODUCT_SET_RECORDING` 的冻结定义来自协议所有者提交 `b6adcafcbaa77006f0e1b232aa3db312530bf4e5` 的 `Common/IPC/Inc/ipc_product.h`，追加动作值为 7。本分支没有提交公共文件；独立测试从该 Git 对象导出完全相同原字节，作为测试专用首个 IncludePath，记录提交、路径、长度、SHA-256 和实际 Git 命令。不使用魔法数字替代生产枚举。

## 已核验的软件事实

| 字段 | 来源与限制 |
| --- | --- |
| CONNECTED | 原 `BSP_SDMMC_ReadDetect()` 成功后实际返回的在位值。初始化邮箱不构成检测；失败时为未知，不等同拔卡。 |
| READY | 原 `SD_Block_GetStatus()` 的 present、initialized、fault 结果，且确有本任务 FATFS 租约查询。检测失败/失去租约后撤回旧块状态。 |
| SESSION_READY | 原 Mount 成功后的文件系统诊断 MOUNTED、原 mount_committed、FATFS 所有权及服务 ACTIVE 共同证明。关闭卷经原诊断 READY 且 mount_committed 已清除，才能报告已卸载。 |
| ENABLED | 本服务仍持有原 mount_committed 资源。该位不代表卡一定在位、文件系统当前可用或已经录到视频。 |
| STREAMING | 原录像准入仍开放、真实文件句柄有效且原 `MjpegAvi_t.frames` 已有成功帧；故障时撤回有效性。首帧前不伪造录制帧。 |
| RECOVERING / FAULT | 原 pending Recover 命令及原硬件 FAULT 状态。 |
| result / first_fault | 当前明确操作结果及原 Storage/录像首错；没有改写原故障、恢复或关闭流程。 |
| capacity | 仅原显式 QUERY 成功完成 `StorageFS_GetSpace()` 后的 `free_bytes / 1024`。不根据 SD 容量、分区配置或文件数量推算可用空间。 |
| file / frames | 原当前文件句柄、发起者提供的文件号及实际 AVI 完整追加计数；有记录首错时保守撤回 file_valid。 |

原 `StorageFS_GetDiagnostics()` 的五处调用改为等价观察 wrapper：每处仍只调用原函数一次，附带保存成功的卷状态，不增加 FatFS 调用。卡检测、块状态和容量也只在原有调用点记录。原 `StorageRecord_Path()`、CREATE_NEW、帧请求/归还协议、录像分段、同步关闭、恢复及首错处理保留。

发布仅发生于原 Storage 所属任务的成功初始化、推进及 Discard。新 API 不读取 `s_storage`/`s_record`，只在短 PRIMASK 保存恢复区复制固定状态及同次时间信息。临界区内不做外设或 RTOS 操作。没有新增任务、队列、互斥量、动态内存或采集租约。

## 时效

原服务在 READY 无工作时可以 `WAIT_FOREVER`，本模块没有为了刷新界面而修改等待策略或增加物理查询。

- 实际 Detect、Block、完整容量查询分别保存本地毫秒时间；读取显示不刷新这些时刻。
- 超过 1000 ms 的检测撤回 CONNECTED；过期块状态撤回 READY/SESSION_READY；过期容量撤回 capacity_valid 并返回数值零作为无效值。
- 任何潜在文件 Open、AVI 追加、AVI 收尾及记录故障都撤回旧容量；活动轮询不能替代新的完整空间查询。
- 持续运行的所属任务一旦观察到容量过期，永久撤回该次查询，不能在毫秒计数回绕后重新把它变成有效容量。
- 发布任务本身超过 1000 ms 未推进时撤回 STREAMING 和当前文件有效性。所属挂载资源及首错等稳定生命周期事实仍保留，不把过期卡状态伪造为已卸载。

因此 getter 可成功返回一份部分有效的副本。Root 可通过现有明确 Hardware/Record QUERY 获得新的物理/容量观察，不应把每次 OLED 刷新变成自动 FatFS 扫描。

## 挂载与录像边界

原 START 仍为只读挂载。原 RECORD_START 才请求写权限；若已经只读挂载，JPEG 返回 ALREADY_EXISTS，Raw 返回 NOT_SUPPORTED，均不会自动卸载或升级权限。录像只在首次真实帧到来时创建文件，使用 `0:/XXXXXXXX.AVI` 与 CREATE_NEW；同名时不覆盖、换号或自动重试。Raw 录像继续不支持。

文件号由上层明确提供，本模块不引入随机数、启动时间自动编号或碰撞重试。Root 产品路由需将只读挂载与录像命令分开，并在录像持有资源时拒绝普通卸载；这是新的产品路由约束。本模块没有静默改变原公共 `StorageService_Request(STOP)` 的既有停止/排空语义，也不声称单独服务模块已经实现了该中央路由门禁。

## 软件测试证据

最终运行在 `output/ProductStorage/attempt05`，原始文本副本在 `Tests/ProductIntegration/Storage/evidence/final/`。此前尝试保留原 output；本专项没有 FAIL 或 ERROR，未修改旧历史测试或断言。

```text
python Tests/ProductIntegration/Storage/run_tests.py --output <new-output> --deps <unicorn-and-pyelftools-directory>
```

| 实际组合 | 适用场景 | 结果 |
| --- | ---: | --- |
| JPEG / ARMCC5 O0 | 37 | 37 PASS |
| JPEG / ARMCC5 O2 | 37 | 37 PASS |
| Raw / ARMCC5 O0 | 31 | 31 PASS |
| Raw / ARMCC5 O2 | 31 | 31 PASS |
| 合计 | 136，1226 条断言 | 136 PASS，0 FAIL |

Raw 的六项 JPEG 写入场景 13、14、15、16、17、20 明确为不适用，不计 PASS；Raw 拒绝录像在适用场景中真实执行并断言 NOT_SUPPORTED。

20 次真实 ARMCC5 编译、4 次 armlink 链接均为 0 Error、0 Warning。Storage Service、原 `mjpeg_avi.c` 和真实 V3/Storage/BSP 类型头以 Cortex-M7/CORE_CM7 参与；纯显示源以 Cortex-M4/CORE_CM4 及当前 CM4 IncludePath 编译。四个生成镜像在独立 Unicorn Cortex-M 内存实例逐用例执行，SDRAM 索引区仅为仿真内存。

覆盖实际 Request/登记 Mailbox 回调、初始未知状态、只读挂载、明确容量查询、原诊断调用次数、Getter 无 I/O、各观察独立过期、Tick 短回绕及过期容量不复活、卡缺失/检测失败/块失败/诊断失败、分区号沿用、保留租约、Recover 首错、ISR/PRIMASK、明确 UI 意图及无效参数。

录像用例运行真实 AVI Begin/Append/Finish，以六字节非均匀夹具载荷核对 RIFF、00dc、逐字节内容、成功帧数、停止索引及头回写。该夹具载荷用于写入/索引语义检查，不代表真实 JPEG 解码或画面质量验收。内存文件模型还验证重名时零写入、短写后不宣称帧成功、文件与旧帧请求排空后才关闭卷。未写生产私有 static，未在生产源添加测试 Hook。

源码在执行前后逐字节哈希一致。记录包含实际 argv、退出码、编译/链接原始输出、逐用例原始日志、冻结协议输入和 SHA-256 清单。该模块测试不代替完整 FreeRTOS、真实 Mailbox/Supervisor/IPC 或真实 FatFS/SD 驱动回归。

## 尚未完成的集成与硬件项

Root 负责公共动作封套、Control/Supervisor 独立描述符、挂载/录像互斥产品路由、文件号输入方式、页面登记和正式 CM7 JPEG/Raw/CM4 构建。正式镜像 ROM/RAM/调用链栈增量需由集成 Map 核对，本夹具 Map 不冒充正式资源证明。

真实插拔极性、卡类型/分区、容量、录像文件可播放性、掉电、SD/Camera/USB/Network 共存、OLED 与命令往返均为 `NOT_RUN`。本分支没有修改 main、Keil，未下载固件或操作实板。模块软件通过不等于完整 S3 产品通过。
