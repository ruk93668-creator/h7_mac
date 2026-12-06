# M0 产品来源允许清单

本清单是待审核的来源白名单，不是文件复制/合并授权。生产候选固定 `78278968afafe881f8bda2584c490206ef9a191a`；M0 分支仍以 main `851c1115fe097f7fd2e0bdcaa5f7b3f8c03feb71` 为生产树。

每个路径的原始字节 SHA-256 在 `M0_FILE_CLASSIFICATION.json`。文件内容仍须满足 main 架构、用户风格和注释审核；不能因 PRODUCT_REQUIRED 即跳过整改。

## 直接必要模块（34 路径，后续审核后选择性引入）

| 路径 | 具体处理依据 |
|---|---|
| `CM7/Service/Ethernet/eth_http.c` | 产品所需Ethernet平台/通信/服务实现；依赖、拥有者和回归审核后再选择性引入。 |
| `CM7/Service/Ethernet/eth_http.h` | 产品所需Ethernet平台/通信/服务实现；依赖、拥有者和回归审核后再选择性引入。 |
| `CM7/Service/Ethernet/eth_jpeg_copy.c` | 产品所需Ethernet平台/通信/服务实现；依赖、拥有者和回归审核后再选择性引入。 |
| `CM7/Service/Ethernet/eth_jpeg_copy.h` | 产品所需Ethernet平台/通信/服务实现；依赖、拥有者和回归审核后再选择性引入。 |
| `CM7/Service/Ethernet/eth_mjpeg.c` | 产品所需Ethernet平台/通信/服务实现；依赖、拥有者和回归审核后再选择性引入。 |
| `CM7/Service/Ethernet/eth_mjpeg.h` | 产品所需Ethernet平台/通信/服务实现；依赖、拥有者和回归审核后再选择性引入。 |
| `Platform/Ethernet/arch/bpstruct.h` | 产品所需Ethernet平台/通信/服务实现；依赖、拥有者和回归审核后再选择性引入。 |
| `Platform/Ethernet/arch/cc.h` | 产品所需Ethernet平台/通信/服务实现；依赖、拥有者和回归审核后再选择性引入。 |
| `Platform/Ethernet/arch/epstruct.h` | 产品所需Ethernet平台/通信/服务实现；依赖、拥有者和回归审核后再选择性引入。 |
| `Platform/Ethernet/eth_board.h` | 产品所需Ethernet平台/通信/服务实现；依赖、拥有者和回归审核后再选择性引入。 |
| `Platform/Ethernet/eth_board_stm32h747.c` | 产品所需Ethernet平台/通信/服务实现；依赖、拥有者和回归审核后再选择性引入。 |
| `Platform/Ethernet/eth_dma.c` | 产品所需Ethernet平台/通信/服务实现；依赖、拥有者和回归审核后再选择性引入。 |
| `Platform/Ethernet/eth_dma.h` | 产品所需Ethernet平台/通信/服务实现；依赖、拥有者和回归审核后再选择性引入。 |
| `Platform/Ethernet/eth_execution.c` | 产品所需Ethernet平台/通信/服务实现；依赖、拥有者和回归审核后再选择性引入。 |
| `Platform/Ethernet/eth_execution.h` | 产品所需Ethernet平台/通信/服务实现；依赖、拥有者和回归审核后再选择性引入。 |
| `Platform/Ethernet/eth_lwip_assert.c` | 产品所需Ethernet平台/通信/服务实现；依赖、拥有者和回归审核后再选择性引入。 |
| `Platform/Ethernet/eth_lwip_time.c` | 产品所需Ethernet平台/通信/服务实现；依赖、拥有者和回归审核后再选择性引入。 |
| `Platform/Ethernet/eth_mac.h` | 产品所需Ethernet平台/通信/服务实现；依赖、拥有者和回归审核后再选择性引入。 |
| `Platform/Ethernet/eth_netif.c` | 产品所需Ethernet平台/通信/服务实现；依赖、拥有者和回归审核后再选择性引入。 |
| `Platform/Ethernet/eth_netif.h` | 产品所需Ethernet平台/通信/服务实现；依赖、拥有者和回归审核后再选择性引入。 |
| `Platform/Ethernet/eth_network.c` | 产品所需Ethernet平台/通信/服务实现；依赖、拥有者和回归审核后再选择性引入。 |
| `Platform/Ethernet/eth_network.h` | 产品所需Ethernet平台/通信/服务实现；依赖、拥有者和回归审核后再选择性引入。 |
| `Platform/Ethernet/eth_phy.c` | 产品所需Ethernet平台/通信/服务实现；依赖、拥有者和回归审核后再选择性引入。 |
| `Platform/Ethernet/eth_phy.h` | 产品所需Ethernet平台/通信/服务实现；依赖、拥有者和回归审核后再选择性引入。 |
| `Platform/Ethernet/eth_tcp.c` | 产品所需Ethernet平台/通信/服务实现；依赖、拥有者和回归审核后再选择性引入。 |
| `Platform/Ethernet/eth_tcp.h` | 产品所需Ethernet平台/通信/服务实现；依赖、拥有者和回归审核后再选择性引入。 |
| `Platform/Ethernet/eth_transport.c` | 产品所需Ethernet平台/通信/服务实现；依赖、拥有者和回归审核后再选择性引入。 |
| `Platform/Ethernet/eth_transport.h` | 产品所需Ethernet平台/通信/服务实现；依赖、拥有者和回归审核后再选择性引入。 |
| `Platform/Ethernet/eth_types.h` | 产品所需Ethernet平台/通信/服务实现；依赖、拥有者和回归审核后再选择性引入。 |
| `Platform/Ethernet/eth_udp.c` | 产品所需Ethernet平台/通信/服务实现；依赖、拥有者和回归审核后再选择性引入。 |
| `Platform/Ethernet/eth_udp.h` | 产品所需Ethernet平台/通信/服务实现；依赖、拥有者和回归审核后再选择性引入。 |
| `Platform/Ethernet/eth_udp_tx.c` | 产品所需Ethernet平台/通信/服务实现；依赖、拥有者和回归审核后再选择性引入。 |
| `Platform/Ethernet/eth_udp_tx.h` | 产品所需Ethernet平台/通信/服务实现；依赖、拥有者和回归审核后再选择性引入。 |
| `Platform/Ethernet/lwipopts.h` | 产品所需Ethernet平台/通信/服务实现；依赖、拥有者和回归审核后再选择性引入。 |

