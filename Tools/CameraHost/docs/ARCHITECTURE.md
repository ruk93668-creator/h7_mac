# CameraHost 架构

日期：2026-12-08。开发基线：main `3b7e49534ece69d8b359f70a479cf1cbf8cbff0f`。本工程位于 `Tools/CameraHost`，不修改 M4/M7 固件、UDP 协议或原 Receiver。

## 实际模块

| 文件 | 职责 |
| --- | --- |
| `main.py` | 源码与冻结 EXE 的共同入口；在导入 Qt Multimedia 前选择 Windows 原生后端；初始化 QApplication、日志、设备管理和窗口；提供内置部署烟测与环境诊断入口。 |
| `camera_host/gui.py` | `MainWindow` 包含摄像头、网页访问、环境与帮助三个独立页面；`VideoWidget` 按比例展示最新图像，不保存历史帧。 |
| `camera_host/camera.py` | `CameraManager` 统一网络/USB 后端，切换前停止旧来源；只转发当前活动后端的事件。停止未完成时拒绝切换和窗口退出。 |
| `camera_host/network.py` | 管理 UDP 接收工作线程、原 Receiver 适配、Qt JPEG 解码、最新帧交换和可选本机 MJPEG 服务。 |
| `camera_host/usb.py` | 使用 `QMediaDevices`、`QCamera`、`QMediaCaptureSession`、`QVideoSink` 枚举并采集 USB 摄像头；处理设备变化、帧率和会话退休。 |
| `camera_host/config.py` | 校验版本 1 配置；读取缺失或无效配置时保留原文件并使用默认值；通过临时文件和替换写入配置。 |
| `camera_host/platform.py` | 校验 HTTP/HTTPS URL 并通过 `QDesktopServices.openUrl()` 调用默认浏览器；读取网卡 IPv4；检测 USB 可选的 Media Foundation DLL、Qt Multimedia 和 Windows 视频插件。 |
| `camera_host/selftest.py` | 内置离线部署测试，验证冻结环境、GUI 和本机 UDP 数据路径；不能代替真实 STM32 或干净操作系统验收。 |
| `CameraHost.spec`、`build.py` | 单文件打包及资源/插件收集；`Release` 只放 `CameraHost.exe`，中间文件留在开发目录。 |

```mermaid
flowchart LR
    GUI[MainWindow / VideoWidget] --> Manager[CameraManager]
    GUI --> Config[ConfigManager]
    GUI --> Platform[环境检查 / 默认浏览器]
    Manager --> Net[NetworkCameraBackend]
    Manager --> USB[UsbCameraBackend]
    Net --> Receiver[原 udp_video_receiver.Receiver]
    Net --> Latest[最新 QImage / 可选最新 JPEG]
    USB --> Qt[Qt Multimedia Windows 后端]
    Latest --> GUI
    Qt --> GUI
```

网页访问不嵌入浏览器，不使用 Qt WebEngine，不启动由用户 URL 拼接出的命令行。可选 MJPEG 服务器只是当前 UDP 视频的本机镜像，与“网页访问”按钮的系统浏览器入口分离。

## 统一设备接口

两类后端公开 `start(config) -> bool`、`stop() -> bool`、`is_running`，以及 `frame_ready`、`status_changed`、`stats_changed`、`error` Qt 信号。统计的公共字段为 `fps`、`width`、`height`；网络额外包含原 Receiver 的 CRC、丢弃、超时等计数。USB 的 `snapshot()` 返回采集帧、无效帧、转图失败、相机活动状态和首帧延迟等值类型诊断；另外提供 `enumerate_devices()`、`devices_changed`、`available`、`unavailable_reason` 和 `recheck()`。

`start()` 返回 True 表示已接受并启动打开过程，不能据此认定相机已经输出有效视频。网络会经历“正在绑定”“等待视频”“接收视频中”；视频中断后保留接收器等待恢复。USB 首帧到达后才报告预览状态。断开与模式切换使用同一个 `CameraManager` 退休路径。

网络配置包含 `bind`、`peer_ip`、`port`、`web_enabled`、`web_port`。USB 配置包含稳定的设备 ID 十六进制字符串 `device_id` 和当前枚举中的格式编号 `format_id`；设备格式变化后必须重新选择，不把旧编号当成跨驱动版本的稳定格式身份。

## 线程、图像与停止

- GUI、Manager、配置和 USB Qt 对象位于 Qt 主线程。Qt 原生多媒体后端处理采集；`QVideoFrame.toImage().copy()` 将图像从驱动帧生命周期中独立出来。
- UDP Socket、协议接收和 JPEG 解码位于单个 Python 工作线程。原 `Receiver` 独占其状态，不跨线程调用。Qt 主线程每 33 ms 读取一个最新 QImage，不按每张帧排队创建 Qt 信号，慢显示不会产生无界队列。
- 原 Receiver 仍限制最多两个未完成帧，完整 JPEG 上限 61,440 B。显示副本只保留最新图像；不是增加固件帧缓存，也不改变协议所有权。
- 可选 HTTP 仅绑定 `127.0.0.1`，持有最新一份 JPEG，最多接纳四个客户端；慢客户端具有 Socket 超时。HTTP 端口冲突只报告网页镜像不可用，不停止 UDP 预览。
- 网络 STOP 设置退出事件并关闭 Socket 唤醒接收，最多等待工作线程 1.5 秒。线程仍存活时返回 False，Manager 禁止重连/切换，不伪造已经释放。
- USB STOP 先调用 Qt 相机停止并检查 `isActive()`。仍活动时返回 False，保留会话。确认停止后拆除会话并由 Qt 所在线程销毁对象。任意第三方摄像头驱动内部异常阻塞不在 Python 的硬实时保证范围内。
- USB 每个会话捕获 generation 和 camera/sink 身份，退休对象的迟到帧或错误不能污染新连接；停止失败不会提前失效原身份。
- 窗口关闭先调用 Manager 清理；未完成时拒绝关闭并提示重试。正常退出不需要外部 Python 或接收器子进程。

## 本机 IP 的准确含义

界面的“本机接收 IPv4”选择或输入 **Socket 绑定地址**，并不会给 Windows 网卡配置 IP。用户必须先在 Windows 中将目标网卡配置为可达的地址；输入未绑定到本机网卡的 IP 会收到连接错误。`0.0.0.0` 表示监听所有本机 IPv4，不代表自动给网卡分配地址。

默认约定：板卡 `192.168.50.2`，PC 网卡 `192.168.50.10`，UDP 目标端口 `5600`，可选网页 `http://127.0.0.1:8080/stream.mjpg`。相机 IP 是接收来源过滤条件。CameraHost 不修改板卡 IP、发起固件 START/STOP、不改 Windows 防火墙，也不冒充板端配置工具。

## 配置、依赖与隔离

首次启动不需要任何配置文件。设置和轮转日志自动创建于 `%LOCALAPPDATA%/CameraHost`；写盘失败会提示，不能成为预览启动前提。EXE 允许向系统临时目录展开内置 Qt、Python 和插件。

USB 检测缺少系统 Media Foundation 或内置 Windows 媒体插件时，只禁用 USB 连接，网络视频和网页页面仍然可用；环境页给出微软说明并允许重新检测，不静默安装。内置核心运行库无法加载时由入口报告启动失败。厂商摄像头驱动、Windows 系统组件和默认浏览器属于外部环境。

项目没有第二套 UDP 分片协议实现。开发源码通过导入原 Receiver，冻结时由打包配置收集同一模块。原 17 项 Receiver 测试保留；额外测试覆盖后端封装，不替换或放宽原断言。
