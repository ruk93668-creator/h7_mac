# HTTP、UDP 视频与 NetworkService 生命周期

本文记录三个独立案例：HTTP/MJPEG 的 ACK 门控与发送调度、MDIO 故障升级及 NetworkService 退休恢复、UDP Video 的发送背压与帧交接预算。三者共享网络执行上下文和帧所有权约束，但不能归并为同一个故障。

代码对照基线为 `6f8e50176be90ff1fa4c77e08c021d42ce0731e5`。历史数据使用各自冻结版本；本文不修改旧报告、测试断言或原始数据，也不把合并授权解释为实板验收通过。

## 1. 问题背景

### 案例 A：相机约 31 FPS，HTTP 网页只有约 5–10 FPS

E7 使用 OV5640 的 320×240 JPEG，经 Camera FIFO、CPU 私有副本、HTTP multipart 和 TCP 发送至 PC。调度周期设为 50 ms，只表示应用希望每秒选取最多 20 个时隙；采集、消息交接、复制、TCP 排队和 ACK 门控仍可能使实际帧率下降。

当时 Watch 报告采集约 31 FPS，网页完成计数约 5–6 FPS。需要确认“完成”统计的是采集、提交还是整帧 TCP 确认，才能定位限制。JPEG CRC 和 DCMI FIFO Error 属于另外的完整性问题，不能因为同在视频路径就认定与低帧率同因，详见[内存与 JPEG/DMA 案例](02_DCache内存一致性与JPEG_DMA故障.md)。

### 案例 B：MDIO 瞬时失败被放大为服务不可用

N5 将独立 E 系列的单循环网络接入 ApplicationV3。NetworkTask 成为 lwIP Raw API 的唯一执行者，网络启停需要同时处理 HTTP、TCP/UDP、DHCP、netif、MAC/DMA 和 Camera 帧事务。

早期实板曾出现板卡仍回应 Ping、TCP 80 却返回 RST 的状态，NetworkService 已 FAULT，MAC 状态仍为 RUNNING。这里既要调查最初的 PHY 管理访问失败，也要检查软件是否把一次失败扩大成停服，以及停服是否真正推进到资源退休。

### 案例 C：UDP 不等 TCP ACK，仍受发送预算和帧交接限制

U1-C 使用自定义 UDP JPEG 分片协议，**不是 RTP/JPEG**。同一完整 JPEG 的分片携带帧编号、时间戳、总长度、偏移和 CRC。NetworkFrames 只有一个 61440 B 私有 JPEG 缓冲区，借出期间不能覆盖；发送端还必须给其他任务和网络事务留出执行时间。

因此，改用 UDP 并不等于没有背压，也不保证任意大小 JPEG 都能达到 25 FPS。生产发送背压、视频帧调度和验收控制器的 QUERY/BUSY 是三种不同机制。

## 2. 故障现象

### 案例 A：提交耗时与整帧 ACK 等待叠加

下表来自 `67a4271dcb41e4c3d4075a23e786400ed0352cd5` 的[历史性能复盘][http-history]。该两次被动采样的原始 PCAP 未归档且本轮未找到，不能声称重新完成了逐包独立复现。

| 历史采样 | 观察值 | 证据边界 |
|---|---:|---|
| 原发送调度 | 约 8 s、43 个完整且已确认 JPEG，约 5.55 FPS | 历史汇总；43 帧 CRC 全对 |
| 原样本 JPEG 大小中位数 | 9533 B | 与快发样本并非同一批图像 |
| 原样本起发至整帧确认中位数 | 约 163 ms | 不是采集至显示的端到端延迟 |
| 快速提交采样 | 约 6 s、55 帧，约 9.33 FPS | 历史汇总；55/55 CRC 匹配 |
| 快发首段至末段 | 60.89 ms | 历史时序统计 |
| 快发末段至最终 ACK | 46.17 ms | 不能单独归因为 Windows、Nagle 或延迟 ACK |
| 快发总耗时中位数 | 106.91 ms | 分项中位数之和不必严格等于总量中位数 |
| 快发 JPEG 大小中位数 | 8848 B | 约 8.64 KiB；不能用不同场景样本证明纯调度收益 |

### 案例 B：服务故障、端口拒绝与 MDIO 累计计数

2026-11-26 的[原始会话转录][n5-session]保留了两次不同运行的读数，不能把它们连接成同一轮计数下降：

| 运行现场 | 记录 |
|---|---|
| 一次驱动统计 | `MAC=2 DMA=0 MACerr=0 MDIO=11` |
| 另一轮无断点运行 | `phase=2 flags=3 lifecycle=5 MDIO=9` |
| PC 观察 | ICMP Echo Reply；TCP 80 为 RST/ACK；当轮没有成功取得 JPEG |

原固件未记录逐次 MDIO 失败的阶段与完整寄存器现场。计数增加支持“发生过管理访问失败”，但不证明当时是进入即忙、等待截止、具体哪次读操作触发，或其与 TCP RST 的逐时因果。

### 案例 C：旧 100 帧约 13.078 FPS，新短样本约 25.673 FPS

