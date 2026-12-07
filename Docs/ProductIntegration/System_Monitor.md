# System 实际统计与显示适配

状态：`MODULE_SOFTWARE_READY / HARDWARE_NOT_RUN`。本分支新增System采样和纯显示转换，不修改共享IPC、Control循环、任务栈、Keil、MPU或中断。集成仍需主分支登记源文件、调用入口及真实静态栈尺寸getter。

## 正式接口

CM7：`CM7/ApplicationV3/Tasks/product_system.c/.h` 的 `ProductSystem_Sample(now_ms, status)` 只允许原Control任务调用。使用实际本地毫秒数，首次立即采样，随后至少1000ms；间隔未满返回BUSY且不改变输出。没有新任务、定时器或消息队列。

采样读取现有 `App_EventsReadStackWatermarks()`：它已经限制BOOT完成、普通Control任务及有效登记句柄。最低剩余栈由 `uxTaskGetStackHighWaterMark()` 提供，乘真实 `sizeof(StackType_t)` 转为字节，再与静态资源容量比较。任何条目缺失、容量未知或水位不合理，整组 `task_count=0`；未知不冒充零剩余或安全水位。

真实容量依赖主集成实现：

```c
bool AppV3_ReadStaticStackBytes(RuntimeEventTarget_t target, uint32_t *bytes);
```

声明预期放在 `CM7/ApplicationV3/Tasks/service_tasks.h`；本模块使用同签名的明确外部依赖。四服务容量应从 `app_services.c` 实际 `s_services[].thread.stack_words * sizeof(StackType_t)` 得到，Control由真实栈数组、IPC由 `ipc_task.c` 栈数组得到。不能在System模块重复一份1536/2048/768/512字常数代替真实登记。独立编译不等于该getter已在整机链接和执行。

IPC状态使用 `IPC_Service_GetRuntimeStatus()`，不直接访问Watch全局。该正式接口在短临界区返回一致副本；发布真实 `peer_state/read_result`，接口失败保留错误。uptime是CM7本地uint32毫秒计时，遵循原时钟回绕语义，不宣称超过49天的64位墙钟运行时长。

CM4：`CM4/Application/UI/product_system_view.c/.h` 的 `ProductSystemView_Build(snapshot, server_generation, received_ms, out)` 只转换已校验产品快照。会话和本地接收时刻来自正式IPC接收元数据；不读取共享内存、硬件或任务对象。非法数量、重复目标、未知身份、零容量或水位大于总容量时拒绝且保留旧输出。任务UI身份使用原target加一，名称来自固定登记身份，保持非零且不传指针。

## 真实有效性

284字节 `IpcProductSnapshot_t` 不改变，System子结构仅运输uptime、IPC结果和最多8个任务条目。当前实际采样包含Camera、USB、Control、IPC、Storage、Network六个登记业务任务，**不是含Idle的全部RTOS任务数**。UI局部增加REGISTERED_ONLY有效位，只有本适配器设置时显示 `REGISTERED 6`，原合法输入仍显示 `TASKS n`。

共享结构没有任务state/priority，所以新适配器填明确 `UINT8_MAX` 未知标记。现有renderer只对该标记显示N/A；原合法状态及P0..P4继续原语义。没有从栈余量推断RUN、READY、阻塞或当前优先级。任务CPU占用和整体CPU占用均不置有效位。

当前 `FreeRTOSConfig.h` 的 `configGENERATE_RUN_TIME_STATS=0`、`configUSE_TRACE_FACILITY=0`、动态分配关闭。没有可发布的CPU百分比或动态heap统计；Memory页显示HEAP N/A，CPU页显示CPU N/A。已知任务栈的SUM PEAK是各历史最小余量对应的已用量之和，既不是同时刻使用量，也不是整个系统RAM或完整栈上界。

原 `OledUi_SystemBuild()` 继续处理2秒新鲜度、离线和版本/会话校验。不能用CM4屏幕刷新时刻刷新`received_ms`；主集成应按实际收到的新快照更新元数据，不让重复展示的旧数据变新。

## 尚缺少的指标与公共契约

| 指标 | 当前事实与集成建议 |
| --- | --- |
| 所有服务故障/结果 | 产品快照中camera/usb/storage/network已有 `service.result/first_fault`，System总览可由主集成使用这些字段，不读调试全局，不需要复制进System子结构 |
| 队列使用量 | `AppV3Queue_Query(ticket, capacity, space)` 需要真实有效票据；模块不能猜私有句柄。若要展示，应由拥有者取得后统一定义单独的版本化快照；当前284B没有该字段，本分支未扩展 |
| CPU百分比 | 原运行统计关闭，不可由heartbeat、帧率、轮询次数或Idle次数伪造 |
| Heap | 正式产品使用静态分配，没有实际动态heap采样；不以零表示真实空闲大小 |
| 任务状态/当前优先级/Idle栈 | 现共享数据未提供，保持N/A；不能把登记任务列表称为全内核任务列表 |
| 恢复结果 | 各服务与Supervisor独立拥有，System不自动恢复，也不把历史first_fault等同当前不可用 |

## 软件验证与原始证据

入口：`python -B Tests/ProductIntegration/System/run_tests.py --output <独立输出目录>`。

最终Run：`output/S3SystemTests/20261207T153213Z-a0d6d2dc112e`。MSVC `/Od`、`/O2` 各5/5组、69条动态断言，合计138；真实ARMCC5分别使用正式CM7和CM4的CPU、defines、IncludePath、preinclude构建3个生产翻译单元，两优化共6次编译，全部0 Error/0 Warning。没有声称已经完整链接整机或执行板卡。

独立工作树基于 `80dba0c5`，其中共享头比批准的 `b6adcafcbaa77006f0e1b232aa3db312530bf4e5` 少一个追加的 `IPC_PRODUCT_SET_RECORDING` 枚举。测试明确保留当前头与批准头的原字节及SHA，在隔离编译输入叠加批准头，Host和ARMCC实际使用b6版本；原工作树共享头没有修改。既有44/32/284字节编译期断言真实生效，未用内存改写结果声称兼容。

Host只在AppEvents的RTOS边界使用测试替身；实际新采样器、转换器、IPC类型和现有renderer同源执行。ARMCC使用真实RTOS头及正式工程路径，不使用Host替身。为MSVC输入转换旧GB18030注释编码，声明前后SHA并保留原始副本；生产旧文件保持原编码。

测试覆盖：非Control拒绝且无调用、启动零时刻、1秒限频、Tick回绕、BOOT/句柄/静态容量缺失、错误水位、IPC读取失败、未知peer状态、身份与数量校验、输出不变、新旧会话、2秒失效与离线、CPU/heap/状态/优先级未知，以及旧合法TASKS/RUN/P4/CPU显示。首轮未知优先级文字格式FAIL和旧头字节差异原样保留，新运行修正后通过，未改旧测试。

原始输入摘要、正式IncludePath、实际命令、退出码、双流及结果位于 `Tests/ProductIntegration/System/evidence/`。本机完整快照保留；审计子集不提交对象、EXE或本机工具运行库。实板调度、新鲜度、真实栈水位、跨核重连、CPU负载和整机回归仍为NOT_RUN，由主集成与用户最终验收。

原有两个renderer文件继续采用GB18030与一致CRLF；换行保真前后两优化ELF的ALLOC节字节和大小一致，见`evidence/newline_equivalence.json`。该检查不宣称含调试元数据的ELF整文件相同。
