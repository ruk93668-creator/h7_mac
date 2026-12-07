# QSPI 主线集成范围

用户授权：停止 Bootloader，先验证 QFLASH，验证后合并主线；合入源码必须符合所提供的 IPC 模块架构、排版和中文注释要求。

## 输入

| 输入 | 固定版本 |
|---|---|
| 主线 | `ad559e33c7bb9985be1f5d968069dd32b50ab237` |
| 已审计的 QSPI 输入 | `745e73cbcf93aeb4e68d0bd4180228e9a5a05006` |
| 隔离候选 | `codex/qspi-mainline-merge`，从上述 main 创建 |
| 实板只读固件 | CM7 AXF `906f00fce24505bfd6b20ee753a8886b4aab241cc42588c69992e62449260f7f` |
| 原始现场报告 | SHA256 `7c59b6e7928aca3d09826bd516cf091c74a080a30e0284f565e76bf42edaba20` |

用户执行 Keil 下载和 Debug；自动化只进行源码、软件、构建和已保存文件核验。

## 生产文件白名单

1. `CM7/BSP/QSPI/bsp_qspi.c`
2. `CM7/BSP/QSPI/bsp_qspi.h`
3. `CM7/BSP/QSPI/bsp_qspi_hal_config.h`
4. `MDK-ARM/h7_mac.uvprojx`

BSP 文件全量整理，保持十个公共 API、诊断布局和运行行为。Keil 只登记 CM7 的 BSP/HAL 源与私有 HAL 预包含；CM4 不增加 QSPI 编译单元。

该集成保持显式使用方式，不增加自动初始化、ApplicationV3 服务、任务、消息、Supervisor 动作、持久化配置入口或新的写窗口。公共写权限仍为空。业务层、CM4 源码、HAL、PLL、MPU、IRQ、FreeRTOS、Scatter 和 IPC ABI不修改。

测试及验收文件只位于 `Tests/QspiAcceptance/`、`Docs/QSPI/`。专项 SFDP/Quad ID 实现移入隔离测试覆盖层，不在正式文件保留测试宏或 Hook。

## 验收与来源边界

- 本次现场报告证明一次性120MHz只读初始化、JEDEC、状态和 `0x0B` / `0x6B` 各256B一致，且无BSP故障。它没有保存实际载荷字节，不能据此判断数据全FF或非均匀，也不能增加长期业务负载、波形、供电或掉电结论。
- 原 TIR 的别名清单、内部工具进程、历史覆盖和原入口复现缺口继续保留在原分支，整体 BLOCKED 不改。此次不将其三万余文件整分支合入 main，不宣称已完成整个测试体系等价或退役。
- 原 H1/H2 实板资料和用户内部Flash备份选择历史不重写。新的现场报告不能补认旧下载准入。
- Bootloader 分支和未提交实现保持停止，不进入本次候选。
- 原用户工作目录中的 Keil 配置、HEX、RTE 和其它修改保持原样；新主线在独立工作树完成合并与核验。

本文件定义范围，不构成提前通过。正式合并必须等本次源码审核、软件回归、完整构建、机器码/布局/ABI比较全部得到实际结果后执行；最终状态和远端SHA由交付报告记录。