| 项目 | 旧 H2，2026-12-03 | 后续 H2，2026-12-04 |
|---|---:|---:|
| 完整 JPEG | 100 帧 | 100 帧 |
| JPEG 字节合计 | 964017 B | 1045715 B |
| 对应 UDP 数据报 | 756 | 794 |
| 第一至第 100 帧完成间隔 | 7.569873300 s | 3.856172200 s |
| 帧率计算 | `99 / 7.569873300` | `99 / 3.856172200` |
| 完成间隔帧率 | 13.0781581245 FPS | 25.6731273567 FPS |
| 图像与 CRC | 100 帧通过 | 100 帧通过，保存 JPEG 与 PCAP 重组逐字节相同 |
| 可以推出的结论 | 旧版本该批样本的接收时序 | 新版本该批样本达到 25 FPS 短测门槛 |
| 不能推出的结论 | 低速全部由某个 BUSY 分支造成 | 30 分钟稳定、任意场景 25 FPS、正式产品已验收 |

两轮图像大小、运行版本及会话不同，不是严格同场景单变量实验。后续目录名中的 `BUSY_FIX` 指验收控制器修复版会话，不能用目录名证明生产 UDP 背压实现发生过相同修复。

## 3. 复现条件

### 案例 A：保留原 E7 对照条件

历史比较涉及 V1 板、320×240 JPEG、8 B 分段复制、50 ms 调度以及 E7 的可选快速 TCP 提交。原应用发送环和 `TCP_SND_BUF` 均为 2920 B，一个约 9 KiB JPEG 必须分多次交接。

`4830c60965f54041bc8adee08f7717c02c9e40ea` 只向独立 E7 的 MJPEG 路由提供快速提交选项。不能把设置 `g_e7_period_ms=50`、一次 Watch 的约 10 FPS 或 Host PASS 当作 20 FPS 实板验收。历史采样缺少原 PCAP，也不能在本轮仅凭报告重算上述时序。

### 案例 B：分别复核旧失败与整改后路径

旧失败版本的 MDIO9/11、服务 FAULT、Ping/RST 原件属于 2026-11-26。整改基于 R1 的 AXI 私有 JPEG 布局，最终软件候选为 `5768c9f9afaf248cdcf4e1d155dce11c69a71b2c`。

软件回归运行真实生产 Service、Mailbox、lwIP、HTTP 和帧归还协议，模拟 MAC MMIO、链路与 Camera 数据；这能验证故障传播和退休顺序，不能模拟出真实 PHY 总线故障根因。之后 V1 实板通过 Windows 共享口 DHCP，执行 H0/H1/H2/H3 分阶段检查，阶段编号与后来 UDP、V3 H3 不同。

### 案例 C：固定接收口径，不混合计数窗口

后续 UDP H2 计划记录板端 `192.168.50.2`、PC `192.168.50.10`、UDP5600、Profile1、320×240。固件来自控制器提交 `15cfc755967809430b4d7c5077b4df146b4b9845`，继承生产性能修改 `78278968afafe881f8bda2584c490206ef9a191a`。

新 H2 使用首 100 张保存图像对应的 PCAP 完成时间，没有丢弃预热帧或选择最快窗口。MCU 前后统计另覆盖 15700 个发送帧，不是同一段 3.856172200 s。本文是历史说明，不授权重新烧录、改网卡、修改控制器变量或启动新实板测试。

## 4. 排查过程

### 案例 A：先区分采集、提交与确认

1. Watch 中采集约 31 FPS，而网页完成计数约 5–6 FPS，说明“能采到帧”不足以证明网络链路吞吐。
2. 历史追踪将一帧划分为首段发送、末段发送和累计 ACK 到达，发现整帧确认晚于末段提交。
3. 检查 `EthTcp_PollConnection()`：每轮提交的长度受应用环连续区、`tcp_sndbuf()`、队列和 MSS 共同限制，原默认重试间隔为 20 ms。
4. 快发选项只在成功提交或输出后允许尽快继续；窗口或资源不足时仍退让，未取消背压。
5. 历史快发采样提高至约 9.33 FPS，但 `waiting_ack` 仍阻止下一帧开始。20 FPS 及多帧在途方案没有完成该轮实板验收。

### 案例 B：把首次硬件失败与软件放大分开

| 时间/提交 | 排查与变化 | 能证明的范围 |
|---|---|---|
| 2026-11-26，原始 N5 失败归档 | 保存 CRC 失败、后续超时、TCP RST 和 MDIO9/11 | CRC 失败与服务故障分别存在；首次 MDIO 阶段缺失 |
| `8b27465f6bc55ba15393d4ee3798f940f2204c9c` | 分类 MDIO/PHY/硬件错误；首故障锁存；分离 drain poll；自动推进 Stop | 软件实施，不是自然硬件根因证明 |
| `5768c9f9afaf248cdcf4e1d155dce11c69a71b2c` | 完成候选回归，包括故障注入129–135 | 指定注入下的连续失败、收尾与一次恢复 |
| `e384e31e7836211f109db13cf52f1de7da64c8b7` | 归档软件结果、构建和实板方案 | 该报告当时实板为 NOT_RUN |
| 2026-11-28，后续 H1/H2/H3 | 实际 Flash、MPU、DHCP、HTTP、拔插及首故障保留取证 | 各阶段实际执行范围，不倒填软件交付时的 NOT_RUN |

初轮故障注入131曾发现就绪计数与 lifecycle 跨两轮发布，最终候选调整后重测；[初始失败文件][mdio-initial-fail]保留。旧 IPC Status 仍有缺少 `app_status.h` 的基线失败，不能把“186/186 ApplicationV3 场景通过”写成所有软件测试全 PASS。

