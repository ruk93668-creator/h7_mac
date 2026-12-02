# U1-C 实板验收 A0/A1 独立工程设计

本轮状态为 READY_FOR_REVIEW，范围限于设计及静态源码核验。编译、链接、镜像生成和实板验证均为 NOT_RUN。H0 的原始缺口仍保留在历史报告中。

## 基线

| 项目 | 值 |
| --- | --- |
| 验收分支 | codex/ethernet-udp-video-acceptance-a0-a1 |
| 直接起点 | afc08145ae878d9388d451032448bae3b1a1fe2a |
| U1-C 软件候选 | 4e12bbb7e3e415fb841ffef541a856192ac0ad25 |
| main 只读核对 | 851c1115fe097f7fd2e0bdcaa5f7b3f8c03feb71 |
| 日期 | 2026-12-02 |

独立分支从 afc08145 建立。设计不改变原 UDP 实现、生产任务、Registry、Mailbox 或帧租约。主工作区的用户改动保留在原位置。

## 实际任务与消息路径

~~~mermaid
flowchart TD
    Main["原 main / App_TasksCreate"] --> Registry["原 AppV3_StartServices"]
    Main --> Creator["验收编译单元的 ControlTask_Create"]
    Creator --> Control["唯一验收 ControlTask"]
    Registry --> Camera["原 CameraTask"]
    Registry --> Network["原 NetworkTask"]
    Registry --> Others["原 USB / Storage"]
    Control --> Typed["NetworkService_RequestConfig"]
    Typed --> Mailbox["原 32 B Network Mailbox"]
    Mailbox --> Network
    Control --> CamAPI["CameraService_Request"]
    CamAPI --> Camera
    Network --> Results["原 CONTROL 结果通道"]
    Camera --> Results
    Results --> Drain["AppV3Business_Drain"]
    Drain --> Subscribe["验收同步订阅回调"]
    Subscribe --> Control
    Network <-->|"FRAME_REQUEST / OFFER / RETURN / ACK"| Camera
~~~

Control 只提交公共命令并消费结果。Raw API、NetworkFrames 和协议推进继续归 NetworkTask。CameraTask 继续独占实际 Camera 操作及租约归还。验收控制器不读取内部 PCB、帧 Token 或 DMA Descriptor 来推进生命周期。

## 独立 Keil 工程方案

后续经批准实现的生成器从固定提交归档到新的 output 运行目录，使用原 MDK-ARM/h7_mac.uvprojx 的 XML 作为输入。原工程文件保持原字节。生成工程只保留一个 CM7 目标 U1C_UDP_Acceptance_CM7，原 CM4 目标不参与下载流程。CM4 另列冻结基线及校验清单。

| 工程项 | 设计处理 |
| --- | --- |
| 编译器 | 沿用 ARMCC 5.06 update 7 build 960 |
| 芯片、时钟、启动与 HAL | 使用冻结 CM7 原配置及源码 |
| JPEG 宏 | APP_VIDEO_MJPEG_MODE=1 |
| 网络宏 | ETH_NETWORK_SERVICE，APP_NETWORK_BOOT=0 |
| 原 service_tasks.c 独立编译项 | 在生成工程中排除 |
| 验收编译项 | acceptance_control_tasks.c、udp_acceptance_controller.c |
| include path | 原路径保留，增加验收控制器头文件目录 |
| Scatter | 使用冻结的 h7_mac_CM7_custom.sct，不改地址或容量 |
| MPU / DCache / DMA / lwIP | 沿用冻结配置 |
| 原服务优先级与静态栈 | 沿用原 Registry 与任务创建代码 |
| 生成输出 | 独立 output 运行目录，产品输出目录不作验收写入位置 |
| 下载钩子 | 生成工程的 Flash4 清空，移除对旧 program_cm4.ini 的引用 |
| 用户命令 | 生成工程中所有 Before/After Make 的 RunUserProg 关闭，名称为空 |
| 调试初始化 | 验收专用配置只用于符号与 Watch，后续单独审核所有 LOAD 行及目标地址 |

每次 XML 转换需形成结构化差异，只允许上述工程项目及目标名、输出路径、清单中的两个测试编译项发生变化。CM7 原 FileOption、include path、宏、链接和调试适配器设置逐项保留或明确列入差异，不能整文件覆盖原工程。

A0/A1 不生成该 uvprojx，也不运行编译器。后续首次构建仍需授权和独立输入哈希清单。生成 AXF/HEX/MAP 后，需检查 16 B Config / 32 B Mailbox ABI、符号唯一性、内存布局、任务栈和全部下载钩子，再提交待烧录审核。

## 测试专用入口

AppV3_ControlRun 为 static，公开的 ControlTask_Create 与它位于同一生产翻译单元。设计采用测试编译单元包含原 service_tasks.c，并仅在该编译单元局部重命名原 ControlTask_Create，再提供唯一的公开验收创建函数。详见 [接入可行性](A1_CONTROL_TASK_FEASIBILITY.md)。

该方案复用原服务循环、唯一任务创建检查、TCB、事件附着和 3072 B Control 栈。验收 Control 的运行循环保留 BOOT 与启动超时逻辑，增加静态验收状态机和一个业务订阅。新任务和新 FreeRTOS Queue 的数量均为 0。

## 阶段边界

A0 固化提交、工程输入和隔离清单。A1 证明入口和公开 API 顺序在源码层面可行。验收工程实现、编译、链接与运行均留待审核。

H0 可设计为 Camera 保持 READY，先建立 UDP 网络并查询地址、Link 与 ARP 准入。此时帧请求会由原 Camera 拒绝并通过 ACK_CONSUMED 正常结束。该状态的实板表现尚待验证。

H1 若要求板端线上恰好只发送一张 JPEG，现有公开 API 缺少单帧配额与暂停命令，列为独立范围阻塞。PC 接收器 limit=1 的语义须与线上单帧要求分别审核。详见 [状态机与调用顺序](A1_STATE_MACHINE_AND_API.md) 和 [风险报告](A0_A1_RISKS_AND_BLOCKERS.md)。

本轮源码证据及哈希见 [SOURCE_EVIDENCE.json](SOURCE_EVIDENCE.json)，本轮和后续计划文件边界见 [文件清单](A0_A1_FILE_BOUNDARY.md)。
