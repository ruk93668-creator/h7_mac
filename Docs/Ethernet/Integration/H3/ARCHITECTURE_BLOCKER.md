# H3 独立 V3 Test Service 接入阻塞

日期：2026-12-05。M1：`50ed5bcdcd4e680ad551d7a8975dda7771dd9d07`；main：`851c1115fe097f7fd2e0bdcaa5f7b3f8c03feb71`。

状态：**H3_ARCHITECTURE_BLOCKED**。用户明确要求独立注册的V3 Test Service，拒绝以Control-owned门面替代。本次仅只读审计和文档归档，不实现替代控制器，不修改生产C/H、正式工程、RTE或实板。

## 最新授权边界

仅执行H3。H2 Closure专项重测、H4长稳、H5异常恢复、独立MPU/DCache实板专项均已取消本轮执行，不把这些取消项追加为本次合并的硬件门槛。H3内的正常STOP/资源退休仍必须验证。

H3 PASS并完成临时代码清理、正式三目标0E/0W及所列软件审计后，用户已条件授权创建正式PR和合并main；当前条件未满足，不创建PR或合并。MDIO+66根因仍NOT_PROVEN，必须记录本轮变化；若实际影响链路/视频，H3必须FAIL。

## 实际源代码证据

| ID | 冻结源码位置 | 事实与影响 |
|---|---|---|
| H3-B01 | `CM7/ApplicationV3/Core/app_services.c:39,98,138,195,276` | Registry为私有静态四服务清单，任务创建、Record、BOOT必需集合和实例校验同源。没有公开动态登记Test Service的API。仅新建test.c不能成为合法V3 Service。 |
| H3-B02 | `Common/Inc/runtime_event.h:9-15`；`CM7/ApplicationV3/Tasks/service_tasks.c:135,155,607` | 已有6种固定任务身份；Supervisor私有组件表只有原4项。独立测试身份、监督器步骤、静态栈/TCB和BOOT登记没有扩展接口。不得使用范围外ID或冒充Control。 |
| H3-B03 | `CM7/ApplicationV3/Runtime/queue_pool.c:7,11`；`Core/app_messages.c:12,45`；`Runtime/service_record.c:73` | 12消息槽=8业务通道+4正式邮箱，4信号槽=4Record，配额已满。额外Mailbox/Record不能靠现有空余槽实现。须明确测试构建静态预算，不能绕过池设计另起一套资源框架。 |
| H3-B04 | `CM7/ApplicationV3/Services/Network/network_service.c:564,835,850` | START/STOP/RESTART同时在提交及消费侧要求CONTROL。即使先增加独立TestTask，其直接转发资源命令仍会合法拒绝。禁止伪造requester、替换身份检查或放宽正式权限。 |
| H3-B05 | `CM7/ApplicationV3/Runtime/service_record.c:67,99`；`Runtime/service_mailbox.c:107,115` | Record还核对Registry实例；邮箱拒绝向自身Service提交。因此把额外邮箱简单命名为CONTROL，或换个函数名，也不能自动变成合规的独立Service。 |

以上是当前构建模型和调用契约的接入限制，不是已发现新的网络硬件FAIL。全部源文件现算SHA与M1原Git blob一致，见ARCHITECTURE_SOURCE_AUDIT.json。

## 为什么链接包装不满足本次要求

包装Supervisor Poll可以保留原ControlTask、栈/TCB/BOOT，并调用公开API、订阅真实结果；但这只是Control所有的测试适配模块，不会创建独立Registry/Record/身份/Mailbox。用户已经明确拒绝此替代，当前不实施。

既有 `Tests/Ethernet/UdpVideo/Acceptance/` 是旧独立Acceptance ControlTask，不能直接搬来启动本轮H3。正式工程的program_cm4.ini还指向旧绝对CM4 HEX，后续独立验收构建必须绑定本轮下载产物；目前不更改或使用下载设置。

## 解锁所需的明确架构决定

必须同时闭合两项，单独加一个Task或换名字不够：

1. 明确允许仅验收派生构建临时扩展Registry、任务身份、Record/Mailbox、静态预算和BOOT关联；正式产品C/H及工程原字节保持M1，所有测试变体输入、差异和移除方法单列审核。
2. 明确独立Test Service与CONTROL资源权限的合法交接。可设计真实消息回流：Control→Supervisor→Test Service；Test Service→V3真实结果→Supervisor(Control)→NetworkService。最终Network资源请求仍来自真实Control，保留正式异步终结和Lease契约。该回流拓扑不同于独立TestTask直接调用NetworkService，需先确认，不能擅自解释为已满足原字面链路。

若坚持独立TestTask必须直接调用NetworkService资源API，同时不允许修改任何正式准入契约或提供上述转交路径，当前约束不可同时满足。不能通过伪造ACK或降低权限制造可行性。

本报告不申请修改产品功能。未开始临时业务实现、生成验收镜像、烧录、复位、清除MDIO首故障或进行任何硬件测试。
