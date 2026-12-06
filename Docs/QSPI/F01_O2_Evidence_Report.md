# F-01：USB嵌套优化参数与证据整改

审核输入：`b49b96e233cfb3337354b9c5b38c6e3955800ff8`。main基线：`ad559e33c7bb9985be1f5d968069dd32b50ab237`；候选：`f814e1b0582e30470afa54a508c8e5121ac88e3e`。本轮只有测试驱动、隔离辅助和新证据/报告修改。生产C/H、Keil、原始历史证据及断言均未改变，实板NOT_RUN。

状态：**等待GPT独立审核**。本报告不宣布Closure PASS，也不宣称完整USB历史回归通过。

## 根因与旧结论更正

旧 `evidence_closure_r1/replay_legacy_configs.py` 仅在内存中替换父脚本 `run_tests.py` 的 `'-O0'`。父脚本启动独立Python进程执行run_string_tests.py时没有传优化参数，Core驱动继续硬编码-O0。因此旧O2标签只覆盖父进程，不能证明Core的O2。

从原始命令日志重查，原O2组每侧有1条父进程-O2编译，却有6条Core进程-O0编译。原始文件及SHA完全保留，审计摘录见 [prior_optimization_audit.json](../../Tests/QspiFlashQ1/Integration/evidence_f01/prior_optimization_audit.json)。**此前Final Closure中USB“O2完整覆盖”的结论不成立，本报告予以更正。** 其他历史组不在本轮重新评价范围内。

另外，原父驱动仍引用不存在的CM7/Application/video_config路径；Core驱动没有链接真实Platform Sync实现，导致4个Platform_Sync符号未定义。这使原有统计“errors=9、passed=-1”不能表示真正执行了这些用例。

## 实际整改及执行链

只读审计旧replay文件，不在原归档证据中改字节；由新增 `Tests/QspiFlashQ1/Integration/f01_replay.py` 替代其USB验收入口。这样既处理旧入口的缺陷，又满足不得修改原始历史证据的限制。旧文件不得再作为完整USB O2覆盖证明。

两个USB Python驱动新增明确参数：

```text
--optimization O0|O2
--output-dir <new isolated directory>
--dependency-profile historical|current-layout
```

优化参数实际链路为：F-01驱动 → 父run_tests.py的--optimization → OPTIMIZATION构造所有父ARMCC参数 → 子进程命令再次显式传入--optimization → Core驱动使用同一OPTIMIZATION。不是替换源码字符串；子进程没有固定-O0编译参数。默认O0仅为未传参数时的明确默认值，验收均显式指定模式。

每次ARMCC/ARMLINK执行记录argv、实际优化列表、阶段、退出码、原始输出，先写日志再校验优化是否匹配。--vsn被标为TOOL，不冒充编译。父驱动记录嵌套进程命令、退出码及独立core.log，失败输出不会因子进程未生成结果而丢失。

父驱动的32项DescriptorTests类AST与整改前完全相同；Core的8项执行循环AST也完全相同。没有改数值期望、内存安全判据或模拟器限制。结果统计改为逐例PASS/FAIL/ERROR/NOT_RUN；setUpClass编译失败导致32项未执行时不再计算负数PASS，Core链接失败时8项明确NOT_RUN。

## 两种隔离依赖条件

为保留原始失败，同时调查可执行性，每侧每个优化级各跑两种条件，共8次父进程及8次Core子进程；两侧使用相同驱动SHA及参数。

|条件|测试驱动依赖变化|未改变的内容|
|---|---|---|
|historical|保持旧Application路径和旧Core链接输入|完整保留原编译/链接失败；不补造用例执行|
|current-layout|父驱动仅增加V3/Core IncludePath并选择真实V3 video_config.c；Core仅增加真实CM7/Platform/Sync/platform_sync.c链接输入|不复制/修改生产C/H，不改视频默认，不改测试C、断言或期望|

所有操作在冻结源码导出的独立树和新输出目录中完成，没有将测试补丁应用到正式业务源。完整重现入口：

```powershell
python Tests/QspiFlashQ1/Integration/f01_replay.py output/QspiF01/<fresh-run>
```

