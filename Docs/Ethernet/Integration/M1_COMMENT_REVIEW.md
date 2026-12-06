# M1 中文注释审核

审核日期：2026-12-05。生产冻结提交：`ed90b85c98eeb0643d7114329d878c80be9e795a`；main：`851c1115fe097f7fd2e0bdcaa5f7b3f8c03feb71`；M0：`e7c4e2904418d652e4972f772b556ae71367b6d4`；功能来源：`78278968afafe881f8bda2584c490206ef9a191a`；注释覆盖来源：`9af62c56e72c528a95b78454b363bbfdf3ad44f0`。下文行号均对应冻结生产源码，不随后续文档提交变化。

审核范围为 M0 的54个自写生产 C/H，加 M1 为修正公共声明新增修改的 `CM7/ApplicationV3/Core/app_services.h`，共55个文件。排除官方 lwIP、HAL/CMSIS、Tests、历史证据中的源码。选择性集成来源见 [SELECTIVE_IMPORT.json](M1_Evidence/SELECTIVE_IMPORT.json)。没有直接合并原开发分支，也未借本报告修改生产代码。

## 审核方法与边界

参照 main 成熟生产代码，检查职责、参数有效性、真实返回含义、所有权、异步完成条件、任务/ISR上下文、超时/取消、DMA/Cache/屏障及特殊硬件限制。函数内部重点解释原因和边界，不用注释数量评分，不为自明赋值添加同义说明。ST版权和Cube原注释不重写；第三方lwIP不套用中文模板。

冻结候选关键内部路径已有中文说明，未把“接纳/复制/发送完成/对端收到”混用。生产注释开发编号专项扫描未发现E系列/U1/N5/M0/M1/Step数字阶段标签；稳定协议版本、真实字段名、硬件Region编号仍保留。未将本地扫描等同完整形式化证明或人工最终认可。

## M0注释问题实际整改

| 项目 | 冻结源码证据 | 复审结论 |
| --- | --- | --- |
| C01 开发编号代替职责 | eth_udp_video.c:1说明自定义完整JPEG分片而非RTP；eth_memory.c:40说明Region6 CPU私有JPEG缓存属性，历史开发编号移出生产注释。 | 原歧义已整改。 |
| C02 MPU概括错误 | eth_memory.c:13/18/31/40分别区分DMA Region4非缓存和CPU Region5/6缓存。eth_memory.h:15明确验证函数范围。 | 不再用“全部非缓存”概括，不夸大memory_valid。 |
| C03 main新增英文说明 | main.c:190/325使用简短中文说明Framework/MPU/DCache顺序与CPU/DMA窗口。 | 不重写原ST模板。 |
| C04 恢复仅称Listener | network_service.c:523和network_service.h:44/104改为当前模式端点，HTTP/Echo与UDP门禁区分。 | recovery_successes不是PC收到视频，历史首错不是当前状态。 |
| C05 JPEG标记误述 | eth_jpeg_copy.h:21和.c:64明确只验证已有SOI/EOI并计算CRC，不生成标记，不做完整Marker Parser。 | 复制契约与真实实现一致。 |
| S04 所有权/计数域 | eth_transport.h:16/33说明context借用；eth_mjpeg.h:62起说明累计ACK基准、submitted/frame_end/offset和借用凭据。 | 不把源归还与对端ACK混为一谈。 |

## 新Supervisor与Network契约重点

- `service_tasks.c:254/285/315/355/543/756`：故障回退仅保留已确认其他消费者；START ACK不是端点就绪；Result在Drain时也先判期限；uncertain不直接START；STOP保留真实在途身份。
- `supervisor.h:76`起：Configure是按值Desired更新，SYS_OK仅受理；Static/DHCP和Raw限制明确；Active只在真实独立QUERY后确认。
- `network_service.c:385/407/480/503/563/675`：自动和显式STOP共用退休，保留Pbuf/PCB/Lease/恢复快照及所有者检查；不清状态变量伪造退休。
- `network_frames.h:28/35/48/55`和.c:46：Camera OFFER时间、源事务和唯一AXI私有视图借用分开；8字节读取/DSB理由保留，不修改FIFO/DMA算法。
- `eth_tcp.c/.h`与`eth_mjpeg.c/.h`：应用环同步复制、lwIP接纳、累计ACK、TIME_WAIT退休和源副本归还都是独立事实。
- `eth_udp_video.c:13/254/264`与`eth_udp_tx.h:26`：失败尝试也占预算；ERR_MEM未提交才允许有限重试；发送成功不是PC可靠交付。

