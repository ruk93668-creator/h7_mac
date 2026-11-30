# U0-R1.1 离线复现

从仓库根目录运行以下命令。TShark 只读归档 H4 抓包。省略 --tshark 时不运行 H4 重组，JSON 对应项目显示 NOT_RUN。

~~~powershell
python -B Tests/Ethernet/RtpJpegAudit/R1_1/run_r11.py --tshark 'C:/Program Files/Wireshark/tshark.exe'
./Tests/Ethernet/RtpJpegAudit/R1/run_mailbox_abi_probe.ps1
~~~

R1.1 加固 R1 运行器，固定 26 项、570 次断言以及逐用例计数。R1 的冻结 test_results.json 继续作为原断言指纹。原 SHA256SUMS 对应提交 37f0e40cdcbe531518c2ecb03bed63f532904af7，当前新增及修改文件使用本目录 SHA256SUMS。R1.1 额外场景独立计数，H4 的 100 帧离线核对单独报告。

[设计与验证报告](../../../../Docs/Ethernet/UDP/U0_R1_1_Review.md) · [测试结果](test_results.json) · [SHA256SUMS](SHA256SUMS)