需当前既有ARMCC5及Python unicorn/pyelftools环境，输出目录必须不存在。

## 四组实际结果

|输入|模式|historical：Descriptor / Core|current-layout：Descriptor / Core|父退出码|
|---|---|---|---|---|
|main|O0|32 NOT_RUN（编译失败）/ 8 NOT_RUN（链接失败）|30 PASS、2 FAIL / 8 PASS|两条件均1|
|main|O2|32 NOT_RUN（编译失败）/ 8 NOT_RUN（链接失败）|30 PASS、2 FAIL / 8 PASS|两条件均1|
|candidate|O0|32 NOT_RUN（编译失败）/ 8 NOT_RUN（链接失败）|30 PASS、2 FAIL / 8 PASS|两条件均1|
|candidate|O2|32 NOT_RUN（编译失败）/ 8 NOT_RUN（链接失败）|30 PASS、2 FAIL / 8 PASS|两条件均1|

historical条件中实际已尝试的ARMCC命令优化等级正确，但用例没有执行，不能因此算作O2用例覆盖。current-layout条件下40项全部执行，仍有2项真实FAIL；只有这一条件提供Core 8项在O0/O2实际执行的证据。

保留的执行失败为 `test_12_frame_rate_size_bitrate` 和 `test_20_initializer_count`。例如前者实际编译出的帧字段为 `(3072000,3072000,38400,1000000)`，原断言要求 `(7680000,7680000,38400,400000)`；当前Raw默认目标10fps与历史25fps期望不同。没有为通过测试而改默认值、加覆盖宏或调整断言。后者相同帧参数差异使模板字节比较失败。两项在main/candidate、O0/O2上都一致。

## 编译命令与分层失败分类

本轮记录 **68条实际编译命令**：16条父驱动、52条Core；O0/O2各34条，Core O2共26条。全部实际argv只含对应的-O0或-O2，嵌套参数传播已独立核对。

- historical每组：父编译1条失败，Core编译6条成功后链接失败；不是8项Core执行失败，而是8项未运行。
- current-layout每组：父编译3条、Core编译7条，编译与链接均成功；Descriptor阶段执行出现2项断言FAIL，Core 8项实际执行成功。
- 编译失败、链接失败见每组classification.json的COMPILE/LINK条目；执行FAIL单独列在failure_classification.json。框架setUpClass错误与真正的用例ERROR分开，不把错误数当作执行数。

[actual_compile_modes.json](../../Tests/QspiFlashQ1/Integration/evidence_f01/actual_compile_modes.json)列出68次argv、实际等级、阶段和退出码。每组commands.json、core/string_commands.json保存未压缩的完整工具输出。

## 可复核证据与保护证明

- [逐例比较](../../Tests/QspiFlashQ1/Integration/evidence_f01/comparison.json)：两种依赖条件、两个优化级均main/candidate逐项一致，驱动SHA一致。
- [四组及两条件的执行记录](../../Tests/QspiFlashQ1/Integration/evidence_f01/runs.json)：输入SHA、参数、原始返回码、逐例状态与首轮构建失败分类。
- [分层分类](../../Tests/QspiFlashQ1/Integration/evidence_f01/failure_classification.json)、[作用域及AST证明](../../Tests/QspiFlashQ1/Integration/evidence_f01/scope.json)。
- [SHA256清单](../../Tests/QspiFlashQ1/Integration/evidence_f01/sha256.json)：本轮新证据独立归档。parent.log保留原始Windows输出字节，JSON与core.log为UTF-8；各日志检测编码见log_encodings.json。

原Closure的59份证据逐项校验仍符合原SHA清单；旧replay、原FAIL/ERROR及旧错误汇总没有删除或覆盖。生产目录和工程相对b49b96e无差异，历史测试C/H没有变化，只有指定Python驱动和必要F-01隔离辅助改动。未重新编译正式固件，未操作实板。

本轮交付的是优化参数传播修复及真实覆盖证据：历史条件仍NOT_RUN，修正隔离依赖后仍2 FAIL，整体USB回归没有全通过。完成提交推送后停止，是否接受F-01关闭及后续如何处理历史期望由GPT独立审核决定。
