# 文件边界、工程路径与隔离证明

## 本轮实际文件

| 路径 | 内容 |
| --- | --- |
| Docs/Ethernet/UDP/Hardware/Acceptance_A0_A1/A0_A1_INDEPENDENT_PROJECT_DESIGN.md | 独立 Keil 工程和阶段范围 |
| Docs/Ethernet/UDP/Hardware/Acceptance_A0_A1/A1_CONTROL_TASK_FEASIBILITY.md | 任务入口、Registry、Mailbox、结果订阅证明 |
| Docs/Ethernet/UDP/Hardware/Acceptance_A0_A1/A1_STATE_MACHINE_AND_API.md | 测试状态机、公共 API 与退出条件 |
| Docs/Ethernet/UDP/Hardware/Acceptance_A0_A1/A0_A1_FILE_BOUNDARY.md | 本清单、计划路径和隔离校验 |
| Docs/Ethernet/UDP/Hardware/Acceptance_A0_A1/A0_A1_RISKS_AND_BLOCKERS.md | 已知风险、状态和后续门禁 |
| Docs/Ethernet/UDP/Hardware/Acceptance_A0_A1/SOURCE_EVIDENCE.json | 源码行索引及 1496 个受保护文件的 SHA-256 |
| Tests/Ethernet/UdpVideo/Acceptance/audit_design.py | 只读检查脚本，导出证据，不调用编译器、探针或网卡 |

本轮没有删除、移动或修改已有文件。实际 Diff 应只有上述新增文件。

## 后续计划文件

以下均为提案，本轮未创建。

| 计划路径 | 职责 |
| --- | --- |
| Tests/Ethernet/UdpVideo/Acceptance/acceptance_control_tasks.c | 包含冻结 service_tasks.c，局部改名创建函数，提供测试 Control 入口 |
| Tests/Ethernet/UdpVideo/Acceptance/udp_acceptance_controller.c、.h | 测试命令、状态机、匹配终结、首错和清理事实 |
| Tests/Ethernet/UdpVideo/Acceptance/prepare_acceptance.py | 固定提交归档、工程 XML 派生、路径重定向及输入 Manifest |
| Tests/Ethernet/UdpVideo/Acceptance/test_acceptance_controller.py | 后续 ARMCC/Cortex-M 软件回归驱动及逐项结果导出 |
| Tests/Ethernet/UdpVideo/Acceptance/acceptance_controller_fixture.c | 后续真实 Mailbox/Registry 路径夹具，注入时钟及服务事件 |
| Tests/Ethernet/UdpVideo/Acceptance/udp_acceptance_watch.ini | 显式符号与 Watch 配置，下载指令需单独审核 |

生成器需要在每个唯一运行目录下建立 source 与 artifacts。拟定根目录为 D:/32/STM32H7/h7_mac_wk/output/Ethernet/udp_video_acceptance/<run_id>/，run_id 使用日期时间及唯一后缀，已存在目录拒绝复用。

| 生成输出路径，相对于运行根目录 | 内容 |
| --- | --- |
| source/ | 固定候选提交的完整归档及已审核测试源码 |
| source/MDK-ARM/h7_mac_udp_acceptance.uvprojx | 单 CM7 独立验收工程 |
| source/MDK-ARM/h7_mac_udp_acceptance.uvoptx | 显式验收调试配置 |
| artifacts/ | 后续获准构建的专用输出目录 |
| artifacts/h7_udp_acceptance_cm7.axf、.hex、.map | 后续验收镜像与 MAP，本轮 NOT_RUN |
| logs/build.log、logs/commands.json | 后续完整构建记录 |
| manifest/input_sha256.json | 提交、源码、测试、原工程和生成工程输入哈希 |
| manifest/output_sha256.json | 产物和日志哈希 |
| diff/project_semantic_diff.json | 原工程和生成工程的字段级变化 |
| evidence/ | 后续 Flash Verify、Watch、PCAPNG、PC JSON 与原始日志 |

产品工程 MDK-ARM/h7_mac.uvprojx、原 Scatter、program_cm4.ini 和 RTE 文件均是只读输入。生成工程不能引用原工作区的未提交文件。验收源码不加入产品 Source Groups 或 include paths。

## 隔离证明流程

1. 固定基线 afc08145 和审核后的验收提交。读取 clean 隔离工作区，拒绝未说明的生产或工程变化。
2. 从基线 Git 树与当前索引的并集构建保护集合，对 Tests 目录外的 C/H，以及 MDK-ARM 下 uvprojx/sct/ini/uvoptx 文件保存 SHA-256。按同一规则拒绝修改、新增、删除及未跟踪的受保护文件。当前共 1487 个生产 C/H、9 个配置文件。编码按原字节保留，中文证据只在读取时识别 UTF-8 或 GB18030。
3. wrapper 的 include 路径必须指向冻结 source 树的原 service_tasks.c。局部宏仅重命名 ControlTask_Create，禁止进入全局 Defines。
4. 生成工程排除独立 service_tasks.c，加入一个 wrapper 和一个控制器编译单元。检查原始和生成清单，所有其他生产编译输入及文件级选项逐项一致。
5. 后续完整命令与依赖记录证明原 service_tasks.c 只作为 include 依赖，未被再次独立编译。MAP/调用图检查 ControlTask_Create、AppV3_CreateThread、AppV3_ServiceRun 唯一。
6. 后续编译与硬件行为分别证明任务数量、Control 3072 B 栈、Network 8192 B 栈、IPC、原媒体配置和全部内存区域。静态哈希不替代运行验证。
7. 提交前 Diff 允许列表检查，生产 C/H、原 Keil、原 Scatter 与 RTE Diff 为零。原主工作区的用户 RTE 哈希另行只读核对。

## 本轮复现

从验收分支根目录运行，下例输出放到新的临时路径。

~~~powershell
python -B Tests/Ethernet/UdpVideo/Acceptance/audit_design.py --output "$env:TEMP/udp_acceptance_a0_a1_new.json"
~~~

输出已存在时拒绝覆盖。SOURCE_EVIDENCE.json 固化基线、分支、逐文件哈希、实际行号和源码推导的设计选择。该工具不生成 C/H、工程、AXF、HEX 或 MAP。
