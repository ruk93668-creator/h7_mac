# 项目模块目录整理交付

状态：**SOFTWARE_CHECKS_COMPLETED_WITH_BASELINE_FAILURES**。用户已追加授权将本轮目录整理推送至 main；实际 Git 结果以最终远端核验为准。

- 分支：`codex/project-module-layout`。
- 基线：`6f8e50176be90ff1fa4c77e08c021d42ce0731e5`。
- 127 个文件按模块迁移；完整对照见 [SOURCE_LAYOUT.md](SOURCE_LAYOUT.md) 和 [MIGRATION_MAP.json](MIGRATION_MAP.json)。
- 正式工程：[h7_mac.uvprojx](../../../MDK-ARM/h7_mac.uvprojx)。Keil 分组与物理模块对应，保留原组/文件编译属性；两个 Target 的组与文件列表对齐，避免 Keil 对应关系导致重复编译。
- 整理和构建在独立 worktree 完成，原目录的用户 Keil/RTE 修改未纳入提交。同步主线时先保存原件，再按新目录重放本地 Keil 排序与路径设置，RTE 原样保留。

## 行为与资源核对

生产 C/H 除必要 include 路径外，非 include 字节核对通过；测试 C/H 唯一额外差异是源位置注释更新。测试断言数量和数值常量未减少，源文件编码与原有换行习惯保留。

正式 CM7/CM4 启用的编译单元多重集合与原主线相同，各 135 / 50 个。分组改变了部分对象顺序；CM7 AXF 中 14 条初始化记录的顺序、等级、回调符号及唯一设备导出均与本轮主线重建相同。CM4 对象相对顺序变化限于 BSP UART7/IIC，UART7 没有初始化/设备注册条目；其源代码、原 500ms 延时及 IPC 定义未变。无新增任务、队列、初始化或测试入口。

新鲜 CM7 对照：Code 217790→217806 B，RO-data 6214 B、RW-data 1640 B、ZI-data 233764 B 均不变；ROM 224580→224596 B，RAM 保持 235404 B。新增 16 B 来自两个断言 `__FILE__` 诊断字符串及对齐：eth_execution.o、platform_rtos.o 各增 8 B 内嵌数据。全部函数尺寸一致，没有把 AXF/HEX 当作逐字节等价。

CM7 JPEG/Raw 均 0E/0W；CM4 0E/0W，Code/RO/RW/ZI 为 41578/20474/1040/3712 B。Scatter、MPU、DMA 与缓存配置未改。MAP 核对：MDIO 首故障窗口 0x2001FFC0；SDMMC 0x24000000；lwIP 0x24010000；JPEG 私有副本 0x24020000/61440 B；Ethernet DMA 0x24078000/12544 B；IPC 0x38000000/320 B。私有普通符号地址和调试路径可能随链接变化，旧绝对 Watch 地址不能替代新 AXF 符号。

## 构建和回归结论

12 个固件目标全部 0 Error / 0 Warning。28 个当前软件套件中 22 PASS、6 个主线可复现 FAIL；PC 工具 13/13 PASS。详见 [BUILD_REGRESSION.md](BUILD_REGRESSION.md) 与 Evidence 原始记录。基线 FAIL 未改成 PASS，不能据此宣称全部软件验收通过。

本轮不修复既有 MDIO 自然超时、H3 接收缺帧或历史专项问题，不启用新功能，不操作实板。正式产品、H3、长期性能和并行硬件验收的原有状态不变。

## 审核材料

- SOURCE_LAYOUT.md / MIGRATION_MAP.json：逐文件新旧路径与职责。
- PRODUCTION_DIFF.patch：生产源码、工程与测试引用的完整差异。
- FILE_CHANGES.json / SOURCE_SHA256SUMS：最终变更范围与文件哈希。
- Evidence：完整构建日志、软件日志、基线失败对照、生产输入绑定、函数/字符串/初始化顺序审计及原工作区保护。
- SHA256SUMS：本目录交付资料哈希，不包含自身。

官方 Drivers/Middlewares/ThirdParty 内容、历史报告、PCAP 和已有证据未改。原始失败与本轮初始失败保留在相应归档中。完成推送后停止，等待用户代码检查及独立审核。
