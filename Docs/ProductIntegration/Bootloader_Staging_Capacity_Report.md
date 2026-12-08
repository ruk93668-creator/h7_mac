# QFLASH-MAP-0 Bootloader 暂存容量与格式审计

2026-12-08 · `CAPSULE_ONLY_DESIGN_FROZEN / CAPACITY_VERIFIED_BY_ARITHMETIC / IMPLEMENTATION_NOT_RUN / HARDWARE_NOT_RUN`

此前复核既有源码、包和构建产物，并在 PC 内存中调用既有打包函数演算尺寸。冻结比较输入为主线基线 `e9f20cfa14f3e226904d0f1db5c5f9803ebd42aa` 和产品 `9623a7bd6dc632da7468864dadf914b534f8aab6`。本次以文档输入 `970fdb0c1f3a9f4cea7d877f122305ecea39b53c` 固定传输与存储选择：**PC 完整校验现有 `.ciallo`，设备仅接收、保存其中原字节 `capsule.bin`；主机 ZIP、JSON 和重复 BIN 不进入设备暂存区。** 四槽正式更新包尚未生成。本次不重跑计算、测试或构建，不实施协议和存储代码，不操作实板。

地址、原件备份和后续试点前置条件同时受 [QFLASH 地址审核闭合记录](QFLASH_Address_Review_Closure.md) 约束，不能仅凭本容量报告取得写入资格。

## 1. 可定位的真实输入

| 前缀 | 完整位置与身份 |
| --- | --- |
| `R` | `D:/32/STM32H7/h7_mac_qflash/output/H747Bootloader/reference`，实际 `py_rtos_pro` Git HEAD 为 `f11cc4ff6943932421dc12fd5f44ce4de0668564`，本轮只读检查 status 为空 |
| `H` | `D:/32/STM32H7/h7_mac_qflash/output/H747Bootloader/worktree`，暂停的 Bootloader 工作树；Git HEAD 为 `5ba8cdf126b41f328c0722f7cc4f0a219243b639`，后续实现位于本地工作文件，不能把它们追认为该提交已交付内容；本报告另绑定实际文件 SHA |
| `P` | `D:/32/STM32H7/h7_mac_qflash/output/S3W/main`，本轮产品文档工作树，读取时 HEAD 为 `9623a7bd6dc632da7468864dadf914b534f8aab6` |
| `O` | `D:/32/STM32H7/h7_mac_qflash/output`，既有隔离构建与原始证据根目录 |

确实取得了 `py_rtos_pro`，不是仅引用旧报告。实际检查 `R/roxy_ota_send.py:694–776`、`R/shangweiji/roxy_ota/firmware/ciallo.py:17–23,68–100,155–198`、`R/boot/boot_config.h:17–24`。其 v1 `.ciallo` 为 Manifest 加 A/B 两个 **PY32 单核** BIN，实际打包器使用 ZIP_DEFLATED；单图上限 `0xD800 = 55,296 B`，向量/链接槽也按 PY32 地址校验。它没有 H747 CM7/CM4 四图、512 B 设备胶囊或 QSPI 暂存解释器，不能直接载入本报告的 H747 图像。原工程的 CRC/包组织可以作为后续复用依据，格式兼容性为 `NOT_COMPATIBLE_AS_IS`。

## 2. 内部 Slot 上限与外部容量分开计算

`H/Bootloader/Include/boot_layout.h:15–31` 的暂停布局给出：

| 内部区域 | 地址区间，结束不含 | 独立限制 |
| --- | --- | ---: |
| CM7 Boot | `[0x08000000,0x08040000)` | 262,144 B |
| A / CM7 | `[0x08040000,0x080C0000)` | **524,288 B** |
| A / CM4 | `[0x080C0000,0x080E0000)` | **131,072 B** |
| Metadata 0 | `[0x080E0000,0x08100000)` | 131,072 B |
| 固定 CM4 Gate | `[0x08100000,0x08120000)` | 131,072 B |
| B / CM7 | `[0x08120000,0x081A0000)` | **524,288 B** |
| B / CM4 | `[0x081A0000,0x081C0000)` | **131,072 B** |
| 保留 | `[0x081C0000,0x081E0000)` | 131,072 B |
| Metadata 1 | `[0x081E0000,0x08200000)` | 131,072 B |

因此每个配对 Slot 为 655,360 B，四图总载荷上限为 **1,310,720 B**。不能因为外置有 2 MiB 就允许一个 CM7 图像达到 2 MiB，也不能用另一核心的空余抵消单图越界。Boot/Gate/内部 Metadata 不在当前四图更新包中，保留区也不是额外应用空间。

