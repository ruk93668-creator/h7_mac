# 菜单与现有业务接口

以主线 `e9f20cfa` 的实际页表和源码为准。

| 菜单 | CM4 现状 | CM7 正式入口 | 实施边界 |
| --- | --- | --- | --- |
| Camera | Camera Status、Format 为信息页 | Control 中的 `AppV3Supervisor_Set()`、查询及 `CameraService_Request()` | 以实际编译模式和 OV5640/Media 固定能力校验参数。变更前由 Supervisor 处理消费者与租约，未知模式返回明确错误 |
| USB | USB 信息页 | Supervisor 管理 USB，转交 `UsbService_Request()` | 分别报告服务启动、USB 连接、枚举和 UVC 输出。读取服务所有者发布的状态 |
| SD | Storage Info 信息页 | Supervisor 记录组件及 `StorageService_Request()` | 独立报告卡存在、卷挂载、录像活动及错误。新增容量查询只能由 Storage 所有者调用现有文件系统层 |
| Ethernet | 现有 Network 菜单，当前仅返回项 | `AppV3Supervisor_StartNetwork()`、`StopNetwork()`、`Query()` 和 Network Service | 沿用现有菜单加最小必要信息入口。PHY、地址、数据输出和恢复分别取证 |
| System | 现有 Tasks、Memory、CPU、Runtime 等页面 | 现有 IPC 诊断、Control 栈水位和服务结果 | 当前 System 构建传空数据，需接副本。CPU 利用率和动态堆统计在当前产品配置不可用时显示未知 |
| 配置 | 各原页面的用户偏好 | CM7 Config Manager、Supervisor、QSPI BSP | 后台持久化，使用与运行状态分离的快照 |

CM4 页表位于 `CM4/Application/UI/oled_ui_page.c`，输入分发位于 `CM4/Application/app_oled.c`。旧的 INFO 选择事件统一走只读提示，需在应用分发层接入产品页适配，不下沉至按键驱动或页面绘图。

CM7 业务流程以 `CM7/ApplicationV3/Tasks/service_tasks.c` 的 Control 和 Supervisor 为准。任何成功入队都只表示申请已提交。终结必须匹配真实服务身份、命令号和执行事实，超时会保留对后续迟到回执的处理。

## 第一批页面接线

Camera Status 和 USB 在原信息页按确认键进入启停确认。返回键取消。确认前后由本核检查状态副本，已过期或已变化的状态不能产生旧请求。Camera Format 显示当前固件登记的模式。USB 通过旋钮切换连接及枚举视图和传输计数及故障视图。现有页面布局与异步刷新不变。

Control 仅在原任务中执行命令入口。Camera、USB、Storage 和 Ethernet 生命周期仍由现有 Supervisor 调度。Storage 只读挂载与录像持有互斥的同一个实例。Storage Info 用旋钮选择卷状态、录像状态、开始录像、停止录像或刷新。开始录像弹窗可调文件号，确认后才申请新建，成功需要匹配实际文件身份。

Network 的 Status 页显示 PHY、实际 IPv4、UDP 提交速率和故障。首次显式开启采用板级静态 HTTP 模式，UDP 需要经现有配置请求提供有效的目标地址和端口。System Tasks 接收登记任务的真实栈水位，Runtime 另显示配置存储结果。OLED 偏好在本核稳定后才提交给 CM7 RAM 模型。产品 Flash 槽未获准，当前不具备重启恢复 OLED 偏好。
