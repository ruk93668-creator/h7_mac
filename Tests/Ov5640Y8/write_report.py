from pathlib import Path
import json,shutil
r=Path('.');t=r/'Tests/Ov5640Y8'
for f in ['cm4_results.json','cm4_results.md','cm4_commands.json']:
 shutil.copyfile(r/'Tests/Ov5640Migration'/f,t/f)
report='''# OV5640 160×120 Y8 彩条配置验收

## 结果

- ARMCC 5.06 update 7（build 960），CM7、CM4 正式 Target 均完整 Rebuild：0 Error、0 Warning。
- OV5640 隔离模拟：39/39 PASS，457 项断言；CM4 OLED 回归：12/12 PASS，3493 项断言。
- 未下载程序、未连接实板；寄存器结果是模拟验收，尚未证明真实器件已成功输出图像。

## 修改点

| 文件 | 修改 |
|---|---|
| CM7/BSP/Camera/bsp_camera.c/.h | 增加 BSP_Camera_WriteReg；16 位寄存器地址、8 位数据，逐字节检查 ACK，失败发 STOP；软件复位后等待 5ms |
| CM7/Device/Components/OV5640/ov5640.c/.h、ov5640_reg.c/.h、LICENSE | 复用旧工程组件及许可，四个组件源文件逐字节一致 |
| CM7/Device/Camera/ov5640_device.h | 增加 configure_y8_colorbar Ops 和配置回读报告 |
| CM7/Device/Camera/ov5640_device.c | 组件总线适配、160×120/Y8、DVP、内部彩条、17 个关键寄存器回读；保留首次总线错误 |
| CM7/Application/app_camera.c/.h | 获取已初始化设备，一次性配置并记录 g_camera_report；不创建测试 Timer |
| CM7/Application/app_main.c | App_Init 调用 App_CameraInit；沿用 APPLICATION Initcall |
| MDK-ARM/h7_mac.uvprojx | 将组件和应用加入现有 CM7 Group、增加组件 Include Path；CM4 排除这些 Group |

CM4 源文件、CM7 main、Framework Runtime、两个 Scatter 的基线哈希均未变化。未增加 DCMI、DMA、SDRAM 初始化或缓冲区。

## 初始化路径

Bootstrap 保持原有双核启动 → BUS 阶段 BSP_Camera_Init → Device 注册/自动初始化 → APPLICATION 阶段 App_Init → App_CameraInit → Device Ops。

Device 先读取 0x300A/0x300B 确认 0x5640，再调用旧组件 RegisterBusIO、Init(R160x120, Y8)、SetPCLK(48M)，写入旧工程 HTS/VTS、启用彩条和传感器输出，最后回读。芯片 ID 不符不会写入配置表。任何错误返回 Framework，停止后续初始化等级。

这里的 Start 只启动传感器，不启动 MCU 图像采集。Device 基类保持 READY，专有报告 configured 表示配置回读成功。

## 关键寄存器

| 地址 | 期望 | 作用 |
|---|---|---|
| 0x3808/0x3809 | 00/A0 | 宽度 160 |
| 0x380A/0x380B | 00/78 | 高度 120 |
| 0x4300 | 10 | 沿用旧组件 Y8 配置 |
| 0x501F | 00 | ISP 输出格式选择 |
| 0x503D | 80 | 内部彩条 |
| 0x5584 | 40 | 沿用旧组件彩条配套设置 |
| 0x3008 | 02 | 传感器运行 |
| 0x380C/0x380D | 06/0E | HTS=1550 |
| 0x380E/0x380F | 03/E8 | VTS=1000 |
| 0x3035/0x3036 | 41/60 | 旧组件 PLL 设置 |
| 0x3017/0x3018 | FF/F3 | DVP 引脚输出使能 |

SetPCLK(48M) 还写入 0x3037=03，模拟另外检查该值。保留旧配置命名不代表实际测得 PCLK=48MHz 或帧率；实板应测量 XCLK/PCLK 后再确认采集时序。

## 调试器查看

- g_camera_report.done：本次应用初始化已结束，包括失败情况。
- g_camera_report.result：0 成功，负数失败；同步反映在 main 的 init_error。
- g_camera_report.sensor：chip_id、width、height、configured、checked_count、values。
- 回读失败检查 failed_reg、expected、actual；读事务失败时 actual 不能作为有效回读值。
- 成功预期：result=0、done=true、configured=true、chip_id=0x5640、width=160、height=120、checked_count=17。

## 测试方法与执行命令

实际使用 ARMCC 编译真实 BSP、Device、组件、Application、Framework，在 Unicorn Cortex-M7 指令仿真中执行。仅 HAL GPIO/RCC/DWT/时间为桩；软件 SCCB 从 SCL/SDA 边沿解码到寄存器模型，没有复制 BSP 状态逻辑。

```powershell
python Tests/Ov5640Y8/run_tests.py
python Tests/Ov5640Migration/run_cm4_regression.py
D:\\32\\UV4\\UV4.exe -r D:\\32\\STM32H7\\h7_mac\\MDK-ARM\\h7_mac.uvprojx -t h7_mac_CM7 -o D:\\32\\STM32H7\\h7_mac\\Tests\\Ov5640Y8\\cm7_keil.log
D:\\32\\UV4\\UV4.exe -r D:\\32\\STM32H7\\h7_mac\\MDK-ARM\\h7_mac.uvprojx -t h7_mac_CM4 -o D:\\32\\STM32H7\\h7_mac\\Tests\\Ov5640Y8\\cm4_keil.log
```

逐条编译/链接命令及版本见 commands.json；39 项输入、预期和实际见 results.md/json。CM4 回归见 cm4_results.md/json 和 cm4_commands.json。

覆盖：完整 Initcall、17 个回读不一致注入、写事务四处 NACK、读地址 NACK、总线忙、软件复位延迟、多字节适配、无效参数、写表错误、回读错误、失败重试、重复初始化不重复写表、空主循环不创建 Timer、PLL 错误、DWT 停止及回绕。

## 实板边界

- 仍依赖 V0 板供电/使能条件及 PB8/PB9 外部上拉；原板级说明为 R31 移除、U10 CE 保持高，尚未实测确认。
- 保留 PA8 MCO1：PLL1Q 240MHz /10 得到配置目标 XCLK 24MHz；没有实测波形。
- 模拟不覆盖真实器件上电稳定性、引脚连接、模拟电气边沿、时钟延展、真实寄存器读回、图像字节流和灰度彩条内容。
- 初始化写表失败不会回滚已写寄存器；报告 configured=false、返回负错误码，可显式重试重新写表。若需要继续开发采集，应先完成实板回读与时钟测量。
- 历史清理验收中“Application 无传感器自动配置”的前提被本轮一次性配置需求取代；历史测试和报告保持原样。
'''
(t/'验收报告.md').write_text(report,encoding='utf-8')
