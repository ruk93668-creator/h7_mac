# 临时 H3 PC 工具

本目录仅服务本轮独立 V3 实板验收，产品工程不依赖本目录。工具只接收 UDP 和分析文件，不发送板卡命令，不调用 Supervisor、lwIP、调试器或网卡配置接口。Camera/Network 的 START、STOP 仍由正式 Supervisor 路径执行。

离线准备不代表 H3 实板通过。H4、H5、30 分钟长稳不属于本工具范围。

## 文件边界

| 文件 | 职责 |
|---|---|
| `h3_common.py` | 复用既有 `UdpVideo/udp_video_receiver.py` 的协议与 CRC 重组；严格顺序、时钟、固定窗口、原始数据档案 |
| `h3_live.py` | Pillow 解码、Tk 同屏参考码和收到的视频；独立接收线程；有界显示队列；JPEG、视频和原始日志 |
| `mjpeg_avi.py` | 无新增运行库的 MJPEG AVI 档案 |
| `optical_clock.py` | 静态身份 CRC、成对 Gray 计数码、外部录像同钟端点及分位数区间 |
| `h3_audit.py` | 原始档案重放、PCAP 对照、外部光学视频分析、真实 STOP 终结核对 |
| `generate_keil_snapshot.py` | 仅生成只读printf命令文件和逐字段C表达式来源，不执行调试器 |
| `archive_offline.py` | 原样复制离线JSON/文本日志及源SHA，保留原目录及全部失败 |
| `test_h3_host.py` | 完全离线的正反向金样，不绑定 socket、不创建 GUI、不访问板卡 |

环境已检查：Python 3.11、Pillow 12.2、Tk 8.6、FFmpeg/FFprobe、`C:/Program Files/Wireshark/tshark.exe` 可用；不依赖 OpenCV。已有接收器源码未修改。

## 固定判据

- 在 START 之前启动抓包和本接收器，必须看见 `RECEIVER_ARMED`。
- 默认固定首 300 个完整帧，最低 100 帧；不存在跳过预热或选择最快窗口。
- 平均帧率：`(N-1)/(末帧完成时间-首帧完成时间)`，要求至少 25 FPS。
- 全部 JPEG 必须通过 CRC32、完整 Pillow 解码及 320×240 检查。
- FrameID 缺失、重复、乱序，分片乱序、重复、迟到、冲突、非法、CRC、超时、淘汰及显示队列溢出均必须为零。原接收器允许乱序，但本验收包装层按本轮较严格标准拒绝。
- 原始纳秒时钟须非负且单调；允许相同时间戳，拒绝倒退、浮点数及非数值。
- 首 N 帧末包关闭数据窗口；此后原 UDP、JPEG 和总计数以 `closure` 单独保留，不用后缀替换前面的坏帧。窗口边界必须没有未完成帧。
- PCAP 必须包含完全一致、唯一、连续的原始 UDP 窗口；不能漏掉抓包前缀数据报或靠 IP 分片。抓包后缀保留原本。
- `DATA_PASS_STOP_PENDING` 仅表示固定数据窗口及逐帧显示提交通过，不能替代最终 H3 PASS。

## 运行顺序

先由操作者准备 Wireshark、固定网络和外部相机录像。外部相机同时拍摄下面两个真实屏幕区域，开始时间须早于数据窗口，结束时间晚于所有所选标签在接收画面出现。

1. 左侧参考码由本工具显示。板载 OV5640 对准左侧参考码，避开右侧接收画面，避免反馈。
2. 右侧显示真正从板卡 UDP 收到并解码的视频。板卡拍摄画面中的参考码应清晰、完整。
3. 外部手机/相机同时拍清左右两个区域。推荐固定机位、曝光和帧率；保留原始视频、设备及曝光/滚动读出依据。没有误差上界不得填假值。

在工程根目录执行，所有路径使用本轮新目录：

```powershell
python -B Tests/Ethernet/MainH3/Host/h3_live.py `
  --run-id H3_YYYYMMDD_01 --software-sha <完整候选SHA> `
  --firmware-sha256 <实际验收AXF或HEX的SHA256> `
  --output <全新RUN目录> --stop-evidence <RUN之外的本轮STOP.json>
