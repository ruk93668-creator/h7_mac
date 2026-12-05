# M0 冻结基线与交付入口

状态：**M0_READY_FOR_REVIEW**。日期：2026-12-05（Asia/Shanghai）。本轮只完成范围、架构、风格、注释与风险审计，不是产品集成完成、实板通过或合并授权。

## 冻结输入

| 用途 | 完整 SHA | 核验 |
|---|---|---|
| main / 本分支起点 | `851c1115fe097f7fd2e0bdcaa5f7b3f8c03feb71` | 本地 commit 对象存在；远端 main 执行前一致 |
| 生产代码候选 | `78278968afafe881f8bda2584c490206ef9a191a` | 本地完整 Git blob 对比；main 是其祖先，不代表允许整体 merge |
| 已提交验收证据 | `85353f47c2ded5f393ef2f3c9b7eeb5128d6b6eb` | 远端 BUSY 修复分支执行前一致；候选至该点 545 个差异路径全部为 Docs/Tests，生产与正式配置无差异 |

原工作目录实际仍为 `codex/ethernet-bringup`、HEAD `67a4271dcb41e4c3d4075a23e786400ed0352cd5`，存在用户未提交修改。AGENTS 中“当前 main”的文字不是实际 Git 状态。未覆盖、切换、暂存或清理该工作区。

本轮 Worktree：`D:/32/STM32H7/h7_mac_wk/output/ethernet_main_integration_m0_20261205`。

本轮分支：`codex/ethernet-main-integration-m0`。原指定远端同名 `codex/ethernet-main-integration` 已存在，指向 `4830c60965f54041bc8adee08f7717c02c9e40ea`，不是指定 main 的祖先。用户明确选择新 `-m0` 分支；未重置或覆盖旧分支，未强推。新分支从指定 main 建立，M0 仅提交本目录审计材料。

## 完整范围

本地 `git diff --no-renames -z main candidate` 得到 **1,348 个不同路径：1,330 新增、18 修改、0 删除**。不用 GitHub 文件列表/API，中文路径按原始 NUL 分隔读取。候选并非已应用于 M0 Worktree。

| 分类 | 路径数 | 本轮处理 |
|---|---:|---|
| PRODUCT_REQUIRED | 34 | 生产所需自写模块，后续仍需审查/回归，不自动引入 |
| PRODUCT_ADAPT | 5 | 正式项目、Scatter、内存适配与必要忽略规则 |
| THIRD_PARTY | 191 | 候选 lwIP 2.2.1 文件、许可证/来源；不重写风格 |
| TEST_ONLY | 120 | 测试代码、Fixtures、工具与独立工程，隔离于产品 |
| EVIDENCE_ONLY | 979 | 历史文档、结果、哈希和原始证据；含 Tests 内 21 项结果/清单 |
| EXCLUDE | 1 | Platform 局部 .clang-format 不作为主线规范 |
| REVIEW_REQUIRED | 18 | 公共协议、任务/生命周期、Camera 调度、MAC 与 UDP 模式等 |

54 个变更生产 C/H 在架构、风格、注释三份逐文件清单中全部覆盖。248 路径生产审查补丁含这些 C/H、191 项第三方、正式项目/Scatter 和根忽略规则；**不允许直接应用该补丁替代适配**。

## 交付索引

- `M0_FILE_CLASSIFICATION.json`：每个差异路径、分类/理由、状态、Git blob、两端 SHA-256 和字节数。
- `M0_PRODUCT_ALLOWLIST.md`、`PRODUCTION_FILE_LIST.md`：产品来源允许集及人工决策项。
- `M0_ARCHITECTURE_AUDIT.md`、`ARCHITECTURE_REVIEW.md`：实际依赖/生命周期/内存及 54 个文件逐项结果。
- `M0_CODE_STYLE_AUDIT.md`、`CODE_STYLE_REVIEW.md`、`COMMENT_REVIEW.md`：main 风格样本、具体待整改项、54 个文件结果。
- `M0_RISK_REGISTER.md`：MDIO 历史对比、H2 原始哈希及未关闭硬件条件。
- `M0_REGRESSION_PLAN.md`、`M0_INTEGRATION_PLAN.md`：实际测试入口、后续选择性集成顺序和人工审核门。
- `PRODUCTION_DIFF.patch`：冻结候选的生产/第三方完整审查差异，未应用。
- `Evidence/M0/`：Git 清单、Keil 语义审计、保护快照、最终验证与 SHA 清单。
- `Tools/`：离线清单、Keil XML 与交付验证脚本；只读取生产，输出本目录/外部审计记录，不编译或操作实板。

完整历史差异约 146 MB，原样保存在 `D:/32/STM32H7/h7_mac_wk/output/ethernet_m0_audit_20261205/MAIN_TO_CANDIDATE_FULL.patch`，长度及哈希见 `Evidence/M0/DIFF_INDEX.json`。不把含大量重复历史固件数据的全量补丁再次提交 Git；完整对象差异可由冻结提交本地重建：

```powershell
git diff --binary --full-index --no-renames 851c1115fe097f7fd2e0bdcaa5f7b3f8c03feb71 78278968afafe881f8bda2584c490206ef9a191a
```

如需写文件，使用 `Tools/m0_inventory.py` 的二进制输出，不用可能改变编码/换行的 PowerShell 重定向。本轮未删任何历史证据或 output。

## 原工作区与 RTE 保护

用户 RTE：`D:/32/STM32H7/h7_mac_wk/MDK-ARM/RTE/_h7_mac_CM7/RTE_Components.h`；冻结 SHA-256：`270b61dded9e5eeb243f633224ced83b1c81bc11f38abf5bc68e9d03d072ba8d`。

原工作区 status、完整 HEAD Diff、cached Diff 原始记录保存于外部审计目录；全部修改过的受跟踪文件另存哈希，前后核对结果见 `WORKSPACE_PROTECTION_BEFORE.json` 与 `FINAL_VALIDATION.json`。未跟踪的 output 在原始 Git status 中保留聚合条目，不声称递归哈希全部历史输出。

## 本轮证据与未执行项

执行的是只读 Git/原始文件 SHA/源码审阅/XML 解析和文档自洽检查。未运行正式或独立固件构建、主机功能回归、Token/Flash 等价测试、硬件网络/Flash/MPU操作，均为 **NOT_RUN（M0 范围外）**。旧 PASS/FAIL 原样保留，不继承成 M0 新产品验收。

H2 已有 100 帧数据完整性及 25.673 FPS 短测证据；MDIO 新增 66 次根因 NOT_PROVEN、H2 最终 STOP 与完整远端归档、当前 UDP H3/H4/H5、正式产品联合实板均未关闭。详见风险表。

下一门禁是 GPT 对 M0 的独立审核；本轮完成后停止，不进入 M1。后续整改及全部软件回归完成后必须再进入 `READY_FOR_USER_CODE_REVIEW`，等待用户本人确认架构、风格、注释，最终 merge main 还需单独授权。

## 交叉复核记录

并行审计后交叉核验：两端1,275个唯一Git blob的字节数与SHA-256全部匹配清单；54个生产C/H在架构、风格、注释及生产清单均无遗漏；补丁248路径精确匹配审查集合。复核纠正了app_messages.h职责描述、条件fake_hal依赖的表述和一处超范围行号；均只改报告，没有改源码或弱化风险。