### 案例 C：检查发送预算与异步帧交接

旧 H2 的每帧平均约 7.56 包。旧预算每 10 ms 最多两次尝试，理论上限约 200 次/s；按该样本达到 25 FPS 已需要约 189 包/s，几乎没有重试及唤醒余量。历史分析还观察到首片至末片平均约 40.09 ms、前一帧末片至下一帧首片平均约 36.34 ms，但不能把全部间隙归因于某个 CPU 函数。

`78278968afafe881f8bda2584c490206ef9a191a` 同时调整了预算与生产消息推进，具体见第6章。此前 `d329365e3fbaeccc860223330ec01e8cf09435e8` 已有 `ERR_MEM` 一次重试分支；性能提交并未新增这项语义。之后 `15cfc755967809430b4d7c5077b4df146b4b9845` 修改验收控制器的 QUERY 与前台命令调度，生产 C/H 未因该控制器修复而改变。两次修改不能合称一个 UDP BUSY 根因修复。

## 5. 根因分析

### 案例 A：已确认门控，未确认全部 ACK 等待原因

源码可直接确认两个约束：TCP 发送推进的预算/退让，以及 MJPEG 在一帧尾部被累计 ACK 覆盖前不申请下一帧。历史测量支持它们影响帧率，但没有保存可重放的性能 PCAP，不能重新证明每个延迟分布，也不能把约 46 ms 等待单独归因于某个 PC TCP 策略。

TCP 是字节流，协议本身不认识 JPEG 帧。等待整帧 ACK 才开始下一帧是该 MJPEG 实现的应用策略，不是 TCP 要求。是否取消该门控，还要审计在途字节、连接代次、multipart 完整性与单私有缓冲所有权，不能直接删一个判断就宣称完成优化。

### 案例 B：两处软件放大路径已定位，物理触发仍 NOT_PROVEN

旧路径中，MDIO 读失败与部分非法 PHY 状态共用 `ETH_IO`；运行期一次失败便停止 MAC。应用收到故障后开始 Stop，却仍走完整网络轮询，只有显式 STOP/RESTART 命令路径继续驱动 `NetworkService_Stop()`。完整轮询可能重新启动 READY MAC，而 HTTP Listener 已关闭，形成“地址/ICMP可用，但服务端口不可用”的不完整收尾。

这两处路径可由源码差异和真实生产路径故障注入验证。它们不能解释第一次 MDIO 为什么失败。后续自然现场的 MB 在读取时已经为0，也不能倒推出等待期间没有忙过，或者认定硬件事务一定持续了10ms：原实现同时有时间和自旋上限。

### 案例 C：忙是暂未接纳，不是已交付，也不一定是永久故障

`EthNetif_Output()` 把 MAC 发送环暂满的 `ETH_BUSY` 映射为 lwIP `ERR_MEM`。UDP TX 另有 `tx_no_memory` 与 `tx_busy` 统计，用来区别 PBUF 分配/复制失败和下层暂忙。视频层没有把第一次 `ERR_MEM` 立即变成永久服务 FAULT，而是保留同一帧偏移，按预算最多再试一次。

已经确认的是这套有限背压契约及性能提交的预算/交接变化。尚未证明的是：旧 13.078 FPS 主要由多少次真实 MAC BUSY 导致，或者存在某个单独的生产“BUSY误当失败”缺陷并由后续提交修复。后续100帧吞吐提高不是这种专属因果证明。

## 6. 修复方案

### 案例 A：加快成功后的 TCP 提交，保留 ACK 与所有权边界

历史快发修改位于 `eth_tcp_enable_fast_send()` 和 `EthTcp_PollConnection()`，提交为 `4830c60965f54041bc8adee08f7717c02c9e40ea`。成功后可继续推进；资源受限仍等待后续轮询。该 E7 选项不等于正式多帧 ACK 流水线。

当前代码中，`eth_tcp_send()` 先把整段复制到应用发送环；`tcp_write(..., TCP_WRITE_FLAG_COPY)` 成功后才回收该段应用环空间。lwIP 自己的副本继续等待 ACK。JPEG 私有租约则在 JPEG 数据全部复制到应用环后归还，**不需要等 ACK 才归还原 JPEG**。尾部 CRLF 仍计入 `frame_end`，`eth_mjpeg_ack()` 等累计 ACK 覆盖它才增加整帧完成计数。

```mermaid
flowchart TD
    A[到达选帧时隙] --> B{waiting_ack为0?}
    B -- 否 --> W[等待累计ACK推进]
    B -- 是 --> C[借用完整JPEG]
    C --> D[提交multipart头/JPEG/尾分隔符]
    D --> E{应用环有空间?}
    E -- 否 --> F[保留偏移与租约 后续重试]
    F --> D
    E -- 是 --> G[同步复制进应用环]
    G --> T[并行的TCP轮询以COPY消费应用环]
    T --> U[lwIP副本等待ACK]
    G --> H{JPEG已全部复制?}
    H -- 是 --> I[归还JPEG私有租约]
    H -- 否 --> D
    I --> J[尾分隔符提交 设置frame_end和waiting_ack]
    J --> L{waiting_ack且累计ACK覆盖frame_end?}
    U --> L
    L -- 否 --> W
    W --> L
    L -- 是 --> M[完成计数加1 清waiting_ack]
    M --> A
```

