# M1 既有 Producer 模拟器指令预算核验

生产状态机、夹具超时、原 CHECK 与预期均未改变。Unicorn 的 instruction_limit 只限制主机离线执行所用指令总数，不推进 RTOS tick，不改变任何生产截止点。真实 Supervisor 多次 QUERY 与新的生命周期检查使三个历史运行触及旧主机保护预算，故仅调整这三个运行。

| 原场景 | 优化 | 原 guard | UC_HOOK_CODE 实测执行指令 | 新 guard | 结果 |
|---|---|---:|---:|---:|---|
| 121 | O0 | 3,100,000 | 3,151,773 | 20,000,000 | 原guard耗尽时g_failure=0；扩主机guard后全部原断言PASS |
| 121 | O2 | 3,000,000 | 2,704,022 | 3,000,000（不变） | PASS |
| 127 | O0 | 3,000,000 | 4,107,598 | 20,000,000 | 原guard耗尽时g_failure=0；扩主机guard后全部原断言PASS |
| 127 | O2 | 3,000,000 | 3,533,058 | 20,000,000 | 原guard耗尽时g_failure=0；扩主机guard后全部原断言PASS |

20M沿用现有最大JPEG/连续视频专项的有限CPU保护预算。没有修改模拟硬件时钟、C循环次数、Mailbox深度、RTOS队列容量、超时常量或资源退休条件；无穷循环仍会使测试失败。其余所有历史场景保持原guard。

实测方式：保持原ARMCC5构建、原Scenario入口及所有CHECK，在独立指令模拟运行附加UC_HOOK_CODE计数器，每执行一条Cortex-M指令累计一次；该计数器不写模拟器中的生产内存。原始输出：`output/M1_Producer_Instruction_Measurement/results.json`、`commands.json`及旁边同名log。

旧结果：`output/M1_AppV3_Production_258_Final/results.json`（未补前提时250 PASS/8 FAIL），`output/M1_Producer_Prerequisite_Focused_01/results.json`（补前提后原guard耗尽），全部保留。扩预算的诊断运行：`output/M1_Producer_Prerequisite_Focused_02_Guard20M/results.json`。

旧N5控制器自身1秒检查受正式Supervisor的30秒计划屏障影响，该时间语义差异明确登记，不称作1秒精准截止PASS。新生产Supervisor的精确截止由NetworkSupervisor case11/22以及真实迟到ACK case23/25覆盖。
