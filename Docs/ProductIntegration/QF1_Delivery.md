# QFLASH1 QF1 软件交付报告

2026-12-08 · 产品分支 `codex/h7mac-product-integration`

输入基线 `2765ce47ece0e5bc6e1f014a8d37e722e6babffc`。新增专项绑定源码提交 `62b081f978f156e30863c8fa1b68b19e06e0fd8d`。正式重建使用 `24b2a2ee06c2aee7d72e8d5175a8eaf849697689`，两者之间仅移动 CM7 项目内的 QF1 文件登记顺序。QF1 产品端口只读，实板状态为 `NOT_RUN`。

## 源码范围与调用关系

| 路径 | 变更 |
| --- | --- |
| `CM7/Platform/Storage/qflash_nor.c/.h` | W25Q128 容量、页、扇区、期限和独立结果适配。正式端口显式初始化，经现有 BSP 用 `0x0B` 读取 |
| `CM7/Platform/Storage/qflash_backup.c/.h` | V1 两扇区追加记录、全池扫描、完整原件、INTENT、DONE 和故障拒绝 |
| `CM7/Service/Configuration/config_qflash.c/.h` | 精确 A/B 映射、配置后端回调和写事务顺序，独立验读后才终结备份 |
| `CM7/ApplicationV3/Core/product_configuration.c` | 在现有 CM7 早期入口绑定只读端口，保留默认降级和 COMMIT 拒绝 |
| `MDK-ARM/h7_mac.uvprojx` | CM7 Configuration、Platform Storage 源文件及头文件登记 |
| `Tests/ProductIntegration/Qflash1/` | 严格 NOR 模型、真实适配链专项和证据运行器 |

启动路径为 `CM7 main → AppV3ProductConfig_EarlyLoad → ConfigManager_Load → ConfigQflash → QflashNor → BSP_QSPI_Read`。Config A/B 的芯片内偏移分别为 `0x00FFC000` 和 `0x00FFD000`。HSEM 放行前串行访问，不使用 SDRAM 工作区。失败由已有 ConfigManager 诊断并选择默认配置。

离线保存路径为 `ConfigManager_Poll → ConfigQflash → QflashBackup + QflashNor → 模拟 NOR`。擦除前持久提交待修改扇区的完整 4 KiB 原件与 INTENT。核对两次配置全槽验读后提交独立 DONE，旧有效槽保持原样。完整线格式及每阶段失败规则见 [QFLASH1 存储协议](QFLASH1_Storage.md)。

基线差异仅包含以上生产入口、登记、新存储模块及交付物。`bsp_qspi.c/.h`、ConfigManager/ConfigModel、CM4、HAL、MPU、RTOS 及 Scatter 源文件均与输入基线相同。正式 BSP 的公共策略仍为 `{0U,0U}`。QF1 没有启用产品 COMMIT 或为备份选择物理地址。

## 离线验证

| 套件 | O0 | O2 | 原始验证 |
| --- | --- | --- | --- |
| QF1 NOR 专项 | 9/9，18,612 断言，1,010 个故障切点 | 9/9，18,612 断言，1,010 个故障切点 | MSVC `/W4 /WX` 执行均 0 警告。ARMCC5 各编译 7 个实际单元，0 警告。独立进程的停滞 Tick 测试各通过 |
| 既有 ConfigManager | 13/13，102,927 断言，4,295 个切点 | 13/13，102,927 断言，4,295 个切点 | 原脚本和源码，MSVC 执行。ARMCC5 各编译 3 个单元，0 警告 |

新增专项核验只读门禁、A/B 轮换、完整且当前的目标原件、整对空白记录、满池拒绝、重启后的未决/破损历史、保护边界、共享期限及 Tick 回绕。实际 NOR 模拟调用逐点注入短操作、I/O 错误、完成未知、清理失败和数据失配，并验证备份成功前的目标修改数为零。写入后复读校验使用真实配置解析器。

在产品工作树执行以下专项命令。测试运行器用单独目录保存输入摘要、真实编译命令、STDOUT/STDERR、退出码和 SHA-256 清单。

```powershell
python -B Tests/ProductIntegration/Qflash1/run_tests.py --repo . --output output/QspiAcceptance/QF1Tests
```

证据路径均以当前产品工作树为基准。

| 运行 | `results.json` SHA-256 | `sha256.json` SHA-256 |
| --- | --- | --- |
| `output/QspiAcceptance/QF1Tests/20261208T061435Z-7ebbd1839366` | `dcec79de9f455c3c217a03c8af157c7010c6c917a671fe8488b0351bfa8137ec` | `345aa145320742ed3eaa1bce0ac3b34fefbd5ce02563b46b60e2f93f4aaf00d2` |
| `output/QspiAcceptance/QF1C/20261208T055143Z-840ed0e67bec` | `05704e89278732492a178fc2f224ab7d76d764c1bd7e46de5b8a506447189bb6` | `219c0db82ce211eb797c6fcdc0777f584bd48afd569f82f7baa86beddf878157` |

首次 MSVC 在 GB 编码注释处报 C4828、未执行用例。测试运行器仅在隔离副本转码注释，记录原始/适配摘要并验证非注释 C 文本相同。第二次执行暴露合成数据使用了超出模型约束的 layout 值，修正为合法输入后重跑。两个原失败目录 `20261208T060601Z-c1444ce498de` 和 `20261208T060853Z-6612851f945d` 均保存在 `output/QspiAcceptance/QF1TestsFailed/`。生产文件及历史断言未为测试修改。原始命令、标准输出、退出码和输入摘要的审核子集已入库。 [QF1 证据 SHA-256 清单](../../Tests/ProductIntegration/Qflash1/evidence/sha256.json)