多帧在途只是历史后续提案，本文没有实现或认定它已通过验收。20 FPS 目标仍未由上述 HTTP 证据证明。

### 案例 B：先退休，再有界重建，不靠再次发送 STOP

整改包含以下实际契约：

- `EthMac_AccessPhyRegister()` 区分 Busy-on-entry 与提交后的等待截止，记录 AR/DR、HCLK、MDC CR、PHY地址、寄存器、读写类型和 Tick。首记录位于 `0x2001FFC0` 的64B UNINIT窗口，44B有效记录带校验，不被 MAC reset 或恢复覆盖；暖复位保留记录的 Tick 与本次计数可能属于不同开机轮次。
- `EthNetwork_Service()` 对瞬时 MDIO 失败保留上次确认链路，累计连续实际失败。正常样本、Link Down或协商等待打断该连续序列。累计次数不等于连续失败次数。
- `AppV3_NetworkAdvance()` 在3次连续失败或严重错误时进入统一故障收尾。停止期间使用 `eth_network_drain_poll()` 推进在途RX和lwIP定时器，跳过可能重新启动MAC的正常PHY/地址管理。
- `NetworkService_BeginStop()` 关闭新帧和业务准入；`NetworkService_Stop()` 依实际绑定顺序退休视频私有借用、Transport、HTTP、Camera事务，最后退出DHCP/ARP/netif/MAC。未确认退休时保留所有权。
- `NetworkService_AdvanceStop()` 每轮继续推进，整体130s截止不随重试延长。失败保留未退休资源，取消自动启动，不以清空变量制造成功。
- 仅符合条件的活动期MDIO故障允许每次显式START/RESTART后自动重建一次。完整退休后冷却500ms，使用故障时的完整活动配置快照重建，并最多等待30s确认地址和相应端点就绪。显式STOP取消自动恢复；重建失败或再故障不无限重启。

```mermaid
flowchart TD
    A[NetworkTask实际驱动采样] --> B{MDIO/Link/硬件结果}
    B -- 单次MDIO失败 --> C[保留已确认链路 累计streak]
    C --> D{连续失败达到3?}
    D -- 否 --> A
    B -- 正常或正常Link变化 --> E[清MDIO streak 按链路状态推进]
    E --> A
    B -- PHY状态或MAC/DMA严重错误 --> F[锁存运行首错]
    D -- 是 --> F
    F --> G[BeginStop 关闭准入和新帧]
    G --> H[drain_poll和AdvanceStop持续退休]
    H --> I{全部资源已退出?}
    I -- 否且未到截止 --> H
    I -- 失败或到截止 --> J[保留资源和首错 取消自动恢复]
    I -- 是 --> K{MDIO且本轮恢复资格仍有效?}
    K -- 否 --> L[等待显式命令]
    K -- 是 --> M[冷却500ms 用完整配置快照重建一次]
    M --> N{30s内端点就绪?}
    N -- 是 --> A
    N -- 否 --> G
```

HTTP/Echo的就绪检查包括Listener；后来接入UDP Video后，则检查地址、ARP与视频帧准入。图中“重新就绪”不是仅将state写为ACTIVE。Camera原始Lease仍由Camera合法拥有者处理，Network通过RETURN、RETURN_ACK、RETURN_ACK_CONSUMED协议退休，不直接跨任务释放底层帧。

### 案例 C：预算、有限重试与帧交接一起推进

生产性能提交 `78278968afafe881f8bda2584c490206ef9a191a` 的主要变化为：

1. 保持每轮最多两次尝试，把滑动窗口从10ms改为5ms，预算约由200提高到400次/s；失败尝试也扣预算。
2. `eth_udp_video_wait_ms()` 计算下一次有用推进的等待；有待发帧时不固定休眠10ms，也不以零等待忙循环占CPU，非零上限至少让出1ms。
3. 一帧成功提交后，NetworkService通过 `NetworkFrames_RequestNext()` 及时接续合法需求；只有事务IDLE、无pinned、无ready副本等条件满足才请求下一帧。
4. Camera Ethernet JPEG路径减少成功借用/归还后的多轮等待，仍保留原身份和队列背压。负向OFFER先完成终结消费确认，再冷却10ms，避免READY拒绝造成忙循环。
5. 保持唯一61440B AXI私有缓冲、8B复制与DSB、CRC、原Camera FIFO、消息队列和任务栈。没有引入双缓冲。

```mermaid
flowchart TD
    A[NetworkTask轮询] --> B{正在等待归还确认?}
    B -- 是 --> R[用同一token推进归还]
    B -- 否 --> C{RUNNING且发送预算可用?}
    C -- 否 --> W[按下一预算/期限有界等待]
    C -- 是 --> D{已有pinned视图?}
    D -- 否 --> E[Acquire唯一JPEG视图]
    E --> F[检查250ms借用期限 格式化当前分片]
    D -- 是 --> F
    F --> G[扣一次尝试预算 同步复制至PBUF并发送]
    G --> H{返回结果}
    H -- ERR_OK --> I[仅此时推进JPEG偏移]
    I --> J{全部分片已被本机接纳?}
    J -- 否 --> W
    J -- 是 --> K[计frames_sent 归还私有视图]
    K --> L[原事务允许时RequestNext]
    H -- 首次ERR_MEM --> M[保留偏移/token 仅允许再试一次]
    M --> W
    H -- 其他失败或再失败 --> N[终结丢帧并归还视图]
    W --> A
    R --> A
    L --> A
    N --> A
```

