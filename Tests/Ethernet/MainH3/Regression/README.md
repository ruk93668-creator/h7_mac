# H3 V3 软件回归

本目录只验证独立验收派生构建。正式产品的四服务 Registry、任务身份、静态池及生产 C/H 不作修改。软件 PASS 不代表真实视频、25 FPS、光学延迟或实板 STOP 已经通过。

## 执行路径

ARMCC 5.06u7 编译真实 Cortex-M7 C，Unicorn 执行。直接使用生产 Supervisor、五项派生 Registry、Record、Mailbox、Business Event、Camera/Network Service、NetworkFrames、lwIP，以及真实 FreeRTOS `queue.c` / `list.c`。

`startup_test.c` 仅提供已有调度、任务身份、时钟和硬件夹具，不包含生产实现。测试不使用 Python 生命周期模型。MMIO、实际 RTOS 调度和物理链路不在本软件测试范围内；它们需要正式派生 AXF/MAP 审核及用户实板操作补证。

测试消息路径为：

```text
Control / H3Control bridge
  → H3TestService_Request
  → 真实 FreeRTOS Queue / H3 Test Task Event Loop
  → 真实 Mailbox terminal / Business Event
  → Control bridge
  → 原 Supervisor Configure / Start / Stop / Restart
  → NetworkTask / 正式 Service
```

`H3_TEST` 身份为 6，与 CONTROL=2 不同；派生任务总数为 7。原四槽启动报告通道保持不变，新增服务报告遇到背压后由原公开接口重试。消息池仅在派生构建增至 13 槽，Record 信号池增至 5 槽。

## 用例

每项在 O0、O2 两种优化级别执行，断言统计为测试中实际执行的 `H3_CHECK` 次数。

| ID | 验证内容 | 断言/优化级别 |
|---|---|---:|
| 0 | 五项 Registry、七任务、BOOT、第五 INIT 门禁、静态池、默认关闭 | 33 |
| 1 | Test 身份无法执行 Network START/STOP/Config 或 Supervisor 资源 API | 32 |
| 2 | 真实 ARM 终结后才调用 Supervisor，完整 START/STOP 与资源退休 | 41 |
| 3 | Watch 配置同步按值冻结，调用者随后修改不影响本事务 | 42 |
| 4 | 在途新 revision 只延期，原事务结束后原 revision 自动受理 | 35 |
| 5 | 四槽真实测试邮箱队满，第五次请求 BUSY，腾出空间后同编号重试 | 34 |
| 6 | 真实 Control 结果队列满，H3 终结保留，未交付前不启动网络 | 47 |
| 7 | 非法 RESTART 在 ARM 前拒绝，旧网络和测试 RUNNING 不变 | 36 |
| 8 | 非匹配真实测试结果被视为迟到，重复命令返回 ALREADY_EXISTS | 39 |
| 9 | 已入队 ARM 超时保留身份，迟到真实 ACK 不允许启动，失败标记不覆盖首错 | 30 |
| 10 | RESTART 使用自身冻结配置，原资源退出后重新建立并正常 STOP | 43 |
| 11 | 错误 owner、非法操作及零命令号被拒绝 | 30 |
| 12 | 保留真实待处理 Network START，180 秒观察超时后走公开 Supervisor STOP | 37 |
| 13 | USB 已活动时拒绝 H3 独占会话，既有 USB 不被停止 | 29 |
| 14 | ARM 队列 BUSY 不消耗 revision，队列恢复后不需要新 revision | 40 |
| 15 | 第五 INIT 报告受四槽队列背压，消费后重试才形成整体 BusinessReady | 35 |

用例 2、3、6、10 在实际借到帧之后再 STOP，核对获取/归还数量及正式 Supervisor、PCB、PBUF、TCP Segment、netif、MAC READY 状态。用例 12 不伪造网络 ACK；先不调度 NetworkTask，保留真实 START 队列和事务，超时后恢复正常事件循环，验证真实资源收尾。

用例 8 使用真实测试服务产生一条不属于当前前台事务的结果，再重复同一个命令编号；不构造成功硬件 ACK。该例在隔离 CPU 实例结束时仍保持原活动会话，目的为证明异常结果不会停止或重启旧业务。正常回收由其他生命周期用例独立覆盖。

## 复现

先使用 `MainH3/prepare.py` 的 `derive_inputs()` 生成只读生产输入对应的三个验收派生文件：`app_services.c`、`queue_pool.c`、`include/runtime_event.h`。派生头以 `--preinclude` 应用于全部编译单元，避免不同任务数的 ABI 混用。

```powershell
python -B Tests/Ethernet/MainH3/Regression/run_tests.py `
  output/h3_regression_new_run `
  --derived-root output/h3_derived_regression_20261205_01
```

输出目录必须不存在。`--optimization O0`、`--optimization O2` 和 `--case ID` 可用于定点诊断。Python 环境需要 Unicorn 与 pyelftools，编译器位置沿用现有 ARMCC 回归环境。

输出保留每条编译/链接命令和原始输出、两个 AXF、每例返回值、失败行、诊断快照、实际断言计数、前后输入 SHA-256。只要出现 Warning、输入变化或任一失败，汇总不能为 PASS。

完整日志位于工作树 `output/h3_regression_20261205_10_final/`，小型最终结果和证据索引保存在本目录 `Evidence/`。独立 Keil 验收工程的 MAP、实际 TCB/栈、薄链接替换符号及最终可执行文件哈希由总体验收构建报告提供。

## 历史失败

`output/h3_regression_20261205_01` 至 `_09_final` 全部保留，不覆盖为新 PASS：

- `_01` 是首个真实 Registry/BOOT 冒烟。
- `_02`、`_03` 暴露新夹具没有显式打开 Link/ARP 应答。正式代码正确等待链路或 ARP；已补明测试前置条件，未修改生产等待规则。
- `_04` 运行期间 Temp 接口仍在冻结，输入前后哈希不同；其结果不作为有效候选结论。
- `_05` 的重复命令测试错误地把“取出后拒绝”当作“不计取出数”。修正为检查明确的 ALREADY_EXISTS 和运行标记不变，未放宽执行行为。
- `_06`、`_07` 新增的暂停 NetworkTask 专项未推进 Camera 所需时钟/首帧。补齐 Camera 前置条件后 `_08` 专项通过。
- `_09_final` 的 15 项双优化回归为 PASS；之后增加第 16 项启动报告背压覆盖，并重新完整运行 `_10_final`。

静态/ARP 夹具固定使用 PC 对端 `192.168.50.1`；独立实板验收工程仍固定 `192.168.50.10:5600`。这是测试夹具的可响应端地址，不改变正式目标配置、UDP 协议、重试或超时阈值。JPEG 内容来自已有跨 FIFO 尾部硬件替身，仅用于所有权与协议路径，不据此声称真实 OV5640 图像或帧率通过。

## 移除隔离

产品工程不引用本目录或 `Temp/`。删除 H3 临时目录和派生构建即可移除测试 Service、额外身份、栈、TCB 及队列预算；正式 Registry 和原生产文件无需反向修改。长期自动化用例是否保留由最终清理清单批准，不能将 Temp 模块加入产品工程。硬件验收和最终产品重建前，必须另核对生产文件 SHA、正式四服务与无 H3 符号。
