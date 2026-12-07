# BL0 — 双核启动审计与Gate契约

状态：`PROPOSED_PROTOCOL / IMPLEMENTATION_AND_HARDWARE_NOT_VERIFIED`。本文给出可实施的状态边界，尚未把设计建议当作已执行证明。Boot由M7管理；M4只执行固定Gate和选定的M4业务镜像，不参与升级决策。

## 当前真实启动流程

1. 两个启动文件先调用`SystemInit`再进入C运行库：`MDK-ARM/startup_stm32h747xx_CM7.s`、`startup_stm32h747xx_CM4.s`。共享实现`Common/Src/system_stm32h7xx_dualcore_boot_cm4_cm7.c:182`中，CM4主要改私有SCB/FPU；CM7在194–253重置共享RCC/PLL，274–287处理FMC。不能在旧CM4业务运行时直接执行该CM7 SystemInit。
2. 原CM7 `main.c:123`无条件EnableBootCore(C2)，127等待D2 STOP；136 HAL_Init，143 SystemClock，154建立IPC；159–161用HSEM0唤醒CM4，164等D2就绪；其后才创建V3任务、Framework和调度器。
3. 原CM4 `main.c:84–94`启用HSEM时钟/通知、清CPU事件并进入D2 STOP；醒后100 HAL_Init、500 ms延时、107 Framework_InitRuntime、127持续Framework/App_Run。
4. `HAL_RCCEx_EnableBootCore()`只是设置`RCC->GCR`（HAL源3265–3268）；它不是可逆的CM4复位/重新选向量API。不能用清BOOT_C2伪装停止已运行的CM4。
5. 现有IPC位于SRAM4首4 KiB，结构320 B，应用状态80 B，CM7 MPU已为shareable/noncache；没有Boot选槽协议。现有共同SystemInit的USER_VECT_TAB_ADDRESS未启用，不能单靠新Scatter假定新VTOR自动生效。

