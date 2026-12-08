# STM32H747 OLED 第三阶段

软件评审状态为 READY_FOR_REVIEW。基线为 main 的 `3c314bed3940343b92400a89a75431044f9022e6`。

## 布局与路径

| 页面 | 显示与旋钮行为 |
| --- | --- |
| Monitor | 前两行是 Camera、Network、USB 与 SD 的状态。故障与恢复优先，随后在有采样时显示 Camera 和 UDP FPS。IPC 离线和协议异常优先占据首页。可选 OLED FPS 叠加在第三行右侧。 |
| System Menu | Camera、Network、Storage、IPC、System、Setup、Back。列表与 Tiles 共用位置指示与既有显示偏好。返回保留每页光标。 |
| Camera | Status 显示采集、实际 FPS、Sensor 或首错。Profile 保留分辨率、像素格式和目标 FPS。USB 仍在 Camera 下。 |
| USB | 概览显示服务、链路、枚举、UVC。旋钮切换到帧数、恢复与诊断结果。 |
| Network | 首屏显示服务、PHY 和 IPv4，旋钮继续查看 UDP FPS、B/s、错误与恢复。最长 IPv4 可完整显示。 |
| Storage | Volume 只读显示卡、挂载与剩余空间。Files 沿用目录浏览和文件大小切换。Record 显示当前录像、文件和写入帧数，沿用原启停或清错动作。 |
| System | CPU、Memory、Tasks、Runtime 使用已有系统快照的数据和有效性。IPC 数据在独立 Diagnostics 页面。缺失数据保留 N/A。 |

选择仍进入原页面或原操作。退出详情回到此前焦点。旋钮连续滚动可推进同一个详情窗口，确认、关闭和跨页仍隔离队列余项。弹窗立即显示完整内容，使用 CONFIRM、PROCESSING、SUCCESS、ERROR、TIMEOUT 等统一反馈。UI Tools 的布局、字体、光标、文字滚动和游标动画设置继续生效。

新增 SD Volume 追加在页面枚举末尾，旧 ID 无重编号。该只读页的持久化身份沿用 Storage，配置字段和 IPC 契约沿用基线。存储服务、命令发送条件、录像自动编号和文件浏览次数均由已有实现决定。

## 修改范围

- `oled_ui.c`、`oled_ui_menu.c`、`oled_ui_page.c/.h`、`oled_ui_status.c/.h` 与子菜单图标资源负责排版、详情标记、导航和状态文字。
- `product_{menu,camera,usb,network,storage}.c` 整理各页的展示优先级与操作反馈。
- `app_oled.c` 只调整 UI 入队后的消费方式和可选 FPS 位置。保留 50 ms 菜单定时器、100 ms 首页节流、四页异步传输和回滚事务。
- `Tests/OledMonitor/` 使用实际 UI 模块与模拟 IPC 边界。相关 ProductIntegration 夹具覆盖显示和已有操作入口。Storage 的 `--current-contract` 用于最新主线快照，不改变历史回放默认值。
- CM7、Common、IPC、CM4 Device/BSP/Framework、Keil 工程均与基线一致。

## 软件与构建

| 检查 | 结果 |
| --- | --- |
| OLED 默认 ARMCC O0/O2 | 138/138 |
| OLED 综合 ARMCC O0/O2 | 186/186 |
| Camera | 140/140 |
| USB | 64/64 |
| Network | 96/96 |
| Storage 当前主线契约 | 136/136，Raw 的 JPEG 录像用例仍按旧规则排除 |
| System 运行检查 | O0/O2 共 10/10 用例通过，ARMCC 编译通过。原脚本对照固定的 b6adcafc IPC 头文件，因 main 已扩展契约而仍报 NEEDS_FIX。本分支与 main 的公共 IPC 文件逐字节相同。 |
| Keil CM4 完整构建 | 0 Error、0 Warning。Code 52,682 B，RO 20,778 B，RW 1,488 B，ZI 5,816 B。 |

综合回归包含菜单项选择及返回、一级和二级图标、详情滚动边界、最长 IPv4、32 位计数、确认取消与超时、SD 查询路径、异步 BUSY 和失败回滚。原始失败日志保留在本地验证目录。CM4 HEX 的 SHA256 为 `363a175498ff0e7562b0db1eb6f3dca4ea52694f5a9e0c44093b10b57fec5d86`。

实板旋钮手感、显示观感、持续帧率与物理传输为 NOT_RUN。