## 须适配 main 的配置与内存（5 路径）

| 路径 | 具体处理依据 |
|---|---|
| `.gitignore` | 仅审查必要输出忽略条目；不隐藏历史证据或误忽略必要源码。 |
| `MDK-ARM/h7_mac.uvprojx` | 逐项核对main的Target/Group/File配置，禁止整体覆盖正式工程。 |
| `MDK-ARM/h7_mac_CM7_custom.sct` | 审核新增AXI/DTCM区域与对象选择器；保留原区域并评估默认禁用时的保留开销。 |
| `Platform/Ethernet/eth_memory.c` | 共享MPU Region4/5/6与Cache属性必须明确适配main。 |
| `Platform/Ethernet/eth_memory.h` | 内存窗口校验接口需绑定正式审核的链接与MPU布局。 |

## 必须人工审查的共享行为（18 路径）

| 路径 | 具体处理依据 |
|---|---|
| `CM7/ApplicationV3/Core/app_messages.c` | 公共消息校验和帧租约协议分派，必须保留全部既有消费者契约。 |
| `CM7/ApplicationV3/Core/app_messages.h` | 新增Network双向帧通道，须保持旧通道编号、生产者/消费者身份及消息校验契约。 |
| `CM7/ApplicationV3/Core/app_services.c` | Network服务/任务无条件注册，BOOT屏障、静态栈与优先级影响正式启动。 |
| `CM7/ApplicationV3/Runtime/queue_pool.c` | 公共静态队列预算、Network命令尺寸与终结结果背压。 |
| `CM7/ApplicationV3/Runtime/service_mailbox.c` | 公共类型化邮箱与终结保留机制，必须保持旧Service行为。 |
| `CM7/ApplicationV3/Runtime/service_mailbox.h` | 公共邮箱的类型化命令契约和ABI。 |
| `CM7/ApplicationV3/Services/Camera/camera_service.c` | Ethernet消费者租约/令牌、OFFER时间戳及节奏优化改变共享Camera分派公平性。 |
| `CM7/ApplicationV3/Services/Network/network_frames.c` | 单个JPEG私有缓冲、Camera原租约归还、暂停/恢复与复制/CRC生命周期。 |
| `CM7/ApplicationV3/Services/Network/network_frames.h` | 统一帧视图、时间戳与JPEG私有视图所有权契约。 |
| `CM7/ApplicationV3/Services/Network/network_service.c` | 唯一Raw API拥有者、类型化配置快照、自动故障STOP与重启需产品审核。 |
| `CM7/ApplicationV3/Services/Network/network_service.h` | 公开异步生命周期/类型化配置API；正式Supervisor接入尚未闭合。 |
| `CM7/ApplicationV3/Tasks/service_tasks.c` | 正式Supervisor当前仅经旧0x101启动DHCP+HTTP，缺少已批准的产品UDP模式配置入口。 |
| `CM7/ApplicationV3/Tasks/supervisor.h` | 既有生命周期框架中的Network组件依赖与状态扩展。 |
| `CM7/Core/Src/main.c` | 即使未发送Network START，MPU配置与ETH_NETWORK_SERVICE下DCache路径仍影响原外设。 |
| `CM7/Service/Ethernet/eth_udp_video.c` | 自定义UDP JPEG分片及25FPS有界发送；不是RFC2435 RTP/JPEG。 |
| `CM7/Service/Ethernet/eth_udp_video.h` | 自定义UDP线协议、工作预算与缓冲所有权需明确产品协议选择。 |
| `Common/Inc/runtime_event.h` | 尾部增加NETWORK身份和TARGET_COUNT；审核静态数组预算及IPC线协议保持性。 |
| `Platform/Ethernet/eth_mac.c` | MDIO诊断与超时行为；实测新增66次超时根因仍为NOT_PROVEN。 |

