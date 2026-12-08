# QF2 只读现场入口

基线为 3c314bed。用户批准开始实板验收后准备的隔离镜像，正式产品源码和工程均从该冻结基线提取。仅在隔离树的 Control Poll 调用测试读取函数，不启动业务服务。公共 BSP 写权限仍为零。首次实际执行状态为 NOT_RUN。

使用 Tests/ProductIntegration/Qflash2/prepare_readonly.py --output <新的空目录> 可重建工程。入口源码是同目录 read_capture.inc。用 ARMCC5 对两个 Target Rebuild。当前本机已编译工程为 output/QF2-readonly/MDK-ARM/h7_mac.uvprojx。两核均零错误零警告；AXF、HEX（若生成）、MAP 摘要和 ELF 加载范围见 ReadOnlyBuild.json。CM7 内部 Flash 占前两个 128 KiB 扇区，CM4 占 Bank2 首扇区。选择内部 Flash 算法、Erase Sectors、Program 和 Verify。配对下载将替换当前两核固件，原业务停止；当前镜像不等同于现场旧固件的备份。

CM7 Debug Watch 添加 g_qf2_read_arm、g_qf2_read_index、g_qf2_read_address、g_qf2_read_completed、g_qf2_read_result。启动后暂停，写 index=0，再写 arm=0x51463252，Run，等1秒后暂停。预期 arm=0、address=0x00200000、completed=4096、result=0。运行读取时不单步。

当前 MAP 的 g_qf2_read_data 为 0x2000E3A0，4096 B。Command 执行 SAVE qf2_pass1_block000.hex 0x2000E3A0,0x2000F39F。若重新编译导致地址变化，按新 MAP 核对。

首次仅提交第0块和五个Watch值检查。后续才连续导出索引0–255作为池、256作为Config A、257作为Config B，每次都重新写门闩并核对结果，导出完成再消费下一门闩。第二遍重新从芯片读取。不得把单块结果当作全池归属或写入准入。任何错误保留现场且停止，不自动Init或Recover。
