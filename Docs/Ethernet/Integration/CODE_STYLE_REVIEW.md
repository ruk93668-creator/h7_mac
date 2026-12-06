# M0 代码风格逐文件审核

审计日期：2026-12-05。冻结 main：`851c1115fe097f7fd2e0bdcaa5f7b3f8c03feb71`；生产候选：`78278968afafe881f8bda2584c490206ef9a191a`。所有源码行号均指候选 Git blob，不指 M0 Worktree 当前 main 文件。

本轮只写审计文档，没有格式化、改名、删除生产代码或执行构建/实板测试。结论是整改清单，不能替代用户代码审核。

## 唯一风格基准

采用 main 中现存模块的局部约定：

- `CM7/ApplicationV3/Services/Storage/storage_service.c:1–76`：自身头文件先行；4 空格、Allman 括号；模块私有状态为 `static`；中文注释解释所有权和状态。
- `CM7/ApplicationV3/Services/Camera/camera_service.h:7–38` 与 `Services/USB/usb_service.h:17–37`：`Module_Action` 公共接口、`SysResult_t`，明确入队、借用和终结的区别。
- `CM7/ApplicationV3/Runtime/service_mailbox.c:6–31、57–79`：值类型命令、短中文意图说明、逐层返回真实错误。
- `CM7/Platform/platform_time.c:1–7`：模块前缀函数和直接复用既有时基。
- `CM7/BSP/bsp_sdmmc.c:26–79`：关键静态对象、DMA 与临界行为说明，私有辅助函数使用模块前缀。

main 本身含 Cube 模板、既有 Tab 和历史实验说明；不将它们推广为新模块规范，也不借本轮整改重写无关 main。lwIP 与其他第三方代码不参与风格改写。没有根据注释行数或函数长度单独判错。

## 待处理项

