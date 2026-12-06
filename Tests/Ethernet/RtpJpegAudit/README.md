# U0 JPEG / RTP 离线取证

本目录在 PC 读取归档，不创建套接字，不访问板卡。Python 3.11 用于脚本和测试。H4 抓包重组使用 TShark 4.6.9，额外的解码像素复核使用 Pillow。合规判断来自独立的 Marker 与全字节表比较。

| 文件 | 用途 |
| --- | --- |
| jpeg_markers.py | SOI 至 EOI、SOF、DQT、DHT、SOS、DRI、RST 和 FF00 审计 |
| rfc_reference.py / rfc2435_tables.json | 提取 RFC Appendix A/B 的数值及原文 SHA-256，保存四张完整 DHT 表 |
| audit_h4.py / h4_100_frames.json | H4 原始 TCP/MJPEG、逐帧 SHA-256、Marker 证据、Type 及重组复核 |
| rtp_model.py | Type 0/1、Q=255 离线包格式和重组参考，首版设计限 Type 0 |
| test_protocol.py / test_results.json | 完整 Huffman 比对、协议边界测试及重现记录 |
| SHA256SUMS | 本轮报告、工具、参考和结果的 SHA-256。清单自身另行计算 |

从仓库根目录执行。

~~~powershell
python -B -m unittest discover -s Tests/Ethernet/RtpJpegAudit -v
python -B Tests/Ethernet/RtpJpegAudit/audit_h4.py --tshark "C:/Program Files/Wireshark/tshark.exe" --check-pixels --output "$env:TEMP/h4_100_frames_recheck.json"
python -B Tests/Ethernet/RtpJpegAudit/rfc_reference.py "$env:TEMP/rfc2435.txt" "$env:TEMP/rfc2435_tables_recheck.json"
~~~

输出路径使用独占创建。省略 --check-pixels 时仍执行格式、字节、封包与重组审计，像素字段为空。已提交 JSON 使用 --check-pixels 生成。脚本不导出 JPEG 原图。 [RFC Editor 参考原文](https://www.rfc-editor.org/rfc/rfc2435.txt)在 SHA-256 确认后剔除打印分页页眉页脚，再提取数值向量。DHT 测试刻意更改单一符号并保留原码长与表长。H4 历史哈希作为独立输入对照。
