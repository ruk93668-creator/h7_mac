# M1 代码风格审核

审核日期：2026-12-05。生产冻结提交：`ed90b85c98eeb0643d7114329d878c80be9e795a`；main：`851c1115fe097f7fd2e0bdcaa5f7b3f8c03feb71`；M0：`e7c4e2904418d652e4972f772b556ae71367b6d4`；功能来源：`78278968afafe881f8bda2584c490206ef9a191a`；注释覆盖来源：`9af62c56e72c528a95b78454b363bbfdf3ad44f0`。下文行号均对应冻结生产源码，不随后续文档提交变化。

审核范围为 M0 的54个自写生产 C/H，加 M1 为修正公共声明新增修改的 `CM7/ApplicationV3/Core/app_services.h`，共55个文件。排除官方 lwIP、HAL/CMSIS、Tests、历史证据中的源码。选择性集成来源见 [SELECTIVE_IMPORT.json](M1_Evidence/SELECTIVE_IMPORT.json)。没有直接合并原开发分支，也未借本报告修改生产代码。

## 基准与结论范围

唯一风格基准是冻结 main 中的成熟 AppV3 Storage/Camera/USB、Mailbox 与 BSP 代码：新模块采用4空格、Allman、模块前缀、`static s_*`私有状态、先校验再改变状态，以及简短中文意图说明。main 原有 Cube/Tab/GBK 区段保持原样，不将局部整改推广至整个仓库。不同层的 `EthResult_t`、lwIP `err_t`、应用 `SysResult_t` 保持真实职责。

本地已完成55文件复审，未据此新发现需修改的具体纯风格缺陷。既有 `eth_*` 导出名及少量兼容类型名有真实测试/调用者契约，本轮保留，不声称已改成 main 的 `Module_Action`，也不增加冗余wrapper。此命名取舍仍需用户亲自认可；本报告不是用户风格批准，更不是合并授权。

## M0条目闭合情况

| M0项 | 冻结候选实际处理 | 结果边界 |
| --- | --- | --- |
| S01 局部UseTab配置 | `Platform/Ethernet/.clang-format`未引入产品文件树；没有对main或第三方执行全局formatter。Tests自己的配置不作为产品标准。 | 源码/产品配置核对完成。 |
| S02 混合缩进 | 17个新增Platform文件的行首Tab转为空格，清单见下表及STYLE_NORMALIZATION。 | 该限定操作有效记号、指令和词间空白模型等价；CM7 JPEG的实际Flash等价已验证；不外推整个M1。 |
| S03 main DCache块 | 新增网络块使用4空格；原Cube/用户Tab和GBK编码保留。DCache启用是功能变化，单独接受内存/构建审计。 | 不能称整个main与基线行为等价。 |
| S04 Transport/MJPEG契约 | config按值复制、callback/context借用及ACK/submitted/frame_end/offset域说明补齐。 | 逐字段已复审，见注释报告。 |
| S05 HTTP测试文案 | `MJPEG test stream`改为`MJPEG stream`。 | 实际字符串/RO-data变化，不能归入纯注释。 |
| S06 快速提交实验接口 | 条件接口和历史实验保留；正式CM7 Target只定义CORE_CM7/USE_HAL_DRIVER/STM32H747xx/USE_PWR_LDO_SUPPLY/APP_VIDEO_MJPEG_MODE=1/ETH_NETWORK_SERVICE，没有ETH_MJPEG_FAST_SEND_TEST。 | 产品/实验宏边界已查；不把接口删改藏入格式提交。 |
| S07 include组织 | eth_http.c、eth_tcp.c、eth_network.c、eth_netif.c自身头优先于eth_execution.h。 | 预处理顺序发生变化，独立于S02等价证明，需实际配置构建。 |
| S08 旧导出命名 | 保留现有eth_*、兼容类型及lwIP要求的sys_now，不机械改名。新增AppV3接口按main命名。 | 接口稳定性决定已明示；用户命名/源码审核仍待完成。 |