```

接收器先绑定 PC `192.168.50.10:5600`，限定板端 `192.168.50.2`。`--frames` 默认 300，`--max-seconds` 默认 300，仅作为本轮操作截止点。不得把这个截止点当长稳时长。

随后通过独立 V3 Test Service / 正式 Supervisor START。完成首 N 帧后控制台显示 `DATA_WINDOW_COMPLETE`。继续原始抓包和外部录像，通过 Supervisor 发 STOP，保存在途真实 STOP 身份与终结、资源快照。STOP 证据文件出现后接收器结束并保存清单。接收器从不发 STOP，也不改板上状态。

输出包括：RUN_CONFIG、DATA_WINDOW、CAPTURE_SUMMARY、每包原字节 `datagrams.bin` + JSONL 索引、每帧 JPEG + 完成 UTC/monotonic、显示提交日志、参考码日志、原始 JPEG MJPEG AVI、同屏软件合成 AVI、SHA256SUMS。AVI 的 25 FPS 容器时间仅用于观看，真实时序始终以 JSONL / PCAP / 外录 PTS 为准。

关闭窗口、中断、截止点、接收或显示异常都保留失败结果。所有输出用排他创建；不覆盖历史结果。

## 物理延迟的定义及误差

物理指标是**左侧真实屏幕某标签首次可见 → 该标签在右侧真实收到的视频屏幕首次可见**。包含等待 Camera 取样、曝光、传输、PC 解码和实际屏幕呈现；不冒充精确的传感器曝光起点到像素发光时间。

左右端点使用同一部外部相机录像的同一 PTS 时基。严禁板端 Timestamp 与 PC 时钟相减，严禁把 `Tk` 提交、解码耗时或软件画布录像当物理端点。

参考码每 200ms 更新。静态头有会话标识和 CRC32；动态计数使用 Gray 编码，每位同行放置原值与反值。过渡不清晰会产生歧义或识别失败，不挑选较快的候选值。边框、对比度、静态 CRC、Gray 配对均检查。

每个端点落在外录前一帧和首次清晰可见帧的 PTS 区间内。标签首次即出现、前帧遮挡或首次 Gray 歧义均 `NOT_VERIFIED`。在两端差值区间额外加入外录设备的最大曝光时间和最大滚动读出时间；P50/P95/max 使用全部预先确定标签的 nearest-rank `ceil(p*N)`，同时报告估计、下界和上界。至少 10 个完整端点；窗口中生成的全部所选标签都要覆盖，不能删掉慢标签。

软件金样：20 个延迟 10,20,…,200ms 的标签，PTS 间隔 10ms，曝光 2ms、读出 3ms，得到 P50=100ms、P95=190ms、max=200ms；P50 下界85ms、max上界215ms。另有有损 JPEG 双画面100ms金样。它们仅验证计算和识别，不证明物理设备通过。

外录文件审核 JSON 至少提供：

```json
{
  "source_kind": "external_camera_recording_of_both_physical_screen_regions",
  "run_id": "H3_YYYYMMDD_01",
  "optical_session": 123456,
  "video_sha256": "<原始外部视频SHA256>",
  "device": "<真实外录设备>",
  "external_capture_verified": true,
  "max_exposure_ms": 0,
  "max_rolling_readout_ms": 0,
  "description": "<真实时序依据和界限；示例0绝非建议值>",
  "exposure_readout_evidence": "<外录设备参数、元数据或实际测量的原始依据>",
  "endpoint_review": {
    "approved": true,
    "reviewer": "<审核者>",
    "source_role": "physical_reference_panel",
    "received_role": "physical_network_video_panel",
    "video_sha256": "<同一原始外录视频SHA256>",
    "record_path": "<原始视频端点和曝光依据审核记录>",
    "record_sha256": "<审核记录SHA256>"
  }
}
```

`optical_session` 从 RUN_CONFIG 读取。端点 ROI 由原始外录固定，分别为 marker 的 `x,y,w,h` 或 TL,TR,BR,BL 八坐标；禁止相同或相交 ROI。没有原始外录、同会话证明、曝光/读出界限或端点人工审核，保持 `NOT_VERIFIED`。

## STOP 和硬件原始证据

先准备三份只读printf文件。生成器不会连接Keil，不含LOAD、Go、RST或赋值。Keil INCLUDE要求程序先停止：INIT可在视频START前停止CPU后执行，随后恢复运行；STOP文件只可在真实STOP已完成后停止CPU执行。ACTIVE阶段保持核心运行，必须逐条执行文件内的普通printf，不用INCLUDE，不在数据窗口打断点。先保存原始console日志，再交由软件核对。

```powershell
python -B Tests/Ethernet/MainH3/Host/generate_keil_snapshot.py `
  --phase init --run-id H3_YYYYMMDD_01 --software-sha <40位SHA> `
  --firmware-sha256 <64位SHA> --output <新目录/INIT.ini>

python -B Tests/Ethernet/MainH3/Host/generate_keil_snapshot.py `
  --phase start --run-id H3_YYYYMMDD_01 --software-sha <40位SHA> `
  --firmware-sha256 <64位SHA> --output <新目录/ACTIVE.ini>

