# TIR-P0：测试计划、实际入口与矩阵

状态：STATIC_INVENTORY / DESIGN_REVIEW_PENDING。没有运行本轮测试。

冻结版本、源码 SHA256、逐例 ID、源码文件、原始入口、原始结果、断言计数及未记录项见 `TIR_P0_SourceAndCaseInventory.json`。每条观察以证据路径 + component/case + 优化标识定位；不同变体/profile/重复归档不合并。以下数量是旧原始记录与实际脚本选择器核对后的历史观察，不是本轮执行证明。

## 1. 编译与入口矩阵

所有 ARM 行使用 ARMCC5 / armlink（历史命令工具路径 `D:/32/ARM/ARMCC/Bin/`，5.06 update 7 build 960）；执行通常为 Unicorn Cortex-M，SDRAM 为 ELF 对象解析，USB descriptor 另有 Python unittest。CPython-only 项优化等级不适用。UV4 仅用于隔离/正式 Rebuild，不操作板卡。

“支持”区分显式接口与历史文字替换：后者不能作为新体系 O2 支持。独立源码路径中 `L:` 表示冻结 legacy `3a5c942d` 的 `Tests/QspiFlashQ1/`；其他路径相对仓库根。原始入口后均须传递其现有 output 参数，未在表中省略为自动下载动作。

