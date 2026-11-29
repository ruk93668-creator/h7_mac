# U0-R1 RTP PCB 及资源退休

## 所有者

[NetworkService](../../../CM7/ApplicationV3/Services/Network/network_service.c) 的 NetworkTask 是唯一 lwIP Raw API 与 Ethernet 所有者。拟由 [eth_transport](../../../Platform/Ethernet/eth_transport.c) 持有独立 IPv4 RTP TX PCB，绑定本机 IPv4、netif 和自动选出的本地端口，固定远端 IPv4/端口，无 UDP RX 回调。端口 5005 的 [eth_udp](../../../Platform/Ethernet/eth_udp.c) 仍按原约定持有 Echo 全局 PCB。HTTP 使用 eth_http_init_source 所配置的 TCP 80。

| 运行模式 | HTTP MJPEG | RTP/JPEG | UDP Echo | TCP 5003 | TCP Client 5004 |
| --- | --- | --- | --- | --- | --- |
| HTTP | TCP 80 | OFF | OFF | OFF | OFF |
| RTP | OFF | 独立 TX PCB | OFF | OFF | OFF |
| Echo | OFF | OFF | UDP 5005 | ON | CONNECT 按需 |

NetworkService_Start 用显式三路分派。当前 if HTTP else Echo、DataPoll 的非 HTTP 分支以及 CONNECT 的非 HTTP 条件均要收敛成对应的明确模式，避免 RTP 被放进 Echo/TCP 处理。HTTP 和 RTP 都借用同一个 NetworkFrames 源，模式切换经过统一 STOP，旧模式须已退休。正式 lwIP [MEMP_NUM_UDP_PCB = 2](../../../Platform/Ethernet/lwipopts.h)，见 dhcp.c 的共享 PCB 引用计数。DHCP 占 1 个，HTTP 不另占，RTP 和 Echo 各占 1 个且互斥。DHCP fallback 切换时暂按仍占 1 槽预算。任何分配失败仅回滚本事务已取得的资源。

## START / RUNNING

1. NetworkService_Start 先检查配置和旧资源门禁，获得 netif 所有权后进入 WAIT_IP。Link、接口和非零有效地址就绪后，校验当前发送目标及掩码，准备独立 RTP PCB。若分配、bind 或会话身份生成失败，将已获得的资源交回统一 STOP。建议首版 RTP 等待 IP 上限 45 秒，包括现有 30 秒 fallback 窗口。
2. WAIT_ARP 在同一 netif 通过 etharp_find_addr 查找可用映射，缺失时用 etharp_request 触发 ARP。每轮非阻塞，最多在 0、1、2 秒各发一次请求，等待期限 3 秒。不发送虚拟视频包来排队触发 ARP。ARP Err、Link Down、到期或 STOP 均禁止 Acquire。ARP 缓存命中不证明 PC 应用在接收。
3. 校验实际地址、目标和 ARP 后进入 RUNNING。AppV3_NetworkAdvance 继续推进 RX、定时器和命令，每 Poll 和每 10 ms 窗口都最多两次 RTP 发送尝试，不累计额度。私有 Lease 从 Acquire 起最多 250 ms，超时丢弃余片。每片只对明确未提交的 ERR_MEM/TX Busy 作一次后续 Poll 重试，计入同一预算，序号、偏移、时标保留。其他失败、第二次失败或提交状态不明确均立即丢弃余片。记录已提交分片、完整提交帧与本地丢弃；本地 ERR_OK 不对应 DMA 完成或对端收到。开始新帧前重新检查 ARP，当 RUNNING 时发现邻居条目失效，停止取新帧并经有界退休/恢复重新解析。
4. 发送重用现有 UDP 的数据所有权方式。独立 TX helper 调用 pbuf_alloc(PBUF_TRANSPORT, len, PBUF_RAM)，把 RTP 头和本片 Scan 复制进它拥有的空间，再 udp_sendto_if 并 pbuf_free 本地引用。禁止 PBUF_REF 指向 JPEG 或栈。eth_netif LinkOutput 复制到驱动 TX 缓冲。若最后一次复制/提交成功，或取消剩余分片，NetworkTask 即可释放当前私有 Lease 并清除本地游标。UDP/DMA 保留的都是拥有自己存储的字节。
5. [NetworkFrames](../../../CM7/ApplicationV3/Services/Network/network_frames.c) 的原 Camera Frame Lease 由现有 FRAME_RETURN、RETURN_ACK、RETURN_ACK_CONSUMED 完成，私有副本在归还握手后才发布。释放私有 pinned token 与归还 Camera 原始 Frame 是两件事。关闭时可能还有已发出的 Camera 请求或迟到 Offer，由 NetworkFrames 既有状态机推进，RTP 不自行释放底层 Camera Buffer。将 AppV3_NetworkAdvance 的 NetworkFrames_Poll 接受条件由现有 HTTP 路径扩展为 HTTP 路径或 RTP 已 RUNNING，并继续在停止期间轮询归还。ARP 等待期间不置私有源 demand。

