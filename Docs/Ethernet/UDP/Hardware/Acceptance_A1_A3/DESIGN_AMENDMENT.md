# A1–A3 设计整改

本轮从 67307d1729fdc1643179705f6d746cad047d63bf 创建 codex/ethernet-udp-video-acceptance-a0-a3。该提交包含历史 A0/A1 设计，生产 U1-C 源码沿用 4e12bbb 的已审核实现。本轮实际软件结果以最终验收报告和对应输入 SHA-256 为准。

## Control 接入变更

历史 A0/A1 的包含生产 C 文件方案由本方案取代。测试专用 acceptance_control_tasks.c 独立编译。原 CM7/ApplicationV3/Tasks/service_tasks.c 仍恰好编译一次，仅在独立验收工程的 FileOption 中增加 ControlTask_Create=UdpAcceptance_ProductControlTaskCreate。该宏不进入 Target、Group 或其他 File 配置。

验收编译单元提供唯一有效的公开 ControlTask_Create，使用 RUNTIME_TARGET_CONTROL、3072 B 静态 Control 栈、优先级 2，并调用原 AppV3_CreateThread。原函数负责调度前检查、唯一创建位、原 TCB 和 App_EventsAttach。原 service_tasks.c 的私有栈无法由另一翻译单元访问，验收入口提供同规格静态栈。实际 MAP 证明：改名的原产品创建函数被移除，但合并的 .bss/.constdata 保留原私有栈 3072 B 和未注册的原 ControlRun。只有验收 Control 被创建，原 TCB 与唯一性机制不变。额外静态保留区计入 RAM 预算，不宣称原栈已剔除，也不为剔除它改变生产文件编译选项。

独立 Control 运行循环通过公开的 AppV3EventLoop、AppV3_GetStartupQueue、AppV3_DrainInitialization、AppV3_ExpireInitialization 和 App_TasksReleaseBoot 保留原 BOOT 顺序。启动订阅的 context 在任务运行期有效。验收代码不访问原静态启动辅助函数，不重新初始化 Service，不绕过 Registry。

## 固定验收配置

| 字段 | 值 |
| --- | --- |
| 板端 IPv4 | 192.168.50.2 |
| PC IPv4 | 192.168.50.10 |
| Mask | 255.255.255.0 |
| 地址模式 | STATIC |
| 服务模式 | UDP_VIDEO，2 |
| peer_ipv4 主机序整数 | 0xC0A8320A |
| UDP Port | 5600 |
| Profile | 1 |
| Config | version=1、size=16、reserved 全零 |

H0 先启动网络，Camera 保持 READY。生产 NetworkTask 可发出帧请求，Camera 通过拒绝 OFFER 和 ACK_CONSUMED 结束该事务。专项软件回归需证明无帧租约泄漏，并能在后续 Camera START 后正常传输。

H1 使用真实 OV5640 的首个完整 JPEG，验证重组、完整帧 CRC32 和 JPEG 解码。PC 接收端可以在取得首个通过校验的帧后结束本次采样。严格的线上只发送一帧不属于本轮契约。H2–H5 仍须后续硬件授权与独立审核。

## 事务与结果

验收控制器由原 Control 身份提交公开 NetworkService API 与 CameraService API。Network 配置按值复制，活动输入快照不依赖 Watch 输入后续变化。每次只保留一个在途控制事务，Command ID 非零递增，结果以 service、requester、command_id 匹配。

控制器占一个 COUNT 业务订阅，保留原三槽上限。回调按值保存结果，轮询推进状态；不在回调递归 Drain，不保留事件指针。原 Supervisor 的业务计划不与验收命令源并行推进。结果入队受阻时继续正常调度，不能重发已接纳的命令。

先等待 Network STOP 退休，再停止 Camera。Camera START 的等待包含启动及失败回滚两个生产阶段，控制器外层超时后保留 pending/uncertain 和迟到结果处理。首个验收故障与后续清理结果分别记录。具体状态、操作编号和实际等待值以 udp_acceptance_controller.h/.c 为准。

## Keil 配置审计整改

原项目仅作为只读输入。派生工程只保留一个 CM7 验收 Target，完整保留原生产 Group/File 配置。审计需要计算 Target、Group、File 的有效宏、include path、MiscControls 和 IncludeInBuild，并同时比较原始选项，防止继承配置被隐藏替换。

测试宏只允许位于生产 service_tasks.c 的 FileOption。生成工程清理旧 Flash4、用户命令和自动下载钩子，记录命令和输入 SHA-256。产品工程不能引用 Tests/Ethernet/UdpVideo/Acceptance，也不能引用独立验收 uvprojx。

源码、原 Keil、Scatter、RTE 与生产配置的完整性由 audit_design.py、audit_project.py、输入清单和完整 Diff 共同核对。构建与主机软件测试的 PASS 仅属于软件层面，实板状态仍为 NOT_RUN。
