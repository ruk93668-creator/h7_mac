# BL0：py_rtos_pro 冻结参考审计

本次完成实际源码、Keil 配置、包工具、原测试和文档的只读核对，并实际运行四个安全离线入口。结论是可复用纯算法、A/B 状态与事务设计、单文件双镜像包组织；PY32 Flash、跳转、单页 Metadata 和硬件启动配置不能直接迁移。原测试并非全部通过，也不覆盖参考 Boot C 的掉电安全。

## 来源与完整性

- 仓库：`https://github.com/ruk93668-creator/py_rtos_pro`。
- 冻结提交：`f11cc4ff6943932421dc12fd5f44ce4de0668564`。
- 本机只读位置：`D:/32/STM32H7/h7_mac_qflash/output/H747Bootloader/reference`。
- 开始与结束 Git status 均为空；534 个 tracked 文件在测试前后原字节 SHA 完全相同。
- 全量原始清单：`Reference_SourceInventory.json`，SHA-256 `93f865872aff5b94094c8661e8ba0b374cdf2da121581c5ff77b82cc28caff01`。496 个文件可严格 UTF-8 解码，36 个为 GB18030 兼容旧编码，2 个二进制；迁移时不得把自动转码误称代码行为变化。

审计入口为本分支 `Tests/Bootloader/reference_audit.py`。本次实际输出：

`D:/32/STM32H7/h7_mac_qflash/output/H747Bootloader/audit/20261207T093941Z-dcf27cd5f2ad`

原始命令、cwd、开始/结束时间、退出码、解释器/入口原字节 SHA、双流和事后 source/status 均保留。Git 文本/日志子集位于 `Tests/Bootloader/evidence/reference/20261207T093941Z-dcf27cd5f2ad`，selection 声明排除了本机生成对象，不是完整构建产物归档；其 `sha256.json` 是原本机输出的完整摘要，不能声称被排除的对象也已提交。

## 实际逐文件阅读范围

`boot/` 的全部 17 个 C/H 已逐文件审查：`app_update.c/.h`、`boot_config.h`、`boot_crc.c/.h`、`boot_flash.c/.h`、`boot_it.c`、`boot_jump.c/.h`、`boot_metadata.c/.h`、实际拼写为 `boot_mian.c` 的主入口、`boot_protocol.c/.h`、`boot_select.c/.h`。不存在独立 `App/app_update.c`；真实更新模块位于 `boot/app_update.c`。

同时审查：`Service/ota_protocol.c/.h`、`ota_receiver.c/.h`、`Driver/ota_uart.c/.h`、相关 App 确认/运行入口、`core/Src/main.c` 与 `system_py32f071.c`、三 Target 的完整 Keil XML、`roxy_ota_send.py`、GUI 独立纯协议/设备/发送/包加载模块、全部六个 Python 测试模块、`Tests/test_firmware.c` 及 stubs、Tools 三个入口、README 和 Docs 原设计资料。全量源文件身份通过清单固定，不把第三方 HAL/CMSIS 的存在当作 H747 驱动依据。

## canonical 与重复副本

工程实际引用根目录 `boot/`、`Service/` 等 canonical 路径。`comment_workbench/README.md` 是阅读导航，保留旧机器的 `D:/PY32/...` 绝对路径，不能作为本机编译路径。其 43 个 C/H 与对应 canonical 文件全部原字节相同，非注释 token 比较也一致。

`Reference_WorkbenchCopies.json` 记录每对文件、两侧 SHA 与结果；`Reference_KeilTargets.json` 保存实际 Target/源文件/XML 开关。此次没有把 43 个副本当成新的实现或第二套算法，也未修改任何一侧。

## 可核验的参考行为与限制

