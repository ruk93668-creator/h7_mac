# TIR-P0-R1 Architecture Closure

日期：2026-12-06。状态：READY_FOR_ARCHITECTURE_REVIEW，等待 GPT 独立审核，不自行宣布 Closure PASS。

基线：`1584c5059f018559ac538d01eec5efe1a78c893f`；分支：`codex/qspi-mainline-integration`。原 P0 盘点冻结输入 `c2bbe8c4fdaa38b23e7044bc3427bd9d4e50618e` 及 main `ad559e33c7bb9985be1f5d968069dd32b50ab237` 保持其历史含义。

## 补充范围

| 要求 | 文档位置 | 形成的契约 |
| --- | --- | --- |
| LinkRecord | TIR_P0_Architecture.md 第 3、4、10 节 | 真实链接命令、响应文件、工具、按序对象/库、生产者、Scatter、entry、产物、诊断与失败分类 |
| Keil BuildRecord | 同文第 3、10 节 | Target/模式、有效配置、Rebuild、预期/实际编译和汇编、链接、日志、零警告证据、资源与来源完整性 |
| 确定性 SHA256 | 同文第 11 节 | 原字节 hash、TIR-CJSON-1 精确编码、domain/schema、数组顺序、路径和输入投影规则、自引用排除与历史算法隔离 |
| 镜像比较 | 同文第 12 节 | ELF/HEX 合法性、AXF/HEX 交叉一致、LMA/ZI、地址集合与逐字节比较、原始容器/入口/布局分别报告 |
| 差异审批 | 同文第 13 节 | 默认要求相同；差异保持 DIFFERENT，审批限定版本/范围，规则变更须用户授权，缺失证据不得豁免 |

仅以下文件属于本轮变更白名单：

- `Docs/QSPI/TIR_P0_Architecture.md`
- `Docs/QSPI/TIR_P0_R1_Closure.md`
- `Docs/QSPI/TIR_P0_Validation.json`
- `Docs/QSPI/TIR_P0_SHA256.json`

原盘点、逐例清单、退役清单、测试矩阵、未修改输入绑定保持原字节。本轮不新增 Runner、schema 实现或测试代码，不删除任何文件，不运行 P1、构建、回归或实板测试。

## 核对与限制

静态文档核对包括：基线/分支与工作区、四文件白名单、Link/Build/CaseResult 引用关系、摘要与镜像规则之间的一致性、JSON 解析及文档原字节 SHA256、原 1,629 个生产/工程输入的实际文件摘要。具体完成记录见 `TIR_P0_Validation.json` 的 `architecture_closure_r1`，不将原 P0 检查记录改称本轮新执行的测试。

`TIR_P0_SHA256.json` 对当前另外八份 TIR_P0 文档附件重新绑定，保留未改变文件的摘要；清单不包含自身，提交后在交付中另给清单文件的 raw SHA256。不会把原始文件规范化后计算摘要。本轮新写文档使用 UTF-8 无 BOM 和 LF。

确定性编码、链接/Keil 记录采集和镜像解析规则仅完成设计；尚未实现或运行其验证程序。构建、回归、镜像新比较与实板全部 NOT_RUN。软件实现及其自测留待 P1 独立批准，不能因本次设计推送而启动。
