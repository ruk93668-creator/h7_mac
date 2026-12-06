# 旧 Network 类型化背压契约迁移

冻结候选：`78278968afafe881f8bda2584c490206ef9a191a`。保留文件：`Tests/ApplicationV3/startup_test.c` 中 `Test_NetworkTypedBackpressure`，由原生产 runner scenario143 调用，O0/O2 均不跳过。

M1 的强制要求是其他业务任务不能绕过 Supervisor 启停 NetworkService。旧测试以 IPC START、Camera RESTART 成功为前提，和该要求直接冲突。当前真实结果应保留为 FAIL / CONTRACT_SUPERSEDED；不将其解释为当前合法资源准入路径的 PASS。旧历史 PASS 保留其原提交含义。

原函数 24 个 CHECK 站点的表达式与顺序完全未改，指纹：`41174d5596d1eed0864943b26171545f37104976c1254f1faf86920c0f564e57`。下表序号由 `audit_legacy_assertions.py` 的同一解析方法给出，循环中的站点仍执行原循环次数。

| 原站点 | 原断言职责 | 当前覆盖与说明 |
|---|---|---|
| 1 | 真实服务初始化 | 新 case17 的 Test_StartBusiness，所有生产 Record/邮箱/启动屏障仍执行 |
| 2–3 | USB 四条 QUERY 填满 Control 结果队列 | case17 保留相同四次真实 UsbService_Request 及 ServiceStep |
| 4 | IPC 类型化 START 入队 | Mailbox 值复制仍由 case17 验证；资源请求准入改由 case10 明确拒绝，不能宣称 IPC 仍可启动网络 |
| 5 | CONTROL 三条 QUERY 与另一 requester 的相同 ID 共用四槽 | case17 同一实际 Network 邮箱按原容量排队 |
| 6 | 队满时 Camera RESTART BUSY | case17 测 Mailbox 入队满及结果预留撤销；case10 测生产 API 越权拒绝 |
| 7 | 处理旧请求时 Control 终结背压 | case17 真实 CompleteHardware 返回 BUSY、Receive 输出不变；case9 测完整 Service/Supervisor 真实终结背压 |
| 8 | IPC 原终结未交付时 TakeResult BUSY | case17 原 requester / command_id 查询结果未完成 |
| 9 | IPC 尚有终结预留时另一请求 BUSY | case17 同一真实 ReserveResult / CancelReservation 路径 |
| 10 | Camera 初次队满未遗留结果预留，可原样重投 | case17 出队一个槽后相同 ID 的 Mailbox 重投成功；不等同生产 Camera RESTART 授权 |
| 11–14 | 结果背压、Drain 四条、再 Flush 一条 | case17 真实 pending、Flush、Drain(4)、Drain(1)；不清 pending 伪造成功 |
| 15–16 | IPC 按原身份取得真实运输终结，且只能取一次 | case17 相同 requester、ID、state/result 载荷及随后 NOT_FOUND；该报告是 Mailbox 层测试载荷 |
| 17–18 | CONTROL FIFO QUERY 终结 | case17 逐条 Receive/Complete/Drain；case2/3/4 对应实际 Network QUERY 就绪证据 |
| 19 | HTTP 活动、无 Echo UDP PCB | case2 Static HTTP、case3 DHCP HTTP、原 scenario141 保留实际路径 |
| 20–21 | 最后一条 Camera 命令消费并交付结果 | case17 真实 Mailbox 消费与 Drain；case10 单独要求 Network 消费侧拒绝越权资源命令 |
| 22–23 | Camera 独占终结位置、取回后 NOT_FOUND | case17 相同 requester/ID/result，取回一次后 NOT_FOUND |
| 24 | HTTP→Echo 真正完成一次停止和再启动 | 原 scenario144 保留 CONTROL 所有者的实际 HTTP/Echo RESTART 断言；新 case5 覆盖 Supervisor HTTP→UDP_VIDEO 的正式产品模式切换。旧 Camera 直接 RESTART 行为不再合法 |

没有增大邮箱、扩大终结队列、降低错误检查或增加生产测试绕过宏。低层 Mailbox 的值复制与预留契约和上层资源准入分开验收。全部原 1381 个断言的有序保留由机器审计证明；当前有效业务契约必须通过新增实际生产测试，不以旧准入断言的失败替代新覆盖。
