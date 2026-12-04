# 完整构建、内存与输入身份

代码提交：`78278968afafe881f8bda2584c490206ef9a191a`。完整编译共15个目标，全部0 Error / 0 Warning。没有烧录、下载器、调试器读写或硬件测试调用。

| 目标 | 状态 | Error / Warning | Code / RO / RW / ZI（B） |
|---|---|---|---|
| cm7_jpeg | PASS | 0 / 0 | 215318 / 6218 / 1640 / 233636 |
| cm7_raw | PASS | 0 / 0 | 215318 / 6218 / 1640 / 233636 |
| cm4 | PASS | 0 / 0 | 41578 / 20474 / 1040 / 3712 |
| firmware_e35 | PASS | 0 / 0 | 13970 / 782 / 35984 / 18616 |
| firmware_e4 | PASS | 0 / 0 | 27522 / 1110 / 168 / 38532 |
| firmware_e42 | PASS | 0 / 0 | 38710 / 1242 / 224 / 38872 |
| firmware_e5 | PASS | 0 / 0 | 68718 / 1622 / 360 / 68736 |
| firmware_e6 | PASS | 0 / 0 | 71258 / 51454 / 344 / 64528 |
| firmware_e7 | PASS | 0 / 0 | 113606 / 4202 / 532 / 128236 |
| firmware_e7_v1 | PASS | 0 / 0 | 113606 / 4202 / 532 / 128236 |
| firmware_e7_v1_axi | PASS | 0 / 0 | 113650 / 4202 / 532 / 128236 |
| firmware_e7_v1_qvga | PASS | 0 / 0 | 113654 / 4202 / 532 / 128236 |
| production_network | PASS | 0 / 0 | 215338 / 6218 / 1640 / 233636 |
| hardware_acceptance | PASS | 0 / 0 | 215922 / 6350 / 1676 / 233688 |
| udp_acceptance_25fps | PASS | 0 / 0 | 218282 / 6466 / 1668 / 237008 |

原始日志逐项保存在Evidence/Build/TargetLogs；完整产物路径、大小、SHA见Evidence/Build/CompletedResume/completed_targets_manifest.json。正式三目标与独立目标分别构建，不用独立验收工程替代正式构建。

## 中断与追加构建

2026-12-03的原构建完成UDP验收、正式CM7 JPEG/Raw、CM4、e35和e4；中断时e42未完成。原矩阵部分结果、原日志和临时树保留。恢复核验发现原临时树的派生验收XML及RTE字节不再等于起始输入；RTE差异为生成注释和行结束，不把字节不一致标记为PASS，也不改写原临时树。

2026-12-04的新retry_02从冻结提交还原新副本，2170/2170源与配置哈希一致，只补建剩余七个独立目标及两个网络配置。聚合报告继承五项已经完成的矩阵PASS，追加九项恢复构建PASS；另列独立UDP验收PASS，总计15项。原中断树当前不是source_stable；只有原完成检查点和新恢复输入分别具有自己的稳定性证据。

## UDP候选与旧验收包资源对比

| 项目 | 旧验收包 | 新候选 | 增量 |
|---|---:|---:|---:|
| Code | 217882 | 218282 | +400 B |
| RO | 6466 | 6466 | 0 |
| RW | 1668 | 1668 | 0 |
| ZI | 237008 | 237008 | 0 |
| NetworkFrames状态对象 | 88 | 92 | +4 B |
| NetworkAdvance局部栈帧 | 16 | 56 | +40 B |
| CameraAdvanceSlot局部栈帧 | 24 | 32 | +8 B |

状态对象增加由原有节对齐空间吸收，故总静态RAM无增长；并非没有新增状态。AXF文件含调试信息，不能用其文件大小衡量Flash增量。Network静态栈8192 B、Camera6144 B和其他任务/TCB分配不变，没有新增活动任务、队列、初始化记录或PCB。链接器Network最深链1280→1320 B仍带Unknown Stack Size，不能代替实际栈上界或硬件水位。

| 固定区 | 地址 | 已用 / 最大 | 剩余 |
|---|---|---:|---:|
| DTCM | 0x20000000 | 88328 / 131008 | 42680 B |
| MDIO首故障 | 0x2001FFC0 | 44 / 64 | 20 B |
| SDMMC DMA | 0x24000000 | 32768 / 32768 | 0 |
| lwIP CPU | 0x24010000 | 43232 / 65536 | 22304 B |
| JPEG私有副本 | 0x24020000 | 61440 / 61440 | 0 |
| Ethernet DMA | 0x24078000 | 12544 / 32768 | 20224 B |

15份MAP均未发现执行区超容量；独立UDP目标的单一JPEG对象、唯一ControlTask_Create和固定区检查通过。MPU/DCache与DMA生产配置没有修改；新固件的硬件读回为NOT_RUN。精确MAP行摘录及原MAP SHA见Evidence/Provenance/MAP_EXCERPT.json，完整生成产物保留本地，不作为源码提交。

## 新候选产物

- AXF: `D:\32\STM32H7\h7_mac_wk\output\udp_25fps_build_20261203_02\artifacts\h7_udp_acceptance_cm7.axf`
  SHA256 `af9d63219814961cd19ee1bdfe431b63c10312f74d4e80e2a07784500b1b8d19`
- HEX: `D:\32\STM32H7\h7_mac_wk\output\udp_25fps_build_20261203_02\artifacts\h7_udp_acceptance_cm7.hex`
  SHA256 `ec254a6cc9ec51ceca850c1a99f7afd8555333ae234c953e03751c570047c094`
- MAP: `D:\32\STM32H7\h7_mac_wk\output\udp_25fps_build_20261203_02\artifacts\h7_udp_acceptance_cm7.map`
  SHA256 `e9bb4360e43881c2f710de8bdc33f10898f2f997aeccaef9d93f609cb85ddc94`

这些是审核候选产物，不是已经获准烧录或通过硬件验收的固件。原087feb7a…AXF、753bc133…HEX、1c4720dc…MAP完整保留。全部生成产物仅留在output，本次Git提交保存代码、测试、技术报告和原始日志/哈希，不提交对象、运行库或凭据。
