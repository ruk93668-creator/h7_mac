# DHCP / TCP 状态机与资源回收

本文记录两个相连但不能混为一谈的案例：E4.2 用短租约检查地址的完整生命周期；E5 在 DHCP 持续续租时验证 TCP/UDP 并发，随后单独修正测试工具的关闭和排空顺序。前者回答“地址还可不可以使用”，后者回答“连接和缓冲是否已经退休”。

历史材料以 `67a4271dcb41e4c3d4075a23e786400ed0352cd5` 的报告和本机原始抓包为依据；源码位置按归档基线 `6f8e50176be90ff1fa4c77e08c021d42ce0731e5` 核对。当前正式实现的停止接口用于解释资源边界，不倒推它们在 E5 当时已经接受过相同实板验收。证据编号见第10章。

## 1. 问题背景

### 1.1 案例A：获得地址以后，还要维护什么

E4.2 在独立 lwIP 工程中加入 DHCP Only、静态地址和显式 Fallback。测试不以第一次出现 IP 为终点，还需要观察服务器暂时不响应、续租、重新绑定和租约到期。否则设备可能在网线仍连接时继续使用已经失效的地址，页面看起来只是“突然不能访问”。[H1]

三个状态必须分开：

| 层次 | 它说明什么 | 它不能证明什么 |
|---|---|---|
| PHY / `netif` Link | 物理链路及接口链路状态 | DHCP 服务器已响应、地址仍有效 |
| DHCP `BOUND` / 有效租约 | 客户端已经取得可使用的动态地址 | HTTP Listener 已建立、TCP 已连接 |
| HTTP / TCP 端点 | 应用在当前地址上建立了端点或连接 | 此地址会一直有效、所有缓冲已回收 |

静态地址和 Fallback 也可以让 `netif` 中的 IP 非零，但它们不是 DHCP 租约。当前 `EthNetwork_AddressPoll()` 以 Link 和 `dhcp_supplied_address()` 共同计算 `lease_valid`，并单独发布地址模式和 DHCP 状态；不能只读一个非零 IP 判断 DHCP 成功。[S1]

### 1.2 案例B：持续通信通过，不代表关闭通过

E5 同时运行板端 TCP Server 5003、板端到 PC TCP Server 5004 的连接，以及 UDP 5001/5002。三通道都可以双向产生应用请求和应答，因此 PC 停止生成请求时，板端仍可能生成自己的请求。[H2]

开发目标包含两个独立条件：活动窗口内的数据要正确，结束后连接也要按预期关闭。E5 曾取得超过600秒的有效并发数据，结束时却在一个 TCP 连接上发生 RST。后续调整的是 **PC 测试工具的等待、停止生成和排空顺序**，并配合停止板端测试主动生成；没有把这个案例写成生产 TCP 驱动修复。[H2、G2、G3]

## 2. 故障现象

### 2.1 DHCP：配置秒数与线上触发时刻并不完全相同

短租约服务器配置为180秒租约、T1=60秒、T2=120秒。原 PCAP 的 OFFER 和 ACK 确实携带 DHCP 选项51/58/59的这些值，并非仅从工具参数推断。[R1：包19、21]

但线上第一次续租请求距初始 ACK 是 **56.961778秒**。这需要先记录实际时间，再研究实现的计时粒度，不能把配置60秒直接填成测量结果。

| 观测 | 原包号 | 相对哪个 ACK | PCAP 实测间隔 |
|---|---:|---:|---:|
| 初始 ACK，180/60/120秒 | 21 | — | — |
| 第一次 T1 单播 REQUEST | 196 | 初始 ACK 21 | 56.961778 s |
| 第一次续租 ACK | 197 | 初始 ACK 21 | 56.962237 s |
| 下一轮单播 REQUEST，服务器不答复 | 199 | 续租 ACK 197 | 59.966449 s |
| T2 广播 REQUEST | 206 | 续租 ACK 197 | 119.934051 s |
| 重新绑定 ACK | 207 | 续租 ACK 197 | 119.935891 s |
| 再次单播 REQUEST，服务器不答复 | 216 | 重新绑定 ACK 207 | 59.972308 s |
| 再次广播 REQUEST，服务器不答复 | 223 | 重新绑定 ACK 207 | 119.939377 s |
| 到期后的新 DISCOVER | 225 | 最后 ACK 207 | 179.914130 s |

这些差值全部来自同一 PCAP 时钟。`lease_peer.json` 的 `initial_ack` 事件时间实际记录了处理 REQUEST 的时刻，不能将它当成 ACK 已经在线上发出的时刻。这里用抓包中包21的 `1795078027.293559000` 作为初始 ACK 基准。[R1]

### 2.2 TCP：长测末尾的 RST

`dhcp-long-20261119-190305` 中，三通道每通道3971个 PC 请求均取得有效 Echo；六个数据方向的活动时间交集为619.835922718秒。长测结束后，板端 Server 5003 所属连接出现以下序列：[R3]

