# H3 验收派生构建与权限边界

日期：2026-12-05。正式产品基线为 `50ed5bcdcd4e680ad551d7a8975dda7771dd9d07`。

本文件落实用户对独立注册 V3 Test Service 的补充授权。仅验收派生构建可以扩展 Registry 和静态预算；正式产品仍为四服务，所有生产 C/H、正式工程、Scatter 和 RTE 原字节保持不变。此前接入阻塞及其证据保留在 `82072eb` 历史提交中，不把解锁授权写成硬件 PASS。

## 真实消息路径

```mermaid
sequenceDiagram
  participant C as 原 ControlTask
  participant B as Control 所有的临时桥
  participant T as 独立 H3Test Service
  participant S as 正式 Supervisor
  participant N as NetworkTask / NetworkService
  C->>B: 原 Supervisor Poll 的验收链接包装
  B->>T: 真实16B Mailbox ARM(run_id)
  T-->>C: 真实 Business Event 测试终结
  C->>B: 原 Business Drain 分发订阅结果
  B->>S: ConfigureNetwork / StartNetwork
  S->>N: 原32B Network Mailbox，真实 Control requester
  N-->>S: 真实异步结果及就绪查询
  B->>S: Read 复制公开状态
  B->>T: RUNNING 测试记账
  T-->>C: 真实测试终结
```

STOP/RESTART 同样先通过测试邮箱和真实 Event，再由 Control 调用正式 Supervisor。测试服务的 ARM/RUNNING/STOPPED 是测试记账；其普通 ACK 的 `real_hardware=false`，绝不是网络硬件 ACK。网络运行确认使用正式 Supervisor 已匹配的真实结果，不能以命令入队、测试 ACK 或 `completed_revision` 代替资源事实。

## 独立登记及资源

`Tests/Ethernet/MainH3/prepare.py` 从冻结 Git blob 提取生产构建输入至新输出目录，在 `derived/` 中生成三份明确列出的测试变体：

| 变体 | 正式产品 | 验收派生构建 |
|---|---|---|
| app_services.c | Camera/USB/Storage/Network 四项 | 追加 H3Test_Init/Discard/Run、独立实例和栈 |
| runtime_event.h | 原身份0–5，COUNT=6 | 原身份不变，H3_TEST=6，COUNT=7 |
| queue_pool.c | 12消息槽、4信号槽 | 13消息槽、5信号槽 |

测试任务使用 `AppV3_CreateThread()`、原 `AppV3_ServiceRun()`、Record、Mailbox、EventLoop 和 BOOT。独立栈768字、优先级1；原Control的768字栈、TCB和入口保持原实现。原任务优先级不变。TCB、事件表和Record表随派生COUNT扩大，实际链接用量由MAP/ELF核对。

八条业务消息通道及队列深度4不变。第五份初始化报告遇满队列，原ServiceRun保留报告并重试；原Control限量排空，全部五份真实初始化结果齐全后才放行业务。不得伪造第五份INIT或绕过BOOT。

生成文件中的相对头文件引用固定到原生产快照路径；目标级 `--preinclude derived/include/runtime_event.h` 保证所有CM7编译单元使用同一身份范围。工程审计检查Target、Group、File配置，防止某个单元覆盖该定义。CM4不引入测试身份，既有跨核消息字段和原身份值不变。

## Control 接入

仅临时 `h3_poll_link.c` 使用 ARM Linker `$Sub$$AppV3Supervisor_Poll`。原ControlTask照常执行真实Business Drain和Poll调用；包装调用 `H3Control_Poll()`，后者调用 `$Super$$AppV3Supervisor_Poll` 推进原监督器。必须以最终MAP/反汇编证明调用关系，不能只凭源码函数名。

TestTask没有NetworkService启停权限，也不冒充CONTROL。它不持有PCB、DMA、Camera Lease或网络JPEG指针。Control桥只使用公开Supervisor接口，以及不分配资源的公开配置校验器；不修改正式内部状态。它保存按值配置，不新增资源生命周期框架。

## 命令及错误

`g_h3_command` 为32B值对象：version、revision、operation、run_id、16B网络配置。调试器先填写载荷，最后发布递增revision。START=1、STOP=2、RESTART=3。默认静态地址沿用正式板级 `192.168.50.2/24`，接收端 `192.168.50.10:5600`，UDP Video Profile=1。

在途时新revision被延后，不消耗其watermark，不要求清空pending。非法配置在旧网络停止前拒绝。H3只允许Camera+Network场景，不引入USB/Storage混合负载测试。超时保留首错和真实在途身份，必要时通过正式Supervisor STOP加入收尾；仍未证明退休时标记失败并保留pending/uncertain，不能清零伪造成功。

默认命令NONE，不自动启动Camera、MAC、DHCP、HTTP或视频。用户实板运行前必须先启动PC收包和抓包，再提交START；否则不能声称完整捕获了固定数据窗口。

## 文件与构建隔离

| 路径 | 职责 | 最终干净产品候选 |
|---|---|---|
| MainH3/Temp/ | 测试Service、Control桥、链接包装 | H3 PASS后移除 |
| MainH3/prepare.py、build.py、audit_image.py | 独立派生工程与软件审计 | 测试专用，不进产品编译 |
| MainH3/Regression/ | 实际V3和FreeRTOS Queue离线回归 | 按长期测试清单单独审核 |
| MainH3/Host/ | PC接收、显示、抓包复核和光学离线分析 | 可复用离线工具，不进产品编译 |
| output/h3_v3_acceptance_build_*/ | 生产快照、变体、独立uvprojx、AXF/HEX/MAP和日志 | 本机产物，不提交Git |

独立工程清空旧CM4外部烧录脚本，关闭Debug自动下载和外部构建钩子。软件构建仅执行UV4 rebuild，不含下载、复位或探针访问。正式 `h7_mac.uvprojx` 不反向依赖测试目录。

## H3及合并门禁

软件PASS不代表实板PASS。H3须满足用户全部12项标准，包括至少100帧连续有效数据、全固定窗口接收平均≥25FPS、真实视频显示、CRC/序号/重组错误0、正常STOP退休、DMA/MAC错误0、MDIO变化和真实光学端到端延迟统计。

光学软件绘制提交年龄不是物理画面呈现延迟。没有合格的同屏实拍、时基和曝光/读出证据时，物理P50/P95/最大值保持NOT_VERIFIED。任何硬件FAIL立即停止合并。

本轮不追加已取消的H2 Closure、H4、H5和独立MPU实板专项。H3 PASS后才移除临时代码、执行正式CM7 JPEG/Raw/CM4最终0E/0W回归和干净候选审核。用户条件授权的PR/main合并尚未触发。
