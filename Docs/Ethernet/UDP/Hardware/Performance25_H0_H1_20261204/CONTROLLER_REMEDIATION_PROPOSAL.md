# 控制器专项整改建议（尚未实施）

当前硬件阶段只归档，不修改任何生产或测试C/H，不重建镜像。下一轮建议从本次证据提交创建独立控制器整改分支，先完成软件交付与审核，再由用户手动下载新验收包。

## 实际位置与责任

Tests/Ethernet/UdpVideo/Acceptance/udp_acceptance_controller.c：Acceptance_Command在QUERY在途时对普通命令返回SYS_ERR_BUSY；Acceptance_ReadCommand提前推进observed_revision和revision_watermark，因此被BUSY拒绝的revision被消耗；UdpAcceptance_Poll每100 ms发起自动QUERY。Acceptance_Finish/AdvancePending负责按真实身份终结原事务，不能为了接纳新命令直接清pending。

## 建议实现

1. 给验收Control增加一个固定大小、按值复制的前台命令暂存槽，只在允许排队的QUERY在途时使用。保留原QUERY身份、超时和真实终结，完成后优先处理前台意图，再恢复自动QUERY。不给旧pending字段写假完成。
2. 明确revision的接纳、永久拒绝、暂时背压三种结果。仅修改watermark不够，还必须防止observed_revision把BUSY请求永久忽略。queued意图的本地接纳不等于生产Service已入队或硬件已运行，状态必须保持准确。
3. STOP继续最高优先级，取消尚未提交的普通前台意图并推进真实资源退休。后续命令不能覆盖已有值快照；非法配置与非法状态在排队前校验。
4. 保留Command ID单调性、Requester、异步ACK/FAULT、迟到结果、编号耗尽和首故障记录。禁止新增FreeRTOS任务/队列或另一套生产生命周期。

## 允许变化的建议边界

仅验收controller.c/.h、对应测试夹具/运行器以及必要的独立验收工程生成配置。生产NetworkService、NetworkFrames、Camera、BSP、MAC/PHY/DMA、lwIP、MPU/DCache、缓冲区、任务优先级和栈均保持7827896。新工程采用独立且可区分的名称和输出目录，保留当前f6bc镜像、旧A3固件与本轮全部失败证据。

## 必须验证

真实生产Mailbox和FreeRTOS Queue路径下覆盖QUERY→START、QUERY→RESTART、STOP抢占、配置值复制、重复/旧revision、非法输入、槽满、迟到QUERY故障/超时、Command ID耗尽、无重复生产命令、无假终结及原验收22项回归。旧的BUSY失败保留，不能降低断言。生成新AXF/HEX/MAP和完整SHA，核对唯一Control身份、BOOT、静态资源、无生产文件变化；软件审核完成前不自动烧录或恢复硬件验收。
