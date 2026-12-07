# Ethernet 产品状态与 CM4 纯展示模块

状态：`MODULE_SOFTWARE_READY / ROOT_INTEGRATION_PENDING / HARDWARE_NOT_RUN`。

输入为 `80dba0c5` 的独立 `codex/h7mac-product-ethernet` 工作树。本提交不修改共享 IPC、Supervisor、Keil、MAC/DMA/lwIP、任务数量或网络生命周期。`b6adcafcbaa77006f0e1b232aa3db312530bf4e5` 中的网络结构和本模块使用的命令字段与输入相同，因此未替换或修改 Common 文件。

## 接口和资源边界

```c
SysResult_t NetworkService_ReadProductStatus(IpcProductNetworkStatus_t *status);
SysResult_t ProductNetwork_Render(const IpcProductNetworkStatus_t *status,
    bool fresh, bool pending, ProductNetworkView_t *view);
SysResult_t ProductNetwork_MakeEnabledIntent(uint32_t enabled,
    IpcProductCommand_t *intent);
SysResult_t ProductNetwork_MakeProfileIntent(uint32_t address_mode,
    uint32_t service_mode, uint32_t peer_ipv4, uint32_t peer_port,
    uint32_t profile, IpcProductCommand_t *intent);
```

`network_service.c` 仅在 NetworkTask 原有轮询完成后采样。新增 `network_product.c/.h` 解释本核值类型事实、保存短临界区快照并计算速率，不申请 PCB、PBUF、DMA、队列或新任务。Getter 只复制发布值，不读取 `g_network_status`、netif、PHY、MAC 或发送统计。不接受 ISR；未发布、服务撤回或超过 1,000 ms 返回错误且保持输出不变。时间和计数差使用无符号回绕规则。

纯 CM4 展示模块输出七行固定 32 字节 ASCII 文本；不操作 OLED、共享区或 Mailbox。`fresh` 来自 CM4 接收时间，过期和缺少有效位显示 `N/A`。`pending` 只作展示，不假定命令已经成功。命令构造器只接受明确的 0/1 Enable，不实现 Toggle；所有身份字段留零，必须由唯一 IPC 客户端绑定会话、请求和序号后提交。SET_PROFILE 按协议写入五字配置，不直接调用网络栈。

集成方只需在 CM7 登记 `network_product.c`、在 CM4 登记 `product_network.c`，并由既有产品状态发布器和唯一 IPC 客户端调用上述接口。本分支不自行修改工程或接入菜单。

## 状态来源与有效性

| 产品字段 | 实际来源和含义 |
| --- | --- |
| READY | 本核服务已初始化且没有当前锁存业务故障；不是 Link 或端点就绪 |
| ENABLED | `s_network.started`，表示实例建立，不表示地址/端点成功 |
| CONNECTED | 本实例真正执行 PHY 轮询后，最近一次有效 `ETH_OK/ETH_LINK_DOWN` 与 netif Link；初建、MDIO 失败、协商未完成和陈旧采样标记未知，不把旧 Link 当新事实 |
| IPv4 | 当前已启动、初始化且 netif UP；静态地址，或真实 DHCP lease/fallback 证明；从 lwIP 网络序经 `lwip_ntohl` 转换为 `0xC0A83202` 形式 |
| SESSION_READY | Link、IPv4 和当前模式端点均满足，且没有恢复/当前故障；HTTP 需真实 `eth_tcp_listening()`；UDP 需既有视频准入和 `running`；Echo 需真实 transport ready/listening/udp_start |
| STREAMING | 当前有效 UDP 统计窗口有非零提交字节；仅 HTTP listening、UDP admitted、frame_pinned 都不能构成正在传输的证明 |
| RECOVERING | 已有自动重建、等待重建就绪，或当前 RESTART 事务尚未终结 |
| FAULT | 本次实际故障/清理失败设置的独立标志；自动恢复成功清除；不使用历史 `first_fault != 0` 推导当前故障 |
| result / first_fault | 最近明确业务结果 / 原有首次故障；瞬时驱动读取失败可显示 IO 结果，但不提前改变原有故障门槛 |
| error_count | 当前实例开始时扣除基线后的 UDP `send_errors`；UI 标为 `UE`，不是全网络、HTTP、TCP 或对端丢包总数 |

Link 第一次轮询通过 `eth_network_poll()` 前后 `service_tick` 的真实变化确认，不能使用初始化时预设的 `now - 10` 时间戳冒充已测量 Link。采样发生在原有 UDP 轮询完成后，避免沿用其之前的调试镜像。

## 提交速率契约