本轮用户固定的外置范围是 `[0x000000,0x200000)`，即 **2,097,152 B**，另有 `[0xFFB000,0xFFC000)` 的独立 4 KiB 控制区。暂停实现仍是 `BOOT_STAGE_BASE=0x00800000`、`BOOT_STAGE_BYTES=0x00700000`、首 4 KiB 控制扇区，数据从偏移 `0x1000` 起（`boot_layout.h:39–44`、`bsp_qspi_stage.h:10–11`）。它与新图**不兼容**；旧 `[0x800000,0xF00000)` 全部落入新图 Scratch，不能按旧常量继续运行。

两种新范围的纯容量对照必须保留：

| 方案 | 可保存数据字节 | 状态 |
| --- | ---: | --- |
| 暂沿旧 in-band 控制机制，仅把窗口缩为 2 MiB | 2,093,056 B，即 `2 MiB - 4 KiB` | 只作对照，现有地址仍未迁移 |
| 控制/请求固定至 `0x00FFB000`，胶囊数据从偏移零开始 | 2,097,152 B | 本轮固定设计，**NOT_IMPLEMENTED** |

搬迁涉及 Stage I/O、BSP 固定写权限、数据偏移、完成/请求身份、失效次序和格式/布局版本；本轮没有修改其中任何一项。2 MiB 与 4 KiB 都按扇区边界结束，实际写入仍须以完整胶囊长度和擦除向上取整范围校验，不能跨出分区。旧 7 MiB 范围继续隔离，禁止自动迁移、搜索旧提交记录或在新记录无效时回退旧地址。

## 3. 实际 CM7/CM4 加载字节

从既有 AXF 直接按 ELF32 `PT_LOAD` 的 **物理加载地址与 p_filesz** 读取 Flash 数据，核对绑定的 AXF SHA 后计算连续加载跨度和数据 SHA；不把 AXF 调试文件长度、RAM/ZI、HEX 文本长度或一条 Program Size 求和当作原始 BIN 长度。本次所有列出的镜像均只有一个非空内部 Flash 加载段，没有需要填 FF 的加载地址间隙。

| 输入与模式 | 既有 Run，均位于 `O/` | 原加载区间 | 实际加载 B | 相应内部单图上限余量 |
| --- | --- | --- | ---: | ---: |
| e9f20cfa / CM7 JPEG | `S3B/B41866402012a` | `[0x08000000,0x08036D54)` | 224,596 | 299,692 |
| e9f20cfa / CM7 Raw | `S3B/B9cebc555d5a5` | 同上 | 224,596 | 299,692 |
| e9f20cfa / CM4 | `S3B/Be8ce9a39f4fc` | `[0x08100000,0x0810F294)` | 62,100 | 68,972 |
| 产品 / CM7 JPEG | `S3C/Bdc62e664364f` | `[0x08000000,0x08039DB8)` | **236,984** | **287,304** |
| 产品 / CM7 Raw | `S3C/Bf7cd5eace3b6` | 同上 | **236,984** | **287,304** |
| 产品 / CM4 | `S3M/B79999fd6610c` | `[0x08100000,0x081119F8)` | **72,184** | **58,888** |

基线入口见 `P/Docs/ProductIntegration/BaselineBuilds.json`；产品入口见 `IntegratedBuilds.json:3–7` 及各 build 的 run_root/artifacts。后者绑定的 CM7 原构建提交为 `a188ea8f8c6aed3df8855d6b61f0127518617da7`，CM4 为 `26e0f84fc891a5f41d90bf1e9844775450c45e92`。只读 Git diff 证明 a188ea8f 至产品 9623a7bd 的 CM7/Common/Board/Drivers/Middlewares/ThirdParty/MDK-ARM 无变更；26e0f84f 至产品 9623a7bd 的全部这些生产目录及 CM4 无变更。本轮未伪称重新构建了 9623a7bd。

上述已有成功 Run 各自原始日志为 0 Error / 0 Warning。更早 `O/S3F/` 的 CM7 JPEG/Raw 因 ExpectedLink 顺序不一致被标记 BLOCKED，虽然编译/链接为 0E0W，原失败仍保留；本表采用后续 `IntegratedBuilds.json` 指向的成功产物，不覆盖旧证据。

产品 CM4 既有 `h7_mac_CM4.hex` 为 203,092 B 文本，独立逐条校验 Intel HEX checksum、EOF、扩展地址及数据后，得到 72,184 个实际数据地址，与 AXF 加载字节完全相同。CM7 正式工程原有 `CreateHexFile=0`，使用 AXF 数据，未为本审计生成 HEX。

