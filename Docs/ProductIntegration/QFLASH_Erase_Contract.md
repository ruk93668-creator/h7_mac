# QFLASH-MAP-0 擦除契约与授权边界

`DESIGN_ONLY / NO_NEW_WRITE_PERMISSION`

冻结审计输入为 `9623a7bd6dc632da7468864dadf914b534f8aab6`。候选分区和未来写入策略待审批，实板状态为 `NOT_RUN`。

## 1. 当前接口的备份职责

当前公开函数签名如下。

```c
SysResult_t BSP_QSPI_Program(uint32_t address, const void *buffer, uint32_t size,
    uint32_t timeout_ms, BspQspiWriteDiagnostics_t *diagnostics);
SysResult_t BSP_QSPI_EraseSector(uint32_t address, const void *backup, uint32_t backup_size,
    uint32_t timeout_ms, BspQspiWriteDiagnostics_t *diagnostics);
```

`backup` 是本次目标**当前内容**的完整 4 KiB、独占有效 RAM 副本。调用者同时负责让同一批原字节已存在于独立可恢复的持久介质。现有接口没有持久 proof 参数，没有检查文件落盘、备份存储身份、日志提交或保存期限，也没有自动保存备份。

| 当前实际行为 | 精确源码依据 | 不能扩大的结论 |
| --- | --- | --- |
| 所有公共 Program/Erase 走 `{0U,0U}` 固定策略 | [bsp_qspi.c:64](../../CM7/BSP/QSPI/bsp_qspi.c#L64)、[bsp_qspi.c:1652](../../CM7/BSP/QSPI/bsp_qspi.c#L1652)、[bsp_qspi.c:1708](../../CM7/BSP/QSPI/bsp_qspi.c#L1708) | 目前没有产品可擦写地址 |
| 地址、长度、预算、对齐和窗口在 HAL 前校验 | [bsp_qspi.c:1237](../../CM7/BSP/QSPI/bsp_qspi.c#L1237) | 不是授权调用者身份认证，也不是芯片硬保护 |
| 读取 SR1/SR2/SR3，拒绝 BUSY、WEL、SUS、BP/CMP/WPS | [bsp_qspi.c:1362](../../CM7/BSP/QSPI/bsp_qspi.c#L1362)、[bsp_qspi.c:1394](../../CM7/BSP/QSPI/bsp_qspi.c#L1394) | 保守拒绝没有证明精确分区已受独立硬件保护；不解保护、不改状态寄存器 |
| 擦除前完整比较当前目标与 RAM `backup` | [bsp_qspi.c:1679](../../CM7/BSP/QSPI/bsp_qspi.c#L1679) | 比较成功不能证明副本在掉电后仍存在 |
| WREN、WEL 核对、`0x20`、BUSY 轮询和完整 FF 核验 | [bsp_qspi.c:1682](../../CM7/BSP/QSPI/bsp_qspi.c#L1682) | HAL Command 成功不等于 Flash 内部擦除完成 |
| 当前擦除 BUSY 上限/预留为 500 ms，单次总预算不超过 60,000 ms | [bsp_qspi.c:1214](../../CM7/BSP/QSPI/bsp_qspi.c#L1214)、[bsp_qspi.c:1668](../../CM7/BSP/QSPI/bsp_qspi.c#L1668)、[bsp_qspi.h:18](../../CM7/BSP/QSPI/bsp_qspi.h#L18) | 本文不重新批准器件最大时序，也不延长/重置现有预算 |
| Program 先完整验证请求范围为 FF，再拆页和逐页验读 | [bsp_qspi.c:1614](../../CM7/BSP/QSPI/bsp_qspi.c#L1614) | 不能盲目覆盖非 FF 数据；不能只预检第一页面 |
| 写失败保留首错、已确认前缀和清理结果 | [bsp_qspi.c:1280](../../CM7/BSP/QSPI/bsp_qspi.c#L1280) | Abort 只停止 MCU 事务，不能证明 Flash 内部操作已取消 |
| 有写风险时显式 Recover 拒绝 | [bsp_qspi.c:782](../../CM7/BSP/QSPI/bsp_qspi.c#L782) | JEDEC 可读、重新上电或再次 Init 不构成解除未知写状态的证明 |

头文件 [bsp_qspi.h:260](../../CM7/BSP/QSPI/bsp_qspi.h#L260) 已明确调用方的持久备份职责。本轮不能静默把它改成“只要求 RAM 比较”，也不能把另一有效配置槽当作该扇区原字节的替代品。

## 2. 已审计调用链及历史边界

当前 `CM7/CM4/Common/Tests` 的 C/H 扫描没有发现产品调用 `BSP_QSPI_Program/EraseSector` 的实现；公共定义和声明位于 BSP。Configuration 使用逻辑后端函数指针，不直达 HAL。

| 路径/版本 | 已核对位置 | 含义 |
| --- | --- | --- |
| 当前 `CM7/Service/Configuration/config_manager.h` | 29、37 | 只暴露逻辑槽；后端必须满足现有完整持久备份契约 |
| 当前 `config_manager.c` | 296、315、325、326 | 扫描两槽，选非当前槽，把当前 4 KiB RAM 交后端擦除；没有持久日志写入 |
| 当前 `config_manager.c` | 343、348、362、368、387 | 正文/独立 Commit/完整验读；失败锁住保存，不覆盖原首错 |
| 当前 `CM7/ApplicationV3/Core/product_configuration.c` | 35、55 | COMMIT 不开放；初始化后端为 NULL，保留默认/RAM 暂存 |
| 历史 `147b542c:Tests/QspiFlashQ1/hardware/qspi_h1.inc` | 130、264、267、270 | 测试私有 `s_h1_policy`；擦除传 `input->current`，恢复原数据另用 `input->original`，不能迁移为产品授权 |
| 历史同提交 `Tests/QspiFlashQ1/write_test.c` | 200、214 | 默认写拒绝与 Mock 私有策略；不是合法产品写窗口 |
| 历史同提交 `recovery_test.c` | 138、260、378 | Mock 故障路径；没有实物持久备份证明 |
| 历史同提交 `q13_hal_gate.c` | 12 | 默认拒绝门禁的真实 HAL 链接入口，不是可擦写产品入口 |
| 历史同提交 `h2/build.py` | 144、145 | H2 构建排除修改命令路径；H2 验收不能授权产品写入 |

完整历史提交为 `147b542c038f92caf5ded904db0bd61d087e8cfb`；它的文档和测试只能以此版本引用，不改变原始资产。历史 H2 结果 `Docs/QSPI/Q1_4_H2_4_RecoveryResult.md:15–20` 只证明单次只读故障恢复，恢复前后 `FFE000–FFFFFF` 未变；没有覆盖未知写完成、断电或通用产品备份。

## 3. 未来调用者必须同时满足的前置条件

以下为物理后端后续准入条件，当前没有已经获准的实现：

1. **归属**：布局版本、板卡登记、目标物理扇区及具名 owner 一致；用户已确认当前内容用途及处置范围。任何一项未知都不能写。
2. **精确授权**：授权由不可变构建策略和固定业务入口决定；普通业务调用者不得靠传地址、运行期 Setter 或更换 owner 数字解锁。当前公共 `{0,0}` 不变。
3. **完整范围**：擦除必须 4 KiB 对齐、长度恰好 4096；编程完整请求必须落在同一精确授权区，验证 `size <= end - address` 防溢出。两个相邻槽不能合成一个通配窗口，跨 A/B、Metadata 或 H1/H2 一律拒绝。
4. **合法上下文**：普通线程、HAL Tick 持续有效、PRIMASK/BASEPRI/异常上下文符合既有要求；上层确保 GPIO/RCC 与 CM4 初始化串行。不得靠长期关中断包住擦除。
5. **业务静止和事务占用**：固定 Control/启动入口的真实静止证明成立，覆盖备份→再次核对→擦除→正文→Commit→验读的所有调用。BSP 单 API 操作权不能防止两个上层事务交错。
6. **持久原件**：目标当前完整 4 KiB 已保存到不包含目标自身的持久位置，描述/身份/数据校验及提交有效，且独立重读逐字节相等；只保存 CRC、统计、全 FF 判断或 RAM 都不够。
7. **容量**：先预留本次完整事务所需的备份、提交、失败事件及必要恢复空间。未批准回收、池满、未知记录或无法完整预留时，在目标 WREN 前停止。
8. **控制器和芯片状态**：READY、无 FAULT、BUSY/WEL/SUS 符合契约，保护位可接受；不自动改保护位、降级保护策略或复位 Flash。
9. **总期限**：从顶层事务起点计算剩余时间，所有备份、擦除、页写、重读和提交共享预算；每个 BSP 调用只拿剩余值，不能每页或每步重获无限预算。剩余时间不够安全阶段就不进入该阶段。
10. **完成证明**：返回值、首错、HAL 状态、cleanup、completed、控制器/Flash 状态及最终全量数据均符合预期。任何未知结果不发布成功，不自动补做原事务。

第 6 项由未来上层备份协调器验证，当前 BSP 无法自证。若后续要求在 BSP 边界强制验证不透明持久 proof，必须单独评审新增私有接口及生命周期；不能无声改变既有公开函数含义。

## 4. 候选权限矩阵

所有行目前都是设计边界，**实际运行权限仍为全拒绝**。

| 固定调用路径 | 允许建议 | 禁止范围/附加条件 |
| --- | --- | --- |
| 配置逻辑后端 | 单次仅 Config A `[0xFFC000,0xFFD000)` 或 B `[0xFFD000,0xFFE000)` | 不传通用物理地址；不能擦当前有效槽；每槽独立备份 |
| 原字节备份协调器 | 经批准的 `J_BASE/J_BYTES` 内已分配记录 | 不获得整个 `[0x200000,0xFFB000)` 通配权限；首次不得格式化；避开旧 `[0x800000,0xF00000)` |
| 暂停 Boot 的未来载荷入口 | 经批准包身份和边界内的 `[0x000000,0x200000)` 子范围 | 不恢复本轮开发；内部 A/B 元数据才是启动权威；全量备份容量须另审 |
| 暂停 Boot 的未来请求入口 | 单独 `[0xFFB000,0xFFC000)` | 仅包提交/请求；不能因它是“元数据”就忽略原件与回收契约 |
| 恢复入口 | 一次批准的精确目标扇区及明确旧记录 | 恢复也要保存当前 preimage；不凭旧备份获得任意写权限 |
| H1/H2/历史诊断 | 只读 `[0xFFE000,0x1000000)` | 产品、备份、GC、Boot、恢复全路径禁止修改 |

上述白名单是软件资源边界；不是防恶意 C 代码的安全隔离。BP/CMP/WPS 当前仅保守拒绝不熟悉的保护组合，不解保护，也未证明该候选分区图可由器件保护位逐区独立强制执行。硬件保护能力及实物配置均保持 `NOT_VERIFIED`。

## 5. 回收与自举不能隐含放宽契约

详细流程见 [QFLASH_Backup_Recovery_Design.md](QFLASH_Backup_Recovery_Design.md)。准入分三种，不能混用：

| 模式 | 可以做什么 | 必须停止的条件 |
| --- | --- | --- |
| 默认严格追加 | 只编程已验证全 FF 的备份空间；目标擦除前提交完整 preimage | 没空白空间就停止；不擦 journal，不自动创建空池 |
| 严格维护 | 待擦 journal 每个扇区的原始字节先导出、独立持久归档并核对，再单独批准维护 | 只有摘要、RAM、未落盘文件或不确定身份时停止 |
| 待批准的受限回收例外 | 双 arena 完整复制 live set，提交新检查点后，按明确保留规则处置完全被替代的控制元数据及 RETIRED scratch | 例外尚未批准、唯一原件、baseline/未决/Boot 依赖仍在、检查点不完整、FAULT/UNKNOWN 时停止 |

第三种不能装作“RAM 就是持久备份”调用普通接口；必须显式定义审核过的私有回收路径和精确池身份，保留普通目标的完整备份要求。没有该批准则只实施第一种，接受有限保存次数。任何恢复原件、Config、Boot 载荷/请求扇区或 H1/H2 都不能自动套用 journal 元数据例外。

## 6. 已知完成、部分完成和未知完成

| 场景 | 必须保留的事实 | 后续动作 |
| --- | --- | --- |
| 参数/窗口拒绝，未发 WREN | 无硬件修改历史 | 返回原错误，不错误锁硬件 FAULT |
| WREN 成功且有效读回 BUSY=0/WEL=0，整次 API 无修改历史 | `SYS_ERR_PROTOCOL`，没有修改命令 | 现有受限 READY 例外保留；不能扩大为所有 WREN 失败 |
| 前页已修改，本页 WEL=0 | 已确认前缀保留；可能 `completion_unknown=0` 但整次事务部分失败 | FAULT；不能把失败新事务当作未写历史 |
| WREN 后状态读取错误、短收或 HAL 错误 | WREN 风险仍在 | 保守 FAULT，Recover 不恢复写资格 |
| Program/Erase 可能已发送，BUSY/收尾结果未知 | 原件、INTENT、首错、清理错、已确认范围 | FAULT/UNKNOWN；不重试、不 Flash Reset、不自动 Init |
| Flash 确认空闲但验读不一致 | 已知空闲不等于数据正确 | 保留故障，独立恢复评审，不自动再次擦写 |
| 单纯读取故障，无 WREN/修改历史 | 保留原始故障 | 只有现有显式 Recover 的全部条件满足才可恢复；不扩大 H2 已验场景 |

当前受限 WEL 例外及跨页修正在 [bsp_qspi.c:1531](../../CM7/BSP/QSPI/bsp_qspi.c#L1531)；风险在 HAL 调用前记录，[bsp_qspi.c:1482](../../CM7/BSP/QSPI/bsp_qspi.c#L1482)。上层持久状态须记录这些差异，不把所有错误都标成“未写”或“完成未知”。MCU 复位会丢失 RAM 故障快照，不能声称 BSP 已跨复位持久保存故障；后续必须由已提交日志和只读核对阻止新事务，不能启动时无条件清表。

BSP 锁存 FAULT 时停止追加日志，保留在目标 WREN 前提交的 INTENT 和原件。RAM 诊断用于现场导出。复位后若发现 INTENT 缺少可信终结，按未决事务处理，先阻止新写入。 [持久记录和恢复](QFLASH_Backup_Recovery_Design.md)

## 7. 物理恢复的特殊准入

设旧恢复原件为 `R_old`，当前被部分擦写的目标为 `T_now`。若 `R_old != T_now`，`R_old` 不能作为 `EraseSector()` 的当前 preimage：现有源码会比较失败，绕过比较则违反契约。

正确方案为：另存并提交 `R_now=T_now`，保留 `R_old`；单独批准目标的恢复；用 `R_now` 满足当前擦除前置条件，擦除后编程 `R_old`，最终逐字节比较。两份记录不得相互覆盖，恢复前先预留容量。若 T_now 已全 FF，允许计划避免擦除，但仍需真实读取、原件身份及编程授权。已处于写风险 FAULT/UNKNOWN 时此流程也不能直接执行，必须先提交专门的安全处置方案。

配置逻辑回退通常只需使用旧有效槽，不需要上述物理过程。独立旧槽可以保持业务可用，但不能替代待擦目标原字节的持久备份。

## 8. 本轮验证范围与后续交付门槛

本轮验证仅为文件内容、调用点、行号、原字节 SHA-256 和候选容量算术的只读审核。没有运行旧/新测试、构建、烧录或 Flash 命令，所有新增持久后端/GC/恢复能力均 `NOT_IMPLEMENTED / NOT_RUN`。

实施前必须独立批准：精确子池/内容处置，原字节保留期限，严格有限或回收例外的选择，调用者与事务身份，持久 proof 的接口边界，以及恢复/维护授权。后续软件验收必须包含完整 4 KiB 原字节、擦除/编程切点、日志自身掉电、空间耗尽、错误身份、恢复前另存当前内容、跨分区拒绝和既有 BSP 故障回归；不能用一轮成功或两路 CRC 相同代替这些证明。

## 9. 本次审计源身份

下列为当前实际读取文件的原字节 SHA-256，不是构建产物或实板数据；用于绑定本报告事实。历史文件以第 2 节完整 Git 提交和路径绑定，未搬运、改写或覆盖历史证据。

| 文件 | SHA-256 |
| --- | --- |
| `CM7/BSP/QSPI/bsp_qspi.c` | `9e0146047510769d4f49b6f0196c4c590d9524d121329f15de133aff55b6b8f3` |
| `CM7/BSP/QSPI/bsp_qspi.h` | `1173bd234981e5d991b63d6bfab4395e6ab4a54e644d34433e38ab38518e14af` |
| `CM7/Service/Configuration/config_manager.c` | `07acb6172d5bebf9c59c0a841924b49f66c22c2fc9af25fe9c3c0c3a02869031` |
| `CM7/Service/Configuration/config_manager.h` | `e0559606f456d1984ae071b6f6109e24109f0a280648c4424b3d1ab485515500` |
| `CM7/Service/Configuration/config_model.c` | `a7bc3952d14c130906e17ec2f506982b4ad20c85c244c5675626a2ab9f525257` |
| `CM7/ApplicationV3/Core/product_configuration.c` | `afdc99066a0771ae1b83e2628408e32f941525851e8af96c6c96a2fc3a31a424` |