[RM0399 Rev5 §2.7，表8/9](https://www.st.com/content/ccc/resource/technical/document/reference_manual/group0/82/40/1a/07/c9/16/40/35/DM00176879/files/DM00176879.pdf/jcr%3Acontent/translations/en.DM00176879.pdf#page=147)与[AN5557 Rev3 §3.2，页15–17](https://www.st.com/resource/en/application_note/an5557-stm32h745755-and-stm32h747757-lines-dualcore-architecture-stmicroelectronics.pdf#page=15)区分两核同时启动和M7释放被hold的M4。实际BOOT_CM4、BOOT_CM7、BCM4_ADD0、BOOT引脚和SWAP_BANK没有本轮实读，禁止假设CM4必然尚未执行指令。

## 选择：固定不可变Gate + paired M4 A/B

Gate固定在`0x08100000`，使用独立向量、专用栈和最小代码。默认同时启动时，只允许它先运行；若CM4启动被OB关闭，M7可以启用C2后启动同一Gate。**此前提要求硬件启动地址确实指向Gate，不能沿用指向旧M4业务或任意地址的OB。** 部署前人工核查，软件不得自动写OB。

Gate不调用App入口、Framework、HAL_Init、PLL配置、GPIO业务、DMA、QSPI或Metadata。可复用当前ST HSEM/PWR等待机制的最小实现；必要的HSEM时钟位与PWR D2 STOP属于明确列出的启动资源，M7要先完成Gate持有证明再改共享时钟。Gate不会接受任意跳转地址，只验证两组已冻结的M4区域、相应向量、配对身份、handoff CRC及阶段；选槽及完整镜像hash由M7完成。

“不提前运行”指**M4业务和外设初始化不提前运行**，不是声称同时启动OB下CM4没有执行任何Gate指令。若要求连Gate指令都不得执行，必须另行批准BOOT_CM4=0等硬件配置；本轮没有该授权或现场证据。

## 旧事件和保留RAM必须被拒绝

仅检查D2CKRDY=0不够：C2被hold时可能原本就是0，Enable后尚未执行Gate；仅检查保留mailbox的READY也不够。不能把旧mailbox清单或一次WFE返回视为本次启动握手。

候选协议使用以下私有状态和新鲜交互，后续实现/Mock必须逐项证明：

1. Gate每次复位的私有状态为`WAIT_HOLD`。未进入本次`HELD`前，任何保留的APP_READY/PREPARED消息都拒绝，绝不跳应用。
2. Gate清HSEM0通知标志与CPU事件，再等待通知/进入STOP；使用当前HSEM通知状态判断来源，不能把任意SEV、调试唤醒或中断当成放行。
3. M7清ACK并发布`HOLD(challenge)`，有界地发出仅用于持有握手的HSEM0探测。Gate只有处理HOLD后才把challenge缓存到私有状态，写`HOLD_ACK`并重新STOP。旧HOLD最多导致安全持有，不能发布应用资格。
4. M7必须看到已清ACK之后产生的匹配ACK、Gate私有协议对应标识及D2 STOP，并完成屏障/通知读回，才开始安装、Metadata改动或选槽。超时/异常则停止，不进入业务或擦写。ACK和STOP的先后、C2迟启动以及首次探测丢失均需测试。
5. Boot验证paired镜像后只发布`PREPARED`描述，仍不唤醒应用。Boot完成QSPI/Flash等自身资源退出后跳M7应用。
6. 新M7应用先完成自己的SystemInit、HAL/系统时钟和IPC_EarlyInit，再发布`APP_READY`并用HSEM0放行。Gate必须同时满足私有HELD、匹配challenge、合法选择/CRC、当前通知及APP_READY才跳选定M4 Reset_Handler。
7. 任意非HSEM唤醒、消息损坏、地址/代次不匹配、非法状态或重复READY不重试原事务，不执行旧M4。重新进入安全持有或请求明确的系统级失败处置。

Gate有界握手探测是幂等的启动同步，不是写事务或Recover自动重试。安装/Metadata在持有证明前始终关闭。

[PM0214 Rev10 §2.5、WFE/SEV](https://www.st.com/resource/en/programming_manual/pm0214-stm32-cortexm4-mcus-and-mpus-programming-manual-stmicroelectronics.pdf#page=48)说明WFE可能消费已存在事件立即返回，也会被其他来源唤醒。仓库HAL `stm32h7xx_hal_pwr_ex.c:943–958`在M4用SEV/WFE清本地事件，STOP实现820起配置SLEEPDEEP并执行WFE。**这些原语只证明机制可用，不单独证明整个新协议无竞争；协议状态、通知读回和实际Gate构建仍须完成。**

## 应用必须配套改变

- M7 Boot-managed启动路径跳过原`main.c:123–131`的Enable/旧STOP等待；保留并适配原SystemClock/IPC之后的放行点，不在Boot阶段先释放M4业务。否则M7 SystemInit重配共享PLL时可能已有M4业务访问RCC/外设。
- M4 Boot-managed路径跳过原`main.c:84–94`的第二次STOP。否则Gate唤醒并跳新M4后，旧main会再次STOP，M7已发出的唯一通知被错过，形成死锁。
- 原Standalone Targets可继续保留既有模板，但Boot-managed与Standalone必须是明确构建配置，不能运行时凭随机保留RAM猜测，不能让生产测试Hook进入应用。
- 四个新应用Target各自设置向量位置；Gate/Boot跳转必须取向量MSP/Reset，而不是ELF e_entry。M7设置应用VTOR后，应用SystemInit也不得把它改回旧0x08000000；M4同理。
- Gate与Boot的固定代码不随普通升级包更新；选中M4镜像与M7镜像属于同一Slot/版本/事务。只更新M7而默许旧CM4兼容，不是paired回滚。

## Cache、资源和复位边界

handoff优先保留于原非缓存MPU首4 KiB内的`[0x38000C00,0x38001000)`，与320 B IPC对象隔离；两Scatter显式UNINIT/上限约束，不改变IPC80 B ABI。每次发布使用写完payload/CRC后再发布阶段的DMB/DSB顺序；Gate读到一致快照才消费。若改用首4 KiB之外的SRAM，必须另建MPU/Cache维护证据，不能沿用现属性。

Boot本身不启动Camera DMA1_Stream0、DCMI、USB OTG_FS、SDMMC IDMA或Ethernet DMA。实际业务IRQ来源分别见BSP Camera、USB、SDMMC及Platform Time。既有QSPI要求合法线程态、PRIMASK/FAULTMASK不屏蔽、BASEPRI不屏蔽TIM6、TIM6中断与计数器运行（`bsp_qspi.c:45–54`）；因此Boot裸机不等于全程关中断。执行QSPI阶段提供独立TIM6时间基准；跳转前有界退出QSPI/TIM6，之后清本核NVIC/SysTick并清理自身启用的资源。

M7应用SystemInit会重置PLL，故Boot的QSPI资源必须先DeInit并复核，不能把配置残留交给应用。Cache/MPU由Boot自己的使用情况决定清理；不能全局复位GPIOF/G而破坏SDRAM/Camera等资源。对已运行应用请求升级只接受系统复位重入Boot，不能直接C调用Boot入口。单核复位、调试Attach不复位、Standby恢复及M4已在业务中运行不属于当前已证明启动状态；未取得Gate持有证明时安装必须拒绝。

## 证明任务与真正阻塞

BL1/BL5必须验证：保留APP_READY、保留HOLD/ACK、HSEM旧pending、非HSEM SEV、首次通知丢失、Gate迟启动、重复通知、丢包/CRC坏、C2 hold/同时启动、M4二次STOP、M7复位而M4仍运行、系统复位重新协商、两Slot全部向量/栈合法。还要证明Gate二进制没有业务入口、QSPI或共享PLL初始化可达路径。

当前没有发现容量上的必然阻塞，但Gate尚未实现/链接，以上是待实现契约。真实启动地址不符、不能安全hold正在运行的M4、Boot/Gate/应用预算超限，或协议无法证明不使用旧通知时，必须报告`BLOCKED`，不能转而假设旧M4可以复用。硬件执行、Option Bytes/Bank Swap、供电、复位与最终双核通信全为`NOT_VERIFIED/NOT_RUN`。