**这些原基址不是 A/B 基址。** CM7 在 `0x08000000`、CM4 在 `0x08100000`，分别会与新布局 Boot/Gate 冲突。两份相同长度不能冒充 A/B 两份独立链接镜像，不能只改 Manifest/向量地址作为重定位。下节仅把测得长度代入容量公式；加入 Boot 启动适配、重新链接的四份实际尺寸及运行能力均为 `NOT_RUN / NOT_VERIFIED`。

## 4. 真实 H747 v2 包结构、边界与身份

`H/Tools/Bootloader/package.py:18–30,72–120,123–171` 已有真实纯 PC 实现：

1. 固定六个 ZIP_STORED 成员：`manifest.json`、`capsule.bin`、`App_A_CM7.bin`、`App_A_CM4.bin`、`App_B_CM7.bin`、`App_B_CM4.bin`。每个 BIN 已经在 capsule 中出现一次，因此外层又保存一次。
2. 设备胶囊为 `CIH74702`、Schema 2，前 **512 B** 包含 128 B 固定部分和四个 96 B 描述；载荷严格 A/M7、A/M4、B/M7、B/M4，各图向 32 B 对齐并填 FF。没有额外压缩。
3. 主机 Manifest 为有序键、ASCII、无多余空格、单 LF 的变长 JSON；它绑定四图与实际来源构建、胶囊及头摘要。它与胶囊内部 512 B 二进制清单是**两个不同对象**，设备端目前不解析 ZIP/JSON。
4. 固定布局、Board `H747-W25Q`、MCU ID `0x450`、非保留 UUID、版本大于零、图像独立容量、向量、CRC32、SHA256、padding 和精确文件消费均检查。ZIP 拒绝额外/重复成员、扩展、加密、非 STORED 或尾随数据。JSON Manifest 成员最大 16,384 B。
5. `read_builds():174–205` 要求四个真实独立 App Target 的 BUILD_PASS、干净同一 Git HEAD 和 AXF/MAP/HEX/BIN/输入清单原字节绑定。当前暂停输出未取得这一整套四图正式输入，不能从常规 S3 AXF 制造可安装包。已定位的 `tests/package-tool/.../fixtures/synthetic.ciallo` 明确是合成夹具。

设备解析依据 `H/Bootloader/Package/boot_package.c:49–155`，只接受胶囊和指定四图；普通 ZIP 或 PY32 v1 包直接送入 Stage 不是有效输入。CRC/SHA 提供完整性，**没有数字签名、HMAC 或可信发布者认证**；不能把 SHA 校验称为安全启动/防伪。版本与内部 Metadata 策略也不能替代发行者认证。

## 4A. 固定的 PC 校验和设备字节契约

本次选定的是主机容器与设备胶囊分离，现有 `.ciallo` v2 及其中 `CIH74702` 胶囊内容不重新编码。新增暂存传输标识为 **`H747-STAGE/1`**，外部控制记录使用独立新版本；它们不是已有 PY32 串口协议、旧 Stage 草稿或现有产品入口已支持的能力。

PC 在任何 BEGIN 前必须完成现有 `load_package()` 的全部校验：六个成员及规范 ZIP、JSON 唯一键/规范形式/边界、Board/MCU/Layout/版本/事务身份、四图独立地址与大小、向量、CRC/SHA、padding、Manifest 与胶囊头对应、四份独立 BIN 与胶囊内数据逐字节相同，并检查构建来源与所选产品 profile。来源不足、A/B profile 或配对兼容性不能证明时拒绝发送；不能只解出一个同名 `capsule.bin` 后跳过其余检查。

profile 只能来自与该包四份 BIN 摘要严格对应的**四槽实际构建收据**，或明确绑定这四图、胶囊 N/D、Board/Layout、产品模式及配对兼容关系的获准发布记录。旧 v2 JSON 虽绑定构建原件 SHA，却未声明 profile/IPC 兼容资格，不能仅凭它、同 Git HEAD、文件名、长度或 PC 手工填写的 profile 值放行。PC 审计资料必须保留原收据/发布记录及摘要；设备端 profile 字段只作会话身份关联，不是独立兼容证明。BEGIN/REQUEST 的受限调用资格还须绑定该获准发布身份，无法取得所需证明则拒绝，不能提供普通调用者的任意 profile 解锁入口。本轮未实现这一证明通路，也不把人工批准或来源摘要描述成数字签名认证。

PC 随后持有已验证包的不可变字节快照，取其中**原始**胶囊字节 `C`：`N=len(C)`，`D=SHA256(C)`。传输只以 `C[0:N]` 为数据源。胶囊头原有长度、事务和版本必须与命令参数一致，Host JSON 仍留在 PC 审计资料中。发送前若文件重新打开，必须重新验证完整包与原摘要，不能以文件名/时间戳假定未变化。

