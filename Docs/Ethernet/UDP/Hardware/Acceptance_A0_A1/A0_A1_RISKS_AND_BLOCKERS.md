# A0/A1 风险与阻塞

当前交付为设计审查 READY_FOR_REVIEW。源码层面的入口方案可行，构建与运行门禁仍待完成。H0 尚为 BLOCKED，历史记录继续保存。

| ID | 等级 | 当前证据与影响 | 状态及继续条件 |
| --- | --- | --- | --- |
| A1-01 | P1 | 现有 AXF 的类型化配置入口已被移除，旧监督器固定启动 DHCP HTTP | BLOCKED，独立 wrapper/controller 尚未实现和链接 |
| A1-02 | P1 | 原 CM7 Flash4 引用 program_cm4.ini，后者加载另一目录的 CM4 HEX | BLOCKED，后续生成工程需审核下载脚本、CM4 基线及全部 LOAD 指令 |
| A1-03 | P1 | 生产公开 API 无单帧发送配额，Control 观察首帧后 STOP 无法保证线上只发一帧 | BLOCKED_SCOPE_DECISION，H1 严格语义需独立审核 |
| A1-04 | P2 | wrapper 依赖原静态辅助函数、栈和 TCB 名称 | SOURCE_GUARDED，已冻结哈希；输入变化必须重新审查 |
| A1-05 | P1 | 原 service_tasks.c 若重复独立编译，会产生符号/资源重复 | NOT_VERIFIED，后续 XML、编译命令、MAP 和调用图共同检查 |
| A1-06 | P1 | 两个 Control 命令源共享 requester，会发生命令号和结果冲突 | DESIGN_DEFINED，验收入口独占生命周期，原 Supervisor 不发起或推进计划；仍需测试 |
| A1-07 | P1 | 超时后资源或迟到结果仍可能存续 | DESIGN_DEFINED，保存 pending/uncertain，Network 退休前保留 Camera，后续验证完整收尾 |
| A1-08 | P2 | 原 Control 栈 3072 B，新增状态机及事件复制的真实栈开销尚未确定 | NOT_VERIFIED，后续 ARMCC 调用图与实板高水位验证，不能提前增栈 |
| A1-09 | P2 | H0 网络就绪而 Camera READY 时存在拒绝帧请求/ACK_CONSUMED 流量 | SOURCE_DERIVED，后续验证该状态无租约或队列泄漏及 Camera 后续 START 可用 |
| A1-10 | P2 | Control 默认 100 ms、Network 10 ms，停止观察有调度延迟 | DESIGN_DEFINED，保留原周期，并作为严格单帧限制和等待预算输入 |
| A1-11 | P2 | 固定 3 个订阅槽及结果背压 | SOURCE_DERIVED，设计占用 1 槽，初始化失败阻止验收命令；后续测试队列满与迟到结果 |
| A1-12 | P2 | AXF、HEX、MAP、受控工程、Manifest 尚未形成同一验收包 | NOT_RUN，审核后实现及全量构建；本轮未生成镜像 |

## 本轮实际检查

| 项目 | 状态 |
| --- | --- |
| 从 afc08145 创建独立分支 | PASS |
| ControlTask / Registry / Mailbox / 订阅源码审计 | PASS，静态证据 |
| 生产源码及原工程完整性 | PASS，1487 个 C/H 和 9 个配置 SHA-256 冻结 |
| wrapper 相对 include 路径及源编译项唯一性前提 | PASS，针对原工程的静态条件 |
| 验收 wrapper/controller 实现 | NOT_RUN |
| 独立 Keil 工程生成 | NOT_RUN |
| ARMCC5 编译、链接、栈和 MAP 验证 | NOT_RUN |
| AXF/HEX 生成及 Flash Verify | NOT_RUN |
| 板卡、网卡和 UDP 实际环境测试 | NOT_RUN |
| H1–H5 | NOT_RUN |

只读工具实现时修正了 Python 转义、Windows 长参数列表和旧源码编码读取问题。最终工具执行成功，全部生产文件哈希前后保持一致。这些脚本修正没有触及生产文件。

## 本轮独立复审整改

- Camera START 可能包含 3000 ms 启动与另一次 3000 ms 回滚。已将外层 START 拟定等待调整为 8000 ms，显式 STOP 仍为 5000 ms，并保留背压和迟到终结门禁。
- 源码保护集合已覆盖基线树与当前索引的并集，按同一分类拒绝新增、删除、修改和未跟踪的生产路径，避免漏检已暂存的删除。
- H0 成功条件已明确要求真实且身份匹配的 QUERY、成功结果、ACTIVE、零首错、UDP ready 及关闭 listener/client。清理成功不清除历史失败。

只读脚本再次导出的 SOURCE_EVIDENCE.json 与第一次成功结果逐字节一致，SHA-256 为 5349a92ec084d35169c76d9afe7bbb08a4fd0c49c3b73dfc44b6d196886bc59e。脚本语法、保护路径分类、文档本地链接和 Markdown 围栏检查通过。

## 审核后建议范围

先实现并软件验证测试专用 wrapper、状态机、结果订阅和派生工程生成器。验证真实任务身份、按值复制、BOOT、队满、迟到终结、STOP/RESTART、符号唯一性及配置隔离。严格单帧语义在 H1 前形成明确审核结论。随后才准备同一配置的验收包和下载方案。

本轮完成后停止，等待 GPT 独立审核。