| ID | 等级 / 状态 | 候选源码位置 | 具体问题及影响 | 后续整改内容（本轮未实施） | 合并影响 |
|---|---|---|---|---|---|
| S01 | P2 / NEEDS_FIX | `Platform/Ethernet/.clang-format:2` | `UseTab: Always` 会继续产生与 main 成熟 AppV3/BSP 4 空格不一致的局部格式；不能把此配置当产品统一基准。 | 后续仅对允许清单内自写文件采用 main 局部约定；先审核格式配置，不全局运行 formatter。 | 用户风格审核前关闭。 |
| S02 | P2 / NEEDS_FIX | `eth_transport.c:15–25、36–42`，`eth_udp.c:48–53、89–94`，及逐文件表列出的 Platform 文件 | 新所有者 guard 使用空格，主体仍用 Tab，同一函数中缩进来源混杂。 | 独立纯格式提交；保持 C token 与预处理指令序列一致，逐配置检查有效 Flash 装载代码/数据。 | 用户风格审核前关闭。 |
| S03 | P2 / NEEDS_FIX | `CM7/Core/Src/main.c:189–196` | 新 DCache 代码块与相邻用户块缩进不一致；此处还改变 Cache 启用行为，不能与格式整改混合。 | 功能/架构改动先独立审查；再只调整新增块的局部格式，保持 main 原有区段。 | 需架构审查和用户批准。 |
| S04 | P2 / NEEDS_FIX | `Platform/Ethernet/eth_transport.h:8–16、27–28`；`CM7/Service/Ethernet/eth_mjpeg.h:62–90` | Transport 未明确 config 本身按值复制与 callback/context 借用周期；公开 MJPEG 状态中 ack_base、submitted、frame_end、offset 等缺少对应计数域说明，易把环复制、ACK 和租约归还混为一谈。 | 精简补充真实所有权、单位及模 2^32 计数含义；不为自明统计字段逐行堆注释。 | 用户注释/API 审核前关闭。 |
| S05 | P2 / REVIEW_REQUIRED | `CM7/Service/Ethernet/eth_http.c:47–52` | 产品页面仍显示 `MJPEG test stream`，测试语义进入产品响应。改文案会改变 Flash 常量，不能算 token 等价的纯格式修改。 | 单独产品内容决策，保留历史 E6/E7 Fixture 兼容性；有实际变更时单列行为差异和 HTTP 回归。 | 不得无说明带入产品。 |
| S06 | P2 / REVIEW_REQUIRED | `eth_http.c:40、160、289、316`，`eth_http.h:55`；`eth_tcp.c:431`，`eth_tcp.h:94` | `ETH_MJPEG_FAST_SEND_TEST` 试验 API 与条件字段存在于生产路径，不能因默认宏未定义而忽略构建边界。 | 在产品工程宏清单中证明未启用；保留实验与证据，是否收敛接口由后续人工审核决定。删改条件段是功能范围变化，独立提交。 | 必须有产品/测试配置隔离证据。 |
| S07 | P3 / NEEDS_FIX | `eth_http.c:1–3`，`eth_tcp.c:1–3`，`eth_network.c:1–3`，`eth_netif.c:1–3` | 所有者头文件插在自身模块头文件之前，职责说明夹在 include 之间，与 main 同类文件组织不一致。 | 仅重排自写文件的首部组织，后续检查预处理/编译差异；不能仅凭 token 计数认定 include 重排无行为差异。 | 用户风格审核项。 |
| S08 | P2 / REVIEW_REQUIRED | `Platform/Ethernet/eth_*.h`、`CM7/Service/Ethernet/eth_*.h` 的公共 `eth_*` 名称；`eth_dma.h:105–109`、`eth_mac.h:124–127`、`eth_phy.h:50–53` | 自写导出函数采用 snake_case，main 同层成熟接口常用 `Module_Action`；还保留小写兼容类型别名。既有独立测试依赖这些 API，不能机械全局改名或加一层无意义 wrapper。 | 逐 API 明确“保留既有契约”或适配 main 的人工决定；若改名，按接口变更提交并更新真实调用者，不混入纯格式提交。 | 命名统一仍待用户决定，不声称已合格。 |

平台 `EthResult_t`、lwIP `err_t`、应用 `SysResult_t` 各自有职责，不能为了表面统一全部改为同一返回类型。AppV3 的所有者、邮箱背压和首错传播必须保留。没有发现仅凭风格即可证明需要删除的重复实现；NetworkFrames 的 HTTP adapter 是共享统一帧视图的必要适配，不能作为“重复封装”直接移除。

## 完整覆盖清单

本地完整 Git 比较得到 **54 个新增/修改生产 C/H**；排除 `Tests/`、`Docs/` 中保存的 C/H 与 `ThirdParty/`。其中 **17 个 Platform C/H** 存在行首 Tab，表中 S02 的清单完整列出这些文件。`CM7/Core/Src/main.c` 的既有 Tab 不算新增问题；S03 只针对候选新增块。表中“未发现”仅指本次风格检查，不代表功能、并发、内存或实板 PASS。

