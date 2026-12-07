# BL0 — 实际内存、镜像与链接审计

状态：`DESIGN_FEASIBLE / NEW_TARGET_BUILD_PENDING / HARDWARE_NOT_VERIFIED`。本文只记录审计和候选预算；没有修改生产源码或 Keil，没有读取本轮板卡或 Option Bytes，没有下载。

## 输入和证据

- 软件输入：QSPI P6 最终提交 `745e73cbcf93aeb4e68d0bd4180228e9a5a05006`；已用本工作树 `git rev-parse HEAD` 核对，不能把 P6 的 BLOCKED 等价审计改称 PASS。
- 既有镜像：`Docs/QSPI/TIR_P3_BuildReport.json` 中 candidate JPEG、Raw、CM4 的原始本机 Run。AXF、MAP 均重新按报告 SHA256 读取验证；解析结果保存在本工作树忽略的 `output/BL0/image_audit.json`。
- 工程实参：`MDK-ARM/h7_mac.uvprojx` 的 Device 为 `STM32H747XIHx:CM7/CM4`。这是编译配置证据，不替代芯片丝印、Flash-size register、DBGMCU ID 和 OB 的现场读取。
- [DS12930 Rev 3](https://www.st.com/resource/en/datasheet/stm32h747xi.pdf)、[RM0399 Rev 5 表14，页162](https://www.st.com/content/ccc/resource/technical/document/reference_manual/group0/82/40/1a/07/c9/16/40/35/DM00176879/files/DM00176879.pdf/jcr%3Acontent/translations/en.DM00176879.pdf#page=162) 对应 xI 的 2 MiB；表15的 xG 1 MiB 不能用于本分区。标准地址图为两组各八个128 KiB扇区；Flash word 为32 B，并带ECC。现场是否确为xI、实际映射和保护配置仍 `NOT_VERIFIED`。

## 原始镜像实测

|项目|CM7 JPEG / Raw|CM4|
|---|---:|---:|
|Code（含 literal data）|217806 B|41578 B|
|RO Data|6214 B|20474 B|
|RW Data，运行期未压缩|1640 B|1040 B|
|ZI Data，含独立UNINIT资源|233764 B|3712 B|
|RAM合计|235404 B|4752 B|
|压缩后ROM中的RW存储|576 B|48 B|
|实际PT_LOAD/HEX字节|224596 B|62100 B|
|MAP未压缩Load Region size|225660 B (`0x3717C`)|63092 B (`0xF674`)|
|原始向量基址|`0x08000000`|`0x08100000`|
|向量表长度|664 B|664 B|
|向量首字MSP|`0x20014C40`|`0x10001150`|
|向量第二字，实际Reset_Handler|`0x0800046D`|`0x08100379`|
|ELF e_entry（__main，不能代替复位向量）|`0x08000299`|`0x08100299`|
|启动MSP区静态Stack_Mem|4096 B|1024 B|
|链接器已知callgraph最大值|1320 B + Unknown|852 B + Unknown|

这些数字不是新 Bootloader/A/B 构建结果。不能用压缩前后大小差额作可用区，也不能把调试AXF文件的4 MiB级尺寸当作Flash载荷。链接器的 Unknown 和各任务实际栈水位没有被证明消失。

|镜像|AXF SHA256|MAP SHA256|
|---|---|---|
|CM7 JPEG|`c39ffab17d769e092480b3b1d1091b6716d1780968646d6c438ef39f549e0828`|`8e8db7f3b03571c128ee3d8e61ed88219a7ba18a38f8f83a8725ba88fdc23eca`|
|CM7 Raw|`8e8e7c3c489e6cfce8a3b6b34157c2965f4e05a3510eaa38e36c201c8b15b86f`|`efdce2ae294bad123bcf5162deb74461f09d7f349b53a3bebd8c7788b602334f`|
|CM4|`f716939ed267168a2b2b8bb589e49e7d07d225999a508063c274018a289a1c8b`|`b994c34766909e79cc3538f2bdb80ca425b1359421cd431f1a59cce45a16ff10`|

CM7原正式Target的CreateHexFile为0；P6的HEX是已记录fromelf转换结果。CM4原Keil HEX存在。Bootloader新Targets要显式生成自身HEX，不能据此覆盖旧产物。

## 当前Scatter和RAM所有权

实际启用的是 `MDK-ARM/h7_mac_CM7_custom.sct:1`、`h7_mac_CM4_custom.sct:1`，不是同目录生成的 flash/sram 模板。两者当前分别允许整Bank 1 MiB RO，尚未保护Boot/Meta空间。

|执行窗口，结束不含|当前责任和约束|
|---|---|
|CM7 `0x20000000–0x2001FFC0`|DTCM一般RW/ZI；现使用`0x14C40`，Boot可临时独占，跳转后由应用CRT重新初始化|
|`0x2001FFC0–0x20020000`|64 B MDIO故障保留窗口，应用已使用44 B；不放Boot handoff|
|`0x24000000–0x24008000`|32 KiB SDMMC DMA UNINIT；不作Boot载荷缓冲|
|`0x24010000–0x24020000`|Ethernet CPU区，当前`0xA8E0`；不重分配|
|`0x24020000–0x2402F000`|Network JPEG UNINIT；不重分配|
|`0x24078000–0x24080000`|Ethernet DMA保留；现`0x3100`|
|CM4 `0x10000000–0x10048000`|D2 SRAM别名，现RW区`0x1150`；新配对应用保持原RAM分布|
|`0x38000000–0x38001000`|两核`.shared`，实际`g_ipc`320 B，IPC应用状态ABI仍80 B；CM7 MPU Region1已为shareable、不可缓存、XN|
|外部SDRAM|Camera七缓冲/JPEG等业务区；Boot禁止依赖其初始化或用它保存升级事务|

现有 MPU 来源：`CM7/Core/Src/main.c:288–328`；IPC首4 KiB属性在314–322，SDRAM在78–99，Ethernet在`eth_memory_configure()`建立。Boot不能套用业务MPU后假设所有RAM可执行。

## 外设和启动资源

|资源|已核验源码事实|Boot集成边界|
|---|---|---|
|QSPI引脚|`bsp_qspi.c:13–14,140–145,180–186`：PF6/PF7/PF10 AF9，PF8/PF9 AF10，PG6 AF10|只用BSP的六针快照/恢复，不复位整个GPIOF/G；这不是本轮PCB重新核验|
|QSPI时钟|`bsp_qspi.c:136–174`：D1HCLK，保存/恢复原mux；不重新配置PLL|Boot必须先取得控制器所有权，结束后DeInit/读回；应用不继承Boot私有句柄|
|应用时钟|`CM7/Core/Src/main.c:245–276`：HSI64 MHz，M=4/N=60/P=2，SYSCLK=480 MHz、AHB=/2；QSPI目标120 MHz|这些是配方推导值，不是板上实测。Boot使用独立可验证配方，交棒前让应用按自己的启动流程重建时钟|
|时间基准|`CM7/Platform/Time/platform_hal_timebase.c:28–32,47`：TIM6_DAC IRQ；QSPI检查TIM6中断/计数器及屏蔽状态|Boot需同等裸机Tick契约，不能以“没有FreeRTOS”推导HAL等待可用；Flash RAM关键路径不能依赖停住的Tick|
|Camera / USB / SD / Ethernet|DMA1_Stream0+DCMI、OTG_FS、SDMMC1 IDMA与Ethernet DMA分别归生产BSP/Platform所有|Boot不登记这些业务模块/Initcall；只清理自己实际启用的资源，不假定可破坏性复位它们|
|CM4服务|现有CM4醒后HAL_Init、Framework/OLED/I2C及IPC周期处理，见`CM4/Core/Src/main.c:100–127`|不能把旧CM4应用当成安全停车代码；新Gate不进入这些模块|
|HSEM / IPC|HSEM0是旧main启动同步；IPC `.shared`为SRAM4中的固定结构|新Gate的HOLD/READY握手限定在启动阶段，另设handoff，保留业务IPC地址/结构及80 B ABI|

资源表是源码级所有权审计。实际GPIO电平、DMA状态、时钟读回和本轮双核并行运行均未在板上验证。

**候选handoff放置：** 在已证明非缓存的原4 KiB窗口内保留`[0x38000C00,0x38001000)`。目前只有`Common/IPC/Src/ipc_shared.c`声明`.shared`，实际大小320 B。新Target将`.shared`最大值限制为`0xC00`，另列Boot handoff的UNINIT执行区，并加入链接/静态布局检查；`IPC_SHARED_BASE`、4 KiB MPU范围、IPC结构和80 B应用状态ABI不改。选择`0x38001000`会离开现有非缓存MPU，需要新的MPU/Cache契约，因此不作首选。handoff不传入IPC接口，后者将整个窗口视作共享资源、拒绝把它当普通输出缓冲（`ipc_core.c:340`）。Gate栈另占SRAM4末端的独立小窗口，不能与handoff、IPC或应用CRT清零区域重叠，地址待Gate Target链接确认。

## 新链接预算与A/B约束

优先候选见 `Flash_Partition.md`：Boot预算256 KiB（不是实测占用）；M7 A/B各512 KiB，M4 A/B各128 KiB。现有最大未压缩LR分别225660/63092 B，小于各预算，数学上可行。新代码、初始化表、ROM中RAM函数副本和健康确认代码的真实占用必须在BL1/BL6重新计算。

每个Slot必须独立链接：Application_M7_A、Application_M7_B、Application_M4_A、Application_M4_B。现有程序不是PIC，移动原二进制、改HEX高地址或只改VTOR均不成立。单个升级包可以同时装入两组paired链接变体；M7只选择非活动Slot对应的那一组，并验证版本/事务和镜像配对。不能把“用户只选一个文件”误解释为“一份绝对地址镜像能在两个Slot运行”。

新Scatter保留原RW/ZI地址和framework/device section，改变受限RO窗口，并显式声明handoff和Gate栈。Boot独立启动/Scatter、裸机、内部RAM静态缓冲；无FreeRTOS、Camera、USB、Storage、Ethernet任务。Flash关键引擎以及必要literal/超时依据应在SRAM可运行；不能只加函数属性便认定同Bank擦写安全。

[PM0253 Rev6，§2.4.4、§4.3.4](https://www.st.com/resource/en/programming_manual/pm0253-stm32f7-series-and-stm32h7-series-cortexm7-processor-programming-manual-stmicroelectronics.pdf#page=197)与[PM0214 Rev10，§2.3.4、§4.4.4](https://www.st.com/resource/en/programming_manual/pm0214-stm32-cortexm4-mcus-and-mpus-programming-manual-stmicroelectronics.pdf#page=227)规定向量/VTOR语义。针对现有664 B表，新区域采用至少1024 B对齐（本候选均扇区对齐）。跳转校验MSP对齐且位于对应允许RAM，Reset向量为Thumb且落在所选镜像代码窗口；用独立汇编最后设置CONTROL/MSP并BX，不在换栈后继续普通C调用。NVIC pending、SysTick、TIM6、Cache/MPU和DMA必须按实际启动过的资源处理；这仍需离线构建和执行证据。

## 仍待证明

新Targets/Scatter尚未构建；Boot128/256 KiB最终选择、Gate栈、RAM引擎闭合和完整启动期限待实测。现场xI容量、BOOT地址/BOOT_CM4、SWAP_BANK、RDP/WRP/PCROP/安全区、复位类型与电压均未新读，保持`NOT_VERIFIED`；不自动修改OB。容量计算目前没有构成软件架构阻塞，但不能据此放行硬件部署。
