# U1-C 正式构建和链接核对

候选基于 8d77d085be431e57960adc29d93cedc8f689156e 的独立快照，叠加六个生产源码、Keil 工程和 E4 源文件列表。Keil UV4 使用 ARMCC V5.06 update 7 build 960 全量重编三个正式目标。JPEG 与 Raw 在隔离工程中分别选择 APP_VIDEO_MJPEG_MODE=1 和 0，AXF 的 s_default_config 确认分辨率为 320×240 与 160×120。原工作目录未接收工具生成文件。

比较基线采用 U1-B 的正式构建产物。已按冻结报告复核对应 AXF、MAP、调用图、日志及 U1-B 正式构建输入 SHA-256，再逐项与基线 Git 对象和当前候选构建输入核对。 [U1-B 冻结构建证据](U1_B_Build.json)

## 正式构建

| 版本 | 配置 | 错误 | 警告 | Code B | RO B | RW B | ZI B |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| U1-B | CM7 JPEG | 0 | 0 | 212030 | 6194 | 1624 | 232044 |
| U1-B | CM7 Raw | 0 | 0 | 212030 | 6194 | 1624 | 232044 |
| U1-B | CM4 | 0 | 0 | 41578 | 20474 | 1040 | 3712 |
| U1-C | CM7 JPEG | 0 | 0 | 214918 | 6218 | 1640 | 233636 |
| U1-C | CM7 Raw | 0 | 0 | 214918 | 6218 | 1640 | 233636 |
| U1-C | CM4 | 0 | 0 | 41578 | 20474 | 1040 | 3712 |
| 增量 | CM7 JPEG | 0 | 0 | +2888 | +24 | +16 | +1592 |
| 增量 | CM7 Raw | 0 | 0 | +2888 | +24 | +16 | +1592 |
| 增量 | CM4 | 0 | 0 | +0 | +0 | +0 | +0 |

CM4 的 PT_LOAD 段地址、内存长度、文件长度和对应数据字节与 U1-B 基线一致。

| CM4 可加载段地址 | 内存 B | 文件 B | 段数据 SHA-256 |
| --- | ---: | ---: | --- |
| 0x08100000 | 66804 | 62100 | dfd729f3fc882bf6ad7b738c34eb0c35298420f496c2cc91f1f70b49207c0ba9 |

## 静态 RAM 与链接段

| 项目 | 基址 | U1-B B | U1-C B | 增量 B |
| --- | --- | ---: | ---: | ---: |
| DTCM 通用区 | 0x20000000 | 83320 | 84928 | +1608 |
| DTCM MDIO 备份 | 0x2001ffc0 | 44 | 44 | +0 |
| AXI SDMMC DMA | 0x24000000 | 32768 | 32768 | +0 |
| AXI Ethernet CPU | 0x24010000 | 43232 | 43232 | +0 |
| AXI Network JPEG | 0x24020000 | 61440 | 61440 | +0 |
| AXI Ethernet DMA | 0x24078000 | 12544 | 12544 | +0 |
| 共享 RAM | 0x38000000 | 320 | 320 | +0 |
| NetworkFrames 状态 s_frames | 0x2000a480 | 88 | 88 | +0 |
| NetworkService 状态 s_network | 0x200093c0 | 240 | 252 | +12 |
| NetworkTask 静态栈 | 0x20005ce8 | 8192 | 8192 | +0 |
| Queue Pool 消息存储 | 0x20008330 | 2496 | 2496 | +0 |
| Queue Pool 管理存储 | 0x20007db0 | 1408 | 1408 | +0 |
| UDP Video 数据报暂存 | 0x200133dc | 0 | 1392 | +1392 |

两种候选 CM7 的完整 MAP 均显示 .network_jpeg 在 0x24020000 仅含来自 network_frames.o 的原有 61440 B 输入区。新的 s_datagram 静态暂存区容量为 1392 B。现有 8192 B NetworkTask 静态栈和 Queue Pool 容量均保持原值。

