# BL0 — QSPI 存储契约与固件暂存准入

冻结工程输入：`745e73cbcf93aeb4e68d0bd4180228e9a5a05006`。本文件只读审核、设计差异；没有修改生产 BSP、HAL、Keil 或擦写任何器件。事实、建议和未验证项分别标注，后续 BL1–BL6 不应把设计候选当成实板许可。

## 已核验的源码事实

已完整阅读 `CM7/BSP/QSPI/bsp_qspi.c` 1365 行、`.h` 201 行及 `bsp_qspi_hal_config.h`。接口冻结清单 `Docs/QSPI/TIR_QSPI_InterfaceFreeze.json` 的源接口状态为 PASS，但 TIR 总体为 BLOCKED；这里只冻结源/API，不追认完整测试体系或硬件通过。

|文件|原字节 SHA256|
|---|---|
|bsp_qspi.c|`d2ec681612af8edf1038fdeefd23369372cd18c1699bc6ffb0bc3c5d5f68fa76`|
|bsp_qspi.h|`ff49f205443a12dc604cf04b9da1588d8e68231de48cc887a39da1da731aac76`|
|bsp_qspi_hal_config.h|`4254e1e7f864748e923422da10b40e639f2529e967877adc013789146368afed`|

|事实|源码依据|对 BootStorage 的约束|
|---|---|---|
|容量 16 MiB、256 B 页、4096 B 扇区、预期 JEDEC EF4018|`bsp_qspi.h:7–12`|地址为 W25Q128 内部偏移；不能使用 0x90000000 映射指针|
|私有 HAL 句柄、静态缓冲、每次公共操作原子取放操作权|`bsp_qspi.c:26–32,57–75,620–623`|复用同一 BSP，不复制驱动、不暴露句柄、不另建 HAL 状态机|
|无 FreeRTOS 头文件或调度器 API|`bsp_qspi.c:1–5`、`bsp_qspi.h:4–5`|裸机 Boot 可以复用；“线程模式”不等于必须运行 RTOS|
|要求 IPSR=0、PRIMASK/FAULTMASK=0；TIM6 CEN/UIE/NVIC 已启用；BASEPRI 不能屏蔽 TIM6|`bsp_qspi.c:45–54`|Boot 必须先建立可运行的 TIM6 HAL Tick，不能全程关中断后调用|
|取放锁只短暂屏蔽 PRIMASK，不跨 HAL 等待|`bsp_qspi.c:57–75`|上层跨调用事务预约不能持 critical section 等待总事务|
|Init 首次 HAL 默认超时 5000 ms，整体预算 5200 ms|`bsp_qspi.c:9–12,333–380,383–463`|初始化应为独立显式准备；不能承诺 100 ms 内结束 Init|
|Read/Write 每次预算 1..60000 ms，读以 256 B 分段、共享本次期限|`bsp_qspi.h:9,12,183–195`；`.c:625–631,814–874,973–999`|BootStorage 的整包总期限还须跨所有 BSP 调用保持；每段只传剩余预算|
|Program 先验完整请求为 FF，再按不跨页片段 02h 编程、BUSY 等待、逐字节验读|`bsp_qspi.c:1248–1317`|StageWrite 不能用 Program 覆盖既有非 FF 内容；失败 completed 只代表已确认前缀|
|Erase 只接受完整对齐 4 KiB，先比较完整 backup，再 06/20、等待并验全 FF|`bsp_qspi.c:958–983,1319–1364`|旧擦除接口不能略过备份、仅凭命令返回成功认定擦除完成|
|旧 public 写策略为不可变 `{0,0}`|`bsp_qspi.c:18–24,979–983,1313–1317,1359–1364`|现有 public Program/Erase 不能完成产品暂存；有效参数仍应被拒绝且不发 WREN|

### 时钟与硬件所有权

`QSPI_TARGET_HZ=120000000`（`.c:7–8`）是分频目标上限。实际公式为 `div=ceil(HCLK/120MHz)`、`prescaler=div-1`、`serial=HCLK/div`（`:151–162`），并不是对所有 HCLK 强制得到恰好 120 MHz。当前 main 的 HSI/PLL/AHB 配方（`CM7/Core/Src/main.c:245–276`）对应 SYSCLK 480 MHz、HCLK 240 MHz，才得到分频 1、串行 120 MHz。Boot 若停留在复位 HSI 配方，必须记录实际读回值，不能把较低频率称作 120 MHz 通过。

BSP 只选择 D1HCLK mux，不重配共享 PLL；取得资源前拒绝已开启的 QUADSPI（`.c:148–188`）。PF6/7/10 为 AF9，PF8/9、PG6 为 AF10；读回包括 GPIO、mux、HCLK、CR/DCR、half-cycle SSHIFT、DMA/IRQ/映射模式及 BUSY（`:134–145,201–212,633–637`）。M7 Boot 应复用经过独立审核的时钟配方，显式初始化，M4 gate 尚未释放时完成共享 RCC/GPIO 准备。

