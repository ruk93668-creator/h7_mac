# QSPI Mainline Integration R1

日期：2026-12-06。状态 **SOFTWARE_REVIEW_READY**；实板 **NOT_RUN**。等待GPT独立审核，不合并main，不启动持久化配置业务。

目标main：`ad559e33c7bb9985be1f5d968069dd32b50ab237`。QSPI输入：`4f1ab41fa31ffe0bb219c8c9107f8f67564a94bb`。新分支 `codex/qspi-mainline-integration` 直接基于目标main建立；原QSPI工作树/分支、main、用户RTE/uvoptx均未覆盖。本机独立工作目录为原QSPI目录下 `output/QspiMainlineR1/worktree/`。

## 生产白名单与架构审计

|文件|实际修改|
|---|---|
|`CM7/BSP/QSPI/bsp_qspi.c`|迁移输入实现，字节不变，SHA-256 `d2ec681612af8edf1038fdeefd23369372cd18c1699bc6ffb0bc3c5d5f68fa76`|
|`CM7/BSP/QSPI/bsp_qspi.h`|迁移公共API/诊断ABI，字节不变，SHA-256 `ff49f205443a12dc604cf04b9da1588d8e68231de48cc887a39da1da731aac76`|
|`CM7/BSP/QSPI/bsp_qspi_hal_config.h`|新增模块私有预包含开关，风格与其他BSP配置一致，不包含HAL句柄或业务逻辑|
|`MDK-ARM/h7_mac.uvprojx`|局部编辑CM7模块组、QSPI IncludePath及preinclude；CM4增加同名空禁编组防止Keil自动同步编译|

除此之外的生产源、共享HAL配置、CM4源码、ApplicationV3、Platform、Framework、ST HAL、Scatter/链接布局、MPU、IRQ、FreeRTOS和IPC均与冻结main一致。无自动Initcall、初始化、生产任务、V3服务、Supervisor启动或配置写入口。

BSP仍私有HAL句柄和原子操作权；同步有界调用、参数校验、首错/清理错分离、FAULT、部分完成及Recover限制不变。写策略继续 `{0,0}`，原真实HAL门禁测试确认非法公共写入口不访问寄存器。HAL模块仅由CM7编译器预包含启用，不修改共享 `stm32h7xx_hal_conf.h`，CM4不启用QSPI。

真实ARMCC预处理默认路径与输入等价，token摘要 `4c57598f5e5bb41fba02c04f019819d54c8da80b2e9efe06f4d946059f66e565`。迁移保持中文单行注释、原有缩进/括号与SysResult_t API；未以迁移为由重构稳定代码、改写旧诊断布局或引入测试Hook。新配置头只有头文件保护和幂等模块宏。

最新main有Camera/USB/Storage/Network/Control/IPC共六个既有任务，不能沿用旧五任务结论。本轮不改它们的数量、栈或优先级。独立测试文件只在输出树中的测试目标登记额外任务，正式工程不登记。测试仅等待BusinessReady及一次门闩再读，不冒用V3 Runtime身份，不增加生产队列或Supervisor组件。

QSPI仍PF6–10/PG6；新Ethernet板级配置使用PG9复位及PG11/13/14、PA1/2/7、PC1/4/5（`CM7/Platform/Network/Driver/eth_board_stm32h747.c:35–57`），无QSPI脚位重叠，但共享GPIOG端口。BSP按所属引脚位保存/恢复及原有时钟所有权清理，不复位整个GPIOG；实际并发、电气和时延仍未实板验证。

## Keil配置与首次失败整改

仅局部插入XML，不整文件重生成。CM7组 `CM7 / BSP / QSPI` 登记c、公共h、私有配置h和现有ST HAL QSPI c；增加 `../CM7/BSP/QSPI` IncludePath及对应 `--preinclude`。其他CM7/CM4 TargetOption、编译Define、Scatter、Pack配置和旧文件登记保持。

初次尝试只给CM7增加新组，Keil在内存中跨Target同步，导致CM4误编译BSP，出现30 Error/10 Warning。该原始FAIL保存在 `evidence_mainline_r1/build01/candidate_cm4/rebuild.log`。修正是在CM4声明**同名、空Files、IncludeInBuild=0**的组；不登记驱动文件、不改变CM4编译宏/IncludePath。这一必要的工程防护防止工具把同步内容默认启用。最终CM4输入集合81个登记成员不变，无QSPI路径，镜像与main完全相同。