`CM7/Service/Network/eth_udp_video.c/.h` 的 `frames_sent` 仅在整帧所有 datagram 均被 lwIP 接纳后增加，`bytes_sent` 仅在成功提交后增加，包含每个 datagram 的 28 字节视频头。两者是开机累计计数，STOP 不归零。本模块不更改这些计数及其含义。

同一实例、地址、Link、端点和无故障的 UDP 路径取得两个真实采样点后，窗口至少 500 ms、至多 1,000 ms，计算 `delta_frames * 1,000,000 / ms` 和 `delta_bytes * 1,000 / ms`。64 位中间值避免乘法溢出；无法放入 32 位结果时速率无效，不饱和为假值。相同 Tick 不除零；最近有效窗口可暂存至 1,000 ms。Link/地址/实例变化、恢复、故障、端点消失或长采样间隔撤销窗口，必须重新取得两个点。

真实空闲窗口显示已知零值；尚无窗口、HTTP 模式或失去有效路径显示 `N/A`。这些数值表示本机 UDP 应用数据提交，不证明网线吞吐、MAC 发出、主机收到或完整录像到达。当前没有可靠 HTTP 帧率或字节率计数，因此不提供替代值。

## 安全的产品默认值建议

保持网络默认不自动开启。首次明确启用可沿用已验证的 STATIC + HTTP 配置：本机 `192.168.50.2/24`，gateway 为零，peer/port/profile 全零。实际 PC 网卡需由用户配置到同一网段；不能把 HTTP 监听当作 UDP 视频已发送。

UDP 视频必须由用户明确选择目标主机、1～65535 端口与已登记 profile 1。静态模式拒绝非 `192.168.50.0/24`、本机 `.2`、网络 `.0` 与广播 `.255`。DHCP 下的动态地址/掩码/ARP 准入仍由 NetworkTask 实际检查。纯构造器表达底层合法模式，不绕过当前 Supervisor 对 Echo/DHCP fallback 等产品策略的 `NOT_SUPPORTED` 限制。

## 软件证据

最终源字节测试命令：

```text
python Tests/ProductIntegration/Ethernet/run_tests.py --output output/ProductIntegration/Ethernet/run02 --dependencies <existing bound dependencies>
python Tests/ProductIntegration/Ethernet/run_service_paths.py --output output/ProductIntegration/Ethernet/service02 --dependencies <existing bound dependencies>
```

`run02`：实际 ARMCC5/armlink O0/O2，48 项 × 2 = **96/96 PASS，986 条断言**。每种优化分别编译真实 NetworkService、真实 publisher、CM4 renderer，并执行 publisher/renderer 专项。测试覆盖首样本未知、Link/地址/端点分离、UDP 计数与时间回绕、同 Tick、500/1,000 ms 边界、失效窗口、溢出、实例错误基线、当前/历史故障、持有者和异常上下文、输出不变、有界显示与明确命令意图。

`service02`：原 `Tests/ApplicationV3/NetworkSupervisor/network_supervisor_test.c` 的 0、3、4、5、14、18、19、24 号断言原字节不变，O0/O2 **16/16 PASS**，记录 **308 条 M1 断言**，不把未单独统计的下层断言计入该数。实际链接原 Service/Mailbox/FreeRTOS queue/lwIP/UDP 代码及新增 publisher；保留旧驱动的 queue/eventloop 别名条件。验证默认关闭、DHCP HTTP、UDP 配置复制、HTTP→UDP 重启、恢复取消、恢复配置保持、耗尽恢复和显式 STOP。该选择性回归不代表整个历史套件重跑。

两个脚本共记录 128 次实际编译/链接命令，均为 0 Error / 0 Warning。保留实际工具路径/SHA256、逐条编译 argv/优化等级、退出码、原始 stdout/stderr，以及源、Python/Unicorn/pyelftools 与实际加载 native DLL 的前后绑定。原始结果和命令另存 `Tests/ProductIntegration/Ethernet/evidence/`；目标文件、AXF、依赖包均只留本机 output，不提交。

`run01/service01` 是同算法源的早期检查，后续恢复已有 Service 文件 CRLF 并补齐原始命令/依赖绑定后以 `run02/service02` 为交付证据。旧 output 未删除或覆盖。

## 仍未证明

本模块仅软件测试，MMIO、PHY、MAC、时钟和物理网络均为原有夹具输入，不能称为实板 Link 或吞吐验收。完整产品 Keil 构建、真实菜单接入、跨核状态发布、主机 HTTP/UDP 接收和长时间共存测试由后续根集成/用户验收执行。本轮均为 `NOT_RUN`，未操作板卡。
