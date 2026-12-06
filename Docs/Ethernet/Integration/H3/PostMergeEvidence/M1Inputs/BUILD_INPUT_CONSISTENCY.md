# 合并后 main 与 M1 冻结正式构建输入一致性

结论：**PASS_WITH_LIMITATIONS**。仓库内实际消费输入、有效工程配置、Scatter 及三份 HEX 与 M1 一致；历史外部工具二进制完整身份仍为 NOT_PROVEN。

## 冻结身份与来源

| 角色 | 完整提交 |
|---|---|
| manifest_source | `0ee86d81996c6f3bd835f4ffff89f62f7bc476c9` |
| report_source_freeze | `8ef538de2d31295d8104bf5e6f3d9f2ef0a9aed6` |
| m1_final_delivery | `50ed5bcdcd4e680ad551d7a8975dda7771dd9d07` |
| merged_build_commit | `e5c99ff274b5f99792a9a8d31dffc21deee6ac09` |

`FINAL_INPUTS.json` 自身声明来源为 0ee86d8，产品参考为 `37d2a36dafb8ae53d1c79c42c640664f1acd8d3c`，`product_diff_from_reference=[]`。M1_BUILD_REPORT 另标记 8ef538d 为软件冻结，50ed5bc 是最终文档交付。这三个 SHA 不被混称为同一来源。本次逐一核验四个提交的正式构建根 tree 与实际消费输入 blob。

正式根目录：`CM7`, `CM4`, `Common`, `Board`, `Drivers`, `Middlewares`, `ThirdParty`, `Platform`, `MDK-ARM`。四个提交在这些根目录的 tree ID 全部相同：**True**。50ed5bc→合并提交的逐文件差异分类见 COMMIT_DIFF_CLASSIFICATION.json，仅有文档/测试增量才不会影响此结论。

## 三个正式配置

| 配置 | 实际仓库消费输入 | C / 含汇编全部单元 | 外部头文件 | 状态 |
|---|---:|---:|---:|---|
| cm7_jpeg | 351 | 134 / 135 | 10 | PASS |
| cm7_raw | 351 | 134 / 135 | 10 | PASS |
| cm4 | 116 | 49 / 50 | 5 | PASS |

对每个配置，重新读取本轮实际 `.__i`、启动汇编 `._ia`、链接 `.lnp` 和全部 `.d`，将消费文件与 M1 清单、四个 Git 提交、当前 main 字节和实际构建快照逐一绑定。四个 OLED `.inc` 资源包含在 CM4 的实际消费集合中，没有用 C/H 后缀清单省略。

完整 XML 对照没有只抽取宏或文件名：Target/Group/File 的文本和属性全部比较。只有实际输出/Listing 路径差异可豁免，具体项见 FORMAL_CONFIGURATION_AND_SCATTER_COMPARISON.json。编译/汇编/链接响应对照只替换绝对输出与源根路径及路径分隔符，再压缩空白；宏、CPU、优化级别、preinclude、include 顺序、链接对象顺序和 Scatter 参数均保留比较。JPEG 的实际宏值为 1，Raw 为 0，CM4 无新增网络配置。

Scatter 的 Git blob、当前 main、实际快照和 M1 原生结果中的 source_sha256 单独核验。RTE 搜索路径仍保留，但各配置没有实际消费 RTE_Components.h；UV4 派生快照的工程名注释重生不被当作生产输入变化，也没有覆盖用户的 RTE。

## 产物交叉证据

M1 三份原始 result.json 的 SHA 与已提交 FINAL_INPUTS 的 result_json_sha256 匹配。保留的 M1 AXF/HEX/MAP 先现算 SHA 对照提交记录，本轮产物也现算 SHA 对照原生构建记录。三个配置的完整 HEX SHA 均与 M1 相同。AXF/MAP 文件 SHA 不同，不能据体积相同宣称整个调试镜像相同；本报告没有作该声明。逐项数据见 PROFILE_COMPARISON.json。

## 证明边界

- M1 已提交清单记录的 10/10/5 个实际外部头文件 SHA 与本轮全部匹配，路径集合也相同。
- 当前 UV4/ARMCC 二进制哈希匹配本轮原生构建记录；M1 的已审阅正式证据没有历史工具二进制/全部运行库哈希，跨轮完整工具二进制身份为 NOT_PROVEN，不能仅凭版本相同推定。
- 已比较全部工程/实际依赖，不把 CMSIS Pack include 搜索路径误当作完整 Pack 内容快照；完整历史 Pack 安装身份未证明。
- M1 本地保留响应文件已重新计算 SHA，并与归档工程/BAT、真实消费清单交叉核对；M1 FINAL_INPUTS 没有逐响应文件历史哈希，这部分按补充本地证据记录。
- 原 JPEG/CM4 采集器 FAIL 和其诊断字段原样保留；最终独立绑定 PASS 是另一个结果，未覆写旧记录。
- 未重建、未修改源码/工程/测试/旧报告、未写 Git、未操作实板。不改变历史 H3 FAIL、MDIO NOT_PROVEN 及未完成硬件验收。

## 复现

在相同只读输入仍存在的机器上，向新空目录运行：

```powershell
python -B .\audit_build_input_consistency.py `
  --repository "D:\32\STM32H7\h7_mac_wk\output\H3_approved_merge_20261206_01\main_worktree" `
  --formal-builds "D:\32\STM32H7\h7_mac_wk\output\H3_approved_merge_20261206_01\formal_builds" `
  --output-dir "<新的空输出目录>"
```

脚本不调用编译器、下载器或任何 Git 写操作；报告以独占创建模式写入新目录，避免覆盖历史证据。SHA256SUMS.json 覆盖本轮交付文件和关键只读来源。