## 纯缩进证明和非等价边界

[STYLE_NORMALIZATION.json](M1_Evidence/STYLE_NORMALIZATION.json)覆盖39个自写Platform/Service文件，其中17个实际改变、22个未改变。核对39个after_sha256全部与冻结源码一致；所有记录的 effective_token_text_equal、directives_equal、intertoken_whitespace_semantics_equal 均为true。17个实际改变仅限行首缩进，不能把该证明外推为整个M1或全部55文件等价。

4个C文件include顺序调整以及HTTP alt文案变化单列；Supervisor功能实现、NetworkService准入/恢复标志、app_services.h启动聚合注释修正、main DCache和工程配置也均为实质变更。功能候选782、注释覆盖9af和最终ed90应分别比较，不能用注释来源的等价结论替代最终M1回归。17文件纯缩进的CM7 JPEG前后完整构建已实际比较，源输入差异严格只有该17项且SHA对应格式前后清单；除输出目录外的生成工程配置相同。AXF按物理PT_LOAD、HEX按地址记录得到的Flash字节一致，无缺失地址补填。证据见STYLE_FLASH_INPUT_BOUND.json，Raw未另建格式前镜像，不外推为整个M1功能等价。原始checker两次失败及其原因保留在STYLE_NORMALIZATION的earlier_check_diagnostics中。

## 逐文件结果

“已复审”仅指本地风格检查，不等于功能、并发、硬件或用户认可PASS。源码位置锚定所检查职责或接口，表格覆盖全部55文件。

