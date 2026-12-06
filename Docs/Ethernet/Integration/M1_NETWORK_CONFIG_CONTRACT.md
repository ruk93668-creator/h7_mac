# M1 Network 配置与命令契约

实现基线为 M0 产品白名单选择的生产候选 `78278968afafe881f8bda2584c490206ef9a191a`。复用 `9af62c56e72c528a95b78454b363bbfdf3ad44f0` 已验证的纯中文注释版本；不合并开发支线。

## 配置按值复制

`NetworkServiceConfig_t` 保持 V1 的 **16 B**，`AppV3MailboxNetworkCommand_t` 保持 **32 B**。其他 Service 的命令没有扩大，消息布局与既有 IPC wire ABI 不变。ARMCC5 编译期检查尺寸、4 B 对齐及所有字段偏移。

| 偏移 | 字段 | 契约 |
|---|---|---|
| 0 | version / uint8_t | 必须等于 NETWORK_SERVICE_CONFIG_VERSION（1） |
| 1 | size / uint8_t | 必须等于 NETWORK_SERVICE_CONFIG_BYTES（16） |
| 2 | address_mode / uint8_t | 底层旧接口保留STATIC、DHCP、显式回退；正式Supervisor仅接纳STATIC/DHCP |
| 3 | service_mode / uint8_t | Echo、HTTP、UDP Video 互斥；正式 Supervisor 只公开 HTTP/UDP Video |
| 4 | peer_ipv4 / uint32_t | UDP Video 对端主机序 IPv4 整数，不是内存中网络字节序的 ip4_addr.addr |
| 8 | peer_port / uint16_t | UDP Video 对端端口，必须非零 |
| 10 | profile / uint8_t | UDP Video 必须为 V1（1） |
| 11 | reserved[5] | 必须全零 |

HTTP/Echo 的 peer_ipv4、peer_port 和 profile 必须为零，不能静默忽略不同模式的参数。配置不包含调用者指针；Mailbox 入队返回前同步复制16字节，调用者之后改写原对象不影响已排队事务。

`NetworkService_ValidateConfig(const NetworkServiceConfig_t *config)` 是纯校验入口：NULL、未知版本/长度、非法模式/保留位返回 SYS_ERR_INVALID_ARG；不访问 lwIP、不分配资源、不触发 Stop，可由 Supervisor 在改变旧实例之前调用。

## 静态与动态地址

本轮保持已验证的地址布局和协议资源，不扩展 Mailbox ABI。STATIC 本机地址固定为 **192.168.50.2/24**，gateway 为0；配置选择地址模式，不提供任意本机静态IP/掩码/网关字段。DHCP沿用现有 EthNetworkAddressConfig，申请窗口为30000ms。下层legacy显式回退也保留，但正式Supervisor在改变期望值前拒绝该模式，避免30秒回退与30秒就绪期限竞争。任意本机静态地址扩展属于后续明确ABI/配置任务，不能把当前V1误说成支持任意本机IPv4配置。

UDP目的地址排除0.x、127.x、多播/保留地址，端口非零，Profile为1。STATIC可立即核对目的同子网、非本机、非网络/广播地址；DHCP等实际IP/掩码可用后由 NetworkTask 检查合法连续掩码、双方普通主机和同子网。校验失败走既有故障/退休路径，不修改旧实例配置。

当前 UDP Video 是自定义28 B头完整JPEG分片，数据报最多1392 B；不是RTP/JPEG，不引入RTP或RTSP。

## 配置所有权

- Supervisor 持有 Desired、已确认 Active 与当前 Pending 的独立值快照；提交配置本身不启动业务。
- NetworkTask 独占 `pending_config`、`active_config`、`recovery_config`。Pending 在事务未终结期间不能被后续邮箱命令覆盖。
- NetworkService 只有在接口和所选模式资源建立成功后提交 `active_config`；初始化失败不把失败配置当作活动配置。
- 这里的 Service Active 表示实例资源建立，不表示 Link/IP/当前模式端点已经就绪。Supervisor 必须等真实异步 ACK 后再用匹配 QUERY 完成模式就绪门禁。
- 自动 MDIO 恢复只使用首次故障捕获的完整 `recovery_config`，旧资源退休后最多重建一次；用户显式 STOP/RESTART 被拥有者接纳后取消自动恢复快照。

