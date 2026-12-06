# M0 选择性集成实施计划

状态：**M0_READY_FOR_REVIEW**。本文件是后续待审批计划；当前没有进入 M1，没有修改生产代码、构建、烧录或合并。

## 1. 本轮结论

完整比较与逐文件清单已经建立，可供独立审核选取范围。不能整体 merge Ethernet 开发线，也不能直接应用 PRODUCTION_DIFF.patch。候选包含共享任务/邮箱/Camera行为及常驻 MPU/Cache/内存改动，必须逐项适配 main。

当前 UDP Video 是自定义完整 JPEG 分片协议（28 B 头、UDP 数据报至多1392 B、Profile 1），不是 RFC2435 RTP/JPEG。旧 RTP 审计/模型保留为历史设计，不转换成产品兼容性声明。最终范围包括 PHY/MAC/DMA/lwIP、静态 IPv4、DHCP、TCP/UDP、HTTP/MJPEG、UDP Video 与有界 25FPS 优化；不开发新的 RTP/JPEG/RTSP 功能。

## 2. 正式运行控制的待决方案

沿用 main 的 ControlTask/Supervisor、Service Registry、Mailbox/终结订阅。NetworkTask 是 lwIP 唯一执行者，其他任务只发布按值配置和命令。不得把验收专用 ControlTask、临时 Watch 命令或外部脚本做成产品入口。

当前 Supervisor 只有 legacy `0x101` DHCP+HTTP，UDP 目标/端口/Profile 的类型化配置尚未由正式 Supervisor 持有、发布和随重启恢复。M1 设计须明确配置来源（用户设置/持久化/编译默认值，待用户决定）、desired/active/pending 生命周期、Camera 依赖及业务结果订阅；不能先从其他任务发 START 绕过监督器，再宣称产品已集成。

HTTP、UDP Video、Echo 三种模式互斥；保留 TCP 5003/5004 的已审核启用矩阵。模式切换必须完整 STOP 后启新实例；非法 RESTART 不停止旧服务。Recovery 使用完整配置快照，用户 STOP 取消自动恢复。Camera 原 Lease、AXI JPEG token、TCP 应用环及 lwIP/DMA 引用分别退休。

默认启动策略待人工确认。候选 APP_NETWORK_BOOT=0 只能抑制自动 START，不能证明 NetworkTask、队列、BOOT、MPU/DCache和保留区无影响。正式 JPEG/Raw 两种配置要明确视频支持边界，不能为了网络在 Raw 构建中强制启 JPEG 或改原业务默认模式。

## 3. 建议提交顺序（均未执行）

| 顺序 | 范围 | 验证与边界 |
|---|---|---|
| M1 审核后：来源与依赖选择 | 按白名单引入 Platform、23 个选用 lwIP C及所需头/许可证、Service；Tests/Docs独立提交 | 每文件对照候选 SHA；保持原 main 文件/用户 RTE，不整分支合并 |
| 公共架构/生命周期适配 | 任务/Registry/BOOT、Mailbox、Queue Pool、CameraConsumer、正式Supervisor配置路径 | 保留旧ID/回执/Token/USBStorage契约；关闭 M0-ARCH-01/02/03；真实生产路径回归 |
| 正式工程与内存 | Target/Group/File配置逐项修改、Scatter/MPU/DCache与IRQ | 保留CM4、Camera/USB/SD/IPC设置；关闭M0-ARCH-04；逐配置编译及MAP证据 |
| 产品内容与实验边界 | HTTP测试文案、FAST_SEND_TEST接口、API命名是否保留 | 用户先决定；涉及常量/API/预处理变化单独说明行为差异，不冒充纯风格 |
| 纯风格/中文注释 | S01–S08、C01–C05中已获批准的纯编辑部分 | 不改函数行为、错误门槛或第三方；C/H有效Token、预处理指令序列和实际Flash装载代码/数据对照 |
| 完整软件候选验证 | 正式CM7 JPEG/Raw/CM4、9独立固件、所有计划回归及任务/内存/资源检查 | 最终完整SHA干净Worktree，0Error/0Warning；每项实际结果，不搬旧PASS |
| 用户代码审查门 | 完整源码、最终生产Diff、架构/风格/注释/回归报告 | 状态 READY_FOR_USER_CODE_REVIEW，立即停止，等待用户本人确认三项全部通过 |
| 后续硬件及合并审核 | MDIO根因、H2收尾归档、H3–H5与正式产品联合实板 | 另行授权；GPT独立审核不能替代用户批准，merge main 必须再次单独授权 |

上述顺序不授权自动进入 M1 或后续阶段。架构/行为提交与纯风格/注释提交必须分开；不得通过拆分提交掩盖两者相互影响。

## 4. 必须保留的事实与门禁

- MDIO 超时 67→133（+66）：NOT_PROVEN，M0 不改 MAC/PHY/MDC/阈值/重试/任务优先级，不清首次故障。
- 25.673127 FPS：100 帧、3.856172200 秒短测，CRC/解码/抓包一致；不是30分钟长稳，也不是并行外设成绩。
- H2 最终 STOP、全部原始证据远端归档待闭合；当前 UDP H3/H4/H5 和正式产品并行实板未完成。具体哈希见风险表。
- main 原有 CM4 HAL后500ms延时、OLED、IPC、USB和Storage必须保留。公共枚举数量/队列/Cache即使不改这些源文件也可能影响它们。
- 旧IPC Status缺头文件FAIL与所有历史失败保留，不能重写预期、降低断言或改旧日志为PASS。

## 5. 纯编辑等价证明方法（计划，NOT_RUN）

从同一明确功能提交分出“编辑前/后”干净树。逐 C/H 排除注释/空白后比较有效记号序列，同时独立比较预处理指令、条件段及头文件解析输入。Include重排、宏/类型/命名/API或字符串常量变化不能被算作简单纯编辑；需单列并重新评估。

以相同ARMCC5、目标宏、优化及链接配置全量构建，提取实际Flash装载范围的代码/常量/初始化数据比较；Debug符号、路径/时间戳变化单列，不以AXF整体哈希不同或相同替代装载段分析。__LINE__、宏展开和编码变化若影响常量必须说明，不假定所有注释修改都二进制相同。有效行为差异不得混入风格提交。

## 6. M0 自检与停止条件

本轮只验证清单覆盖、Git blob哈希、报告路径/逐文件覆盖、Keil静态配置、原工作区/RTE保护及提交范围。结果见 `Evidence/M0/FINAL_VALIDATION.json`；不将这些检查称为生产功能回归。

M0分支提交只含 `Docs/Ethernet/Integration/` 的报告、离线工具和审计数据；生产树保持指定main。提交后核对远端SHA、main及原支线未推进、工作区无遗留修改，然后停止等待独立审核。不创建PR、不执行merge、不操作实板。
