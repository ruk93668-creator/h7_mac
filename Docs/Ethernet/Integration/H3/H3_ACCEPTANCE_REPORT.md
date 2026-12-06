# H3 实板验收报告

**当前：NOT_RUN / ARCHITECTURE_BLOCKED。不是H3 FAIL，也不是PASS。**

M1基线：`50ed5bcdcd4e680ad551d7a8975dda7771dd9d07`；本轮仅H3。独立V3 Test Service尚未能在现有公开架构内合法接入，详细证据见ARCHITECTURE_BLOCKER.md。

实际开始时间：null；结束时间：null；运行时长：null；实测配置/固件哈希：尚未生成本轮验收镜像。不能用M1编译通过或旧H2 25.673FPS代替本轮实板数据。

| 验收项 | 当前结果 |
|---|---|
| Supervisor正常启动UDP Video | NOT_RUN |
| 真实视频连续解码显示 | NOT_RUN |
| 平均接收FPS>=25 | NOT_RUN |
| 至少100帧连续有效数据 | NOT_RUN |
| JPEG CRC及完整性 | NOT_RUN |
| Frame ID连续且无缺失/重复/乱序 | NOT_RUN |
| 非法分片/重组失败/CRC错误均0 | NOT_RUN |
| Camera Lease正常归还 | NOT_RUN |
| 正常STOP及真实资源回收 | NOT_RUN |
| DMA/MAC错误均0 | NOT_RUN |
| MDIO起止计数/差值及是否影响传输 | NOT_RUN |
| 实际时长及真实端到端延迟P50/P95/最大值 | NOT_RUN |

用户批准采用经离线验证的光学计时方案；离线方法验证仍NOT_RUN。板端Camera OFFER毫秒时间与PC时钟未同步，禁止直接相减或把解码耗时当端到端延迟。

不会重测已取消的H2 Closure/H4/H5/独立MPU专项。MDIO历史+66仍NOT_PROVEN；新一轮无超时不能关闭历史根因。

无本轮原始PCAP、视频、运行日志或硬件截图；原始证据清单条目数为0。现阶段只有只读架构审计证据，不能混列为硬件证据。
