# H3 手动实板操作入口

软件已完成检查，以下硬件步骤尚未执行。用户操作板卡，Codex只核验软件和原始证据。本轮仅H3，不进行已取消的H2 Closure、H4、H5或独立MPU实板专项。

## 1. 工程和固件

打开：

`D:/32/STM32H7/h7_mac_wk/output/h3_v3_acceptance_build_20261205_02/source/MDK-ARM/h7_mac_h3_v3.uvprojx`

选择 `H3_V3_Acceptance_CM7`。手动下载已经核对的：

`D:/32/STM32H7/h7_mac_wk/output/h3_v3_acceptance_build_20261205_02/artifacts/h7_h3_v3_cm7.axf`

AXF SHA256：`5b99ee7b1a850721ec236978236117f615cc9a8e7370e4d1cb36abb11458319c`。

原因：该镜像具有真正登记的第五个V3 Test Service，保留原ControlTask和Supervisor。旧 `g_udp_acceptance_*` 固件不满足本轮架构，不能混用。不要自行重建后继续沿用本哈希。工程不自动执行旧CM4下载脚本；本轮CM4源码没有改变。

保存下载器原始输出，只有最终 `Verify OK` 才继续。失败先保存现场并停止，不清故障或覆盖失败记录。

## 2. 运行前准备

板端固定 `192.168.50.2/24`，PC对应网卡 `192.168.50.10/24`，UDP目的端口5600，Profile1。核对当前IP和网卡，工具不会替你配置网卡。Wireshark选择实际直连板卡的网卡，开始抓包，保留完整原始PCAPNG。

运行新镜像，先确认 `g_h3_status.heartbeat` 递增、`g_h3_status.first_fault=0`。默认 `g_h3_command.operation=0/revision=0`，不会自动启动视频。

原因：先确认当前符号和真实BOOT，不通过清pending或伪造Control身份越过启动门禁。视频期间保持CPU运行，不打断点、不暂停、不复位。

准备外部手机/相机，同屏拍摄PC参考码和真正收到的视频两处物理画面。OV5640只拍参考码，避免反馈。保留外部原始录像和实际设备/曝光/读出依据；不能用软件画布录像当物理延迟证据。

## 3. 先启动PC接收，再发布START

在PowerShell中设置：

```powershell
$h3Source = 'D:\32\STM32H7\h7_mac_wk\output\ethernet_main_integration_m1_20261205'
$h3Run = 'D:\32\STM32H7\h7_mac_wk\output\Ethernet\hardware\H3_V3_20261205_01'
$h3Receipt = 'D:\32\STM32H7\h7_mac_wk\output\Ethernet\hardware\H3_V3_20261205_01_STOP_OBSERVATION.json'
Set-Location -LiteralPath $h3Source
python -B Tests/Ethernet/MainH3/Host/h3_live.py `
  --run-id H3_20261205_01 `
  --software-sha fffa7a0326555ea861d493dee2826f161342559c `
  --firmware-sha256 5b99ee7b1a850721ec236978236117f615cc9a8e7370e4d1cb36abb11458319c `
  --output $h3Run --stop-evidence $h3Receipt
```

两个输出路径必须全新，不能覆盖旧运行；接收器自行创建RUN目录。出现 `RECEIVER_ARMED` 后才继续。默认固定首300帧，判据仍为至少100帧且全窗口平均≥25FPS，不挑最快子窗。

START前先停止CPU运行（不复位、不退出Debug），再在Keil Command执行只读快照。Keil INCLUDE要求程序停止；原说明遗漏该条件，首次error56已保留，尚不能断言其唯一原因。文件已核对存在，使用短路径、正斜杠和无引号形式：

```text
INCLUDE D:/32/STM32H7/h7_mac_wk/output/H3_INIT_01.ini
```

把真实输出保存为INIT原始文本，随后按F5恢复运行。该文件只有printf，不会初始化或改写板卡。短路径副本与冻结INIT文件字节完全相同。

随后在Keil Command按顺序发布：

```text
g_h3_command.operation = 1
g_h3_command.revision = 1
```

原因：最后写revision，Control才能按值冻结完整命令。它先经过真实测试Mailbox/Event，再由真实Control调用正式Supervisor启动Camera/Network。不要手动修改正式NetworkService状态或pending。

