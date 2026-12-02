# A1–A3 软件验证

最终软件回归为 PASS。ARMCC5/Cortex-M O0 和 O2 各执行 22 项、2746 次 C 断言，全部通过，编译记录为 0 Error / 0 Warning。独立工程与首帧工具正反向测试为 22 项、32 次检查，通过。独立验收工程 ARMCC5 全量构建及 MAP 审计见独立构建报告。

## 生产路径与模拟边界

控制器、独立验收 ControlTask 编译单元、生产 CameraService、NetworkService、NetworkFrames、Registry、Mailbox、业务结果分发、FreeRTOS Queue/List 和 lwIP 均实际编译执行。原 service_tasks.c 独立编译，仅该源文件追加创建函数改名宏。测试没有包含生产 service_tasks.c。

测试包含冻结的 Tests/ApplicationV3/startup_test.c，复用其测试调度器与设备夹具。服务代码、核心消息路由及队列代码保持独立编译。Queue Send 的一次失败、事件订阅登记和消息发送记录采用仅测试编译中的观察符号，真实生产校验、复制及 Queue/List 操作继续执行。

Cortex-M 仿真中任务身份、RTOS 调度、PHY、MAC MMIO 和相机硬件由测试夹具控制。真实 FreeRTOS 调度器并发执行和实板验证均为 NOT_RUN。任务创建测试验证原 App_TasksCreate 调用独立 ControlTask_Create，六个原任务创建计数、Control 768 words 静态栈、优先级 2、CONTROL 身份及重复创建拒绝。BOOT 专项执行原启动队列订阅、BOOT 放行、真实 Registry 发布与初始化结果分发，再初始化验收业务订阅。

## 用例结果

| 场景 | 验证内容 | O0 断言 | O2 断言 |
| --- | --- | ---: | ---: |
| 201 | existing task count, CONTROL identity, static stack and duplicate prevention | 4 PASS | 4 PASS |
| 202 | acceptance BOOT subscription, barrier, Registry publication and idle initialization | 17 PASS | 17 PASS |
| 203 | Camera READY rejects frame requests and ACK_CONSUMED completes before stream start | 239 PASS | 239 PASS |
| 204 | fixed configuration validation and caller mutation after value snapshot | 49 PASS | 49 PASS |
| 205 | real owner and initialization guards | 10 PASS | 10 PASS |
| 206 | actual FreeRTOS queue submission failure retries original command once | 50 PASS | 50 PASS |
| 207 | late accepted terminal retains identity through timeout and blocks new work | 18 PASS | 18 PASS |
| 208 | Network retirement precedes Camera STOP | 77 PASS | 77 PASS |
| 209 | typed RESTART preserves static UDP configuration snapshot | 70 PASS | 70 PASS |
| 210 | business subscription capacity failure and recovery | 11 PASS | 11 PASS |
| 211 | Camera START failure and cleanup preserve first timeout | 1265 PASS | 1265 PASS |
| 212 | revision replay rejection and STOP latch during pending QUERY | 59 PASS | 59 PASS |
| 213 | production Camera/NetworkFrames/UDP packet path to PC CRC and JPEG decoder | 96 PASS | 96 PASS |
| 214 | ARP wait prevents video and acquisition, then readiness resumes | 447 PASS | 447 PASS |
| 215 | terminal queued before first late drain still preserves elapsed timeout | 13 PASS | 13 PASS |
| 216 | command ID exhaustion reserves the final ID for real Network STOP | 46 PASS | 46 PASS |
| 217 | fully exhausted command ID retains uncertain resource ownership | 39 PASS | 39 PASS |
| 218 | foreign and non-hardware results cannot complete accepted lifecycle command | 50 PASS | 50 PASS |
| 219 | ready QUERY delivered beyond the readiness deadline is rejected | 43 PASS | 43 PASS |
| 220 | late first resubmission cannot enqueue beyond the submission budget | 13 PASS | 13 PASS |
| 221 | failed Network STOP retains ownership until explicit successful retry | 58 PASS | 58 PASS |
| 222 | dispatch abort waits accepted terminal before ordered cleanup | 72 PASS | 72 PASS |


所有正常退休场景验证 UDP PCB、Heap 和 PBUF 回到 0。场景 217 故意将编号水位预置 UINT32_MAX，保持 uncertain 和 Network 所有权，UDP PCB 仍为 1，验证资源无法证明退休时保留账目。该状态按用例预期 PASS，不能作为资源已经回收的证据。

Camera READY 专项观察到 22 个 INVALID_STATE OFFER 和 22 个 RETURN_ACK_CONSUMED。该阶段未启动实际 Camera 采集、未借用 JPEG。之后通过原 Camera START 进入流状态并有序停止，验证拒绝事务不阻塞后续采集。

## H1 首个完整接收帧契约

场景 213 使用明确的合成软件 JPEG。Pillow 12.2.0 生成 320×240 RGB 数据，完整 JPEG 为 1829 B，CRC32 为 aff37471，SHA-256 为 ee82a4784175ff6b5209db66258c3e19838b40a2ea6cd97271c46a2b47613a46。

数据经测试相机 FIFO 跨尾部描述、生产 Camera 消息协议、NetworkFrames 私有复制及 CRC、生产 UDP 分片和 lwIP 到达模拟 MAC 出口。测试从 Cortex-M 出口取得两个 UDP 数据报，倒序喂给原 PC Receiver，重组字节与输入完整一致，再由 acceptance_peer.validate_first_frame 执行独立 CRC32、Pillow verify 和 load，确认 JPEG 格式及 320×240。

