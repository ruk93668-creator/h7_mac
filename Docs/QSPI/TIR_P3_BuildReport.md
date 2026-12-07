# TIR P3 — 正式构建、镜像比较与独立共存固件报告

本报告记录已实际执行的软件证据，等待 GPT 独立审核；没有授予下载或实板测试许可。硬件状态为 `NOT_RUN`。

## 冻结输入与执行边界

- main：`ad559e33c7bb9985be1f5d968069dd32b50ab237`。
- candidate：`3f02925785c0dfda3fadbd155b01abcf46fd0e32`。
- 六组正式构建来自两个冻结生产提交；没有修改原工程、生产 C/H、Scatter、MPU、IRQ 或用户 UV4 会话。
- 独立目录的观测覆盖仅启用批处理输出、链接器 verbose；JPEG/RAW 使用实际项目模式宏。独立 COEX 工程真实登记原 coexistence.c，不把 JPEG 改名冒充共存目标。
- ARMCC、ARMASM、armlink 和 UV4 子进程使用实际命令、退出码及原始双流；内部汇编/partial link 归属父 CompileRecord，不重复计为项目单元。

## 完整 Rebuild

|目标|实际单元|C / ASM / 最终 Link / 内部 helper|Error / Warning|ROM B|RAM B|ZI B|已知栈 B|
|---|---:|---|---|---:|---:|---:|---:|
|main-JPEG|135 / 135|134 / 1 / 1 / 126|0 / 0|224596|235404|233764|1320|
|main-RAW|135 / 135|134 / 1 / 1 / 126|0 / 0|224596|235404|233764|1320|
|main-CM4|50 / 50|49 / 1 / 1 / 54|0 / 0|62100|4752|3712|852|
|candidate-JPEG|137 / 137|136 / 1 / 1 / 130|0 / 0|224596|235404|233764|1320|
|candidate-RAW|137 / 137|136 / 1 / 1 / 130|0 / 0|224596|235404|233764|1320|
|candidate-CM4|50 / 50|49 / 1 / 1 / 54|0 / 0|62100|4752|3712|852|
|COEX|138 / 138|137 / 1 / 1 / 132|0 / 0|231924|240180|238512|1320|

全部七组 KeilBuildRecord 的实际命令捕获完整、单元及链接输入闭合。六组正式构建中的 CM7 JPEG/RAW 对应 main/candidate 已通过完整地址逐字节比较；CM4 单独比较。

**栈限制：** linker callgraph 数字均带 `+ Unknown(Functions without stacksize, Cycles, Untraceable Function Pointers)`。表格只比较已知部分，完整静态栈上界及运行期任务栈水位仍是 `NOT_VERIFIED`。

## 镜像、ABI 与资源比较

三组 main/candidate 的 ELF 加载地址集合、每一加载字节、内存布局及入口元数据均一致，HEX 也分别一致；不使用掩码或差异豁免。ELF 整文件 SHA 不同，不被解释为加载内容不同。CM7 AppMessage_t / AppV3ServiceCommand_t / IpcApplicationStatus_t 的 DWARF 实测为 52 / 16 / 80 B；CM4 IPC 为 80 B，M7 应用类型在 CM4 中正确标记不适用。三模式 ROM/RAM/ZI/已知栈增量均为零。

原正式 CM7 `CreateHexFile=0` 保持原值；对应 HEX 由实际记录的 `fromelf --i32combined` 单独生成。CM4 保留 Keil 原 HEX 并与独立转换结果核验。AXF 与 HEX 跨格式比较只证实加载字节，整体格式元数据故意保持 `NOT_VERIFIED`。

|镜像|AXF SHA256|HEX SHA256|加载字节数|
|---|---|---|---:|
|main-JPEG|`6634fb0576c449a2560a130ba482feded4065857b3340db0a682301ce9d605e2`|`1a96eecd28787795c470678f147422115fb32d878aa1b22ee61cc4cc303cd932`|224596|
|main-RAW|`994ba9e7b9ae4b74c72c81c10e235e31b0e0672958341676ab9426add295edee`|`83d1bca94c13ae7b4bebb7ffc9db812496d3dd73e902477f018256d57e10b88b`|224596|
|main-CM4|`ffcde41eacc9eaf2699367e0c13e7ed5ed7971ae9aff85c96ab6ad0081cf40f3`|`bf555747c73c784cde252adc8f43624780e55b7de7857f93cdba17a71b8a5ca7`|62100|
|candidate-JPEG|`c39ffab17d769e092480b3b1d1091b6716d1780968646d6c438ef39f549e0828`|`1a96eecd28787795c470678f147422115fb32d878aa1b22ee61cc4cc303cd932`|224596|
|candidate-RAW|`8e8e7c3c489e6cfce8a3b6b34157c2965f4e05a3510eaa38e36c201c8b15b86f`|`83d1bca94c13ae7b4bebb7ffc9db812496d3dd73e902477f018256d57e10b88b`|224596|
|candidate-CM4|`f716939ed267168a2b2b8bb589e49e7d07d225999a508063c274018a289a1c8b`|`bf555747c73c784cde252adc8f43624780e55b7de7857f93cdba17a71b8a5ca7`|62100|

