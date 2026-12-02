# ControlTask 接入可行性

结论为 SOURCE_DERIVED_FEASIBILITY。原 Control 任务身份、服务发布、命令复制及结果订阅足以承载验收入口。实际编译、链接和调度证明尚未执行。

## 入口选择依据

| 冻结源码位置 | 事实 | 设计要求 |
| --- | --- | --- |
| CM7/ApplicationV3/Core/app_tasks.c 的 App_TasksCreate | 原服务清单创建完成后调用 ControlTask_Create | 保持原启动调用者 |
| CM7/ApplicationV3/Tasks/service_tasks.c:485 | AppV3_ControlRun 为 static | 入口不能通过同名外部函数替换 |
| 同文件:573 | ControlTask_Create 公开定义，任务描述引用静态 ControlRun | 在测试编译清单中替换创建入口 |
| 同文件:23 | s_control_stack[768U]、8 字节对齐 | 沿用 3072 B Control 栈 |
| 同文件:546 | AppV3_CreateThread 检查调度前状态和唯一创建位 | 复用原 TCB、xTaskCreateStatic 与 App_EventsAttach |
| CM7/ApplicationV3/Core/app_services.c:39 | 固定服务清单 | 保留 Camera、USB、Storage、Network 各自原任务 |

简单新增一个同名 AppV3_ControlRun 无法改变原静态函数指针。全局改名宏会影响其他翻译单元中的声明和调用，工程方案限定宏只存在于验收 wrapper 内。

## 验收 wrapper 的结构

后续拟新增的文件为 Tests/Ethernet/UdpVideo/Acceptance/acceptance_control_tasks.c。以下为设计示意，本轮未创建该 C 文件。

~~~c
#define ControlTask_Create UdpAcceptance_ProductControlTaskCreate
#include "../../../../CM7/ApplicationV3/Tasks/service_tasks.c"
#undef ControlTask_Create

#include "udp_acceptance_controller.h"

/* 定义验收运行入口与唯一公开的 ControlTask_Create。 */
~~~

宏放在所有 include 之前，使原 service_tasks.h 中的声明与原创建函数定义一同局部改名。原文件的相对 include 路径仍按原文件所在目录解析。undef 后的公开创建函数建立原 RUNTIME_TARGET_CONTROL、名称 Control、s_control_stack、优先级 2、boot_events=0 的静态描述，entry 选择验收运行函数，最终调用原 AppV3_CreateThread。

生成工程必须排除原 service_tasks.c 的独立编译项，只编译一次 wrapper。AppV3_ServiceRun、AppV3_CreateThread 和原静态资源由包含的原文件提供一个定义。原服务 Registry、Core 的调用和各 Service 运行入口继续链接这些定义。原生产 C/H 无需增加条件宏、weak 函数、回调注册点或可修改的入口指针。

此测试编译单元依赖原私有符号，因此固定 service_tasks.c 的 SHA-256，输入变化时生成器拒绝继续。后续 MAP、调用图及编译命令必须证明原文件没有被独立重复编译，公开 ControlTask_Create 只有一个有效定义，实际登记的是验收入口。原产品 ControlRun 和局部改名创建函数可由链接器删除，不能预先把删除结果记为 PASS。

## BOOT 与业务循环

验收运行函数保留以下原启动顺序。

1. 在任务运行期有效的栈对象中保存 started=xTaskGetTickCount()、事件循环和启动队列。
2. AppV3EventLoop_Init，owner 为 RUNTIME_TARGET_CONTROL。
3. AppV3_GetStartupQueue。
4. AppV3EventLoop_Subscribe，复用原 AppV3_StartupReadable，context 指向任务全生命周期有效的 started。
5. App_TasksReleaseBoot。
6. 保留原初始化失败停驻、AppV3_CheckStartupDeadline 和 1000 ms 启动上限。
7. AppV3_BusinessReady 后只登记一次验收订阅，成功前不接纳调试命令。
8. 每轮 AppV3Business_Drain，再推进验收状态机，再执行事件等待。沿用每批最多 4 条结果及必要让步，回调保持短时无阻塞。

验收 Control 不创建第二套服务初始化，不直接调用 AppV3_CameraInit 或 AppV3_NetworkInit，不伪造 Registry 已发布或启动完成位。源代码的 AppV3_InitService / AppV3_ReportInitialization / AppV3_DrainInitialization 继续承担原有责任。

## Service Registry 与 Mailbox

AppV3_StartServices 按固定清单创建服务。所属任务收到 BOOT 后初始化实际实例，发布 Record 并报告 Control。Record_Open 在真实任务上下文执行，检查 owner 对应的原服务实例，关闭刚取得的引用后返回。Record 每服务最多 4 个引用持有者，验收不长期持有引用。

NetworkService_RequestConfig 先校验 16 B Config，再通过 AppV3Mailbox_RequestNetwork 按值复制进 32 B 命令。Mailbox 从实际已登记任务推导 requester，禁止自请求和未登记调用。所有验收命令由 ControlTask 提交，Keil 仅修改测试输入值。

## 结果订阅

service_events.c 固定提供 3 个业务订阅槽，验收使用一个 RUNTIME_TARGET_COUNT 通配订阅，静态 context 覆盖任务生命周期。Control 没有 AppV3Business_TakeResult 对应的普通任务结果槽。结果经原 AppV3Business_Drain 验证、路由后同步回调。

回调只按值记录事件。匹配键为 requester=CONTROL、service、command_id，operation 来自本地 pending 快照。还需检查 real_hardware、result、hardware.state 和同一服务的递增 sequence。sequence 是结果发布序号，不能当作 Camera stream_epoch。回调不递归 Drain，不阻塞等待，不保存 event 指针，不在回调中撤销自身 ticket。

原 Supervisor 在首次计划时惰性订阅，并使用独立 Command ID 和固定 DHCP HTTP 参数。验收运行循环不发起 Supervisor 计划，也不调用 Supervisor_Poll 推进业务计划。验收控制器独占本轮 Camera/Network 生命周期命令，避免两个来源共享 CONTROL requester 时发生编号冲突。

## 隔离与可验证范围

本轮只读脚本检查了 1487 个生产 C/H 和 9 个原 MDK 配置文件，保存逐文件 SHA-256。源码与原工程对基线 Diff 为零。wrapper、controller、生成器和独立 uvprojx 均仍是计划文件。

静态检查不能替代后续 ARMCC5 编译、链接、Control 栈深度和真实任务调度验证。对应门禁见 [风险与阻塞](A0_A1_RISKS_AND_BLOCKERS.md)。
