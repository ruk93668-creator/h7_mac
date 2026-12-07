# P4 H1：原 AXF 条件用例独立离线补测

状态：本次补测 `10/10 PASS`；实板 `NOT_RUN`。这只证明原 PC 工具的 ELF 符号、允许范围和合成 SRAM 包处理，不是新固件构建、下载许可或硬件验收。

原 PC 主验收的 `8 PASS / 2 NOT_RUN` 与全部原记录保持原样。此次只增加两个原条件用例的执行证据：`test_actual_axf_symbols_and_sram_only_roundtrip`、`test_import_120mhz_with_actual_axf`。同次执行其余八个原方法属于重复回归，不重复增加唯一逻辑覆盖。

## 实际运行

- 框架冻结：`71595cda`，包含正式 `run.py p2-h1-supplement` 入口与 Schema。
- 原 H1 `H1BackupTests` 类、方法、断言及 `skipUnless` 装饰器，来自 `3a5c942dfd1420788102b11cc5271b188f319bf2` 原字节。
- 在导入原模块之前仅设置 `H1_BUILD_ROOT` / `H1_BACKUP120_BUILD`，指向新 Run 中原字节复制件。没有去掉 skip、改写 manifest 或改变其 AXF 相对路径。
- 冻结 Python EXE、CPython DLL、全部 pyelftools 包/发行元数据字节，核对执行前后实际模块路径与字节身份。
- 10 个原方法实际执行，0 skip，耗时 0.520 s。原方法运行期间记录了 9 次历史输入读取，涉及全部 6 个 manifest / AXF；这与准备阶段的预检读取分开。
- 原归档和复制件共 24 个绑定输入，均在执行前后重新读字节核对 SHA；没有向原归档写入。

完整原包：`C:/Users/29062/.codex/visualizations/2026/11/21/01a1fcf5-07d2-7c73-a084-675937fec051/TIR/HSUP/20261207T060845Z-f5df67dd9304-5d07f6c395e04b888b04c948e5e9bb99`。

封存独立复核：`166 files / 11 records`，Manifest SHA-256 `4b7b42372cee94831c921b152cd5a218145954358e38f6cd7c427e056472c2be`。实际观察和逐例 CaseResult 见包内 `results/h1_supplement.json`、`attempts/*/observations.json` 及 `records/`。

Git 审计子集：`Tests/QspiMainlineR1/evidence/p4/h1_supplement`，29 个原字节文件 / 419,066 B（不含 selection 本身）；`review_selection.json` SHA-256 `555ea79ab068114092a3ad80b8333d3c687692a92b24fff574eb5bfb49246a62`。全部 included 原字节 SHA 已重新核对。子集为 `TEXT_REVIEW_SUBSET_NOT_STANDALONE_SEAL`，不含原 AXF 或本机 pyelftools 原字节。

## 冻结的历史身份

|Profile|原 manifest SHA-256|原 AXF SHA-256|
|---|---|---|
|backup|`077bb855a9c80e1e2d9598fc14b3ce5f825fcaf6194677301530c7918e251b0c`|`6013e26abb17aff2dbf6154dd11c449e5e038da7662acab6ed777e92a919fe27`|
|write|`ef52713a8dbb03b6940bb6b4c791b82d5767094993220e4ea17ead2158078486`|`0488b62c0aa7bed5615df65bfeb09cb964ecc26d274920c3b67336d84ca3b90a`|
|backup120|`c204670d30441570ca5e3d9cb180ec531e28c8a43688d483c4628578799cd357`|`b76ce3c694d587bfcd974e4a5657e4fc6b4528075959b0ae98e20c0f567c365d`|

每组复制 manifest、AXF、其四个 `sources` 原文件、对应原构建日志及 Keil 项目，共 24 个原文件。manifest 的 `sources`、`log_sha256`、`project_sha256` 和 `axf_sha256` 均与实际原字节相符。历史基线与 `original_project_sha256` 字段作为原元数据保留；本轮不重建旧镜像，不将它当作当前正式产品构建的来源证明。

原 `reviewed_build()` 在真实 AXF 中重新查找符号地址/大小，并核对 PT_LOAD 范围；本轮没有信任手工填入的 RAM 地址替代 ELF 解析。读取、Intel HEX 往返、配置包生成和 120 MHz 捕获导入均处理合成数据，不访问 MCU 或外部 W25Q128。

## 保留的准备失败

1. 初版 `b1482f9` 的 profile 元组被确定性 JSON 验证拒绝，发生于 Run 创建之前；没有测试启动。已改为 JSON 数组，原拒绝摘要保留在本机 `HSUP/failures/b1482f9_plan_rejected.json`。
2. 第一次 `71595cda` 人工冻结副本漏带 Schema，在 Prepare 阶段停止；保留原 `F71595cda` 和不完整 Run `HSUP/20261207T060755Z-f5df67dd9304-4adf413141524aee85966dbb39e90efd`。它没有执行原 unittest，不计入 PASS。
3. 新建独立完整冻结副本 `F71595cdaFull`、新 Run 后才取得上述 10 PASS。没有补写失败 Run 或覆盖旧 primary skip。
