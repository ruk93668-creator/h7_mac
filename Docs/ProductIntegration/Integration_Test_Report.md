# 整机产品软件集成记录

主线输入为 `e9f20cfa14f3e226904d0f1db5c5f9803ebd42aa`。独立集成分支保留原页面结构、服务任务、租约、Supervisor 和 IPC V3 状态布局。

| 模块 | 独立软件证据 | 分支输入 |
| --- | --- | --- |
| Camera | JPEG 与 Raw、O0 与 O2，共 140/140、852 条断言 | `8889acee92292544804f8f05747d010534f2edbc` |
| USB | ARMCC5 O0/O2 64/64、454 条断言 | `98965fa309d4e46301a52fd13566a8b36ca5598e` |
| SD | JPEG 与 Raw、O0 与 O2，共 136/136、1,226 条断言。Raw 录像用例不适用 | `56c6b662f6758f5a63790eaff0b222a2e83c0444` |
| Ethernet | O0/O2 96/96、986 条断言，另有 16/16 原网络路径对照 | `cc13b2dacc0cea1b2a1b090e1ba2037d2e3f0c2c` |
| System | 主机 O0/O2 共 10/10、138 条断言。双核 ARMCC 独立编译 0 错误、0 警告 | `3441763fa41b4051d2a77f5e375dd51928cb224c` |
| 配置模型 | 主机 O0/O2 共 26/26、205,854 条断言，两组各覆盖 4,295 个逐字节断电切点 | `7c611950719afe0bcb5a3fd9dcead9dbde7b4359` |
| 产品 IPC | 两个独立 ARMCC 镜像共用模拟共享区，O0/O2 共 32 个步骤，含重连后拒绝旧确认 | `IPC_Pair_Software.json` 及 `IPC_Pair_Session_Software.json` |

Camera 与 USB 首批接线输入 `afaf5839644842833a6075e927e550a492e8c1d3` 对应 `output/S3I/B4836692ea8d9`、`B9e13c422b92b`、`B900803aefcb0` 的 JPEG、Raw、CM4 正式重建。均成功，两个 Map 的产品共享对象均为 `0x38000200`、416 B、UNINIT。完整整合后的正式构建另行绑定最终候选。

整合输入 `af0daeb5e512b1be61f8c00f6f6c1537b72b8bfd` 的三个正式目标均完成编译与链接。CM7 JPEG 与 Raw 的原始 Keil 日志均为 0 错误、0 警告，严格证据封存仍阻塞。Keil 合并双目标的 Network 文件组时把新增 `network_product.o` 放在 `network_frames.o` 后，旧 XML 的 CM7 组顺序相反，核对的 147 个链接对象无缺失或额外对象。修订将两个目标的组顺序统一，新增模块在 CM4 保持禁用。原始证据保留在 `output/S3F/`。

Storage 挂载与录像复用同一所有者，产品入口等待读写模式实际退出后才能切换。录制采用原 `CREATE_NEW`，开始必须观察到匹配的实际文件号，已知卷激活不足以确认录像成功。原 Supervisor 全量接口继续拒绝保留位 16；产品独立入口才允许只读挂载使用该内部组件位。确认框与当前 IPC 会话绑定。Recover 的当前结果与历史首错保留为独立事实。

System 展示从真实登记任务取到的栈水位以及本地 IPC 状态。CPU 百分比和动态堆在现配置下保持未知。QFLASH1 缺少已分配产品槽和持久备份准入，启动按正式编译默认值加载，用户操作只进入 RAM 配置，System Runtime 会显示其存储结果。

真实菜单操作、物理 CM4 单核重启、整机多服务同时运行、实际 Flash 持久化及掉电恢复均为 **NOT_RUN**。上表的软件验证只覆盖各自的测试输入和执行路径。
