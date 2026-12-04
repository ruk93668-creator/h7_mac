# 软件回归与构建记录

## 本轮实际运行

| 检查 | 结果 |
|---|---|
| 控制器旧 201–222，O0/O2 | 44/44 PASS，5484 次 C 断言 |
| 新 223–237，O0/O2 | 30/30 PASS，2758 次 C 断言 |
| 最终控制器总计 | 74/74 PASS，8242 次断言，0 Error / 0 Warning |
| ApplicationV3 生产路径 | 258/258 PASS |
| UDP Performance25 生产路径 | 20/20 PASS，25252 次 C 断言，源哈希稳定 |
| 原验收工程/首帧工具正反向 | 22/22 PASS，32 次检查 |
| 新独立构建辅助工具最终回归 | 25/25 PASS，原10项/13项结果同时保留 |
| BUSY 修复独立 CM7 验收工程 | 完整编译链接 0 Error / 0 Warning，137 个实际编译单元 |
| 实际编译单元及 .d 依赖与最终候选 | 补审 PASS |
| 正式 CM7 JPEG/Raw、CM4、9 个独立 Ethernet 目标 | 本轮 NOT_RUN；输入未改变，不把此前 PASS 冒充本轮重建 |
| 实板、实际调度器、栈水位、25 FPS | NOT_RUN / NOT_PROVEN |

控制器与生产路径测试运行 ARMCC5/Cortex-M 仿真，使用真实 Service Registry、Mailbox、FreeRTOS queue.c/list.c 和 lwIP；设备、时钟及任务调度步进由夹具控制。它们不是实板或真实 FreeRTOS 调度器验证。Performance25 的 100 帧是同一历史 JPEG 在受控时钟下的独立软件事务重放，不能宣称实测视频达到 25 FPS。

首轮 72/72、8040 次断言原样保留；增加 STOP 对已 DISPATCHED 但 Mailbox 背压的专项用例后另开最终目录运行 74 项，没有覆盖第一轮结果。

## 构建辅助工具的一次失败与关闭

初次原生编译日志显示 0 Error / 0 Warning，并成功生成新 AXF/HEX/MAP。随后 Python helper 将 Docs/Evidence 中新归档的 .c 夹具误判为生产源码修改，后置保护检查抛出异常，wrapper exit=1。原始失败、Traceback、命令和日志全部保留；原生 UV4 退出值在异常前未记录，不能补写为 0。

修正保护分类排除 Tests/Docs，继续严查全部实际生产和正式 Keil 输入；新增文档夹具允许及生产/工程修改拒绝的正反向测试，该轮工具回归 13/13 PASS。没有重编译或替换先前产物。先对同一原始产物执行独立 post_audit_01：实际 137 单元及 .d 依赖、当前候选、1630 个真实生产/正式工程输入、MAP 和旧7个保护文件全部核对通过。初次 helper FAIL 与补审 PASS 分开保留。

构建快照包含旧测试版本；之后变更了未参与固件编译的 fixture/runner（新增237）和 helper/其测试（分类修正），并新增只读补审脚本。快照中已有文件的补审逐项列出4项差异，证明它们不在实际编译依赖闭包中。controller.c/.h 和所有实际编译输入与最终候选一致。

新 Target 的自动生成 RTE 位于新快照独立目录。其完整头、SHA、.d/编译命令及与原配置的标记/预处理比较留存。采样发生在构建后，严格标记 POST_BUILD / NOT_SAMPLED_DURING_BUILD；不冒称编译期实时采样。新头与原头的配置标记及预处理指令一致，差异为工程/Target 注释和空白。依赖闭包内该 RTE 头的 .d 引用为0，136个C命令带有新目录搜索路径；搜索路径不等于实际 include，不能据此宣称采样到编译时头内容。用户原始 RTE 未修改。

独立复审随后发现补审脚本对缺失 .d 的完整性检查存在 P2：缺少依赖可能仍通过。修正为每个实际源恰有一份有效 .d，严格检查路径存在、语法、对象归属和唯一性。新增12个正反向场景，最终工具25/25 PASS；同一原产物新 post_audit_02 为 PASS（137源/137份.d/364依赖、零错误）。没有重编译，01及全部原始记录继续保留。

## 资源结果

| 项目 | 原25FPS验收镜像 | BUSY修复镜像 | 增量 |
|---|---:|---:|---:|
| Code | 218282 | 218978 | +696 B |
| RO-data | 6466 | 6498 | +32 B |
| RW-data | 1668 | 1668 | 0 |
| ZI-data | 237008 | 237072 | +64 B |
| s_acceptance | 136 | 168 | +32 B |
| g_udp_acceptance_status | 156 | 188 | +32 B |
| 调试 Command | 24 | 24 | 0 |

固定内存：DTCM 使用 88392/131008 B；SDMMC DMA 0x24000000/32768 B，lwIP CPU 0x24010000/43232 B，JPEG 0x24020000/61440 B，Ethernet DMA 0x24078000/12544 B。区域基址和上限保持不变。没有扩大 TCP 环、缓冲区或修改 MPU/DCache。

验收 Control 栈保持 3072 B，其他任务栈/TCB 配置保持不变；ControlTask_Create 唯一符号来自 acceptance_control_tasks.o。ReadCommand 局部栈仍40 B，新增 AdmitForeground/DispatchForeground 各32 B；ReadCommand 链深200→264 B，Poll/ControlStep 已列示最大链仍440/464 B。调用图含循环及间接回调边界，这不是完整任务栈上界；硬件水位 NOT_RUN。

## 产物位置和身份

独立工程：`D:/32/STM32H7/h7_mac_wk/output/udp_busy_fix_build_20261204_01/source/MDK-ARM/h7_mac_udp_acceptance_busy_fix.uvprojx`。

Target：`UDP_Acceptance_BUSY_FIX_CM7`。产物目录：`D:/32/STM32H7/h7_mac_wk/output/udp_busy_fix_build_20261204_01/artifacts/`。

| 文件 | SHA-256 |
|---|---|
| h7_udp_acceptance_busy_fix_cm7.axf | 310fa6cd0ccf2e1b45dd34e01ddd2ac67c0dbe321af813e0775c799cacce3359 |
| h7_udp_acceptance_busy_fix_cm7.hex | cf9b24930b7c30af2b257c0d171499c7f3302bd1687f588aadb027c2949a3a6e |
| h7_udp_acceptance_busy_fix_cm7.map | 5a74e73a7c9f18b58558845a3f78476701b83107bab5ef71437b19c38d6b40ef |

遵循 AGENTS.md/.gitignore，AXF/HEX/MAP/对象文件不纳入 Git；本地原件保留，Git 提交工具、日志、审计和哈希清单。现有 A3、25FPS 固件和全部失败/抓包历史原样保留，未自动烧录。