审计器去除这一个空禁编组后，CM4 Target与main XML语义完全一致；去除明确批准的CM7 preinclude/IncludePath增量后，其TargetOption也完全一致。生产工程没有共存任务、板测文件或历史H1/H2工程配置。见 [配置/范围审计](../../Tests/QspiFlashQ1/Integration/evidence_mainline_r1/audit02/scope.json)。

## 测试适配和原始断言

已更新build.py、audit.py、regression.py、run_history.py、collect.py及coexistence_mock.c。新增paths.py从冻结Git重命名清单及真实CM7 IncludePath解析路径，verify_bindings.py验证工程/源码绑定。Runtime头直接使用 `service_mailbox.h`，编译路径显式包含Runtime。

旧H2/H1/QSPI专项夹具实际存于 `3a5c942dfd1420788102b11cc5271b188f319bf2`，不是只含Integration的4f输入树。运行器显式读取该历史夹具，修正隔离副本中的BSP/模块路径并使用本轮生产BSP，H2 PC核验使用归档布局加本次Mock导出，不依赖旧本机candidate02目录。历史30MHz/SFDP/H1条件层仅在测试输出树重建，未放回生产目录。

|组|O0|O2|每个优化级的断言|
|---|---:|---:|---:|
|Q1.1|51/51|51/51|989|
|Q1.2|516/516|516/516|285723|
|Q1.3|48/48|48/48|25971|
|Q1.4|45/45|45/45|12757|
|R1/R2|11/11|11/11|1349|
|H2 Mock|8/8|8/8|2661|
|SFDP|6/6|6/6|600|
|Quad ID 30/120MHz|各11/11|各11/11|各1466|
|H1 backup/backup120/write|2+4+13全部通过|2+4+13全部通过|1152+1643+11015|

真实ST HAL链接、5000ms初始化超时、公共写门禁、故障恢复及H2真实HAL28断言通过；PC H1备份工具10项、H2报告5项通过。真实HAL专项沿用其原优化设置，O0/O2标签主要对应BSP Mock编译，不把同一次HAL运行假装成两个不同优化级的执行。

Q1.5-A独立共存Mock O0/O2各16项，合计 **32/32、770断言**。保持原用例与期望，真实头文件编译检查52/16/80B ABI。仅修正Runtime头引用和编译IncludePath，不修改原断言以换取通过。

V3产品扩展回归258条中256通过，case143在O0/O2均失败于原测试行3877；冻结main独立复跑的258条结果与候选**逐项相同**。隔离历史启动case31在O0/O2均失败于原行4990，也与main独立对照完全相同。两组继续保留非零退出和FAIL，不标记全套通过。其余Raw、MediaLease、Dispatcher、UVC Reader、StorageFS/AVI、USB Trace及Camera/USB/Storage Smoke/Repeat/Recovery、USB/SD联合和Record专项均通过。

FIFO O0/O2原16项保持13 PASS/3 FAIL（5/7/8），main与候选每例一致。SDRAM18/26、DCMI88/133（5475断言）、旧USB组errors=9等原始异常也保持一致。没有删用例、放宽断言或改无关生产模块。见本轮history01和基线比较JSON。

历史BoardProfiles补丁本身仍含搬迁前USB路径，首次准备失败的只读复验输出保留在 `v3_01/profile_initial_check.log`；修正仅应用于隔离补丁路径，同时带入ThirdParty/lwIP源树。正式V3文件未打测试补丁。

## 完整构建、ROM/RAM/Stack与镜像

|模式|main ROM/RAM B|候选 ROM/RAM B|最大静态栈 B|最终Rebuild|
|---|---:|---:|---:|---|
|CM7 JPEG|225660 / 235404|225660 / 235404|1320 / 1320|各0 Error/0 Warning|
|CM7 Raw|225660 / 235404|225660 / 235404|1320 / 1320|各0/0|
|CM4|63092 / 4752|63092 / 4752|852 / 852|各0/0|
|独立JPEG共存测试|—|233016 / 240180|1320|0/0|

