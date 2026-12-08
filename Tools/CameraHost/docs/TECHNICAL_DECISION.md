# CameraHost 技术选型

日期：2026-12-08。此文说明选型理由；实际构建和测试结论以最终证据为准。

## 主栈

选择 Python 3.11 + PySide6 Widgets。窗口、图像、配置、URL 和 USB 摄像头均使用同一 Qt 家族，网络协议直接复用现有 Python Receiver。相比 C#/WPF 或 C++/Qt，不必跨进程封装 Python 协议核心，也不必重写已验收的重组器。Widgets 足以实现以视频为中心的桌面界面，无 QML/WebEngine 的部署体积与启动负担。

## USB

选择 Qt Multimedia 原生 Windows 后端：QMediaDevices 枚举和设备变化、QCameraDevice.videoFormats/QCameraFormat 报告可用格式，QCamera + QMediaCaptureSession + QVideoSink 预览。Qt 提供分辨率与帧率范围，实际 FPS 仍按收到的有效视频帧单调时钟计量，不把最大格式帧率当作接收性能。

OpenCV 会增加另一套视频依赖，设备友好名称、热插拔、格式枚举仍需额外 Windows 接口。直接 Media Foundation 可减少 Qt Multimedia 插件，但 COM 线程、设备枚举、媒体类型与生命周期代码量更大，本任务无明显收益。Qt native `windows` 后端使用系统 Media Foundation；强制该后端可避免运行时因环境变量切换到非预期 FFmpeg 路径。

USB 依赖检查与故障仅禁用 USB。网络预览和网页访问不应因 Media Foundation 或摄像头驱动缺失而禁用。Windows N/KN 的 Media Feature Pack、隐私权限、驱动问题需给出准确说明，不能把无摄像头误判成缺组件。

## 网络与 GUI 生命周期

后台线程独占 UDP Socket 和 Receiver。GUI 只读取最新图像及统计，不为每个分片排队信号。每次连接建立新 Receiver 和停止事件；停止先请求退出、关闭/超时唤醒 Socket，再确认线程退休后允许重新绑定。端口冲突需要明确报错，不能依靠 SO_REUSEADDR 让两个接收器竞争同一端口。

摄像头管理器拥有当前 backend，切换前完成旧 backend.stop。USB 原生多媒体内部异步采集，网络接收后台线程，网页通过 QDesktopServices.openUrl 打开默认浏览器。只接受有 host 的 HTTP/HTTPS URL，拒绝脚本和文件等其他 scheme，不拼 shell 命令。

## 打包

选择 PyInstaller Onefile。它在 EXE 中收集解释器和依赖，运行时释放到临时目录，用户不安装 Python；当前开发机已安装其 Qt hooks，可直接核对插件与 DLL TOC。Nuitka Onefile 同样可部署，但引入 C 编译工具链和更长构建时间，对本应用 I/O 与 Qt 调用为主的性能没有已证明收益。

最终 Release 只放 CameraHost.exe。许可证文本、必要 Qt/Python DLL、Qt plugins 应内置 EXE；配置与滚动日志自动写入 LOCALAPPDATA。报告和中间目录单独保存。必须核对 qwindows、qjpeg、windowsmediaplugin，检查没有外部 Python 子进程、绝对开发目录依赖及 WebEngine。

Onefile 能构建不等于干净环境已验证。必须在无 Python 和开发工具的 Windows x64 中实际启动、解码和退出，缺少客体时标记 NOT_RUN。路径隔离和动态模块清单仅作为补充证据。

## 官方资料

- [Qt Multimedia](https://doc.qt.io/qt-6/qtmultimedia-index.html)：摄像头、捕获会话及 VideoSink API。
- [QMediaDevices](https://doc.qt.io/qtforpython-6/PySide6/QtMultimedia/QMediaDevices.html)：设备枚举与设备变化。
- [QCameraFormat](https://doc.qt.io/qtforpython-6/PySide6/QtMultimedia/QCameraFormat.html)：分辨率及帧率范围。
- [PyInstaller 工作原理](https://pyinstaller.org/en/stable/operating-mode.html)：内置解释器、依赖收集与 Onefile 释放。
- [Windows Sandbox](https://learn.microsoft.com/en-us/windows/security/application-security/application-isolation/windows-sandbox/)：隔离系统与受支持版本。
- [微软 Media Feature Pack 说明](https://support.microsoft.com/en-us/windows/experience/platform-variants/media-feature-pack-for-windows-n)：N 版可选媒体组件。
- [Windows 相机隐私设置](https://support.microsoft.com/en-us/windows/privacy/windows-camera-microphone-and-privacy)。

已知 Qt Python 部分旧部署页面仍含 2021 年 Qt6 不支持的历史说明；本项目不把旧说明作为当前打包支持证据，以安装版本 hooks、实际构建和干净环境结果判定。
