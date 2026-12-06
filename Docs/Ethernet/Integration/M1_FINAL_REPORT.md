# M1 完整实施交付

**M1_READY_FOR_REVIEW**。等待GPT独立审核及用户亲自检查源码；不是READY_FOR_MERGE，不代表全部旧测试或实板验收通过。

## 冻结版本与范围

- 软件源码/工具冻结：`8ef538de2d31295d8104bf5e6f3d9f2ef0a9aed6`。
- M0：`e7c4e2904418d652e4972f772b556ae71367b6d4`。
- main：`851c1115fe097f7fd2e0bdcaa5f7b3f8c03feb71`。
- 功能来源：`78278968afafe881f8bda2584c490206ef9a191a`；中文注释覆盖来源：`9af62c56e72c528a95b78454b363bbfdf3ad44f0`。
- 当前独立分支：`codex/ethernet-main-integration-m1`。
- Keil正式工程：`D:/32/STM32H7/h7_mac_wk/output/ethernet_main_integration_m1_20261205/MDK-ARM/h7_mac.uvprojx`。

从M0建立独立worktree，按白名单选择性集成；没有合并Ethernet开发分支。软件冻结后交付提交仅增加报告/原始证据。交付提交与远端完整SHA以最终Git核对记录和本次交付回复为准，避免把报告自身的提交SHA循环写入自身。

生产变化248路径：191个冻结第三方文件、55个自写C/H、2个工程/链接文件；相对main新增234、修改14，无删除/重命名。逐文件位置、SHA和职责见M1_PRODUCTION_FILE_LIST.md及INTEGRATION_AUDIT_FINAL.json。官方lwIP不改写风格。完整源码/测试/配置Diff见M1_COMPLETE_DIFF.patch；Docs自身和证据不嵌入该patch以避免自引用，完整Git提交仍包含交付文档。

## 实际实现

Supervisor持有Desired、Pending、Session与已确认Active配置，16B值配置和32BNetwork Mailbox ABI保持。START/RESTART先校验与冻结配置，真实ACK后仍独立QUERY就绪；期限在Drain与Poll中共同检查。STOP撤销运行/恢复意图，保留在途身份并依赖真实资源终结，不清Pending伪造成功。

正式调用为Application/ControlTask→Supervisor→NetworkService Mailbox→唯一NetworkTask→Ethernet/lwIP→HTTP或自定义UDP Video。入口与消费侧均阻止其他任务直接改变网络资源。BOOT只创建静态任务/软件资源，不自动启动MAC/DMA、DHCP、HTTP或UDP视频。验收ControlTask/Mock/JPEG Fixture不进入正式固件。

保留单61440B AXI JPEG缓冲、Camera合法所有者归还、Token/Lease/ACK_CONSUMED、8字节分段复制、DSB、CRC32及TCP/UDP各自退休条件。HTTP与UDP视频互斥；不是RTP，不引入双缓冲、RTP或RTSP。

V1配置支持明确DHCP/Static和HTTP/UDP Video；本机Static固定192.168.50.2/24，UDP对端IPv4/端口/Profile按值配置。Supervisor不公开Echo/fallback视频配置，Raw相机拒绝网络视频，不静默改相机格式。底层旧Echo/TCP/UDP接口和测试继续保留。

## 软件验收事实

| 项目 | 实际结果 |
|---|---|
| 正式CM7 JPEG、CM7 Raw、CM4 | 3/3 PASS，全部0 Error / 0 Warning |
| 独立Ethernet固件 | 9/9 PASS，全部0 Error / 0 Warning |
| 新Supervisor真实生产专项 | 52/52 PASS，1172次断言，真实Mailbox/FreeRTOS Queue |
| 原ApplicationV3生产回归 | 256/258 PASS；旧scenario143双优化实际FAIL保留 |
| 补充13组AppV3/RAW/私有profiles | 292/294 PASS；旧default31双优化实际FAIL保留；其中原样生产RAW16/16 PASS |
| 六Ethernet主机回归、Performance25、UDP/E6工具 | 各项PASS；Performance25为20次/25252断言 |
| MediaLease/Dispatcher/NetworkCamera/StorageFs/UvcReader/OLED/UI/IPC V2 | 各专项PASS，准确数量见回归报告 |
| 五组旧主线专项 | 实际FAIL，与独立干净main原样复现一致，不改写PASS |
| MAP/区域/栈/TCB/输入SHA | PASS；运行期栈水位和实板读回NOT_RUN |
| 限定17文件纯缩进 | Token/PP/宏空白一致，CM7 JPEG实际224580B Flash字节一致 |

scenario143旧权限要求与CONTROL唯一资源入口冲突；default31旧断言要求最后服务为Storage，与新增NetworkTask冲突。原断言保留，替代职责覆盖分别有Mailbox/准入测试与实际Network启动/BOOT/栈/唯一创建证明。五组基线失败为IpcRuntime、IpcStatus、UvcLifecycle、UvcStreaming、SdramRange；完整原日志、匹配用例与失败原因均保留。它们不是本轮新增生产失败，也不是PASS。

所有实际编译输入与冻结树关联见SOURCE_BINDING.json、FINAL_INPUTS.json。原1381个CHECK按序保留，新增3个必要配置前提断言。原N5主机指令guard的增量单列，生产时间窗和断言不改。BoardProfiles只更新测试补丁的一行定位注释，637行增删内容完全相同；测试补丁树不冒充原样生产代码。

## 资源与默认行为

CM7 JPEG/Raw MAP ROM224580B、RAM235404B，较main增加79948B/133148B；CM4 ROM62100B、RAM4752B，增量0。JPEG61440B@0x24020000，DMA12544B@0x24078000，CPU窗口43232/65536B，DTCM85056/131008B。原任务配置不变，新增Network栈8192B和相应静态预算，详M1_MEMORY_AUDIT.md。

默认业务关闭仍有真实静态变化：MPU4/5/6、DCache最终使能、链接保留、NetworkTask/TCB和队列。因此不能说“默认未START就没有系统副作用”；现有SDMMC非缓存区、Camera FIFO和USB PIO路径已离线审计，正式并行实板仍NOT_RUN。

## 证据与保护

249份矩阵/历史原始日志、JSON和配置按原字节归档在M1_Evidence/RawRuns，清单覆盖7821份本地运行产物；另有基线和profiles原始归档。新AXF/HEX/MAP/对象保留本地并记录SHA，不将固件/依赖库提交Git。导出测试源码可由冻结提交+原测试补丁重建，单独有源SHA/隔离证明。

用户原工作区仍是67a4271/codex/ethernet-bringup；12个已有tracked修改、完整status/diff/index快照与M0一致。用户RTE SHA前后均为`270b61dded9e5eeb243f633224ced83b1c81bc11f38abf5bc68e9d03d072ba8d`。未覆盖其内容，也未把它作为候选未提交依赖。main现有Camera/BSP/USB/Storage/CM4/OLED/IPC源码与500ms延时及原注释保留。

## 未关闭的合并与硬件门

MDIO新增66次根因NOT_PROVEN；25.673FPS仅原100帧短测。该轮H2最终STOP、H3/H4/H5、正式MPU/DCache读回和Camera/USB/SD/Ethernet并行仍未完成。原两类合同断言及既有失败须人工审阅。风格/架构/中文注释必须由用户亲自认可，GPT审核不能替代用户。

本轮没有烧录、复位或操作板卡，没有创建PR、修改main或合并分支。完成备份后停止；未经用户单独最终授权，禁止合并main。