NetworkServiceConfig_t 的 16 B 大小、4 B 对齐、字段偏移及 32 B Mailbox 命令的 ARMCC 编译期断言均通过。正式配置的 MEMP_NUM_UDP_PCB 为 2，MEM_SIZE 为 12288 B，PBUF_POOL_SIZE 为 24，lwipopts.h 与 U1-B 的源文件哈希一致。运行统计及队列峰值以对应 Cortex-M 仿真结果为准。 [验证报告](U1_C_Validation.md)

## 链接器栈

| CM7 路径 | U1-B 直接帧 / 分析深度 B | U1-C 直接帧 / 分析深度 B |
| --- | ---: | ---: |
| AppV3_NetworkAdvance | 16 / 1280 + 未知 | 16 / 1280 + 未知 |
| AppV3_NetworkRun | 8 / 320 | 8 / 320 |
| NetworkService_VideoSync | — | 16 / 488 |
| NetworkService_VideoPause | — | 8 / 40 |
| eth_udp_video_poll | — | 24 / 304 |
| eth_udp_tx_send | — | 16 / 280 |
| eth_udp_tx_peer_ready | — | 16 / 288 |
| NetworkFrames_Poll | 120 / 336 | 120 / 336 |

横线表示目标镜像没有独立的该符号栈记录。静态深度保留链接器的未知调用提示。实板 UDP 抓包、实际吞吐量、持续运行及 NetworkTask 动态高水位为 NOT_RUN。

## 候选输入和产物 SHA-256

| 输入 | SHA-256 |
| --- | --- |
| CM7/ApplicationV3/Services/Network/network_service.c | 0d300dfe965d2fb36a4a8505dc4e461017c70df4cc97b16a7bf096d5351103df |
| CM7/ApplicationV3/Services/Network/network_service.h | a4f34e0a09a78091b3037670125be2704eb47691f788a21448a4f76b6dafc62a |
| CM7/Service/Ethernet/eth_udp_video.c | b53f740d5a049acb744f199a9e975afc75b760d6ad234263978db3d974794dbb |
| CM7/Service/Ethernet/eth_udp_video.h | f7bdc2860637c452fe97bbba1d80db239a74070288c5f77d965d3438ecc5d38a |
| MDK-ARM/h7_mac.uvprojx | 7d1294c69414c665348da9f4516fb0e79d4cc96dae4fcc0d3500ede2fc1c4305 |
| Platform/Ethernet/eth_udp_tx.c | f113e53994e78afd4edaa1536dc5d325eddbd0f93d0250e15404fdef2f4dcbf4 |
| Platform/Ethernet/eth_udp_tx.h | fee2075ff24f9cf414001a2d36e749f08c5e1de3c576e2875d84bb4439b87988 |
| Tests/Ethernet/e4_sources.py | 5e8f8d890a9308c91f42e1bde1ebe5ce91b3dbc6272c4a39747423d589099c13 |

| 产物 | SHA-256 |
| --- | --- |
| CM7 JPEG build.log | cd8f5d518bd1d3b791830af23b5de59f29799216eb73471db94b2e7db01db25c |
| CM7 JPEG h7_mac_CM7.axf | b56bbe3be1cfcec05b004ff85a6eaf3483d29014064694e0c9350f490590b5b9 |
| CM7 JPEG h7_mac_CM7.map | 1a6c5f4174a31a3d4346e7f338736e5368186802d0be8560835d4094784a8b67 |
| CM7 Raw build.log | f197660e42f5d4f50c8e7ef6cdc96bff90ee3e92e486ad51a43e17f5d4c01749 |
| CM7 Raw h7_mac_CM7.axf | 864765084be51f2c09bf55c3899be5cca37a77e7b71a2e7a78689809acb3cbd3 |
| CM7 Raw h7_mac_CM7.map | 1a6c5f4174a31a3d4346e7f338736e5368186802d0be8560835d4094784a8b67 |
| CM4 build.log | cf6e922b845762db06819cb31f9c3cc3840dee9a25ac4437f90c84972f0f3ab1 |
| CM4 h7_mac_CM4.axf | 2f684ea8c4bb186be4ed23c9d84a2465b823c70ea6819f1223d5ec543bcd3830 |
| CM4 h7_mac_CM4.map | 620a35380bcbe7f54cf3e2d7b30a6454e4b787002ff7a8e9e38159a9232fe6c1 |
