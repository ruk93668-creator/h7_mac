# Roxy Camera 实机复核与诊断更新

日期：2026-12-08。来源：`codex/camera-host-pc`，父提交 `c5fb20c5ea346067d24d0edf3f73e83508cb2c4c`。

结论：**本轮新版单文件 EXE 在真实 Roxy Camera 的自动/JPEG 两种配置下，均通过实际 GUI 连接、出帧、预览控件显示和停止验证。原先用户报告的无画面触发原因仍为 `NOT_PROVEN`，未伪造根因关闭。**

## 现象与证据边界

- 用户明确表示 `ffplay -f dshow -i video="Roxy Camera"` 可打开，上位机能选到 Roxy 但连接后无画面。
- 当前物理设备为 `USB\VID_1209&PID_0001&MI_00\...`，PnP状态 OK。不能因设备名称推测它是虚拟摄像头。
- DirectShow 格式列表为 320×240、25 FPS、MJPEG。Qt Windows 同时报告 NV12 与 JPEG，其中 NV12 可能经过系统转换；这不是证明它发送原生 NV12。
- 源码后端自动/NV12/JPEG 三轮分别得到58/60/60有效图像，转换错误均0。真实源代码 GUI 的连接按钮路径也出图，后端计数98/97；第二轮旧探针事件计数因重复观察者会重复计数，因此不将其194回调当作194个采集帧。
- 旧 EXE 默认自测只选择 Integrated Camera，**不能作为 Roxy 已通过或失败的证据**。本轮修正自测可显式指定设备和格式，并走真实 GUI 连接按钮，记录设备身份和预览控件图像。
- 初查同时存在两个 CameraHost 实例。用户处理后仍有一个旧实例存活并锁定EXE；用户明确授权后结束它再更新。未证明该实例就是无画面的唯一原因。

没有更换采集框架、修改USB格式协商算法、加入外部FFmpeg或修改固件。新增正常连接/首帧/停止日志，避免只有失败日志而无法判断实际打开了谁。

## 冻结 EXE 验证

最终 EXE：`D:/32/STM32H7/h7_mac_wk/Release/CameraHost.exe`。

- 大小：45,709,203 B。
- SHA256：`b7be562d4a84d60f09449ef57f13d577ad541499ce36fc038d49a6b27c496751`。
- 原版EXE原样保存在本轮本机输出目录 `CameraHost_original_c5fb20c.exe`，不进入Git、不混入Release。

| 配置 | 目标设备 | 有效图像 | 后端/GUI分辨率 | GUI图像/Pixmap | 首帧 | 转换错误 |
| --- | --- | ---: | --- | --- | ---: | ---: |
| 自动 | Roxy Camera，明确名称和设备ID | 32 | 320×240 / 320×240 | PASS | 约484ms | 0 |
| JPEG，格式编号1 | Roxy Camera，明确名称和设备ID | 25 | 320×240 / 320×240 | PASS | 约234ms | 0 |

这是约一秒预览取样，不能视为长稳或25 FPS长期性能验收。每轮还保留100张合成UDP JPEG的CRC验证、网络/USB切换、全部资源退休检查。真实摄像头画面未保存为图片或上传，证据只含计数、尺寸和状态。

实际命令（开发QA，最终用户不需要Python）：

```powershell
python -B Tools/CameraHost/tests/run_packaged.py --exe Tools/CameraHost/Release/CameraHost.exe --output output/CameraHost/Roxy_20261208/frozen_gui_auto_final --usb-device "Roxy Camera"
python -B Tools/CameraHost/tests/run_packaged.py --exe Tools/CameraHost/Release/CameraHost.exe --output output/CameraHost/Roxy_20261208/frozen_gui_jpeg_final --usb-device "Roxy Camera" --usb-format 1
```

## 回归和隔离

- 69/69 回归 PASS：Application14、Network22、USB16、原Receiver17；原Receiver204次检查保留。
- 新增真实GUI连接按钮 → Manager → USB帧 → VideoWidget/Pixmap 的回归。
- 最终包全部100个内置PE与bootloader普通/延迟导入审计 PASS；无未知依赖、外部Python、FFmpeg或WebEngine。
- 两轮隔离PATH/CWD/TEMP/LOCALAPPDATA的实际EXE运行 PASS，未加载开发树DLL、未遗留接收线程或临时展开目录。这仍不是干净Windows客体测试。
- M4/M7、Keil、RTE、原 UDP Receiver 与协议未修改；本分支不合并main。

本轮实际编译输入和哈希见 `Evidence/BUILD_MANIFEST.json`。完整原始结果、枚举信息、诊断版记录和最终两轮结果均位于本目录 Evidence 中。原始历史交付与失败记录继续保留。

## 使用步骤

1. 关闭 ffplay，测试时只开一个 CameraHost。
2. 启动交付目录中的新版 `CameraHost.exe`。
3. 摄像头模式选择“本机 USB 摄像头”。
4. 设备选择 `Roxy Camera`。
5. 先选择 `320 × 240 · 25 FPS · Format_Jpeg`，再点“连接摄像头”；该项已实际验证。自动模式也已验证。
6. 如仍无画面，读取 `%LOCALAPPDATA%/CameraHost/CameraHost.log`；新版会记录实际设备、请求格式、首帧尺寸/延迟以及停止统计，不需要反复截图。

整体产品的真实UDP板卡、物理拔插、干净Windows等未执行门槛沿用原报告，不因本轮Roxy短测而改记PASS。

## 官方实现核对

Qt Windows后端基于Media Foundation；Qt6.11.2的FFmpeg摄像头路径也调用MF，因此“切Qt FFmpeg就等于DirectShow”是不成立的。本轮有实机成功证据，无需引入第二套采集实现。[Qt摄像头源码](https://raw.githubusercontent.com/qt/qtmultimedia/v6.11.2/src/plugins/multimedia/ffmpeg/qwindowscamera.cpp)

PyInstaller Windows bootloader会改变DLL搜索路径，但本轮没有缺失MF转换器/HRESULT证据，不能将其写为根因。Qt枚举有缓存，也不能仅凭该机制断言本次失败原因。[PyInstaller说明](https://pyinstaller.org/en/stable/common-issues-and-pitfalls.html#windows)、[Qt枚举缓存源码](https://raw.githubusercontent.com/qt/qtmultimedia/v6.11.2/src/multimedia/platform/qplatformvideodevices.cpp)
