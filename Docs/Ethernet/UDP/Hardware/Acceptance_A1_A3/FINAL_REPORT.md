# A1–A3 最终交付

## 结论

SOFTWARE_REVIEW_READY。

A1 设计整改、A2 验收控制器实施和 A3 软件验证已连续完成。独立验收工程完整重编 137 个编译单元，ARMCC5 为 0 Error / 0 Warning。O0/O2 各 22 项、2746 次 C 断言通过；工具 22 项、32 次检查通过。硬件全部 NOT_RUN，完成后停止等待独立审核，不启动 H0。

| 身份 | 冻结值 |
| --- | --- |
| 分支 | codex/ethernet-udp-video-acceptance-a0-a3 |
| 直接父提交 | 67307d1729fdc1643179705f6d746cad047d63bf |
| U1-C 原分支 | afc08145ae878d9388d451032448bae3b1a1fe2a |
| main | 851c1115fe097f7fd2e0bdcaa5f7b3f8c03feb71 |
| 候选完整 SHA | 由包含本报告的 Git 提交确定；推送后在交付消息报告并核对远端 |

## 实施与隔离

- 原生产 C/H、原 Keil 工程、Scatter、MPU、DMA、Camera、NetworkService、USB、Storage、CM4 均未修改。
- 新增独立 MDK-ARM/h7_mac_udp_acceptance.uvprojx，Target 为 U1C_UDP_Acceptance_CM7。产品工程不引用测试入口。
- 原 service_tasks.c 单独编译一次，仅其 FileOption 具有 ControlTask_Create 改名宏。测试入口独立编译，没有包含生产 C 文件。
- 沿用 AppV3_CreateThread、原 CONTROL 身份、原 TCB、任务唯一性及 BOOT 屏障。业务任务仍为 6 个，不新增任务或 FreeRTOS 队列。
- 配置、Mailbox 和真实终结路径沿用生产公开接口。STOP 先 Network 后 Camera，在途身份保留、迟到终结可收尾、首故障不被清理覆盖。
- 原输入 1496 文件逐一 SHA 核验，原工作区用户 RTE_Components.h 前后哈希相同。最终构建 shipping 清单及 63 个 Cortex 回归输入再次交叉核对。

详细变更见 IMPLEMENTATION_REPORT.md；全部测试源、独立工程的完整 Diff 为 Evidence/SOURCE_DIFF.patch。最终新增/修改文件清单及字节身份由 FILE_MANIFEST.json 和 SHA256SUMS 提供。没有删除或移动基线中已跟踪的文件；历史构建和失败记录放在新证据目录。

## 实际资源

| 指标 | 最终测量 |
| --- | ---: |
| Code | 217882 B |
| RO | 6466 B |
| RW | 1668 B |
| ZI | 237008 B |
| 活动任务栈总量 | 35840 B |
| 活动验收 Control 栈 | 0x20013980，3072 B |
| 未使用原 Control 栈 | 0x2000ad60，3072 B |
| 验收私有状态/命令 | 320 B |
| Network JPEG | 0x24020000，61440 B |

MAP 证伪了设计初稿中“旧 Control 栈会剔除”的假设：原创建函数被移除，旧栈及未注册的原 ControlRun 因合并段仍保留。只有一个活动 Control；两栈不重叠，额外静态保留区已计入 RAM。已修正相关源码注释与设计，不修改编译选项来掩盖这项开销。

各链接区域地址与余量、唯一符号、实际编译参数见 BUILD_AUDIT.md 和 Evidence/Build。原产品目标本轮重建为 NOT_RUN，因此相对产品的精确 ROM/RAM 增量为 NOT_VERIFIED；本报告不以历史 MAP 冒充 fresh 比较。

## 固定验收契约

H747 192.168.50.2/24，PC 192.168.50.10，UDP 5600，Profile 1，STATIC，UDP_VIDEO。

H0 保持 Camera READY，拒绝帧请求并通过 RETURN_ACK_CONSUMED 收尾。H1 启动 Camera 后校验首个完整接收 JPEG 的重组、CRC32、320×240 和实际解码；线上严格单帧发送不属于本轮契约。

软件场景使用 1829 B 合成 JPEG，经生产消息/私有复制/UDP 分片路径，PC 重组字节一致，CRC32=aff37471，实际解码通过。真实 OV5640、实际网卡、Flash Verify、PCAP、并行外设、栈高水位和硬件长稳均为 NOT_RUN。

## 证据和历史

- BUILD_AUDIT.md：独立验收工程完整 ARMCC5、配置与符号/区域审计。
- SOFTWARE_VALIDATION.md：逐项用例、仿真边界、首帧正反向测试、失败及整改记录。
- FINAL_SOURCE_ISOLATION.json：生产/原工程冻结检查。
- FINAL_INPUT_CROSSCHECK.json：最终构建与回归 SHA、原工作区 RTE 保护核验。
- COMMENT_CORRECTION.json：最后一次修订只更正一行注释，非注释字节与行数相同。
- REMAINING_RISKS.md：未执行实板、额外保留区及后续审核条件。

保留 Git 原历史与 D 盘已有失败记录。用户另行授权直接删除 C 盘临时目录，未归档的旧临时运行文件已删除；这些文件不列为仍存在的原始证据。最终 D 盘运行原始记录和产物完整归档。

## 复现与审核入口

从本提交检出到独立目录，按 BUILD_AUDIT.md 运行 prepare_acceptance.py 生成全新快照和独立工程；按 SOFTWARE_VALIDATION.md 执行全量软件回归。不要使用产品工程加载测试入口。所有输入/产物以清单 SHA 为准，使用唯一的新输出路径避免覆盖历史证据。

本轮提交并推送上述独立分支，未创建 PR，未修改或合并 main，未烧录或操作实板。候选供用户和 GPT 独立审核，审核通过及获得硬件授权后再安排 H0。