python -B Tests/Ethernet/MainH3/Host/generate_keil_snapshot.py `
  --phase end --run-id H3_YYYYMMDD_01 --software-sha <40位SHA> `
  --firmware-sha256 <64位SHA> --init-log <原始INIT console日志> `
  --output <新目录/STOP.ini>
```

INIT在接收器已armed、Supervisor START之前执行，记录IRQ/MDIO初值。ACTIVE在正式START完成后执行，仅记录真实公共终结的ACTIVE基线，不声称这个采样早于首个UDP包。STOP在正式STOP完成后执行；MDIO delta相对于原始INIT计数，IRQ/MAC则始终要求累计值为零，不能复位清计数。三份都有 `snapshot_<phase>_tick_begin/end` 的真实 `uwTick`，用于原始采样区间说明，绝不参与PC端延迟计算。

所有字段来源见生成器的 INIT/START/END映射及每次生成的 `.inputs.json`；终结与Camera状态只读 `g_h3_status.supervisor`（Control通过公开Read复制），硬件与池状态只读现有 `g_network_status` 诊断。命令每行小于240字符，方便Keil直接 `Include`；元数据标签来自已审核的本轮参数，实际数值来自相应公开表达式。禁止改写值或把生成的命令文件本身当作console执行结果。

STOP 派生 JSON 不能只列零值和任意文件哈希。原始 Keil 日志必须逐项包含完整数值行：

```text
H3RAW run_id=H3_YYYYMMDD_01
H3RAW software_sha=<40位SHA>
H3RAW evidence_kind=hardware_keil_console
H3RAW network_requested_operation=17
H3RAW network_desired_running=0
H3RAW terminal_command_id=<匹配终结命令号>
...
```

只有严格的 `H3RAW 字段=值` 原始输出才参与核对，不从格式字符串或人工 `fields` 列表推断。操作号17取自实际 Supervisor 保留的 `requested_operation`。当前公开快照不保证保留一瞬间的在途提交，必须如实记录 `NOT_SEPARATELY_CAPTURED`，禁止将终结号抄成虚构的在途提交号。终结关联由源码中的 Supervisor 身份校验、真实公共起止快照及独立审核共同证明。

派生 JSON 的必需字段：

| 字段 | 要求 |
|---|---|
| `run_id/software_sha/firmware_sha256/evidence_kind` | 与本轮一致，种类必须 `hardware_keil_console` |
| `controller_revision/supervisor_command_id/terminal_sequence` | 正整数 |
| `controller_first_fault/controller_command_result/controller_cleanup_result/supervisor_first_fault` | 全部0；不能隐藏测试/协调层的失败 |
| `controller_timed_out` | false |
| `terminal_command_id` | 与公开Supervisor终结的真实 `supervisor_command_id` 相同 |
| `network_requested_operation/network_desired_running` | Supervisor真实保留值17 / false |
| `network_terminal_sequence_start/camera_terminal_sequence_start` | START完成ACTIVE时公共终结序号，结束时必须更新 |
| `network_terminal_command_id_start/camera_terminal_command_id_start` | START完成时公共终结号，不能拿同一旧终结作为STOP |
| `network_terminal_hardware_state_start/camera_terminal_hardware_state_start` | 都为ACTIVE(3) |
| `network_terminal_real_hardware_start/camera_terminal_real_hardware_start` | 都为true |
| `terminal_service/terminal_requester` | 5 / 2，即 NETWORK / CONTROL |
| `terminal_result/terminal_real_hardware/terminal_hardware_state/terminal_hardware_flags` | 0 / true / 1 / 0 |
| `active/uncertain` | 0 / 0 |
| `network_instance_owned/network_pending_valid/supervisor_planning` | false / false / false |
| `driver_state` | 1，即实际 ETH_MAC_READY |
| `udp_pcb/tcp_pcb/tcp_seg/pbuf/heap` | 全部0 |
| `network_draining/network_flags` | false / 0 |
| `camera_terminal_command_id/camera_terminal_sequence` | 真实公共Camera终结的正整数身份 |
| `camera_terminal_service/requester/result/real_hardware/hardware_state` | 0 / 2 / 0 / true / 1，各字段完整名称均以 `camera_terminal_` 为前缀 |
| `camera_terminal_hardware_flags` | MEDIA_STOPPED(4)必须设置，FRAME_HELD(2)及DEVICE_ERROR(8)必须清除；允许FRAME_SEEN(1) |
| `irq_dma_error_start/end`、`irq_mac_error_start/end` | 全部0，否则硬FAIL |
| `mdio_wait_timeouts_start/end/delta` | 非负整数且 end-start=delta |
| `first_mdio_fault_*` | stage,tick_ms,macmdioar,macmdiodr,hclk_hz,mdc_clock_range,phy_address,phy_register,write 共9个uint32 |
| `observed_monotonic_ns` | PC读取本轮终结后记录，必须晚于数据窗口末帧；用Python `time.monotonic_ns()`，不用板端tick替代 |
| `raw_sources` | 每项 `path/sha256`，保留开始、STOP在途及结束的原始日志 |