清理只操作本模块占用的 QSPI 与所属引脚位，恢复原 mux；不会复位整个 GPIOF/G。GPIOF/G 时钟保持开启，不宣称恢复所有全局 RCC 原值。只有 Abort/DeInit、控制器停止、引脚/mux 读回和门关闭都成立，才释放 `s_owned`（`:224–318`）。清理失败必须保留所有权。跳转前须在 Tick/IRQ 仍合法时先完成 BSP DeInit，再做全局 IRQ/Tick/Cache 跳转清理，不能倒序。

当前 TIM6 实现可直接复用 `CM7/Platform/Time/platform_hal_timebase.c:9–54`，仅依赖 HAL，优先级固定为 4；FreeRTOS 阈值为 `5<<4`（`CM7/Platform/RTOS/FreeRTOSConfig.h:47–52`）。因此 BASEPRI=0x50 时 BSP 仍可能接受调用，但调度已经受屏蔽，上层仍不得在长 critical section 内调用。内部 Flash 擦写期间，Boot 的 Tick ISR/必要执行路径也必须保持可执行；Tick 域预算不自动证明同 Bank 停取指时的墙钟有界。

### 故障与恢复不能绕过

Read 仅在已确认接收完整且 HAL/寄存器状态有效后复制有效前缀；参数错误不触碰事务寄存器（`.c:640–711,814–874`）。Read 故障先保存首错、锁存 FAULT，再清理（`:730–758`）。Write 保留 WREN/修改尝试、完成未知、已确认范围和独立 cleanup；Abort 只清 MCU，不停止 Flash 内部操作（`:1005–1060`）。跨页完成前缀后下一页 WEL=0 仍锁存部分完成故障（`:1214–1220`）。

DeInit 不清 FAULT。Recover 只能显式调用；任何 WREN、修改命令可能发出或完成未知均返回 NOT_SUPPORTED（`:491–546`）。纯读取恢复还要 Tick 活性、资源清理、JEDEC、BUSY/SUS/WEL 全部核验。固定 100000 次 Tick 探测只是有界 CPU 检查，不是通用墙钟定时器（`:481–489`）。BootStorage 不自动 Init/Recover/Reset 重试，更不能通过芯片 Reset、写状态寄存器或自动解保护消除未知结果。QSPI 不可用时优先保留并启动独立有效的内部 CONFIRMED；不能为读取暂存失败去格式化 Flash。

驱动没有 SDRAM 或动态分配依赖，256 B 缓冲与诊断为静态对象。Boot 目标应把这些 BSS 和自身的有界包缓冲放在已配置的内部 SRAM，并以实际 Map/栈审计确认；不能为了使用此 BSP 引入 FMC/SDRAM 或启动整个 Application Framework。

## 持久备份与 discardable staging：必须区分的设计差异

**事实：** `bsp_qspi.h:197–200` 明确要求调用者持久化保存当前完整扇区副本。`.c:1336–1338` 只能逐字节检查传入内容是否等于当前 4096 B，不能证明它已持久化。RAM 副本、另一份可启动固件或上一代配置，都不等于待擦扇区的持久 preimage。全部当前生产调用者扫描结果只有 BSP 自身定义，没有产品调用者已经解决该契约。

**建议：** 保持旧 public API、参数、诊断布局与 `{0,0}` 默认路径完全不变。增加 BootStorage 专用私有头和固定编译期产品窗口，复用现有私有 Program/Erase 引擎：

- `BSP_QSPI_StageProgram(offset, data, bytes, timeout, diagnostics)`：只把受限 offset 转为固定 staging 物理地址，沿用页前置检查和故障契约。
- `BSP_QSPI_StageEraseDiscardable(offset, timeout, diagnostics)`：单独命名、单独诊断授权类型，只能丢弃已正式退休的 staging 内容；不调用旧 Erase 时冒充“已经持久备份”。复用相同保护/WEL/BUSY/验读与首错机制，旧带 backup 分支不能改义。
- 新私有 policy 仅编译于获批 Boot/App A/B 产品目标；边界、4 KiB 对齐、与保护区不重叠均编译期核验。没有 public 任意地址 Setter、全局解锁或 HAL 逃生接口。普通 legacy 调用仍不能因此获得写权。

窗口是 BSP 的边界职责，以下业务证明属于 BootStorage/BootMetadata，不能塞进硬件驱动或由随意传入的 bool 取代：

1. 当前内部 CONFIRMED **配对映像**已完整校验、可不依赖 QSPI 独立启动，且本轮不会擦改它。
2. 旧 staging transaction/request 已通过掉电安全元数据明确作废；正在安装、尚未确定完成或仍被引用的包不能直接丢弃。
3. 当前布局拥有该 staging 区，操作位于该单一事务且调用者身份/预约仍有效。
4. 这些事实通过后才建立私有 discard lease；StageFinish/RequestUpdate 或失败即撤销。不能开放由普通调用者填任意地址/任意 lease 的 public API。

