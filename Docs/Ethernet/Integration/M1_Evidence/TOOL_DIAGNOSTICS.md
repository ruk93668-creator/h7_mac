# M1 工具诊断与历史保留

这些条目属于采集/审计工具，不改写生产或测试断言。所有实际测试失败、编译日志及原始JSON在RawRuns/LegacyBaseline/AppV3Profiles保留。

- 首轮正式/独立目标原生0E/0W，但生成BAT/工程文件被误算为冻结输入变化，overall FAIL。修正为冻结输入逐字节比较、新生成输出单列SHA，BAT原字节归档并还原；新clone第二轮完整重跑3+9目标PASS。
- 最终内存工具首次把基线前一轮已生成的两条固定BAT当作Git生产输入，产生FAIL。只排除这两条生成BAT，同时保留完整before/after SHA、原native/metadata结果，并要求所有其他输入及产物HASH一致。原失败JSON/Markdown另存，37个正反向自测不降低原32项检查。
- 首次格式变体准备比较了包含列号的Token对象而失败；尚未写第一份文件即停止。改为有效kind/text和PP/词间空白模型，重建精确17项beforeSHA。独立复审要求绑定输入/结果JSON/工程配置，补强后fresh比较PASS，早期比较JSON保留。
- 输入审计最初以--short/短index对比M0的NUL状态/全index Diff，hash不同；12个文件实际字节均未变。最终使用相同--porcelain=v1 -z与--binary --full-index，status/diff/index及全部文件SHA严格匹配M0。FINAL_INPUTS_INITIAL保留早期格式诊断，FINAL_INPUTS为严格结果。
- Keil XML修正空AfterMake时曾因序列化改变换行；随后从前版项目字节精确只改一个ASCII旗标。两次提交历史保留，最终语义与字节差分见EMPTY_BUILD_HOOK_FIX。
- 完整保留板级私有补丁的原prepare失败及原patch。只修改一个定位注释，637行增删指纹完全不变后重跑13组；default31仍真实FAIL，未通过更改预期制造PASS。

新日志/配置不代表硬件执行；本轮没有下载、复位或读取实板。
