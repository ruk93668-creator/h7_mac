# 后续验证与本报告未覆盖范围

本包状态为 **READY_FOR_REVIEW / PASS_SAMPLED_BUSY_FIX_SCOPE**。已有专项采样不等于UDP视频所有场景通过；软件回归的PASS不替代下面的实板证据。

| 项目 | 本包状态 | 后续要求 |
| --- | --- | --- |
| H2连续100帧 | 本包NOT_RUN；用户已授权，独立run准备/进行 | 新目录抓原始PCAP，保存100帧、CRC/JPEG/Frame ID/丢失与乱序统计，另出报告 |
| 真实25FPS | NOT_PROVEN | 用实板连续帧时间和资源/错误统计证明，不以受控时钟或首帧等待时间推断 |
| H3 PC实时显示 | NOT_RUN_BY_THIS_PACKAGE | 另行验证连续图像、画面完整性与有方法说明的延迟 |
| H4长稳 | NOT_RUN_BY_THIS_PACKAGE | 按用户阶段计划运行至少30分钟，记录资源与栈水位，不以设备uptime替代测试时长 |
| H5异常恢复 | NOT_RUN_BY_THIS_PACKAGE | 另行验证拔插、地址变化、STOP/RESTART与资源退休 |
| 已入Mailbox的QUERY下START | NOT_RUN_HARDWARE | 本次START前in0；后续针对in1单独采样，保留原pending身份和真实终结 |
| 暂存前台命令后STOP取消 | NOT_RUN_HARDWARE | 捕获QUEUED状态、STOP接纳、CANCELLED和无后续误派发；源码测试不能代替实板样本 |
| STREAMING中RESTART | NOT_RUN_IN_CONFIRMED_QUERY_RESTART_SAMPLE | 本次确认的QUERY窗口RESTART发生在H0_READY；另行制定明确前置状态与采样 |
| 100轮生命周期 | NOT_RUN_HARDWARE | 独立逐轮记录、终结和资源基线；本次两次有资源采样的STOP不能写成100轮 |
| 独立Flash读回 | NOT_RUN | 若纳入验收，保存下载器读回/校验原件；当前只有用户提供Verify OK文本 |
| Camera DMA直接停机读回 | NOT_RUN | 需要另行读取相关寄存器；owner0与MAC READY是软件采样，不是该硬件证明 |
| 精确操作时序 | NOT_PROVEN | 不重写历史。初次不一致读数及rev4误复用的确切先后仍缺少逐次时间戳 |

旧Session A的STOP7未观测，无法由新会话补采样追认。Session B原意图STOP4没有形成新接纳，早期按意图的摘要已由fr4/fo4、stop0诊断替代；新STOP5是独立完成的有效采样。这些历史界限继续保留。

H2已获得用户最新明确授权，不要求再次获得H1批准才可执行；本专项报告仍可并行接受独立审核。H2不得混用旧run或改写本包的原始结论。后续是否扩大到H3–H5按用户阶段安排和对应新证据决定。