`EthUdpTx_Submit()` 为每包申请PBUF_RAM并同步复制。调用者不把指向JPEG私有区的裸指针交给lwIP长期保存；本地pbuf引用在调用后释放，内部引用按协议栈契约退出。`ERR_OK`只代表本机发送接口接纳，不能证明DMA完成或PC收到。UDP不提供本方案的分片重传，当前有限重试也不是端到端可靠传输。

## 7. 验证结果

### 案例 A：HTTP只证明到约9.33 FPS的历史短样本

保留5.55/9.33 FPS、55帧CRC和用户未命中断点的历史汇总。由于原性能PCAP缺失，这些数据不能在本轮重新逐包审计；用户反馈的稳定运行没有精确时长归档。相关Host覆盖CRC、FIN/RST、零窗口、恢复与快发调度，但不能代替实板长稳或20 FPS验收。

### 案例 B：软件注入通过与自然实板阶段分别记账

| 验证版本/阶段 | 结果 | 范围和限制 |
|---|---|---|
| R2/R3软件候选5768c9f，ApplicationV3 | 186/186 PASS，O0/O2 | 场景129单次失败，130 HTTP借用时自动收尾/重建，131 TCP/UDP与恢复一次上限，132驱动停止失败，133 DHCP恢复截止，134迟到Lease，135显式STOP取消恢复 |
| 同批其他历史测试 | 旧IPC Status BASELINE_FAIL保留 | 不将所有专项合并成“全软件PASS” |
| N5 H0，2026-11-28 | PASS（软件哈希核验） | 360个构建输入；不是板上通信验收 |
| N5 H1，2026-11-28 | PASS | CM7 Flash独立读回217992B、DCache与MPU Region2–6；前两次下载失败/输入范围错误原记录保留 |
| N5 H2，2026-11-28 | PASS | DHCP DORA、ARP、同轮IP及HTTP `/health` 200；未验证视频 |
| N5 H3，2026-11-28 | PASS（原报告执行范围） | 拔插、DHCP二次获取、HTTP恢复、自然首故障和Keil RST保留；自动重建attempts=0、successes=0，**NOT_OBSERVED** |

N5 H3中，恢复后Link Up至新DHCP ACK约1.581s；自然MDIO等待超时累计8，DMA/MAC错误均0。首次记录为stage2、Tick230104、AR=`0x0001040C`、DR=`0x00007809`、HCLK240MHz、CR=`0x400`、PHY0寄存器1读取。CR对应除102，MDC约2.353MHz。Keil RST（暖复位）前后九字段一致，但物理触发仍NOT_PROVEN。**拔插后的链路恢复PASS不等于实板触发了三连MDIO故障自动重建。**

### 案例 C：25FPS数据窗口与MCU宽窗口分开

后续100帧检查记录794包、1045715B、FrameID36383–36482，缺失ID为0，CRC及320×240解码100/100，保存图像与PCAP重组100/100逐字节一致。接收器统计非法、冲突、CRC、超时和淘汰均0。

但MCU前后更宽窗口中，`mdio_wait_timeouts`从67增至133，发送帧从36380增至52080，丢帧仍2，DMA/MAC错误仍0，发送错误和帧超时为0。不能把这66次MDIO都归入3.856s短窗口，也不能因数据窗口通过就宣称全程无错误。该H2记录中的最终有序STOP revision8为NOT_RUN。

验收控制器修复的[独立复测报告][controller-summary]只给出其采样范围内的接纳、首帧和STOP/RESTART结果，不宣称整体UDP Video、100轮或25FPS已验收。随后新的H2数据又属于单独目录，应分别关联版本和证据。

后来2026-12-05的V3 H3固定首300帧达到25.3454268034 FPS，但整轮接收器仍FAIL：提前关闭发生在STOP证据完成前，全日志少六个完整帧，3次重组超时、2次淘汰。该轮MDIO0→3的宽窗口、真实物理延迟缺证和STOP身份缺项仍保留。合并后的正式CM7 JPEG/Raw/CM4构建0E/0W、主机矩阵512 PASS/2历史FAIL，不会将该硬件FAIL改为PASS；正式main固件的合并后实板验收仍NOT_RUN，见[最新分范围状态][postmerge-status]。

## 8. 最终状态

| 独立问题 | 状态 | 尚未闭环内容 |
|---|---|---|
| HTTP每轮提交和整帧ACK门控造成的性能约束 | **MITIGATED** | 历史快发短样本约9.33 FPS；20FPS、多帧流水线及正式长稳未证明；原性能PCAP缺失 |
| MDIO故障的软件放大与自动收尾缺陷 | **MITIGATED**；所列软件修正已由指定注入验证 | 不能将软件回归范围扩成自然硬件故障的完整证明 |
| 第一次真实MDIO失败的物理触发原因 | **NOT_PROVEN** | 自然等待/自旋截止的触发、暖复位记录归属及与视频问题的因果 |
| UDP生产背压与有限预算推进 | **MITIGATED** | 25.673 FPS仅100帧短测；最终STOP、长稳、正式产品联合实板缺项仍在 |
| “25FPS由新增生产BUSY语义修复单独造成” | **NOT_PROVEN** | 已找到的性能差异为预算/交接，原来已存在ERR_MEM一次重试 |
| 后来V3 H3整轮接收与收尾 | **OPEN（原验收FAIL保留）** | 缺帧具体机制、物理延迟和完整收尾证据，不由本文关闭 |
| 正式main合并后实板验收 | **NOT_RUN** | 本文没有执行硬件测试，也不恢复已取消任务 |

