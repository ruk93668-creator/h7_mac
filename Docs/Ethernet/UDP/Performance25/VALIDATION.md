# 25 FPS候选软件回归

审核代码：`78278968afafe881f8bda2584c490206ef9a191a`，父提交 `12f57ddc0f9cfac440de890ff7a78bde4f2417cf`。测试设备为软件夹具，未操作实板。2026-12-03启动的运行保留原目录名，2026-12-04继续归档与构建核验。

| 项目 | 结果 | 证据 |
|---|---|---|
| 新Performance25 | PASS，O0/O2共20/20，25252次C断言 | Evidence/udp_25fps_software_20261203/performance_04 |
| 新Camera快速交接 | PASS，O0/O2共20/20，458次断言 | camera_advance_02 |
| 原独立验收控制器 | PASS，44/44，5476次断言，0编译警告 | acceptance_02 |
| ApplicationV3生产路径 | PASS，258/258 | host_matrix_02/v3 |
| E4.1/E4.2/E5/E6/E7/E7 QVGA | PASS，六组 | host_matrix_02 |
| MediaLease、FrameDispatcher、StorageFs、UvcReader | PASS | host_matrix_02 |
| CameraI2C O0/O2、OLED、IPCV2、PHY/DMA/MAC | PASS | host_matrix_02 |
| 旧IPC Status | FAIL / BASELINE_FAIL，缺app_status.h | 保留原日志，不标记PASS |
| 冻结基线READY负向对照 | EXPECTED_FAIL，原始结果仍FAIL | baseline_ready_probe_01 |
| 新候选实板25 FPS、长稳、任务栈水位 | NOT_RUN | 本轮禁止烧录及实板操作 |

原始文件名、路径和SHA以 [Evidence/ARCHIVE_INDEX.json](Evidence/ARCHIVE_INDEX.json) 为准。表中目录简称用于定位运行，不作为另一份生成结果。原MediaLease夹具已有的ARMCC #111-D不可达CHECK(false)警告保留；正式固件构建要求另行零错误、零警告。

## 性能预算测试的实际范围

Performance25将H2归档中的**同一张9610 B、320×240真实JPEG重复用于100个独立软件帧事务**。每种优化级别均经过实际CameraService消息、FreeRTOS Queue、NetworkFrames复制/CRC/归还、lwIP和生产UDP分片器，形成800包；原PC接收器离线重组100帧，CRC、逐字节及JPEG解码100/100通过。它没有回放100张各不相同的图像，也不是一次新的实板接收测试。

执行器按真实RuntimeEvent_Post唤醒与生产函数返回的等待期限推进控制时钟，而非固定每1 ms无条件轮询两任务。该软件模型得到约30.229 FPS，达到25 FPS的逻辑预算门槛；硬件DMA、CPU耗时、中断抢占、真实FreeRTOS调度及采集时间均由夹具替代，故 **实板25 FPS仍为NOT_PROVEN**。

其他新增场景直接验证两次/5 ms滑动发送预算、不积攒额度、失败尝试占用预算、一次ERR_MEM重试、61440 B的46片边界、250 ms借用超时、等待查询无副作用、错误所有者、tick回绕、单缓冲pinned保护、队列满、重复申请幂等、负向OFFER的0/9/10 ms边界、冷却期间STOP与资源退休。没有把udp_send返回ERR_OK当作PC收到。

Camera专项使用真实CameraCapture和JPEG FIFO软件实现，覆盖三消费者同轮轮换、未公开OFFER撤回、真实租约身份、失败物理归还、ACK队列背压、USB/Storage和Ethernet Raw原行为。完整STOP、DHCP/ARP、HTTP/Echo等由保留的生产路径回归继续验证。

## 输入与复现

新生产代码、测试C/Python和构建配置均关联到7827896。Evidence/Provenance/CODE_INPUT_ASSOCIATION.json记录：Performance25的58项源码与Git字节一致；验收控制器61项与Git一致，另两项为明确记录SHA的生成MAC/JPEG夹具；完整固件快照2170项源码/配置与Git一致。派生Keil工程另有配置审计与SHA，测试入口仅存在于独立验收目标。

复现命令见Tests/Ethernet/UdpVideo/Performance25/README.md、构建脚本和逐轮commands.json。输出必须使用新目录，不能覆盖已归档FAIL或旧验收包。主机测试需已有ARMCC5、Unicorn/pyelftools/Pillow；MSVC回归需VsDevCmd环境。所有依赖安装目录留在本机，不提交运行库。
