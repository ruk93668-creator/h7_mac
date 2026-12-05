# U0-R1 离线整改验证

R1 覆盖完整帧容量、按值命令以及 RTP 生命周期。Python 测试模型只对字节和所有权进行离线检查。

- jpeg_capacity.py 复用 U0 Marker 解析器并检查生产私有缓冲容量。
- control_contract.py 验证固定值载荷、地址校验、互斥矩阵与会话种子。
- lifecycle_model.py 建模 DHCP、独立 RTP TX 与 Echo 模拟槽，观察私有 pin、Camera 归还、ARP 和 DMA 的分别退休。
- test_r1.py 包含新增测试与计数断言。每次调用 check 或 rejects 才计一次断言。
- run_r1.py 运行冻结 U0 和 R1，输出 JSON。test_results.json 保存本轮结果。
- mailbox_abi_probe.c 和 run_mailbox_abi_probe.ps1 对照真实 AppV3 头文件进行 Cortex-M7 ABI 编译检查。mailbox_abi_results.json 保存本轮结果。
- SHA256SUMS 覆盖全部 R1 文件，清单自身由 Git 或外部哈希校验。

在仓库根目录运行。H4 重跑输出路径须全新。该命令使用冻结 U0 工具，读取原始 PCAPNG，不写回历史证据。

~~~powershell
python -B Tests/Ethernet/RtpJpegAudit/R1/run_r1.py
./Tests/Ethernet/RtpJpegAudit/R1/run_mailbox_abi_probe.ps1
python -B Tests/Ethernet/RtpJpegAudit/audit_h4.py --tshark "C:/Program Files/Wireshark/tshark.exe" --check-pixels --output "$env:TEMP/h4_r1_recheck.json"
Get-FileHash "$env:TEMP/h4_r1_recheck.json",Tests/Ethernet/RtpJpegAudit/h4_100_frames.json -Algorithm SHA256
~~~

[整改报告及门禁](../../../../Docs/Ethernet/UDP/U0_R1_Implementation_Report.md)
