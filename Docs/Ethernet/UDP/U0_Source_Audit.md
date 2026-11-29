# U0 源码与 H4 JPEG 审计

**READY_FOR_REVIEW**。冻结输入为 **4cb476eef970f0b5a04eefd722adcf72255a94cc**，来自 codex/ethernet-n5-r2-r3-joint。硬件样本来自 H4 已保存的 TCP/MJPEG 抓包。协议模型与测试在 PC 离线运行。

## OV5640 到 H4

- [OV5640 初始化](../../../CM7/Device/Components/OV5640/ov5640.c#L231)设置 JPEG 模式与相关寄存器。[JPEG 格式分支](../../../CM7/Device/Components/OV5640/ov5640.c#L534)配置传感器格式及 MUX。YUV 输入格式寄存器不足以证明压缩后 JPEG 的采样、量化或 Huffman 表。
- [设备适配层](../../../CM7/Device/Src/ov5640_device.c#L123)把 CAMERA_PIXEL_FORMAT_JPEG 映射为 OV5640_JPEG，并按 [分辨率映射](../../../CM7/Device/Src/ov5640_device.c#L435)配置 QVGA 320×240。接口还允许 QQVGA、VGA。后两者及其他画质配置的 JPEG 码流为 NOT_PROVEN。
- [CameraFrame_t](../../../Common/Inc/camera_config.h#L30)带格式、宽高和可拆为两段的字节视图。[FIFO Marker 状态机](../../../CM7/Media/Src/camera_mjpeg_fifo.c#L730)识别段长度、SOF/SOS、FF00、RST 与 EOI，并以借用协议回收块。[FIFO 配置](../../../CM7/Media/Inc/camera_mjpeg_fifo.h#L7)为 64 个 8 KiB 块，帧队列和最大借用数量均为 7。它建立完整帧边界，RTP 侧仍需读取确切的 SOF/SOS、DQT 与 DHT。
- [H4 原始 PCAPNG](../Integration/Evidence/N5R2R3/Hardware/H4_20261129/H4_2_JPEG100_20261129_163644_350288/H4_JPEG100_original.pcapng)的 SHA-256 为 cedb850db5d17e737db6b43b0b5908a26ff87448cd1adbc44282b4057dbdc05b。TShark 重组单个 TCP 流中的 /stream.mjpg，逐部分匹配长度、序号和板端 CRC，再核对 H4 已归档的每帧 SHA-256。分析前后原件哈希一致。

## 100 帧实际格式

| 项 | 100 帧观察值 |
| --- | --- |
| Marker 顺序 | SOI、APP0、DQT×2、DHT×4、SOF0、SOS、EOI |
| SOF0 | 8 bit Baseline Sequential DCT，320×240 |
| SOF 分量 | ID 1＝Y，2×1，Q0。ID 2＝Cb，1×1，Q1。ID 3＝Cr，1×1，Q1 |
| SOS | 1→DC0/AC0，2→DC1/AC1，3→DC1/AC1。单个交织 Scan，Ss=0、Se=63、Ah/Al=0 |
| DQT | Q0、Q1 两张 8 bit 表，各 64 项，保留原 JPEG zigzag 顺序。100 帧的原表段逐字节相同 |
| DHT | 00、10、01、11 共四表。100 帧与 RFC 2435 Appendix B 对应字节完全一致 |
| DRI、RST | 0 帧出现 DRI，0 帧出现 RST。FF 00 熵编码转义共观察到 3,703 次 |
| Scan | 每帧从偏移 623 开始，结束于 EOI 的起点。Scan 为 8,053 至 11,465 B |
| 交叉核验 | 100 个帧 SHA-256 都与 H4 对应。离线 RTP 分片逆序重组后保留原 Scan 和量化表，100/100 的解码像素与原 JPEG 相同 |

DHT 比较覆盖每张表 **1 B 类/编号、16 B 码长计数及全部符号**。DC0、AC0、DC1、AC1 分别为 29、179、29、179 B，共 416 B/帧，100 帧合计 41,600 B。参考向量来自 [RFC Editor 正文](https://www.rfc-editor.org/rfc/rfc2435.txt)的 Appendix A/B。观察值和参考值保存完整十六进制字节，附每表长度、SHA-256 与差异偏移。测试在保持表长度与码长计数的前提下改变一个 Huffman 符号，比较会拒绝该帧。

两张 DQT 在本会话内固定。原 DQT Marker payload 串联 SHA-256 为 06ec1c3b3890444856c44d479f73b1b1072849af662d04a4d8b7ce203c7b89e4。对 1～99 穷举 Appendix A 的缩放、舍入及饱和，在数组直出和 JPEG zigzag 下均无全字节匹配。不同画质、重启、传感器批次或分辨率的表恒定性为 **NOT_PROVEN**。

**H4 的 100 帧均符合 Type 0，采样为 4:2:2。** Type 1 的亮度要求 2×2，本次没有该帧型。依据 [RFC 2435 §3.1、§4.1 与 Appendix B](https://www.rfc-editor.org/rfc/rfc2435.html)。[H4 完整 Marker 与字节证据](../../../Tests/Ethernet/RtpJpegAudit/h4_100_frames.json)逐帧记录偏移、宽高、表签名与 SHA-256。

## 现有网络架构

| 问题 | 冻结源码的行为 |
| --- | --- |
| UDP PCB | [eth_udp_start](../../../Platform/Ethernet/eth_udp.c#L46)在 Raw API 所有者上下文调用 udp_new_ip_type、udp_bind、udp_bind_netif、udp_recv。只有一个文件内 s_udp，要求非零端口和有效 RX 回调，允许广播。绑定失败时销毁 PCB。eth_udp_stop 在所有者上下文 udp_remove 并置空。 |
| 同步复制 | [eth_udp_send](../../../Platform/Ethernet/eth_udp.c#L87)检查接口、地址与长度，分配 PBUF_TRANSPORT/PBUF_RAM，通过 pbuf_take 同步复制调用者字节，再执行 udp_sendto_if 与 pbuf_free。函数返回后调用者的原缓存可复用，ARP 可能仍持有 pbuf 引用。 |
| MAC/DMA | [eth_netif](../../../Platform/Ethernet/eth_netif.c#L26)把 pbuf 链复制到 TX 工作区，[eth_dma](../../../Platform/Ethernet/eth_dma.c#L85)再复制到专用 DMA 缓冲。ERR_OK 表示本地发送路径接受，可能含 ARP 排队。实际 DMA 完成和 PC 实收分别取证。 |
| HTTP 不能直接发 UDP | [NetworkService_Start](../../../CM7/ApplicationV3/Services/Network/network_service.c#L127)的 HTTP 分支使用 eth_http_init_source 配置 TCP Listener。普通模式才配置 UDP 5005 回送和 TCP 5003。DHCP PCB 由 lwIP 单独管理。HTTP 模式下 s_udp 为空，已有 eth_udp_send 会返回 ERR_RTE。 |
| 端点退出 | [eth_transport_poll](../../../Platform/Ethernet/eth_transport.c#L35)在 link、接口或 IPv4 变化时移除 UDP 并停止旧 TCP。BeginStop 封住建连并同步移除 UDP，FinishStop 等 TCP 退休。[eth_network_stop](../../../Platform/Ethernet/eth_network.c#L336)清理 DHCP 与 ARP，确认 MAC Stop，再撤销 netif。 |
| JPEG 所有权 | [NetworkFrames](../../../CM7/ApplicationV3/Services/Network/network_frames.c#L102)把原 Camera 两段复制到 AXI 的单个 s_jpeg，以 FRAME_RETURN→RETURN_ACK→RETURN_ACK_CONSUMED 归还原租约，最后一步成功入队后发布副本。Acquire 以独立令牌固定副本，匹配令牌才能 Release。一个 pinned 状态只允许一个消费者，禁止带借用覆盖。 |
| HTTP 依赖 | [eth_mjpeg](../../../CM7/Service/Ethernet/eth_mjpeg.c#L50)区分提交与 TCP 累计 ACK，按提交、取消和退出路径返还副本。RTP 需要独立分片进度，复用互斥的帧源契约。 |
| NetworkTask | [AppV3_NetworkAdvance](../../../CM7/ApplicationV3/Services/Network/network_service.c#L450)串行处理网络、协议、帧消息和 STOP。NO_SYS=1 的 Raw API 有所有者断言。相关 UDP 调用与 PCB 退出都留在该上下文。 |

第一版采用**独立 RTP TX PCB**。固定单播对端、只发送的 RTP 不需要业务 echo 的接收回调或广播权限。与 DHCP 同时工作占用配置的两个 UDP PCB。HTTP 与 RTP 互斥，既有 UDP echo 也不与 RTP 同开。PCB 池满时 START 应清理并传播错误。统一停服先关闭新帧和本地发包，取消片和返还副本，移除 PCB 后继续验证 Camera 原借用、ARP/netif 与 MAC 的真实退出。

## 时间来源及 U0 门槛

[CameraFrame_t](../../../Common/Inc/camera_config.h#L30)没有采集时间。[CameraFrame_Acquire](../../../CM7/ApplicationV3/Services/Camera/camera_service.c#L187)借到帧后，在 CameraTask 内用 Platform_TimeGetMs 填 FRAME_OFFER.timestamp_ms。它是帧被选中、准备分发的时间。Network 可把值保存为私有元数据，U1 无需改 CameraFrame_t、消息 ABI 或 Camera/FIFO。该时间包含采集队列和调度延迟，精确采样时刻为 NOT_PROVEN。

| 门槛 | 结论 |
| --- | --- |
| A Type 0 | H4 QVGA 100/100。其余配置 NOT_PROVEN。 |
| B DHT | 四张表 416 B/帧完全匹配。 |
| C DQT | H4 会话内静态。跨配置恒定性 NOT_PROVEN。按实际表逐帧发送。 |
| D Restart | H4 未出现 DRI 或 RST。 |
| E 100 帧契约 | 同尺寸、同 Marker 结构、同 SOF/SOS 及同 DQT/DHT。 |
| F Marker 解析器 | U1 需有界网络侧只读解析；U0 提供离线参考及测试。 |
| G UDP TX PCB | 独立配置，HTTP/RTP 互斥。 |
| H STOP | 封住发包、取消待发片并归还副本、同步移除 PCB、检查 Camera 握手和 MAC/netif 退出。目标机验证待 U1。 |
| I Timestamp 元数据 | 先复用 OFFER 时间。准确曝光或 DCMI 时标、跨媒体同步另审采集元数据。 |
| J Camera/FIFO | 网络侧可完成解析、分片与会话管理，当前接口保持。真实 RTP 硬件行为 NOT_PROVEN。 |

完整的模式、错误、资源预算和 U1 验证门槛见 [协议设计](U0_RTP_JPEG_Protocol_Design.md)。
