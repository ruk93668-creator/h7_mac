# H3 独立 V3 软件准备交付

日期：2026-12-05。范围仅H3及其测试软件准备。

正式产品冻结基线：`50ed5bcdcd4e680ad551d7a8975dda7771dd9d07`。主线基线：`851c1115fe097f7fd2e0bdcaa5f7b3f8c03feb71`。工作分支：`codex/ethernet-main-integration-m1`。

## 状态说明

当前架构接入阻塞已由用户明确授权和独立派生工程解决。**H3_SOFTWARE_READY_FOR_REVIEW；软件构建及专项回归PASS；H3实板NOT_RUN；尚未满足合并条件。** PC工具已经同任务子代理独立只读复审，未发现剩余P1/P2；这不代替用户及后续GPT对真实实板证据的审核。

未烧录、复位或访问板上寄存器，未更改网卡配置，未创建PR或合并main。原用户工作区的生产文件及已有未提交修改、RTE、既有开发支线保持不变；新产物仅写隔离output目录。正式四服务源与所有生产构建输入原字节不变；验收运行时明确增加第五个测试服务，不能把源文件不变说成测试镜像运行时不变。

## 软件验证

| 项目 | 结果 | 原始证据 |
|---|---|---|
| 独立H3 CM7 ARMCC5完整构建 | PASS，0 Error / 0 Warning | SoftwareEvidence/build_02_pass/build.log、build_result.json |
| 实际生产V3/FreeRTOS Queue回归 | PASS，16项×O0/O2=32/32，1166断言 | Tests/Ethernet/MainH3/Regression/Evidence/ |
| 原正式四服务Supervisor回归 | PASS，52/52，1172断言 | SoftwareEvidence/supervisor_02_pass/ |
| PC接收/显示/抓包/光学/退休门禁离线回归 | PASS，32/32，162断言；8个Host源码和原Receiver输入SHA一致 | Tests/Ethernet/MainH3/Host/Evidence/offline_03/ |
| 全部实际C依赖使用同一派生身份头 | PASS，137份.d逐项核验 | image_audit.json |
| 实际Control→包装→测试桥→原Supervisor | PASS，11项实际反汇编检查 | callchain_audit.json、CALLCHAIN_EXCERPTS.txt |
| 调用链解析器反向测试 | PASS，真实镜像正例与7个负例 | callchain_parser_tests.json |
| 产品输入及快照原字节 | PASS，1629文件；5个临时编译文件另列SHA | input_manifest.json、image_audit.json |
| 真实视频/25FPS/物理延迟/实板STOP | NOT_RUN | 本次没有任何H3硬件原始数据 |
| 清理后正式CM7 JPEG/Raw/CM4重建 | NOT_RUN | 必须在H3 PASS并移除临时代码之后执行 |

V3回归使用真实Mailbox、Business Event、Registry、Supervisor、Camera/NetworkService、NetworkFrames和FreeRTOS Queue；硬件/MMIO和调度由已有夹具提供，不能当作实板证明。原E系列、U系列、M1完整历史结果不被本轮专项PASS覆盖，既有失败没有改写为PASS。

首轮构建因派生工程遗漏Tasks/Runtime头路径而失败：5 Error / 0 Warning。原日志保存在 `SoftwareEvidence/build_01_fail/`；只修独立生成器IncludePath后在全新目录完整重建。Supervisor第一次外层总输入监视在并发编辑Host/Temp时报告FAIL，内部52项实际PASS；外层FAIL及原因保留，并对冻结生产输入独立重跑第二轮52/52。

## 镜像与输入绑定

本机独立工程：

`D:/32/STM32H7/h7_mac_wk/output/h3_v3_acceptance_build_20261205_02/source/MDK-ARM/h7_mac_h3_v3.uvprojx`

Target：`H3_V3_Acceptance_CM7`。输出目录：

`D:/32/STM32H7/h7_mac_wk/output/h3_v3_acceptance_build_20261205_02/artifacts/`

| 产物 | SHA-256 |
|---|---|
| h7_h3_v3_cm7.axf | `5b99ee7b1a850721ec236978236117f615cc9a8e7370e4d1cb36abb11458319c` |
| h7_h3_v3_cm7.hex | `b960ebb68064cbd772621a6e4e48abb7d7212d520bc453a6a5f9a32df94fa2d8` |
| h7_h3_v3_cm7.map | `0de7bce5f7740c956f4dbb342568d8b7d1491d2822b86b9906eeeef918942402` |

AXF/HEX/MAP等构建产物仅保留本机，Git提交审计日志、哈希、派生差异、源代码及测试结果，不混入.o、运行库或下载器。

构建时Git HEAD为此前文档提交，临时C/H尚未提交。故不能声称“直接从后续提交重建过”。冻结报告将逐一核对最终代码提交中的Git blob，与本次实际编译的1629生产输入及5个临时C/H SHA一致；工具/Host输入也独立冻结。只有字节完全一致才能绑定本镜像。后续仅文档提交不改变这一代码绑定。

## 实际任务和内存预算