## 工程构建

首轮依据 `62b081f9` 编译时，JPEG 和 Raw 均由 Keil 报告 0 错误、0 警告，但工程计划的 QF1 对象顺序与 Keil 实际链接顺序不一致，严格证据判为 `BLOCKED`。原始记录位于仓库外层输出 `output/QF1B/B21b8cc7067ba` 和 `output/QF1B/Bce72ff965d7a`。在 Git 项目中将新增条目移至各自 CM7 文件组末尾后，使用新提交独立重建。两次工程版本的 CM4 Target XML 一致。

三项 ARMCC5 完整 Rebuild 均经严格审计 PASS，预期单元、实际单元及链接顺序一致，固定输入差异和下载记录均为空。

| Target | 单元 | 错误 / 警告 | Flash 加载字节 | RW + ZI / ZI | 可解析静态调用链 |
| --- | ---: | ---: | ---: | ---: | ---: |
| CM7 JPEG | 150/150 | 0 / 0 | 248,244 B（+11,260） | 247,076 / 244,896 B（+920 / +892） | 1,336 B |
| CM7 Raw | 150/150 | 0 / 0 | 248,244 B（+11,260） | 247,076 / 244,896 B（+920 / +892） | 1,336 B |
| CM4 | 59/59 | 0 / 0 | 72,184 B（+0） | 6,864 / 5,408 B（+0 / +0） | 852 B |

增量对照 [第三阶段冻结构建](IntegratedBuilds.json)。CM7/CM4 启动栈配置为 4,096 / 1,024 B，静态可解析深度未增加。任务栈实测与中断叠加留待实板。CM4 加载数据及 HEX 与既有软件基线哈希一致。按 AXF ELF32 的物理加载地址及段长度逐字节比较，三项最终镜像的内部 Flash 加载数据分别与首轮各自对应镜像完全一致，证明登记顺序修订未改变加载内容。

| Target | 仓库外层输出目录 `output/QF1B2/` | 实际 Flash 加载范围 | 加载字节 SHA-256 |
| --- | --- | --- | --- |
| CM7 JPEG | `B73ca80166b64` | `[0x08000000,0x0803C9B4)` | `52ccfb68848c44bb89df4de66ff9594c07147728f50c3e19006cbeb501836ccc` |
| CM7 Raw | `B2d3b2f50cf90` | `[0x08000000,0x0803C9B4)` | `b473fe4a3baba120d2da6c128d9a3fcf66ee7fed978f55def94de48912604d3b` |
| CM4 | `Bd31cb1210365` | `[0x08100000,0x081119F8)` | `c6d8543e3eb939af67b06954b27f2bed7fcd799fc9d83291ec440140573ccc08` |

| Target | 封存 `manifest.json` SHA-256 | 原始 `keil/*/rebuild.log` SHA-256 |
| --- | --- | --- |
| CM7 JPEG | `65ad9d607f3b0de167e7db8fc29dffedf6e626c1396ceb3dec5717c320522765` | `d37f0910d68b0991338202bfafb82fec2a3acdefd3d6a4eea652ac2d04bdc846` |
| CM7 Raw | `0b3dbe96f209ca91535fab15a3ec8c8d8b047e356abe61448e3a04719cec2269` | `8449c51fa99227fad5c69460422bd0d472e5400b80bf22d3038119d4d4207478` |
| CM4 | `f9ed2f12f78491f9bbb6e07dec8a97c675200ae73e0d101759b3bf75fba7b9af` | `7148cad5c708eaf423cde9c0d42f87200d01390dcf0c24ff46dd9f5d13b05e6c` |

每项运行目录保存 `results/build.json`、完整冻结输入清单、Keil 调用及实际编译/链接记录，AXF 和 MAP 位于 `inputs/product/MDK-ARM/h7_mac_CM7/` 或 `h7_mac_CM4/`。正式 CM7 工程关闭 HEX 输出，CM4 HEX SHA-256 为 `efd5699d38df1f5777809c9a24dce18cac388e10158000b9338abbdc7a12fbdc`。构建通过使用原有 `Tests/QspiAcceptance/build.py` 驱动及冻结的 `745e73cbcf93aeb4e68d0bd4180228e9a5a05006` 证据引擎，分别指定 `--revision 24b2a2ee06c2aee7d72e8d5175a8eaf849697689` 和 `--mode JPEG|RAW|CM4`。

正式验证均从 Git 提交生成新快照。工作目录中后出现的 `h7_mac.uvprojx` 与 `h7_mac.uvoptx` 本地修改已原样保留，未用作冻结输入。

## 准入边界

- 产品保存与恢复均为 `BLOCKED`。需要批准精确备份池物理区间及卷身份、实际板卡内容的首份可恢复档案、最终 V1 格式与留存规则、有限事务总期限和合法调用入口的业务静止证据。正式固定写端口和授权仍须单独审核。
- 正式启动时的供电与时序、真实双核共存、外部 Flash 编程/擦除、恢复、持久化和实板掉电验收均为 `NOT_RUN`。仿真结果仅覆盖报告列出的软件条件。
- QF1 完成后等待独立技术审核。Bootloader 保持现有工作范围。
