# PC 归档校验记录

在分支 `codex/qflash2-backup-pool` 的独立工作树执行 `python -B Tests/ProductIntegration/Qflash2/test_archive.py`。退出码 0，共 8 个 unittest，全部通过。输入均由测试在临时目录生成，无设备连接。

| 用例 | 核对结果 |
|---|---|
| test_empty | 双遍全 FF 的完整 1 MiB 输入得到 128 个格式空位，SHA256 正确，写授权为 false |
| test_nonuniform_done | 独立合成非均匀原件的 DONE 记录得到 127 个格式空位；错卷或未绑定拒绝 |
| test_full | 128 个合法 DONE 记录得到零空位 |
| test_hole | 首条空白、第二条 DONE，拒绝 |
| test_corruption | 分别破坏描述、序号、CRC、提交页、保留区、数据，全部拒绝 |
| test_mismatch | 两遍第 257 偏移内容不同，报告芯片偏移 0x00200101 |
| test_short | 配置 A 数据少于 4096 B，拒绝生成报告 |
| test_samefile | 两遍指向同一文件，拒绝重复计算充当独立采集 |

本轮未实测卡上原件、未确认剩余记录数，未执行物理恢复。正式写入准入仍关闭。