源码调用者白名单须限制新 BSP 产品接口仅由 BootStorage 适配器使用；业务通过 StageBegin/Write/Finish/RequestUpdate。若产品希望保存旧 staging 内容，必须真正提供持久备份机制，不能使用 discardable 路径。当前只有设计差异，没有实施或硬件批准。

## 16 MiB 地址空间：保护事实与候选

|范围（结束不包含）|当前结论|
|---|---|
|`[0x00000000,0x00800000)`|未知原有业务/内容，保留，不自动视为空闲|
|`[0x00800000,0x00F00000)`|7 MiB staging **软件设计候选**；未分配实板擦写权，内部 header/commit/payload 分界还需统一 Memory Layout 固定|
|`[0x00F00000,0x01000000)`|顶部 1 MiB 保守保护，避免覆盖历史和未来配置设计|
|`[0x00FFE000,0x00FFF000)`|H1 邻接证据/H2 只读参考扇区，不给 Boot 写权|
|`[0x00FFF000,0x01000000)`|H1 历史擦写及恢复扇区，不给 Boot 写权|

历史来源固定为 `3a5c942dfd1420788102b11cc5271b188f319bf2` 的 `Docs/QSPI/Q1_3_H1_Backup120.md`、`Q1_4_H2_Admission.md`。它们记录 `[0x00FFE000,0x01000000)` 两扇区用途，并不能授权其他范围。配置设计补充读取固定提交 `147b542c038f92caf5ded904db0bd61d087e8cfb`：`Docs/QSPI/Configuration/StorageProtocol.md:3–7,45–54` 仅用两个独立 4 KiB **符号地址**，没有合法实装分配；`Design.md:57–64` 明确未知权属/持久备份问题。该支线文档不等于当前集成分支已安装产品配置功能。

配置协议文档 SHA 为 `18aa315f8818700c9b943f16bf3f31d5b0eb9e23b7add951ac1402a1824d0aa5`，设计文档 SHA 为 `05a5c027e8af75321590002c5b1983e42c268c5ba8d69bae904fc1d03163d168`。这里的顶部 1 MiB 是保守设计保护，不宣称已找到实际配置地址；未来实际分配仍须独立统一审核。

## Stage API 的复用流程建议

`BootStorage_Init` 显式调用 BSP Init/GetId/ReadStatus，验证实际时钟和 BUSY/SUS/WEL；容量取 BSP 常量，产品容量仅返回受限 staging 可用字节。Read 使用 0x0B 为首选参考路径，必要的 0x6B 只在 QE 合格时使用；120 MHz 下不能调用 0x03。Sync 仅验证有界空闲/状态，不增加异步队列或 Flash Reset。

|接口|必须完成的工作|禁止的隐式行为|
|---|---|---|
|StageBegin|验证大小/事务身份/固定区域、独立 CONFIRMED、旧 request 退休和调用者；建立一次预约及总期限|自动覆盖未知业务、擦整片、把旧包仍有效当作可丢弃|
|StageWrite|严格连续 offset、有界数据段；首次使用的扇区按独立 discardable 契约擦除；BSP Program 返回及确认范围复核|乱序、跳洞、每段重获无限预算、HAL 失败后自动重试|
|StageFinish|读回完整包并验证 CRC/SHA/Manifest/映像地址及配对；最后单独写完整提交记录，再重读核验|未收全就提交；同一已编程页反复修改有效位|
|RequestUpdate|只接受已提交、同 transaction 且完整核验的包；持久写更新请求后核验，随后受控 Reset|仅靠 RAM 标志授权升级；请求结果未知时自动重写|

完整包期限与 BSP 每次不超过 60000 ms 的期限分层；分段始终用剩余预算。BSP 内部 busy 限额当前为 Program 20 ms、Sector 500 ms（`.c:947–948`），另有独立 cleanup 时间，不把“本次 deadline”与清理耗时混为绝对墙钟保证。应用运行期不能一次同步擦完数百扇区而饿死 Control/IPC；应在业务已经证实静止后以有界片段推进，或复位到裸 Boot 后执行。

## 后续软件门禁与未验证项

必须验证 legacy gate 始终拒绝、新窗口两端/溢出/对齐、无 CONFIRMED/旧 request 未退休不发 WREN、全包部分写入、commit 撕裂、UNKNOWN 保留、Recover 限制、超时回绕及断电重启不选择未提交包。Mock 应绑定实际 BSP 执行路径，不直接改内部 fault 状态制造通过。

供电、实装器件、原始数据完整备份、分区真实用途、120 MHz 波形、TIM6 板上活性、无 RTOS 时的真实 HAL 事务均为 NOT_VERIFIED/NOT_RUN。只可按用户授权作为 `ASSUMED_PASS_FOR_DEVELOPMENT` 的依赖准备软件；不能写成硬件 PASS。上述 BSP 扩展是明确可实现的产品契约差异，不是现有接口已经具备写能力的结论。