| 固定参数 | 设计值与约束 |
| --- | --- |
| 设备数据区 | `[0x00000000,0x00200000)`；逻辑数据偏移零即 `C[0]`，前面不预留控制页或外层容器头 |
| 设备控制区 | `[0x00FFB000,0x00FFC000)`，只存暂存身份、完成/请求及失效记录，不存 JSON 或第二份图像 |
| 胶囊版本 | `CIH74702` / Schema 2 / 512 B 二进制清单，原字节保留 |
| 合法数据长度 | 依四个最小 8 B 图像及 32 B 对齐，`640 <= N <= 1,311,232`，`N % 32 == 0`；同时核验 `N <= 0x200000` 及四个独立 Slot 上限 |
| 写入片段 | `1..256 B`，不得跨 256 B 页；偏移必须等于当前已确认前缀，长度满足 `length <= N-offset`；不开放任意物理地址 |
| 摘要 | 完整 N 字节 SHA256，包括原 512 B 头和所有 FF 对齐字节；图像本身 CRC/SHA 仍逐图核验，不能只比较摘要字符串 |
| 会话身份 | 原胶囊的非保留 16 B transaction ID 加 N、D、profile 与新映射版本；同一时刻最多一个会话、一个未完成请求 |
| profile | 获准发布记录指定的非零 uint32 ID；拒绝未登记或未与该胶囊绑定的 ID，不从 UI 数字、PC 自报值或图像长度推导 |
| 序列化 | 多字节计数为小端定宽整数；UUID 使用原 16 字节，SHA 使用原 32 字节；拒绝未知版本、操作码、保留位或多余载荷 |

传输请求按固定逻辑字段编码：`transport_version:u32=1, operation:u32, header_bytes:u32=80, transaction[16], capsule_bytes:u32, capsule_sha256[32], profile:u32, offset:u32, payload_bytes:u32, io_timeout_ms:u32`，依此顺序共 **80 B**，其后为精确 `payload_bytes` 个数据字节；不使用 C 结构体的隐式 padding。操作码固定 `BEGIN=1, WRITE=2, FINISH=3, REQUEST=4`。此请求头属于传输控制，**不写入数据区**。物理承载帧、链路 CRC/分帧实现和成功发送能力仍未实现/测试，不能把该定宽请求解释为当前 USB、Ethernet 或旧 38400 串口已经可调用的接口。

80 B 请求不另带物理布局字段：**transport_version=1 与本文数据区 `[0,0x200000)`、控制区 `[0x00FFB000,0x00FFC000)` 及数据起点零一一绑定**。设备从版本固定映射，不接收或信任主机物理地址。该标识不得用于旧 7 MiB 布局；旧草稿 Magic、协议、偏移或地址都不是 fallback。若未来变更这些地址/含义，须新版本和重新审核，不能继续按版本1解释。

`io_timeout_ms` 只规定单次底层 I/O 的请求上限，合法 `1..60,000 ms`，不得放宽 BSP 既有单次上限；它不代表完整传输已经取得新的 60 秒。一次完整 BEGIN→FINISH 另有独立、明确且有界的总期限，覆盖原件持久备份、擦除、传输等待、所有 WRITE 和 FINISH 验读，不能随片段、重连或底层调用重置。具体总期限必须在后续依据实际物理传输、擦除、备份和验读时序审核后确定，本轮不无依据新增固定分钟数，也不开放任意无限期限。未确定并批准该值前不得实施现场会话。

每个底层调用预算为请求 I/O 上限、底层既有上限及剩余总期限三者的最小值。BEGIN 可以在同一总期限内执行多次各自有界的扇区操作，不能把大范围擦除强塞进一个无界 HAL 调用。总期限使用真实可前进 Tick 和无符号差，必须小于半圈；耗尽立即失败，不给每页新一轮完整会话预算。暂停草稿的单一 `BOOT_MAX_BUDGET_MS=60000` 并未实现这种会话/单次分离，旧接口仍只按原有 60 秒条件评价，不能追认其已完成新协议时限适配。

FINISH 成功后会话关闭，已提交的 COMPLETE 不因等待人工批准而自动超时；REQUEST 是后来显式发起的独立有界操作，使用经审核的自身总期限并重查全部前置条件，单次 BSP I/O 仍不超过 60,000 ms，不延长或重新开启原接收会话。COMPLETE 也不能据此获得永久写权，内部状态改变、身份不一致或退休条件不满足时仍拒绝 REQUEST。

