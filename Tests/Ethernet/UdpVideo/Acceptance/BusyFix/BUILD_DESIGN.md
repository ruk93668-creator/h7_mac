# BUSY Fix 独立验收工程

本工具只生成新的验收构建快照，产品工程不依赖该目录。不修改生产 C/H、正式工程、
旧验收工程和旧输出；也不自动下载、连接探针或执行 Flash 操作。

| 项目 | 唯一名称 |
|---|---|
| Keil 工程 | `source/MDK-ARM/h7_mac_udp_acceptance_busy_fix.uvprojx` |
| Target | `UDP_Acceptance_BUSY_FIX_CM7` |
| AXF/HEX/MAP | `artifacts/h7_udp_acceptance_busy_fix_cm7.*` |

复用 Performance25 的输入快照、MAP、调用图读取；复用 A1–A3 的独立工程派生与完整
Target/Group/File 配置审计。只追加 Target、RTE Target 关联和输出名称三项允许差异。
原 `service_tasks.c` 仍只编译一次，创建者重命名宏只在该文件生效；验收 Control 使用
原身份、静态栈、TCB 和 BOOT 屏障。MAP 核对唯一 `ControlTask_Create`、既有任务栈容量、
JPEG AXI 地址、Ethernet DMA/lwIP 区域；生产源码哈希证明没有增加生产任务或队列。

~~~powershell
# 不调用编译器的配置正反向测试
python -B Tests/Ethernet/UdpVideo/Acceptance/BusyFix/test_build_busy_fix.py --output <新的测试结果目录>

# 仅在控制器冻结后执行；必须指定一个尚不存在、且位于候选仓库之外的输出目录
python -B Tests/Ethernet/UdpVideo/Acceptance/BusyFix/build_busy_fix.py `
  D:/32/STM32H7/h7_mac_wk/output/udp_busy_fix_build_20261204_01
~~~

编译前后均逐字节核对旧 A3 AXF/HEX/MAP、当前 25 FPS AXF/HEX/MAP 和用户原始 RTE。
25 FPS 当前 AXF 以本轮观察并要求保留的 `f6bc2b33…` 为准，不能把历史报告中的
`af9d6321…` 直接写成当前文件哈希。HEX `ec254a6c…`、MAP `e9bb4360…` 保持原值。
若缺失或哈希不符，停止构建；不得自行重建旧目录。生产源及原 Keil 设置还必须与
`29ae20f4cb521a121610d4be38939b0d7ea7efa7` 一致。

原始命令、输入 SHA-256、配置审计、保护前后清单、日志、产物与 MAP 都写入新目录。
只有新快照中的 RTE 可以在 uVision 自动生成后恢复，用户工作区 RTE 不写入。
编译成功不代表实板 BUSY 交互或 25 FPS 已验收，实板与栈水位均保持 `NOT_RUN`。

控制器 RAM 单独列出 `s_acceptance`、公开状态、命令和值编号对象的 MAP 行、地址、大小
及相对 25 FPS 基线的增量。调用图专门比较 ReadCommand、AdmitForeground、
DispatchForeground、Command、AdvancePending、Cleanup、Finish、Poll 和 ControlStep。
新函数在旧版不存在时明确记录为未列出；间接调用的 Unknown 不按零计入，也不将
静态栈容量不变表述为运行栈消耗不变。

首次构建的原始编译日志为 0 Error / 0 Warning，但旧辅助工具把 Docs 下的原始测试
夹具误识别为生产 C 文件，故编排结果保留为 `FAIL_HELPER`。修正后排除 Docs/Tests
证据，真实生产文件和原 Keil 设置继续严格保护。独立 `audit_completed_build.py`
只读补审既有产物，不重新调用 Keil，也不覆盖首轮清单与失败日志。

~~~powershell
python -B Tests/Ethernet/UdpVideo/Acceptance/BusyFix/audit_completed_build.py `
  <既有构建目录> --output <全新的补审目录>
~~~

补审区分编译日志 PASS、原编排器 FAIL、独立后置审计 PASS。首轮原生 UV4 退出值
未在异常前落盘时保持未记录，不能改写成 0。RTE 编译期未采样时明确记录
`NOT_SAMPLED_DURING_BUILD`，通过 `.d`、实际编译命令和生成头的完整 SHA/Token 提供
事后有界证明，不能把 finally 恢复的源文件哈希冒称为编译期哈希。