该记录属于软件联合验证。真实 OV5640 输出、实际网卡收包和 PC 实时显示均为 NOT_RUN。H1 采用首个完整接收帧的重组、CRC32 和解码契约，线上严格单帧发送不在本轮范围。

## 工具正反向验证

工具测试覆盖生成工程正例和原 XML 不变，以及以下拒绝路径。

- 创建宏全局泄漏、缺失或文件级覆盖异常。
- CPU 配置漂移、分组宏变化、分组隐式继承被禁用、创建文件禁用或 C++ 覆盖。
- 原生产源重复编译、测试源被禁用、重复 Target。
- 原 CM4 下载钩子、空但启用的用户命令、生产输出目录和错误 RTE 目标关联。
- 正确 JPEG、CRC 不符、分辨率不符、损坏且 CRC 重算、截断 JPEG。
- 乱序分片经原 Receiver 重组后逐字节及解码核验。

额外 CLI 负例证明 timeout=0 在创建 Socket 之前以返回码 2 拒绝，未创建 JPEG 或结果文件。原始记录保存在 first_cortex_pass_with_warnings/peer_invalid_timeout.json，此检查所用 acceptance_peer.py 与最终输入哈希一致。

## 失败和整改记录

1. C 盘清理前的首轮夹具中，BOOT 用例遗漏 Storage record_fps=25，第三个服务初始化返回 INVALID_ARG；订阅用例将枚举 2 错当 Storage，而它实际为 CONTROL。已修正测试输入和身份。按用户指令清理 C 盘删除了这些旧运行文件，相关事实留在会话记录。
2. C 盘写满时测试 fixture 写入被截断，随后由 D 盘恢复源码；生产源码未受影响。所有后续输出转到 D 盘。
3. D 盘工具初次运行的分组禁用负例选择了不存在的显式继承值，发生 StopIteration。改为选择原来隐式启用的分组并增加 IncludeInBuild=0，保持拒绝断言。原 FAIL JSON 和 console 保存在 tools_first_failure。
4. 第一轮 D 盘 Cortex 功能测试 44 项通过，但新增聚合零初始化触发 ARMCC #188，共每种优化 4 条警告。随后将测试源中的零初始化改为指定成员初始化，保持其余字段为零。最终重新全量运行，警告数为 0。首次功能结果和编译输出保存在 first_cortex_pass_with_warnings。
5. 代码复审补齐了迟到终结优先于截止检查的问题，增加场景 215、219、220 覆盖迟到结果、就绪期限和未入队提交期限。编号耗尽场景 216、217 验证为实际 STOP 保留最后编号或保留不确定所有权。对应最终结果均通过。

6. 最终 MAP 核对纠正了独立 ControlTask 中关于旧静态栈剔除的注释。该修订仅改变一行注释，非注释字节与行数保持一致，证明见 COMMENT_CORRECTION.json。最终冻结 SHA 重新执行全部 O0/O2，44 项、各 2746 次断言通过，0 Error / 0 Warning。更正前的无警告结果原样保存在 pre_comment_full_pass，当前 final_cortex 对应更正后的最终输入。

## 最终输入

| 输入 | SHA-256 |
| --- | --- |
| udp_acceptance_controller.c | 810cc8d8dbe582f3227d8a56c6c02a82d1edb3fd59745d42d404613631f8fe0b |
| acceptance_control_tasks.c | 017c7c80694edbfabc8dd0d5c06effcd32d463514b972c512a4dd31ae8c300c0 |
| udp_acceptance_controller.h | 787c239d7d7dc5c75b214f06e0b36aad0c0e7e3aa3095df47c85d647b2837b0d |
| acceptance_controller_fixture.c | dafb27ca8b3dd4a0b778a82baf1df343bbc51870ab53755d4d7cabf47c6a4a01 |
| run_tests.py | 37ffae235073b52c2c6bd0380081c09202f912169fbfeffc1a3bee6541a8415a |
| acceptance_peer.py | 62a382f0cd65520f67b57d0ceb7e8a6be0ec24e0b17bdcd473f161058e28b08d |
| test_tools.py | b87153c4e579bf0c062f532e40e7013c9c9ace6de2b14947f7c77a3aa1e5f5b5 |


完整逐次结果与编译命令见 [Cortex 结果](Evidence/Tests/final_cortex/results.json)、[编译记录](Evidence/Tests/final_cortex/commands.json) 和 [工具结果](Evidence/Tests/final_tools/results.json)。证据目录清单及文件哈希见 [TEST_SHA256SUMS.json](Evidence/Tests/TEST_SHA256SUMS.json)。

## 复现与限制

在配置 ARMCC5、Unicorn 2.1.4、pyelftools 0.32 和 Pillow 12.2.0 的环境中，从隔离候选根目录使用全新 D 盘运行目录。

~~~powershell
python -B Tests/Ethernet/UdpVideo/Acceptance/run_tests.py D:/acceptance-new-run
python -B Tests/Ethernet/UdpVideo/Acceptance/test_tools.py --output D:/acceptance-tools-new.json
~~~

run_tests 默认执行全部 O0/O2 用例。命令中的 case 和 optimization 选项仅用于诊断，最终证据均来自全量默认运行。旧测试的指令上限和源码保持原样，新增测试使用独立的仿真执行预算。

生产 MAC/DMA、Cache/MPU 的真实行为、NetworkTask 实板栈高水位、硬件吞吐及长稳仍为 NOT_RUN。本报告不构成进入实板阶段的自动授权。
