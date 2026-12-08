# CameraHost 源码与环境审计

审计日期：2026-12-08（Asia/Shanghai）。产品开发分支 `codex/camera-host-pc`，直接基线 `3b7e49534ece69d8b359f70a479cf1cbf8cbff0f`。本次仅上位机开发，不修改 M4/M7、固件协议或 Keil 工程。

## 既有 Receiver

`Tests/Ethernet/UdpVideo/udp_video_receiver.py` 是现有协议唯一实现。`parse_datagram()` 校验 28 字节 H7 V1 头、标志、保留位、长度和偏移；`Receiver.feed()` 实现来源限制、最多两个未完成帧、乱序重组、重复/冲突检测、500 ms 超时及完整 JPEG CRC32；返回不可变 `CompletedFrame`。完整 JPEG 最大 61,440 B，每个分片最多 1,364 B，UDP 数据报最多 1,392 B，帧号按 uint32 回绕。

上位机应直接导入这些函数和类型，保留每个会话独立 Receiver。不得复制协议解析器，不得让 GUI 线程接收 Socket。冻结源码 SHA256：`bb37eece4dbbee1c6893309c8faaffabd1a20cd1c6e30328a73c1658d7b6ac49`。

原 CLI 已支持 `--bind`、`--peer-ip`、`--port`、`--web-port`，`_WebPreview` 只绑定 `127.0.0.1`，提供 `/` 和 `/stream.mjpg`，只发布最新完整 JPEG，不承担 UDP 重组。原 CLI 的 Tk/Pillow 预览是可选分支，CameraHost 的 Qt 预览不调用该分支。

原测试 `test_udp_video_receiver.py` 的 SHA256：`282e762235f058ca9692b0466fbb806d1319dbd125a6b93029f3f0d86ba6ecc4`。审计时直接运行原文件：17 项、204 次检查、全部 PASS。包括 CRC 错误拒绝、46 包最大帧倒序重组、来源过滤、超时、冲突、帧号回绕和 CLI 原字节保存。新上位机测试不能替代、删除或放宽这 17 项。

## 本机环境

- Windows 11 家庭中文版，10.0.26100，x64。
- Python 3.11.4；PySide6 6.11.2；PyInstaller 6.22.3 已安装，均为开发工具，不是用户启动前置条件。
- Qt 插件包含 `windowsmediaplugin.dll`、`ffmpegmediaplugin.dll`、`qwindows.dll`、`qjpeg.dll`。最终包应核对实际 TOC/依赖，不以开发环境已安装代替打包检查。
- PnP 发现 `Integrated Camera`，状态 OK。这仅证明枚举条件，不证明真实预览、拔插或两个不同相机切换已通过。
- HypervisorPresent=true，但 `WindowsSandbox.exe` 不存在，`Get-VM` 不可用；没有已证实可运行的干净 Windows x64 客体。干净环境测试必须单独标记 NOT_RUN/BLOCKED，不能用清空 PATH、换当前目录或开发机 EXE 启动代替。

## 验证分类

实际 loopback UDP 测试能够证明 EXE/接收适配的协议与生命周期，不证明 STM32 实物网络、网卡或 USB 热拔插。历史 H3 的缺帧 FAIL 与 MDIO 根因未证明风险属于历史固件证据，本任务不得改写。

开发机上原 Receiver 17 项 PASS 是当前已执行结果。USB 真实预览、GUI、EXE、真实 STM32、干净环境结果由最终执行记录填写，不因本审计而预先判定通过。
