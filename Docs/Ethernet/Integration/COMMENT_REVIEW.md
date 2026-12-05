# M0 中文注释与契约审核

审计日期：2026-12-05。冻结 main：`851c1115fe097f7fd2e0bdcaa5f7b3f8c03feb71`；生产候选：`78278968afafe881f8bda2584c490206ef9a191a`。所有源码行号均指候选 Git blob，不指 M0 Worktree 当前 main 文件。

本轮只写审计文档，没有格式化、改名、删除生产代码或执行构建/实板测试。结论是整改清单，不能替代用户代码审核。

## 审核准则

使用 main Storage、Camera、Mailbox 的中文短说明，保留所有权、时间基准、DMA/Cache/屏障和异步终结的必要信息。不要求 Doxygen、不增加同义英文、不按注释数量评分。当前生产注释大多为短中文，未发现可据此认定为普遍“冗长 AI 注释”的证据。以下是具体过期、误导或范围不清的条目。

| ID | 等级 / 结论 | 候选位置 | 问题与实际影响 | 计划整改（未实施） | 合并影响 |
|---|---|---|---|---|---|
| C01 | P2 / NEEDS_FIX | `CM7/Service/Ethernet/eth_udp_video.c:1`；`Platform/Ethernet/eth_memory.c:39` | 生产职责说明引用 `U1_C_UDP_Video_Protocol_Design.md` 开发任务和“E7 AXI 对照版”历史验收编号。即使描述来源属实，也不能代替稳定协议及内存契约。 | 分别改为完整 JPEG 自定义 UDP 分片职责、CPU 私有 AXI Normal/缓存属性及源租约限制；历史来源保留在 Docs。不得误称 RFC RTP/JPEG。 | 用户注释审核前关闭。 |
| C02 | P2 / NEEDS_FIX | `Platform/Ethernet/eth_memory.c:13–42` | 函数说明只称“专用非缓存 MPU 区域”，实际在 `ETH_NETWORK_SERVICE` 下同时配置缓存的 Region5/6。 | 准确区分 Region4 DMA 非缓存与 Region5/6 CPU 缓存；不改变 MPU 属性。 | 内存集成审查前关闭说明歧义。 |
| C03 | P2 / NEEDS_FIX | `CM7/Core/Src/main.c:325` | 新增英文 `Dedicated Ethernet DMA window...` 与本轮明确中文注释要求不一致，且只提 DMA，调用同时可能配置 CPU 窗口。 | 改简短中文，说明具体条件与配置时序；不改既有 ST 版权与模板注释。 | 用户注释审核前关闭。 |
| C04 | P2 / NEEDS_FIX | `network_service.h:44`；`network_service.c:77` | 恢复统计与恢复等待标志仍说明 Link/IP/Listener；`NetworkService_AdvanceRecovery()` 的 UDP 模式实际以 `video_frames_active` 为门禁，不创建 Listener。 | 说明“当前模式端点就绪”，区分 HTTP/Echo Listener 与 UDP 地址/ARP/帧准入。`recovery_successes` 不代表 PC 收到视频。 | 生命周期审核前关闭。 |
| C05 | P2 / NEEDS_FIX | `CM7/Service/Ethernet/eth_jpeg_copy.h:21` | “SOI/EOI 和 CRC 均已生成”误导为会生成或修复 JPEG 标记；实现 56–58 只验证已有 SOI/EOI，59–65 计算 CRC。 | 说明“复制完整数据、验证首尾标记并计算 CRC”；明确不是完整 JPEG Marker Parser。 | 公共 API 注释审核前关闭。 |

Transport callback/context 存续周期、MJPEG 累计计数域的补充项见 `CODE_STYLE_REVIEW.md` 的 S04。它们是实际契约说明缺口，不是为每个自明统计字段补同义文字。`network_service.c:26` 作用于 HTTP 的 50ms 帧周期；不将这条 TCP ACK 说明推广为 UDP 帧率限制。

## 逐文件结果