## 9. 技术原理与经验总结

### 把三个“已经发送”拆开

HTTP路径有至少三层完成条件：JPEG字节进入应用发送环，`tcp_write(COPY)`让lwIP取得自己的副本，对端累计ACK覆盖字节。相应地，JPEG租约、应用环空间、lwIP未确认队列不是同一资源，归还时刻不能混用。应用可以在自己的借用已解除后继续等待ACK，TCP也可以在窗口允许时保留多个在途段。

UDP路径也有分层：私有JPEG视图、单包PBUF、MAC发送描述符、PC接收与JPEG重组。成功提交一包只允许推进发送偏移，不能据此增加PC已收帧数。失败时若误增偏移，PC必然缺片；若已接纳却盲目重发，又会制造重复包。所以重试必须基于接口是否明确未接纳，并有次数、时间与资源上界。

### 背压必须有界，但不能把所有忙都当故障

暂时没有应用环、PBUF或DMA槽时，立即永久停服会放大瞬时压力；无限重试则会占住NetworkTask和唯一JPEG缓冲。当前实现用少量尝试、保留偏移、有限重试和250ms借用截止折中，并让RX、定时器、Mailbox与停止流程继续运行。

5ms两次尝试的约400次/s是发送尝试预算，不是保证400个成功UDP包/s。100帧样本平均约8包时，25FPS需要约200包/s；若JPEG接近61440B上限，按1364B分片至少46包，一秒25帧约1150包，已超过该预算。因此不能只调整一个间隔就承诺最大帧也有25FPS。

### 恢复是资源退休后的新实例

MDIO管理通道的瞬时失败、PHY真实Link Down和MAC/DMA硬件错误不是同一种状态。累计诊断计数用于保留历史，连续失败采样用于升级策略；重置统计不能修复硬件。

同样，服务“恢复”必须包括旧Listener、PCB、pbuf、发送环、Frame事务及接口退出，再按完整配置建立新实例。停止期间继续走能自动Start的正常轮询，会把“仍要排空”与“允许重新营业”混在一起。drain poll的价值正在于允许资源完成退休，而不重新开启业务。

### 让性能数字带上分母、样本和版本

100帧完成时刻之间有99个间隔，所以本次用99除首末完成跨度；不能把进程启动、等待用户F5或另一段MCU计数时间混入分母。HTTP确认帧率、UDP完整重组帧率、相机采集帧率和显示刷新率应独立记录。缺原始PCAP时保留历史汇总等级，缺物理同钟光学端点时不输出伪造的P50/P95延迟。

## 10. 源码与证据索引

### 当前源码入口

以下行号固定在 `6f8e50176be90ff1fa4c77e08c021d42ce0731e5`，不是随未来main漂移的行号。

| 文件与函数 | 固定位置 | 责任 |
|---|---|---|
| `CM7/Service/Ethernet/eth_mjpeg.c` | [eth_mjpeg_ack:55、poll:138、ACK门控:172/218][src-mjpeg] | 按连接累计ACK确认整帧；JPEG全部复制后归还租约 |
| `Platform/Ethernet/eth_tcp.c` | [EthTcp_Sent:127、PollConnection:316、COPY:378、eth_tcp_send:477][src-tcp] | 应用环复制、lwIP副本、累计ACK分别推进 |
| `Platform/Ethernet/eth_mac.c` | [eth_mac_service:394、RecordMdioFault:535、AccessPhyRegister:569][src-mac] | MDIO分类、首次现场与底层服务 |
| `Platform/Ethernet/eth_network.c` | [EthNetwork_Service:157、poll:320、drain_poll:344][src-network] | 连续MDIO采样与停止期安全轮询 |
| `CM7/ApplicationV3/Services/Network/network_service.c` | [BeginStop:385、Stop:408、Fault:467、AdvanceStop:481、AdvanceRecovery:504、Advance:766][src-service] | 单执行者的准入、退休、恢复与配置快照 |
| `Platform/Ethernet/eth_netif.c` | [ETH_BUSY→ERR_MEM:42][src-netif] | MAC暂忙向lwIP反馈背压 |
| `Platform/Ethernet/eth_udp_tx.c` | [EthUdpTx_Submit:123、send:149、stop:173][src-udp-tx] | PBUF同步副本、发送结果与PCB退休 |
| `CM7/Service/Ethernet/eth_udp_video.c` | [BeginFrame:122、BudgetAvailable:148、poll:206、wait_ms:275][src-udp-video] | 单帧分片、预算、有限重试与归还 |
| `CM7/ApplicationV3/Services/Network/network_frames.c` | [AcquireView:138、ReleaseView:167、RequestNext:318][src-frames] | 唯一私有JPEG视图和Camera消息事务 |

### 历史修改、报告与原始数据

