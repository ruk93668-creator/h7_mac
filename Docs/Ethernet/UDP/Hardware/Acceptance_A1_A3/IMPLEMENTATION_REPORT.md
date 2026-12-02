# A1–A3 实施说明

## 基线与范围

直接父基线为 67307d1729fdc1643179705f6d746cad047d63bf，分支为 codex/ethernet-udp-video-acceptance-a0-a3。本轮新增独立验收控制器、工程生成和审计工具、软件回归及证据；生产 C/H、原正式 Keil 工程、Scatter、RTE 均不改变。最终原始构建和测试结果见同目录 BUILD_AUDIT.md、SOFTWARE_VALIDATION.md 及 Evidence。

## 实际接入顺序

1. 原 main、初始化注册和 Service Registry 继续建立原静态资源，原产品 App_TasksCreate 调用公开 ControlTask_Create。
2. 只有独立工程 service_tasks.c 的文件选项将原创建函数改名为 UdpAcceptance_ProductControlTaskCreate。该生产文件独立编译一次；没有包含生产 C 文件，也没有给其他编译单元应用宏。
3. acceptance_control_tasks.c 提供公开创建函数，通过原 AppV3_CreateThread 取得 CONTROL 身份、原静态 TCB、事件附着和唯一性检查。验收 Control 栈为 768 words / 3072 B、8 字节对齐、优先级 2。实际链接移除原创建函数，但合并段保留原私有 Control 栈 3072 B 和未注册的原 ControlRun。只有验收栈用于创建活动 Control，原私有栈作为额外静态保留区计入 RAM；不改变生产文件编译选项。
4. Control 先创建本地持久 BOOT 对象，登记原启动队列订阅，再调用 App_TasksReleaseBoot。启动聚合沿用 AppV3_DrainInitialization 和 AppV3_ExpireInitialization。启动失败保留原停驻语义。
5. 业务就绪后，仅订阅一次原 COUNT 业务事件；每轮先 AppV3Business_Drain，随后推进验收状态机，再执行原 EventLoop 等待。所有载荷和事件都按值保存，不保存回调栈指针。
6. 验收控制器调用 CameraService_Request、NetworkService_RequestConfig、NetworkService_Request。产品 NetworkTask、CameraTask 继续执行各自硬件与帧生命周期，控制器不获取 Frame Lease，不访问 PCB 或 DMA。

该方案替换一个 Control 入口，不新增任务、队列、TCB 或生产 Hook。原 Supervisor 的业务计划不与验收命令源并行运行；产品业务启动策略不用于本独立验收固件。

## 状态机

~~~mermaid
stateDiagram-v2
    [*] --> IDLE
    IDLE --> CAMERA_QUERY_WAIT: H0_START
    CAMERA_QUERY_WAIT --> NETWORK_START_WAIT: Camera READY
    NETWORK_START_WAIT --> NETWORK_READY_WAIT: Network START 真实终结
    NETWORK_READY_WAIT --> H0_READY: QUERY 就绪
    H0_READY --> CAMERA_START_WAIT: STREAM_START
    CAMERA_START_WAIT --> STREAMING: Camera START 真实终结
    H0_READY --> NETWORK_START_WAIT: RESTART
    STREAMING --> NETWORK_START_WAIT: RESTART
    H0_READY --> NETWORK_STOP_WAIT: STOP 或故障
    STREAMING --> NETWORK_STOP_WAIT: STOP 或故障
    NETWORK_STOP_WAIT --> CAMERA_STOP_WAIT: Network 已退休且拥有 Camera
    NETWORK_STOP_WAIT --> DONE: Network 已退休且无 Camera
    CAMERA_STOP_WAIT --> DONE: Camera 已退休
    NETWORK_STOP_WAIT --> UNCERTAIN: 超时或停止失败
    CAMERA_STOP_WAIT --> UNCERTAIN: 超时或停止失败
    UNCERTAIN --> NETWORK_STOP_WAIT: 精确迟到终结或再次 STOP
    DONE --> CAMERA_QUERY_WAIT: 无历史故障的新 H0_START
~~~