应用任务为五个Registry Service加原Control、IPC，共7个。Test独立身份6，与Control身份2不同。原四服务优先级和栈不变，新增Test栈3072B/优先级1。原Control栈3072B、Network栈8192B。service_tasks内TCB数组变为7×76=532B；这是该数组用量，不是全固件TCB总量。原IPC独立TCB及Idle/Timer资源不变。

| 项目 | M1正式JPEG | H3派生 | 增量 |
|---|---:|---:|---:|
| Code | 217790 | 220794 | 3004 |
| RO-data | 6214 | 6262 | 48 |
| RW-data | 1640 | 1692 | 52 |
| ZI-data | 233764 | 238344 | 4580 |
| MAP ROM合计 | 224580 | 227652 | 3072 |
| RW+ZI合计 | 235404 | 240036 | 4632 |
| DTCM RW_IRAM1 | 85056 | 89688 | 4632 |

DTCM原容量131008B，剩41320B，未扩大区域。实际MAP固定区域不变：

| 区域 | 地址 | 实际大小 |
|---|---|---:|
| SDMMC DMA | 0x24000000 | 0x8000 |
| lwIP CPU | 0x24010000 | 0xA8E0 |
| Network JPEG | 0x24020000 | 0xF000 |
| Ethernet DMA | 0x24078000 | 0x3100 |
| MDIO首故障 | 0x2001FFC0 | 0x2C，Scatter容量0x40 |
| 共享区 | 0x38000000 | 0x140 |

Camera FIFO按原源码固定在SDRAM 0xD0480000、512KiB，不是ELF分配对象；不把MAP未显示该对象说成MAP已证明其内容。MPU/DCache、8字节分段复制、DSB、CRC32、单JPEG缓冲和Lease算法未改。动态栈水位及本轮实板寄存器读回仍NOT_RUN。

## 已发现问题与关闭依据

| ID | 级别 | 问题 | 关闭方式 |
|---|---|---|---|
| H3-SW01 | P1 | 派生工程漏Tasks/Runtime IncludePath | 独立生成器修正；build02全量0E/0W |
| H3-PC01 | P1 | STOP只信派生JSON/任意文件哈希 | 解析原始H3RAW值，核对真实公共起止终结并要求独立原文审核 |
| H3-PC02 | P1 | DMA/MAC、MDIO起止门禁缺失 | 零错误硬门禁，INIT/END计数及首故障原文；增量影响需独立审核 |
| H3-PC03 | P1 | 相同/重叠光学ROI可能伪造零延迟 | 拒绝重叠ROI；物理端点与视频SHA绑定审核 |
| H3-PC04 | P2 | 非法/倒退PC单调时间未拒绝 | 严格类型、非负和单调检查，反向测试 |
| H3-PC05 | P2 | 光学时序证据未绑定本轮视频 | 绑定run/session/video SHA及曝光/读出依据 |
| H3-PC06 | P1 | 已收回资源但控制器/监督器首错可能被忽略 | 同时核对公开首错、实际命令/清理结果和超时标记，新增反向回归 |

以上PC项均完成最终只读复审。冻结测试数32、断言162，用例/断言指纹 `5f9c42dad01d75dbf0c0cfdac66ab89552a3b3bf4663bc22f1e165190dbc6e70`。保留所有旧离线失败及被后续复审替代的早期软件PASS，均不属于实板证据。

## 实板操作入口及剩余门禁

操作者使用上述独立工程和匹配AXF，不使用旧Acceptance ControlTask工程，也不重新编译不同配置后沿用旧哈希。工程关闭Debug自动下载并清空旧CM4外部下载脚本；本轮没有修改CM4。

默认命令NONE，固件不自动启动网络视频。启动PC接收器、Wireshark和外部同屏光学录像后，通过 `g_h3_command` 发布START=1、revision=1，最后才写revision。完成固定数据窗口后发布STOP=2、revision=2。不要清pending，不要使用旧 `g_udp_acceptance_*` 控制器变量，不在视频窗口暂停CPU或打断点。

INIT/ACTIVE/STOP只读快照由 `Host/generate_keil_snapshot.py` 生成printf文件，操作者手动Include并保存原始console。ACTIVE快照不声称早于首包；DMA/MAC和MDIO初值由START前INIT取得，采样tick区间单列。命令文件自身不是现场执行结果。

Host同屏显示参考码和真实收到的视频。真实物理延迟使用外部设备拍摄两处真实屏幕区域的同一PTS时基；软件绘制/解码时间不能替代。没有外部原始视频、有效端点与设备时序依据，物理延迟保持NOT_VERIFIED，H3不能自动PASS。

MDIO历史+66根因仍 **NOT_PROVEN**，不得修改PHY/MAC时序或超时阈值清除风险。本轮增量完整记录；实际影响链路/视频则H3 FAIL。旧H2最终STOP未核对项不被本轮新的STOP倒填为历史PASS。取消的H2 Closure/H4/H5/独立MPU硬件专项仍不执行。

H3 PASS之后才移除临时Service、任务/注册变体、桥和测试配置，保留原始证据与既有长期回归；再完成正式三目标重建及干净候选、PR和条件授权合并。当前没有触发该授权。
