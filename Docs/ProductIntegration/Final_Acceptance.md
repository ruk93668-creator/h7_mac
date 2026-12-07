# 第三阶段集成与验收状态

本轮完成 Camera、USB、SD、Ethernet、System 的软件接线，以及 Config Manager 的 RAM 接入和双槽离线验证。正式编译与原始软件记录见 `Integration_Test_Report.md`。QFLASH1 物理后端仍待准入，整机尚未达到 `READY_FOR_REVIEW`。

| 验收项 | 结果 |
| --- | --- |
| CM4 至 CM7 的命令、回应、会话重连与状态快照 | 通过 ARMCC 运行的双镜像软件夹具 |
| Camera、USB、SD、Ethernet、System 模块 | 通过各自软件测试，当前支持范围见对应模块报告 |
| 配置选择、CRC、双槽提交和逐字节中断恢复 | 离线模型通过，实板 NOT_RUN |
| CM7 JPEG、Raw 与 CM4 正式完整构建 | 0 错误、0 警告，严格证据封存通过 |
| CM4 原 1 KiB 栈下的可解析调用链 | 已回到 852 B。运行水位和中断叠加 NOT_RUN |
| QFLASH1 实际载入、保存和重启恢复 OLED 设置 | BLOCKED，待确定物理分区和擦除契约 |
| 实际 CM4 单核重启及 HSEM 唤醒 | NOT_RUN，协议会话重连已在软件夹具验证 |
| 原 OLED 控件和五个业务页面的现场操作 | NOT_RUN |
| Camera+USB、Camera+SD、Camera+Ethernet、USB+SD、USB+Ethernet、SD+Ethernet、四业务同时运行 | NOT_RUN |
| 真实 CPU/堆统计或系统队列全量视图 | 当前数据源和协议未提供，已知字段使用实际值，未知项保留 N/A |

Camera 参数只接受当前固件已登记的 JPEG 或 Raw 模式。首次显式启动 Ethernet 采用现有静态 HTTP 配置。UDP 需要有效的目标 IPv4、端口和既有视频配置。录像由用户单独确认，现有 AVI 实现只接受当前 JPEG 模式，不因恢复偏好自动开始录像。

## QFLASH1 产品分区待决

建议审查以下相邻的独立 4 KiB 物理扇区。源码审计没有发现这些地址的产品使用记录，板上内容、用途和独占授权仍需确认。

| 主阵列区间 | 用途 |
| --- | --- |
| `[0x000000,0x00FFC000)` | 当前没有来自本任务的分配 |
| `[0x00FFC000,0x00FFD000)` | 产品配置 A 候选 |
| `[0x00FFD000,0x00FFE000)` | 产品配置 B 候选 |
| `[0x00FFE000,0x01000000)` | H1/H2 历史区域，继续保护 |

选择物理窗口后，还需明确旧扇区的完整持久备份位置，或单独审核淘汰一个独占配置副本时的受限 BSP 擦除契约。原公共接口及空写窗口保留。采用 NULL 后端的候选会加载编译默认值，配置更改只在 RAM 生效。System Runtime 提供存储不可用诊断。
