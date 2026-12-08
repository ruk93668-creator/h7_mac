# QFLASH-MAP-0 擦除契约与授权边界

`DESIGN_ONLY / NO_NEW_WRITE_PERMISSION`

本轮文档输入为 `970fdb0c1f3a9f4cea7d877f122305ecea39b53c`；源码审计仍绑定其未变更的 `9623a7bd6dc632da7468864dadf914b534f8aab6`。用户已冻结 `APPEND_ONLY / NO_GC` 备份策略，并正式预留 Config A/B 精确地址。物理后端、备份子池及具体写事务尚未准入，当前公共 BSP 策略仍为 `{0,0}`。实板状态为 `NOT_RUN`。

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
6. **持久原件**：整个冻结修改集合中每个目标的当前完整 4 KiB 已保存到不包含目标自身的持久位置，描述/身份/数据校验及提交有效，且独立重读逐字节相等。集合包括 Staging 的 Program-only 扇区及按既有门禁纳入的外置 Metadata。整批原件全部完成前不能执行首个目标擦除；无擦除时也不能先 Program。只保存 CRC、统计、全 FF 判断或 RAM 都不够。
7. **容量**：完整 4 KiB preimage 固定占用 8 KiB。先预留本次完整事务所需的固定原件、当前备份、提交、失败事件及必要恢复空间。池满、未知记录、扫描失败或无法证明完整足量时，在任何备份或目标 WREN 前停止；不擦日志、不复用已完成/退役/部分写入记录。
8. **控制器和芯片状态**：READY、无 FAULT、BUSY/WEL/SUS 符合契约，保护位可接受；不自动改保护位、降级保护策略或复位 Flash。
9. **总期限**：从顶层事务起点计算剩余时间，所有备份、擦除、页写、重读和提交共享预算；每个 BSP 调用只拿剩余值，不能每页或每步重获无限预算。剩余时间不够安全阶段就不进入该阶段。
10. **完成证明**：返回值、首错、HAL 状态、cleanup、completed、控制器/Flash 状态及最终全量数据均符合预期。任何未知结果不发布成功，不自动补做原事务。

第 6 项由未来上层备份协调器验证，当前 BSP 无法自证。若后续要求在 BSP 边界强制验证不透明持久 proof，必须单独评审新增私有接口及生命周期；不能无声改变既有公开函数含义。

### 3.1 BEGIN 分类、整批原件屏障与 WRITE 边界