## 逐文件结果

逐行位置用于复核关键说明，55文件均单列。无具体新增缺陷不代表已经获得用户认可；轻量编译器适配头不强行增加无意义模板。

| 冻结源码位置 | 本地结果 | 已核对的中文说明和真实契约 |
| --- | --- | --- |
| `CM7/ApplicationV3/Core/app_messages.c:27` | 已复审 | 所有者检查、通道身份、按值消息与帧指针仍由租约保护的内部说明明确；不把通知当交付凭据。 |
| `CM7/ApplicationV3/Core/app_messages.h:47` | 已复审 | command/session/token、Dispatcher帧号及timestamp_ms用途已区分；消息本身不复制SDRAM。 |
| `CM7/ApplicationV3/Core/app_services.c:26` | 已复审 | 32行明确Network静态栈2048 words；87行说明登记/BOOT不启动MAC，初始化只在合法所有者内发布。 |
| `CM7/ApplicationV3/Runtime/queue_pool.c:6` | 已复审 | 静态槽、generation、pin、等待者及ISR权限说明保留；不将队列空间释放等同业务资源归还。 |
| `CM7/ApplicationV3/Runtime/service_mailbox.c:51` | 已复审 | 91/157/180/203行说明值复制、终结预留、背压和旧身份拒绝；不借用调用者配置指针。 |
| `CM7/ApplicationV3/Runtime/service_mailbox.h:8` | 已复审 | 配置载荷、requester、command_id与暂存终结用途明确；旧服务接口契约保留。 |
| `CM7/ApplicationV3/Services/Camera/camera_service.c:103` | 已复审 | 身份匹配、迟到OFFER、归还/RETURN_ACK/CONSUMED与合法Camera所有者说明保留；新增消费者不越过原归还门禁。 |
| `CM7/ApplicationV3/Services/Network/network_frames.c:46` | 已复审 | 8字节SDRAM读取、DSB、独立Camera事务/私有借用及归还重试均有内部意图说明；61,440B副本不能被发送覆盖。 |
| `CM7/ApplicationV3/Services/Network/network_frames.h:28` | 已复审 | 35/48/55行分别说明调用上下文、停止退休、唯一视图及token；offer_ms明确来自Camera OFFER而非伪称采集时刻。 |
| `CM7/ApplicationV3/Services/Network/network_service.c:103` | 已复审 | BeginStop/Stop、Active/Pending/Recovery、唯一Raw上下文和仅一次恢复有解释；523/675行准确区分端点就绪与实例START终结。 |
| `CM7/ApplicationV3/Services/Network/network_service.h:63` | 已复审 | 78/103/118行注明所有者、入队与异步结果、值快照和动态校验；历史first_fault不代表当前永久故障。 |
| `CM7/ApplicationV3/Tasks/service_tasks.c:109` | 已复审 | 254/285/315/355/543/756行解释回退、QUERY就绪、Drain前截止、uncertain与STOP保留身份；默认不自动网络启动。 |
| `CM7/ApplicationV3/Tasks/supervisor.h:16` | 已复审 | 76行起说明Static/DHCP、Raw/Echo/fallback拒绝、BUSY、SYS_OK仅受理与STOP归还；非发送端点就绪不能宣称active。 |
| `CM7/Core/Src/main.c:190` | 已复审 | 190/325行改为简短中文，说明Framework/MPU先后及DMA/CPU窗口；未把DCache启用写成硬件并行已验证。 |
| `CM7/Service/Ethernet/eth_http.c:1` | 已复审 | 79/138/210/297/327/411/455行解释解析边界、旧代次、源归还、截断及TCP复制/退休；产品alt文案已去test。 |
| `CM7/Service/Ethernet/eth_http.h:35` | 已复审 | 35/47/62行区分静态帧表借用、动态source按值复制/context借用和Transport退休；监听异步建立。 |
| `CM7/Service/Ethernet/eth_jpeg_copy.c:27` | 已复审 | 40/48/53/60/64/68行说明减法防溢出、跨尾、源租约、仅验证已有SOI/EOI以及完整长度CRC。 |
| `CM7/Service/Ethernet/eth_jpeg_copy.h:21` | 已复审 | 旧“生成SOI/EOI”误述已修正为验证；23/24行明确每最多8B屏障与调用者保持源租约。 |
| `CM7/Service/Ethernet/eth_mjpeg.c:16` | 已复审 | 55/93/152/185/200/225行说明ACK域、过期时隙、背压偏移、复制入环和归还先于对端确认。 |
| `CM7/Service/Ethernet/eth_mjpeg.h:62` | 已复审 | ack_base/submitted/frame_end/offset/current/borrowed补齐真实计数域、单位和租约说明；104行区分源归还与ACK。 |
| `CM7/Service/Ethernet/eth_udp_video.c:1` | 已复审 | 首行改为自定义完整JPEG分片；13/91/147/227/254/264行说明窗口尝试预算、token归还、期限和ERR_MEM唯一重试。 |
| `CM7/Service/Ethernet/eth_udp_video.h:27` | 已复审 | 完整JPEG/CRC/offer时间/源token说明明确；59/68/72行说明同上下文、wait预算及停止归还；发送不等于PC接收。 |
| `Common/Inc/runtime_event.h:18` | 已复审 | 通知只提示状态、不带帧所有权和常驻context说明沿用；不改成网络专用事件框架。 |
| `Platform/Ethernet/arch/bpstruct.h:1` | 已复审 | 补充与epstruct成对包含和1字节打包职责；两行适配头无需无意义长注释。 |
| `Platform/Ethernet/arch/cc.h:1` | 已复审 | 5/12行说明打包选择和断言路径，普通诊断宏无阻塞输出。 |
| `Platform/Ethernet/arch/epstruct.h:1` | 已复审 | 首行准确解释恢复进入前设置，与bpstruct配对。 |
| `Platform/Ethernet/eth_board.h:5` | 已复审 | 普通任务、既有HAL时基/延时、非MAC/DMA启动及不改时钟树/IRQ优先级的约束明确。 |
| `Platform/Ethernet/eth_board_stm32h747.c:14` | 已复审 | 17/38/55行解释RMII选择、PG9复位及保持既有脉宽；未声称重新测量时序。 |
| `Platform/Ethernet/eth_dma.c:30` | 已复审 | 39/71/83/90行说明范围、重叠、ticket和OWN移交；guard与屏障原因明确，不让上层直接改Descriptor。 |
| `Platform/Ethernet/eth_dma.h:16` | 已复审 | 描述符/内部副本/回调context/发布尾指针各自职责明确，公开复制与退休条件保留。 |
| `Platform/Ethernet/eth_execution.c:3` | 已复审 | 绑定者常驻、只能绑定一次、未绑定正式拒绝与独立单循环边界准确。 |
| `Platform/Ethernet/eth_execution.h:5` | 已复审 | 检查回调不得阻塞/调用Raw；ISR、禁止调度和重复绑定拒绝有明确契约。 |
| `Platform/Ethernet/eth_lwip_assert.c:4` | 已复审 | 说明断言不执行网络恢复，不在致命错误路径制造成功。 |
| `Platform/Ethernet/eth_lwip_time.c:4` | 已复审 | 解释复用平台毫秒及自然回绕，无第二套时钟。 |
| `Platform/Ethernet/eth_mac.c:120` | 已复审 | 31/143/483/529/557/591行说明首故障发布、既有分频、ISR只锁存、双重有界等待和MDIO失败阶段；未掩盖NOT_PROVEN根因。 |
| `Platform/Ethernet/eth_mac.h:48` | 已复审 | IRQ计数不等于帧/丢包，MDIO首次现场和停止证明条件清楚，读取统计不取得资源所有权。 |
| `Platform/Ethernet/eth_memory.c:13` | 已复审 | 13/18/31/40/59/62行明确Region4非缓存、Region5/6 CPU缓存、实际链接读回与RNR保存恢复。 |
| `Platform/Ethernet/eth_memory.h:8` | 已复审 | 11行限定早期配置时机；14/15行明确memory_valid只核DMA契约，不能替代全部CPU窗口和并行实板验证。 |
| `Platform/Ethernet/eth_netif.c:1` | 已复审 | 19/27/34/83/100/121行说明关闭准入、pbuf独立副本和单轮TX/RX预算，不把MAC提交当DMA完成。 |
| `Platform/Ethernet/eth_netif.h:15` | 已复审 | 32/42/43行解释暂存区、netif->state存续、同一Raw上下文及接纳/完成/对端收到的差异。 |
| `Platform/Ethernet/eth_network.c:17` | 已复审 | 17/19/83/107行说明一次全局init、唯一接口、DHCP重试归属；Drain仅退休，不重启MAC。 |
| `Platform/Ethernet/eth_network.h:89` | 已复审 | 89/104/108行说明唯一上下文、drain与全局定时器边界，DHCP租约不靠非零IP猜测。 |
| `Platform/Ethernet/eth_phy.c:10` | 已复审 | 21/36/49/63行说明读ID完整性、非阻塞reset-poll、双读链路及错误快照；不改PHY时序。 |
| `Platform/Ethernet/eth_phy.h:6` | 已复审 | 6/7/35/44行规定MDIO回调有界和串行；区分型号错误、IO失败、reset等待。 |
| `Platform/Ethernet/eth_tcp.c:1` | 已复审 | 15/58/83/117行及发送路径解释失效PCB不可再解引用、pbuf交回、应用环复制/lwIP复制/ACK/TIME_WAIT不同阶段。 |
| `Platform/Ethernet/eth_tcp.h:77` | 已复审 | 77/98行起明确回调借用、同步复制及返回值；尾部停止/退休约束不以统计closed代替PCB释放。 |
| `Platform/Ethernet/eth_transport.c:5` | 已复审 | 7/49/60/80/96/142行说明context借用、停服不重建、地址代次、重试节奏和完整TCP排空。 |
| `Platform/Ethernet/eth_transport.h:10` | 已复审 | 11/16/32/44行区分禁用端口、config复制、callback/arg借用及含TIME_WAIT的退休终结。 |
| `Platform/Ethernet/eth_types.h:1` | 已复审 | 26行起按提交/回收/完成错误/背压/中止/接收/容量不足/OWN错误说明统计，避免误读IRQ。 |
| `Platform/Ethernet/eth_udp.c:15` | 已复审 | 24/47/66/114/123行解释暂存区仅回调有效、所有返回路径归还pbuf、PBUF_RAM副本及内部引用。 |
| `Platform/Ethernet/eth_udp.h:16` | 已复审 | 16/21/25/26行说明借用时限、调用上下文、同步复制及ERR_OK不保证交付。 |
| `Platform/Ethernet/eth_udp_tx.c:9` | 已复审 | 9/29/69/99/109行解释直连单播、临时端口、地址代次及ARP pending完整窗口，不每次重复探测。 |
| `Platform/Ethernet/eth_udp_tx.h:20` | 已复审 | 20/26/27/29/30行明确唯一拥有者、PBUF_RAM同步复制、ERR_MEM未提交、上层先归还私有视图。 |
| `Platform/Ethernet/lwipopts.h:1` | 已复审 | 5/20/37/52/63/76行说明唯一Raw拥有者、DHCP+一个UDP模式、禁IP分片和CPU/DMA内存边界。 |
| `CM7/ApplicationV3/Core/app_services.h:8` | 已复审 | 静态Registry查找不授予任务/硬件写权限；初始化/报告/启动闭环短说明保留。 |

## 等价性与未完成项

9af是54文件注释覆盖来源；最终ed90包含真正的Supervisor/准入/工程功能变化，不能整体宣称纯注释等价。17文件行首缩进的有效记号、预处理指令及词间空白模型证明仅适用于 [STYLE_NORMALIZATION.json](M1_Evidence/STYLE_NORMALIZATION.json)所列操作；4文件include重排及HTTP字符串改变不在纯注释证明内。17文件纯缩进的CM7 JPEG实际Flash装载段比较 **PASS**；完整输入SHA与工程配置绑定见M1_Evidence/STYLE_FLASH_INPUT_BOUND.json。Raw未另建格式前镜像；该证明不覆盖功能、include顺序或字符串变化。本报告没有重新烧录、复位或操作硬件。

用户要求的函数内部说明已围绕边界和原因补齐；是否完全符合用户个人习惯仍必须由用户亲自检查完整源码。架构和功能实际测试报告、历史FAIL、MDIO NOT_PROVEN和未完成硬件阶段继续保留，不被注释整改改写为PASS。完成软件交付后应停止等待独立审核及 `READY_FOR_USER_CODE_REVIEW`，本报告不授予合并main权限。