| 证据 | 完整提交/原件位置 | 用法 |
|---|---|---|
| E7 HTTP/快发性能汇总 | [67a4271dcb41e4c3d4075a23e786400ed0352cd5][http-history] | 5.55/9.33FPS与55CRC；原性能PCAP缺失 |
| E7快发实际差异 | [4830c60965f54041bc8adee08f7717c02c9e40ea][http-fast-change] | 成功后快速提交，受限继续退让；非多帧ACK流水线 |
| 旧N5故障转录和原件 | [12e21347db5d6a6988a037f1a17fd82a9953328f][n5-session] | MDIO9/11与HTTP RST；同目录保留独立CRC失败 |
| MDIO实施 | [8b27465f6bc55ba15393d4ee3798f940f2204c9c][mdio-change] | 读取真实差异，不把物理原因补造为已确认 |
| R2/R3最终软件报告 | [e384e31e7836211f109db13cf52f1de7da64c8b7][mdio-verification] | 实际候选5768c9f、129–135注入、原失败及硬件NOT_RUN时间点 |
| N5 H0/H1/H2 | [H0/H1归档23b76fb1a8aca473d9a095d22c558503027d59f3][n5-h01]、[H2 DHCP/HTTP][n5-h2] | 哈希、Flash/MPU、DORA与health各自范围 |
| N5 H3真实拔插/MDIO现场 | [7d108b5f5a5822bd853c1fe43b1ac936f9b24798][n5-h3] | H3报告PASS但自动重建NOT_OBSERVED |
| 旧UDP H2原始结果 | [12f57ddc0f9cfac440de890ff7a78bde4f2417cf][udp-old-timing] | 13.078158FPS的精确十进制PCAP时间 |
| UDP预算/交接性能修改 | [78278968afafe881f8bda2584c490206ef9a191a][udp-perf-design] | 设计与实际提交；原ERR_MEM一次重试已存在 |
| 验收控制器QUERY/BUSY整改 | [15cfc755967809430b4d7c5077b4df146b4b9845][controller-change] | 仅测试控制器接纳/调度，与生产发送背压分开 |
| 该控制器的实板采样归档 | [85353f47c2ded5f393ef2f3c9b7eeb5128d6b6eb][controller-summary] | 采样范围PASS，整体UDP/25FPS等不由该包声称通过 |
| 后来V3 H3与合并状态 | [6f8e50176be90ff1fa4c77e08c021d42ce0731e5][postmerge-status] | 旧实板FAIL、正式构建与主机结果、正式硬件NOT_RUN |

可访问的两个Git内PCAP和本地25FPS原件如下。SHA是整文件SHA-256，不是JPEG的CRC32：

| 原始文件 | 大小与SHA-256 |
|---|---|
| [N5 H3_Link_Recovery.pcapng][n5-h3-pcap] | 8380 B；`81aa523da307277970536d94edb0d0a375e964e0c9df66829b302a213e0e616f` |
| [旧UDP H2_100_FRAMES_01.pcapng][udp-old-pcap] | 19569640 B；`e9d5cded61d3f14fbaf81c59c9b5f2b23b1ef85797f18ebccb9b2adc46d80db3` |
| 新25FPS本地 `LIVE_01/H2_100_FRAMES_01.pcapng` | 8510400 B；`d07f73da412c6771d2c0abdc42f02c14a1e3c4da67e3ab508c9eebf46261ab8d` |
| 新25FPS本地 `RESULTS_01/H2_TIMING.json` | 2044 B；`6372bbe58ec3577fed8ae47d62c6a72297159a436be08dfe169751714aa67ac2` |
| 新25FPS本地 `RESULTS_01/H2_ANALYSIS.json` | 238389 B；`04d6655ae5a08ea62eae2c17da8634e05af7330401e940379b31fbc553869624` |

新25FPS本地根目录为 `D:/32/STM32H7/h7_mac_wk/output/Ethernet/hardware/UDP_BUSY_FIX_H2_20261204_01/`；同目录的 `DATA_WINDOW_RESULT_01.json`、`PRE_COUNTERS_RECORD_01.json`、`POST_COUNTERS_RECORD_01.json` 明确短测、MCU宽窗口和最终STOP缺项。原件本机可访问，不宣称这些文件已在该历史分支或本轮文档提交新增远端备份。

### 缺失或未证明的项目

- E7两轮HTTP性能PCAP未找到，43/55帧和61/46ms只能按历史汇总引用，不能包装成本轮重放。
- 旧N5首次MDIO故障没有完整分阶段现场。后续自然首故障虽捕获stage2，也未证明等待截止的物理触发；暖复位保留与当前计数须分开。
- N5 2026-11-28 H3自动重建未触发；软件注入PASS不替代该硬件路径。
- 25.673FPS只覆盖首100帧；最终STOP revision8缺证，15700帧宽窗口MDIO新增66次根因未关闭。
- 未找到一个“新增生产ERR_MEM非致命语义”并单独解释翻倍收益的提交；已找到的是原有有限重试与后续预算/交接优化。
- 后来V3 H3整轮FAIL、缺帧机制、物理延迟和完整STOP身份缺项继续保留；正式main合并后硬件NOT_RUN。本文不将这些缺项列为已修复。