| 测试 ID / profile | 测试源 | 原始入口 | 当前优化 / O0-O2 支持 | 嵌套或派生 | 历史例数及动态断言 |
| --- | --- | --- | --- | --- | --- |
| QSPI-Q11 | L:behavior_test.c | L:run_tests.py | 原 O0；Integration 改写后 O0/O2 | 共享 harness | 51；989/每优化 |
| QSPI-Q12 | L:read_test.c | L:run_read_tests.py | 继承 Mock harness；字符串派生 | exec run_tests | 516；285723 |
| QSPI-Q13 | L:write_test.c | L:run_write_tests.py | 同上 | exec run_tests | 48；25971 |
| QSPI-Q14 | L:recovery_test.c | L:run_q14_tests.py | 同上 | exec run_tests | 45；12757 |
| QSPI-R2 | L:recovery_test.c | L:run_q14_r1_tests.py --r2 | 同上 | exec run_tests | 11；1349 |
| QSPI-HAL-INIT | L:hal_link_test.c | L:run_hal_link.py | 固定 O2；无显式双优化接口 | ARMCC/链接子进程 | 1 probe；计数未记录 |
| QSPI-HAL-GATE | L:q13_hal_gate.c | L:run_q13_hal.py | 固定 O2，不因外层 O0 改变 | exec HAL harness | init_timeout、closed_gate；计数未记录 |
| QSPI-HAL-RECOVER | L:q14_hal_recovery.c | L:run_q14_hal.py | 固定 O2 | exec HAL harness | init_timeout、recovery_stuck_controller；计数未记录 |
| H2-MOCK | L:h2/h2_mock.c | L:h2/run_mock.py | Mock O0/O2 继承改写 | exec Mock harness | 8；2661 |
| H2-HAL | L:h2/h2_hal_test.c | L:h2/run_hal.py | 固定 O2 | exec HAL harness | 1；28 |
| PC-H2 | L:h2/test_verify_report.py | 同名入口 + download_scope.json + mock 输出目录 | CPython；N/A | 消费报告/Mock 证据 | 5 方法；动态断言未记录 |
| PC-H1 | L:test_h1_backup.py | 同名入口 | CPython；N/A | 备份/IHEX 工具依赖 | 10 方法；动态断言未记录 |
| SFDP | L:sfdp_test.c | L:run_sfdp_tests.py | Mock harness O0/O2；历史 BSP overlay | exec Mock harness | 6；600 |
| QUAD-ID-30 / 120 | L:quad_id_test.c | L:run_quad_id_tests.py 30 / 120 | Mock O0/O2；两种模拟配置 | exec；非实板 | 各11；各1466 |
| H1-backup | L:h1_test.c | L:run_h1_tests.py backup | Mock O0/O2；历史 overlay | exec；不是现场备份 | 2；1152 |
| H1-backup120 | L:h1_test.c | L:run_h1_tests.py backup120 | 同上 | exec | 4；1643 |
| H1-write | L:h1_test.c | L:run_h1_tests.py write | 同上；私有测试策略 | exec；不授权实板 | 13；11015 |
| COEX | Integration/coexistence_mock.c | Integration/run_mock.py | 内部 O0/O2 循环 | import CameraLifecycleC1 | 16/每优化；合计770断言 |
| V3-PRODUCT | ApplicationV3/startup_test.c + hardware/network_fixture.c | ApplicationV3/run_tests.py --production | 内部 O0/O2 循环 | import C1、网络 fixture，编译子进程 | 129/每优化；多数无统一动态计数 |
| V3-PRODUCT-RAW | 同上 | 同入口 --production --raw-uvc | 内部 O0/O2 | 同上 | 8/每优化 |
| MEDIA-LEASE | ApplicationV3/MediaLease/media_lease_test.c | 子目录 run_tests.py | 内部 O0/O2 | 独立 ARMCC/Unicorn | 35/每优化；逐例 g_checks |
| DISPATCH | ApplicationV3/FrameDispatcher/dispatch_test.c | 子目录 run_tests.py | 内部 O0/O2 | import MediaLease | 2/每优化；逐例 g_checks |
| UVC-READER | ApplicationV3/UvcReader/reader_test.c | 子目录 run_tests.py | O0/O2 字符串生成子驱动 | subprocess CameraMjpegStage03B 派生驱动 | 11/每优化；计数未记录 |
| STORAGE-FS | ApplicationV3/StorageFs/storage_fs_test.c | 子目录 run_tests.py | 内部 O0/O2 | import MediaLease | 2/每优化；逐例 g_checks |
| V3-HISTORY | ApplicationV3/startup_test.c + BoardProfiles | ApplicationV3/run_tests.py（隔离补丁树） | 内部 O0/O2 | prepare.py 应用历史补丁 | 73/每优化 |
| V3-HISTORY-RAW | 同上 | 同入口 --raw-uvc | 内部 O0/O2 | 隔离补丁 | 8/每优化 |
| V3-JOINT | 同上 | 同入口 --joint-board | 内部 O0/O2 | 隔离补丁 | 6/每优化 |
| V3-RECORD | 同上 | 同入口 --record-board | 内部 O0/O2 | 隔离补丁 | 2/每优化 |
| V3-CAMERA-SMOKE / REPEAT | 同上 | --board-smoke camera / 附加 --board-stress repeat | 内部 O0/O2 | 隔离补丁 | 5 / 2 每优化 |
| V3-USB-SMOKE / REPEAT / RECOVERY | 同上 | --board-smoke usb / --board-stress repeat或recovery | 内部 O0/O2 | 隔离补丁 | 12 / 11 / 10 每优化 |
| V3-STORAGE-SMOKE / REPEAT / RECOVERY | 同上 | --board-smoke storage / --board-stress repeat或recovery | 内部 O0/O2 | 隔离补丁 | 5 / 2 / 3 每优化 |
| V3-USB-TRACE | ApplicationV3/usb_platform_trace_test.c | ApplicationV3/run_usb_platform_trace.py | 内部 O0/O2 | import C1；隔离补丁 | 2/每优化 |
| FIFO | MjpegSdramFifo/fifo_test.c | 原 C main；R1 Integration/run_history.py wrapper | R1 显式 O0/O2 | 包含原 C，Run(1..15)+PayloadCase | 16/每优化；成功断言未计数 |
| SDRAM | SdramRange/layout_probe.c + run_tests.py 的 check | SdramRange/run_tests.py | 固定 O0；旧 Closure exec 改写 O2 | ARMCC 子进程，无模拟执行 | 26检查/每优化；不是 C动态断言计数 |
| DCMI | DcmiReplaceTarget/dcmi_test.c | DcmiReplaceTarget/run_tests.py | 固定 O0；旧 Closure exec 改写 O2 | ARMCC/链接子进程 | 133；5475检查/每优化 |
| USB-DESC-historical | UsbUvcDescriptors/run_tests.py（32 unittest） | 同入口 --dependency-profile historical --optimization O0或O2 | F-01 显式 O0/O2 | 嵌套 Core 子进程 | 32发现；依赖编译失败，NOT_RUN |
| USB-CORE-historical | UsbUvcDescriptors/string_control_test.c | run_string_tests.py（由父入口传参） | F-01 显式 O0/O2 | 真实编译后链接失败 | 8发现；NOT_RUN |
| USB-DESC-current-layout | 同 descriptor | 同入口 --dependency-profile current-layout | F-01 显式 O0/O2 | Core 子进程 | 32；运行时断言计数未记录 |
| USB-CORE-current-layout | 同 Core | 同子入口、current-layout | F-01 显式 O0/O2 | 8场景、真实 ARM 执行 | 8；运行时断言计数未记录 |
| JPEG / RAW / CM4 / COEX-BUILD | 正式项目 + Integration/coexistence.c（仅独立测试 target） | Integration/build.py；UV4 -r | 目标真实配置；不同于专项 O0/O2 | UV4→ARMCC/armlink | 构建/镜像项，不计断言用例 |
| INPUT / IMAGE / SCOPE-AUDIT | Integration/audit.py、artifacts.py、verify_bindings.py | 各原入口 | 工具/静态审计；不能当作产品断言 | audit 可启动语法编译，artifacts 可 fromelf | 独立验证记录，不混入执行用例总数 |

