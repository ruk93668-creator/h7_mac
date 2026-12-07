# Config Manager 软件实现

状态：`SOFTWARE_MODULE_READY / PHYSICAL_BACKEND_UNASSIGNED`。本分支新增纯C配置模型与逻辑A/B存储，不修改共享IPC、任务、Keil或BSP，不执行实板操作。

## 模型和实际消费点

生产代码位于 `CM7/Service/Configuration/config_model.c/.h` 和 `config_manager.c/.h`，只依赖 `sys_result.h` 与标准C头。没有UI、HAL、RTOS、动态内存、任务或恢复调用。

| 类别 | 持久字段及范围 | 现有依据 |
| --- | --- | --- |
| OLED | 九项偏好：布局0..1、光标0..5、曲线0..2、字体0..3、窗口0..1、时长偏移0..600且20步进、滚速0..300且25步进、明暗/FPS叠加0..1；菜单/页号0..15 | `CM4/Application/UI/oled_ui_tools.c:14–33`、`oled_ui_page.h:13–20` |
| Camera | 期望开启；JPEG320×240/格式3/目标25，或Raw160×120/格式2/目标10 | `CM7/ApplicationV3/Core/video_config.c:13–31` |
| USB | 期望开启 | `UsbService_Request`，不序列化设备已连接或已枚举 |
| SD | 期望挂载；分区0..4；录像1..25fps；容量1..256MiB；时长0或1000..min(86400000,65535×floor(1000/fps))毫秒 | 既有Storage/AVI约束；保留原抽样和停止语义，不加入循环录像 |
| Ethernet | 期望开启；Static/DHCP；HTTP/UDP视频；UDP主机序目标IPv4、端口及profile1 | `network_service.h` 的V1配置；Static仍为192.168.50.2/24，排除自身/网络/广播及跨网段对端 |
| System | `model_version=1` | 当前没有新增真实System用户设置，故不虚构亮度、语言或休眠功能 |

OLED默认沿用 `app_oled.c:29` 的 `{0,1,0,0,0,120,0,0,0}`。菜单/页面ID是此版本稳定产品编号，上层须结合页面类型和菜单条目数再验证恢复位置，不持久化指针、游标内部结构或动画时刻。

模型共29个固定宽度业务字，线格式116字节。Camera产品模式在Init默认值中固定；不同Raw/JPEG固件的有效配置不会直接应用，加载会默认降级并禁止覆盖原记录。HTTP不接受UDP对端字段，DHCP动态同网段等运行条件仍由NetworkService校验。没有记录实时FPS、PHY状态、DMA、连接、任务、错误或Frame Lease。

默认所有服务期望关闭；没有自动录像字段。期望值与真实服务状态独立，Config Manager不启动、关闭或重配置任何服务。Control须先进行产品能力校验，并以原Supervisor/Service实际结果发布运行状态。

## 接口和所有权

`ConfigManager_Init(ctx, defaults, backend, guard)` 绑定一次固定后端和入口守卫；ctx必须是零初始化的静态内部RAM。重复Init返回ALREADY_EXISTS，不能清除UNKNOWN锁存。NULL后端仍支持RAM配置，加载默认降级并保留NOT_SUPPORTED，保存保持禁用。

主要接口：

- `Load(ctx,budget_ms)`：启动只读加载一次；空白、损坏或I/O失败可默认继续启动，诊断区分原因，不自动格式化。
- `Stage(ctx,values,expected_revision,now_ms)`：按值更新经校验的完整期望；成功不表示业务已运行。
- `StageDefaults`：显式暂存默认配置；不擦两份副本，不自动开始录像。
- `DiscardStaged`：退回最近确认持久值或编译默认，UNKNOWN时拒绝。
- `Poll(ctx,now_ms,budget_ms)`：由既有Control节拍调用；实际修改停止3000ms后，固定守卫证明业务静止才保存。
- `GetCurrent/GetPersisted/GetDiagnostics`：按值复制，不提供可写内部指针。Current是RAM用户期望，Persisted是最后确认的Flash业务值，二者都不是运行中服务状态。

守卫在初始化时固定：LOAD证明启动入口，STAGE证明Control所有权，COMMIT还证明真正业务静止。模块不包含RTOS判断，集成方必须实现该固定检查；回调不是对恶意代码的安全边界，也不能用IPC传入的布尔值替代静止证明。实例busy防止固定入口或后端回调重入，不能代替多核硬件所有权。

相同配置不重写、不增加Flash序号；实际修改增加RAM revision并重置三秒合并时刻。RAM revision与Flash sequence分离，revision耗尽返回NO_RESOURCE。保存期间使用固定当前值，预算起点只建立一次，后端每步只获得剩余时间；Tick按无符号差处理回绕。

已确认存在的持久配置与本次启动默认分开记录，`using_defaults`表示未取得有效持久用户配置，并非逐字段与默认值比较。`last_result/first_error/cleanup_result`分开，读取失败、短传输、未知Schema、同代冲突、半圈歧义或未知写完成都禁止后续保存。

## 软件验证

正式入口：`python -B Tests/ProductIntegration/Configuration/run_tests.py --output <独立输出目录>`。

最终原始Run：`output/S3ConfigTests/20261207T141041Z-a50bc50c0746`。MSVC `/Od` 与 `/O2` 各13/13组通过、102927条动态断言，合计205854条；各自覆盖4295个断电切点，共8590个上下文。ARMCC5 Cortex-M7 O0/O2分别编译两份生产C与独立harness，均0 Error/0 Warning。ARM32 `fromelf` 符号确认每个静态ConfigManager实例8816字节；Host x64为8856字节。该数字是实例RAM，不是完整固件RAM或栈上界。

测试包含CRC标准向量、4096个位置逐字节破坏、字段范围、序号回绕/同代冲突/半圈、默认降级、无物理后端、静态入口/静止门禁、三秒合并、无变化不写、重启重载、A/B轮换、短读/短写、底层首错和清理错、正文/最终验读失败、未知完成禁止普通Load/Init绕过、备份拒绝、提交前外部变更与总预算耗尽。

早期环境入口错误、MSVC未初始化告警、ARMCC枚举初始化告警和正文切点FAIL均保留。正文仅魔数已写时的版本FF曾被初版误判为不支持版本；修正为先验证提交外壳，未提交候选不能阻止使用旧有效副本。断言未放宽。最终未执行旧模块或整机历史矩阵。

源码输入、实际命令、退出码、原始双流、结果和SHA清单位于 `Tests/ProductIntegration/Configuration/evidence/`。审计副本不包含EXE、OBJ、本机运行库或凭据；完整本机Run保留不删。公共 `sys_result.h` 仅在隔离Host输入副本中转码注释，原字节摘要保留，非注释C记号一致，仓库公共头未改变。

## 尚未完成的集成

共享IPC的字段转换、固定Control守卫、启动读取时序、正式工程登记、应用期望值、CM4偏好恢复和整体资源检查由主集成负责。物理Slot分配、现行EraseSector持久备份安排、产品BSP写窗口、实板供电/掉电与长期寿命均未取得新授权或实测，保持NOT_RUN。这里的软件通过不能作为整机或实板PASS。
