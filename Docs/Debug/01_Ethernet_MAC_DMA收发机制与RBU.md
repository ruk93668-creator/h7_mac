# Ethernet MAC/DMA 收发机制与 RBU

本文用本工程的描述符实现解释一次完整收发，再分别复盘两个历史问题：早期有效接收为 `0/1000`，以及人为暂停 RX Poll 后的资源耗尽与恢复。二者没有共享的已证实根因。

| 资料角色 | 固定版本及用途 |
|---|---|
| 当前机制说明 | `6f8e50176be90ff1fa4c77e08c021d42ce0731e5`，已合并生产源码；本篇函数行号默认对应此版本 |
| E3.5 实测驱动 | `5d8ed49e540b94a0714a5982323f2bd3bc409948`；不能用当前源码行号冒充当时固件 |
| E3.5 独立测试入口 | `175b14da6e98a63702a6d09846986ba10e03ef26`；该版本至下面的历史归档之间，`e35_main.c` 没有变化 |
| 历史报告、截图和转录 | `67a4271dcb41e4c3d4075a23e786400ed0352cd5`，2026-11-21 DebugReview 所在版本 |

历史报告未全部进入当前 main，文中使用固定提交链接。本文没有修改驱动、重跑测试或补造历史现场，也不把后来其他板型、固件的验收结果追认给早期会话。

## 1. 问题背景

### 1.1 为什么需要先拆开 MAC、DMA 与应用统计

LAN8742A 是 PHY，负责物理链路；STM32H747 的 Ethernet MAC 处理以太网帧；DMA 根据描述符读取或写入内存。应用看到的接收数量，还要经过 CPU Poll、数据复制和测试协议分类。

因此，以下几件事并不等价：

- PHY 显示 Link Up。
- DMA 已经把一帧写入某个 RX buffer。
- CPU 收到过 RI 中断。
- `eth_ring_rx()` 把帧复制给了调用者。
- 测试采样处于 active，且把该帧认作当前测试序号。

本工程采用复制接口。调用者没有直接取得 Ethernet DMA buffer 指针；DMA 描述符和内部收发副本由底层维护。这个边界使上层不必管理 DMA 描述符，却要求底层正确完成 OWN、软件索引、Tail 和回收的交接。

### 1.2 四个物理槽为什么只能同时使用三个