Staging 的预定原字节 capsule 区间为 `[0,N)`，N 须符合[暂存容量报告](Bootloader_Staging_Capacity_Report.md#4a-固定的-pc-校验和设备字节契约)的四图大小、对齐及完整长度约束。BEGIN 扫描每个与该区间相交的目标 4 KiB 扇区 S 的现有内容，但决定是否擦除时只看 `S ∩ [0,N)`：交集内存在非 FF 才选入擦除集合 E，否则是 Program-only。仅 `S \ [0,N)` 的尾部非 FF 不能触发擦除。选入 E 的扇区必须有完整 4 KiB 归属及尾部处置批准，否则拒绝，不能仅凭载荷区间权限扩大擦除。

在 BEGIN 一次冻结完整修改集合 M、擦除子集 E、精确 Program 范围、尾部处置、事务和备份映射。M 包括所有 Program-only Staging 扇区，以及已经通过既有门禁、确属本事务的外置 Metadata；不能因为 E 较小就少备份 M。先一次预留全部记录，随后完成 M 的每份完整 4 KiB 持久 preimage 和独立验读，才可开始 E 的首个目标擦除。不能边备份一个扇区边擦一个扇区；若 E 为空，首个目标 Program 同样受全量原件屏障约束。

WRITE 前按冻结集合完成全部已批准目标擦除，并实际证明所有预定 Program 范围为 FF。WRITE/FINISH/REQUEST 不允许发现非 FF 后再临时决定或增加擦除，不能添加目标；状态变化或证明不成立立即停止。Metadata 的时点和所有权仍服从既有独立门禁，若该门禁不能满足本事务 BEGIN 的完整冻结/准备顺序，则拒绝本次 BEGIN，不能提前绕门禁或留到后阶段补擦。尾部可以为保存完整原件而读取，但不能据此改变擦除分类规则或写权限。

### 3.2 设备侧不可变可信发布目录

任何新写入前，设备必须命中一条独立于待接收包的不可变可信发布目录记录，精确绑定 `board/MCU`、`layout/profile`、`release/firmware version`、事务 `txn`、完整 capsule 长度 `N`、全 capsule SHA-256 `D`、前 512 B SHA-256 `H`。D/H 必须比较完整 32 B，不能比较前缀；收到的前 512 B 同时须满足 H 和真实格式/身份字段。主机声明、PC 校验结果、包内 JSON 或由当前包动态注册的目录均不能充当该信任根。

`profile` 是设备可信目录内已验证配方的选择器，不接受自定义地址、容量或任意新权限。其他字段不符时，即使 profile 相同也拒绝。BEGIN 目录匹配只授权一份确定的预期内容，不证明后续传输正确。FINISH 从实际 Staging 精确重读 `[0,N)`，重新核验 D/H、头与四图描述、身份、布局、版本、事务及长度，并通过同一受信条目复核 profile；REQUEST 与安装入口在各自动作前再次对实际 capsule 做同样检查并精确匹配目录，不能仅信先前通过标记、Metadata CRC 或缓存的主机摘要。

以上是 R2 提请独立审核的后续实施契约，当前暂停源码未实现。

## 4. 完整权限矩阵

表中“只读”是经批准的证据/查询范围，不等于当前产品物理后端已实现。未来写操作须同时满足固定 owner、单一精确范围、布局/包/事务身份、当前完整持久 preimage、足量追加空间、真实静止及独占证明，不能仅按地址放行。**当前公共 Program/Erase 的 `{0,0}` 保持不变，表内没有任何已开放的产品写权限。**

| 分区/固定 owner | 只读证据与查询 | 未来具名写事务 | 当前实际权限及拒绝边界 |
| --- | --- | --- | --- |
| Config A / Configuration | 精确 `[0xFFC000,0xFFD000)`；解析、身份、原字节证据 | 正式预留逻辑槽 0；仅非当前槽的单次写入/4 KiB 擦除 | 公共写拒绝；物理后端未绑定；不跨入 B，不擦当前有效槽 |
| Config B / Configuration | 精确 `[0xFFD000,0xFFE000)`；同 A | 正式预留逻辑槽 1；与 A 独立授权和备份 | 公共写拒绝；不与 A 合并成 8 KiB 通配窗口 |
| Backup/Scratch / 固定备份协调器 | 仅调查 `[0x200000,0x800000)`、`[0xF00000,0xFFB000)` 中获准范围；扫描不改变归属 | 子池待分配；仅向已分配且完整全 FF 的 8 KiB 记录追加 | 公共写拒绝；不得擦除、清空、GC 或复用旧记录；不开放整个总区 |
| 隔离旧 Boot draft | 仅经授权只读 `[0x800000,0xF00000)` 原始证据 | 无 | 禁止分配、编程、擦除、GC、恢复；不计备份可用容量，读回 FF 也不解除隔离 |
| Boot Staging / 未来 BootStorage | `[0x000000,0x200000)` 的包/原字节证据 | 暂停开发；未来仅独立批准且精确匹配可信目录的包和范围 | 公共写拒绝；不借 Config 池、旧 draft 或任意 Scratch；包括 Program-only 在内的整个 M 均需完整 preimage |
| 外置 Boot Metadata / 未来 BootStorage | 精确 `[0xFFB000,0xFFC000)`；包提交/请求证据 | 仅独立批准的普通目标事务；内部 A/B 仍为启动权威 | 公共写拒绝；请求已消费、可重传或内部已确认均不产生 discard/免备份权限 |
| 已分配目标 / 专门恢复入口 | 单独授权目标及旧原件记录，完整比对 | 仅一次精确扇区恢复，另存当前 preimage、保留旧原件 | 公共写拒绝；旧 draft/H1/H2 无恢复权限；FAULT/UNKNOWN 不能绕过 |
| H1/H2 / 历史证据 | 经授权只读 `[0xFFE000,0x1000000)` | 无 | 产品、备份、Boot、恢复、诊断全路径禁止修改 |
| 未分配空间或未知 owner | 仅在独立证据范围内读取，不能据此认领 | 无 | 默认拒绝；未知布局/身份/容量、任意地址参数不能打开权限 |

上述白名单是软件资源边界；不是防恶意 C 代码的安全隔离。BP/CMP/WPS 当前仅保守拒绝不熟悉的保护组合，不解保护，也未证明该候选分区图可由器件保护位逐区独立强制执行。硬件保护能力及实物配置均保持 `NOT_VERIFIED`。

## 5. 只追加、自举及容量硬边界

详细流程见 [QFLASH_Backup_Recovery_Design.md](QFLASH_Backup_Recovery_Design.md)。当前只有只追加这一种基线：

| 生命周期 | 可以做什么 | 必须停止或保留的条件 |
| --- | --- | --- |
| 首次建立 | 在精确已分配范围内完整读取、保存首次原件，只向已证明全 FF 的新记录追加 | 不为建立子池先擦除；非 FF、身份未知、短读或未完成扫描均停止 |
| 原始备份 | 每份完整 4 KiB 原件占独立 8 KiB 记录，首次原件固定保留 | 只保存 RAM/摘要不算成功；部分记录和原件不覆盖、不复用 |
| 空间预留 | 备份与目标任一 WREN 前证明整个事务最坏需求足量 | 满池、未知容量、仅局部足量都整体拒绝；不先执行一部分 |
| 事务完成/逻辑退役 | 可以只追加结果及只读重建索引 | 已完成或退役不等于空闲；不回收、不压缩、不格式化、不删除原件 |
| 导出审计/恢复 | 可以保存原始字节并独立核对；恢复另行逐目标审批 | 导出不授予清空或复用日志权限；UNKNOWN 不能恢复写入资格 |

排除隔离旧 Boot 7 MiB 后，可调查空间仅为 `1536+251=1787` 个扇区。两段按两扇区完整记录分别计算，理论上最多 `768+125=893` 条；首次固定原件、未证明空白/隔离记录、事件及其他 owner 都要扣除，893 不是实际授权容量。当前不设置 journal 擦除或元数据例外，也不保留双 arena/GC 的可选接口或验收模式。

未来 Boot 若拟修改完整 512 个 Staging 扇区及一个外置 Metadata，至少需 513 份 preimage，即 4,202,496 B 的追加记录空间，尚未计其他保留和事件。具体较小包在 BEGIN 先扫描现有字节交集，一起冻结全部修改扇区 M 及擦除子集 E；Program-only 不免备份。所有 M 的完整原件先全部完成，所有预定 Program 范围先证明 FF，才进入 WRITE；不得借配置池或以旧 draft 可丢弃为由绕过。外置 Metadata 是普通有原件义务的目标，单个请求扇区不是启动权威，也不是无备份擦除特例。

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

本轮验证仅为文件内容、调用点、行号、原字节 SHA-256 和容量算术的只读审核。没有运行旧/新测试、构建、烧录或 Flash 命令，新增持久后端及受控恢复均 `NOT_IMPLEMENTED / NOT_RUN`；GC、空间复用和自动格式化属于明确禁止能力。

只追加策略及 Config A/B 正式预留不再是待选择事项。实施前仍须独立批准精确子池/首次内容证据、调用者与事务身份、持久 proof 接口、最坏容量及总期限，以及逐目标恢复。正向计划须证明获准单槽、足量空白记录和完整原件时才可写；反向计划须证明满池/未证明容量、部分/退役记录复用、旧 draft、跨槽、错误 owner、未决 INTENT、FAULT/UNKNOWN、缺少当前恢复快照均在 WREN 前拒绝。擦除/编程及 Commit 切点和既有 BSP 故障回归仍需保留，不能用一轮成功或两路 CRC 相同替代。所有计划均为 `NOT_RUN`。

R2 正向计划另须证明：预定交集非 FF 才进入冻结 E、Program-only 和 Metadata 也先完成全量原件、WRITE 前预定范围全 FF、可信目录所有字段精确匹配及 FINISH/REQUEST/安装实际重读。反向计划包括：仅尾部非 FF 错误触发、选中扇区尾部归属/处置未批、整批仅部分备份、后阶段追加擦除、动态目录、自报 D/H、摘要前缀、profile 相同而版本/txn/N 不同、BEGIN 后实际内容变化、header 或正文损坏和短读；均不得发布后续写入、请求或安装资格。这些计划未执行。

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
