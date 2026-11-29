# H7 实板生命周期验收预检

方案状态为 READY_FOR_REVIEW。实板状态为 NOT_RUN。使用 H4 实际读回匹配的 CM7 验收固件，软件候选 5768c9f9afaf248cdcf4e1d155dce11c69a71b2c。以太网使用 PC「以太网 3」。H6 首故障仍为 NEEDS_FIX，操作者在 H7 前已确认其控制命令和活动、未确认资源位全部为 0。

## A 100 轮 START/STOP

复用 Tests/Ethernet/network_board_acceptance.c 中 mode 1。该模式启动 Camera 与 Network，使用 DHCP 和 HTTP Listener。启动成功须在监督器确认 active=0x09 后满足 flags & 0x07 == 0x07。板端就绪后维持 1000 ms，然后走真实监督器 STOP。只有 active 和 uncertain 都归零才增加 completed，下一轮由固件启动。

实际参数在独立审核后由操作者于 phase=0 输入，g_n5_command 最后写入。H6 退场已核对，开始前需操作者经 Keil 复位回 IDLE；保留原 H6 记录和 H7 新基准。PC 在首次开始前开启专用网口抓包。

~~~text
g_n5_cycles = 100
g_n5_dwell_ms = 1000
g_n5_ready_ms = 30000
g_n5_command = 1
~~~

准备保存以下证据。若出现 phase=5，记录 completed、first_fault、active、uncertain、driver.first_mdio_fault 与当时网络错误计数，保留失败轮次。由操作者按批准流程有序停止后读回资源，记录失败轮次并等待审核。

- 运行前、中途和结束的 Keil Command 快照，记录 phase、completed、active、uncertain、first_fault，及能读取的 Network、Camera、MAC/DMA、TCP/UDP、PBUF、发送段池和首次故障。
- 原始 PCAPNG 保存板卡的 ARP、DHCP、HTTP。DHCP 使用板卡 MAC 和事务 ID 关联。DHCP 重试或 ACK 数量作为网络旁证，轮数以固件的 completed 为准。无实际 TCP 数据流时，连接级有载 Drain 标记 NOT_VERIFIED。
- 本部分合格终态应为 phase=4、completed=100、cmd=0、active=0、uncertain=0、first_fault=0。已批准样本快照和抓包都通过时，结论限定为 100 轮 START/STOP。
- 当前固件只保留累计轮数、当前状态和首故障。现有入口不保留逐轮 START/STOP 返回值、STOP 确切耗时、每轮完整租约及栈快照。没有日志覆盖的字段记为 NOT_VERIFIED，终态通过不得替代逐轮观测。

## B 独立 RESTART 与第 100 轮后的再启动

NetworkService 生产邮箱定义 NETWORK_SERVICE_RESTART，生效前须由已登记、合法任务发起。当前验收入口只识别命令 1、2、3。Supervisor 的 Network Recover 映射为 STOP。当前验收固件里没有找到从 Keil 命令或验收 Control 入口提交独立 RESTART 的批准路径。进入 DONE 后本入口也不会在同一会话接纳后续 START。

独立 RESTART、同一会话第 100 轮之后再启动及缺失的逐轮日志保持 BLOCKED，等待批准的 Control 调用或只读观测方案。Keil RST 或将 START/STOP 重新跑一轮只能证明不同路径，不能充当上述证据。在现有固件上可先取得 A 项的限定结果，整阶段 H7 的通过结论等待补证。

H7 运行结果与 H6 失败记录各自独立保存。H5 未执行。