BEGIN 载荷固定为 `C[0:512]`，只供破坏任何旧暂存内容前解析四图布局、容量、身份和版本；它不单独算作已写入前缀。随后 WRITE 仍从 offset0 开始传完整 `C`，因此存储中恰好有一份原 512 B 头。WRITE 载荷是相应原始字节切片；FINISH 与 REQUEST 均为零载荷、offset0。所有请求携带同一 N/D/事务/profile；BEGIN/FINISH/REQUEST 的 payload 长度不符合固定值即拒绝。成功响应必须回显版本、操作、会话身份、实际状态与已确认前缀；发送成功或收到链路 ACK 本身不构成 Flash 成功证明。

## 5. 精确容量公式与实际演算

令四份未填充原图长度为 `s[i]`，`A = Σ align32(s[i])`，`S = Σ s[i]`，`M` 是工具实际生成的 JSON Manifest 字节数：

```text
capsule = 512 + A
完整 v2 .ciallo = (512 + A) + S + M + 630
```

**630 B 是实际确定的 ZIP 外壳开销**：六个固定 ASCII 文件名、每个 local header 30 B、central header 46 B、两次文件名和 22 B EOCD；无 extra/comment/data descriptor/Zip64。不能把它估作零，也不能把 Manifest 当固定 512 B。每份图最多 31 B 对齐，总 padding 至多 124 B；在四个 Slot 容量上限处均已 32 B 对齐，所以最大合法载荷不另加 124 B。

本轮用真实暂停 `package.py` 的 `build_capsule/encode_archive/manifest_for/canonical` 在 RAM 内演算。明确条件：版本 1、UUID `12345678-1234-5678-9abc-123456789abc`、固定长度来源摘要占位、FF 合成数据和人为合法的 A/B 向量；**没有写出包，不是原 S3 固件、真实来源构建或可刷包**。只有长度取自前表，函数和格式来自真实工具。

| 尺寸模型 | S 原图合计 | padding | capsule | M JSON | 完整 v2 ZIP | 2 MiB 余量 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 基线两对：224596/62100 各两份 | 573,392 | 48 | 573,952 | 3,995 | 1,151,969 | 945,183 |
| 产品两对：236984/72184 各两份 | **618,336** | **32** | **618,880** | **3,997** | **1,241,843** | **855,309** |
| 四个 Slot 各自达到容量上限 | 1,310,720 | 0 | 1,311,232 | 4,001 | **2,626,583** | **-529,431** |

若沿旧机制在 2 MiB 内保留 4 KiB 控制扇区，上表每个余量再减 4,096 B，分别为 941,087、851,213、-533,527 B。

M 不是恒定 3,997：固件版本 1 至 uint32 最大值可增加九位十进制字符，长度/offset/CRC 数字位数和向量也可能变化；实际图像字节会改变 CRC，从而改变 JSON 数字长度。SHA/UUID 的表示长度固定。上表值是指定模型的**精确结果**，不能追认为尚未生成的真实包大小。对未来真实包必须使用完整最终文件长度检查，而不是只测 BIN 合计。

即使忽略 Manifest，最大合法四图的完整 ZIP 也已是 `2,622,582 + M` B，大于 2,097,152 B。因此 **2 MiB 不能保证容纳当前 v2 格式全部合法 Slot 尺寸**；这是确定性冲突，不依赖压缩率或未来模型内容。按现 PC Manifest 16 KiB 上限计算的保守包长界为 2,638,966 B。

反之，**只存 capsule** 的最大值 1,311,232 B，在完整 2 MiB 中尚余 **785,920 B**；沿旧 in-band 控制则余 781,824 B。前者是本次明确选定的设备存储对象，四图上限下无需缩小内部 Slot；产品长度模型胶囊为 618,880 B，数据区尚余 **1,478,272 B**。此前完整 ZIP 容量冲突作为选型依据保留；它不再是当前胶囊方案的容量阻塞。此选择没有声称设备保存整个 `.ciallo` 或完整主机 JSON，未来若改回该要求须重新审核。

本次还只读调用真实 `load_package()` 验证了已存在的合成夹具：`O/H747Bootloader/tests/package-tool/20261207T111448Z-bf9eed4082b6/fixtures/synthetic.ciallo`，6,658 B，SHA `49a9e5786f3397c41b5906701c1dea508577a16ed4d2e4cdc549783791df3e47`；其中 Manifest 3,976 B、capsule 1,344 B、四 BIN 为 257/97/257/97 B。这个小包只证明本机真实工具可读其既有格式，不证明产品包或硬件。

## 6. Metadata 所有权不能混用

