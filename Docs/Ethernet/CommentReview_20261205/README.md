# Network 中文注释整改

状态：**COMMENT_REVIEW_READY**。日期：2026-12-05。基线 `85353f47c2ded5f393ef2f3c9b7eeb5128d6b6eb`，独立分支 `codex/ethernet-network-comments`。生产功能与 `78278968afafe881f8bda2584c490206ef9a191a` 一致；BUSY验收及M0分支保持原样。

## 范围与模板

按照用户提供的 CameraCapture 模板，整理全部54个网络相关自写生产C/H（27C、27H）。重点在函数内部用简短中文说明参数/状态校验、成功提交条件、缓冲所有权、背压、超时、取消、停止和错误收尾。公共API及关键成员只补有用契约，不按注释数量评分，不给每个自明赋值写同义说明。

官方lwIP/HAL/CMSIS/FreeRTOS未修改；CameraCapture参考文件未复制、未改动。共享ApplicationV3、Camera、main及Common文件只涉及网络相关说明。保留原函数名、语句、宏、字符串、布局、所有权算法、8字节复制、DSB、CRC、任务栈、优先级和内存参数。原文件编码及LF/CRLF风格保持。

## 主要内容

- MAC/PHY/DMA：初始化、协商、OWN/ticket、缓存范围、ISR限制、MDIO双重等待上限与首次故障保留。
- TCP/UDP：应用环复制、lwIP副本、PBUF与DMA、接收窗口、对端ACK、TIME_WAIT和PCB退休各阶段。
- HTTP/MJPEG：完整请求头、旧连接代次、背压、动态/静态帧视图及复制完成或中止后的归还。
- UDP Video：有界发送预算、ERR_MEM重试、250ms借用截止、发送接纳不等于PC收到。
- NetworkFrames/Service：原Camera租约、RETURN_ACK_CONSUMED、私有token、三份配置快照、ARP/地址失效、逐资源STOP及恢复。
- 公共运行时：网络通道、Mailbox按值复制、终结预留、共享静态队列与Supervisor的现有DHCP+HTTP入口。

交叉复核修正了几处注释精度：断言可由非法上下文触发且是致命处理；tcp_sndbuf指发送缓冲容量；DHCP的T1/T2可能来自缺省推导；HTTP中止也可归还私有视图；静态帧不具有动态借用token；自动启动仅BUSY重试，其他结果不再发布。均未改代码行为。

## 等价与回归

- 54/54文件有效C记号相同，共41,190个；515条预处理指令、宏相邻/空白语义相同。12项词法正反自测通过。
- 直接__LINE__/configASSERT调用实际行号保持；没有添加#line补偿。arch/cc.h内宏定义位置变化不改变调用处展开。
- 修改前后共六次选定正式Target隔离全量构建：CM7 JPEG、CM7 Raw、CM4，全部0 Error / 0 Warning。
- 三组HEX与AXF/PT_LOAD实际物理Flash装载字节逐地址一致；不填补缺失字节、不忽略padding，不以整个AXF哈希证明等价。ROM/RAM、MAP区域、静态任务栈、入口均一致。
- E4.1、E4.2、E5、E6、E7、E7 QVGA主机回归全部PASS；ApplicationV3生产路径258/258 PASS；Performance25 20/20 PASS、25,252次断言。

详细原始结果：`Evidence/TOKEN_EQUIVALENCE_DELIVERY.json`、`FLASH_EQUIVALENCE.json`、`FINAL_SUMMARY.json`。中间Token记录保留，当前以DELIVERY为准。Source manifest按实际文件SHA绑定构建，提交后再次验证提交中的54文件与该清单一致，不用旧提交PASS替代本轮。

## 验证工具过程及边界

首轮多目标验证副本的CM4执行清单与静态XML不一致，带入网络文件导致34 Error。生成项目文件原字节未被改写，实际触发机制未完全证明；保留失败项目哈希、命令、日志和诊断。修正版采用既有run_production_matrix.py的单一选定Target方式，仅在验证副本移除其他Target，保留该Target的Group/File、宏、include、Scatter。修改前后均使用相同方法，原生产uvprojx未改。

因此本次PASS准确指“选定正式Target的隔离构建”；**不能据此称原多目标uvprojx直接执行CM4已验证通过**。多目标装入/组同步差异属于后续工程适配待查项，本轮不越权修复。

首轮主机环境启动失败，以及第二轮六组主机回归因cl.exe未找到而失败，全部原样保留。验证器改为原生批处理取得VS环境并统一环境键大小写后，第三轮六组主机回归通过；没有改生产代码或测试断言。第二轮总体仍是FAIL，其中独立完成的ApplicationV3/Performance25 PASS按实际用例引用，不将整轮改为PASS。被替代的修改后首轮构建明确记录ABORTED_HELPER_CONFIGURATION，未冒充完成。

生成副本只改变输出目录、Raw选择、批处理/HEX输出及禁用外部Hook，防止构建触发外部程序；完整差异在各COMMAND.json。验证镜像仅为软件对照，不是新的硬件验收固件，也未自动下载。

九个Ethernet独立固件未重建，独立USB/SD/OLED/IPC完整矩阵未在本轮额外执行；本轮没有功能行为变化。硬件测试全部NOT_RUN，旧MDIO+66 NOT_PROVEN、H2收尾、H3–H5和正式产品集成门禁均未关闭。没有进入M1或合并main。

## 在Keil查看

打开本轮独立目录的 `MDK-ARM/h7_mac.uvprojx`，Target选择 `h7_mac_CM7`：

`D:/32/STM32H7/h7_mac_wk/output/network_comments_20261205/MDK-ARM/h7_mac.uvprojx`

Ethernet independent driver、Ethernet lwIP port、Ethernet Service，以及Application V3各分组对应本次代码。仅浏览注释，不需编译或烧录。旧验收工程和M0 Worktree不是此次修改的位置。

文件明细和SHA见 `FILE_REVIEW.md`、`Evidence/TOKEN_EQUIVALENCE_DELIVERY.json`；完整54文件差异为 `COMMENT_ONLY_DIFF.patch`。全部AXF/HEX/MAP与生成器旧版本留在本地新的运行目录，Git仅提交注释及审核所需文本/JSON/日志，不提交构建产物或运行库。

完成后等待用户亲自审查；本次注释通过不替代全部架构/风格审批和最终单独合并授权。

## 验证脚本行尾修正

最后空白检查发现两个验证Python脚本含重复CR行尾。检查失败后后续命令仍产生了本地提交，尚未推送；保留该提交，再追加仅工具/报告修正。两个脚本规范为LF，Python AST（排除位置属性）前后一致。生产54文件、编译配置、测试、Flash产物和验证结论未变化。原工具字节可从首次本地提交恢复，原交付清单保存在Evidence/Provenance；具体记录见TOOL_LINE_ENDING_CORRECTION.json。
