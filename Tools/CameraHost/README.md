# CameraHost

Windows x64 桌面网络 / USB 摄像头客户端。产品只有一个必需文件 `Release/CameraHost.exe`，无需预装 Python、Qt 或 OpenCV。配置和轮转日志自动放在 `%LOCALAPPDATA%/CameraHost`。

当前交付范围是软件候选。最新版含软件/本机网页同步旋转按钮，见 `docs/Rotation_20261208/ROTATION_REPORT.md` 与 `docs/CURRENT_RELEASE.json`。Roxy实机复核见 `docs/Roxy_20261208/ROXY_VERIFICATION.md`；`docs/FINAL_REPORT.md` 为原 c5fb20c 交付记录，原始证据不改写。真实 STM32 UDP 视频与干净 Windows 验收仍未完成，不能标为 `READY_FOR_FINAL_REVIEW`。

## 使用

1. 双击 `CameraHost.exe`，程序启动时不会自动占用 UDP 端口或打开相机。
2. 网络相机：选择已配置的本机 IPv4、相机 IPv4 和 UDP 接收端口，点击“连接摄像头”。默认 `192.168.50.10` / `192.168.50.2` / `5600`。板卡须使用现有固件向该地址发送视频，软件不启动或修改板卡。
3. 本机 IP 字段是接收 Socket 的绑定地址，不更改 Windows 网卡 IP。网卡需预先配置；防火墙由用户按实际网络授权，软件不修改防火墙。
4. 可勾选本机 MJPEG 网页。连接后在独立的“网页访问”页面打开 `http://127.0.0.1:8080/stream.mjpg`，或自定义网页端口。它与 GUI 共享同一 Receiver，不重复占用 UDP 端口。
5. USB 相机：切换模式，选择设备与可用格式，点击连接。画面按比例显示，底栏显示实际帧率。切换前会停止原来源。
6. 点击预览区上方“旋转90°”：每次顺时针90°，两次180°，四次恢复0°。软件预览立即更新，已开启的本机网络MJPEG镜像下一帧跟随；角度自动保存，重连和切换来源后沿用。
7. “网页访问”只调用系统默认浏览器，仅接受 HTTP/HTTPS URL；没有嵌入式浏览器。
8. “环境与帮助”列出当前 IPv4 和 USB 附加组件状态。缺少 Media Foundation 的 Windows N 版按微软说明安装后可重新检测；网络视频与网页不受该可选组件缺失影响。
9. 断开或关闭窗口会退休 Socket、HTTP 客户端和相机。若停止未确认，程序保留所有者并提示重试，不假装退出成功。

支持 Windows 10 22H2 / Windows 11 x64 作为目标环境；当前实运行宿主是 Windows 11 Home x64。USB 需要系统 Media Foundation 和相机驱动。未签名 EXE 可能被 Windows SmartScreen 提示，软件不会静默安装组件或修改系统策略。

## 源码结构

```text
Tools/CameraHost/
  main.py                 启动、日志与可选部署诊断
  camera_host/
    camera.py             唯一活动来源与切换
    network.py            原 Receiver 适配、后台接收、可选本机网页
    usb.py                Qt 原生 Windows 摄像头
    gui.py                摄像头、网页、环境页面
    config.py             校验与原子配置写入
    platform.py           系统组件与安全 URL 打开
    selftest.py           内置离线部署烟测
  tests/                  自动化回归与包审计工具
  docs/                   设计、结果与原始证据
  licenses/               内置第三方许可
  CameraHost.spec          独立 Onefile 打包配置
  build.py                构建与哈希记录
  Release/CameraHost.exe   唯一交付文件，Git忽略
```

原协议逻辑始终来自仓库 `Tests/Ethernet/UdpVideo/udp_video_receiver.py`。PyInstaller 直接将该模块编入 PYZ，不复制一份 Receiver，不启动外部 Python。

## 开发与构建

在同一仓库中使用 Windows x64 Python 3.11；以下仅供开发人员，最终用户无需执行：

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r Tools\CameraHost\requirements-build.txt
.venv\Scripts\python -B Tools\CameraHost\tests\run_tests.py --output output\CameraHost\tests.json
.venv\Scripts\python -B Tools\CameraHost\build.py
```

`build.py` 会校验固定工具版本，将许可内置，日志及构建清单放在 `Tools/CameraHost/build`。Release 仅生成一个 EXE；DLL、Qt 插件与 Python 运行库由 EXE 在系统临时目录自动释放。构建产物不进入 Git。

内置部署诊断（非正常启动前置条件）：

```powershell
CameraHost.exe --diagnostics C:\Temp\CameraHost\environment.json
CameraHost.exe --self-test C:\Temp\CameraHost\smoke.json
```

`--self-test` 发送本机合成 UDP、显示合成 JPEG；如果本机有可用相机，会短暂预览并只保存统计，不保存真实相机图像。这不能替代真实 STM32 验收，也不能自行证明干净 Windows 环境。

生产固件、M4/M7、Keil、RTE、原 Receiver 和原17项测试均未修改。本分支不合并 main。