54 个变更生产 C/H 全量扫描并按模块检查关键契约；第三方 lwIP 和历史测试证据排除。未发现具体缺陷的文件不因“没有文件头注释”单独判错，最小编译器适配头也不强行添加无意义说明。

| 文件 | 结果 / 源码位置 |
|---|---|
| `CM7/ApplicationV3/Core/app_messages.c` | 本轮未发现新增注释缺陷；保留现有关键契约 |
| `CM7/ApplicationV3/Core/app_messages.h` | 本轮未发现新增注释缺陷；保留现有关键契约 |
| `CM7/ApplicationV3/Core/app_services.c` | 本轮未发现新增注释缺陷；保留现有关键契约 |
| `CM7/ApplicationV3/Runtime/queue_pool.c` | 本轮未发现新增注释缺陷；保留现有关键契约 |
| `CM7/ApplicationV3/Runtime/service_mailbox.c` | 本轮未发现新增注释缺陷；保留现有关键契约 |
| `CM7/ApplicationV3/Runtime/service_mailbox.h` | 本轮未发现新增注释缺陷；保留现有关键契约 |
| `CM7/ApplicationV3/Services/Camera/camera_service.c` | 本轮未发现新增注释缺陷；保留现有关键契约 |
| `CM7/ApplicationV3/Services/Network/network_frames.c` | 本轮未发现新增注释缺陷；保留现有关键契约 |
| `CM7/ApplicationV3/Services/Network/network_frames.h` | 本轮未发现新增注释缺陷；保留现有关键契约 |
| `CM7/ApplicationV3/Services/Network/network_service.c` | C04：77 |
| `CM7/ApplicationV3/Services/Network/network_service.h` | C04：44 |
| `CM7/ApplicationV3/Tasks/service_tasks.c` | 本轮未发现新增注释缺陷；保留现有关键契约 |
| `CM7/ApplicationV3/Tasks/supervisor.h` | 本轮未发现新增注释缺陷；保留现有关键契约 |
| `CM7/Core/Src/main.c` | C03：325 |
| `CM7/Service/Ethernet/eth_http.c` | 本轮未发现新增注释缺陷；保留现有关键契约 |
| `CM7/Service/Ethernet/eth_http.h` | 本轮未发现新增注释缺陷；保留现有关键契约 |
| `CM7/Service/Ethernet/eth_jpeg_copy.c` | 本轮未发现新增注释缺陷；保留现有关键契约 |
| `CM7/Service/Ethernet/eth_jpeg_copy.h` | C05：21 |
| `CM7/Service/Ethernet/eth_mjpeg.c` | 本轮未发现新增注释缺陷；保留现有关键契约 |
| `CM7/Service/Ethernet/eth_mjpeg.h` | S04：62–90 |
| `CM7/Service/Ethernet/eth_udp_video.c` | C01：1 |
| `CM7/Service/Ethernet/eth_udp_video.h` | 本轮未发现新增注释缺陷；保留现有关键契约 |
| `Common/Inc/runtime_event.h` | 本轮未发现新增注释缺陷；保留现有关键契约 |
| `Platform/Ethernet/arch/bpstruct.h` | 本轮未发现新增注释缺陷；保留现有关键契约 |
| `Platform/Ethernet/arch/cc.h` | 本轮未发现新增注释缺陷；保留现有关键契约 |
| `Platform/Ethernet/arch/epstruct.h` | 本轮未发现新增注释缺陷；保留现有关键契约 |
| `Platform/Ethernet/eth_board.h` | 本轮未发现新增注释缺陷；保留现有关键契约 |
| `Platform/Ethernet/eth_board_stm32h747.c` | 本轮未发现新增注释缺陷；保留现有关键契约 |
| `Platform/Ethernet/eth_dma.c` | 本轮未发现新增注释缺陷；保留现有关键契约 |
| `Platform/Ethernet/eth_dma.h` | 本轮未发现新增注释缺陷；保留现有关键契约 |
| `Platform/Ethernet/eth_execution.c` | 本轮未发现新增注释缺陷；保留现有关键契约 |
| `Platform/Ethernet/eth_execution.h` | 本轮未发现新增注释缺陷；保留现有关键契约 |
| `Platform/Ethernet/eth_lwip_assert.c` | 本轮未发现新增注释缺陷；保留现有关键契约 |
| `Platform/Ethernet/eth_lwip_time.c` | 本轮未发现新增注释缺陷；保留现有关键契约 |
| `Platform/Ethernet/eth_mac.c` | 本轮未发现新增注释缺陷；保留现有关键契约 |
| `Platform/Ethernet/eth_mac.h` | 本轮未发现新增注释缺陷；保留现有关键契约 |
| `Platform/Ethernet/eth_memory.c` | C01：39；C02：13 |
| `Platform/Ethernet/eth_memory.h` | 本轮未发现新增注释缺陷；保留现有关键契约 |
| `Platform/Ethernet/eth_netif.c` | 本轮未发现新增注释缺陷；保留现有关键契约 |
| `Platform/Ethernet/eth_netif.h` | 本轮未发现新增注释缺陷；保留现有关键契约 |
| `Platform/Ethernet/eth_network.c` | 本轮未发现新增注释缺陷；保留现有关键契约 |
| `Platform/Ethernet/eth_network.h` | 本轮未发现新增注释缺陷；保留现有关键契约 |
| `Platform/Ethernet/eth_phy.c` | 本轮未发现新增注释缺陷；保留现有关键契约 |
| `Platform/Ethernet/eth_phy.h` | 本轮未发现新增注释缺陷；保留现有关键契约 |
| `Platform/Ethernet/eth_tcp.c` | 本轮未发现新增注释缺陷；保留现有关键契约 |
| `Platform/Ethernet/eth_tcp.h` | 本轮未发现新增注释缺陷；保留现有关键契约 |
| `Platform/Ethernet/eth_transport.c` | 本轮未发现新增注释缺陷；保留现有关键契约 |
| `Platform/Ethernet/eth_transport.h` | S04：8–16、27 |
| `Platform/Ethernet/eth_types.h` | 本轮未发现新增注释缺陷；保留现有关键契约 |
| `Platform/Ethernet/eth_udp.c` | 本轮未发现新增注释缺陷；保留现有关键契约 |
| `Platform/Ethernet/eth_udp.h` | 本轮未发现新增注释缺陷；保留现有关键契约 |
| `Platform/Ethernet/eth_udp_tx.c` | 本轮未发现新增注释缺陷；保留现有关键契约 |
| `Platform/Ethernet/eth_udp_tx.h` | 本轮未发现新增注释缺陷；保留现有关键契约 |
| `Platform/Ethernet/lwipopts.h` | 本轮未发现新增注释缺陷；保留现有关键契约 |

## 必须保留的说明

- `network_frames.h:27–30、33–57`：唯一私有视图、令牌、Camera OFFER 时间、暂停/停止及归还条件。
- `network_frames.c:46–49` 与 `eth_jpeg_copy.h:23–24`：8 字节分段读取、DSB 和源租约不转移。
- `eth_tcp.h:98–106` 与 `eth_tcp.c:117`：应用环同步复制、lwIP 复制、对端 ACK、TIME_WAIT 退休不同阶段。
- `eth_udp_video.h:41–50、71` 和 `eth_udp_tx.h:25–29`：lwIP 接纳不等于 PC 接收，失败与归还重试有独立计数。
- `eth_network.h:90–101`：Drain 不重启 MAC、STOP 后全局定时器仍由唯一拥有者推进。
- `eth_mac.c:31、490、539`：首次故障现场保留、双重有界等待、ISR 只锁存；不得为消除记录而改阈值或清理首错。

## 本轮边界

本轮没有改动注释或代码，**C token / 预处理指令序列及实际 Flash 装载段等价验证：NOT_RUN**。以上为待整改项，不是已整改或豁免；不删除历史失败证据，不对第三方和无关 main 做格式化。
