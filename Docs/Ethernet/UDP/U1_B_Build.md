# U1-B 正式构建和链接核对

从 U1-A 96698abaa1810b02b11af50ea0d83d0ac00b690f 克隆私有构建树。候选构建树仅叠加三个 Network 生产源码文件，并对全部选定输入作 SHA-256 核对。Keil UV4 使用原 h7_mac.uvprojx、原 Scatter 和 ARMCC V5.06 update 7 build 960 全量重建。JPEG 和 Raw 通过隔离工程的 APP_VIDEO_MJPEG_MODE 选择，分别从 AXF 的 s_default_config 确认为 320×240 和 160×120。CM4 采用原目标和配置。 [构建证据及 SHA-256](U1_B_Build.json)

## 正式构建

| 版本 | 配置 | 错误 | 警告 | Code B | RO B | RW B | ZI B |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| U1-A | CM7 JPEG | 0 | 0 | 211554 | 6134 | 1620 | 232048 |
| U1-A | CM7 Raw | 0 | 0 | 211554 | 6134 | 1620 | 232048 |
| U1-A | CM4 | 0 | 0 | 41578 | 20474 | 1040 | 3712 |
| U1-B | CM7 JPEG | 0 | 0 | 212030 | 6194 | 1624 | 232044 |
| U1-B | CM7 Raw | 0 | 0 | 212030 | 6194 | 1624 | 232044 |
| U1-B | CM4 | 0 | 0 | 41578 | 20474 | 1040 | 3712 |
| 增量 | CM7 JPEG | 0 | 0 | +476 | +60 | +4 | -4 |
| 增量 | CM7 Raw | 0 | 0 | +476 | +60 | +4 | -4 |
| 增量 | CM4 | 0 | 0 | +0 | +0 | +0 | +0 |

CM4 两次构建的 AXF 可加载段地址、长度和数据 SHA-256 一致。原构建工作树及 RTE 配置在隔离目录之外保持原样。板端验证为 NOT_RUN。

## 静态 RAM 与链接段

| 项目 | 基址 | U1-A B | U1-B B | 增量 B |
| --- | --- | ---: | ---: | ---: |
| DTCM 通用区 | 0x20000000 | 83320 | 83320 | +0 |
| DTCM MDIO 备份 | 0x2001ffc0 | 44 | 44 | +0 |
| AXI SDMMC DMA | 0x24000000 | 32768 | 32768 | +0 |
| AXI Ethernet CPU | 0x24010000 | 43232 | 43232 | +0 |
| AXI Network JPEG | 0x24020000 | 61440 | 61440 | +0 |
| AXI Ethernet DMA | 0x24078000 | 12544 | 12544 | +0 |
| 共享 RAM | 0x38000000 | 320 | 320 | +0 |
| NetworkFrames 状态 s_frames | 0x2000a438 | 96 | 88 | -8 |
| NetworkService 状态 s_network | 0x200093c0 | 240 | 240 | +0 |
| NetworkTask 静态栈 | 0x20005cd8 | 8192 | 8192 | +0 |
| Queue Pool 消息存储 | 0x20008320 | 2496 | 2496 | +0 |
| Queue Pool 管理存储 | 0x20007da0 | 1408 | 1408 | +0 |

静态缓冲证据来自两种候选 CM7 的完整 MAP。RW_NETWORK_JPEG 执行区基址 0x24020000，唯一的 .network_jpeg 输入贡献是 network_frames.o 内 s_jpeg，占满原 61440 B。应用帧视图共享这一份私有数据，NetworkTask 静态栈仍为 8192 B，Queue Pool 不扩容。

## 链接器栈

| CM7 路径 | U1-A 直接帧 / 分析深度 B | U1-B 直接帧 / 分析深度 B |
| --- | ---: | ---: |
| NetworkFrames_Poll | 120 / 336 | 120 / 336 |
| NetworkFrames_AcquireView | — | 32 / 40 |
| NetworkFrames_ReleaseView | — | 32 / 40 |
| AppV3_NetworkAdvance | 16 / 1272 + 未知 | 16 / 1280 + 未知 |
| AppV3_NetworkRun | 8 / 320 | 8 / 320 |
| NetworkService_HttpPoll | — | 8 / 1264 + 未知 |

横线表示目标镜像没有独立的该符号栈记录。静态最大深度保留链接器的未知调用提示。动态栈高水位和板上运行寿命未测量。