[http-history]: https://github.com/ruk93668-creator/h7_mac/blob/67a4271dcb41e4c3d4075a23e786400ed0352cd5/Docs/Ethernet/DebugReview/10_E7_TCP视频帧率性能Debug.md
[http-fast-change]: https://github.com/ruk93668-creator/h7_mac/commit/4830c60965f54041bc8adee08f7717c02c9e40ea
[n5-session]: https://github.com/ruk93668-creator/h7_mac/blob/12e21347db5d6a6988a037f1a17fd82a9953328f/Docs/Ethernet/Integration/Evidence/N5Hardware_2026-11-26/SESSION_NOTES.md
[mdio-change]: https://github.com/ruk93668-creator/h7_mac/commit/8b27465f6bc55ba15393d4ee3798f940f2204c9c
[mdio-verification]: https://github.com/ruk93668-creator/h7_mac/blob/e384e31e7836211f109db13cf52f1de7da64c8b7/Docs/Ethernet/Integration/N5_R2_R3_VERIFICATION.md
[mdio-initial-fail]: https://github.com/ruk93668-creator/h7_mac/blob/e384e31e7836211f109db13cf52f1de7da64c8b7/Docs/Ethernet/Integration/Evidence/N5R2R3/initial-fault-injection-failures.json
[n5-h01]: https://github.com/ruk93668-creator/h7_mac/tree/23b76fb1a8aca473d9a095d22c558503027d59f3/Docs/Ethernet/Integration/Evidence/N5R2R3/Hardware/H0_H1_H2_20261128
[n5-h2]: https://github.com/ruk93668-creator/h7_mac/blob/e57b4c44cf1ae18316dd4f5943760fa6051f89a4/Docs/Ethernet/Integration/Evidence/N5R2R3/Hardware/H0_H1_H2_20261128/H2_DHCP_HTTP.md
[n5-h3]: https://github.com/ruk93668-creator/h7_mac/blob/7d108b5f5a5822bd853c1fe43b1ac936f9b24798/Docs/Ethernet/Integration/Evidence/N5R2R3/Hardware/H3_20261128/H3_Hardware_Validation.md
[n5-h3-pcap]: https://github.com/ruk93668-creator/h7_mac/blob/7d108b5f5a5822bd853c1fe43b1ac936f9b24798/Docs/Ethernet/Integration/Evidence/N5R2R3/Hardware/H3_20261128/H3_Link_Recovery.pcapng
[udp-old-timing]: https://github.com/ruk93668-creator/h7_mac/blob/12f57ddc0f9cfac440de890ff7a78bde4f2417cf/Docs/Ethernet/UDP/Hardware/H2_20261203_01/Evidence/H2_TIMING_EXACT.json
[udp-old-pcap]: https://github.com/ruk93668-creator/h7_mac/blob/12f57ddc0f9cfac440de890ff7a78bde4f2417cf/Docs/Ethernet/UDP/Hardware/H2_20261203_01/Evidence/H2_100_FRAMES_01.pcapng
[udp-perf-design]: https://github.com/ruk93668-creator/h7_mac/blob/78278968afafe881f8bda2584c490206ef9a191a/Docs/Ethernet/UDP/Performance25/DESIGN.md
[controller-change]: https://github.com/ruk93668-creator/h7_mac/commit/15cfc755967809430b4d7c5077b4df146b4b9845
[controller-summary]: https://github.com/ruk93668-creator/h7_mac/blob/85353f47c2ded5f393ef2f3c9b7eeb5128d6b6eb/Docs/Ethernet/UDP/Hardware/BusyFix_Retest_20261204/FINAL_SUMMARY.json
[postmerge-status]: https://github.com/ruk93668-creator/h7_mac/blob/6f8e50176be90ff1fa4c77e08c021d42ce0731e5/Docs/Ethernet/Integration/H3/H3_POST_MERGE_STATUS.md
[src-mjpeg]: https://github.com/ruk93668-creator/h7_mac/blob/6f8e50176be90ff1fa4c77e08c021d42ce0731e5/CM7/Service/Ethernet/eth_mjpeg.c#L55
[src-tcp]: https://github.com/ruk93668-creator/h7_mac/blob/6f8e50176be90ff1fa4c77e08c021d42ce0731e5/Platform/Ethernet/eth_tcp.c#L127
[src-mac]: https://github.com/ruk93668-creator/h7_mac/blob/6f8e50176be90ff1fa4c77e08c021d42ce0731e5/Platform/Ethernet/eth_mac.c#L394
[src-network]: https://github.com/ruk93668-creator/h7_mac/blob/6f8e50176be90ff1fa4c77e08c021d42ce0731e5/Platform/Ethernet/eth_network.c#L157
[src-service]: https://github.com/ruk93668-creator/h7_mac/blob/6f8e50176be90ff1fa4c77e08c021d42ce0731e5/CM7/ApplicationV3/Services/Network/network_service.c#L385
[src-netif]: https://github.com/ruk93668-creator/h7_mac/blob/6f8e50176be90ff1fa4c77e08c021d42ce0731e5/Platform/Ethernet/eth_netif.c#L42
[src-udp-tx]: https://github.com/ruk93668-creator/h7_mac/blob/6f8e50176be90ff1fa4c77e08c021d42ce0731e5/Platform/Ethernet/eth_udp_tx.c#L123
[src-udp-video]: https://github.com/ruk93668-creator/h7_mac/blob/6f8e50176be90ff1fa4c77e08c021d42ce0731e5/CM7/Service/Ethernet/eth_udp_video.c#L206
[src-frames]: https://github.com/ruk93668-creator/h7_mac/blob/6f8e50176be90ff1fa4c77e08c021d42ce0731e5/CM7/ApplicationV3/Services/Network/network_frames.c#L138
