# QF1 V1 格式与 QF2 恢复边界

| 核对点 | 冻结源码与判定 |
|---|---|
| NOR | [qflash_nor.c](../../../CM7/Platform/Storage/qflash_nor.c#L28) 的产品端口只有 tick/read；读用 0Bh。通用 program/erase 包装器检查整页/整扇区、范围和剩余期限，端口缺失则拒绝。 |
| 产品绑定 | [product_configuration.c](../../../CM7/ApplicationV3/Core/product_configuration.c#L58) 将空池和空 journal 传给 ConfigQflash，Control 守卫只准暂存。 |
| BSP | [bsp_qspi.c](../../../CM7/BSP/QSPI/bsp_qspi.c#L64) 的公共策略为 {0,0}。Qspi_WriteOpen 在 HAL 前检查完整请求范围，EraseWithPolicy 比较传入的当前原件。 |
| 槽选择 | [config_manager.c](../../../CM7/Service/Configuration/config_manager.c#L285) 重扫双槽，核对已确认代次及内容，选择非当前槽。正文 180 B、独立提交记录 16 B、偏移 256。Manager 的源缓冲来自该目标槽完整 4 KiB。 |
| 日志与擦除顺序 | [config_qflash.c](../../../CM7/Service/Configuration/config_qflash.c#L156) 先 Begin，再在剩余预算内 Erase。正文及提交各自验读，整槽校验满足后才 Finish。 |
| 全池验证 | [qflash_backup.c](../../../CM7/Platform/Storage/qflash_backup.c#L335) 每次 Begin 扫描整个池。只接受 DONE 前缀和全 FF 后缀。单条记录两扇区都要空白；无跳洞、回收、擦除历史或 GC 分支。 |

## 持久字节以 V1 编码器为准

描述扇区偏移 0、256、512、768、1024、1280 分别为 HEADER、COMMIT、INTENT、INTENT_COMMIT、DONE、DONE_COMMIT。8 字节 Magic 分别为 QFBH0001、QFBC0001、QFBI0001、QFBJ0001、QFBD0001、QFBE0001。页 6–15 全 FF。另一独立扇区保存目标的 4096 个原始字节，包括 FF。

每页偏移 8/12/16/20/24/28/32/36/40/44/48 依次为版本、类型、卷 ID、从 1 开始的位置序号、物理目标、原件长度、原件 CRC、描述页 CRC 引用、前序引用、记录长度、本页 CRC，均为小端 u32。页 CRC 为 CRC32/ISO-HDLC，覆盖 256 B，计算时把偏移 48–51 置零。52–255 保持 FF。HEADER 的两个引用为零；偏移 36 在其余页引用 HEADER。偏移 40 在 COMMIT/INTENT 引用 HEADER，在 INTENT_COMMIT/DONE 引用 INTENT，在 DONE_COMMIT 引用 DONE。恢复工具必须重建整页并比较，不能仅检查 Magic。[编码与整页验证](../../../CM7/Platform/Storage/qflash_backup.c#L238)

Begin 将当前目标与独立源缓冲逐字节比对，再写 HEADER 和 16 个数据页，每个编程页均从独立缓冲验读。随后再读完整数据扇区，验证内容和 CRC，依次提交 COMMIT、INTENT、INTENT_COMMIT 并查验四页和原件。任一步失败停止。Finish 先查前四页和原件，再写 DONE、DONE_COMMIT，检查完整六页和原件。未决或损坏状态重启后仍会在下次扫描被拒绝。[Begin/Finish](../../../CM7/Platform/Storage/qflash_backup.c#L450)

## 离线调查与物理恢复

- 两扇区全 FF 只是空白候选。孤立数据、部分描述、CRC 错误、非 FF 保留区、错卷、错误目标或序号以及前缀空洞均封存。已提交原件而 INTENT 不全时保留现场；有效 INTENT 且缺 DONE 时，目标可能未改、部分改或已全部改，不能补写 DONE 或重试。
- DONE 证明当时调用者完成了目标整槽验读。它不能证明今天的目标仍相同。A/B 逻辑加载与逐字节恢复分开验收。
- [早期恢复设计](../QFLASH_Backup_Recovery_Design.md) 的 BASELINE_PIN、板卡绑定、恢复计划页、失败处置记录不能直接解释成 V1 字段。V1 的 volume_id 需要外部身份登记；它本身不能认证板卡。V1 无恢复执行器，也无独立失败页、恢复计划页或通用多扇区事务。占用页 6/7 会破坏原有扫描器的 FF 检查。
- 首次分配前原貌保存在 PC 双份原始档案。将来若需要物理恢复，先另存目标**当时**的完整内容，并获得独立恢复权限，再按旧原件恢复、复读。未决日志本身会阻止继续追加，不能靠正常 Begin 再开一笔来消除未决；需另审持久备份介质与处置流程。保留原 V1 格式，无自动恢复写入。