|事实|依据|H747 意义|
|---|---|---|
|两个候选都无效返回 NONE；单有效选该槽；双有效按数值版本选择，等版本选 A。|`boot/boot_select.c:4`|纯算法可继承；不证明版本策略、身份或事务安全。|
|仅 CONFIRMED/PENDING 可启动；Boot 主流程还检查 metadata、向量和镜像 CRC。|`boot/boot_select.c:23`、`boot/boot_mian.c:20–146`|继承分层校验和先持久化尝试再跳转的次序。|
|32 B Metadata 为 magic/slot/version/size/image_crc/state/attempt/reserved；每槽只占一个 256 B 页。|`boot/boot_metadata.h:10–24`|没有记录自身 CRC、sequence、commit 或冗余。|
|写 Metadata 擦除旧页→填 FF/复制结构体→写页→验页。|`boot/boot_metadata.c:76–108`|断电可使唯一槽记录丢失；不能照搬成 H747 原子日志。|
|PENDING 先比较次数，达到 3 次写 BAD；每次启动前增加计数；确认后清零并置 CONFIRMED。|`boot/boot_metadata.c:112–159,181–220`|继承状态语义；需新的持久事务和防错误确认。|
|三次机制只在重新进入 Bootloader 后推进，未启动试运行 watchdog。|`boot/boot_mian.c:20–153`|挂死且不复位不会自动回滚；H747 必须实际实现超时/复位策略。|
|Begin 总体长度验证后先写 DOWNLOADING，再擦目标整个 inactive 槽；Write 严格顺序页/尾页，逐页验读；Finish 整体 CRC 后写 PENDING。|`boot/app_update.c:130–345`|继承事务顺序；补完整暂存、txid、SHA、总期限、原确认锚点保护和中断恢复。|
|更新会话仅 static RAM；Begin 没有活动会话拒绝/事务身份检查；失败不是可恢复提交。|`boot/app_update.c:10–28,130–184`|不能直接作为 H747 可恢复 Stage / Install。|
|Flash 接口为 PY32 页擦除与 HAL_FLASH_PageProgram，允许范围覆盖两应用与 Metadata。|`boot/boot_flash.c:6–78`|地址白名单并不区分当前活动槽；H747 必须另做受限目标权限。|
|跳转修改 MSP 后继续 C，重新开 IRQ；仅清 SysTick/部分 pending，未清 NVIC、MPU、Cache、DMA 或第二核。|`boot/boot_jump.c:23–55`|禁止复制为 H747 跳转实现。|
|Task1 运行 3000 ms 后调用确认，失败时下一轮继续尝试。|`core/Src/main.c:111–147`|不是 V3 健康证明；不能继承无限确认重试。|

### Keil 与链接

实际三个 Target 为 `Application_A`、`Application_B`、`Bootloader`，均为 `PY32F071xB / Cortex-M0+`。App A RO 起点 `0x08004000`、App B 为 `0x08011800`，均为 `0xD800` B；Boot 为 `0x08000000 + 0x4000`；RAM 为 `0x20000000 + 0x4000`。这是原参考配置，不是 H747 内存规划。

XML 使用内存布局自动生成方式（`umfTarg=1`、`useFile=0`），仓库没有任何 `.sct`，不能把不存在的 Scatter 当成已复用文件。不同目标输出目录独立；Bootloader 的 `CreateHexFile=0`，H747 交付必须显式产生自己的 HEX。向量偏移随 A/B 宏分别为 0x4000 / 0x11800（`core/Src/system_py32f071.c:54–64`）。

Keil 完整 Target、分组和文件级 IncludeInBuild 标志已原样提取；应用目标对 boot 分组与部分文件设置独立开关，不把 XML 的单个组开关当作完整链接证据。本次未在参考只读目录执行 uVision，不追认历史文档中的构建结果。

### 单包和传输

`roxy_ota_send.py:694–776` 与 `shangweiji/roxy_ota/firmware/ciallo.py:155–198` 实现 v1 `.ciallo` ZIP：唯一 `manifest.json`、唯一 A/B 两个 BIN；验证 format/version、文件名、大小、CRC32、SHA256、MSP、Reset_Handler 和 linked_slot。两套镜像分别链接，选择的是对应槽图像，不是重定位同一图像。

原 Manifest 不含 H747 Board/MCU/Transaction/LoadAddress/ImageType/CM4 绑定，固件版本由设备 INFO 的最大值加一在发送时确定；不能当作已经具备新包的完整身份规范。MCU 原 BEGIN 只有 version/size/CRC32（12 B），后续直接写内部 Flash，并没有 ZIP、SHA256 或 QSPI 暂存解析器。

串口帧 `AA55 + TYPE + SEQ16 + LEN16 + PAYLOAD + CRC16`，DATA 最大 256 B。`Service/ota_protocol.c` 是真实处理器；`boot/boot_protocol.c` 只有 include。PC stop-and-wait 只有同 seq ACK 才推进；NACK/超时/错误不自动重传或 Reset。实际 `SERIAL_BAUD=38400`（`roxy_ota_send.py:35`），本轮没有打开任何串口或 BLE。

