# PY32 参考工程到 H747 Bootloader 的复用映射

参考：`ruk93668-creator/py_rtos_pro@f11cc4ff6943932421dc12fd5f44ce4de0668564`。本文件仅定义已审查源码的继承边界，不把参考构建或主机测试描述为 H747 验收。

`DIRECT` 表示保留纯算法的原行为和代码来源；`ADAPT` 表示保留已有协议/事务设计，替换其平台接口或补充 H747 必需的契约；`REIMPLEMENT` 仅用于原实现不能满足 H747 或掉电安全条件的部分。目标路径为 BL1～BL6 的职责建议，最终以实际实现清单为准。

## 模块映射

|参考模块与依据|目标职责|方式|必须保留 / 修改原因|验证要求与当前证据|
|---|---|---|---|---|
|`boot/boot_select.c:4`、`.h:7`|`Bootloader/Core/boot_select` 的纯候选比较器|DIRECT|保留零/单/双有效候选、版本较高者、同版本 A 优先；输入有效性与试运行策略由上层先证明，不让该函数替代完整启动策略。|新测试覆盖四组有效性、版本相等/极值；原 host 脚本未编译此 C 文件，目前只有源码审核。|
|`boot/boot_select.c:23`、`.h:15`|状态可启动判定|DIRECT|保留仅 PENDING / CONFIRMED 为可启动状态；EMPTY / DOWNLOADING / BAD 不可启动。|对全部枚举及非法值测试；不能因枚举合法就跳过镜像校验。|
|`boot/boot_crc.c:3`、`.h`|`Bootloader/Package/boot_crc`|ADAPT（算法直接继承）|保留反射 `0xEDB88320`、初值/末异或 `0xFFFFFFFF` 的 CRC32/ISO-HDLC；将 32-bit 物理地址直接解引用接口适配为受限读取/分块上下文，避免为 QSPI 重写另一算法。|对 `123456789 -> CBF43926`、分块/空数据/边界与 Python zlib 交叉检验。原 CLI 自测验证其 Python 路径，不是 C CRC 执行证据。|
|`boot/boot_metadata.h:15` 状态字段及 `.c:112,141,181`|`Bootloader/Metadata`、应用 `BootControl_Confirm` 的状态语义|ADAPT|继承版本、镜像长度、CRC、PENDING 次数、CONFIRMED/BAD 语义；增加镜像/板卡/事务身份、CM7/CM4 绑定、首错和原子记录身份；不把 `reserved` 擅自当成既有协议字段。|状态矩阵、尝试记录先于跳转、达到限次后回滚、确认幂等及错误确认拒绝；原自动化未覆盖 Metadata C。|
|`boot/boot_metadata.c:76` 的持久读写、`.h:12` 两页地址|H747 冗余 Metadata 存储|REIMPLEMENT|原每槽仅一页、擦除原页后写入，没有记录 CRC、序号、Commit 或冗余日志；不能满足 H747 Sector 与掉电原子性。保留最后 CONFIRMED 的有效记录，另位置写并验证后提交。|每次擦除/编程/提交边界断电及重启，序号冲突/回绕、CRC/Commit 错误、保留旧有效记录。不能直接复制 PY32 256 B 页布局。|
|`boot/app_update.c:130,186,274`、`.h`|`Bootloader/Update` 与 `BootStorage` 升级事务|ADAPT|继承 inactive 目标、完整长度验证、顺序 offset、尾块填 FF、逐块验读、整镜像 CRC、最后置 PENDING 的事务次序；改为 QSPI 先完整暂存/验证、受限安装、统一期限与事务身份。保护“上一已确认版本”，不能只保护当前运行地址。|跨块/尾块、重放/错序/错事务、源发生变化、读写失败、未验证不得 PENDING、A→B→A 与断电测试；禁止把原 RAM 会话当成可恢复状态。|
|`boot/app_update.c:90`|升级终止处理|ADAPT|继承不让半包进入启动资格、失败后清理 RAM 会话；增加明确 UNKNOWN 完成状态及持久事务中断处理，不自动重试未知写入。|所有失败点均保留原有效固件；暂存中断不会成为有效更新请求。|
|`boot/boot_mian.c:20,114,124`|`Bootloader/Core` 启动编排|ADAPT|继承元数据→镜像向量/CRC→候选选择→持久化尝试→跳转的顺序；使用 H747 Metadata、包验证、双核控制和诊断。原失败后空循环不作为 H747 恢复方案。|异常元数据、无有效槽、写尝试记录失败、双核镜像不匹配时不得启动；新软件状态机必须实际执行。|
|`boot/boot_flash.c/.h`|`Bootloader/Driver` H747 内部 Flash|REIMPLEMENT|PY32 `FLASH_PAGE_SIZE=256`、`HAL_FLASH_PageProgram`、页擦除地址范围不能迁移；按 H747 Bank/Sector/Flashword、ECC、错误/期限和缓存一致性实现，地址白名单只能覆盖目标与合法 Metadata。|实际 HAL 链接、地址/对齐、保护活动槽、读回、错误/断电注入；本轮不运行原板上 Flash 操作。|
|`boot/boot_jump.c/.h`|H747 向量验证与独立汇编跳转|REIMPLEMENT|仅继承 MSP/Reset/Thumb 检查思想；原 M0+ SRAM 范围、改 MSP 后继续 C、重新开 IRQ、无 NVIC/MPU/Cache/CM4 清理均不能照搬。|核对 H747 启动/内存域，真实 ARM 链接及反汇编；离线负例与实板 NOT_RUN 分开。|
|`boot/boot_config.h`、`boot/boot_protocol.h` 地址宏|H747 分区配置|REIMPLEMENT|保留集中定义 Boot/Slots/Metadata 的组织；废弃全部 PY32 地址/页大小/16 KiB SRAM 常量。`boot_protocol.c` 只有 include，没有成熟协议实现可复用。|依据 H747 实际 Map/容量建立互斥且可擦写的分区；编译与 Scatter 一致性检查。|
|`boot/boot_it.c`|H747 无 RTOS Boot 时基|REIMPLEMENT|原只在 SysTick 中 HAL_IncTick；不得照搬为 H747 QSPI 的时基、IRQ 或双核方案。|实际 Tick、掩码/上下文、统一期限与故障退出验证；不启 FreeRTOS。|
|`Service/ota_protocol.c:16,22,204`|小端字段/CRC16 算法|DIRECT（纯助手）|保留显式小端解码和 CRC16/CCITT-FALSE；不重复开发同一帧校验算法。调用者仍须先校验长度/指针。|与原 `AA55`/ACK/QUERY 向量及 PC 交叉测试。原 CLI 自测已实际通过。|
|`Service/ota_protocol.c:232`、`.h` 与 `ota_receiver.c`|未来受限传输适配（若产品需要）|ADAPT|保留有界组帧、长度/CRC/序号检查设计；原处理器直接调用内部 Flash 更新且无持久 txid/总期限，不能直接成为 H747 Stage/Install API。|错序、CRC、分帧、截断、总期限、重放、重复 END；不为复用而新增生产任务或擅自启用串口。|
|`Driver/ota_uart.c/.h`、`BSP/bsp_usart.*`|H747 既有传输所有权接口|REIMPLEMENT（硬件适配）|PY32 UART/BLE/IT 缓冲所有权不能搬入 H747；保留 stop-and-wait 应答意图，不能带入其任务/引脚。|遵守现有 H747 资源边界；传输实板不在本轮授权内。|
|`roxy_ota_send.py:136,175,205` 与 `shangweiji/roxy_ota/core/protocol.py`|PC 纯帧构建/校验|DIRECT / ADAPT|纯 CRC16、组帧/流解析可继承；扩展帧/API 时版本化，不能继续用旧 12 B BEGIN 假装携带新的身份字段。|原 CLI self-test PASS；Python core 原方法实际通过。|
|`roxy_ota_send.py:534,694,720`、`shangweiji/roxy_ota/firmware/ciallo.py`|H747 单文件包工具|ADAPT|继承两套独立链接图像放同一个 `.ciallo`、Manifest、CRC32/SHA、向量/linked_slot 校验；增加 H747 Board/MCU/Transaction/ImageType/LoadAddress/CM4 与格式版本。原 ZIP v1 不是 MCU 原生解析器。|复用原损坏/缺图/错槽用例，增加 H747 所有字段/大小上限/重复成员/包提交负例；原 `.ciallo` 5 方法 PASS。|
|`shangweiji/roxy_ota/core/ota_updater.py`|PC 发送会话|ADAPT|继承新鲜设备状态决定 inactive、同序 ACK 才推进、失败不自动重试；连接具体设备和新 H747 阶段 API 另行适配。|原 7 个内存 transport 方法 PASS；正常串口/BLE sender 本轮未运行。|
|`MDK-ARM/yxj.uvprojx` 三 Target 与 `core/Src/system_py32f071.c:54`|H747 独立 Boot/A/B 工程与 Scatter|ADAPT（组织）/ REIMPLEMENT（配置）|继承独立链接/输出及 VTOR 与目标一致的组织；重建 H747启动文件、各核 Scatter 与宏，不复制 M0+ 工程 XML、内存范围或 HAL。|Boot/M7A/M7B/必要 M4 的完整构建、真实 PT_LOAD/入口/向量/RO/RW/ZI/Stack 检查。|
|`core/Src/main.c:111` Task1 三秒确认|ApplicationV3 健康确认适配|ADAPT（确认语义）|保留“真正运行后显式确认”的设计，不能将纯三秒或进入 main 作为 V3 全服务健康证据；确认不得直接散落 Flash 操作。|V3 Boot 屏障、核心服务、关键任务、CM4/IPC（如涉及）无致命错误的证据；失败路径不得确认。|
|`Tools/run_tests.ps1`、`check_upper_armcc.ps1` 与原 Python tests|新 Boot 软件回归组织|ADAPT|继承显式工具/输出/失败退出；保留旧失败，新增专门 Boot C/故障测试。原 host 测试有意不链接 OTA/Boot，不可据其通过宣称 A/B 安全。|本轮原 host LINK ERROR、ARMCC 13 TU compile PASS；真实原日志保留。|
|`comment_workbench/*`|只读审阅辅助|不作为实现输入|43 个 C/H 与 canonical 原字节完全一致；不重复计模块、不从副本或旧绝对路径导入源码。|`Reference_WorkbenchCopies.json` 逐文件原 SHA、token 与字节比较；Keil 源路径无 workbench。|

## 明确缺失而必须新增的 H747 能力

QSPI 暂存/提交标记、受限 QSPI 写窗口、受限内部 Flash 写权限、持久事务身份、防旧事务重放、H747 冗余 Metadata、CM7/M4 配对选择、Cache/MPU/IRQ 清理、独立汇编跳转和基于真实健康条件的确认均不是参考工程的已有完成品。它们按用户批准的 H747 专属范围实施，不能通过复用名义省略。

参考三次试运行计数依赖再次复位进入 Bootloader；没有试运行看门狗/超时复位实现。新版本挂死且系统不复位时，原计数代码不会自行产生回滚。因此 BL4 必须提供独立、可验证的试运行失败/超时路径，不能只复制 `BOOT_MAX_ATTEMPTS=3` 就宣布完成。

当前原工程测试结论、源 SHA 与验证边界详见 `Reference_Audit.md`。所有 H747 平台与实板能力仍需本分支实际实现、构建和测试；本轮硬件 `NOT_RUN`。
