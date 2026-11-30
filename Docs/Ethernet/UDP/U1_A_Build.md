# U1-A 正式 CM7 构建与资源核对

从基线 8ee822f529c086b5e52b91155ae6f55187d877df 和 U1-A 候选源码分别全量重编正式 h7_mac_CM7 目标。使用 Keil UV4、ARMCC V5.06 update 7 build 960 和原工程 Scatter。按现有矩阵脚本生成隔离工程，JPEG 使用 APP_VIDEO_MJPEG_MODE=1，Raw 使用 APP_VIDEO_MJPEG_MODE=0。产物输出至临时目录，仓库工程设置未改。编译前后核对生产输入哈希，并从 AXF 直接取得 JPEG 320×240 和 Raw 160×120 配置。 [构建证据及 SHA-256](U1_A_Build.json)

## 正式构建

| 输入版本 | 配置 | 错误 | 警告 | Code B | RO B | RW B | ZI B |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| R1.1 基线 | JPEG | 0 | 0 | 210630 | 6018 | 1620 | 232016 |
| R1.1 基线 | Raw | 0 | 0 | 210630 | 6018 | 1620 | 232016 |
| U1-A | JPEG | 0 | 0 | 211554 | 6134 | 1620 | 232048 |
| U1-A | Raw | 0 | 0 | 211554 | 6134 | 1620 | 232048 |
| 两种配置的增量 | | | | +924 | +116 | 0 | +32 |

## 静态 RAM 与 Scatter

| 项目 | 基址 | 基线 B | U1-A B | 增量 B |
| --- | --- | ---: | ---: | ---: |
| DTCM 通用区 RW_IRAM1 已用 | 0x20000000 | 83288 | 83320 | +32 |
| NetworkService 状态对象 s_network | 0x200093C0 | 196 | 240 | +44 |
| 正式 NetworkTask 静态栈 | 0x20005CD8 | 8192 | 8192 | 0 |
| Queue Pool 消息存储 s_messages | 0x20008320 | 2496 | 2496 | 0 |
| Queue Pool 管理存储 s_slots | 0x20007DA0 | 1408 | 1408 | 0 |
| RW_ETHERNET_CPU | 0x24010000 | 43232 | 43232 | 0 |
| RW_NETWORK_JPEG | 0x24020000 | 61440 | 61440 | 0 |
| RW_ETHERNET_DMA | 0x24078000 | 12544 | 12544 | 0 |

DTCM 通用区上限为 0x1FFC0，候选已用 0x14578。NetworkService 对象净增 44 B，实际链接后 DTCM 区增 32 B，以各自 MAP 数据为准。Network 专用邮箱每项 32 B，深度四项，沿用现有预分配消息池。所有现有命令队列尺寸选择保留，池总大小无增量，未新增静态任务栈或 Scatter 执行区。

## 链接器静态栈证据

| 路径 | 基线直接帧 / 分析深度 B | U1-A 直接帧 / 分析深度 B |
| --- | ---: | ---: |
| AppV3Mailbox_Request（通用） | 64 / 296 | 32 / 344 |
| NetworkService_Request（旧 API） | 24 / 320 | 24 / 368 |
| NetworkService_Readable | 48 / 488 | 128 / 568 |
| AppV3_NetworkRun | 8 / 320 | 8 / 320 |
| AppV3_NetworkAdvance | 16 / 1272 + 未知 | 16 / 1272 + 未知 |
| NetworkService_RequestConfig | | 40 / 384 |

正式产品目前没有静态引用类型化入口。链接器从两种正式镜像移除该 64 B 未引用节，主机用例引用该入口。表中类型化入口深度来自对同一 JPEG 目标对象进行诊断重链接，只额外保留该符号。这份诊断镜像不计入正式产物尺寸。

调用深度是 ARM 链接器可静态追踪的数据。AppV3_NetworkAdvance 保留间接或未知调用提示，未测量板端高水位。CM4、板端硬件及 RTP 传输相关的 ARP、RNG 验证为 NOT_RUN。
