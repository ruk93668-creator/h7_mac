# U0-R1 完整 JPEG 容量约束

## 生产数据边界

[network_frames.c](../../../CM7/ApplicationV3/Services/Network/network_frames.c) 的 NETWORK_JPEG_CAPACITY 为 61,440 字节。s_jpeg 保存拼合后的完整 JPEG。Camera FIFO 的两段长度先核对总长，再复制到该私有缓冲区。RTP 设计的输入是 Acquire 返回的完整 JPEG 长度及借用凭据。

离线入口 admit_jpeg 先核对完整长度，再复用 U0 Marker 审计器确定唯一 SOS 之后的 scan_start 和首个结束 Scan 的 Marker 偏移 scan_end。R1 支持 Type 0 单 Scan，严格校验 SOF、DQT、DHT、SOS，拒绝未知 Marker、DRI、RST、空 Scan、错误 FF00、缺少终端 EOI 或 EOI 后多余字节。APP/COM 可影响实际开销。任何中间偏移都不能落到声明的 JPEG 之外。离线测试向量验证 Marker 和长度范围，归档 H4 像素复核使用其原始数据。

| 数量 | 算法 |
| --- | --- |
| JPEG 完整长 | 4 ≤ jpeg_bytes ≤ 61440 |
| 相对区间 | 2 ≤ scan_start < scan_end ≤ jpeg_bytes − 2 |
| Scan 有效长 | scan_end − scan_start |
| Marker 开销 | scan_start + (jpeg_bytes − scan_end) |
| 实际 Scan 上限 | (61440 − scan_start) − (jpeg_bytes − scan_end) |

U1 移植时先校验长度再解引用。读取带 16 位长度的 Marker 前验证剩余至少 2 字节，后验证 2 ≤ segment_length ≤ jpeg_bytes − cursor，再前移游标。校验各端点后才做差，任何来自报文的 24 位 Fragment Offset 都不能在检查前与报文长度相加。重组时以 offset ≤ budget 且 payload_bytes ≤ budget − offset 为前置条件，结合 U0 既有缺片、重复、越界检查。接收端以其实际合成头和 EOI 计算完整输出预算。RFC 2435 转发 Scan 和必要参数，原 JPEG APP/COM 不随报文传输，因此不能从接收端重建的文件大小反推发送端的 Marker 开销。源帧准入仍要独立执行。 [RFC 2435](https://www.rfc-editor.org/rfc/rfc2435.html)

## H4 专用约束

归档的 100 帧都是 320×240 Type 0，Scan 从 623 开始，尾部 EOI 为 2 字节且紧随 Scan。这个布局允许 61440 − 623 − 2 = 60815 字节 Scan。持续使用 U0 的 1400 字节 UDP 数据报预算（包括 UDP 头），首片容纳 1240 字节 Scan，续片 1372 字节，最大帧仍为 45 片。

完整 JPEG 上限测试使用多种实际 Marker 开销，每种均接收 61,440 字节并拒绝 61,441 字节。H4 专用向量接收 60,815 字节 Scan，拒绝 60,816 字节。仅删除 JFIF 的离线合成头缩短 18 字节，可通过常规容量检查，但不能通过 H4 布局检查。U0 原有可单独接收 Scan 的包格式测试和冻结结果保留。今后实际发送调用必须先经过完整 JPEG 准入，U0 历史 Scan 常量不承担私有缓冲区保护。
