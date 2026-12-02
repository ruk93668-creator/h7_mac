# U1-C H0 验收缺口报告

当前 H0 为 BLOCKED。用户已要求先交付现有缺口报告并暂停，后续准备与 H1–H5 均待继续指令。

## 验收基线

| 项目 | 核对结果 |
| --- | --- |
| 源码分支 | codex/ethernet-udp-video-u1-c |
| 冻结候选与远端 SHA | 4e12bbb7e3e415fb841ffef541a856192ac0ad25 |
| main 只读核对 SHA | 851c1115fe097f7fd2e0bdcaa5f7b3f8c03feb71 |
| 正式 JPEG AXF/MAP | 实际存在，SHA-256 与 U1-C 冻结构建记录一致 |
| CM7 HEX | 缺失，CreateHexFile=0 |
| PC 网卡 | 以太网 3，USB2.0 Ethernet Adapter，ifIndex 8 |
| PC IPv4 | 192.168.137.1/24 |
| PC 网卡连接 | Disconnected |
| 实物版本、板卡 IP、PHY Link | NOT_VERIFIED |
| UDP 服务会话 | BLOCKED |
| 下载校验、单帧收发及后续阶段 | NOT_RUN |

## 阻塞及证据

1. H0-01。正式监督器在 CM7/ApplicationV3/Tasks/service_tasks.c 第 443 行固定调用 NetworkService_Request(id, operation, 0x101U)，选择 DHCP HTTP。正式 MAP 第 6438 行显示 Removing network_service.o(i.NetworkService_RequestConfig), (64 bytes)。当前 AXF 缺少类型化 UDP 配置入口，也没有 g_n5_command 或 g_n5_acceptance 符号。该文件第 110 行默认 APP_NETWORK_BOOT=0。尚无合法任务上下文中的 UDP 验收启动入口。
2. H0-02。MDK-ARM/h7_mac.uvprojx 第 3293 行 CM7 的 CreateHexFile 为 0。已检查的 JPEG 产物目录中不存在 h7_mac_CM7.hex。AXF/MAP 哈希一致只证明既有构建身份，UDP 验收包仍待准备。
3. H0-03。MDK-ARM/h7_mac.uvprojx 第 3380 行 CM7 Flash4 为 program_cm4.ini。MDK-ARM/program_cm4.ini 第 1 行加载绝对路径 D:/32/STM32H7/h7_mac/MDK-ARM/h7_mac_CM4/h7_mac_CM4.hex。该引用指向另一工作目录，需在后续独立验收工程中审核下载目标和全部钩子。
4. H0-04。本轮软件快照中的以太网 3 连接状态为 Disconnected，IPv4 为 192.168.137.1/24。WLAN 共享服务、板卡供电、物理版本、板端租约和 PHY Link 尚待核验。

## 固件哈希

| 产物 | SHA-256 |
| --- | --- |
| jpeg/build.log | cd8f5d518bd1d3b791830af23b5de59f29799216eb73471db94b2e7db01db25c |
| jpeg/h7_mac_CM7.axf | b56bbe3be1cfcec05b004ff85a6eaf3483d29014064694e0c9350f490590b5b9 |
| jpeg/h7_mac_CM7.map | 1a6c5f4174a31a3d4346e7f338736e5368186802d0be8560835d4094784a8b67 |
| cm4/build.log | cf6e922b845762db06819cb31f9c3cc3840dee9a25ac4437f90c84972f0f3ab1 |
| cm4/h7_mac_CM4.axf | 2f684ea8c4bb186be4ed23c9d84a2465b823c70ea6819f1223d5ec543bcd3830 |
| cm4/h7_mac_CM4.map | 620a35380bcbe7f54cf3e2d7b30a6454e4b787002ff7a8e9e38159a9232fe6c1 |


完整绝对路径、文件大小、源码及工程哈希、网卡原始快照见 [原始核对记录](H0_GAP_REPORT.json)。正式固件沿用已有产物。

## 继续前的最小工作

另行批准独立 UDP 验收工程与控制器，在 ControlTask 中通过现有类型化 Mailbox API 配置 UDP_VIDEO，并保留帧所有权及 STOP 屏障。该验收包需要 AXF、HEX、MAP、配置及 SHA-256 Manifest，同时明确 CM4 基线和受控下载步骤。H0 完成后，按用户指定的 H1 单帧、H2 百帧、H3 显示、H4 至少 30 分钟、H5 异常恢复顺序推进。

本轮只增加审计文档。生产源码、固件、下载配置与原工作区均保持核对时状态。RTE_Components.h 的 SHA-256 为 270b61dded9e5eeb243f633224ced83b1c81bc11f38abf5bc68e9d03d072ba8d。实板验收尚未开始。