对照三次完整Rebuild在build01完成。build02复用这些对照前逐项检查项目SHA、所有源/头文件SHA及启用成员集合完全一致，复用不是再次编译；修正后的三个候选与独立测试在build02重新完整Rebuild。初次失败记录仍保留。测试相对产品ROM+7356B、RAM+4776B；测试768 words栈计入增量，未改产品栈。最大静态栈不是实板最小水位，也不证明真实调度/中断下余量。

正式Map无QSPI或共存测试符号，未被产品调用的BSP被剔除；独立测试Map实际有Init、Read、Status及报告符号，Program/Erase不在其可达符号中。不能用正式产品未增加代码声称QSPI已在实板工作。

|正式HEX|main与候选相同的SHA-256|
|---|---|
|JPEG|`1a96eecd28787795c470678f147422115fb32d878aa1b22ee61cc4cc303cd932`|
|Raw|`83d1bca94c13ae7b4bebb7ffc9db812496d3dd73e902477f018256d57e10b88b`|
|CM4|`bf555747c73c784cde252adc8f43624780e55b7de7857f93cdba17a71b8a5ca7`|

三种模式各自的PT_LOAD地址和字节也完全一致。AXF含不同调试路径，因此不要求AXF哈希相同。HEX逐记录验证长度/校验和/EOF，并与AXF实际加载字节独立一致；额外直接比较两份地址到字节的映射，不只比较SHA，结果见 [逐字节比较](../../Tests/QspiFlashQ1/Integration/evidence_mainline_r1/build02/byte_comparison.json)。

## 完整输入绑定与交付范围

每次构建记录声明项目原字节SHA、TargetOption、启用成员及源/头文件SHA；重构项目后SHA精确匹配，编译后逐文件核对输入未变。main覆盖1629份源/头输入；候选1632份；独立测试1633份。CM7登记成员196→200，CM4保持81，独立测试201；这里包含头文件，不等同于C/ASM编译单元数量。

完整绑定、原始构建日志、ROM/RAM/栈及镜像结果见 [新证据目录](../../Tests/QspiFlashQ1/Integration/evidence_mainline_r1/)、其中 `build02/build_report.json`、`build02/binding_verification.json` 和各 `input_binding.json`。旧Q1.5-A的报告及evidence全部按输入对象逐字节保留。

独立M7测试HEX `[0x08000000,0x080389F4)`，M4 `[0x08100000,0x0810F294)`；若实际SWAP_BANK=0，分别涉及Bank1 Sector0/1及Bank2 Sector0。仅离线范围审计，**不构成下载许可**。M7测试HEX SHA `929fd9400bd5e4bcab73874322c79e7ca70b322a8a29321235149e0dc0f62c95`，其余AXF/MAP哈希见image_manifest.json。

本机工件与审阅包在独立工作树 `output/MainlineR1/`。审阅包 `qspi_mainline_r1_candidate01.zip` SHA-256 `4b6124a1a94ddbc5a92848183dd2408b4f284486b51ed96d740d4341291e2d47`。二进制和本机运行库不入Git。

完整Git差异以冻结main到本分支交付提交的 `git diff ad559e33c7bb9985be1f5d968069dd32b50ab237 HEAD` 为准；生产差异另存 `MainlineIntegrationR1_Production.patch`，测试迁移映射与每份适配前/后哈希也归档。最终完整提交号在交付回复给出，并核对远端相同。

## 未验证及停止条件

所有板上下载、供电/波形、实际CPU竞争、Camera/USB/Storage/Network共存、帧数据正确性、运行栈和长期稳定性均NOT_RUN。没有改Option Bytes、触发门闩、擦写W25Q128、恢复相机固件或更改原H1/H2现场数据。

最终仅提交并推送新分支，保持单父提交且不修改main或原QSPI分支；不建立正式合并提交。完成后停止，等待GPT独立审核。

## Final Closure：测试路径收口

后续仅清理run_history.py的历史/重复IncludePath，生产源码和工程不变。main与候选的完整O0/O2历史回归及新SHA清单见 [Final Closure Report](MainlineIntegrationR1_Closure.md)。本报告中的原始R1结果与失败记录继续保留，Closure证据独立归档。