## 正式调用与准入

正式业务调用链为 ControlTask → Supervisor → NetworkService 公共 API → Network Mailbox → NetworkTask。生产源中只有 Supervisor 提交网络资源操作；不能由 Camera、USB、Storage、IPC 或 ISR 直接启停 NetworkService。

`NetworkService_Request` 保留旧命令编号及 argument ABI。仅 QUERY 可由其他合法登记任务提交；START/STOP/RESTART/CONNECT/CLOSE_CLIENT 等资源操作要求 Control 身份。类型化 `NetworkService_RequestConfig` 仅接受 START/RESTART，并要求 Control 身份。非法配置在入队前拒绝，不产生业务回执，不停止旧实例。

准入同时在消费侧检查真实 Mailbox requester：直接经低层邮箱投递的非Control资源命令得到带原身份的失败终结，不改变资源状态。生产实现没有测试绕过宏或通用伪造 requester 的入口。既有 Queue/Record 继续负责命令单调编号、唯一终结预留及结果背压。

## 受理、实例与就绪

SYS_OK 的公开 API 返回值只表示命令按值入队。原 Service START/RESTART 成功终结表示实例创建已完成，不承诺外部链路、DHCP或ARP已完成。

Supervisor 必须把实例拥有事实与实际就绪分开：HTTP 要求真实 Link/IP/Listener flags 为7；UDP Video 要求 Link/IP/ARP与帧准入 flags 为0x13。未达到门禁时继续持有Camera依赖并使用真实 QUERY；不能以配置赋值、入队或旧状态镜像制造 Active。

STOP 成功终结只在UDP私有视图/PCB、HTTP源、TCP应用环与lwIP PCB/TIME_WAIT、原Camera事务及私有token、DHCP/ARP/netif和MAC/DMA均退休后发布。失败保留未退出资源及真实故障；Pending不能通过清零伪造终结。

## 历史测试边界

旧 U1-A TypedBackpressure 用例曾允许 IPC START 和 Camera RESTART。这与 M1 的正式单一控制政策不同。M1 保留历史文件/失败记录，测试按真实职责适配为独立 Mailbox 背压与业务越权拒绝验证；禁止增加生产绕过宏、删除断言或把非法资源操作改写为成功。

本合同的验证结果、构建与逐项测试由最终 M1 报告汇总。本文件不表示实板通过；MDIO新增66次根因仍为 NOT_PROVEN，旧H2/H3–H5与正式产品联合硬件门禁继续保留。

## 自动恢复业务观察

`AppV3HardwareReport_t.flags` 与只读状态镜像增加 `NETWORK_SERVICE_RECOVERING` (`0x20`) 位，不改变结构尺寸。此位由 NetworkTask 在 `recovery_pending || recovery_wait_ready` 时发布，覆盖旧资源退休、500 ms 冷却及新实例端点就绪等待。正常 HTTP 的 `0x07` 与 UDP Video 的 `0x13` 不变。

Supervisor 使用真实 QUERY 回执的当前 state、result、ready 位和 recovering 位推进业务，不跨任务读取 `g_network_status`。已有自动恢复最大等待为 130 s 资源退休、500 ms 冷却和 30 s 就绪；超过截止仍必须沿真实 STOP 路径收尾，不能通过清除 Pending 或资源标志制造完成。

自动恢复成功后仍保留首次运行 `first_fault` 及 MDIO 现场。历史首错不单独代表当前服务不可用；当前 ACTIVE、就绪和恢复中事实分别判断。用户显式 STOP 取消恢复，新显式 START/RESTART 才沿既有规则建立新的运行事务。