| 对象 | 真实当前责任 | 新图要求与限制 |
| --- | --- | --- |
| 内部 Metadata 0/1 | `BootMetadata_Load/Commit` 管理两个 128 KiB Sector；记录 sequence、CONFIRMED/PENDING、attempts、配对图身份和 consumed transaction；512 B body + 独立 32 B commit。见 `boot_metadata.h:7–35`、`.c:54,125–211,231–356` | 仍是内部 A/B 启动状态的权威。不能因为外部有一个 4 KiB “Boot Metadata” 就默默替换这两个副本或其确认/回滚机制 |
| 外部 Stage 控制/请求 | 当前在旧 7 MiB 窗口首扇区。`boot_stage.c:14–18,64–85,234–244,269–275,303–320`：128 B body，offset256 的 32 B 完成标记，offset512 的 32 B 请求标记；最高使用到 offset544 | 本轮固定新 `0x00FFB000` 专用于暂存完成/显式安装请求及包身份。新版本应绑定数据起点零、N/D、事务、布局、profile 和独立完成/请求标记。地址、I/O、提交失效顺序和验证尚未实现，不能称为现有接口已适配 |
| 主机 JSON / 胶囊清单 | 描述包和图像，不包含当前板卡全部可变启动状态 | 不代替内部 sequence、试运行次数或当前确认状态，也不在本轮赋予修改内部状态的权限 |

外部 Stage 记录与内部 Metadata 记录的旧有效跨度碰巧都可能是 544 B，Magic、布局和语义完全不同。新外部单 Sector 的中断擦除恢复策略没有因为“容量放得下”而得到证明。新记录必须用新的 Magic/版本拒绝旧格式，并核验精确新地址域；禁止在新记录缺失/损坏时扫描旧 7 MiB 区、自动转换、导入旧请求或执行旧布局回退。本报告不实施恢复/升级代码。

本轮不选择板上保存主机 JSON 的另一种封装。此前 `16,384 + 1,311,232 = 1,327,616 B` 的数学对照仅为历史容量比较，不是备用协议或自动兼容入口。产品样本 JSON 3,997 B 加旧外置控制记录跨度 544 B 已达 4,541 B，因此外置 4 KiB 只保留事务控制记录。

## 6A. 固定的暂存生命周期与失败边界

在任何**原件备份 WREN 或目标 WREN 之前**，BEGIN 必须整体预检真实写集合，而不是逐页临时申请。对合法胶囊 N，`[0,ceil(N/4096)*4096)` 给出数据可能覆盖的**最大**扇区集合，再加外部控制扇区 `[0x00FFB000,0x00FFC000)`。经当前内容、事务状态和目标需求的只读预检后，冻结实际需要编程/擦除的目标集合；实际擦除只能是其中确需擦除且已获准的扇区，不把 ceil 值当作无条件擦除指令。不能顺带擦满 2 MiB，也不能以分区预留为理由扩大集合。产品尺寸模型最多覆盖 152 个数据扇区加 1 个控制扇区；四槽容量上限胶囊最多覆盖 321 个数据扇区加 1 个控制扇区。这是数据/控制目标的上界，不包含备份池写入地址。

必须在备份或目标任何修改前证明：所有目标处于已获批具名范围、旧事务可退休、内部存在有效已确认配对，以及已分配独立持久备份池具有保存**整个实际目标集合的追加原件**、身份/摘要/提交开销和全部在途事务所需的剩余容量。若上述两种模型覆盖的全部扇区都确需修改，仅原始扇区字节上界分别为 626,688 B、1,318,912 B，不能以这个裸字节数代替包含协议开销的完整容量证明。原件不得放在本次将擦写的数据/控制目标、配置槽或隔离历史区；旧 7 MiB Scratch 重叠区也不能自动当备份池。

预检通过后才可追加保存原件并独立读回、核验摘要和持久提交；证明全部原件可恢复后，才允许目标控制区失效和目标擦写。**每个实际擦除，包括外部控制扇区，都必须有该事务已提交、身份正确且可恢复的完整 4 KiB preimage**，不能只留 CRC 或把 FF 统计当原件。任一空间、身份、旧内容归属、备份或提交不能证明时，在目标 WREN 前停止，保持目标不变。暂停草稿的 `StageEraseDiscardable` 或“临时暂存可丢弃”说法不得成为这套产品擦除/备份契约的旁路。具体备份池、追加记录和现场准入仍遵循 [地址审核闭合记录](QFLASH_Address_Review_Closure.md)，本轮不授予实际写权。