START完成的辅助读数为 `g_h3_status.completed_revision=1`、`command_result=0`、`first_fault=0`、`phase=7`。还须查看 `g_h3_status.supervisor.network_config.ready=1` 和真实活动位Camera+Network，不能只凭phase判断硬件成功。

保持CPU运行，逐条执行以下普通printf，不使用INCLUDE，也不在视频窗口暂停CPU：

```text
printf("H3RAW network_terminal_sequence_start=%u\n",g_h3_status.supervisor.network.sequence)
printf("H3RAW network_terminal_command_id_start=%u\n",g_h3_status.supervisor.network.command_id)
printf("H3RAW network_terminal_hardware_state_start=%u\n",g_h3_status.supervisor.network.hardware.state)
printf("H3RAW network_terminal_real_hardware_start=%u\n",g_h3_status.supervisor.network.real_hardware)
printf("H3RAW camera_terminal_sequence_start=%u\n",g_h3_status.supervisor.camera.sequence)
printf("H3RAW camera_terminal_command_id_start=%u\n",g_h3_status.supervisor.camera.command_id)
printf("H3RAW camera_terminal_hardware_state_start=%u\n",g_h3_status.supervisor.camera.hardware.state)
printf("H3RAW camera_terminal_real_hardware_start=%u\n",g_h3_status.supervisor.camera.real_hardware)
```

保存真实ACTIVE输出，记录Camera/Network真实公共终结基线。ACTIVE采样不假称早于首个UDP包；MDIO/DMA/MAC初值取自START前INIT。

## 4. 固定数据窗口结束后正常STOP

PC出现 `DATA_WINDOW_COMPLETE` 后固定再保持运行2秒，让窗口末尾参考标签能够在接收画面呈现，然后发布正常STOP；此段全部保留为closure，不替换首300帧，也不是长稳测试。

```text
g_h3_command.operation = 2
g_h3_command.revision = 2
```

等待真实 `completed_revision=2`、`command_result=0`、`first_fault=0`，并核对Supervisor `active=0/uncertain=0`、无planning/pending、网络和Camera真实READY终结。MAC READY、UDP/TCP PCB、PBUF、TCP Segment及heap都必须已经退休。不要清pending来制造这些零值。

保存原始console，使用 `Host/generate_keil_snapshot.py --phase end` 及本轮实际INIT日志生成新的STOP只读printf文件。确认真实STOP已完成后可停止CPU运行，再手动Include并保存真实输出；这一暂停不得发生在视频数据窗口内。生成目录必须先存在，输出文件必须不存在。完整字段来源和命令见Host README。

在**已经实际观察正常STOP之后**，可以在另一个PowerShell窗口创建未审核的PC观察回执，让接收器完成原始文件写入：

```powershell
New-Item -ItemType File -Path 'D:\32\STM32H7\h7_mac_wk\output\Ethernet\hardware\H3_V3_20261205_01_STOP_OBSERVATION.json' `
  -Value '{"status":"STOP_REVIEW_PENDING","run_id":"H3_20261205_01","note":"Operator observed STOP; original terminal/resources still require independent review"}' `
  -ErrorAction Stop
```

这只是关闭PC档案的观察回执，不是硬件ACK或PASS，也不是最终STOP验收JSON。不得在尚未STOP时创建。最终 `h3_audit.py` 使用依据原始console另行生成并审核的完整STOP文件；原观察回执保留不改写。

停止Wireshark和外录，保存原始文件。接收器最多输出 `DATA_PASS_STOP_PENDING`；这不能宣布H3通过。若出现FAIL、超时、计数异常或视频中断，保存原始现场并停止，不进入合并。

## 5. 交回原始证据

提供本轮RUN目录、原始PCAPNG、外部原始录像及其时序依据、下载器输出、INIT/ACTIVE/STOP原始console路径。软件复核将核对固定窗口、JPEG/CRC/序号、真实物理延迟P50/P95/最大值与误差界限、MDIO起止及影响、Camera/Network真实退休。

没有实际外录、设备时序依据或真实退休原文就保持NOT_VERIFIED。MDIO根因仍NOT_PROVEN；若本轮影响链路或视频则H3 FAIL。只有完整H3 PASS后，才清理临时模块、正式三目标重建并执行用户条件授权的合并流程。
