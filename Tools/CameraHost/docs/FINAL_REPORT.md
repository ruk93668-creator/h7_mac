# CameraHost 软件交付报告

日期：2026-12-08。

**软件已交付；最终状态为 `NOT_READY_FOR_FINAL_REVIEW`。** 用户已明确选择“暂时不能发送，先交付软件”。真实 STM32 视频、物理 USB 拔插/双设备切换和干净 Windows 实运行仍未完成，不能把开发宿主部署测试包装成全部验收通过。

## 冻结与交付

- 仓库：`ruk93668-creator/h7_mac`。
- 开发基线：最新 main `3b7e49534ece69d8b359f70a479cf1cbf8cbff0f`。
- 独立分支：`codex/camera-host-pc`；未合并 main。
- 交付前远端 main 外部更新至 `3c314bed3940343b92400a89a75431044f9022e6`，差异为20个 OLED/Storage/IPC 等固件文件，与本次 Tools/CameraHost 及原 Receiver 路径无交叉。本分支保留开始时的 main 基线，未合并或覆盖该外部更新。
- 源码：`Tools/CameraHost`，本报告随完整交付提交冻结；完整提交号与远端核对结果在最终交付回执中提供。
- 最终文件：`D:/32/STM32H7/h7_mac_wk/Release/CameraHost.exe`。
- 最终 Release 目录仅有该 EXE，**45,707,659 B（约 43.6 MiB）**。
- SHA-256：`076af6483e81bba336d7491a01c0612c9690692adef9f586e1813648323522ac`。
- 运行不需要安装 Python、PySide6、OpenCV，或复制 DLL、插件、配置、字体及图片。

EXE 按仓库规则不提交到 Git；本机 Release 是二进制交付物。Git 保留完整源码、固定依赖、构建脚本、测试和审计证据。`Evidence/BUILD_MANIFEST.json` 与 `SOURCE_BINDING_FINAL.json` 将 EXE、源码及打包配置绑定，不以打包成功代替运行验证。

## 实现范围

| 功能 | 实现与证据 |
| --- | --- |
| 网络摄像头 | 本机 IPv4 绑定、相机 IPv4 来源过滤、UDP 端口、连接/断开、等待/失联/恢复状态、实际 FPS 与分辨率。工作线程直接调用原 `Receiver.feed/expire`。 |
| 原 UDP 协议 | 原模块和原测试逐字节保持 main 基线，SHA 核对一致；没有第二套接收协议、没有外部 Receiver 进程。 |
| USB 摄像头 | Qt Multimedia 原生 Windows 后端：设备名称/ID、格式枚举、预览、实测 FPS、切换、设备变化及错误处理、迟到回调隔离。 |
| 可选本机 MJPEG | 同一 Receiver 的有效 JPEG 镜像，`127.0.0.1:<端口>/stream.mjpg`；四客户端上限，慢客户端退出有确认。 |
| 网页访问 | 独立页面；HTTP/HTTPS 校验，`QDesktopServices.openUrl()` 调用默认浏览器；无命令拼接、无内嵌 WebEngine。 |
| 配置/环境 | 版本校验、原子写入、写盘错误不停止视频；检测 MF/EVR、Qt Windows 视频插件，USB 缺失不阻止网络和网页，提供微软链接与重新检测。 |
| 生命周期 | 统一 Manager 切换；未确认退出不清空所有者；后台 Socket/线程/HTTP 客户端退休；USB 由 Qt 停止并拆除会话。 |
| 依赖/打包 | Python 3.11 + PySide6 6.11.2，PyInstaller 6.22.3 Onefile；无 OpenCV、FFmpeg 或 Qt WebEngine。 |

“本机接收 IPv4”配置 Socket 绑定，**不修改 Windows 网卡 IP**。连接按钮只管理 PC 接收，不配置或启动板端服务。启动程序不会自动占用 UDP 端口或打开相机。

## 内部阶段记录

| 阶段 | 结论 |
| --- | --- |
| A 工程审计/选型 | PASS，见 SOURCE_AUDIT、TECHNICAL_DECISION。 |
| B 基础 GUI、浏览器、配置、检测 | PASS，真实 Qt 窗口测试和 URL 安全测试。 |
| C 两类后端 | 软件/Loopback PASS；USB 真实短测 PASS；真实 STM32 接收未验证。 |
| D 回归 | 68/68 PASS，包括原17项/204次检查；历史 FAIL 保留。 |
| E Onefile | 构建、全部 PE 审计、开发宿主隔离部署 PASS；干净 Windows NOT_RUN。 |
| F 交付 | 单 EXE、源码、报告及 SHA 已提供；最终验收仍不满足全部门槛。 |

