# 控制器代码与隔离复审

审查范围：基线 29ae20f 至本轮工作树的完整源码差异。控制器的内部独立只读复审未发现新增必修问题；此结论供后续人工独立审核使用。

| 项目 | 实现证据 |
|---|---|
| 按值接纳 | udp_acceptance_controller.c 的 AcceptanceForeground_t、Acceptance_AdmitForeground；没有调用者指针 |
| 原 QUERY 身份 | Acceptance_Begin/Result/AdvancePending；原 service/requester/id/sequence、real_hardware 和 accepted 检查保留 |
| 前台优先 | UdpAcceptance_Poll 在 AdvancePending 后仅当真实 pending 消失才 DispatchForeground，先于下一次自动 QUERY |
| STOP/异常 | Acceptance_CancelForeground 只清前台；STOP、Abort、QUERY 超时、失败及 first_fault 均阻断旧槽 |
| 水位与重放 | ReadCommand 在 BUSY 分支提前返回，只有接纳或终结拒绝才消耗 observed_revision/水位 |
| 资源与超时 | 原提交预算、接受后截止期、晚到真实终结、STOP 编号预留及首故障保留规则继续使用 |
| ABI | Command 24 B，Status 188 B，pending_id/network/camera 原偏移 36/68/112，ARMCC 运行验证 |
| 生产边界 | 无 NetworkService、NetworkFrames、Camera、MAC/PHY、lwIP、MPU/DCache 或正式 Keil 修改 |

旧 201–222 测试全部保留。201 增强 ABI 断言；212 增强 STOP 和 revision 重放时 pending ID/accepted/terminal_count 不被伪造的断言。新增 223–237，不删旧失败、不降低预期。详细逐项结果位于 Evidence。

新独立工程仍仅在验收目标的生产 service_tasks.c 上应用文件级 ControlTask_Create 宏替换；验收 Control 使用原 CONTROL 身份、原静态栈/TCB、AppV3_CreateThread 和 BOOT 屏障。没有 include 生产 .c，没有新增任务、队列或生产 Hook。项目配置检查覆盖 Target、Group、File 继承和有效编译选项，产品构建没有反向测试依赖。

构建工具发现并关闭两项 P2：文档夹具误分类、缺失依赖可能通过。原 FAIL 和首次补审不改写，分类正反向及依赖完整性测试均加入最终25项工具回归；同一原产物最终 post_audit_02 通过。

边界和非目标见 COMMAND_CONTRACT.md。旧 QUERY 健康策略、生产生命周期和视频数据路径未重设计。新镜像没有进行下载或实板验收。