源码选择器依据：Integration/regression.py:43–49,64–76,91–100；ApplicationV3/run_tests.py:110–134；MediaLease/run_tests.py:20–31,120–123；FrameDispatcher/run_tests.py:50–53；UvcReader/run_tests.py:18–36；StorageFs/run_tests.py:61–64；Integration/run_mock.py:28–41；Integration/run_history.py:45–66；USB parent:377–407、child:72–75。其余原始用例 ID 与断言源码行在 JSON 中逐文件索引。

未直接调用的旧 build、旧 run_regression、Q12 HAL 派生入口和独立 NetworkSupervisor/NetworkCameraAdvance 等均保留 source inventory，不与本轮 R1 实际调用清单混算。

## 2. 历史失败与可复现条件

| 测试 | 原始观察 | main/candidate 对照条件及限制 |
| --- | --- | --- |
| V3 product | 258观察，256 PASS，case143 在O0/O2失败；failure_line=3877 | 原始 baseline_v3_product 与候选逐例对照；共享正式源码 test fixture，需在新体系重新绑定两侧输入 |
| V3 history | case31 在O0/O2失败，failure_line=4990 | baseline_history_result 与候选隔离补丁配置；不能与 product 结果混算 |
| FIFO | 每优化13PASS、3FAIL：5、7、8 | Closure baseline/candidate × O0/O2，同一原断言；O2 abort 没有源行，动态计数未记录 |
| SDRAM | 26中18PASS、8FAIL | Closure四组原始 compiled_values/cases可比；旧 O2 是父内存改写，需新Adapter重新证明实际命令 |
| DCMI | 133中88PASS、45FAIL，5475 checks | Closure四组同源断言；全部失败ID/名称/state在JSON保留，不缩减为一条汇总 |
| USB历史依赖 | descriptor编译缺video_config.h；Core链接缺Platform_Sync*；40发现、40NOT_RUN | F-01四组显式参数；真实编译/链接ERROR均保留，不能把未运行算PASS |
| USB current-layout | 40中38PASS、2FAIL：test_12_frame_rate_size_bitrate、test_20_initializer_count；Core8/8PASS | F-01四组同驱动hash、显式O0/O2；Raw10fps与历史25fps断言不一致，保留原断言 |
| QSPI / COEX | 旧记录保持通过；不同legacy产品基线的计数有差异 | QSPI应比较冻结QSPI输入与迁移候选，main没有QSPI，不能伪造main侧测试；COEX有独立Mock与构建输入 |

F-01 实际编译证据共68次（每优化34次），其中Core O2为26次；`--vsn`不是编译。historical 编译失败仍能证明该命令用了O2，不能证明测试运行。每个具体失败/错误保留于原记录及本次观察索引；本轮未重新执行验证其当前复现性。

## 3. 逐证据观察计数

下表为代表证据逐文件计数。完整两侧、两优化、子报告及每例详细计数在JSON；aggregate/probe无法规范映射的旧记录列为U（UNCLASSIFIED），不能计PASS。缺失动态计数为NOT_RECORDED，部分计数不会冒充整套总断言。PC方法见JSON的python_case_specs，15个方法均有源行。