## 最终软件与部署验证

- **68/68 测试 PASS**：Application 13、Network 22、USB 16、原 Receiver 17；原 Receiver **204 次检查**不变。
- 冻结 EXE 在独立中文/空格工作目录、全新 TEMP/LOCALAPPDATA、仅系统目录 PATH 下启动。
- 200 个合成 UDP 数据报 → 100 张 320×240 完整 JPEG；CRC、非法包、重组超时、冲突、解码错误均为 0。
- GUI 心跳定时器持续运行，网络/USB 切换和关闭通过；真实 USB 输出图像而不只枚举设备。
- 运行时只观察到 `CameraHost.exe`（Onefile 同名启动器/应用进程）；没有启动外部 Python，没有加载开发树 DLL，没有临时展开残留或 CameraHost 工作线程残留。
- 检查全部 **100 个内置 DLL/PYD 及 bootloader** 的普通/延迟导入，必需 Python311、qwindows、qjpeg、windowsmediaplugin 和原 Receiver 均内置，无未知依赖。
- 默认浏览器系统调用返回成功；URL 正反测试 PASS；外部网页内容本身未作验收。
- 四慢客户端实测：停止前六个工作线程，停止后零个，约 515 ms；另有线程创建失败、未退休资源阻止重连的注入测试。

最终部署详细结果以 `Evidence/Runs/packaged_delivery_final/` 为准，静态包审计以 `Evidence/Independent/BUNDLE_AUDIT_FROZEN.json` 为准。合成发送器的约21 FPS是测试泵调度结果，不是板端性能或 Host 吞吐上限结论。

## 硬件和外部环境边界

| 项目 | 结论 |
| --- | --- |
| 本机 Integrated Camera 三轮真实预览/断开 | PASS，1280×720，108/110/110 帧，约30.6–30.9 FPS。 |
| 冻结 EXE 的真实 USB 预览/网络来回切换 | PASS，详见最终部署 JSON。 |
| STM32 `192.168.50.2 → 192.168.50.10:5600` | NOT_RUN/NOT_VERIFIED；监听10秒为0包，用户随后要求先交软件。 |
| USB 物理拔插、第二台摄像头切换 | NOT_RUN；模拟路径已通过，不能冒充物理验证。 |
| Windows N 实际缺组件/安装后恢复 | NOT_RUN；模拟缺失及 GUI 可选能力隔离 PASS。 |
| 没有 Python/开发工具的干净 Windows x64 | NOT_RUN；宿主为 Windows11 Home，没有可用 Sandbox/VM 测试客体。 |

## 保留的失败与风险

1. 早期冻结烟测出现 USB 零图像、网络只完成5/26帧等 FAIL，全部原始 JSON 保留。后来同一旧 EXE 的 USB 对照可以输出画面，带诊断版本也有有效帧/零转换错误；**原失败的实际触发原因仍 NOT_PROVEN**。
2. 已证明的测试同步缺口：`start=True` 只表示异步接纳；旧烟测固定延时就发送/停止。已改为等真实 Socket 绑定与100帧完成，并按原 USB 五秒无帧窗口等首帧。100帧和CRC断言没有降低；不能仅由新 PASS 倒推旧失败根因。
3. 初始网络测试的发送器每帧更换源端口，违反原 Receiver 会话身份约束；只修测试发送器复用 Socket，原断言保留。原 FAIL 日志保留。
4. 断开是取消语义，会丢弃尚未消费的输入；验收需要先等目标帧数，不能把 STOP 当成排空命令。
5. 正常视频处理不占用 GUI 接收循环。断开有界同步等待最长约1.5秒；异常驱动内部阻塞无法由 Python 保证硬实时退出。未确认资源退休会拒绝切换/关闭并提示重试。
6. EXE 未签名，Windows SmartScreen/组织策略可能提示；软件不修改系统策略、不静默安装依赖。

## 隔离和保护

仅新增 `Tools/CameraHost`；M4/M7、Common、固件协议、Keil、原 Receiver 和原测试均无 Diff。原两个工作目录未被切换分支或重置，用户 Keil/RTE 哈希再次核对。没有烧录或控制 STM32，没有修改 main，没有 PR 或合并。

完整使用方法见项目 README；后续真实相机与干净环境操作见 HARDWARE_AND_CLEAN_ENV_TEST。完成本轮软件交付后停止，等待独立审核。
