# P5 History / USB：非破坏性路径处置建议

状态：`NON_DESTRUCTIVE_RECOMMENDATIONS_ONLY`。没有删除、移动、覆盖或宣布退役任何旧文件。

精确路径清单位于 `Tests/QspiMainlineR1/evidence/p4/history_usb_closure/P5_HistoryUsb_PathRecommendations.json`，来源为冻结 P0 退役清单。合并重复路径后共 1155 个不同路径；每项保留原分类、历史用途、可追溯提交、已有 SHA 或其缺失声明。

|建议|路径数|依据|
|---|---:|---|
|KEEP_HARDWARE_OR_CANONICAL_HISTORY|540|H1/H2 与正式 Q1.5-A 历史证据必须保留|
|KEEP_ASSERTION_FIXTURE|84|原 C / Python 断言和数据仍为新适配器或原入口控制输入|
|KEEP_PENDING_INDEPENDENT_REVIEW|479|尚未完成全部输入等价、活动引用及所有权审批|
|KEEP_LOCAL_NOT_FRESHLY_BOUND|52|本机 output 的历史路径/大小索引不是新鲜内容及所有权证明|

全部 1155 项均为 `deletion_authorized=false`、`would_delete=false`、`deleted=false`、`retired=false`。对于仅有历史大小或路径的目录，没有把历史摘要冒充完整内容哈希，也没有递归清理。

P4 已完成 History / USB 的 1020 行源与观察对照，但仍保留历史 FAIL、TIMEOUT、编译/链接未运行和原 O2 不支持。因此本次没有为任何旧入口或证据授予删除资格。原生对照的配置差异、缺少完整身份的旧归档及其他模块仍需总体独立审核。任何后续停用都应单独确认调用者、文件引用、内容身份、归档可复验性和用户授权。

本次未开展实板操作，H1/H2 现场材料保持原样；没有对 D 盘执行清理或迁移来释放容量。
