# A1–A3 文件与工程隔离边界

## 允许的实际范围

生产 C/H、原 MDK-ARM/h7_mac.uvprojx、原 Scatter、RTE、lwIP、Camera、MAC/DMA、FreeRTOS 配置均属于冻结输入。测试新增文件集中在 Tests/Ethernet/UdpVideo/Acceptance，独立 Keil 项目为 MDK-ARM/h7_mac_udp_acceptance.uvprojx。报告和批准归档的构建证据放在本目录。

| 测试文件 | 职责 |
| --- | --- |
| acceptance_control_tasks.c | 独立 Control 入口、BOOT、事件等待和原任务创建调用 |
| udp_acceptance_controller.c、.h | 固定配置、调试值输入、公开命令、结果订阅、状态机、超时和收尾 |
| prepare_acceptance.py | 固定生产输入的快照、独立工程派生、构建及 Manifest |
| audit_project.py | Target/Group/File 配置、生产输入和文件级宏审计 |
| audit_design.py | 基线与生产文件完整性检查，替代旧包含 C 文件提案 |
| acceptance_controller_fixture.c | 使用原测试夹具的真实 Mailbox/Registry 软件注入 |
| run_tests.py | ARMCC/Cortex-M O0/O2 回归驱动 |
| test_tools.py | 工程工具正反向检查 |
| acceptance_peer.py | 首个完整 JPEG 的 CRC、尺寸与解码验证 |

实际文件与最终归档以 Git Diff 和 SHA256 清单为准。Git 中原有历史测试和报告不删除。用户另行授权直接清理 C 盘 Temp，尚未归档的旧临时运行文件随之删除；不将这些文件声称为仍可访问的原始证据。本轮 D 盘最终运行及保留下来的失败日志单独归档。

## 独立构建

生成器在唯一运行目录下保存 source、artifacts、logs 和 manifest。source 从固定生产基线建立，只叠加本轮已列明测试文件。原主工作区的生产源码、原正式工程及其产品固件目录不接收本次验收改写；隔离源码与运行结果位于 D 盘单独命名的 output 子目录。

独立 uvprojx 使用与产品一致的 CPU、编译器、JPEG 模式、include、HAL、Scatter、内存和服务资源。仅为验收入口设置文件级创建函数宏，新增两个测试编译单元。Target、Group、File 层的有效配置须在构建前核对。实际构建命令再次核对宏只落在一个文件上。

最终归档只包含审核所需 AXF、MAP、构建日志、命令、输入及输出 Manifest、符号和资源审计，按用户要求作为本次软件交付的构建证据。完整源树、目标 .o/.crf、中间依赖和本机 Python 运行库不进入 Git。

## 原向依赖约束

产品工程必须完全保留基线字节和路径，产品 Source Groups/include 中不存在验收文件。只有独立验收工程引用产品模块。验收代码使用生产公共 API，不持有内部 PCB、DMA 或 Frame Lease。

Control 使用原 CONTROL 身份，原 TCB 的创建路径不变。验收栈与原私有栈规格一致，链接证据证明原产品创建入口已移除；原私有栈仍作为合并段中的 3072 B 未使用保留区存在。活动 Control 只有一个，使用原 TCB；额外保留区需要计入静态 RAM。四个原 Service、IPC 和 Control 的数量及各自栈/优先级分别核对；静态描述和仿真任务创建不替代实板高水位测量。

## 原始证据

SOURCE_EVIDENCE、项目配置报告和 SHA256 清单分别证明源文件身份、编译配置和产物身份。旧 H0 缺口报告与 A0/A1 设计是历史审核记录。本轮修复结果由新报告说明，不覆盖原记录。

所有硬件阶段、Flash Verify、真实网络收包、OV5640 实拍、吞吐、长稳及实板栈高水位均为 NOT_RUN。
