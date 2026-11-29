# H6 SDMMC 首故障分析

状态为 NEEDS_FIX。定位已到 SDMMC 首次块读 LBA 0，实际物理触发原因仍为 NOT_VERIFIED。

## 现场证据

| 观察点 | 原始读数 | 解释 |
| --- | --- | --- |
| 验收控制 | phase=FAULT，first_fault=-8，active=0x03，uncertain=0x04 | Camera 和 USB 的启动终结有效。SD 录像组件失败，监督器尚未获得可确认的退出结论。 |
| 网络服务 | flags=0 | 联合启动尚未完成。 |
| StorageFS | last_result=-8，block_result=-8，fatfs_called=0，fatfs_result=0 | 错误出现在调用 FatFS 前，fatfs_result 的零值是未调用时的初值。 |
| SDMMC 识卡 | stage=6，init_result=0，init HAL error=0 | 初始化并确认卡可进入传输状态。 |
| SDMMC 块 I/O | result=-8，lba=0，write=0，STA=0x02，HAL error=0x06，IRQ count=1，elapsed_ms=1 | LBA 0 只读操作遇到 DCRCFAIL。聚合 HAL 位含 0x02 DATA_CRC_FAIL 和 0x04 CMD_RSP_TIMEOUT。实际保存的调用时间为 1 ms。 |

## 调用链和证据边界

联合 mode 2 的依赖顺序由监督器推进。正向步骤是 Camera、USB、SD RECORD、Network。Storage Service 先挂载，再接收可写 JPEG 帧。StorageFS_Mount 完成识卡后进入 Storage_Inspect，首先执行 SD_Block_Read(0, 1, ..., 2000)。成功后才检查 MBR/FAT，配置块设备，并调用 f_mount。LBA 0 失败时录像文件创建与发布三路就绪都未发生。

SDMMC 为块传输保存原始 STA，并在恢复前将批次错误位与 HAL 的 ErrorCode 合并。Sdmmc_Result 将命令响应超时或数据超时位映射为 SYS_ERR_TIMEOUT，因而报告 -8。同时保留的 1 ms 用时表示该次调用很早结束。错误位不足以重建各位的先后顺序或确定引脚、电气、SD 卡本身、速度切换与并发负载的具体贡献。

UVC 已取得实际媒体。以太网本轮无匹配流量，MJPEG 收流为 NOT_RUN。没有取得三路有效重叠区间或 AVI 文件验收。