上表所有实际身份、状态、硬件计数及首故障字段均须在 raw_sources 中找到相同 `H3RAW` 行。布尔值原始输出0/1，派生JSON使用true/false。不接受缺失字段、冲突重复行、错误哈希或任意说明文字代替现场。

当前公开API没有数值型Camera未归还Lease计数，禁止捏造为0。Camera退役采用源码支持的公共终结证明：`CameraService_StopMedia()` 必须确认 `CameraCapture_IsStopped()`、真实 `CAMERA_STOP_COMPLETE` 且无DRAINING，`CameraService_StopCapture()` 还必须确认 `!CameraFrame_Draining()`，才能发布READY；Network READY同时依赖 `NetworkFrames_Retired()`。保留该源码契约及对应终结原文。若公共在途Camera身份能够取得，也应单独留存关联原文。

最终STOP门还需要 `raw_public_snapshot_review`：`approved=true`、`reviewer`、`decision="PUBLIC_SNAPSHOT_RETIREMENT_PROOF_ACCEPTED"`、与 raw_sources 顺序一致的 `source_sha256s`、`record_path/record_sha256`。审核者须核对真实起止快照、固件来源以及上述资源退休与Supervisor身份匹配源码；未审核保持NOT_VERIFIED。这个门不允许用测试Service的STOPPED记账状态代替正式Service真实终结。

MDIO delta>0时不会自动PASS：需要 `mdio_impact_review` 对象，含 `approved=true`、实名 `reviewer`、`conclusion="NO_OBSERVED_TRANSPORT_IMPACT"`、`root_cause_status="NOT_PROVEN"`、与 raw_sources 顺序一致的 `source_sha256s`，以及 `record_path/record_sha256` 指向有证据的独立影响审核。根因风险仍保留 `NOT_PROVEN`。缺少审核时保持 `NOT_VERIFIED`；实际影响不允许通过此字段豁免。

`synthetic_offline_fixture` 即使全部原文数值匹配，也永远不能满足硬件 STOP 门。

## 离线复核命令

```powershell
python -B Tests/Ethernet/MainH3/Host/h3_audit.py `
  --run <原始RUN目录> --output <新的AUDIT目录> `
  --pcap <原始PCAPNG> --stop-evidence <本轮STOP.json> `
  --external-video <外部设备原始同屏录像> --timing-evidence <外录审核JSON> `
  --source-roi <左侧参考marker的坐标> --received-roi <右侧接收marker的坐标>
```

复核先验证原始清单、逐包档案、逐帧 JPEG 与原 UDP 重组逐字节一致，再检查 PCAP、物理视频和 STOP。只有各门均通过才能输出 H3 PASS。丢失证据不会替换成旧硬件轮或软件模型。

## 离线回归

```powershell
python -B Tests/Ethernet/MainH3/Host/test_h3_host.py --output <全新离线结果目录>
```

保留全部历史失败与中间结果。结果注明 `OFFLINE_SOFTWARE_ONLY_NO_BOARD_OR_SOCKET`。首次_01/_02记录了TShark输出True/False及十六进制offset的兼容问题；后续已修正数值读取，没有放宽IP分片、CRC或顺序门槛。

原31项、147断言与指纹 `1165ad8158079c7b6fc39879e48b3324a5b994475a9078760aa62313249030fc` 的完整记录保留。补充控制层故障不得被最终资源零值隐藏的负测后，最终门槛为32项、162断言、指纹 `5f9c42dad01d75dbf0c0cfdac66ab89552a3b3bf4663bc22f1e165190dbc6e70`；数量、指纹不符均失败。负测覆盖任意原文不能冒充STOP、MDIO新增必须审核、DMA/MAC非零失败、旧终结/Camera仍持帧拒绝、倒退时钟拒绝、重复光学ROI拒绝、软件提交年龄不能通过物理门。

`Evidence/offline_*/` 原样归档各轮原始JSON/文本和源SHA，`ARCHIVE_INDEX.json` 记录原位置、字节数及SHA。合成 JPEG/AVI/PCAP 不复制进交付证据区，仍保留在原始离线运行目录；原始清单中的这些哈希也原样保留，明确属于离线夹具，不是历史硬件证据。晚出的更完整软件回归不会删除早期失败或将其改写为PASS。