| 阶段 | 接收端必须完成的事实 | 成功后允许的下一步 |
| --- | --- | --- |
| BEGIN | 校验固定请求/原 512 B 头、四图上下限、N/D/事务/profile及其获准发布身份；取得 BootStorage 独占。先从内部 Metadata 证明仍有已确认可启动配对、无正在安装/试运行/完成未知事务，且旧暂存可退休。整体目标预检、追加备份容量证明及原件持久验证完成后，才让外部旧控制记录失效并读回确认，再只擦新数据区内确需擦除且已获准、已有已提交4 KiB preimage的扇区；不按 ceil 上界自动全擦，不触碰其余分区或历史区。未知失效/擦除结果立即停止 | RECEIVING，已确认前缀0；不会自动安装或发布 COMPLETE |
| ordered WRITE | 仅接受同一会话与精确 expected offset；页内至多256 B，真实编程完成后读回与输入字节相同才推进 completed。重复/乱序/跨页/越界请求在硬件前拒绝。保留首错、清理结果及已确认前缀 | 继续 WRITE，全部 N 字节确认后才允许 FINISH |
| FINISH | 拒绝未收齐；重新读取存储的完整 N 字节计算 SHA256，与 BEGIN 的 D 比较；重新解析原头并逐图核对 CRC/SHA/向量/固定布局/FF padding和精确长度。核验完成后才发布外部版本化控制正文，读回，再发布独立 COMPLETE 标记并再次读回；任何控制字段均不得把主机声明当成已经验读的事实 | COMPLETE，仅可供以后显式 REQUEST；本阶段不复位、不执行安装 |
| explicit REQUEST | 只接受已经持久提交的同一 COMPLETE 身份，重新核对其 N/D/布局/profile、完整胶囊及内部已确认锚点/可安装条件。独立写入并读回 REQUEST 标记，不能改写已有数据或替换事务 | REQUESTED，后续 Boot 仍须独立重新验包和内部 Metadata；是否重启由另行批准的控制动作决定 |

外部记录只有在正文 CRC、版本、固定地址、完整胶囊身份及其独立标记全部成立时才有效。完成标记与请求标记分别放不同 256 B 编程页，不重复编程同一个提交位置；记录长度、页边界和 CRC 规范必须随新格式正式实现并测试，不能直接把旧 128 B 正文搬过去后宣称字段绑定已满足。FINISH 只结束接收期限，不释放该事务原件保护；COMPLETE 等待期间及后来的 REQUEST 仍须保留并核对原件身份/提交事实，不能借阶段切换释放后又继续修改。新事务不得覆盖尚待安装、试运行或结果未知的旧事务，单 Sector 更新也不得成为清除内部确认状态的捷径。

任何 HAL/BSP/Flash 超时、短传输、摘要错误、验读失配、控制提交或完成状态未知，都冻结该会话；不得自动重发 WRITE/FINISH/REQUEST，不对原页“再写一次”，也不通过清标志、Flash Reset 或重启会话掩盖原故障。尤其 ACK 丢失时，发送方不能据此断定写操作没发生。允许另行取得只读状态/原始诊断并由人工决定退休或新事务；只读查询不改变 completed、不发修改命令，也不授予重试资格。

设备复位后只认可新固定控制区内已完整持久提交的 COMPLETE/REQUEST。未完成正文、缺标记或坏摘要只导致本次候选不可安装，不能解释为“请求成功”或自动从 RAM completed 续传。外部记录损坏/丢失只阻止本次安装；已确认配对、PENDING、试运行次数、CONFIRMED 和回滚仍由内部 A/B Metadata 管理。原始包和 JSON 的离线审计依据留在 PC，不能以外部完整性摘要代替数字签名。

## 7. Profile 与最终准入缺口

- JPEG/Raw 的本次实测长度恰好相同，但加载 SHA 不同；不能选较小值或混淆二者。四槽真实重链接及 Boot App 适配增量尚未构建，当前余量只作预算。
- 当前 PC Manifest 没有显式产品 JPEG/Raw profile/IPC ABI 字段。`read_builds()` 要求同 Git，却没有校验其 `product_mode`；同一提交可能以不同模式构建 A/B。本次4A已固定四槽实际收据或获准发布记录的兼容证明要求，不能凭同 HEAD 或 PC 自报值推定模式相同；旧工具尚未实现该门禁，实际四槽证明也未取得。本轮不修改现有 v2 包格式或生产实现。
- 主机完整 v2 `.ciallo` 的最大合法尺寸超过 2 MiB，这一历史反例保留。当前明确仅原字节设备胶囊进入暂存区，最大 1,311,232 B，已由算术关闭容量冲突；不传外层 ZIP/JSON/重复 BIN，不采用隐式压缩、备用封装或解析回退。
- 旧 Stage `7 MiB + in-band4KiB`、新 `2 MiB + 外置4KiB` 的映射和控制地址不相容；仅改文档或一个常量不足以关闭该问题。
- 实际 xI 容量、Option Bytes/Bank Swap、两核新入口、Boot/Gate 部署、时序、Flash 现有内容和掉电行为本轮均未重新读取或验证，保持 `NOT_VERIFIED/NOT_RUN`。
- `H747-STAGE/1` 的定宽参数、期限分层、外部新记录与完整 BEGIN/WRITE/FINISH/REQUEST 流程只是本轮固定设计。实际 PC/设备实现、最大包时限、故障注入、重启/掉电恢复及实板传输均 `NOT_RUN`；没有调用新门闩、执行安装或发布软件/硬件 PASS。

