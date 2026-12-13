# 整机产品集成架构

主线输入为 `e9f20cfa14f3e226904d0f1db5c5f9803ebd42aa`。本阶段在 `codex/h7mac-product-integration` 集成，由 CM4 承担菜单交互，CM7 承担业务执行和配置管理。

CM4 原旋钮与按键事件在应用主循环消费。产品页适配器只把显式用户意图交给本地请求入口，并读取完整状态副本。同步中的旧快照、命令等待和实际业务状态各有独立标志。屏幕刷新及输入队列依然由现有 OLED 应用持有。

CM7 的 ControlTask 消费产品请求，并把它转交现有 Supervisor。Supervisor 管理 Camera 与 USB、录像、Network 的依赖及其原有异步服务命令。对应服务的真实终结事件才有资格更新命令结果。设备连接、枚举、挂载、输出流等具体状态由相关服务负责采样。任务统计由 Control 低频读取，IPC 只搬运已完成的本地副本。

配置管理以静态 RAM 存储用户偏好。已验证的期望值与实际运行状态分离，修改稳定后在已有业务静止边界申请保存。QFLASH1 擦除与编程由 CM7 BSP 承担。启动读取在系统时钟和 TIM6 可用后执行，选择与 CM4 GPIO/RCC 初始化串行的时间点，缓冲区使用内部 SRAM。读取失败可使用默认配置继续启动并报告错误，默认录像策略要求用户显式开启。

## 文件所有权

| 责任 | 可独立修改范围 | 原有入口 |
| --- | --- | --- |
| 主集成 | 公共 IPC、CM7 Control 与 Supervisor、CM4 OLED 分发与页表、双核工程登记 | `Common/IPC/`、`CM7/ApplicationV3/Tasks/service_tasks.c`、`CM4/Application/app_oled.c` |
| Camera | Camera 服务取证及独立 Camera 菜单适配 | `CM7/ApplicationV3/Services/Camera/` |
| USB | USB 服务取证及独立 USB 菜单适配 | `CM7/ApplicationV3/Services/USB/` |
| SD | Storage 服务取证及独立 SD 菜单适配 | `CM7/ApplicationV3/Services/Storage/` |
| Ethernet | Network 服务取证及独立网络菜单适配 | `CM7/ApplicationV3/Services/Network/` |
| System | System 统计转换与独立 System 页适配 | 原 System 状态类型和 `App_EventsReadStackWatermarks()` |
| QFLASH1 配置 | 独立配置模型、双槽协议、存储接口及离线故障测试 | 现有 `BSP_QSPI_*` 正式接口 |

每个模块在独立工作树开发。公共协议、菜单页表、构建登记、现有任务入口由主集成统一修改。配置模块需要改动 BSP 策略或持久备份契约时先提交证据及设计差异。

## 源码规范

以 `CM7/Service/IPC/ipc_service.c` 的组织方式为参考。新增 C/H 使用四空格和独立行大括号，局部声明与执行段落分开。使用简短中文单行注释解释接口、私有状态、字段含义、权限、临界区和失败处理。HAL 及 RTOS 对象留在所属模块，跨层接口使用本地值类型与 `SysResult_t`。测试代码置于独立测试目录。

函数头说明职责。函数体内的中文步骤注释按控制流排列，复杂分支要说明状态转换、所有权和失败收尾。相机单帧交付及流式采集示例见[函数注释规范](Comment_Style.md)。
