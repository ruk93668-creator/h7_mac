# 构建与回归

硬件：NOT_RUN。本轮不烧录、不复位、不下载固件。生产基线为 `6f8e50176be90ff1fa4c77e08c021d42ce0731e5`。

## 完整构建

| 目标 | 结果 | Error | Warning |
|---|---|---:|---:|
| cm7_jpeg | PASS | 0 | 0 |
| cm7_raw | PASS | 0 | 0 |
| cm4 | PASS | 0 | 0 |
| e35 | PASS | 0 | 0 |
| e4 | PASS | 0 | 0 |
| e42 | PASS | 0 | 0 |
| e5 | PASS | 0 | 0 |
| e6 | PASS | 0 | 0 |
| e7 | PASS | 0 | 0 |
| e7_v1 | PASS | 0 | 0 |
| e7_v1_axi | PASS | 0 | 0 |
| e7_v1_qvga | PASS | 0 | 0 |

正式三目标采用保留两个 Target 的真实 Keil 工程完整重建。九个独立目标亦完整重建，DMA / CPU / JPEG 区域检查通过。最终独立矩阵 source_stable=true、changed_inputs=[]。逐目标日志、结果及产物哈希见 Evidence/BUILD_RESULTS.json；AXF/HEX/MAP 在本轮工作区 output 中保留，不提交构建产物。

最终生产文件逐项匹配正式构建时的 SHA，见 FINAL_PRODUCTION_INPUT_BINDING.json。正式构建之后的测试工具改动为独立目标分组识别、IPC 测试头文件搜索路径、恢复原换行格式；对应独立构建和 IPC 测试已重新执行。未声称旧版测试脚本的全文件树哈希与最终树完全相同。

## 软件回归

| 套件 | 本轮原始结果 | 分类 |
|---|---|---|
| e41 | PASS | 本轮执行通过 |
| e42 | PASS | 本轮执行通过 |
| e5 | PASS | 本轮执行通过 |
| e6 | PASS | 本轮执行通过 |
| e7 | PASS | 本轮执行通过 |
| e7_qvga | PASS | 本轮执行通过 |
| phy_dma_mac | PASS | 本轮执行通过 |
| application_v3 | FAIL | BASELINE_REPRODUCED_FAILURE |
| m1_supervisor | PASS | 本轮执行通过 |
| performance25 | PASS | 本轮执行通过 |
| udp_receiver | PASS | 本轮执行通过 |
| e6_peer | PASS | 本轮执行通过 |
| rtp_u0 | PASS | 本轮执行通过 |
| rtp_r1 | PASS | 本轮执行通过 |
| rtp_r11 | PASS | 本轮执行通过 |
| media_lease | PASS | 本轮执行通过 |
| dispatcher | PASS | 本轮执行通过 |
| network_camera | PASS | 本轮执行通过 |
| storage_fs | PASS | 本轮执行通过 |
| uvc_reader | PASS | 本轮执行通过 |
| oled | PASS | 本轮执行通过 |
| oled_ui | PASS | 本轮执行通过 |
| ipc_v2 | PASS | 本轮执行通过 |
| ipc_runtime | FAIL | BASELINE_REPRODUCED_FAILURE |
| ipc_status_legacy | FAIL | BASELINE_REPRODUCED_FAILURE |
| uvc_lifecycle | FAIL | BASELINE_REPRODUCED_FAILURE |
| uvc_streaming | FAIL | BASELINE_REPRODUCED_FAILURE |
| sdram_range | FAIL | BASELINE_REPRODUCED_FAILURE |

28 套当前 M1 主机/主线专项中，22 套 PASS、6 套 FAIL；另 PC 工具 unittest 为 13/13 PASS。不得将这份矩阵写成全部软件 PASS。

- ApplicationV3：258 次执行，256 PASS、2 FAIL；场景 143 的 O0/O2 与本轮干净主线逐项相同。
- IPC Runtime：260 次执行，212 PASS、48 FAIL；本轮干净主线与候选的全部 260 条结果相同。旧保留结果 JSON 仍为历史 260/260，不能将它当成本次执行结果；本次 fresh 结果单独归档。
- IPC Status：候选与干净主线均缺少旧 app_status.h，保持 FAIL。
- 旧 UVC Lifecycle / Streaming：候选与干净主线均缺少 Platform_Sync* 链接符号，未改变测试构建依赖或产品代码来掩盖失败。
- SDRAM Range：候选与干净主线保留相同旧范围/缓冲布局断言失败，未改标准。

本轮覆盖当前 M1 矩阵、六组 Ethernet 回归、PHY/MAC/DMA、Supervisor、Performance25、UDP 接收器、E6 工具及 U0/R1/R1.1 协议测试。其他历史阶段工具做了必要的路径与静态审计，未逐一重跑；历史硬件和长稳项目均不由本轮追认。

## 初始失败保留

初版分组导致重复编译、启动汇编相对路径错误、旧分组筛选遗漏、IPC/OLED 搜索路径和 PC 工具缺少先决可执行文件等日志均保留。九个目标第二轮编译均通过，但外层快照把前一轮生成工程当作既有输入，因工程内容更新判 FAIL；将生成文件完整归档后重新执行，最终快照检查通过。未修改断言、期望、哈希比较规则或历史文件以制造 PASS。

复现命令使用 Tests/Ethernet/M1/run_validation.py 的 formal、independent、host、mainline 四个 section；依赖为现有 ARMCC5/Keil、MSVC 和 Python Unicorn/pyelftools。运行前保存或归档旧派生工程；仅从输入稳定的源码树执行。