[etharp.c](../../../ThirdParty/lwip/src/core/ipv4/etharp.c) 的 unresolved 队列可持有 PBUF_RAM 引用。当前 ARP_QUEUEING=0 仍可以保留每个 pending 条目的最后一个包。与 PCB 生命周期分开处理这项资源。停止过程中停止视频提交，底层已经排队或交 DMA 的字节可能在清理完成前出线。终结 ACK 后才声明旧 epoch 的资源已退出。

## STOP / RESTART

| 推进点 | 关闭操作和完成条件 |
| --- | --- |
| NetworkService_BeginStop | 进入 draining，NetworkFrames_BeginStop 关闭新请求。HTTP 模式关 HTTP 用源。已经进入 STOP 的调用幂等 |
| eth_transport_begin_stop | 禁止 RTP 取帧及再生成片段，取消剩余片段，归还当前私有 pin，移除拥有的 RTP PCB 并标记已移除。Echo 和 TCP 继续各自的既有关闭逻辑 |
| eth_transport_finish_stop | 只有发送游标/私有 pin/RTP PCB 均已退出，且 eth_tcp_retired 判定完成时，才允许解绑 Transport。否则返回 ERR_INPROGRESS；不会等 ARP 或 DMA，以免和下一层形成互等 |
| NetworkService_Stop | 按既有顺序等待 Transport、HTTP 和 NetworkFrames_Retired。由 eth_network_stop 置 netif/Link Down，停止与清理 DHCP，再 etharp_cleanup_netif 回收旧 PBUF，停止 MAC 并证明 DMA 已退出，再 netif_remove。所有者仍未退出时不发布成功 |
| AppV3_NetworkAdvance | 关闭中只运行既有 drain/定时器路径，不恢复 Link/启动 PCB。STOP 截止沿用 130 秒预算。eth_network_stop 的 MAC/DMA 硬失败立即终结为 fault。达到期限或硬失败均须保留未退休所有权，禁止 START。显式 STOP 可重试尚未完成的步骤 |

Link Down、IP/掩码变化、地址有效性撤销立即废弃旧 epoch，停止视频并套用完整退休路径。旧 ARP、DMA 和 Frame 状态未退出时，即便地址恢复也不能创建新 PCB。拟扩展 NetworkService_AdvanceRecovery，在 RTP epoch 失效后沿用 500 ms 冷却和单次自动重建预算，重新校验地址和 ARP，并生成新会话身份。当前恢复完成使用 eth_tcp_listening，RTP 分支须改为 RTP_READY，并使用同一 45 秒 IP 和 3 秒 ARP 截止路径，避免现有 30 秒 TCP 判定提前终止 DHCP fallback。HTTP/Echo 保持现行恢复条件。缺乏有效地址或资源的恢复失败后保持故障可观测，等待显式操作。显式 STOP 取消排队恢复，显式 RESTART 携带自己的值快照，按先退休后启动执行。重复 START/RESTART 不得绕过忙状态和当前事务。旧 SSRC/epoch 的迟到包和释放结果不得改变新事务。

~~~mermaid
stateDiagram-v2
    [*] --> READY
    READY --> WAIT_IP: START accepted
    WAIT_IP --> WAIT_ARP: valid address and RTP PCB
    WAIT_ARP --> RUNNING: resolved peer
    WAIT_IP --> STOPPING: STOP, timeout or allocation failure
    WAIT_ARP --> STOPPING: STOP, timeout or invalid epoch
    RUNNING --> STOPPING: STOP, RESTART or invalid epoch
    STOPPING --> READY: transport, frames, ARP and DMA retired
    STOPPING --> STOP_FAULT: deadline and retirement incomplete
    STOP_FAULT --> STOPPING: explicit STOP retry
~~~

图中 PCB、ARP、DMA 退休分别建模。实板 MAC 停止时序、RNG、lwIP PBUF 峰值和与 DHCP 的联合时延留给后续 U1 软件和实板验收。
