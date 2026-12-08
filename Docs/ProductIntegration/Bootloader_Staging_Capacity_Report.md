# QFLASH-MAP-0 Bootloader 暂存容量与格式审计

2026-12-08 · `AUDIT_COMPLETE / CURRENT_SIZE_MODEL_FITS / FULL_V2_WORST_CASE_BLOCKED / HARDWARE_NOT_RUN`

本轮复核既有源码、包和构建产物，并在 PC 内存中调用既有打包函数演算尺寸。冻结比较输入为主线基线 `e9f20cfa14f3e226904d0f1db5c5f9803ebd42aa` 和产品 `9623a7bd6dc632da7468864dadf914b534f8aab6`。四槽正式更新包尚未生成。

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
| 后续将控制/请求移至 `0xFFB000`，2 MiB 全作数据 | 2,097,152 B | 设计建议，**NOT_IMPLEMENTED** |

搬迁涉及 Stage I/O、BSP 固定写权限、数据偏移、完成/请求身份、失效次序和格式/布局版本；本轮没有修改其中任何一项。2 MiB 与 4 KiB 都按扇区边界结束，实际写入仍须以最终文件长度和擦除向上取整范围校验，不能跨出分区。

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

反之，**只存 capsule** 的最大值 1,311,232 B，在完整 2 MiB 中尚余 785,920 B；沿旧 in-band 控制则余 781,824 B。但这不满足“完整 `.ciallo` 与 JSON Manifest 原字节都存入”的同一要求，不能拿 capsule 结果替换完整包验收。

本次还只读调用真实 `load_package()` 验证了已存在的合成夹具：`O/H747Bootloader/tests/package-tool/20261207T111448Z-bf9eed4082b6/fixtures/synthetic.ciallo`，6,658 B，SHA `49a9e5786f3397c41b5906701c1dea508577a16ed4d2e4cdc549783791df3e47`；其中 Manifest 3,976 B、capsule 1,344 B、四 BIN 为 257/97/257/97 B。这个小包只证明本机真实工具可读其既有格式，不证明产品包或硬件。

## 6. Metadata 所有权不能混用

| 对象 | 真实当前责任 | 新图要求与限制 |
| --- | --- | --- |
| 内部 Metadata 0/1 | `BootMetadata_Load/Commit` 管理两个 128 KiB Sector；记录 sequence、CONFIRMED/PENDING、attempts、配对图身份和 consumed transaction；512 B body + 独立 32 B commit。见 `boot_metadata.h:7–35`、`.c:54,125–211,231–356` | 仍是内部 A/B 启动状态的权威。不能因为外部有一个 4 KiB “Boot Metadata” 就默默替换这两个副本或其确认/回滚机制 |
| 外部 Stage 控制/请求 | 当前在旧 7 MiB 窗口首扇区。`boot_stage.c:14–18,64–85,234–244,269–275,303–320`：128 B body，offset256 的 32 B 完成标记，offset512 的 32 B 请求标记；最高使用到 offset544 | 建议将新 `0xFFB000` 专用于未来暂存完成/显式安装请求及包身份。当前字段布局在字节上可放入 4 KiB，但地址、I/O、提交失效顺序和验证尚未实现，不能称为现有接口已适配 |
| 主机 JSON / 胶囊清单 | 描述包和图像，不包含当前板卡全部可变启动状态 | 不代替内部 sequence、试运行次数或当前确认状态，也不在本轮赋予修改内部状态的权限 |

外部 Stage 记录与内部 Metadata 记录的有效跨度碰巧都可能是 544 B，Magic、布局和语义完全不同。新外部单 Sector 的中断擦除恢复策略也没有因为“容量放得下”而得到证明。后续如采纳搬迁，必须保持未完整验包不发布请求、请求不绕过当前确认锚点和内部 Metadata 的约束；原 Stage 会话不能自动迁移到新地址。本报告只提出责任边界，不实施恢复/升级代码。

若产品要求板上保留完整主机 JSON，可随载荷采用有版本的单份载荷封装。以当前读取上限计，16,384 B 的 JSON 加最大 1,311,232 B 的胶囊共 1,327,616 B，可在 2 MiB 内给封装头及对齐留出空间。产品样本 JSON 3,997 B 加外置控制记录跨度 544 B 已达 4,541 B，因此外置 4 KiB 只保留暂存事务记录。

## 7. Profile 与最终准入缺口

- JPEG/Raw 的本次实测长度恰好相同，但加载 SHA 不同；不能选较小值或混淆二者。四槽真实重链接及 Boot App 适配增量尚未构建，当前余量只作预算。
- 当前 PC Manifest 没有显式产品 JPEG/Raw profile/IPC ABI 字段。`read_builds()` 要求同 Git，却没有校验其 `product_mode`；同一提交可能以不同模式构建 A/B。后续正式包需另行规定同产品 profile/配对兼容门禁，不能凭同 HEAD 推定模式相同。本轮未扩展协议。
- 当前完整 v2 `.ciallo` 在小尺寸模型下适合 2 MiB，不代表最大合法包适合。如保留此格式，未来必须增加严格最终文件长度准入，拒绝超出分区的合法大 Slot 组合；如要求所有 Slot 上限均可容纳，则需要单独审核消除重复载荷的版本化包格式，不能擅改现 v2 或改用压缩来宣称最坏情况满足。
- 旧 Stage `7 MiB + in-band4KiB`、新 `2 MiB + 外置4KiB` 的映射和控制地址不相容；仅改文档或一个常量不足以关闭该问题。
- 实际 xI 容量、Option Bytes/Bank Swap、两核新入口、Boot/Gate 部署、时序、Flash 现有内容和掉电行为本轮均未重新读取或验证，保持 `NOT_VERIFIED/NOT_RUN`。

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