原包读取没有声明解压大小/成员数量的全局资源预算，MCU 若需要新格式必须建立有界解析；CRC/SHA 是完整性检查，原工程没有签名认证机制。此处只记录已有能力，不擅自增加用户未要求的安全功能。

## 实际运行的原离线入口

|原入口|原始结果|准确覆盖|
|---|---|---|
|`python -B roxy_ota_send.py --self-test`|PASS，exit 0|原 assert 自测：帧/CRC/分包、MemorySerial、目标选择、版本上界、双图包/损坏拒绝、AXF 路径选择。不会导入/打开 pyserial。|
|`python -B -m unittest discover -s shangweiji/tests -t shangweiji -v`|exit 1，26 方法 PASS，1 个加载 ERROR|`.ciallo` 5、core 8、ota_updater 7、paths 5、version 1；BLE 三方法因缺少 PySide6 未执行。原 unittest 显示 Ran 27（包括 loader 错误），不能把它说成 27 个原测试通过。|
|`Tools/run_tests.ps1 -OutputDirectory <新输出>`|LINK ERROR，exit 1|MSVC 已编译，但 `OtaUart_SetPort`、`BLE_Wakeup`、`BLE_Sleep` 三个符号未解析，原 host exe 未生成，游戏断言 NOT_RUN。未补 stub、改断言或修原脚本。|
|`Tools/check_upper_armcc.ps1 -OutputDirectory <新输出>`|PASS，exit 0|原 `--cpu=Cortex-M0+ --c99 --apcs=interwork -O1 -c`，13 个 App/Service TU 编译；没有链接 Boot 或执行 MCU。|

原 host 脚本明确排除 OTA translation units，`Tests/test_firmware.c:29–46` 用内存 stub 替代 Metadata；其目标是游戏/屏幕/设置而非 Boot 安全。原 boot_select、C CRC、Metadata、更新、跳转没有在上述主机入口中得到 C 运行覆盖；后续 Boot 专项必须补齐。

日志为进程入口的原 stdout/stderr，记录实际外层 argv 和退出码；此 BL0 工具没有声称捕获所有嵌套编译进程的完整命令图，也不产生 H747 正式构建 PASS。参考 ARMCC 与 MSVC 的编译配置可由冻结脚本重建，正式 H747 构建将使用新的完整证据链。

以下入口未执行：正常 `roxy_ota_send`、`--query-info`、串口/BLE/GUI；`--ciallo` 会在原工程写包/BIN，因此不在只读参考上执行；`check_proposed_firmware.py` 会复制并应用历史低层补丁，不属于本次规范参考输入，也不执行。没有安装 PySide6，没有调用下载、擦写或板卡工具。

## 历史文档与源码不一致

`Docs/OTA_*_2026-09-09.md` 描述的是较早阶段，部分仍写协议为空、Flash 仅开放尾部、Application 108 KiB、未调用跳转。当前冻结源码已有三 Target/完整设备端流程，不能依据这些段落倒退或扩大结论。

`Docs/PY32F071_FreeRTOS_AB_OTA工作报告.docx` 文本的“PC 工具尚未出现”“确认在调度器之前”“115200”与当前冻结源码不符。已只读提取 281 段文本，源 DOCX/XML/提取文本 SHA 见原证据的 documents 清单；本轮没有修改或交付 Word，也没有检查其版式。代码和本次新日志是事实依据，旧文档的构建/实板表述不追认。

`Docs/protected_files.sha256.json` 是含 651 项的历史清单；与本次冻结目录逐项只读比较为 300 项匹配、86 项摘要不同、265 项当前不存在。它包含历史构建/其他时期路径，不能当作当前源码清单。原文件没有更新或覆盖；对照保存在 `Reference_ProtectedManifestReview.json`，当前输入权威是冻结 Git 和新生成的 534 个 tracked 原字节清单。

## 对后续阶段的约束

具体 DIRECT / ADAPT / REIMPLEMENT 项及所需新测试见 `Reuse_Mapping.md`。本次参考审计没有发现阻止采用 A/B 设计的证据，也没有代替 H747 容量、双核启动或 QSPI Bare-metal 准入审计。后续是否可进入实现由 H747 的实际布局和接口条件共同决定；所有未取得实板证据的项目保持 `NOT_RUN`。