[`eth_dma.h:7`](https://github.com/ruk93668-creator/h7_mac/blob/6f8e50176be90ff1fa4c77e08c021d42ce0731e5/Platform/Ethernet/eth_dma.h#L7) 定义：每方向四个物理描述符，`ETH_RING_CAPACITY = ETH_RING_SIZE - 1`。空出的一个位置是本驱动的 Tail 边界，避免满环时生产者和消费者位置相等产生歧义。

这不是“第四个槽永久不用”：TX 的空闲边界随提交/回收移动；RX 用 `rx_guard` 明确记录当前保留槽。环转一圈后，任何物理槽都可能成为 guard。

| 对象 | 实际设计 |
|---|---|
| 每方向描述符 | 4 个，最多 3 个可用 |
| 描述符大小 | 32 B：前 16 B 硬件字段，后 16 B skip；配合 `DSL=4` |
| 每槽内部 buffer | 1536 B，32 B 对齐 |
| 软件帧长上限 | `ETH_FRAME_MAX=1522`，不由调用者自行跨槽拼帧 |
| TX 软件身份 | `pending[]`、`ticket[]`、`tx_count`、提交/回收索引 |
| RX 软件身份 | `rx_head`、`rx_guard`、跨描述符错误丢弃状态 |

## 2. 故障现象

### 2.1 案例 A：PC 发了 1000 帧，板端有效接收为零

2026-11-17 的掉线恢复复测记录中，PC 抓到 1000 个内容和序号正确的测试帧；板端结束采样却报告：

| 字段 | 历史观察 |
|---|---:|
| `received / unique` | 0 / 0 |
| `missing` | 1000 |
| `active / ignored / passed` | 0 / 0 / 0 |
| 累计 RX / IRQ RX | 1026 / 1026，即 `0x402` |
| 后续累计 RX | 1029 → 1032，即 `0x405 → 0x408` |
| MAC/DMA 中断错误 | 当时反馈为 0 |

来源是[原始板端观察报告](https://github.com/ruk93668-creator/h7_mac/blob/67a4271dcb41e4c3d4075a23e786400ed0352cd5/Docs/Ethernet/BOARD_SMOKE_EVIDENCE.md#L25)和[恢复复测转录](https://github.com/ruk93668-creator/h7_mac/blob/67a4271dcb41e4c3d4075a23e786400ed0352cd5/Tests/Ethernet/rx_recovery_board_results.json)。这些数字没有共同的实时采样窗口：累计 RX 增长只能证明接收路径曾有活动，不能证明那 1000 个测试序号已经进入板端。

`active=0` 也不能独立证明“忘记启动采样”：正常执行结束命令后本来就会变成 0。

### 2.2 案例 B：人为暂停 Poll，RBU 出现；恢复后累计到 32

2026-11-18 的会话 356/357 是有意制造资源耗尽，不能与案例 A 合成同一个故障。

| 阶段 | 原始观察 | 证据边界 |
|---|---|---|
| 356 暂停前 | MAC RUNNING，`rx_delivered=24`、`irq_rx=24`、RBU=0 | 计数在原截图可见；OWN=7 是历史报告中的用户确认 |
| 356 Poll 暂停、发包后 | `rx_delivered=24` 不动，`irq_rx=27`、RBU=1，MAC 仍 RUNNING | 原截图可见这些计数；OWN=0 是用户确认，所存截图裁剪区未显示 OWN 字段 |
| 357 恢复并跑新会话后 | `valid_rx=1000`、`next_sequence=1001`，错误/缺序/重包为 0 | `rx_357_metrics.png` 可直接核对 |
| 357 累计驱动快照 | RBU=32，RX/OWN/DMA/MAC 错误为 0 | 缺恢复排空到下一批发送之间的边界快照，额外 31 次的阶段未定位 |

原件：[356 基线](https://github.com/ruk93668-creator/h7_mac/blob/67a4271dcb41e4c3d4075a23e786400ed0352cd5/Docs/Ethernet/Evidence/E3_5_20261118/board/rx_356_baseline.png)、[356 耗尽](https://github.com/ruk93668-creator/h7_mac/blob/67a4271dcb41e4c3d4075a23e786400ed0352cd5/Docs/Ethernet/Evidence/E3_5_20261118/board/rx_356_exhausted.png)、[357 会话](https://github.com/ruk93668-creator/h7_mac/blob/67a4271dcb41e4c3d4075a23e786400ed0352cd5/Docs/Ethernet/Evidence/E3_5_20261118/board/rx_357_metrics.png)、[357 驱动累计值](https://github.com/ruk93668-creator/h7_mac/blob/67a4271dcb41e4c3d4075a23e786400ed0352cd5/Docs/Ethernet/Evidence/E3_5_20261118/board/rx_357_statistics.png)。

## 3. 复现条件

以下记录历史触发条件，供理解和设计下一次取证使用，不表示本轮已经重跑。

### 3.1 历史环境与镜像身份

| 项目 | 已有记录 |
|---|---|
| MCU / PHY | STM32H747 / LAN8742A，PHY ID `0x0007C131` |
| 对端 | Windows “以太网 3”，PC MAC `EC:1A:C3:3E:DB:B2` |
| 板端测试 MAC | `02:47:47:00:00:01` |
| 测试协议 | 原始 Ethernet 帧，EtherType `0x88B5`；不是 DHCP/IP 业务 |
| 356/357 帧长 | 60 B，PC 每轮提交 1000 帧 |
| E3.5 本机 AXF | `output/Ethernet/e35/eth_e35.axf`，SHA-256 `2cb678e48429b6e12b56f30186f360c7da18f236e348fa61ab2310a49f06980c` |
| 板上镜像独立 Verify/读回 | 当时未完成；本机 AXF 哈希不能代替它 |

早期资料没有充分的板卡版本身份记录，本篇不擅自称其为后来的 V1 验收。E3.5 报告把驱动输入绑定至 `5d8ed49e540b94a0714a5982323f2bd3bc409948`、测试源绑定至 `175b14da6e98a63702a6d09846986ba10e03ef26`，但仍保留板上 Flash 身份缺口。

### 3.2 两套测试入口不能混用

| 入口 | 开始/结束采样 | Poll 控制 | 判定特点 |
|---|---|---|---|
| 旧 Smoke | 命令 5 / 6 | 没有 E3.5 的 9/10 开关 | 固定 MAC、长度、载荷和序号；没有 session 字段；inactive 时分析器直接返回 |
| E3.5 | 命令 7 / 8 | 命令 9 暂停、10 恢复 | 锁存 session/长度/VLAN；`raw_rx` 与 `valid_rx/ignored` 分开 |

E3.5 的 9/10 只改变 `g_e35_poll_enabled`。主循环、heartbeat 和 IRQ 仍可推进，它没有调用 MAC Stop，也没有直接修改 OWN 或 Tail。见[测试入口第 150 行](https://github.com/ruk93668-creator/h7_mac/blob/175b14da6e98a63702a6d09846986ba10e03ef26/Tests/Ethernet/e35_main.c#L150)及[命令处理第 274 行](https://github.com/ruk93668-creator/h7_mac/blob/175b14da6e98a63702a6d09846986ba10e03ef26/Tests/Ethernet/e35_main.c#L274)。

### 3.3 受控耗尽的历史触发

在 MAC RUNNING、环原有空闲容量时暂停 Poll，再由 PC 发包。DMA 可以消费已发布的三个 RX 槽，CPU 不归还容量，最终没有新的可用 RX 描述符。恢复 Poll 后，消费完成帧、归还旧 guard 并更新 Tail，才重新提供容量。

这与暂停 CPU 不是相同实验。CPU Halt 会同时改变主循环和 ISR 的可观测性；若 DMA 在 Halt 期间仍运行，状态还可能继续变化。历史案例 A 缺少这种同步取证，不能由一个 Watch 截图倒推出当时 CPU 是否运行。

## 4. 排查过程

### 4.1 案例 A：先把“PC 发出”与“板卡交付”分开

最初已取得单帧 TX/RX 和一轮 1000 帧固定内容 RX 的成功反馈。后续用户描述的掉线恢复场景中，PC 内容校验通过，但板端有效计数为零。这个场景描述并不证明 Link Down 是零计数的原因。

排查把以下候选分开：采样窗口未对齐、CPU/Watch 状态、Poll 是否推进、帧是否匹配，以及真实 DMA 交付异常。明确 active 和运行状态后，先发送一帧，用户确认 `received=1 / unique=1 / missing=999`；再次同步采样，完整 1000 帧通过。对应更正提交是 `a19e2ed5d5b01096f87d6f566ceabf7b74696701`。

这次成功排除了“当前路径完全不能接收”的说法，但没有恢复旧现场中缺失的时间关系。原报告因此继续保留零计数限制，没有把它改成操作失误或驱动已修复。

### 4.2 E3.5：增加能够区分层次的观测

E3.5 把底层交付数、测试分类数和会话身份分开，并增加受控 Poll 开关。源码审计也确认：`eth_mac_rx_poll()` 不需要先等一次 RI 中断；它直接检查运行门禁，再查看描述符。ISR 不负责复制和交付帧。

因此“IRQ 增长、应用不增长”有多种解释。只有知道正在比较哪一层、哪个时间窗，才能进一步定位；不能先认定 Cache、Tail 或中断丢失。

### 4.3 会话 356/357：证实资源耗尽与恢复，留下新的分段缺口

356 暂停 Poll 后，交付计数仍是 24，IRQ 到 27，RBU 出现。这与三个已发布 RX 槽被 DMA 消费、CPU 没有归还的受控条件一致。恢复 Poll 后，新会话 357 的有效 1000 帧收齐，说明该历史条件下可以恢复通信，报告记录未重启 MAC。

复查发现，RBU 累计已从 1 到 32，中间缺乏独立的“暂停静默终值、恢复排空终值、新批次发送初值”。所以不能把额外 31 次都归入暂停，也不能把它们写成 31 帧丢包或全部属于正常行为。

### 4.4 证据工具也接受审计

旧版 `e35_peer.py` 在线检查了数据，但写盘 PCAP 缺少包载荷。356/357 的历史文件保留为 16024 B 原件，不能作为完整重放证据。工具修复提交 `309447bba7d2df06bfede84a6c912ce4285ab8f7` 后，会话 371 才有可完整回放的长测 PCAP。

这项工具修复没有修改板端 OWN、Tail 或驱动，不能写成 RX 故障修复。详见[证据更正说明](https://github.com/ruk93668-creator/h7_mac/blob/67a4271dcb41e4c3d4075a23e786400ed0352cd5/Docs/Ethernet/Evidence/E3_5_20261118/README.md)。

## 5. 根因分析

### 5.1 已证实的机制与未证实的历史原因

| 判断 | 证据支持范围 | 不能扩大的结论 |
|---|---|---|
| 暂停 CPU Poll 会使可用 RX 容量耗尽 | 356 的有意操作、交付/IRQ/RBU 快照及 OWN 用户确认 | 不证明早期零计数也暂停了 Poll |
| 恢复 Poll 后可以重新发布容量并通信 | 描述符算法与 357 新会话 1000/1000 | 不确定额外 31 次 RBU 发生的阶段 |
| RI 计数不等于应用有效帧数 | ISR 与 Poll/分类源码分离 | 不能用累计 IRQ 1026 证明某批 1000 帧已入板 |
| 本轮所用非缓存 DMA 池复制路径可工作 | 371 完整载荷、板端会话数及 DCache 压力结果 | 不证明历史零计数是 Cache 导致，也不证明所有 DMA/SDRAM 路径 |

### 5.2 案例 A 保持 NOT_PROVEN

旧现场没有同时段的 active、heartbeat、Poll 调用、头槽 OWN、DMA 游标、Tail 与发送序号时间窗。采样未对齐、CPU Halt、Poll 停止、协议不匹配和硬件交付异常仍只能作为待区分候选，没有足够证据把其中某一项提升为根因。

尤其不能使用这条推理：“重新开启 active 后成功，所以之前一定未开启 active。”操作重试同时改变了时间、状态和流量；它不是只有一个变量的受控对照。

### 5.3 RBU 的首次受控出现与后续 31 次必须拆开

RBU 是 DMA 接收资源不可用的状态事件。当前 H747 头文件中 `DMACSR.RBU`、`DMACIER.RBUE` 都是 bit 7，即 `0x80`，见[冻结 CMSIS 定义](https://github.com/ruk93668-creator/h7_mac/blob/6f8e50176be90ff1fa4c77e08c021d42ce0731e5/Drivers/CMSIS/Device/ST/STM32H7xx/Include/stm32h747xx.h#L8759)。

中断可能合并状态；软件 W1C 后，硬件也可能再次置位。计数单位是 ISR 看到的事件，不是线上缺少的帧。真实丢失必须靠会话发送总数和板端唯一有效序号对账。

356 的第一个 RBU 有受控耗尽背景；357 结束看到的额外 31 次没有分段证据。现有主机游标模型验证软件发布次序，不能替代真实 MTL FIFO、总线与中断时序，更不能补算这 31 次。

## 6. 修复方案

### 6.1 本篇没有一项可以冒充“零计数根因修复”的生产补丁

受控耗尽恢复使用原有驱动，没有为了得到 1000/1000 改 OWN、Tail 或错误检测。实际完成的是描述符机制实现、独立测试入口和观测改进；历史零计数与 RBU 分段原因未关闭。

以下以当前固定源码解释已有实现，供理解其为什么安全；它不声称这些语句是针对旧零计数新增的修复。

### 6.2 内存、描述符与 MMIO 的职责

| 内容 | 地址/容量 | 所有者 |
|---|---|---|
| TX 描述符 | `0x24078000`，4×32 B | CPU/DMA 依 OWN 交接 |
| RX 描述符 | `0x24078080`，4×32 B | CPU/DMA 依 OWN 交接 |
| TX 内部副本 | `0x24078100`，4×1536 B | 提交后直到回收/安全停止前不可复用 |
| RX 内部 buffer | `0x24079900`，4×1536 B | 已发布时归 DMA，完成后由 CPU 复制 |
| 整个对象 | `[0x24078000, 0x2407B100)`，12544 B | 独立 `.ethernet_dma` 对象 |
| 链接/MPU 窗口 | `[0x24078000, 0x24080000)`，32 KiB | Region 4，非缓存 Normal 内存 |

结构尺寸和偏移由 [`eth_dma.c:4`](https://github.com/ruk93668-creator/h7_mac/blob/6f8e50176be90ff1fa4c77e08c021d42ce0731e5/Platform/Ethernet/eth_dma.c#L4) 的编译期检查约束；窗口由 [`eth_memory_configure():14`](https://github.com/ruk93668-creator/h7_mac/blob/6f8e50176be90ff1fa4c77e08c021d42ce0731e5/Platform/Ethernet/eth_memory.c#L14) 与 [正式 Scatter](https://github.com/ruk93668-creator/h7_mac/blob/6f8e50176be90ff1fa4c77e08c021d42ce0731e5/MDK-ARM/h7_mac_CM7_custom.sct) 约束。

描述符里的地址、长度和 OWN 决定单槽访问权限；Tail 寄存器向硬件发布环边界。只写 Tail 不能让 CPU 安全覆盖 DMA-owned buffer；只清中断也不会产生新的接收容量。

### 6.3 一次完整 TX

[`eth_ring_tx():58`](https://github.com/ruk93668-creator/h7_mac/blob/6f8e50176be90ff1fa4c77e08c021d42ce0731e5/Platform/Ethernet/eth_dma.c#L58) 的顺序是：

1. 检查长度和指针，并拒绝调用者数据/ticket 与专用 DMA 对象重叠。
2. `tx_count==3` 时返回 `ETH_BUSY`，不覆盖、不等待、不偷偷丢弃旧帧。
3. 同时确认该槽 `pending==0` 且 OWN=0，再把输入同步复制到内部 TX buffer。
4. 填写地址、buffer 长度和完成中断位；登记 pending、ticket、计数与下一提交位置。
5. 屏障后，写 OWN、FD、LD 和帧长；再屏障，最后 kick Tail 到下一描述符。
6. DMA 完成后清 OWN；软件 [`eth_ring_reclaim():112`](https://github.com/ruk93668-creator/h7_mac/blob/6f8e50176be90ff1fa4c77e08c021d42ce0731e5/Platform/Ethernet/eth_dma.c#L112) 按提交顺序检查头槽、错误和 FD/LD，再归还 ticket、清 pending、减少 `tx_count`。

```mermaid
sequenceDiagram
    participant C as 调用任务
    participant R as 软件TX环
    participant M as 内部TX buffer/描述符
    participant D as MAC/DMA
    C->>R: eth_mac_tx_submit(data,length,ticket)
    R->>R: 检查容量、pending、OWN
    R->>M: 同步复制数据，填写地址/长度
    R->>R: 登记ticket与软件占用
    R->>M: DSB → 发布OWN/FD/LD → DSB
    R->>D: DMACTDTPR = 下一描述符地址
    R-->>C: 提交成功，原输入可复用
    D->>M: 读取内部副本并发送，完成写回/清OWN
    C->>R: eth_mac_tx_reclaim()
    R->>M: 只检查按序队头，OWN清后读完成状态
    R-->>C: 返回ticket与成功/错误完成
    R->>R: 清pending，释放一个软件容量
```

OWN 清零与 reclaim 是两个时点。即便 DMA 已经完成，软件未回收的槽仍计入 `tx_count`。因此 TX `ETH_BUSY` 不能只靠“OWN 看起来都清了”来否定；还要检查软件回收是否推进。

### 6.4 一次完整 RX：归还的是旧 guard

[`eth_ring_reset():31`](https://github.com/ruk93668-creator/h7_mac/blob/6f8e50176be90ff1fa4c77e08c021d42ce0731e5/Platform/Ethernet/eth_dma.c#L31) 在硬件安全停止后清环，先发布 0、1、2，保留槽 3。MAC Start 设置 RX Tail 为槽 3 地址。

[`eth_ring_rx():155`](https://github.com/ruk93668-creator/h7_mac/blob/6f8e50176be90ff1fa4c77e08c021d42ce0731e5/Platform/Ethernet/eth_dma.c#L155) 先检查头槽 OWN。OWN=1 返回 EMPTY；OWN=0 后执行屏障，再读帧长和状态。

- 正常完整帧：复制到调用者，增加 `rx_delivered`。
- 调用者容量不足：返回 `ETH_CAPACITY` 和所需长度，保留该帧与索引供重试。
- 错误、分片、缺 FD/LD、非法长度：不交付，记录错误并消费；跨描述符错误帧按 dropping 状态丢弃到结束。

正常消费或错误丢弃后，`EthDma_PostRx()` 重新准备**旧 guard** 的地址/字段，经屏障发布 OWN；当前已消费槽成为**新 guard**，随后 Tail 指向它。

```mermaid
flowchart TD
    A[读取 rx_head 描述符] --> B{OWN仍为1?}
    B -->|是| E[返回EMPTY，不动环]
    B -->|否| C[DSB后读取状态和长度]
    C --> D{完整且有效的单槽帧?}
    D -->|否| F[计rx_errors，维护dropping]
    D -->|是| G{调用者容量足够?}
    G -->|否| H[返回CAPACITY，保留头槽和帧]
    G -->|是| I[复制给调用者，计rx_delivered]
    F --> J[重备旧rx_guard的buffer地址]
    I --> J
    J --> K[DSB → 发布旧guard OWN → DSB]
    K --> L[已消费槽成为新rx_guard]
    L --> M[rx_head前进；DMACRDTPR指向新guard]
    M --> N[归还一个可接收容量]
```

以初始 head=0、guard=3 为例：消费槽 0 后发布槽 3，新 guard 是槽 0，Tail 为 `0x24078080`。不是立即把刚复制完的槽 0 再次交给 DMA。下一次消费继续轮转；硬件可能马上消费新发布的槽，所以运行中某个 OWN mask 不必等于纸面静态示例。

### 6.5 IRQ、RBU 与停止的边界

[`ETH_IRQHandler():479`](https://github.com/ruk93668-creator/h7_mac/blob/6f8e50176be90ff1fa4c77e08c021d42ce0731e5/Platform/Ethernet/eth_mac.c#L479) 读取原始状态、记录 TI/RI/TBU/RBU，再以 `snapshot & W1C_mask` 确认事件并执行 DSB。RBU 单独出现不进入 fatal 锁存；FBE/CDE/TPS/RPS、MAC 收发状态异常是另一路径。ISR 不复制 payload、不扫软件环、不做阻塞 MDIO。

RBU 的 W1C 只清状态。真正恢复容量来自 RX Poll 的 guard 发布和 [`EthMac_KickRx():640`](https://github.com/ruk93668-creator/h7_mac/blob/6f8e50176be90ff1fa4c77e08c021d42ce0731e5/Platform/Ethernet/eth_mac.c#L640) 更新 `DMACRDTPR`。此屏障回调的准确符号是 [`EthMac_MemoryBarrier():623`](https://github.com/ruk93668-creator/h7_mac/blob/6f8e50176be90ff1fa4c77e08c021d42ce0731e5/Platform/Ethernet/eth_mac.c#L623)。

停止也不能直接清几个变量就宣告安全。当前 [`eth_mac_stop():340`](https://github.com/ruk93668-creator/h7_mac/blob/6f8e50176be90ff1fa4c77e08c021d42ce0731e5/Platform/Ethernet/eth_mac.c#L340) 先确认复位/停止成功，才统计待发为 aborted 并回到 READY；失败保持故障，不把未发送帧记为 completed。下一次 Start 在硬件复位成功后才重建描述符。

## 7. 验证结果

### 7.1 软件与实板必须分开

| 验证层 | 历史结果 | 覆盖范围与限制 |
|---|---|---|
| 描述符主机测试 | PASS | OWN、guard、满/空、错误、容量不足与 1000 次回绕；不能模拟真实总线/FIFO |
| 独立硬件游标模型 | PASS | 耗尽/恢复，每方向 3000 帧；不能解释现场额外 31 次 RBU |
| 早期固定内容 RX | 1000/1000 用户确认 | PC 原件完整，板端数来自用户反馈；未独立读回 Flash |
| 历史零计数那一轮 | 保留失败 | 缺少同步现场，不因下一轮成功而改写 |
| 356 有意耗尽 | 受控现象已观察 | RX 交付 24 不动、IRQ 到 27、RBU 到 1；OWN 来自用户确认 |
| 357 恢复新会话 | 功能恢复通过 | `valid_rx=1000`、`next_sequence=1001`，错误/重包/缺序为 0；RBU31次增量未闭合 |
| 371 长测 | 指定负载下 PASS | 完整 PCAP、板端会话数和 DCache 压力；不是峰值吞吐测试 |

软件结果沿用[当时最终审计](https://github.com/ruk93668-creator/h7_mac/blob/67a4271dcb41e4c3d4075a23e786400ed0352cd5/Docs/Ethernet/E3_5_FINAL_AUDIT.md)，本轮没有重新运行这些测试。

### 7.2 会话 371 的窄范围通过

| 项目 | 已记录值 |
|---|---:|
| PCAP 大小 / 记录数 | 65,487,344 B / 124,075 |
| 双向捕获时间交集 | 619.5577759742737 s |
| PC→板 | 62000/62000 |
| 板→PC | 61999/61999 |
| 损坏、缺序、重复、乱序 | 各为 0 |
| 板端 `CCR / memory_valid` | `0x00070200` / 1 |
| 缓存压力循环 | 108482 |
| 板端 RX/OWN/DMA/MAC 错误、RBU | 均为 0 |

来源：[盘上重放 JSON](https://github.com/ruk93668-creator/h7_mac/blob/67a4271dcb41e4c3d4075a23e786400ed0352cd5/Docs/Ethernet/Evidence/E3_5_20261118/pcap_replay_371.json)、[会话截图](https://github.com/ruk93668-creator/h7_mac/blob/67a4271dcb41e4c3d4075a23e786400ed0352cd5/Docs/Ethernet/Evidence/E3_5_20261118/board/duplex_371_metrics.png)、[驱动累计截图](https://github.com/ruk93668-creator/h7_mac/blob/67a4271dcb41e4c3d4075a23e786400ed0352cd5/Docs/Ethernet/Evidence/E3_5_20261118/board/duplex_371_statistics.png)。

371 是 512 B、限速稳定性负载。619.558 s 是双向捕获交集，不能直接代替整个操作会话的持续时间。累计 `tx_submitted=128495` 也不能冒充本轮发送数 61999。

这轮证明非缓存 DMA 池与缓存调用者 buffer 之间的复制路径在该负载下数据一致。它没有关闭历史 Flash 身份/MPU 原始读回缺口，也不证明所有 SDRAM、Camera DMA 或未来零拷贝路径。

### 7.3 不要误读 PC JSON 的方向

356/357 的 PC JSON 中 `board_received=0`、`hardware_pass=false` 原样保留。这里 `board_received` 是 **PC 收到板端发送帧的数量**，不是板卡接收 PC 的计数。这两轮板端 TX 关闭，板端 RX 的 1000/1000 结论来自 Watch 与会话记录。

不能因为这个字段是 0，就推翻或伪造板端 RX 结果；也不能把它改成 1000 来让 JSON 看上去通过。两种来源必须并列说明。

## 8. 最终状态

| 独立问题/门禁 | 状态 | 依据 |
|---|---|---|
| 历史 `received=0/1000` 的唯一根因 | **NOT_PROVEN** | 当时报告保持 OPEN；缺同窗口 CPU/Poll/OWN/发送证据，没有根因修复结论 |
| 受控暂停造成耗尽后的通信恢复 | **MITIGATED** | 已观察到 Poll 恢复和新会话收齐；此处表示恢复机制有效，不把有意耗尽当产品缺陷，也不宣称解释所有 RBU |
| RBU 从 1 到 32 的额外 31 次发生阶段 | **OPEN** | 缺暂停静默、排空完成、新批次开始的独立边界值 |
| E3.5 板上 Flash 独立身份及 Region 4/5 原始读回 | **NOT_RUN** | 当时未采；不能以本机 AXF 或后来的其他镜像追认 |

本篇不使用 FIXED 来描述旧零计数或 RBU31次增量。第 7 章的 PASS 是已执行用例的结果，不是所有历史问题都已修复的总状态。

## 9. 技术原理与经验总结

### 9.1 OWN 是访问许可，软件身份是复用许可

`volatile` 描述符保证编译器按需要访问字段，却不自动解决 Cache 可见性、总线顺序或资源生命周期。OWN=1 时 CPU 只观察必要状态，不能读取或改写仍由 DMA 使用的 payload，也不能重配该描述符；OWN=0 后，TX 还要通过 pending/ticket 回收，RX 还要完成复制或丢弃。

内部副本的价值在于：TX submit 成功返回后，调用者可立即复用自己的输入，因为 DMA 读取的是底层副本。RX 返回的也是调用者自己的内存，不会在下一次 DMA 接收时被覆盖。

### 9.2 DSB 不能代替 Cache 维护

本驱动把 DMA 对象放在专用非缓存 Region 4，DSB 用于数据、描述符、OWN 和 Tail 的发布顺序。若将其搬到缓存区，不能只保留这些屏障就假定一致性仍成立；脏 Cache line 的写回和 DMA 写入后的失效是另一套责任。

ST 的 [AN4839](https://www.st.com/resource/en/application_note/an4839-level-1-cache-on-stm32f7-series-and-stm32h7-series-stmicroelectronics.pdf) 说明 CPU/DMA 共享缓存内存时的维护需求；本工程采用非缓存池的具体证据仍是源码、链接布局与被限定的实测。官方原理不能证明历史零计数由 Cache 导致。

### 9.3 计数必须属于同一方向、同一会话、同一窗口

| 计数/观察 | 能证明什么 | 不能直接证明什么 |
|---|---|---|
| PC 出站抓包 | PC 提交/捕获了测试内容 | 板端实际收到 |
| `irq_rx` | ISR 观察到了 RI 事件 | 每个帧已交付或属于当前测试 |
| `rx_delivered` | 底层成功复制给调用者 | 应用认为协议、session、序号有效 |
| E3.5 `raw_rx` | 测试入口取得一帧 | 当前 session 有效唯一帧 |
| `valid_rx` | 通过当前测试格式分类 | 无重包；仍须核对 gaps/late_or_duplicate/next_sequence |
| `irq_rbu` | ISR 观察到接收资源不可用状态 | 丢包数、发生阶段或唯一根因 |

旧 Smoke 的 `g_eth_test_rx_count` 先于 `EthTestRx_Inspect()` 增长，分析器 inactive 时直接退出；E3.5 则另外记录 raw/ignored。因此比较不同版本的同名“接收数”前，必须先看它在哪一层加一。

### 9.4 资源耗尽需要分段取证

有学习价值的耗尽实验至少分为：正常基线、暂停后耗尽、保持暂停且停止新流量、恢复 Poll 排空、安静后新会话。每个边界保存同类数据，才能定位增量。

应成组记录会话身份、active、CPU 运行状态、heartbeat、poll_calls、head/guard、OWN mask、Tail、DMA 当前游标、原始状态/最后 IRQ、驱动错误和对端时戳。Watch 不是原子快照，不能把不同刷新时刻的字段拼成一个不存在的瞬时状态。

这也是本次最重要的未闭环经验：恢复成功能证明恢复路径，不能替代故障现场；一个累计数从 1 到 32，本身没有说明这 31 次发生在哪里。

## 10. 源码与证据索引

### 10.1 当前机制源码

以下链接均固定到 `6f8e50176be90ff1fa4c77e08c021d42ce0731e5`。

| 文件/函数 | 行号 | 本篇使用内容 |
|---|---:|---|
| [`eth_dma.h`](https://github.com/ruk93668-creator/h7_mac/blob/6f8e50176be90ff1fa4c77e08c021d42ce0731e5/Platform/Ethernet/eth_dma.h#L7) | 7 | 容量、位定义、描述符和内部副本结构 |
| [`eth_ring_reset()`](https://github.com/ruk93668-creator/h7_mac/blob/6f8e50176be90ff1fa4c77e08c021d42ce0731e5/Platform/Ethernet/eth_dma.c#L31) | 31 | 安全重建、发布三个 RX 槽、保留 guard |
| [`eth_ring_tx()`](https://github.com/ruk93668-creator/h7_mac/blob/6f8e50176be90ff1fa4c77e08c021d42ce0731e5/Platform/Ethernet/eth_dma.c#L58) | 58 | copy、pending/ticket、OWN、Tail 顺序 |
| [`eth_ring_reclaim()`](https://github.com/ruk93668-creator/h7_mac/blob/6f8e50176be90ff1fa4c77e08c021d42ce0731e5/Platform/Ethernet/eth_dma.c#L112) | 112 | 按序回收、错误完成也归还 ticket |
| [`eth_ring_rx()`](https://github.com/ruk93668-creator/h7_mac/blob/6f8e50176be90ff1fa4c77e08c021d42ce0731e5/Platform/Ethernet/eth_dma.c#L155) | 155 | OWN 检查、容量保留、错误消费、guard 轮转 |
| [`EthDma_PostRx()`](https://github.com/ruk93668-creator/h7_mac/blob/6f8e50176be90ff1fa4c77e08c021d42ce0731e5/Platform/Ethernet/eth_dma.c#L249) | 249 | 重备地址后屏障、发布 OWN |
| [`eth_mac_start()`](https://github.com/ruk93668-creator/h7_mac/blob/6f8e50176be90ff1fa4c77e08c021d42ce0731e5/Platform/Ethernet/eth_mac.c#L257) | 257 | reset 后建环，基址/环长/初始 Tail |
| [`eth_mac_stop()`](https://github.com/ruk93668-creator/h7_mac/blob/6f8e50176be90ff1fa4c77e08c021d42ce0731e5/Platform/Ethernet/eth_mac.c#L340) | 340 | 安全停止、aborted 与 READY |
| [`eth_mac_rx_poll()`](https://github.com/ruk93668-creator/h7_mac/blob/6f8e50176be90ff1fa4c77e08c021d42ce0731e5/Platform/Ethernet/eth_mac.c#L382) | 382 | 不以 IRQ 作为交付前提 |
| [`ETH_IRQHandler()`](https://github.com/ruk93668-creator/h7_mac/blob/6f8e50176be90ff1fa4c77e08c021d42ce0731e5/Platform/Ethernet/eth_mac.c#L479) | 479 | RBU/TBU/RI 计数、fatal 路径与 W1C |
| [`EthMac_MemoryBarrier()` / `EthMac_KickTx()` / `EthMac_KickRx()`](https://github.com/ruk93668-creator/h7_mac/blob/6f8e50176be90ff1fa4c77e08c021d42ce0731e5/Platform/Ethernet/eth_mac.c#L623) | 623 / 630 / 640 | DSB 与实际 Tail MMIO |
| [`eth_memory_configure()` / `eth_memory_valid()`](https://github.com/ruk93668-creator/h7_mac/blob/6f8e50176be90ff1fa4c77e08c021d42ce0731e5/Platform/Ethernet/eth_memory.c#L14) | 14 / 48 | Region 4 属性和实际检查范围 |

### 10.2 历史代码、报告与提交

| 来源 | 固定位置 |
|---|---|
| E3.5 实测驱动 TX/RX | [`5d8ed49e540b94a0714a5982323f2bd3bc409948`，`eth_dma.c:56/145`](https://github.com/ruk93668-creator/h7_mac/blob/5d8ed49e540b94a0714a5982323f2bd3bc409948/Platform/Ethernet/eth_dma.c#L56) |
| E3.5 实测驱动 Poll/IRQ | [`5d8ed49e540b94a0714a5982323f2bd3bc409948`，`eth_mac.c:326/398`](https://github.com/ruk93668-creator/h7_mac/blob/5d8ed49e540b94a0714a5982323f2bd3bc409948/Platform/Ethernet/eth_mac.c#L326) |
| E3.5 独立入口、Poll 与命令 | [`175b14da6e98a63702a6d09846986ba10e03ef26`，`e35_main.c:150/274`](https://github.com/ruk93668-creator/h7_mac/blob/175b14da6e98a63702a6d09846986ba10e03ef26/Tests/Ethernet/e35_main.c#L150) |
| 旧 Smoke 交付/分类顺序 | [`67a4271dcb41e4c3d4075a23e786400ed0352cd5`，`test_main.c:88`](https://github.com/ruk93668-creator/h7_mac/blob/67a4271dcb41e4c3d4075a23e786400ed0352cd5/Tests/Ethernet/test_main.c#L88)、[`eth_test_rx.c:19`](https://github.com/ruk93668-creator/h7_mac/blob/67a4271dcb41e4c3d4075a23e786400ed0352cd5/Tests/Ethernet/eth_test_rx.c#L19) |
| 第一次 1000/1000 记录 | [`69d0fc8890f4d891760359caa7d2abc6a94b7f8d`](https://github.com/ruk93668-creator/h7_mac/commit/69d0fc8890f4d891760359caa7d2abc6a94b7f8d) |
| 零计数限制与恢复复测 | [`a19e2ed5d5b01096f87d6f566ceabf7b74696701`](https://github.com/ruk93668-creator/h7_mac/commit/a19e2ed5d5b01096f87d6f566ceabf7b74696701) |
| E3.5 原始验证报告 | [`67a4271dcb41e4c3d4075a23e786400ed0352cd5`，`E3_5_VALIDATION.md`](https://github.com/ruk93668-creator/h7_mac/blob/67a4271dcb41e4c3d4075a23e786400ed0352cd5/Docs/Ethernet/E3_5_VALIDATION.md) |
| 严格 RX/RBU 最终审计 | [`31339f683d2fad74a61a0d1c85fd828937bdd4be`](https://github.com/ruk93668-creator/h7_mac/commit/31339f683d2fad74a61a0d1c85fd828937bdd4be)，[归档全文](https://github.com/ruk93668-creator/h7_mac/blob/67a4271dcb41e4c3d4075a23e786400ed0352cd5/Docs/Ethernet/E3_5_FINAL_AUDIT.md) |
| PCAP 写盘修复 | [`309447bba7d2df06bfede84a6c912ce4285ab8f7`](https://github.com/ruk93668-creator/h7_mac/commit/309447bba7d2df06bfede84a6c912ce4285ab8f7) |
| 2026-11-21 历史总结 | [PHY/MAC/DMA](https://github.com/ruk93668-creator/h7_mac/blob/67a4271dcb41e4c3d4075a23e786400ed0352cd5/Docs/Ethernet/DebugReview/02_PHY_MAC_DMA底层Debug.md)、[RX0/RBU](https://github.com/ruk93668-creator/h7_mac/blob/67a4271dcb41e4c3d4075a23e786400ed0352cd5/Docs/Ethernet/DebugReview/03_RX零计数_RBU与描述符耗尽.md) |

### 10.3 原始 PCAP 定位及 SHA-256

下列均为本机原件；本次归档只读核对了存在性、大小及已有哈希锚点，没有重写抓包。路径不在 Git，不伪装成 GitHub 可下载附件。

| 用途 | 绝对本地路径 | SHA-256 |
|---|---|---|
| 首轮 PC 1000 帧 | `D:/32/STM32H7/h7_mac_wk/output/Ethernet/rx_batch_20261117_111509.pcapng` | `28a3409a37aefc35c763d0683e78b9838b126f2b6e0d185477b5746342056308` |
| 历史零计数那轮 | `D:/32/STM32H7/h7_mac_wk/output/Ethernet/rx_retest_20261117_112533.pcapng` | `f97dea4b31aa97a6032c41b7af1e5c64b4cb552091c26ce1980f3a06569e6b10`，本次现算；未找到该文件的独立历史哈希锚点 |
| 明确 active 后复测 | `D:/32/STM32H7/h7_mac_wk/output/Ethernet/rx_confirmed_active_20261117_113427.pcapng` | `21e16a967c58c3e992b1e6d75c831893ef78cf1b35a52324447d2aa9a73f85f3` |
| 356 耗尽，旧缺载荷文件 | `D:/32/STM32H7/h7_mac_wk/output/Ethernet/E3_5/board_rx_exhaust_356_20261118_151511/capture.pcap` | `86b1b8ae9b67e16fbfd5b8de338547cc922dcff287e7f833e964638b56ed72e3` |
| 357 恢复，旧缺载荷文件 | `D:/32/STM32H7/h7_mac_wk/output/Ethernet/E3_5/board_rx_recovery_357_20261118_151859/capture.pcap` | `6c216d7f021b15afd0876d12d9f686ec3fc72dc0f3e7460a942ac9d1789a48ad` |
| 371 可重放长测 | `D:/32/STM32H7/h7_mac_wk/output/Ethernet/E3_5/board_duplex_371_20261118_161049/capture.pcap` | `5f3b57470994353e7aa45461d5f1779e3ce15c345922bd451e63b857caa6bee3` |

### 10.4 未找到或当时未采的材料

- 历史零计数窗口原始 Watch 截图的可定位原件与精确时间；现有报告和 JSON 不能补成同步快照。
- 356 暂停静默、恢复排空结束、新会话发送前的边界数据；无法分配额外 31 次 RBU。
- 356 OWN=7→0 的独立完整截图；目前定位到的两张裁剪图只支持对应计数，OWN 来自用户确认记录。
- 356/357 的完整帧载荷 PCAP；旧写盘缺失不能从在线 JSON 还原。
- E3.5 当时板上 Flash Verify/独立读回、MPU Region 4/5 原始寄存器组；不以任何后续固件补造。

### 10.5 官方原理参考

- [ST RM0399 Rev 5](https://www.st.com/content/ccc/resource/technical/document/reference_manual/group0/82/40/1a/07/c9/16/40/35/DM00176879/files/DM00176879.pdf/jcr%3Acontent/translations/en.DM00176879.pdf)，Ethernet 第 61.9、61.10 节及相关描述符/环图；用于硬件概念核对，不证明本次历史根因。
- [ST AN4839](https://www.st.com/resource/en/application_note/an4839-level-1-cache-on-stm32f7-series-and-stm32h7-series-stmicroelectronics.pdf)，Cache 与 CPU/DMA 一致性。
- [Arm CMSIS CPU 屏障说明](https://arm-software.github.io/CMSIS_6/latest/Core/group__intrinsic__CPU__gr.html)，结合冻结工程实际 `__DSB()` 调用阅读；不把最新版文档当作本工程的版本身份。
