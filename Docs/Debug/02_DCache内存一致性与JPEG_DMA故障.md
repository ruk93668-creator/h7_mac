# DCache 内存一致性与 JPEG / DMA 故障

本文把内存一致性原理、JPEG CRC 错误和 DCMI DMA FIFO Error 放在同一条数据路径上复盘，但保留两个故障各自的证据和结论。**没有证据证明 JPEG CRC 错误与 FIFO FE 同源，也没有证据证明 SDRAM 器件本身损坏。**

当前实现按 `6f8e50176be90ff1fa4c77e08c021d42ce0731e5` 核对；历史实验使用各自冻结提交，不用当前实现替代当时固件。本文是历史资料审计，没有重新烧录或执行硬件测试。

## 1. 问题背景

### 内存一致性：同一个地址不一定只有一份数据

Cortex-M7 的 DCache 保存 CPU 访问过的内存行。CPU 修改缓存中的脏行后，外部 SRAM / SDRAM 的内容可以暂时仍是旧值；外设 DMA 访问总线上的内存，不会自动读取 CPU 的脏行。反过来，DMA 写入内存后，CPU 也可能继续命中原来的缓存行。这里首先需要明确谁读写哪个缓冲区，再决定 MPU 属性和缓存维护方式。[ST AN4839](https://www.st.com/resource/en/application_note/an4839-level-1-cache-on-stm32f7-series-and-stm32h7-series-stmicroelectronics.pdf) 说明了这类 CPU / DMA 一致性问题。

本工程 Ethernet 采用“CPU 内存 → 复制 → 专用非缓存 DMA 内存”的方案。Camera JPEG FIFO 与 Network 私有 JPEG 是另一组对象，不能因为都叫 Buffer 就套用相同的所有权和缓存操作。

### 案例 A：JPEG CRC 错误

E7 把 OV5640 真实 JPEG 提供给 HTTP/MJPEG。采集计数增长、TCP 能传数据，仍不代表 PC 收到的 JPEG 与发送前副本一致。历史上出现过 CRC 不匹配和 JPEG 解码失败；随后试验把私有副本从 SDRAM 移到 AXI SRAM。N5 正式服务又留下了真实 CRC 失败记录，之后在独立 R1 中固化 AXI 布局并增加同帧对照。

### 案例 B：DCMI DMA FIFO FE

E7 V1 QVGA 提高复制 / 视频发送频率后，CameraCapture 报 `SYS_ERR_IO = -9`，底层 `dma_error = 0x02`。继续隔离发现，不建立 HTTP 会话、仅复制 JPEG，甚至拔掉网线，也可能触发 FE。这个故障发生在相机采集 DMA 路径，不能直接归类为 TCP 错误。

## 2. 故障现象

### 案例 A：网络收到数据，但内容不同

| 证据阶段 | 实际记录 | 能说明什么 |
|---|---|---|
| E7 早期 32 帧汇总 | 11 帧 CRC / 解码通过，21 帧失败 | 当时路径存在内容完整性问题；原始逐帧字节流未找到 |
| E7 独立 18 帧偏移汇总 | TCP 中 JPEG 起始偏移 `mod 4 = 0 / 3` 的 11 帧正常；`1 / 2` 的 7 帧失败 | 存在对齐相关现象；不是对齐导致损坏的充分证明 |
| 替换 JPEG 前 32 字节 | 仍未恢复整帧 CRC | 不能把问题仅归结为 JPEG 头前 32 字节 |
| N5 `start_retry_02` 首帧 | 完整长度 9187 B，板端 CRC `4F71598D`，抓包 CRC `EA653CD0` | 同长度帧在板端声明与 PC 抓包之间不一致，且解码失败 |

E7 数字来自冻结历史复盘 [CRC 专题][e7-crc]；本轮没有原始 32 / 18 帧流可以重新计算偏移分布。N5 数字有独立的 [first_frame_crc.json][n5-fail]，不把两次实验当成同一版本或同一帧。

### 案例 B：先辨认三个不同的编码

| 字段 | 记录值 | 含义 |
|---|---:|---|
| `events.flags` | `0x00000002` | BSP 采集错误事件位 |
| `events.result` / `result` | `0xFFFFFFF7`，即 -9 | 系统层 `SYS_ERR_IO` |
| `events.dcmi_error` | 0 | 本次未记录 DCMI 错误码 |
| `events.dma_error` | `0x00000002` | HAL 的 `HAL_DMA_ERROR_FE` 编码 |
| IRQ 现场 `dma_flags` | `0x00000011` | DMA1 LISR 的 `FEIF0 = 0x01` 与 `HTIF0 = 0x10` |

**`0x11` 不含 TCIF0；HAL ErrorCode 的 `0x02` 也不是 DMA LISR 的原始位号。** 必须分别对照 BSP 采样代码、HAL 错误码和芯片寄存器定义，不能把三者直接做位与运算。冻结 [FE 复盘][e7-fe] 保留了这些读数。

## 3. 复现条件

### 当时的实验条件

| 案例 | 环境 / 配置 | 复现边界 |
|---|---|---|
| E7 CRC | STM32H747 V1、OV5640 JPEG、HTTP/MJPEG；当时私有副本曾位于 SDRAM `0xD07F0000` | 缺原 32 / 18 帧字节流和完整运行输入清单，不提供一条“可精确复现原故障”的新命令 |
| E7 FE | V1、320×240 JPEG 连续采集，复制间隔 50 ms；后续另试 200 ms | 50 ms 与 200 ms 都有失败记录；改慢并未证明解决 |
| Copy-only FE | `g_e7_copy_only = 1`，不发送 HTTP JPEG；一轮 28 次尝试、24 次成功复制后报错 | 把网络发送从必要触发条件中剔除，仍保留相机和 CPU 复制并发 |
| 去掉外部流量 | 关闭网页、静态 / 无 DHCP、拔掉网线 | 仍报相同类型错误，不能继续把 DHCP 或浏览器作为唯一根因 |
| N5 R1 软件对照 | 固定同一张 5294 B JPEG，最后 4 B 跨 FIFO 尾部；O0 / O2 运行真实生产 C 路径 | Cortex-M 模拟与模拟 PC，不是实际板卡四点同时采样 |

当时 E7 使用的是独立测试入口和 Provider；当前正式 `NetworkFrames` 的跨任务消息归还逻辑已经不同。重读旧实验时应固定提交，不能直接在当前 main 修改 Watch 来复现。

### 当前内存布局是解释路径的依据，不是旧硬件读回的替代品

| 对象 | 基址 / 窗口 | 当前用途与属性 | 直接 DMA 访问者 |
|---|---|---|---|
| Camera JPEG FIFO | SDRAM、512 KiB；由 `CAMERA_MJPEG_FIFO_BASE / BYTES` 定义 | Region 2 非缓存采集区；原始帧租约保护其中片段 | Camera DCMI DMA |
| lwIP CPU 内存 | `0x24010000` / 64 KiB，Region 5 | Normal、TEX=1、S=0、C=1、B=1；本次静态布局使用 43232 B | 此复制式 Ethernet 路径不直接用它作 DMA Buffer |
| Network 私有 JPEG | `0x24020000` / 64 KiB，Region 6 | 同上，`s_jpeg` 实占 `0xF000 = 61440 B`，末尾 4 KiB 不属于 JPEG 容量 | 无；Camera / Ethernet DMA 均不访问 |
| Ethernet 描述符和内部包缓冲 | `0x24078000` / 32 KiB，Region 4 | Normal、TEX=1、S=1、C=0、B=0、XN；静态池 12544 B | Ethernet MAC DMA |

这里的 Region 4 / 5 / 6 配置来自 [eth_memory.c][memory]；`.network_jpeg` 与 DMA 窗口归属见 [正式 Scatter][scatter]。Region 5 / 6 受 `ETH_NETWORK_SERVICE` 编译条件控制，不能推广成每个独立测试目标都有相同配置。

## 4. 排查过程

### 内存一致性基线：先验证 Ethernet 复制边界

E3.5 将缓存压力与可缓存调用者缓冲放在 `.e35_cache`，开启 DCache，持续写读 32 KiB 压力数据。TX 接口同步复制完成后，调用者立即用 `0xCC` 污染原缓冲，检查网口是否仍使用正确副本。session 371 的完整抓包和统计支持该路径通过；它验证的是“缓存 CPU 缓冲 → 非缓存 Ethernet 内部缓冲”的复制边界，**不是 Camera SDRAM、所有 MPU Region 或所有 DMA 的联合认证**。详见 [第一篇](01_Ethernet_MAC_DMA收发机制与RBU.md)。

### 案例 A：从偏移规律走到受控副本对照

| 顺序 | 证据 / 动作 | 得到的结论与未得到的结论 |
|---|---|---|
| 1 | 统计 32 帧通过 / 失败；另统计 18 帧的 TCP JPEG 起始偏移 | 发现内容错误与偏移现象，尚不能定位首次损坏的读写指令 |
| 2 | 替换前 32 B 仍不通过 CRC | 不是一个简单的“补头即可恢复”问题 |
| 3 | E7 提交 `4c7d16de5acf495314fc41a79a2a9796f8c4edc0` 将测试私有副本从 SDRAM 移到 AXI SRAM | 提供不同地址 / MPU 路径的对照；Camera FIFO 没有迁移，不能据此判 SDRAM 电气故障 |
| 4 | 后续分段复制、AXI 副本和快速 TCP 提交版本出现 55 帧 CRC 通过 | 组合版本的短样本，不能反推 AXI 单因素已关闭全部问题 |
| 5 | N5 真实首帧仍出现 `4F71598D != EA653CD0` | 正式路径保留了独立失败，不能用 E7 短样本覆盖 |
| 6 | R1 实现 `322f8b780f7b3717ca2c34b93b84f12341488818` 固化私有副本到 AXI，并增加同帧四点模拟对照 | 布局、跨尾复制和同长度 CRC 可在软件中核对；实板当轮 NOT_RUN |
| 7 | N5 R2/R3 H4 真机 100 帧抓包重组、CRC / JPEG 检查 | 后续运行路径有正向硬件证据；仍不是故障首次写坏位置的证据 |

R1 初次 CRC 观察器也失败过：TCP 环和模拟线上长度读成 0，Header CRC 为 null，原因记录为观察器字节转义错误；修正后才重跑。初始构建与测试编辑同时进行还留下输入一致性 false。两类初始结果均保留在 [R1 报告][r1-report] 与 [观察器 FAIL][r1-initial]，没有把它们改成 PASS。

### 案例 B：逐步去掉网络条件，仍不能宣布物理根因

| 顺序 / 提交 | 实验 | 解释边界 |
|---|---|---|
| 初始现象 | 空跑满 60 s、计数增长、不命中；打开网页后命中采集错误 | 形成“并发复制 / 发送可能相关”的线索，不能仅凭先后顺序认定网络 DMA 导致 |
| `88f9feb3e924532a28eaa252783d76dd66b18b25` | 增加 copy-only 诊断，50 ms 一轮出现 28 次尝试、24 次复制后 FE | 无需 HTTP 发包也能触发 |
| `2a2e0de9b07df35164b08c057d37af8cff04588a` | 网页关闭、200 ms、无 DHCP、拔线等对照；读取首次错误与调用栈 | 单纯减慢、去掉 DHCP / 网线未能消除；网络并非必要触发条件 |
| IRQ 堆栈 | `DMA1_Stream0_IRQHandler → Dcmi_CheckErrors → Dcmi_RecordError`，被中断处为 `__rt_memcpy_w` | CPU 当时在复制；缺总线时序，不能证明某一指令必然导致 FIFO 饥饿 |
| `320640d552e77f311d096a203d6254afe6ddeb19` | 每最多 8 B 复制后 DSB；另加整块复制反向对照 | 分段版报告“无命中”，但没有精确持续时长 / 帧数；反向截图只有尝试 5、复制 3 和停点，缺当次错误位，不能额外计为独立 FE 证明 |
| `c8997840ba067e7cc4010cc93c374c18518c2689` | 分段策略接回 HTTP 路径 | 保留已观察到的缓解方式，没有移除 FE 检测 |

当前代码已经把该复制方式提取为公共 [eth_jpeg_copy][jpeg-copy]，测试和正式服务使用同一辅助逻辑；这不能追认旧实验具备后来才建立的 Frame Lease / Mailbox 完整性证据。

## 5. 根因分析

### 已证实的事实

1. 当前 Ethernet DMA 内存为专用非缓存区；`eth_mac_tx_submit()` 不让 DMA 直接持有调用者的可缓存地址。
2. N5 首帧确实出现相同声明长度下 Header CRC 与接收数据 CRC 不同，且 JPEG 结构异常。
3. E7 FE 的原始寄存器错误位是 FEIF0，HAL 上报映射为 `HAL_DMA_ERROR_FE`；网络发送不是复现的必要条件。
4. 复制时必须保持原始 Camera 帧有效，私有副本借出期间也不能覆盖。缓存属性正确不能替代这两类所有权契约。

### 不能由现有证据推出的结论

| 假设 | 本轮判断 | 缺什么证据 |
|---|---|---|
| CRC 错误一定是 DCache 脏行 | NOT_PROVEN | 故障同帧四点实板字节、当轮完整 MPU / Cache 属性和首次差异位置 |
| SDRAM 芯片或布线损坏 | NOT_PROVEN | 独立电气 / 总线证据；迁移副本同时改变了地址和 CPU 访问路径 |
| CRC 与 FE 有同一根因 | NOT_PROVEN | 同时关联的同帧故障采样；两者当前只在相近开发阶段出现 |
| memcpy 长突发导致 FMC / 总线争用，进而 FE | 候选解释，NOT_PROVEN | DMA 请求、FIFO 水位与总线仲裁的同步时序；调用栈只说明 CPU 所在位置 |
| 8 B + DSB 已根治 FE | 不能成立 | 有精确时长 / 帧数、错误计数和并行负载的受控长稳验证 |

### 寄存器现场为什么要注明采样时刻

IRQ 中的错误标志与 CPU 停在断点后读取的 Stream 寄存器不是原子快照。历史读取如下：

| 寄存器 / 样本 | 值 | 可做的解释 |
|---|---|---|
| IRQ `DMA1->LISR` 掩码 | `0x11` | 当时采到 FEIF0 + HTIF0 |
| 暂停后 `DMA1_Stream0->CR` | `0x008E5517` | EN、DBM；CT 指向 M1，word 宽度、存储器 INC4、外设 SINGLE |
| 同轮后读 `FCR` | `0x000000A7` | FE 中断使能，FIFO 模式、FULL 阈值；FS 字段在读取时为 empty |
| 同轮后读 `NDTR` | `0x0000060C` | 1548 个 word 剩余，不能直接当成 JPEG 实际长度 |
| 另一次整块复制对照 | CR=`0x00865517`，FCR=`0xA7`，NDTR=`0x284` | CT / 传输阶段已不同，不能拼接成前一瞬间的连续总线轨迹 |

早期另一个 Camera / USB 案例曾发现 INC4 设置被后续 SINGLE 覆盖；本轮 E7 的 CR 已显示 INC4，不能把那个旧根因移植到这里。本文不展开无关 USB 调试。

## 6. 修复方案

### 内存设计：非缓存 DMA 池与缓存 CPU 副本分开

当前 `eth_memory_configure()` 配置 Region 4，再按正式服务宏配置 Region 5 / 6；启动时先配置 MPU，再开启 DCache。Region 6 的 CPU 私有副本可以缓存，因为 Ethernet 发送还会复制到自己的内部非缓存 DMA Buffer。

`eth_memory_valid()` 检查实际 `g_eth_dma_memory` 地址、MPU 使能、Region 4 精确属性，并拒绝更高编号 Region 对 DMA 窗口的覆盖；过程中保存 / 恢复 RNR 与 PRIMASK。**`memory_valid = 1` 不代表它读回验证了 Region 5 / 6 的完整属性。**

DMA 描述符 stride 为 32 B，内部包缓冲 1536 B，专用窗口与静态对象均按需要对齐。该路径的 DMA 访问不经 DCache，所以收发每一帧没有额外对这些内部 Buffer 做 Clean / Invalidate；如果改成 DMA 直接访问可缓存 pbuf / JPEG，就已经改变契约，需要重新审计。

### 案例 A：把对照可重复地落在同一帧上

R1 将 `.network_jpeg` 从 `0xD07F0000–0xD07FEFFF` 改为 `0x24020000–0x2402EFFF`，容量仍为 61440 B，Region 6 窗口为 64 KiB。未移动 Camera FIFO、Ethernet DMA、TCP 环和 lwIP 内存，也没有通过扩容或双缓冲绕开问题。

```mermaid
flowchart TD
    A[Camera DMA 写非缓存 JPEG FIFO] --> B[Camera 所有者提供原始 Frame Lease]
    B --> C[NetworkTask 校验两段范围和身份]
    C --> D[每最多 8 B 复制到 AXI 私有 JPEG 后 DSB]
    D --> E[整帧 CRC32 和首尾标记检查]
    E --> F[FRAME_RETURN → RETURN_ACK → RETURN_ACK_CONSUMED]
    F --> G[发布唯一私有视图和 token]
    G --> H{互斥消费者}
    H --> I[HTTP 复制到 TCP 应用环]
    H --> J[UDP 分片复制到 PBUF_RAM]
    I --> K[lwIP / netif / MAC 复制到非缓存 DMA Buffer]
    J --> K
    K --> L[OWN 交接后 Ethernet DMA 读内部副本]
```

这里有两种归还：原始 Camera Lease 通过 Camera 合法所有者结束；网络消费者用匹配 token 归还私有 JPEG 视图。HTTP 数据复制到其发送环后可归还私有视图，TCP 环仍须遵循自己的发送 / ACK / 取消规则。UDP 在每包同步复制后也不能立刻复用整帧，未生成的后续分片仍需读取它；整帧完成或中止才归还私有视图。

当前 `eth_jpeg_copy()` 校验完整长度、容量和地址溢出，禁止目标与整个 FIFO 重叠；跨尾时要求第二段从 FIFO 首地址开始，且两段不重叠。先复制两段，确认已有 SOI / EOI，再对完整私有副本计算 CRC。它不生成 JPEG 标记，也不是完整 Marker Parser。

CRC 统一采用 CRC-32/ISO-HDLC：反射多项式 `0xEDB88320`，内部初值 `0xFFFFFFFF`，最终异或 `0xFFFFFFFF`。比较时必须固定 frame sequence、完整 JPEG 长度和字节范围，排除 HTTP 头、multipart 边界和 CRLF。PC `zlib.crc32(data)` 的默认 API 参数为 0，内部初末异或语义与该算法对应，不能因为表面参数不同就判算法不同。

### 案例 B：保留检测，仅保留经过试验的缓解策略

`EthJpeg_CopySpan()` 在提供 barrier 回调时每次只复制最多 8 B，然后调用 barrier；正式 `NetworkFrames_Barrier()` 执行 `__DSB()`。未提供回调的普通 CPU 内存路径仍可整段 memcpy。这个策略改变了 CPU 连续读取 SDRAM 的方式，**没有证明或修复一个已定位的硬件仲裁缺陷**。

错误路径保持 `Dcmi_CheckErrors()` 记录、`Dcmi_RecordError()` 锁存事件，再由 CameraCapture / 所有者推进停止。不能在 ISR 阻塞打印，不能清掉 FE 或把报错改成功来取得“无命中”。

```mermaid
flowchart LR
    A[DMA1 Stream0 IRQ] --> B[Dcmi_CheckErrors 读取标志]
    B --> C[分别保存 DMA 与 DCMI 错误]
    C --> D[Dcmi_RecordError 锁存事件并要求停止]
    D --> E[CameraCapture_Process 消费错误事件]
    E --> F[合法所有者收尾并保留失败]
    C -. 本身不能证明 .-> G[总线争用或 SDRAM 物理根因]
```

## 7. 验证结果

### 案例 A：软件四点对照与真实抓包分开报告

| 验证 | 同帧 / 长度 | 结果 | 范围限制 |
|---|---|---|---|
| R1 O0 场景 128 | sequence=1，5294 B，跨尾第二段 4 B | FIFO、AXI、TCP 环、模拟 PC 均为 `0582F333`，逐字节一致 | 无实板 DMA / 总线时序 |
| R1 O2 场景 128 | 同上 | 同上 | 不把模拟时长当实际 FPS |
| R1 正式构建 | CM7 JPEG / Raw、CM4、Network / N5 profile | 历史报告全部 0 Error / 0 Warning | 本轮不重建，也不扩充当时实板结论 |
| R1 ApplicationV3 | O0 / O2 共 172/172 | 包含 Lease、ReadyGate、HTTP RST、跨 FIFO 尾部 | 保留初始观察器 FAIL 和输入一致性 false |
| N5 R2/R3 H4 JPEG100 | 真实 100 帧，共 964025 B JPEG | PCAP 重组 Header CRC 与 JPEG CRC 100/100 一致，JPEG 检查通过 | 并非四采样点同时的硬件 CRC 对照，不覆盖历史所有失败 |

R1 同帧原始 JSON 见 [same-frame-crc.json][r1-crc]；H4 原始结果见 [H4_PCAP_Reassembly.json][h4-result]，原始 [H4_JPEG100_original.pcapng][h4-pcap] 未修改。

| 原始证据 | SHA-256 |
|---|---|
| N5 首帧失败 `first_frame_crc.json` | `e35c877d2de1c7422676b7610c0abbe7bb9b61de3d963ba4dfa016cf38bd2f7a` |
| R1 同帧 CRC JSON | `8a00dba5f66ddb2aacd452d4db4f7fdb35b870af630c7eee172602087309f71b` |
| R1 初始 CRC 观察器 FAIL JSON | `5a8680cd7dc2e681d2dc1710681792066e6588abef9418ae7c2258e038fd01b6` |
| H4 原始 PCAPNG，1104012 B | `cedb850db5d17e737db6b43b0b5908a26ff87448cd1adbc44282b4057dbdc05b` |

### 案例 B：读数有效，长稳闭环仍不足

| 观察 | 历史结果 | 本文采用的结论 |
|---|---|---|
| 空跑 60 s | 无命中，采集计数在增长 | 当次未触发，不是复制负载通过 |
| 50 ms copy-only、200 ms、拔线等对照 | 仍命中 FE 类型错误 | HTTP、DHCP 和外部网络流量不是必要条件 |
| 8 B + DSB 试验 | 用户反馈无命中 | 有缓解线索；精确时长、帧数和原始时序缺失 |
| 后续 55 帧 CRC 与约 9.33 FPS | 组合版本短测记录 | CRC / 性能样本，不能替代专门的 FE 长稳验收 |

## 8. 最终状态

| 项目 | 状态 | 判定范围 |
|---|---|---|
| E7 / N5 历史 CRC 首次损坏位置和物理根因 | NOT_PROVEN | 有真实失败，未定位首次差异的指令 / 总线阶段 |
| AXI 私有副本与完整长度 CRC 对照 | MITIGATED | R1 软件同帧与后续 H4 真机路径通过，不能表述成全部历史故障 FIXED |
| DCMI FE 的物理触发根因 | OPEN / NOT_PROVEN | 已缩小到可在采集与 CPU 复制并发中触发，未形成物理根因证明 |
| 8 B + DSB 缓解的长期效果 | MITIGATED | 保留策略和检测，缺专门长稳证据 |
| 四点同时实板 CRC 采样 | NOT_RUN | R1 为模拟；后续 PCAP 不是同时四点采样 |
| 当前正式 main 的本轮相机 / 网络联合硬件验证 | NOT_RUN | 历史独立测试 PASS 不自动覆盖正式 main |

## 9. 技术原理与经验总结

### Clean、Invalidate、DSB 解决不同的问题

| 机制 | 作用 | 使用前提 / 不能替代的内容 |
|---|---|---|
| Clean | 将 CPU 脏缓存行写回内存 | 让 DMA 读到 CPU 新数据；不能代替所有权交接或 DMA 完成 |
| Invalidate | 丢弃 CPU 缓存行，后续从内存重新读取 | DMA 写后供 CPU 读取；若相邻脏数据共用一行，随意失效可能丢掉 CPU 修改 |
| Clean + Invalidate | 写回再丢弃 | 仍要按传输方向、缓存行范围与所有权安排时机 |
| DSB | 等待此前显式内存访问按架构要求完成，再继续后续指令 | 不自动 Clean / Invalidate，也不等待一个外设 DMA 传输完成 |
| `volatile` | 约束编译器对对象访问的处理 | 不是 DCache 一致性协议，不是 DMA / 线程互斥 |
| MPU 非缓存窗口 | 避免 CPU 为该窗口保留 DCache 副本 | 仍须顺序屏障、正确地址、描述符和资源所有权 |

项目冻结的 [CMSIS core_cm7.h][cmsis] 包含 `SCB_CleanDCache_by_Addr()`、`SCB_InvalidateDCache_by_Addr()` 和 `SCB_CleanInvalidateDCache_by_Addr()`。Cortex-M7 行大小为 32 B，使用地址维护时应把缓冲区和有效维护范围按缓存行所有权设计，尤其避免一个 DMA 对象与无关 CPU 脏数据共行。具体 API 行为应读本项目头文件，不只依赖其他版本的在线示例。[CMSIS 缓存维护说明](https://arm-software.github.io/CMSIS_5/5.8.0/Core/html/group__Dcache__functions__m7.html) 可辅助理解。

### 为什么“副本在缓存区”并不自动意味着需要逐包 Clean

关键是最终哪一个地址交给 DMA。当前 JPEG 副本与 lwIP pbuf 由 CPU 读取，随后 `eth_mac_tx_submit()` 复制到非缓存内部缓冲，DMA 只读取后者。CPU 从自己的缓存读取私有副本是正常路径。对一个从未被 DMA 直接访问的 JPEG 盲目增加 Clean，既不能证明修复内容损坏，也可能掩盖错误的 Lease 或复制范围。

如果未来使用零拷贝，或将 Camera DMA 目标改到可缓存区，才需要重新定义缓存维护与资源退休契约；本轮历史整理没有批准这类设计变化。

### 一致性、完整性和实时性要分别证明

CRC 回答“这组字节是否一致”，不回答“为什么不一致”。SOI / EOI 存在不代表 JPEG 内部结构合法；JPEG 能解码也不代表与源帧逐字节相同。DMA 没有 FE 也不代表 Lease 不会提前复用，CRC 全对也不代表不会在更长并发负载下 FE。

复盘时最有价值的采样，是同一帧身份、同一长度、明确采样时刻的多点数据，以及不会被复位清掉的首故障信息。这里缺失的旧原流、总线时序和长期对照应继续登记，不能通过改写历史报告补齐。

## 10. 源码与证据索引

表中相对源码链接固定到本文审计的 main 文件树；历史链接固定完整 SHA。行号用于定位该冻结版本，后续修改后应以符号为准。

| 来源 | 冻结版本 / 定位 | 用途 |
|---|---|---|
| [eth_memory.c][memory] | `6f8e50176be90ff1fa4c77e08c021d42ce0731e5`；`eth_memory_configure()` L14，`eth_memory_valid()` L48 | Region 4 / 5 / 6 和有效性检查边界 |
| [main.c][main] | 同上；`MPU_ConfigSdram()` L78，`MPU_Config()` L288 | Region 2 与 MPU / DCache 启动顺序 |
| [camera_mjpeg_fifo.h][fifo-header] | 同上；基址 / 容量 L7 / L9 | Camera JPEG FIFO 所在范围与 512 KiB 容量 |
| [eth_mac.c][mac] | 同上；`EthMac_MemoryBarrier()` L623 | 实际 DMA 屏障回调，不存在另一个假设的 barrier 接口 |
| [eth_jpeg_copy.c][jpeg-copy] / [头文件][jpeg-header] | 同上；`EthJpeg_CopySpan()` L6，`eth_jpeg_copy()` L28 | 8 B、DSB 回调、范围 / 跨尾检查、CRC |
| [network_frames.c][frames] | 同上；`s_jpeg` L26–27，Barrier L50，AcquireView L138，ReleaseView L167，ReceiveOffer L231 | 私有缓存和原始 Camera 事务分离 |
| [正式 Scatter][scatter] | 同上；`.network_jpeg` / Ethernet 执行区 | 私有 JPEG、DMA 与其他区域的地址归属 |
| [core_cm7.h][cmsis] | 同上；Invalidate L2512、Clean L2542、CleanInvalidate L2572 | 冻结 CMSIS API 与 32 B 行维护 |
| [E7 CRC 复盘][e7-crc] | `67a4271dcb41e4c3d4075a23e786400ed0352cd5` | 32 / 18 帧、偏移与私有副本试验 |
| [E7 FE 复盘][e7-fe] | 同上 | copy-only、拔线、IRQ / Watch、分段对照 |
| [E7 V1 记录][e7-v1] | `a1fbe31a407042c1cea1b9c7d0abde733afd741f` | 独立 V1 测试环境，避免与 V0 混用 |
| [旧 bsp_dcmi.c][old-dcmi] | 同上；IRQ L1239，RecordError L1362，CheckErrors L1388 | 原始错误读取、映射、事件锁存；旧源编码为 GB18030 |
| [旧 camera_capture.c][old-capture] | 同上；`CameraCapture_Process()` L524 | BSP 事件向采集错误传播；不改原编码 |
| [N5 首帧失败][n5-fail] | `12e21347db5d6a6988a037f1a17fd82a9953328f` | 9187 B、两种不同 CRC 与解码错误 |
| [N5 原始抓包目录][n5-captures] | `38e1e478640c5b2de9f17cebd162ef7d44ee4b83` | 原始网络失败文件，不用新结果覆盖 |
| [R1 报告][r1-report] / [同帧 JSON][r1-crc] / [初始 FAIL][r1-initial] | `1b1035aa45394d108c8953968df671beea99c4a6`；实现为 `322f8b780f7b3717ca2c34b93b84f12341488818` | AXI、软件四点 CRC、构建 / MAP、初始失败 |
| [H4 重组 JSON][h4-result] / [原始 PCAPNG][h4-pcap] | `486186c683231e436025a59af68567c5fc0176f5` | 真实 100 帧 CRC 和 JPEG 原始证据 |

本轮未找到：E7 原 32 / 18 帧字节流与逐帧偏移原表、早期 FE 的同步总线时序、分段“无命中”试验的精确持续时长 / 帧数、同一帧四点同时实板采样。上述缺口不由后来版本的 PASS 补写。Ethernet E3.5 原件位置和短抓包截断限制在 [第一篇的证据索引](01_Ethernet_MAC_DMA收发机制与RBU.md#10-源码与证据索引)；HTTP / UDP 性能与 MDIO 则见 [第四篇](04_HTTP_UDP视频与NetworkService生命周期.md)。

[memory]: https://github.com/ruk93668-creator/h7_mac/blob/6f8e50176be90ff1fa4c77e08c021d42ce0731e5/Platform/Ethernet/eth_memory.c
[main]: https://github.com/ruk93668-creator/h7_mac/blob/6f8e50176be90ff1fa4c77e08c021d42ce0731e5/CM7/Core/Src/main.c
[mac]: https://github.com/ruk93668-creator/h7_mac/blob/6f8e50176be90ff1fa4c77e08c021d42ce0731e5/Platform/Ethernet/eth_mac.c
[jpeg-copy]: https://github.com/ruk93668-creator/h7_mac/blob/6f8e50176be90ff1fa4c77e08c021d42ce0731e5/CM7/Service/Ethernet/eth_jpeg_copy.c
[jpeg-header]: https://github.com/ruk93668-creator/h7_mac/blob/6f8e50176be90ff1fa4c77e08c021d42ce0731e5/CM7/Service/Ethernet/eth_jpeg_copy.h
[frames]: https://github.com/ruk93668-creator/h7_mac/blob/6f8e50176be90ff1fa4c77e08c021d42ce0731e5/CM7/ApplicationV3/Services/Network/network_frames.c
[fifo-header]: https://github.com/ruk93668-creator/h7_mac/blob/6f8e50176be90ff1fa4c77e08c021d42ce0731e5/CM7/Media/Inc/camera_mjpeg_fifo.h
[scatter]: https://github.com/ruk93668-creator/h7_mac/blob/6f8e50176be90ff1fa4c77e08c021d42ce0731e5/MDK-ARM/h7_mac_CM7_custom.sct
[cmsis]: https://github.com/ruk93668-creator/h7_mac/blob/6f8e50176be90ff1fa4c77e08c021d42ce0731e5/Drivers/CMSIS/Include/core_cm7.h
[e7-crc]: https://github.com/ruk93668-creator/h7_mac/blob/67a4271dcb41e4c3d4075a23e786400ed0352cd5/Docs/Ethernet/DebugReview/08_E7_JPEG_CRC与SDRAM_AXIRAM.md
[e7-fe]: https://github.com/ruk93668-creator/h7_mac/blob/67a4271dcb41e4c3d4075a23e786400ed0352cd5/Docs/Ethernet/DebugReview/09_E7_DMA_FIFO_Error完整排查.md
[e7-v1]: https://github.com/ruk93668-creator/h7_mac/blob/a1fbe31a407042c1cea1b9c7d0abde733afd741f/Docs/Ethernet/E7_V1_ADAPTATION.md
[old-dcmi]: https://github.com/ruk93668-creator/h7_mac/blob/a1fbe31a407042c1cea1b9c7d0abde733afd741f/CM7/BSP/bsp_dcmi.c
[old-capture]: https://github.com/ruk93668-creator/h7_mac/blob/a1fbe31a407042c1cea1b9c7d0abde733afd741f/CM7/Media/Src/camera_capture.c
[n5-fail]: https://github.com/ruk93668-creator/h7_mac/blob/12e21347db5d6a6988a037f1a17fd82a9953328f/Docs/Ethernet/Integration/Evidence/N5Hardware_2026-11-26/Original/start_retry_02/first_frame_crc.json
[n5-captures]: https://github.com/ruk93668-creator/h7_mac/tree/38e1e478640c5b2de9f17cebd162ef7d44ee4b83/Docs/Ethernet/Integration/Evidence/N5Hardware_2026-11-26/Captures
[r1-report]: https://github.com/ruk93668-creator/h7_mac/blob/1b1035aa45394d108c8953968df671beea99c4a6/Docs/Ethernet/Integration/N5_R1_AXI_JPEG.md
[r1-crc]: https://github.com/ruk93668-creator/h7_mac/blob/1b1035aa45394d108c8953968df671beea99c4a6/Docs/Ethernet/Integration/Evidence/N5R1/same-frame-crc.json
[r1-initial]: https://github.com/ruk93668-creator/h7_mac/blob/1b1035aa45394d108c8953968df671beea99c4a6/Docs/Ethernet/Integration/Evidence/N5R1/initial-crc-observer-failures.json
[h4-result]: https://github.com/ruk93668-creator/h7_mac/blob/486186c683231e436025a59af68567c5fc0176f5/Docs/Ethernet/Integration/Evidence/N5R2R3/Hardware/H4_20261129/H4_2_JPEG100_20261129_163644_350288/H4_PCAP_Reassembly.json
[h4-pcap]: https://github.com/ruk93668-creator/h7_mac/blob/486186c683231e436025a59af68567c5fc0176f5/Docs/Ethernet/Integration/Evidence/N5R2R3/Hardware/H4_20261129/H4_2_JPEG100_20261129_163644_350288/H4_JPEG100_original.pcapng
