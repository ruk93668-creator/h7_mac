# H6 三通道实板启动失败记录

**NEEDS_FIX。** 本轮批准的是三路实际并行 10 分钟。联合启动在 SD 录像步骤失败，三路并行时段未形成。

- 验收固件沿用 H4 已逐字节核验的 CM7 软件候选 5768c9f9afaf248cdcf4e1d155dce11c69a71b2c。10 分钟修订方案的独立审核通过、USB 线和 SD 卡及新文件名由操作者确认。
- 监督器在 Camera 和 USB 启动后，进入 SD 的首次块读。LBA 0 读出错，STA=0x02、HAL error=0x06，读操作耗时 1 ms，FatFS 尚未调用。AVI 文件验收为 NOT_RUN。具体物理触发原因保持 NOT_VERIFIED。
- PC 从 VID 1209、PID 0001 的 Roxy Camera 收到 1,658 帧 MJPEG，320×240，所有保存帧可解码。UVC 收流在 66.327 秒时记录 DirectShow I/O error。该样本只证明真实 UVC 输出，尚不足以完成联合验收。
- Ethernet MJPEG 状态为 NOT_RUN。以太网 3 的原始捕获先于启动，正常关闭，捕获 0 包，PCAPNG 原件随本轮报告归档。
- 停止尚未验证完成。最后收到的板端控制快照为 cmd=2、active=0x03、uncertain=0x04。早先的 cleanup=0 无法独立证实停止请求已送达，首故障仍为 -8。
- [SDMMC 定位与解释](H6_Run_20261129_170236_267457/H6_SDMMC_Fault_Analysis.md) · [原始 PCAPNG](H6_Run_20261129_170236_267457/H6_original_00001_20261129170236.pcapng) · [UVC 原件校验](H6_Run_20261129_170236_267457/H6_UVC_Original_SHA256.json)

Keil 证据采用操作者提供的命令输出。UVC 原始视频留存在本机运行目录，公开或共享的归档包含它的 SHA-256、采集与解码日志。H5、H7 为 NOT_RUN。