| 文件 | 候选行数 | 逐文件结果 | 对应项 / 处理 |
|---|---:|---|---|
| `CM7/ApplicationV3/Core/app_messages.c` | 183 | 本轮未发现新增风格项 | 保留现有局部约定 |
| `CM7/ApplicationV3/Core/app_messages.h` | 82 | 本轮未发现新增风格项 | 保留现有局部约定 |
| `CM7/ApplicationV3/Core/app_services.c` | 287 | 本轮未发现新增风格项 | 保留现有局部约定 |
| `CM7/ApplicationV3/Runtime/queue_pool.c` | 344 | 本轮未发现新增风格项 | 保留现有局部约定 |
| `CM7/ApplicationV3/Runtime/service_mailbox.c` | 282 | 本轮未发现新增风格项 | 保留现有局部约定 |
| `CM7/ApplicationV3/Runtime/service_mailbox.h` | 102 | 本轮未发现新增风格项 | 保留现有局部约定 |
| `CM7/ApplicationV3/Services/Camera/camera_service.c` | 675 | 本轮未发现新增风格项 | 保留现有局部约定 |
| `CM7/ApplicationV3/Services/Network/network_frames.c` | 342 | 本轮未发现新增风格项 | 保留现有局部约定 |
| `CM7/ApplicationV3/Services/Network/network_frames.h` | 59 | 本轮未发现新增风格项 | 保留现有局部约定 |
| `CM7/ApplicationV3/Services/Network/network_service.c` | 776 | NEEDS_FIX / REVIEW_REQUIRED | C04 |
| `CM7/ApplicationV3/Services/Network/network_service.h` | 118 | NEEDS_FIX / REVIEW_REQUIRED | C04 |
| `CM7/ApplicationV3/Tasks/service_tasks.c` | 581 | 本轮未发现新增风格项 | 保留现有局部约定 |
| `CM7/ApplicationV3/Tasks/supervisor.h` | 53 | 本轮未发现新增风格项 | 保留现有局部约定 |
| `CM7/Core/Src/main.c` | 362 | NEEDS_FIX / REVIEW_REQUIRED | S03、C03 |
| `CM7/Service/Ethernet/eth_http.c` | 444 | NEEDS_FIX / REVIEW_REQUIRED | S05、S06、S07 |
| `CM7/Service/Ethernet/eth_http.h` | 71 | NEEDS_FIX / REVIEW_REQUIRED | S06 |
| `CM7/Service/Ethernet/eth_jpeg_copy.c` | 67 | 本轮未发现新增风格项 | 保留现有局部约定 |
| `CM7/Service/Ethernet/eth_jpeg_copy.h` | 28 | NEEDS_FIX / REVIEW_REQUIRED | C05 |
| `CM7/Service/Ethernet/eth_mjpeg.c` | 209 | 本轮未发现新增风格项 | 保留现有局部约定 |
| `CM7/Service/Ethernet/eth_mjpeg.h` | 116 | NEEDS_FIX / REVIEW_REQUIRED | S04 |
| `CM7/Service/Ethernet/eth_udp_video.c` | 309 | NEEDS_FIX / REVIEW_REQUIRED | C01 |
| `CM7/Service/Ethernet/eth_udp_video.h` | 74 | 本轮未发现新增风格项 | 保留现有局部约定 |
| `Common/Inc/runtime_event.h` | 46 | 本轮未发现新增风格项 | 保留现有局部约定 |
| `Platform/Ethernet/arch/bpstruct.h` | 2 | 本轮未发现新增风格项 | 保留现有局部约定 |
| `Platform/Ethernet/arch/cc.h` | 15 | 本轮未发现新增风格项 | 保留现有局部约定 |
| `Platform/Ethernet/arch/epstruct.h` | 1 | 本轮未发现新增风格项 | 保留现有局部约定 |
| `Platform/Ethernet/eth_board.h` | 9 | NEEDS_FIX / REVIEW_REQUIRED | S08 |
| `Platform/Ethernet/eth_board_stm32h747.c` | 55 | NEEDS_FIX / REVIEW_REQUIRED | S02 |
| `Platform/Ethernet/eth_dma.c` | 246 | NEEDS_FIX / REVIEW_REQUIRED | S02 |
| `Platform/Ethernet/eth_dma.h` | 111 | NEEDS_FIX / REVIEW_REQUIRED | S02、S08 |
| `Platform/Ethernet/eth_execution.c` | 33 | 本轮未发现新增风格项 | 保留现有局部约定 |
| `Platform/Ethernet/eth_execution.h` | 16 | NEEDS_FIX / REVIEW_REQUIRED | S08 |
| `Platform/Ethernet/eth_lwip_assert.c` | 11 | 本轮未发现新增风格项 | 保留现有局部约定 |
| `Platform/Ethernet/eth_lwip_time.c` | 8 | 本轮未发现新增风格项 | 保留现有局部约定 |
| `Platform/Ethernet/eth_mac.c` | 668 | NEEDS_FIX / REVIEW_REQUIRED | S02 |
| `Platform/Ethernet/eth_mac.h` | 129 | NEEDS_FIX / REVIEW_REQUIRED | S02、S08 |
| `Platform/Ethernet/eth_memory.c` | 95 | NEEDS_FIX / REVIEW_REQUIRED | S02、C01、C02 |
| `Platform/Ethernet/eth_memory.h` | 14 | NEEDS_FIX / REVIEW_REQUIRED | S08 |
| `Platform/Ethernet/eth_netif.c` | 129 | NEEDS_FIX / REVIEW_REQUIRED | S02、S07 |
| `Platform/Ethernet/eth_netif.h` | 45 | NEEDS_FIX / REVIEW_REQUIRED | S02、S08 |
| `Platform/Ethernet/eth_network.c` | 387 | NEEDS_FIX / REVIEW_REQUIRED | S02、S07 |
| `Platform/Ethernet/eth_network.h` | 103 | NEEDS_FIX / REVIEW_REQUIRED | S02、S08 |
| `Platform/Ethernet/eth_phy.c` | 76 | NEEDS_FIX / REVIEW_REQUIRED | S02 |
| `Platform/Ethernet/eth_phy.h` | 55 | NEEDS_FIX / REVIEW_REQUIRED | S02、S08 |
| `Platform/Ethernet/eth_tcp.c` | 572 | NEEDS_FIX / REVIEW_REQUIRED | S06、S07 |
| `Platform/Ethernet/eth_tcp.h` | 124 | NEEDS_FIX / REVIEW_REQUIRED | S06、S08 |
| `Platform/Ethernet/eth_transport.c` | 156 | NEEDS_FIX / REVIEW_REQUIRED | S02 |
| `Platform/Ethernet/eth_transport.h` | 41 | NEEDS_FIX / REVIEW_REQUIRED | S04、S08 |
| `Platform/Ethernet/eth_types.h` | 50 | NEEDS_FIX / REVIEW_REQUIRED | S02、S08 |
| `Platform/Ethernet/eth_udp.c` | 136 | NEEDS_FIX / REVIEW_REQUIRED | S02 |
| `Platform/Ethernet/eth_udp.h` | 27 | NEEDS_FIX / REVIEW_REQUIRED | S02、S08 |
| `Platform/Ethernet/eth_udp_tx.c` | 171 | 本轮未发现新增风格项 | 保留现有局部约定 |
| `Platform/Ethernet/eth_udp_tx.h` | 33 | NEEDS_FIX / REVIEW_REQUIRED | S08 |
| `Platform/Ethernet/lwipopts.h` | 74 | NEEDS_FIX / REVIEW_REQUIRED | S08 |

## 验证边界

- 使用 `git diff main candidate -- *.c *.h` 本地全量枚举，不依赖 API 文件数。读取每个 Git blob 的原始内容。
- `main.c` 与 `Common/Inc/runtime_event.h` 按原始 GB18030 字节读取；其余本清单按 UTF-8 读取。终端编码显示异常未作为源码损坏问题。
- 本轮生产源码变更为 0；C token / 预处理指令等价验证、编译产物装载段对比均为 **NOT_RUN（M0 无整改）**。后续纯格式/注释提交必须真正执行；不能用“注释修改”名义跳过验证。
- 包含声明/结构/回调/错误路径的源码审阅，不构成逻辑正确性证明；架构与风险另见 `ARCHITECTURE_REVIEW.md`、`M0_RISK_REGISTER.md`。
- 以上整改内容均为待办，**已执行整改：无**。未达到 `READY_FOR_USER_CODE_REVIEW`，更不能据此合并 main。
