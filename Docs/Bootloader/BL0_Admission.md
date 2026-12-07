# BL0 软件实施准入

输入：QSPI 交付候选 `745e73cbcf93aeb4e68d0bd4180228e9a5a05006`；参考工程 `py_rtos_pro@f11cc4ff6943932421dc12fd5f44ce4de0668564`。本分支 `codex/h747-bootloader-ab`，原 main、QSPI 分支和用户工作树不改。

结论：**允许继续 BL1 软件实施**。尚未发现必然容量或接口架构阻塞。此结论不是硬件验收，也不将 TIR 整体 BLOCKED 追认为 PASS。硬件能力在本任务仅按 `ASSUMED_PASS_FOR_DEVELOPMENT` 使用，实际下载、Option Bytes、Bank Swap、供电、时序及掉电行为保持 NOT_RUN/NOT_VERIFIED。

## 审计结果

- 参考工程 534 个 tracked 文件原字节已绑定；43 个工作台副本与 canonical 原字节相同，不重复统计复用模块。原 CLI 自测通过；缺 PySide6 的 BLE 分支、旧 MSVC 链接失败、仅编译未链接的 ARMCC 覆盖如实保留。
- 默认槽选择与 CRC32 循环可直接继承；顺序升级、最终验读/PENDING、单 `.ciallo` 包思想可适配。原 PY32 Metadata 没有 CRC/序号/冗余提交，M0+ C 跳转不满足 M7，需要 H747 专属实现。
- 实际 M7 加载 224,596 B，M4 62,100 B。2 MiB xI 的 16 个 128 KiB sector 可容纳候选布局：Boot 256 KiB预算、固定 M4 Gate 128 KiB、跨 Bank 双 Metadata 256 KiB、两组各 M7 512 KiB+M4 128 KiB，以及保留 128 KiB。Boot/Gate 实际尺寸须由 BL1 构建检验。
- 当前双核 IPC/启动互相依赖，采用成对更新 CM7/CM4；单文件包含 M7A/M4A/M7B/M4B 四个独立链接变体，由 M7 选择非活动配对。不能把现有二进制直接换地址。
- QSPI 没有 FreeRTOS API 依赖，但要求合法线程、TIM6真实运行和可用中断。Boot 不启动调度器；复用真实 TIM6。复位 HSI64 配方得到的 QSPI 实际频率须读回，不称为已验证的120MHz。

## 固定的软件边界

1. M7 是唯一升级/Flash/槽选择管理者。固定 M4 Gate 只做启动握手和跳转，不管理升级或 Metadata。
2. Gate 先完成新鲜 HOLD/ACK/STOP，M7 才能擦编程。旧 RAM、旧 READY 或非 HSEM 事件不得直接 dispatch。M7 应用完成时钟/IPC 后只释放一次；配对 M4 应用不得再次执行旧 STOP。
3. handoff 采用现有首 4 KiB 非缓存共享区的未占用子区 `0x38000C00..0x38001000`，保持现有80 B消息ABI，实际 scatter 边界和大小静态检查。
4. 两个 Metadata sector 保存完整双槽快照，CRC/序号/独立32 B提交字最后写入；始终保留至少一个可恢复旧快照。序号耗尽或同代冲突失败关闭，不擅自清空。
5. Pending 试运行前由 Boot 将待确认记录置于所选 Slot 同 Bank，并准备另一 Bank 的干净 Metadata sector。应用确认仅短 program，不在 Control 中擦128 KiB；需要本次 Boot 擦除见证，读回 FF 不能单独证明内部 Flash ECC 字仍可编程。
6. 保留 legacy QSPI 公共写策略 `{0,0}` 与旧 Erase 的持久备份契约。新 discardable staging 接口必须显式区别、固定 `[0x00800000,0x00F00000)` 软件候选窗口，复用同一私有 HAL、原子操作权与首错/FAULT，不加任意窗口 Setter。
7. BootStorage 负责有效内部 CONFIRMED 配对、旧事务持久作废、独占/丢弃许可；BSP不承担配置/升级业务。候选窗口保护顶部1 MiB，不意味着现有板上数据用途已核验或已获擦写许可。
8. 新增 M7 受控 watchdog/等价可复位监督器。原参考的启动次数只有再次进 Boot 才生效，不能据此声称挂死会自动回滚。仅在真实进展/健康时喂狗，超时/错误不能无限延寿。
9. Confirm 必须核验本会话 Gate 配对身份、实际 IPC ONLINE/进展/年龄、四服务真实结果与 Control 健康观察窗；不能从 main、Initcall 或仅 BusinessReady 就确认。
10. 保持 V3 任务数量、优先级、消息/Lease ABI和服务所有权；只增加必要产品适配。测试/Mock/故障注入全部在独立 Tests 目录，无测试宏进入正式产品。

## 后续实际工作

BL1 建立独立 Boot/Gate/应用 A/B targets、内部 Flash 驱动与汇编跳转，真实 ARMCC5 链接并检验 RAM/向量/范围。BL2 适配单包、SHA256和受限 QSPI staging。BL3/BL4 完成安装、冗余 Metadata、试运行/确认/回滚。BL5 使用独立 backend 完整故障注入及必要 V3 集成。BL6 全 Target Rebuild、完整包和实板操作材料。

无新增真实阻塞时连续实施，不逐阶段等待审批。实板操作和 main 合并始终不在本轮自动执行范围。