| 包号 | 方向与端口 | 标志 / 数据 | 直接观察 |
|---:|---|---|---|
| 51887 | PC `63827` → 板 `5003` | FIN/ACK | PC 结束本方向发送 |
| 51889 | 板 `5003` → PC `63827` | ACK | 确认 PC 的 FIN |
| 51891 | 板 `5003` → PC `63827` | PSH/ACK，272 B | 反方向仍有数据发出 |
| 51892 | PC `63827` → 板 `5003` | RST/ACK | 该连接没有按预期完成正常关闭 |

这四包证明“关闭阶段发生了数据与 PC 关闭路径的冲突”，不能单凭它们认定“收到 FIN 后继续发送数据违反 TCP”。FIN 只结束一个方向，另一个方向仍可传输；半关闭本身是合法状态。[RFC 9293 §3.6.1](https://www.rfc-editor.org/rfc/rfc9293.html#section-3.6.1)

另一个 TCP 5004 方向的连接完成了双向 FIN/ACK。因此该轮是 **活动数据窗口通过、5003关闭失败**，不是两条 TCP 都失败，也不能把整轮写成全部 PASS。[R3]

## 3. 复现条件

### 3.1 DHCP 短租约条件

历史测试使用隔离直连网络：PC `192.168.50.1/24`、板端申请 `192.168.50.2/24`，由受控服务器发放180/60/120秒租约。服务器先应答一次 T1，再故意不答复下一次续租，允许客户端进入 T2；应答一次 T2 后停止续租应答，观察到期重新发现。[R1、H1]

这不是“只等待180秒”即可复现的单步测试。每次成功 ACK 都会重新开始该租约的维护周期，必须指出计时参考的是哪一次 ACK。不同服务器、ACK 时刻和全局定时器相位都可能改变包间隔。

### 3.2 E5 并发与关闭条件

| 项目 | 历史运行条件 |
|---|---|
| 网络 | PC `192.168.50.1`，板 `192.168.50.2`，关闭 ICS，隔离短租约服务器 |
| 板端地址模式 | DHCP Only；租约180秒、T1 60秒、T2 120秒 |
| 端口 | 板端 TCP Server 5003；PC TCP Server 5004；板/PC UDP 5001/5002 |
| 长测 | `--seconds 620 --interval .15 --fragment --wait-concurrent 150 --drain-seconds 12` |
| 关闭复验 | `--seconds 30 --interval .15 --fragment --wait-concurrent 300 --drain-seconds 8` |
| 板端测试生成 | 长测存在板端主动请求；最终复验各通道 `board_requests=0`，历史操作要求停止 `g_e5_send_interval_ms` 主动生成 |
| 计时器 | 关闭以后继续运行 lwIP 定时器，不立即暂停或复位 |

表中参数来自原 `peer.json` 和历史报告，不是本次重新执行的命令。[R3、R5、H2]

历史报告记录板端复用了源基线 `68e1df73dd61b6d876546b3220596f03972f5ae4` 的 E5 固件、AXF SHA-256为 `97f3e13214b57f34811166752a665f91d00adccb01ece88bfc7a4b895b4d083e`；当轮重新 Flash Verify 为 **NOT_RUN**。PC 工具在长测时已有后来才提交的排空参数，不能声称完整板端、PC端运行文件树都已经由该提交冻结。E4/E5 的原件没有独立确认板卡版本，不能将后续 E7 的 V1 相机条件套用到这里。[H2、G2、G3]

## 4. 排查过程

### 4.1 DHCP：用受控服务器区分获取、续租和到期

排查先确认 DORA，再改变服务器是否应答。目的不是让服务器一直“帮板子成功”，而是观察状态是否按失效条件退出。

```mermaid
sequenceDiagram
    participant B as 板端DHCP客户端
    participant P as 隔离PC租约服务器
    B->>P: DISCOVER（包16）
    P->>B: OFFER 180/60/120（包19）
    B->>P: REQUEST（包20）
    P->>B: ACK（包21）
    Note over B: 获取租约，地址可以使用
    B->>P: T1单播REQUEST（包196）
    P->>B: ACK（包197，重新计租约）
    B->>P: 下一轮T1 REQUEST（包199）
    Note over P: 故意不回复
    B->>P: T2广播REQUEST（包206）
    P->>B: ACK（包207，重新计租约）
    B->>P: T1单播 / T2广播（包216 / 223）
    Note over P: 均不回复
    B->>P: 到期RELEASE（包224）及新DISCOVER（包225）
    Note over B: 旧地址失效，重新申请
```

这组原包排除了“IP一直保留所以没有真正过期”的解释：最后一次 ACK 后可见重新 DISCOVER，原 `ping_after_expiry.log` 同时保留了到期后的通信结果。包224的 RELEASE 是本次 lwIP 到期处理实际发出的报文，不意味着所有到期或断线场景都一定能在线上看到 RELEASE；物理链路断开时不能依赖它送达。[R1、S1、S2]

### 4.2 E5：分开工具等待、活动长测与关闭实验

| 顺序 / 运行标识 | 做了什么、发现什么 | 保留的结论 |
|---|---|---|
| `68e1df7`，18:23提交 | 将 PC 工具 `server.wait_closed()` 移到取消并等待已接收连接任务之后 | 修正 PC 工具退出等待顺序；并未修改板端 TCP 驱动 |
| `dhcp-long-20261119-184823` | 有605.568秒数据方向交集及10次活动期T1，但在计划排空前被复位中断 | 关闭及最终回收没有完成；保留 FAIL |
| `dhcp-long-20261119-190305` | 619.836秒活动交集，3971/3971 Echo；末尾5003出现 FIN→数据→RST | 数据窗口与关闭结果分别记录 |
| `dhcp-close-20261119-192934` | PC已等待，150秒没有板端 DHCP Discover，后来确认板端仍暂停 | 关闭和资源复验 **NOT_RUN**，不是关闭算法失败 |
| `dhcp-close-20261119-193546` | 停止测试主动生成，30秒活动、8秒排空；每通道192/192，双向FIN/ACK，无RST | 该受控关闭会话通过 |
| `29c9591`，19:44提交 | 固化并发就绪屏障、停止生成、排空参数及原始验收记录 | 属于工具与验收流程整改，不是新的驱动修复 |

两次工具改动不是同一个补丁。`68e1df7` 防止先等 Listener 完全退出而迟迟不结束已接收的会话；`29c9591` 增加 `traffic` / `stopping` 及 drain 阶段。它们解决不同的退出顺序问题。[G2、G3]

进一步的关键观察是：**PC停止生成请求，不会自动让板端停止主动生成**。长测 `peer.json` 在活动阶段和排空阶段仍记录板端请求。仅让 PC 进入12秒 drain，并不足以证明两端均已不产生新业务。最终复验明确停止板端测试主动生成，其统计中的板端主动请求为0，随后验证 FIN 和资源状态。[R3、R5]

## 5. 根因分析

### 5.1 DHCP：确认状态机，不把粒度解释当成实测根因

| 结论层级 | 本案例能够说明的内容 |
|---|---|
| 已证实 | 原 ACK 配置180/60/120；先单播续租，再广播重新绑定；最后一次 ACK 后旧租约到期并重新发现 |
| 源码支持的解释 | lwIP 将租约参数换算成粗定时器计数，`dhcp_coarse_tmr()` 按全局周期推进，不是每次 ACK 都建立独立精确秒表 |
| 尚未证明 | 首次56.961778秒间隔中，定时器相位、板端时钟误差、调度延迟各贡献多少 |

当前 lwIP `dhcp.h:65` 的粗定时器周期为60秒；`dhcp_bind()` 设置 T0/T1/T2计数，`dhcp_coarse_tmr()` 在扫描中推进到期、T2、T1。源码能解释为什么线上间隔需要考虑粒度和相位，但原 PCAP 没有板端定时器相位快照，不能声称本轮已经测定了那约3秒偏差的唯一原因。[S2]

本例也没有证明“网线连着时拿不到租约，原因一定是 Windows ICS”。短租约实验使用隔离受控服务器；其他阶段的 DHCP 故障应保留各自证据，不能套用本例结论。

### 5.2 TCP：关停契约没有覆盖两端生产者

已证实的是应用关停时序存在缺口：PC结束会话时，反向仍有272字节数据到达，随即由 PC 发出 RST；停止生成并完成排空后的对照会话没有 RST。[R3、R5]

这不等于证明生产 TCP 状态机错误。当前 `EthTcp_Receive()` 收到空 pbuf 时记录 `peer_fin`，允许后续排空；FIN并不要求立刻丢弃反向缓冲。`EthTcp_PollConnection()` 在 `tx_pending`、`unacked`、`rx_pending` 都为空后才申请 `tcp_close()`，这是按资源事实关闭，而不是见FIN就抹掉连接。[S4]

具体 PC 系统内部为什么在那个时刻选择复位，没有内核或 socket 关闭路径追踪；“收到未读数据后由某一 Windows 内部分支产生RST”的精确机制仍为 **NOT_PROVEN**。可以据此修正工具生命周期，却不能进一步宣称 NIC、MAC、lwIP 或网络容量存在已证实缺陷。

## 6. 修复方案

### 6.1 DHCP 的实现边界

E4.2 已采用 lwIP 的 DHCP 状态机，应用层只负责启动条件、显式 Fallback 和对外快照。保留这条边界比在业务代码里反复写 IP 或每轮重启 DHCP 更重要。[G1、S1]

| 函数 | 职责与条件 |
|---|---|
| `EthNetwork_AddressPoll()` | 发布租约、状态、地址；已经运行的 DHCP 报文重传交给 lwIP，不因短暂未拿到地址就重复创建客户端 |
| `EthNetwork_LinkDown()` | 先撤链路准入，再停止动态地址实例、清地址及 ARP；不会假定断线时 RELEASE 必达 |
| `eth_network_poll()` | 同一协议栈上下文推进网络与 `sys_check_timeouts()`，使续租、重绑定及 TCP 定时器继续运行 |
| `eth_transport_poll()` | 发现接口不可用或地址变化时撤销旧端点；地址恢复后再建立新 Listener，不跨旧IP复用连接 |

对 HTTP 的影响是间接但必须完整：IP失效后，旧TCP端点和正在传输的响应不能继续当作有效会话；新地址可用后再重建监听。进入 RENEWING 或 REBINDING 不代表租约已经失效，不能见到这两个状态就立即把 HTTP 判为不可用。[S1、S3；HTTP细节见第04篇]

### 6.2 E5 实际改了什么

第一项改动完整提交为 [`68e1df73dd61b6d876546b3220596f03972f5ae4`](https://github.com/ruk93668-creator/h7_mac/commit/68e1df73dd61b6d876546b3220596f03972f5ae4)：先关闭 Listener 对新连接的接纳，再取消并等待现有任务，最后等待服务器关闭。它没有修改 `eth_tcp.c`。[G2]

第二项改动完整提交为 [`29c959115809a2c5c9131871ad8574533aa2ae88`](https://github.com/ruk93668-creator/h7_mac/commit/29c959115809a2c5c9131871ad8574533aa2ae88)：PC 测试工具在通道就绪后才开始计活动窗口；结束时设置 `stopping`，停止新的请求，继续接收/应答已有业务，等待 drain，然后关闭 socket 和任务。当前入口见 [`e5_peer.py`](https://github.com/ruk93668-creator/h7_mac/blob/6f8e50176be90ff1fa4c77e08c021d42ce0731e5/Tests/Ethernet/e5_peer.py#L268)。[G3、S6]

最终复验还要求停止板端测试生成。`g_e5_send_interval_ms` 是 E5 测试入口的控制量，不是正式产品配置，也不是修改 TCP 协议的补丁。原记录没有该变量被修改的独立精确时间，不补写“某毫秒已执行归零”的过程。[H2、R5]

```mermaid
flowchart TD
    A[停止两端新的应用请求] --> B[保留接收与应答路径]
    B --> C[排空应用TX与RX环]
    C --> D[等待已交lwIP的字节得到ACK]
    D --> E[申请tcp_close并完成双向FIN/ACK]
    E --> F[应用句柄结束]
    F --> G[继续运行lwIP定时器]
    G --> H[TIME_WAIT等协议PCB按状态退休]
    H --> I{本轮停止范围是什么}
    I -->|仅E5会话| J[Listener和DHCP等常驻资源仍保留]
    I -->|完整Network停止| K[还需退休Listener与UDP/DHCP等资源]
```

这是关闭与资源验证的顺序图，不是承诺任意故障都可以正常FIN。连接超时或不可恢复错误仍可能走 abort，必须以实际错误终结，不能用清零状态变量冒充有序关闭。

## 7. 验证结果

### 7.1 DHCP：线上报文与配置一致，时刻单独报告

| 验证项 | 原始证据 | 结果 |
|---|---|---|
| DORA | R1包16、19、20、21 | 可从原PCAP复核 |
| 租约/T1/T2选项 | R1包19、21、197、207 | 均180/60/120秒 |
| 单播续租、广播重绑定 | R1包196、206、216、223 | 与受控应答阶段对应 |
| 到期重新发现 | R1包224、225及后续重试 | 最后ACK至新Discover179.914130秒 |
| E5活动期续租 | R3 `validation.json` + 原PCAP | 活动窗口10次T1 Request/ACK；捕获全程13次，不是同一统计窗口 |

本次归档只做离线原件核对，没有重新发 DHCP、运行服务器或操作板卡。配置秒数、原包时刻和源码计时机制分别核对，不用任何一个替代另两个。

### 7.2 TCP：数据、关闭、回收分开验收

| 运行 | 数据窗口 | 关闭 | 回收/后续活动 |
|---|---|---|---|
| `184823` | 交集605.568秒，但复位使最终Echo存在未确认项 | 未完成 | 保留原失败，不能证明回收 |
| `190305` | 交集619.835923秒；三通道各3971/3971有效Echo | 5004双向FIN/ACK；5003有RST，关闭FAIL | 后续Watch资源快照单独记录，不能覆盖关闭FAIL |
| `192934` | 未进入活动阶段 | NOT_RUN，板端暂停导致未抓到Discover | NOT_RUN |
| `193546` | 约30秒；各192/192有效Echo，错误/重复/未确认为0 | 两条连接均双向FIN/ACK；整份原PCAP无RST | Watch转录及后续DHCP报文支持会话退休，网络服务仍运行 |

最终关闭复验的包号按原PCAP实际端口重新核对如下：[R5]

| 连接角色 | 四元组中的PC端口 / 板端口 | PC FIN → 板ACK → 板FIN → PC ACK |
|---|---|---|
| 板端 TCP Server 5003 | `57767 / 5003` | `2328 → 2330 → 2332 → 2333` |
| 板端连接 PC TCP Server 5004 | `5004 / 49153` | `2329 → 2331 → 2334 → 2335` |

**历史标签纠错：** 原 `close-validation.json` 及旧硬件报告把5003/5004两组标签互换。两组FIN/ACK和无RST事实成立，但本表以原包的端口为准。原报告、JSON和PCAP均保持原样，没有为了使文字一致而改旧证据。

最后 FIN/ACK 后，历史 Watch 转录说明继续运行至少125秒，记录：[R6]

| 资源 | 当前占用 | 如何解释 |
|---|---:|---|
| TCP PCB | 0 | 本轮普通连接PCB已经释放；TIME_WAIT也不再占该池 |
| TCP segment | 0 | 无遗留TCP发送段 |
| PBUF_POOL | 0 | 读取快照时无占用的接收池pbuf |
| TCP listen PCB | 1 | Listener仍在，不能说“整个TCP模块已经退休” |
| UDP PCB | 2 | DHCP与测试UDP等常驻端点仍在 |
| SYS_TIMEOUT | 4 | DHCP等协议定时器继续运行 |
| heap | 80 B | 常驻分配仍在，不是内存泄漏已被证明，也不是整个网络heap清零 |

Watch没有独立精确读取时间戳，“至少125秒”来自原转录说明。原PCAP在关闭后仍记录T1 Request/ACK，支持板端没有为取一个零快照而停掉协议栈；不能由此反推出Watch读取的准确时刻。[R5、R6]

### 7.3 软件回归的证明范围

真实 lwIP 加模拟MAC/时钟的 E5 Host 测试覆盖 FIN、RST、`ERR_MEM`/`CLOSEPEND`、TIME_WAIT轮换和池耗尽恢复，见 [`test_e5_network.c:256`](https://github.com/ruk93668-creator/h7_mac/blob/6f8e50176be90ff1fa4c77e08c021d42ce0731e5/Tests/Ethernet/test_e5_network.c#L256)；PC工具并发/排空测试及E4租约工具测试的历史结果由 E5 报告保留。[H2]

这些是软件环境证据，不能代替实板长测、Flash Verify或当轮Watch原件。本次没有重跑测试，也不把之后正式 NetworkService 的回归成绩倒填为2026-11-19那次固件已经通过的项目。

## 8. 最终状态

| 项目 | 状态 | 范围 |
|---|---|---|
| E4.2短租约获取/续租/重绑定/到期 | FIXED | 该范围的实现与受控实验已核对；不是所有DHCP环境均已验证 |
| 首次T1距ACK约56.962秒的细分来源 | NOT_PROVEN | 有粗定时器源码支持，缺当轮相位/时基/调度联合测量 |
| PC工具等待现有会话与排空流程 | FIXED | 两次工具提交可核对；限定于工具与该受控关闭验证 |
| E5长测末尾5003关闭 | MITIGATED | 后续受控关闭复验通过；原长测关闭FAIL保留，不追改旧运行结论 |
| 最终E5会话FIN/ACK及连接资源归还 | FIXED | 30秒、192/192、8秒drain与后续资源快照覆盖的范围 |
| PC产生RST的精确内核分支 | NOT_PROVEN | 没有PC内核/socket关闭路径追踪 |
| E5复用固件的当轮重新Flash Verify | NOT_RUN | 不以既有AXF哈希冒充重新下载校验 |

这里的 FIXED 表示列中限定问题已有实现或流程整改及对应验证，不代表网络全栈所有故障关闭。后续 MDIO、HTTP性能和 UDP 生命周期另有专题，不能用本篇的短租约或E5关闭结果替它们验收。

## 9. 技术原理与经验总结

### 9.1 DHCP 是地址使用权的状态机

DORA分别完成寻找服务器、接收候选配置、选择请求、确认租约。T1向原服务器续租，T2向其他可用服务器重新绑定；未到期的续租过程与“地址已经失效”不同。到期后必须停止使用旧租约，重新获取地址。[RFC 2131 §4.4.5](https://www.rfc-editor.org/rfc/rfc2131.html#section-4.4.5)

| 客户端状态 | 地址使用与后续动作 | 工程中的观察点 |
|---|---|---|
| INIT / SELECTING | 尚未获得可用租约，发送DISCOVER、收集OFFER | `state`、`lwip_state`、PCAP transaction ID |
| REQUESTING / CHECKING | 等待ACK及地址检查，不因收到OFFER就宣布成功 | REQUEST/ACK、`dhcp_supplied_address()` |
| BOUND | 租约有效，维护剩余生命周期 | `lease_valid`、IP、租约服务器及T0/T1/T2 |
| RENEWING | 仍可使用未到期的租约，向原服务器请求延长 | 单播REQUEST，成功ACK重新计租约 |
| REBINDING | 仍未到期，广播寻求继续授权 | 广播REQUEST；成功则回BOUND |
| 到期 / 断链 | 旧动态地址不可继续作为有效地址使用 | 到期重启获取；断链撤地址与ARP |

因此调试时应同时看“接口是否up、Link是否up、地址模式、租约是否有效、DHCP状态、IP与掩码”。只拍一个IP数值，不能说明状态机停在哪里；只看Link也不能说明地址配置正确。

本工程还要持续调用 `sys_check_timeouts()`。停止业务发送与停止协议计时器是两回事：前者是排空的前提，后者若过早发生，续租、重传和TIME_WAIT都可能无法正常推进。[S1、S2]

### 9.2 TCP 的建立、半关闭与复位

三次握手建立两个方向的序号基础：SYN、SYN/ACK、ACK。TCP随后传递的是有序字节流，不能假定一次 `send` 对应对端一次读取或单个网络分段。关闭也有两个方向，不能把双向状态压成一个布尔值。

| TCP状态/事件 | 含义 | 本项目需要避免的误判 |
|---|---|---|
| SYN_SENT / SYN_RCVD | 建立中 | 把“已发SYN”当成连接成功 |
| ESTABLISHED | 双向数据可传输 | 把入应用环成功当成对端收到 |
| 本端申请关闭 / FIN_WAIT | 本端结束发送，等待确认及对端结束 | 关闭申请返回OK就立即销毁所有关联对象 |
| 收到对端FIN / CLOSE_WAIT | 对端不再发送，本端可能仍有反向数据 | 见FIN就丢弃尚未完成的反向数据 |
| LAST_ACK / CLOSING | 等待最后关闭确认，或双方接近同时关闭 | 按一个固定报文顺序假定全部实现相同 |
| TIME_WAIT | 为旧连接的迟到报文及最后关闭确认保留协议状态 | 为了快速看到池为0而手动删PCB |
| RST | 中止/拒绝连接，不能视为正常FIN完成 | 只统计当前连接数为0而漏掉异常终结 |

FIN之后仍有反向数据是合法半关闭；RST也有正常的拒绝或中止用途。需要证明的是本次应用要求的终结条件，而不是看到RST就推断网线丢包或MAC错误。受控排空使测试结束阶段可预测，未覆盖的内核行为仍应保留为假设。

### 9.3 一份应用数据可能经历几个所有权阶段

当前 `eth_tcp_send()` 成功时先同步复制数据到应用TX环，调用者可以复用原缓冲；`EthTcp_PollConnection()` 再用 `TCP_WRITE_FLAG_COPY` 交给lwIP；`EthTcp_Sent()` 才累计对端确认的字节。[S4]

| 阶段 | 数据/资源由谁持有 | 何时才可推进下一层结论 |
|---|---|---|
| 原应用缓冲 | 调用者 | `eth_tcp_send()`成功复制整段后可复用 |
| 应用TX环 | Ethernet TCP封装 | 已复制给lwIP后可复用相应环空间 |
| lwIP发送队列、segment/pbuf | lwIP | ACK、错误或协议终结按栈规则回收 |
| 连接PCB | lwIP与封装的句柄关联 | `tcp_close()`接纳关闭不等于所有协议PCB立即消失 |
| TIME_WAIT PCB | lwIP定时器及PCB链 | 符合协议与实现的退休条件后回收 |

`EthTcp_PollConnection()` 关闭前同时检查 `tx_pending`、`unacked`、`rx_pending`，正是在核对这些不同阶段，而不只是检查“应用没有继续调用send”。`eth_tcp_close()`进入DRAINING后拒绝新应用发送，已有数据继续推进；`ERR_MEM`关闭失败则保留回调与状态，供后续重试。[S4]

### 9.4 TIME_WAIT 为什么不能随意删除

TIME_WAIT让旧连接的迟到报文不轻易污染同一四元组的新连接，也保留必要的最后确认能力。本工程lwIP默认 `TCP_MSL=60000ms`，TIME_WAIT按 `2*MSL` 和慢定时器检查；历史关闭复验才会选择继续运行125秒后观察资源，而不是刚看到最后FIN就立刻查零。[S5]

这不是说lwIP永远不会在资源压力下处理旧TIME_WAIT。库有自己的PCB回收策略，E5 Host测试也覆盖相关轮换；应用层不能为绕过资源门禁而私自摘链、释放PCB或修改计时状态。`SO_REUSEADDR`用于有条件重建Listener，也不是“把TIME_WAIT删掉”的同义词。

最终应按停止范围取证：只结束两条E5数据连接时，Listener、DHCP、UDP和定时器可以仍然存在；完整 Network STOP 则需要额外等待这些资源退休。当前 `eth_tcp_retired()`会核对active、bound、listen、TIME_WAIT等链；只见 `connections=0` 不等于通过这个完整退休条件。[S3、S4]

## 10. 源码与证据索引

### 10.1 源码与完整提交

下列源码链接固定到归档版本；行号按 `6f8e50176be90ff1fa4c77e08c021d42ce0731e5` 核对。它们用于说明现有实现，历史变更则使用后面的固定提交链接。

| 编号 | 文件与关键函数 | 核对位置 |
|---|---|---|
| S1 | [`Platform/Ethernet/eth_network.c`](https://github.com/ruk93668-creator/h7_mac/blob/6f8e50176be90ff1fa4c77e08c021d42ce0731e5/Platform/Ethernet/eth_network.c) | `EthNetwork_AddressPoll:70`、`EthNetwork_LinkDown:137`、`eth_network_poll:320`、`sys_check_timeouts:337` |
| S2 | [`dhcp.c`](https://github.com/ruk93668-creator/h7_mac/blob/6f8e50176be90ff1fa4c77e08c021d42ce0731e5/ThirdParty/lwip/src/core/ipv4/dhcp.c) / [`dhcp.h`](https://github.com/ruk93668-creator/h7_mac/blob/6f8e50176be90ff1fa4c77e08c021d42ce0731e5/ThirdParty/lwip/src/include/lwip/dhcp.h) | `dhcp_coarse_tmr:510`、`dhcp_bind:1083`、`dhcp_supplied_address:1989`；`DHCP_COARSE_TIMER_SECS:65` |
| S3 | [`eth_transport.c`](https://github.com/ruk93668-creator/h7_mac/blob/6f8e50176be90ff1fa4c77e08c021d42ce0731e5/Platform/Ethernet/eth_transport.c) | 地址变化及端点管理 `eth_transport_poll:39`；正式停止 `begin_stop:143`、`finish_stop:154` |
| S4 | [`eth_tcp.c`](https://github.com/ruk93668-creator/h7_mac/blob/6f8e50176be90ff1fa4c77e08c021d42ce0731e5/Platform/Ethernet/eth_tcp.c) / [`eth_tcp.h`](https://github.com/ruk93668-creator/h7_mac/blob/6f8e50176be90ff1fa4c77e08c021d42ce0731e5/Platform/Ethernet/eth_tcp.h) | `EthTcp_Receive:83`、`EthTcp_Sent:127`、`EthTcp_PollConnection:316`、COPY:378、`eth_tcp_send:477`、`eth_tcp_close:535`、`eth_tcp_retired:604`；头文件104/111的复制与异步关闭契约 |
| S5 | [`tcp_priv.h`](https://github.com/ruk93668-creator/h7_mac/blob/6f8e50176be90ff1fa4c77e08c021d42ce0731e5/ThirdParty/lwip/src/include/lwip/priv/tcp_priv.h) / [`tcp.c`](https://github.com/ruk93668-creator/h7_mac/blob/6f8e50176be90ff1fa4c77e08c021d42ce0731e5/ThirdParty/lwip/src/core/tcp.c) | `TCP_MSL:134`；`tcp_slowtmr:1196`、TIME_WAIT扫描1445/1449 |
| S6 | [`Tests/Ethernet/e5_peer.py`](https://github.com/ruk93668-creator/h7_mac/blob/6f8e50176be90ff1fa4c77e08c021d42ce0731e5/Tests/Ethernet/e5_peer.py) / [`e5_main.c`](https://github.com/ruk93668-creator/h7_mac/blob/6f8e50176be90ff1fa4c77e08c021d42ce0731e5/Tests/Ethernet/e5_main.c) | 停止请求235、`run:268`、`stopping.set:337`、`wait_closed:346`；`g_e5_send_interval_ms:30` |

| 编号 | 历史基线/修改 | 固定Git证据 |
|---|---|---|
| G1 | E4.2 DHCP初始实现 | [`43a0d2f03108500dc96a148a95a1907a30444e61`](https://github.com/ruk93668-creator/h7_mac/commit/43a0d2f03108500dc96a148a95a1907a30444e61) |
| G2 | PC先结束已接收会话，再等待Listener关闭 | [`68e1df73dd61b6d876546b3220596f03972f5ae4`](https://github.com/ruk93668-creator/h7_mac/commit/68e1df73dd61b6d876546b3220596f03972f5ae4)，`Tests/Ethernet/e5_peer.py`，无生产TCP驱动变更 |
| G3 | PC并发就绪、停止生成与drain验收 | [`29c959115809a2c5c9131871ad8574533aa2ae88`](https://github.com/ruk93668-creator/h7_mac/commit/29c959115809a2c5c9131871ad8574533aa2ae88)，`Tests/Ethernet/e5_peer.py`及验收材料 |
| H1 | 历史DHCP实现说明 | [`E4_2_DHCP.md @ 67a4271dcb41e4c3d4075a23e786400ed0352cd5`](https://github.com/ruk93668-creator/h7_mac/blob/67a4271dcb41e4c3d4075a23e786400ed0352cd5/Docs/Ethernet/E4_2_DHCP.md) |
| H2 | 历史E5实板报告，包含失败与关闭复验 | [`E5_HARDWARE_VALIDATION.md @ 67a4271dcb41e4c3d4075a23e786400ed0352cd5`](https://github.com/ruk93668-creator/h7_mac/blob/67a4271dcb41e4c3d4075a23e786400ed0352cd5/Docs/Ethernet/E5_HARDWARE_VALIDATION.md)，角色帧号标签错误以本文原包纠错表为准 |

### 10.2 原始抓包、统计与Watch

这些原件位于原始工作区的 `D:/32/STM32H7/h7_mac_wk/output/Ethernet/`，本轮只读核对，没有复制到文档分支，也没有将本机路径冒充GitHub可下载附件。

| 编号 | 相对上述原件根目录的路径 | SHA-256 / 精确定位 |
|---|---|---|
| R1 | `E4_2/dhcp_short_lease_20261119_164543/capture.pcap` | `0b1ba7b602e894ac35473ed3aa09f4897ebbcb1ad0aae467e050d667cc143261`；包16–21、196–207、216、223–225 |
| R1a | 同目录 `lease_peer.json` | `ecaab1b3080cf5c7b906476c891f626aefec9481d95d15ceefa3cba2fce1e388`；受控应答阶段，事件时间不替代线上ACK时刻 |
| R2 | `e5_board/dhcp-long-20261119-184823/capture.pcapng` | `09ad73b8863661f03504db99dcd4538698a8f93c55c64f27fd8b779193e18539`；配套 `validation-reviewed.json` 保留复位中断结果 |
| R3 | `e5_board/dhcp-long-20261119-190305/capture.pcapng` | `e4a3aef0b56c545c72c0d541a726c2790cd51e8e8794a5c7e7ac3168736fe515`；关闭故障51887/51889/51891/51892 |
| R3a | 同目录 `peer.json` | `1aab3019badab2ac11dc6a2f61bbc76896906d2639145bc2167a8cc9b91f5298`；各3971/3971、活动参数、准备阶段15次连接失败另计 |
| R3b | 同目录 `validation.json` | `707f7743f4791eb11dd4b45b87822aedcd21b824e7a87515e1e508b9ca97bac4`；六方向交集、10次活动期T1与关闭FAIL分开 |
| R4 | `e5_board/dhcp-close-20261119-192934/capture.pcapng` / `peer.json` | 抓包 `415723a626d33b715b03c75c32f40ef242287c94d4fcde44bc8acec7117c979e`；未进入通信及关闭，保留原件 |
| R5 | `e5_board/dhcp-close-20261119-193546/capture.pcapng` | `b4947cd9ad05c8752cc795d702ea4a4a6e733b63a36e79d5242d631b63606759`；FIN/ACK2328–2335；其后DHCP2336–2343 |
| R5a | 同目录 `peer.json` | `a6bf20be7285be5851ac26135f9549e844ad55bce137bcf900f1d1e98157435c`；192/192、8秒drain、board_requests=0 |
| R5b | 同目录 `close-validation.json` | `1bec4999689605f54b325dbb55285831fdbfc18ea6562119ce272ba8586c76f0`；原5003/5004标签交换，原文件不改 |
| R6 | 同目录 `board-watch.json` | `f7b69ac440061fc6c950052edb50222ed33ddacfa1deee4012d48bd6de39b3aa`；资源转录及“至少125秒”的原始说明 |

本次离线复核的命令、选定tshark输出、55份原件前后SHA、源码行号和历史Git快照保存在本机 `output/Network_Debug_Archive_20261206_01/research_04_05_07/`：`PHASE1_EVIDENCE_INDEX.json`、`DHCP_ACTUAL_TIMING.json`、`E5_CLOSE_ORDER_CORRECTION.json`、`OFFLINE_TSHARK_COMMANDS.json`、`RAW_LOCAL_INPUTS_BEFORE.json`、`RAW_LOCAL_INPUTS_AFTER.json`。这是新的归档研究记录，不替代原测试时应有的证据。

### 10.3 仍缺少或不能推出的证据

| 缺口 | 保留状态 |
|---|---|
| E4短租约当轮的定时器相位、板时基与调度追踪 | NOT_PROVEN；不能把56.961778秒的细分来源写成已定位 |
| E5复用固件的当轮重新Flash Verify | NOT_RUN；只有历史AXF哈希与复用说明 |
| 19:03 PC工具所有未提交运行文件的完整SHA清单 | 未找到；已知部分参数到29c9591才固化，避免错标完整运行基线 |
| 最终Watch读取的独立时间戳、板端生成开关的完整Keil操作日志 | 未找到；保留Watch转录与原PCAP，不补造操作时序 |
| PC生成RST的精确OS/socket内部执行路径 | NOT_PROVEN；原包证明发生了RST，不证明唯一内核原因 |

阅读HTTP/UDP专题时，应继续沿用“地址有效、连接成功、数据确认、缓冲可复用、完整服务退休”分别取证的方式；它们属于同一生命周期链，但不是同一个完成事件。