## 8. 原字节身份清单

| 输入 | SHA-256 |
| --- | --- |
| `R/roxy_ota_send.py` | `80eb24141d07a3b40a98ec5c0d50cc8a3763706f4bd9e2e6a7f55353ea8b009e` |
| `R/shangweiji/roxy_ota/firmware/ciallo.py` | `9e19591ae43cc69f1cc7cfb8d5fef368151d93d8f6d3c99afb94ee15867cb253` |
| `H/Tools/Bootloader/package.py` | `c482351164724d055c93ce4de6e5fd9e54f41ef287a84eeccd36c84bc0380f8b` |
| `H/Bootloader/Include/boot_layout.h` | `8c72fd6bfdf6a3608bd645fdd94e74d142507817a91610a33a5552b7fba2645f` |
| `H/Bootloader/Package/boot_package.c` | `08496788b09cdeb89bbb283527c2f32ff3ea6da51a81ed9ba17f4eb28e974584` |
| `H/Bootloader/Update/boot_stage.c` | `c2bebc4e37e69d48ed60d028acbd6136b16928db319a0c056dc833d189ebd61b` |
| `H/Bootloader/Metadata/boot_metadata.c` | `64f814a2112704dbbea4ed5acc476fcdcacc70edf813cd0330bef287459bf3ed` |
| `H/Bootloader/Metadata/boot_metadata.h` | `3f3333dcd4fb588afdd156f3e356b51d5ea6a73fdc47a20e916580eb5f0ca750` |
| `H/CM7/BSP/QSPI/bsp_qspi_stage.h` | `a123efd4ea97a96a9d8cc04cccc8da0636364d0662535cfb0b914c042c84bef2` |
| `P/Docs/ProductIntegration/BaselineBuilds.json` | `cca5d72bfe0e53647ce98ea6113561c9404969ee491d367126476abea5d02957` |
| `P/Docs/ProductIntegration/IntegratedBuilds.json` | `3a95746f9b96e87dd7095264e7557904e765853b3e5b3e1556bcd22af3eb5335` |

已核对产物的 AXF 与提取 Flash 加载流 SHA：

| 产物 | AXF SHA | 实际加载流 SHA |
| --- | --- | --- |
| 基线 CM7 JPEG | `bdf5f14e0b05fa842c53ed27ffb2334711895a1a36602792d8c45e897e3e977f` | `ac353abad3550788fa4b6aa71c2b2e27c0b875374f9fa723fc37e749d404a409` |
| 基线 CM7 Raw | `f3aaad4d27cd854a47edd5fd304f1fb0bfb448d38b5c3999ecffe084ca25cc29` | `2ecfd20327e95eb526a4a1cdd708b3b125a6142b6d41fa276e07a411f1e841a4` |
| 基线 CM4 | `72aa96ad2104ff8e18f7cb53ab8e977a65674d52e40325c0485775e86d02b0a6` | `dfd729f3fc882bf6ad7b738c34eb0c35298420f496c2cc91f1f70b49207c0ba9` |
| 产品 CM7 JPEG | `836439a8fd0f958e3f7907ade37a616570b75140e3963d551ebcde56d83a6a86` | `f67bcb1145005a276f4ff53de7405d8b42c79803da0c7af523e78f38bead0489` |
| 产品 CM7 Raw | `eb3605329ff331dd1e579f2fd07e6e8dea6f4916740da3454488bf1db908a8c0` | `d2591333c7bfa9adc039c2714bed1e8a51b470ed69870a77dec602c8a7b8b077` |
| 产品 CM4 | `27818b8cd7286972abfba49aa4253766ef85526da4118c3c1bda288f183aa9f9` | `c6d8543e3eb939af67b06954b27f2bed7fcd799fc9d83291ec440140573ccc08` |

产品 CM4 HEX 原文件 SHA：`efd5699d38df1f5777809c9a24dce18cac388e10158000b9338abbdc7a12fbdc`。以上产物均从既有原始 Run 读取，没有另写 BIN、改 AXF、修改失败记录或把合成数据称为实板数据。
