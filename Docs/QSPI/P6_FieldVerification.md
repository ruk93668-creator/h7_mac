# P6 一次性空闲只读实板报告核验

日期：2026-12-07。板卡标识由用户报告为 `H747-W25Q`。本次固件下载、调试和RAM报告保存由用户使用Keil完成；本报告作者仅离线读取、归档和校验文件，没有下载或操作板卡。

结论：**FIELD_READONLY_SMOKE_PASS**。范围仅为ApplicationV3启动就绪后的单次QSPI初始化、JEDEC/状态读取，以及120MHz配置下`0x0B/0x6B`各256B的结果一致。该结论不扩大为长期活动业务共存、非均匀主阵列数据或完整TIR验收通过。

## 原始数据与实际镜像绑定

原始现场文件：

`D:\32\STM32H7\h7_mac_qflash\output\QFLASH_Validation\P6_20261207\m7\MDK-ARM\tir_p6_coexist_report.hex`

归档：`Tests/QspiAcceptance/evidence/P6_20261207/report.hex`。复制原始1221B文件，没有归一化换行、重新生成HEX、修改报告或覆盖原文件。

| 项目 | SHA256 |
|---|---|
| 原始及归档HEX | `7c59b6e7928aca3d09826bd516cf091c74a080a30e0284f565e76bf42edaba20` |
| 用户Keil目录中的实际M7 AXF | `906f00fce24505bfd6b20ee753a8886b4aab241cc42588c69992e62449260f7f` |
| 用于DWARF解码的冻结M7 AXF | `906f00fce24505bfd6b20ee753a8886b4aab241cc42588c69992e62449260f7f` |
| 冻结共存入口coexistence.c | `e791c443821905eead529a9627fd759fd15f7cd93457cd14ebfc0c2da6bee1f1` |
| 固定version1 layout.json | `f8d3027e3dbdf715a044c6cac444c96bc6b17c563f52a77878e612be0777a650` |

实际M7 AXF位于上述用户工程的 `h7_mac_CM7/h7_mac_CM7.axf`。冻结共存镜像来自QSPI分支 `745e73cbcf93aeb4e68d0bd4180228e9a5a05006` 的已归档产物。现场AXF与冻结AXF原字节摘要相同。此绑定不自动证明任何后来重新构建的镜像，也不替代MCU内部Flash下载后复读。

HEX所有29条记录校验和正确，具有合法EOF、没有重复覆盖，完整且仅包含 `[0x20013C98,0x20013E3C)` 的420B数据；没有缺失或多余字节。

## 实际解析结果

布局由AXF的实际ELF符号、DWARF成员偏移和类型宽度导出，递归包含5个结构体、106个标量字段。没有假定所有枚举均为4B：故障来源、清理阶段和恢复阶段在此ARMCC5镜像中为1B枚举，padding仍完整保存在原420B报告中。`layout_generation.json`绑定生成器、输入AXF/源文件与布局摘要；日常解析器不需要pyelftools。

完整解析：`Tests/QspiAcceptance/evidence/P6_20261207/verified.json`；最终验证器重新核验得到同字节 `verified_recheck.json`。

| 字段 | 现场值 |
|---|---|
| version / size | `1 / 420` |
| phase / complete / consumed | `5 (COMPLETE) / 1 / 1` |
| 总结果、Init、ID、状态、Fast、Quad、诊断复制、故障快照复制 | 全部`SYS_OK` |
| JEDEC ID | `EF4018` |
| 读取地址 / 两路完成长度 / 失配数 | `0x00FFE000 / 256、256 / 0` |
| SR1 / SR2 / SR3 | `00 / 02 / 60` |
| BUSY / WEL / QE / SUS | `0 / 0 / 1 / 0` |
| BSP READY / FAULT / attempts / MSP | `1 / 0 / 1 / 1` |
| HCLK / 分频寄存器值 / 串行频率字段 | `240MHz / 1 / 120MHz` |
| CR / DCR / SR | `0x01000011 / 0x00170700 / 0` |
| 最后只读模式 / 指令 / 完成阶段 | Quad Output / `0x6B` / COMPLETE |
| 最后状态有效掩码 | `7`，三组状态均成功取得 |
| HAL状态 / HAL错误 / Read错误 / Cleanup错误 | 全部无错误 |
| PRIMASK / BASEPRI | `0 / 0` |
| 总测试耗时 | `30ms` |
| 本测试任务观测剩余栈水位 | `669 words`，即2676B |

