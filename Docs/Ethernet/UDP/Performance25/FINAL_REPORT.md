# UDP Video 25 FPS软件候选交付

**READY_FOR_REVIEW**。软件修改、完整回归、15个完整构建及内部独立复核完成。**未自动烧录，实板25 FPS为NOT_PROVEN。** 等待用户及GPT独立审核，不自动开始后续硬件阶段、创建PR或合并main。

- 分支：`codex/ethernet-udp-video-25fps`
- 审核代码：`78278968afafe881f8bda2584c490206ef9a191a`
- 直接父提交：`12f57ddc0f9cfac440de890ff7a78bde4f2417cf`
- 原验收分支仍冻结在12f57dd；main核对为851c1115fe097f7fd2e0bdcaa5f7b3f8c03feb71，均未修改。
- 最终证据提交与远端SHA以本页所在Git提交和本地PUSH_VERIFICATION.json为准。后续说明/证据提交不改变7827896的生产C/H、测试C/Python和工程输入。

## 实施范围

仅六个生产文件变化：

1. CM7/Service/Ethernet/eth_udp_video.c/.h：两次/5 ms发送预算，保持每轮两次与原失败重试/250 ms借用期限，增加纯查询等待API。
2. CM7/ApplicationV3/Services/Network/network_frames.c/.h：成功归还私有视图后及时登记并提交下一帧请求；继续保留单缓冲pinned、事务身份和完整归还协议；负向OFFER使用10 ms非阻塞冷却。
3. CM7/ApplicationV3/Services/Network/network_service.c：保持原Rx、定时器、停止和命令顺序，仅成功发送后接续下一需求，并按发送期限缩短等待。
4. CM7/ApplicationV3/Services/Camera/camera_service.c：仅Ethernet JPEG的成功OFFER与成功归还ACK同轮有界提交，保留USB/Storage和Raw原行为及消费者轮换。

测试新增NetworkCameraAdvance、Performance25和独立构建快照脚本。旧ApplicationV3场景113改为在真实归还请求排队、物理释放前注入错误ACK，原断言保留并加严；历史失败保留。HTTP/UDP公开控制接口、Mailbox ABI、JPEG解析、协议头及接收器未变。

未修改BSP、MAC/PHY/MDIO、DMA、lwIP内存池、Camera FIFO、8字节复制/DSB/CRC、MPU/DCache、FreeRTOS优先级/栈、USB/Storage/IPC/CM4生产代码及原正式Keil工程。唯一JPEG副本仍在0x24020000、61440 B。冻结验收控制器源码不变。

## 验证结果

| 项目 | 结果 |
|---|---|
| 新性能回归 | O0/O2，20/20，25252次C断言 |
| 新Camera交接回归 | O0/O2，20/20，458次断言 |
| 原独立验收控制器 | 44/44，5476次断言 |
| ApplicationV3 | 258/258 |
| 六组Ethernet及相关Media/USB/Storage/Camera/OLED/IPCV2/PHY回归 | PASS |
| 正式CM7 JPEG、Raw、CM4及九个独立目标、三个网络配置 | 15/15，0 Error / 0 Warning |
| 旧IPC Status | FAIL / BASELINE_FAIL，原缺app_status.h，保留 |
| 新候选实板25 FPS、长稳、栈水位 | NOT_RUN / NOT_PROVEN |

软件性能用例将同一张H2真实9610 B JPEG用于100个独立帧事务，每种优化级别800包、100/100 CRC/字节/解码通过。实际生产C路径在受控时钟下约30.229 FPS，证明等待预算具备25 FPS余量，不证明真实CPU、DMA/中断和PC显示下的实板帧率。

独立UDP候选相对旧验收包Flash增加400 B，总静态RAM无增量；状态对象实际增加4 B由对齐吸收。任务栈分配不变，NetworkAdvance局部栈增加40 B，实际水位与含Unknown路径的完整栈上界待硬件验证。

## 保留与失败证据

旧验收AXF/HEX/MAP、工程快照和H0–H2共205个保护文件SHA一致，原始用户RTE前后SHA均为270b61dded9e5eeb243f633224ced83b1c81bc11f38abf5bc68e9d03d072ba8d；原工作区已跟踪Diff和索引Diff不变。原工作区状态有本轮新建的未跟踪output文件，以及旧验收artifacts下新增且未处理的ExtDll.iex调试元数据；不将整个未跟踪状态谎称完全不变，也不把这些文件混入原分支提交。

保留performance_01/02失败、host_matrix_01环境与场景113失败、基线READY反馈循环EXPECTED_FAIL、两次构建输入保护拦截和中断部分结果。最终候选在原门槛下通过，不提高同一毫秒推进轮数、不删除旧断言、不删除失败。源码2170项与冻结提交一致；验收生成工程和夹具分别有审计及哈希。

冻结控制器的QUERY/BUSY问题未关闭，H5继续BLOCKED。现有H0/H1用户通过结论属于旧固件；H2原始交付仍保留原审核状态。新候选不继承旧固件的硬件PASS。

## 审核入口

- [设计与所有权](DESIGN.md)
- [测试与复现范围](VALIDATION.md)
- [完整构建和内存](BUILD_REGRESSION.md)
- [内部独立复审](REVIEW.md)
- [全部本轮失败与整改](FAILURE_HISTORY.md)
- [剩余风险和门禁](REMAINING_RISKS.md)
- [原始软件证据索引](Evidence/ARCHIVE_INDEX.json)
- [构建证据索引](Evidence/Build/ARCHIVE_INDEX.json)
- [源与保护核验](Evidence/Provenance/ARCHIVE_INDEX.json)

完整生产与测试Diff另列FINAL_DIFF.md和证据补丁。AXF/HEX/MAP本地产物路径与SHA见构建报告；遵守仓库规则不将编译对象、依赖运行库和凭据提交。完成后停止，等待人工审核。