| 冻结源码位置 | 本地结果 | 实际检查与处理 | 证据分类 |
| --- | --- | --- | --- |
| `CM7/ApplicationV3/Core/app_messages.c:27` | 已复审；未发现新增具体风格缺陷 | App_Messages前缀、私有通道映射及真实错误返回沿用main；Network通道未扩散到底层。 | 保持局部组织/或功能单列 |
| `CM7/ApplicationV3/Core/app_messages.h:47` | 已复审；未发现新增具体风格缺陷 | 保留既有AppMessage_t布局和通道编号，仅追加Network方向；声明与字段顺序一致。 | 保持局部组织/或功能单列 |
| `CM7/ApplicationV3/Core/app_services.c:26` | 已复审；未发现新增具体风格缺陷 | Registry静态记录及Module_Action命名沿用main；NetworkTask栈和登记集中管理。 | 保持局部组织/或功能单列 |
| `CM7/ApplicationV3/Runtime/queue_pool.c:6` | 已复审；未发现新增具体风格缺陷 | 保留原QueuePool_*辅助函数、4空格和既有临界区组织；仅调整必要静态槽预算。 | 保持局部组织/或功能单列 |
| `CM7/ApplicationV3/Runtime/service_mailbox.c:51` | 已复审；未发现新增具体风格缺陷 | 普通入口与Network32B专用入口分开，复用Mailbox_Request；不扩大其他服务命令。 | 保持局部组织/或功能单列 |
| `CM7/ApplicationV3/Runtime/service_mailbox.h:8` | 已复审；未发现新增具体风格缺陷 | 16B旧命令和32B专用命令保持固定宽度字段与ARMCC ABI断言。 | 保持局部组织/或功能单列 |
| `CM7/ApplicationV3/Services/Camera/camera_service.c:103` | 已复审；未发现新增具体风格缺陷 | Network加入原consumer分派，复用CameraFrame_*和原静态transfer，不新增平行借帧实现。 | 保持局部组织/或功能单列 |
| `CM7/ApplicationV3/Services/Network/network_frames.c:46` | 已复审；未发现新增具体风格缺陷 | NetworkFrames_*前缀与私有s_*状态符合main；HTTP adapter共享统一视图而非复制一套帧逻辑。 | 保持局部组织/或功能单列 |
| `CM7/ApplicationV3/Services/Network/network_frames.h:28` | 已复审；未发现新增具体风格缺陷 | 公开统一只读视图及生命周期枚举，固定命名和错误返回，不暴露内部租约对象。 | 保持局部组织/或功能单列 |
| `CM7/ApplicationV3/Services/Network/network_service.c:103` | 已复审；未发现新增具体风格缺陷 | NetworkService_*组织模式分派、配置校验、退休和恢复；M1功能修改单列，不归入格式等价。 | 保持局部组织/或功能单列 |
| `CM7/ApplicationV3/Services/Network/network_service.h:63` | 已复审；未发现新增具体风格缺陷 | 16B配置/32B命令不变；公开纯ValidateConfig和CONTROL准入与Supervisor一致。 | 保持局部组织/或功能单列 |
| `CM7/ApplicationV3/Tasks/service_tasks.c:109` | 已复审；未发现新增具体风格缺陷 | 扩展现有Supervisor，无新框架；AppV3Supervisor_*接口、Allman、私有s_*和静态任务创建保留。 | 保持局部组织/或功能单列 |
| `CM7/ApplicationV3/Tasks/supervisor.h:16` | 已复审；未发现新增具体风格缺陷 | Desired/Active/Pending值快照及状态字段集中声明；旧Set/Recover/Query接口保留。 | 保持局部组织/或功能单列 |
| `CM7/Core/Src/main.c:190` | 已复审；未发现新增具体风格缺陷 | 仅新增网络DCache块采用4空格；原Cube/用户Tab和GBK编码保留，不全局格式化。 | 保持局部组织/或功能单列 |
| `CM7/Service/Ethernet/eth_http.c:1` | 已复审；保留旧API供用户确认 | 自身头优先，解析/事件/轮询以EthHttp_*私有函数组织；保留eth_http_*外部契约。 | 保持局部组织/或功能单列 |
| `CM7/Service/Ethernet/eth_http.h:35` | 已复审；保留旧API供用户确认 | 保留现有公共API和受宏控制实验入口，正式Target未定义FAST_SEND_TEST。 | 保持局部组织/或功能单列 |
| `CM7/Service/Ethernet/eth_jpeg_copy.c:27` | 已复审；保留旧API供用户确认 | 短函数按范围校验、分段复制、标记检查和CRC组织，保留现有接口。 | 保持局部组织/或功能单列 |
| `CM7/Service/Ethernet/eth_jpeg_copy.h:21` | 已复审；保留旧API供用户确认 | 类型和参数围绕一份view，不添加无意义包装；保留eth_jpeg_copy ABI。 | 保持局部组织/或功能单列 |
| `CM7/Service/Ethernet/eth_mjpeg.c:16` | 已复审；保留旧API供用户确认 | EthMjpeg_*辅助函数和阶段分支保留；外部eth_mjpeg_*不机械改名。 | 保持局部组织/或功能单列 |
| `CM7/Service/Ethernet/eth_mjpeg.h:62` | 已复审；保留旧API供用户确认 | 状态、统计、只读帧、计数域排列集中，保留原公开状态布局。 | 保持局部组织/或功能单列 |
| `CM7/Service/Ethernet/eth_udp_video.c:1` | 已复审；保留旧API供用户确认 | UdpVideo_*私有辅助和既有eth_udp_video_*公共API保留；每轮有界推进而非阻塞循环。 | 保持局部组织/或功能单列 |
| `CM7/Service/Ethernet/eth_udp_video.h:27` | 已复审；保留旧API供用户确认 | 协议常量、源接口、统计和生命周期入口分组清晰，不添加RTP接口。 | 保持局部组织/或功能单列 |
| `Common/Inc/runtime_event.h:18` | 已复审；未发现新增具体风格缺陷 | 仅追加NETWORK身份，原顺序和公共RuntimeEvent_*接口保留，不重编码现有GBK。 | 保持局部组织/或功能单列 |
| `Platform/Ethernet/arch/bpstruct.h:1` | 已复审；未发现新增具体风格缺陷 | 保留编译器pragma边界，不强加函数模板或独立include guard。 | 保持局部组织/或功能单列 |
| `Platform/Ethernet/arch/cc.h:1` | 已复审；未发现新增具体风格缺陷 | 保留ARMCC/GCC条件适配和lwIP约定宏，不改官方头文件。 | 保持局部组织/或功能单列 |
| `Platform/Ethernet/arch/epstruct.h:1` | 已复审；未发现新增具体风格缺陷 | 对称恢复打包设置，不制造新抽象。 | 保持局部组织/或功能单列 |
| `Platform/Ethernet/eth_board.h:5` | 已复审；保留旧API供用户确认 | EthBoard_Prepare已符合模块动作命名，接口不泄漏HAL类型。 | 保持局部组织/或功能单列 |
| `Platform/Ethernet/eth_board_stm32h747.c:14` | 已复审；保留旧API供用户确认 | 纯行首缩进规范化；内部声明→公开接口→私有实现组织保留。 | S02纯缩进证据 |
| `Platform/Ethernet/eth_dma.c:30` | 已复审；保留旧API供用户确认 | 纯行首缩进规范化；EthDma_*辅助函数和eth_ring_*接口契约保留。 | S02纯缩进证据 |
| `Platform/Ethernet/eth_dma.h:16` | 已复审；保留旧API供用户确认 | 纯行首缩进规范化；硬件字段宽度/DSL布局和兼容类型名不变。 | S02纯缩进证据 |
| `Platform/Ethernet/eth_execution.c:3` | 已复审；保留旧API供用户确认 | 单个静态绑定和三个短入口，无重复owner包装。 | 保持局部组织/或功能单列 |
| `Platform/Ethernet/eth_execution.h:5` | 已复审；保留旧API供用户确认 | 保留平台不依赖RTOS类型的回调接口。 | 保持局部组织/或功能单列 |
| `Platform/Ethernet/eth_lwip_assert.c:4` | 已复审；保留旧API供用户确认 | 直接复用既有致命错误入口，未另建日志/恢复框架。 | 保持局部组织/或功能单列 |
| `Platform/Ethernet/eth_lwip_time.c:4` | 已复审；保留旧API供用户确认 | 使用lwIP既有sys_now符号，不为命名一致性添加包装。 | 保持局部组织/或功能单列 |
| `Platform/Ethernet/eth_mac.c:120` | 已复审；保留旧API供用户确认 | 纯行首缩进规范化；EthMac_*私有辅助和eth_mac_*外部契约保留。 | S02纯缩进证据 |
| `Platform/Ethernet/eth_mac.h:48` | 已复审；保留旧API供用户确认 | 纯行首缩进规范化；统计/现场/接口分组，兼容类型不机械重命名。 | S02纯缩进证据 |
| `Platform/Ethernet/eth_memory.c:13` | 已复审；保留旧API供用户确认 | 纯行首缩进规范化；编译期容量断言和MPU属性代码保持既有值。 | S02纯缩进证据 |
| `Platform/Ethernet/eth_memory.h:8` | 已复审；保留旧API供用户确认 | 保留唯一DMA内存对象和小型配置/验证接口。 | 保持局部组织/或功能单列 |
| `Platform/Ethernet/eth_netif.c:1` | 已复审；保留旧API供用户确认 | 自身头优先；纯行首缩进规范化，EthNetif_*内部命名保留。 | S02纯缩进证据 |
| `Platform/Ethernet/eth_netif.h:15` | 已复审；保留旧API供用户确认 | 纯行首缩进规范化；上下文结构和公开init/poll保持既有约定。 | S02纯缩进证据 |
| `Platform/Ethernet/eth_network.c:17` | 已复审；保留旧API供用户确认 | 自身头优先；纯行首缩进规范化，不重新命名现有网络接口。 | S02纯缩进证据 |
| `Platform/Ethernet/eth_network.h:89` | 已复审；保留旧API供用户确认 | 纯行首缩进规范化；地址状态与生命周期接口集中。 | S02纯缩进证据 |
| `Platform/Ethernet/eth_phy.c:10` | 已复审；保留旧API供用户确认 | 纯行首缩进规范化；EthPhy_*私有辅助与既有eth_phy_*接口保留。 | S02纯缩进证据 |
| `Platform/Ethernet/eth_phy.h:6` | 已复审；保留旧API供用户确认 | 纯行首缩进规范化；回调类型、PHY结果和原兼容名保留。 | S02纯缩进证据 |
| `Platform/Ethernet/eth_tcp.c:1` | 已复审；保留旧API供用户确认 | 自身头优先；保留EthTcp_*私有函数、应用环和角色/代次封装，未全局改名。 | 保持局部组织/或功能单列 |
| `Platform/Ethernet/eth_tcp.h:77` | 已复审；保留旧API供用户确认 | 公共eth_tcp_* ABI与既有角色/句柄保持，不额外创建别名包装。 | 保持局部组织/或功能单列 |
| `Platform/Ethernet/eth_transport.c:5` | 已复审；保留旧API供用户确认 | 纯行首缩进规范化；保留单实例及EthTransportConfig_t按值配置。 | S02纯缩进证据 |
| `Platform/Ethernet/eth_transport.h:10` | 已复审；保留旧API供用户确认 | 纯行首缩进规范化；S04配置/回调字段含义已补齐。 | S02纯缩进证据 |
| `Platform/Ethernet/eth_types.h:1` | 已复审；保留旧API供用户确认 | 纯行首缩进规范化；结果枚举和既有别名保持ABI，不宣称全部转成新命名。 | S02纯缩进证据 |
| `Platform/Ethernet/eth_udp.c:15` | 已复审；保留旧API供用户确认 | 纯行首缩进规范化；单PCB与EthUdp_*回调保留，不与TX PCB混用。 | S02纯缩进证据 |
| `Platform/Ethernet/eth_udp.h:16` | 已复审；保留旧API供用户确认 | 纯行首缩进规范化；保留接收发送旧接口。 | S02纯缩进证据 |
| `Platform/Ethernet/eth_udp_tx.c:9` | 已复审；保留旧API供用户确认 | 独立TX对象、EthUdpTx_*私有检查和既有eth_udp_tx_*公共接口保留。 | 保持局部组织/或功能单列 |
| `Platform/Ethernet/eth_udp_tx.h:20` | 已复审；保留旧API供用户确认 | 窄接口围绕start/ready/send/stop，无第二套网络生命周期。 | 保持局部组织/或功能单列 |
| `Platform/Ethernet/lwipopts.h:1` | 已复审；保留旧API供用户确认 | 只整理自写配置说明，不重写官方lwIP；NO_SYS与既有静态池预算保留。 | 保持局部组织/或功能单列 |
| `CM7/ApplicationV3/Core/app_services.h:8` | 已复审；未发现新增具体风格缺陷 | M1额外修改的第55个生产文件：返回类型修为const RuntimeEventTarget_t*，与实现相符，不是格式改动。 | 保持局部组织/或功能单列 |

## 保留的审核门与风险

正式注释和命名仍需用户源码检查；不得把GPT独立审核代替用户认可。MDIO新增66次根因NOT_PROVEN、25.673FPS仅100帧短测、H2最终STOP证据待核以及H3/H4/H5未完成和本轮正式产品联合实板未执行，均不因风格整改关闭。构建/回归结果以最终M1专门报告关联的实际输入为准，不在此预先宣称全部PASS。

本地风格复审材料可提交独立审核；总体仍须到 `READY_FOR_USER_CODE_REVIEW` 等待用户认可架构、风格和注释。禁止据此创建合并PR或合并main。