| 原始证据（Integration下） | 观察条数 | P / F / E / NR / U | 记录的动态计数 |
| --- | ---: | --- | --- |
| `evidence_mainline_r1/bsp_O0/results/h1/mock/backup/results.json` | 2 | 2 / 0 / 0 / 0 / 0 | 1152 |
| `evidence_mainline_r1/bsp_O0/results/h1/mock/backup120/results.json` | 4 | 4 / 0 / 0 / 0 / 0 | 1643 |
| `evidence_mainline_r1/bsp_O0/results/h1/mock/write/results.json` | 13 | 13 / 0 / 0 / 0 / 0 | 11015 |
| `evidence_mainline_r1/bsp_O0/results/h2/hal/results.json` | 1 | 1 / 0 / 0 / 0 / 0 | 28 |
| `evidence_mainline_r1/bsp_O0/results/h2/mock/results.json` | 8 | 8 / 0 / 0 / 0 / 0 | 2661 |
| `evidence_mainline_r1/bsp_O0/results/hal_link/results.json` | 1 | 1 / 0 / 0 / 0 / 0 | NOT_RECORDED |
| `evidence_mainline_r1/bsp_O0/results/mock/results.json` | 51 | 51 / 0 / 0 / 0 / 0 | 989 |
| `evidence_mainline_r1/bsp_O0/results/q12/mock/results.json` | 516 | 516 / 0 / 0 / 0 / 0 | 285723 |
| `evidence_mainline_r1/bsp_O0/results/q13/hal_gate/results.json` | 1 | 0 / 0 / 0 / 0 / 1 | NOT_RECORDED |
| `evidence_mainline_r1/bsp_O0/results/q14/hal/results.json` | 1 | 0 / 0 / 0 / 0 / 1 | NOT_RECORDED |
| `evidence_mainline_r1/bsp_O0/results/q14/mock/results.json` | 45 | 45 / 0 / 0 / 0 / 0 | 12757 |
| `evidence_mainline_r1/bsp_O0/results/q14_r2/mock/results.json` | 11 | 11 / 0 / 0 / 0 / 0 | 1349 |
| `evidence_mainline_r1/bsp_O0/results/quad_id_mock/120/results.json` | 11 | 11 / 0 / 0 / 0 / 0 | 1466 |
| `evidence_mainline_r1/bsp_O0/results/quad_id_mock/30/results.json` | 11 | 11 / 0 / 0 / 0 / 0 | 1466 |
| `evidence_mainline_r1/bsp_O0/results/sfdp_mock/results.json` | 6 | 6 / 0 / 0 / 0 / 0 | 600 |
| `evidence_mainline_r1/bsp_O0/results/write_mock/results.json` | 48 | 48 / 0 / 0 / 0 / 0 | 25971 |
| `evidence_mainline_r1/v3_01/product_00/results.json` | 258 | 256 / 2 / 0 / 0 / 0 | 部分 3510；其余 NOT_RECORDED |
| `evidence_mainline_r1/v3_01/product_01/results.json` | 16 | 16 / 0 / 0 / 0 / 0 | NOT_RECORDED |
| `evidence_mainline_r1/v3_01/product_02/results.json` | 70 | 70 / 0 / 0 / 0 / 0 | 9784 |
| `evidence_mainline_r1/v3_01/product_03/results.json` | 4 | 4 / 0 / 0 / 0 / 0 | 436 |
| `evidence_mainline_r1/v3_01/product_04/O0/reader_results.json` | 11 | 11 / 0 / 0 / 0 / 0 | NOT_RECORDED |
| `evidence_mainline_r1/v3_01/product_04/O2/reader_results.json` | 11 | 11 / 0 / 0 / 0 / 0 | NOT_RECORDED |
| `evidence_mainline_r1/v3_01/product_05/results.json` | 4 | 4 / 0 / 0 / 0 / 0 | 90 |
| `evidence_mainline_r1/v3_history02/historical_00/results.json` | 146 | 144 / 2 / 0 / 0 / 0 | NOT_RECORDED |
| `evidence_mainline_r1/v3_history02/historical_01/results.json` | 16 | 16 / 0 / 0 / 0 / 0 | NOT_RECORDED |
| `evidence_mainline_r1/v3_history02/historical_02/results.json` | 12 | 12 / 0 / 0 / 0 / 0 | NOT_RECORDED |
| `evidence_mainline_r1/v3_history02/historical_03/results.json` | 4 | 4 / 0 / 0 / 0 / 0 | NOT_RECORDED |
| `evidence_mainline_r1/v3_history02/historical_04/results.json` | 10 | 10 / 0 / 0 / 0 / 0 | NOT_RECORDED |
| `evidence_mainline_r1/v3_history02/historical_05/results.json` | 4 | 4 / 0 / 0 / 0 / 0 | NOT_RECORDED |
| `evidence_mainline_r1/v3_history02/historical_06/results.json` | 24 | 24 / 0 / 0 / 0 / 0 | NOT_RECORDED |
| `evidence_mainline_r1/v3_history02/historical_07/results.json` | 22 | 22 / 0 / 0 / 0 / 0 | NOT_RECORDED |
| `evidence_mainline_r1/v3_history02/historical_08/results.json` | 20 | 20 / 0 / 0 / 0 / 0 | NOT_RECORDED |
| `evidence_mainline_r1/v3_history02/historical_09/results.json` | 10 | 10 / 0 / 0 / 0 / 0 | NOT_RECORDED |
| `evidence_mainline_r1/v3_history02/historical_10/results.json` | 4 | 4 / 0 / 0 / 0 / 0 | NOT_RECORDED |
| `evidence_mainline_r1/v3_history02/historical_11/results.json` | 6 | 6 / 0 / 0 / 0 / 0 | NOT_RECORDED |
| `evidence_mainline_r1/v3_history02/usb_trace_historical/results.json` | 4 | 4 / 0 / 0 / 0 / 0 | NOT_RECORDED |
| `evidence_mainline_r1/mock01/results.json` | 32 | 32 / 0 / 0 / 0 / 0 | 770 |
| `evidence_closure_r1/history01/candidate_O0/results.json` | 16 | 13 / 3 / 0 / 0 / 0 | NOT_RECORDED |
| `evidence_closure_r1/history01/candidate_O2/results.json` | 16 | 13 / 3 / 0 / 0 / 0 | NOT_RECORDED |
| `evidence_closure_r1/legacy_all/candidate/O0/DcmiReplaceTarget/results.json` | 133 | 88 / 45 / 0 / 0 / 0 | 5475 |
| `evidence_closure_r1/legacy_all/candidate/O0/SdramRange/results.json` | 26 | 18 / 8 / 0 / 0 / 0 | NOT_RECORDED |
| `evidence_closure_r1/legacy_all/candidate/O0/UsbUvcDescriptors/results.json` | 1 | 0 / 0 / 0 / 0 / 1 | NOT_RECORDED |
| `evidence_closure_r1/legacy_all/candidate/O2/DcmiReplaceTarget/results.json` | 133 | 88 / 45 / 0 / 0 / 0 | 5475 |
| `evidence_closure_r1/legacy_all/candidate/O2/SdramRange/results.json` | 26 | 18 / 8 / 0 / 0 / 0 | NOT_RECORDED |
| `evidence_closure_r1/legacy_all/candidate/O2/UsbUvcDescriptors/results.json` | 1 | 0 / 0 / 0 / 0 / 1 | NOT_RECORDED |
| `evidence_f01/runs/current-layout/candidate/O0/results.json` | 40 | 38 / 2 / 0 / 0 / 0 | NOT_RECORDED |
| `evidence_f01/runs/current-layout/candidate/O2/results.json` | 40 | 38 / 2 / 0 / 0 / 0 | NOT_RECORDED |
| `evidence_f01/runs/historical/candidate/O0/results.json` | 40 | 0 / 0 / 0 / 40 / 0 | NOT_RECORDED |
| `evidence_f01/runs/historical/candidate/O2/results.json` | 40 | 0 / 0 / 0 / 40 / 0 | NOT_RECORDED |

## 4. 新体系计划与准入

未来矩阵分四条独立验收轨：

1. 产品 main/candidate × JPEG/Raw/CM4：相同正式工程工具条件，实际加载字节相等、资源/ABI对照、完整输入绑定。
2. 迁移QSPI输入/candidate × O0/O2：Q1.1–Q1.4、真实HAL、写授权门禁、SFDP/Quad/H1/H2软件与PC工具；真实HAL固定O2入口先改造参数边界，未改造时O0记NOT_RUN。
3. main/candidate × O0/O2 × product/historical profile：V3、FIFO、SDRAM、DCMI、USB；USB再分historical/current-layout。所有嵌套编译命令可见，原断言不变。
4. 基础设施自测：状态分类、缺例、超时、子进程、优化漏传、响应文件、hash破坏、来源不一致和证据封存。

每个Cell记录编译前输入、实际命令、进程退出、实际执行用例、动态计数可用性和结果；对照相等与测试通过分别判定。旧FAIL/ERROR/NOT_RUN完整保留。P1实现和所有重跑均须独立审核，本轮不运行以上矩阵。
