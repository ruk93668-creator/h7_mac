# U1-C UDP Video V1 协议

STM32H747 通过一个同网段 IPv4 单播目标发送 OV5640 的完整 JPEG。发送端保留 JPEG 原文件字节，接收端按偏移重组成同一文件。接收端可输出 JPEG 或显示。传输为单向，丢包不请求应用层重传。

## 数据报

UDP Length 最大 1,400 B，包含 8 B UDP 头。UDP 应用数据最多 1,392 B，由 28 B 视频头和最多 1,364 B JPEG 组成。IPv4 无选项时最大 1,420 B，在 Ethernet MTU 1,500 B 内。所有多字节字段采用网络字节序。

| 字段 | 偏移 | 长度 | 含义 |
| --- | ---: | ---: | --- |
| Magic | 0 | 2 | 0x4837，ASCII H7 |
| Version | 2 | 1 | 1 |
| Flags | 3 | 1 | bit 0 FIRST，bit 1 LAST，其余为零 |
| Frame ID | 4 | 4 | 每借用一帧递增一次，按 uint32 回绕 |
| Frame Offset | 8 | 4 | JPEG 内字节偏移，从 0 开始，按 1364 递增 |
| Frame Length | 12 | 4 | 完整 JPEG 长度 1–61440 B |
| Payload Length | 16 | 2 | 本片 JPEG 有效字节数 |
| Reserved | 18 | 2 | 0 |
| Timestamp MS | 20 | 4 | Camera FRAME_OFFER.timestamp_ms 原样传递 |
| Frame CRC32 | 24 | 4 | NetworkFrameView 中完整 JPEG 的 CRC-32/ISO-HDLC |

FIRST 当且仅当 Offset=0，LAST 当且仅当 Offset 加 Payload Length 等于 Frame Length。非末片恰为 1,364 B。末片为剩余长度，单片时两位都设置。所有片的 Frame ID、Frame Length、Timestamp MS 和 Frame CRC32 相同，1–61,440 B 帧最多 46 片，最大帧最后一片为 60 B。CRC32 对完整缓冲区计算，向量 123456789 的结果为 0xCBF43926。时间戳单位为毫秒，源数值与 Frame ID 各自回绕，接收端不使用时间戳分组或推导丢包。

## PC 重组

只接纳一个发送者的 IPv4 与 UDP 源端口。逐包验证 magic、版本、保留字段、精确长度、偏移、Flags 和片长。允许乱序，以 Frame ID 分组。收到等字节重复片时保持原记录，冲突片或同帧元信息矛盾时丢弃整帧。最多保留两帧未完成状态，每帧不超过 61,440 B，第三帧淘汰最早未完成帧。默认 500 ms 从收到首片起计时，过期丢弃。完成后比较 CRC，校验成功才输出字节。短期保留退休 ID，避免重复或冲突片重新创建旧帧。发送者长时间静默后才允许新的源端口接入。

## 发送与所有权

UDP_VIDEO 使用原 16 B 配置、32 B Mailbox 命令，地址模式决定本机 IP。类型化 START 接纳只证明服务已建立，数据就绪由 QUERY 的 UDP Video Ready 位提供。Echo、HTTP、UDP_VIDEO 互斥。仅 UDP Video 创建单个 TX-only PCB，固定对端 IPv4 与端口，本地端口由 lwIP 选择。DHCP 和视频合计可占两个 UDP PCB。对端须有效单播，同有效子网，拒绝本机、网络地址和广播。仅支持保有普通主机地址的连续掩码。

Link/IPv4 就绪且通过地址约束与 ARP 后，NetworkService 才恢复 NetworkFrames 及发送服务。vendored lwIP 2.2.1 使用 etharp_find_addr 观察可发送映射，再用 etharp_query 的 NULL pbuf 路径引导 ARP。pending 条目的重试由 lwIP 1 秒定时器推进。公开接口无法读取 pending，应用引导间隔至少 6 秒，同一 netif/地址条件内重复轮询不引导。现有 DHCP pending 最多与一次应用引导重叠。ARP 未就绪时从不提交视频 pbuf。地址改变时撤销旧帧并重新协调 ARP，失效路由不允许发送。Link Down 暂停并归还，合法地址恢复后从下一帧继续。目标不合法时报告故障并进入现有 STOP。

唯一 JPEG 副本为 61,440 B，NetworkFrames 保持原 Camera 借用与私有 Token 契约。服务只保留一个帧视图和一个 1,392 B 静态发送暂存区，每次只申请一个 PBUF_RAM，复制数据后调用 lwIP 再释放自身 pbuf 引用。视频不借用调用者栈上的回调描述，不保留 Camera 地址或指向 JPEG 的 lwIP 引用。Link 失效、停止或失败时中止剩余分片，并按完整 token 归还。

每轮最多两次发送尝试，同一 10 ms 发送窗口至多两次，不累计预算。发送位于 RX、TX 回收、协议定时器和 STOP / Mailbox 推进之后。单帧从 Acquire 起最多 250 ms。明确未提交的 ERR_MEM 或 TX Busy 允许一次后续轮询重试，沿用 Frame ID 和 Offset。偏移只在 lwIP 接受后前移。其他错误或超时丢剩余分片并归还。lwIP ERR_OK 记录本机接受数量，不能推导对端收到的帧数。

STOP 先关闭帧准入，取消剩余片，确认私有 token 归还后退休 UDP PCB，再等待 NetworkFrames 和现有 netif、ARP 与 MAC/DMA 退休。RESTART 及自动恢复保持既有配置快照与退休屏障。超时或不确定的资源不视为已退休。

## 验证和限制

协议测试应读取真实生产 C 封包与模拟 MAC 出口，执行尺寸、字节序、边界分片、CRC、时间戳和 Frame ID 回绕。PC 工具应测试乱序、缺片、重复和冲突、超时、越界、CRC、独立帧及两个在途槽。主机测试还须覆盖 DHCP 两个 PCB、ARP、背压、STOP / RESTART、恢复、时长及既有 HTTP/Echo 路径。

无传输确认。丢失任一片可能丢弃整帧，启用前要配置接收器的 IPv4 与端口。实际吞吐和实时显示取决于板端采集、链路和 PC，留给实板验收。