故障快照中的首错、FAULT、WREN、修改命令可能性、完成未知、恢复尝试与已确认写范围均为0。本次未执行故障清理或Recover，因此 `controller_idle_verified=0`、`flash_idle_verified=0` 表示这些故障/恢复验证路径没有运行，不能误判为清理失败，也不能将默认`recovery_result=0`当作恢复测试通过。

## 可复验工具

以下命令只访问PC文件，不连接调试器或操作Flash：

```text
python -B Tests/QspiAcceptance/verify_coexist.py Tests/QspiAcceptance/evidence/P6_20261207/report.hex --expected-report-sha256 7c59b6e7928aca3d09826bd516cf091c74a080a30e0284f565e76bf42edaba20
python -B -m unittest discover -s Tests/QspiAcceptance -p test_verify_coexist.py -v
```

`verify_coexist.py`仅用Python标准库。它固定绑定受审核的version1布局SHA，拒绝布局替换、未知字段集合、Intel HEX坏校验和、缺失EOF、EOF后记录、相同或冲突overlap、范围外数据及缺字节。解码后检查全部结果、READY/FAULT、状态原字节与位解释、完整长度、地址/模式/指令、120MHz及CR/DCR、上下文、栈水位和时间相对关系。协议失败返回非零退出码，不能通过改用30MHz或忽略短接收取得PASS。

`generate_layout.py`仅用于从相同SHA的冻结AXF重新生成布局，需要明确提供pyelftools目录。输入SHA不匹配会拒绝；原始固件和库不复制进Git。

```text
python -B Tests/QspiAcceptance/generate_layout.py --axf <冻结AXF路径> --source <冻结coexistence.c路径> --dependencies <pyelftools所在目录> --output <新的空输出目录>
```

最终验证器软件自测 **32/32 PASS**，退出码0，输入文件前后摘要未变。覆盖真实原报告正例，以及checksum、holes、overlap、EOF、长度/版本/阶段、全部结果、HAL/清理错误、FAULT/WREN/未知写历史、分频/时钟、寄存器、短接收、差异、QE、错误布局和库接口绕过等合成负例；还验证Tick回绕和未运行故障路径默认0的正例。原始日志、实际命令、解释器摘要和前后输入摘要位于 `validator_software_tests_v2/`。这些是**PC软件验证器测试，不是新增实板故障注入**。

第一版工具曾因字段名规则没有允许`sr1/sr2/sr3`中的数字而拒绝输入；该PC解析器错误已修正，原始 `validator_initial_invalid.json`保留。随后31项软件结果保留在 `validator_software_tests/`，最终补强库接口布局验证后生成32项新结果，没有修改原HEX以制造成功。

## 明确未取得的证据

- 报告没有两路256B缓冲区的实际内容、CRC或non_ff字段，不能判断本次内容为全FF还是非均匀数据。两路一致不新增证明四条数据线的独立变化、位序或非均匀`0x6B`数据通路。
- 120MHz来自BSP的HCLK、分频和寄存器读回契约，不是示波器测得的CLK频率；电压、波形、信号完整性及采样裕量仍为`NOT_VERIFIED`。
- 30ms包含测试线程阶段间主动等待，不能换算Flash吞吐率。初始化/最后单次读取的0ms仅表示未跨越1ms Tick，不表示总线耗时为零。
- 669-word栈水位只覆盖本次实际路径，不是所有错误路径、函数指针或长期任务栈的完整上界。
- 此入口只等待V3启动就绪；报告没有活动Camera帧率、USB传输、SD持续录像、Network负载或CM4 IPC进展指标。活动业务/长期共存仍为`NOT_VERIFIED`。
- 本报告未新取得Option Bytes、实际供电、MCU内部Flash原始备份或下载后独立复读证据，不追认完整下载准入，也不追认历史H2曾取消的内部Flash备份。
- 本次没有Program、Erase或Recover实板验收；旧H1/H2记录仍保持其原范围。TIR整体历史等价性阻塞依旧为`BLOCKED`，不由本次局部现场结果关闭。

本结果可作为QSPI底层惰性接入与一次启动后只读路径的现场证据。主线合并范围、最终源码规范和完整软件构建由对应的新主线候选审核单独证明，不把本报告扩大为产品持久化配置或Bootloader功能验收。