图示为主要正常与收尾路径，实际状态编号见公共测试头文件。发生故障后，即使清理成功也保留首故障并进入 FAULT；不能将退休成功当作本轮验收成功。

## 控制输入与结果契约

g_udp_acceptance_command 是验收专用值载荷，含 revision、operation、16 B Network 配置。调试操作需要 CPU 暂停，先填写 operation/config，最后发布非零递增 revision，再恢复运行。该机制不属于产品控制 ABI；不能在 CPU 运行时随意改写多字段结构。

| operation | 行为 |
| --- | --- |
| 1 H0_START | 固定配置检查、Camera READY 查询、Network START、网络就绪查询 |
| 2 STREAM_START | 仅 H0_READY 允许，提交 Camera START |
| 3 STOP | 记录停止意图，等待在途真实终结，Network STOP 后 Camera STOP |
| 4 RESTART | 只在 H0_READY/STREAMING 接受合法固定配置，使用自身值快照调用 Network RESTART |
| 5 QUERY | 查询 Network 真实硬件状态，不替代服务生命周期 |

accepted_revision 只表示本地控制请求已接纳；生产命令还需成功入队并收到真实终结。匹配使用 requester=CONTROL、service、command_id 和递增 sequence；模拟结果、外来结果、重复结果均不能推动该事务。一个终结不被重用两次。

| 等待 | 上限 | 原因 |
| --- | --- | --- |
| 控制 BOOT | 1000 ms | 沿用原启动聚合时限 |
| 未入队提交 | 5000 ms | 背压时只重试明确未接纳的请求 |
| 普通 Network START/QUERY | 5000 ms | 等待真实业务终结 |
| Camera START | 8000 ms | 包含产品启动与失败回滚预算 |
| Camera STOP | 5000 ms | 等待合法 Camera 所有者完成停止 |
| Network STOP/RESTART | 135000 ms | 覆盖产品 130000 ms 资源退休预算 |
| 网络就绪 | 30000 ms | START 成功后另等静态地址、Link、UDP 就绪 |
| 查询/Control 等待间隔 | 100 ms | 让服务任务持续推进 |

所有期限按 Control 首次观察到终结的时刻判定。期限先于事件消费检查；超时保留真实在途身份，迟到结果仍可推进清理，但不得撤销首个 TIMEOUT。已接纳命令不重发。命令 ID 不回绕，并为已拥有资源预留 STOP ID；耗尽且不能证明退休时保留 UNCERTAIN。

network_owned、camera_owned 是保守的停止义务，并非硬件已运行证明。只有成功停止的真实终结且 hardware READY 才清除相应义务。自动清理仍失败时等待真实终结或人工 STOP，不伪造资源已清零。

## 固定网络与首帧工具

固定配置：H747 192.168.50.2/24，PC 192.168.50.10，目标端口 5600，Profile 1，STATIC，UDP_VIDEO。H0 保持 Camera READY；Network 帧请求会被正常拒绝，经过 RETURN_ACK_CONSUMED 收尾。H1 才请求 Camera START。

acceptance_peer.py 在 PC 地址/端口上接收，过滤板端来源，复用现有 UDP 视频接收器完成重组，然后检查完整 JPEG 长度、CRC32、320×240 和 Pillow 实际解码，保存首个合法帧及 JSON。输出路径要求不存在，避免覆盖历史记录。软件测试使用合成 JPEG；真实 OV5640 首帧、抓包和实板性能仍是 NOT_RUN。

本轮没有实现线上严格单帧发送，也不通过停止接收器宣称板端只发送一帧。

## 隔离与复现

prepare_acceptance.py 从固定基线归档建立新的 source 目录，核对原输入清单，只叠加显式测试 shipping 清单，派生独立 Keil 工程。audit_project.py 同时核对 Target、Group、File 原始选项和有效编译配置。产品工程没有到 Tests 的反向依赖，源文件 Hash 与最终编译响应文件共同验证这一点。

最终构建使用 D 盘全新目录和完整重编，编译过程中不调用下载器。原工程的 CM4 下载钩子在独立工程中清空，用户命令和自动下载均关闭；该变化不回写原工程。最终文件清单及 SHA256SUMS 标识被提交的测试源、配置、报告和原始证据。