## 第三方依赖

允许来源限定为清单中 191 个 `ThirdParty/lwip/` 路径，保留 COPYING 和 UPSTREAM.md。正式 CM7 候选引用其中 23 个 C 文件，不能将全部头文件/库文件当成全部编译单元。
UPSTREAM.md 标注 2.2.1 / STABLE-2_2_1_RELEASE、上游 commit `77dcd25a72509eb83f72b033d219b1d40cd8eb95` 和 archive SHA `ce0b7461c0ad9602c376f0bf07c5eb7253b48c7bf66f011c6bf3e2a96731c539`。M0 核对的是候选 Git blob，不将此文档声明等同重新下载/逐字节上游认证；后续构建依赖审计保留来源验证。

## 测试及证据的独立选择

120 项 TEST_ONLY 保留独立 E/N/U 回归、PC 接收器、Fixtures、测试 BSP 和测试工程，不能编入产品。979 项 EVIDENCE_ONLY 保留源提交中原始历史，不批量迁入产品提交，不删除。新主线技术文档应基于最终产品配置编写，不能把历史报告中的默认值或 PASS 当作新产品结论。
证据基线 `85353f4` 比生产候选另有 545 个 Docs/Tests 差异，BUSY 控制器软件可在后续测试提交明确按该来源选入，但不能作为生产代码来源或替换正式 ControlTask。

## 产品构建明确排除

- `MDK-ARM/h7_mac_udp_acceptance.uvprojx`、所有验收 ControlTask/Watch 全局量/文件级替换宏；不覆盖正式 Supervisor。
- `Tests/Ethernet/network_board_acceptance.*`、`UdpVideo/Acceptance/`、`e*_main.c`、`board_v1/`、`e6_jpeg_fixtures/`、Mock、性能实验宏。它们保留测试身份，不进入产品 source groups。
- Docs 证据中嵌入的 C/H、HEX、AXF、MAP，以及所有 output 构建产物、本机 RTE 变更、绝对调试路径和依赖运行库。
- `Platform/Ethernet/.clang-format`：不得将其 UseTab 规则作为主线新风格；用户 main 成熟代码是唯一基准。
- 不删除 CM4/OLED/IPC、原 USB/Storage、BSP/Media 文件，不把 V1 测试 BSP 覆盖正式 BSP。

## 正式工程静态核对

`Evidence/M0/KEIL_SEMANTIC_AUDIT.json` 逐层记录 Target/Group/File 选项。CM4 target 语义与 main 相同，50 个活动编译单元；CM7 为 92→135，新增 43，移除 0，重复活动路径和 Tests/Docs 活动源码均 0。
CM7 增加 ETH_NETWORK_SERVICE、三个 include 目录及 linker keep 项；RTE 组件结构相同。XML 换行变化不能当成有效配置变化，也不能用简单文件覆盖解决后续适配。
以上是源配置审计，不是正式编译、链接闭包或 Flash 行为证明。

## 当前实施数量

本轮引入产品源码 **0**、生产整改 **0**、工程配置修改 **0**。全部类别的 automatic_import_authorized 均为 false。

正式 CM4 的既有 AfterMake RunUserProg2=1 但命令为空，在 main/candidate 中相同；不能因结构未变忽略这一构建执行风险。本轮未触发，未来正式构建须记录其实际行为，必要配置整改另行审核，不继承验收工程的本机下载设置。