比较 Run：`C:\Users\29062\.codex\visualizations\2026\11\21\01a1fcf5-07d2-7c73-a084-675937fec051\TIR\M\Bee1e1d858a47`；manifest SHA256：`1c61eb74d4b56f63a14b0b0c08e9939640fe3eb5db7782285b443011040f7754`。六次真实 fromelf 与解析 worker 均有 ProcessRecord，解析器 pyelftools/Python 运行库原字节在执行前后绑定；CaseResult 引用请求、runtime 清单、转换记录及进程。

## 独立 COEX 与验收固件准备

- COEX Mock O0：16/16，385 条断言；O2：16/16，385 条断言；共 32/32、770 条断言。原 C 断言/用例名称未改。运行库前后绑定。
- 独立 COEX Rebuild：138 单元，0 Error / 0 Warning。原入口 coexistence.c SHA256 为 `e791c443821905eead529a9627fd759fd15f7cd93457cd14ebfc0c2da6bee1f1`。
- 相比正式 M7：ROM +7,328 B、RAM +4,776 B、ZI +4,748 B；已知栈数字无增量，完整栈上界仍未验证。
- `g_qspi_coexist_arm=0x20000470`（4 B），默认 0，一次性门闩值 `0x51313541`；`g_qspi_coexist_report=0x20013C98`（420 B），版本 1。
- 独立静态任务 768 words、优先级 1，等待 BusinessReady 和门闩后才初始化及读取；0x0B/0x6B 各读取 0x00FFE000 起 256 B。没有自动 Recover/Init 重试，生产写窗口仍 `{0,0}`。
- 实际 M7 HEX 加载 `[0x08000000,0x080389F4)`（231,924 B）；SWAP_BANK=0 前提下占 Bank1 Sector0/1。
- 配对正常 CM4 HEX 加载 `[0x08100000,0x0810F294)`（62,100 B）；SWAP_BANK=0 前提下占 Bank2 Sector0。CM4 是生产启动/HSEM 协作固件，不是 H2 停驻镜像。
- 上述范围只是待审计候选事实，不是下载许可；当前 H2 板上镜像不能被假定与新 M7 配对。正常双核 reset/HSEM 启动，不手动把 HEX start-linear 当 Reset_Handler 设置 PC。
- 固件包、AXF/MAP/HEX 全 SHA、RAM 范围和阶段值见 JSON 及 `TIR_P6_HardwareAcceptance.md`。没有操作实板。

## 原始失败保留

首次长路径、捕获进程 PID 复用/临时 helper 来源、M7 HEX 关闭假设和 C 盘满导致的错误均保留于 JSON 列出的旧 Run；修复基础设施后使用全新 Attempt/Run。没有删除原失败、改断言或把 UV4 汇总当作全部子进程成功。普通 NTFS 压缩只作用本任务 C/TIR 输出，之后按原字节 SHA 新鲜核验；没有删除或移动 H1/H2 原归档。

## 审计子集与重现限度

`Tests/QspiMainlineR1/evidence/p3/builds/accepted_v1/` 是正式 `export-review --metadata-only` 生成的 **TEXT_REVIEW_SUBSET_NOT_STANDALONE_SEAL**。每个 review_selection.json 记录完整本机 Run 的 manifest SHA、保留/排除精确路径及 SHA。不提交工具、依赖包、产品源码快照或固件二进制；实际 stdout/stderr、编译/汇编/链接记录、命令及证据 JSON 保留。runner_source/plans 中的 JSON 明确保留为本轮基础设施配置和冻结计划元数据。

完整封包与二进制仍在 JSON 列出的只读本机 Run，可按 manifest 核验；文本子集不能独立替代这些字节。Framework F1/F2 是逐字节复制、前后 SHA 绑定的基础设施快照，不追认为由 Git 提取。

## P4 COEX/PC 关联证据

原 COEX 旧入口独立控制运行与新路径逐例桥接：32 个逻辑用例（O0/O2）及 770 条断言一致。PC 15 个原方法按类/方法 AST、实际 verbose 日志、解码源码/布局及 seed 来源桥接；原 primary H1 两个依赖真实 AXF 的 skip 保持 NOT_RUN。47 个映射中 45 个已执行对应、2 个 NOT_RUN，不把 PC 方法数量冒充动态断言数量。原临时 H1 seed 文件未保存时仅证明确定性生成规则等价，并明确标记原字节 NOT_RECORDED；H2 四份 seed 有实际旧/新字节 SHA 对照。任何后续真实 H1 AXF 补充是独立新 Run，不改写此处历史结果。

完整 P3 JSON：`TIR_P3_BuildReport.json`。本报告不宣布整体 Closure PASS，不合并 main，等待独立审核。

## 正式导出验证摘要

11 个原封包均由 Git `9ffcd65a905f53a84529d4293971b3384bdbda82` 的冻结 exporter 重新 verify 后导出，11 次退出码均为 0。4291 个被选中文件共 151236355 B（不含 selection/driver 自身），逐文件复核 SHA256 全匹配。无 AXF/HEX/ELF/O/LIB/DLL/EXE/PYD 等二进制产物；stdout.bin/stderr.bin 是原始文本双流证据。driver 保存实际命令/退出/原始输出，JSON 报告记录每组 selection SHA 与全封包 manifest SHA。
