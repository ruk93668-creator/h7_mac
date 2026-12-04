# UDP 验收控制器 BUSY 整改交付

状态：**READY_FOR_REVIEW**。只修验收控制器，不改变生产代码，不自动烧录。

分支：`codex/ethernet-udp-acceptance-busy-fix`。直接父提交：`29ae20f4cb521a121610d4be38939b0d7ea7efa7`。对应生产代码冻结：`78278968afafe881f8bda2584c490206ef9a191a`。main 保持 `851c1115fe097f7fd2e0bdcaa5f7b3f8c03feb71`，没有合并、PR 或强推。

## 结果

自动 QUERY 在途时，合法 START/RESTART 进入一个固定按值槽；等待 QUERY 真实终结后优先执行。BUSY 不再提前消耗 revision。同一未接纳发布可以自动重试，STOP 优先取消未派发意图；不再依赖断点清 pending。

- 最终控制器 74/74 PASS、8242 次断言、0 Error / 0 Warning。
- ApplicationV3 258/258、UDP 生产链路20/20、原工具22/22及新工程工具最终25/25 PASS。
- 独立验收固件完整编译0 Error / 0 Warning，新增静态 RAM 64 B，固定内存区和任务/队列/栈配置不变。
- 构建 helper 初次后置检查曾 FAIL，分类及依赖完整性检查已修正，同一原产物最终补审通过；原失败没有改成 PASS。
- 1630 个实际生产/正式配置输入、4909 个既有非整改文件，以及原用户 RTE/两版固件6个产物均核验未变。全部历史失败、PCAP 与测试日志保留。

## 审核入口

- [命令接纳、revision 与停止契约](COMMAND_CONTRACT.md)
- [代码与隔离复审](CODE_REVIEW.md)
- [回归、构建、资源和完整产物 SHA](BUILD_REGRESSION.md)
- [机器可读汇总](FINAL_SUMMARY.json)
- [原样日志、源哈希和归档索引](Evidence/ARCHIVE_INDEX.json)
- [源码完整差异](SOURCE_DIFF.patch)
- [文件清单](CHANGE_LIST.md)

新独立项目为 `h7_mac_udp_acceptance_busy_fix.uvprojx`，Target为 `UDP_Acceptance_BUSY_FIX_CM7`，产物为 `h7_udp_acceptance_busy_fix_cm7.*`，均位于新的本地 `output/udp_busy_fix_build_20261204_01/`，不会覆盖当前固件。根据 AGENTS.md/.gitignore 不提交编译产物，保留本地 AXF/HEX/MAP 和提交的完整哈希/日志。

## 审核前保持的限制

本轮实板、实际调度器、下载后 BUSY 交互、硬件栈水位、25 FPS 和后续 H2–H5 均为 NOT_RUN 或 NOT_PROVEN。此前硬件 H1 因控制器 BUSY 超时的原始 FAIL 保持原结论。本轮没有重启、复位、烧录或操作板卡，不能宣称硬件问题已验收关闭。

STOP 对已 DISPATCHED 但尚未入 Mailbox 的命令继续沿原 pending 真实终结后收尾；QUERY_ONLY 健康策略不重设计。完整边界见命令契约。完成提交与推送后停止，等待人工独立审核及后续实板授权。
