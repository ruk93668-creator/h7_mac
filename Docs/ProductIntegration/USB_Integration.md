# USB 产品状态模块

状态：`MODULE_SOFTWARE_READY / INTEGRATION_PENDING / HARDWARE_NOT_RUN`。

输入契约为 `80dba0c5` 的 `Common/IPC/Inc/ipc_product.h` 与 `IPC_Contract.md`。本提交只增加 USB 所有者的本核状态发布、只读接口、CM4 纯显示模型和明确启停意图。共享区、IPC 执行者、Supervisor、任务、Keil 工程和 USB 底层均未修改；整机登记、完整固件构建及实板验收由集成阶段执行。

## 接口与所有权

```c
SysResult_t UsbService_ReadProductStatus(IpcProductUsbStatus_t *status);
SysResult_t ProductUsb_Render(const IpcProductUsbStatus_t *status,
    bool fresh, bool pending, ProductUsbView_t *view);
SysResult_t ProductUsb_MakeEnabledIntent(uint32_t enabled,
    IpcProductCommand_t *intent);
```

`UsbService_ReadProductStatus()` 只在短临界区复制 UsbTask 已提交的 24 字节本核快照，不从 Control 上下文查询 Device/Class，不发送命令或写共享内存。NULL、ISR 和未发布时分别拒绝，失败不改输出，退出恢复原 PRIMASK。初始化成功、生命周期推进和明确命令结果后，由 UsbTask 采样再整体提交；Discard 关闭旧快照的读取资格。只有新增的诊断赋值和发布调用附着在原生命周期上，原启动、退出、帧归还和超时处理继续负责资源。

CM4 渲染器只产生六行、每行 32 字节的 ASCII 文本，不调用 OLED、IPC 或硬件。`fresh` 由唯一 IPC 接收方按 CM4 本地接收时间判断，陈旧快照的全部硬件事实显示 `N/A`。`pending` 只显示 `PENDING`，不会把请求意图显示为已经启停。显示中的 `R` 是实际结果，`F` 是服务首错。

启停 helper 只接受 0/1；产生 `target=USB / operation=SET_ENABLED / argument_words=1`，其余参数和身份清零。唯一客户端随后绑定真实 generation/session/request_id 并提交。helper 不执行 IPC，也不从旧状态推算 TOGGLE。

## 事实来源与有效性

| 字段 | 依据和限制 |
| --- | --- |
| READY | 服务已经初始化且生命周期未处于 FAULT；不表示线缆存在或可跳过 Supervisor 接受新命令 |
| ENABLED | `USB_Device_ReadLinkState().started`，明确区分启动和枚举；未证明停止时不擅自显示关闭 |
| CONNECTED | **无效**。现有链路快照没有 VBUS/物理连接采样，绝不从 started、配置或枚举推断线缆 |
| SESSION_READY | 同次 `USB_Device_ReadLinkState()` 的 configured 返回值，即 started、无 stop_required、设备为 CONFIGURED |
| STREAMING | 当前业务 ACTIVE、configured，并有匹配本服务提交号的 ReaderProof、尚未退休的 frame_owned；状态为 IN_FLIGHT / WAIT_CONFIRM，或 WAIT_SLOT 且已确认 frame_offset 非零 |
| RECOVERING | 尚未终结的显式 RECOVER 命令，或真实 Class 状态为 RECOVERY；异常查询不能解释为“恢复关闭” |
| FAULT / first_fault | 原 USB 硬件生命周期的故障状态和保留首错，状态接口不清除或恢复它们 |
| result | 明确命令结果或运行期故障；当前 Device/Class 的明确错误单独保留，普通等待 BUSY 不伪造成新故障 |
| completed_frames | 仅 Class 状态查询成功时有效，取当前实例实际 EOF 完成计数，不使用旧 hardware.primary 或全局累计数冒充当前计数 |

来源代码：

- `CM7/Platform/USB/usb_device.c:378`、`:389`：同一短临界区的 started、配置及设备结果。
- `CM7/Service/USB/usb_uvc_class.c:396`、`:418`：Class 状态与 can_submit。后者只证明 Commit、Alt1 和空闲准入，不能单独证明正在传输。
- `CM7/Service/USB/usb_uvc_class.c:496`：只有末包完成并成功退休 EOF 读者后才增加当前实例完成计数。
- `CM7/ApplicationV3/Services/USB/usb_service.c:386`、`:423`：真实提交成功后绑定本服务 reader id。
- `CM7/ApplicationV3/Services/USB/usb_service.c:805`、`:885`：所有者采样、完整发布及纯复制读取。

没有活动 Class 时帧计数无效；持有帧但没有匹配 ReaderProof 时 STREAMING 无效。can_submit、历史帧数、枚举成功都不会单独打开 STREAMING。该位刻意表示当前已证明的传输活动，帧间空闲可能显示 IDLE；它不是主机正在显示视频或持续流会话的证明。Device 与 Class 是先后两次有界采样，遇到退休竞争保守拒绝当前传输断言，不宣称整个 USB 硬件在一个不可分割采样点冻结。

## 软件验证

命令：

```text
python Tests/ProductIntegration/USB/run_tests.py --output output/ProductIntegration/USB/run03 --dependencies <现有Unicorn及pyelftools目录>
```

实际 ARMCC5 执行 8 次编译和 2 次链接，均为 **0 Error / 0 Warning**：分别独立编译真实 CM7 service、真实 Cortex-M4 renderer，再以明确 `-O0` / `-O2` 构建并执行专项。没有字符串替换优化参数或修改旧测试入口。

**32 项 × O0/O2 = 64/64 PASS，454 条断言，0 NOT_RUN**。涵盖未发布、NULL、ISR、不改输出、恢复 PRIMASK、getter 不查询硬件、所有者发布限制、started/枚举分离、未知物理连接、准入或历史帧数不能冒充传流、匹配传输及错误 reader、缺失 Class、故障及首错、明确恢复、陈旧渲染、整数边界、明确启停意图。公开 Init/Advance/START 等待真实配置以及 RECOVER 终结路径也执行；没有仅靠手工设置产品快照变量制造成功。

专项隔离了 Device/Class/Mailbox/任务身份和同步端口，真实编译和执行新增的 Service、getter、renderer 与 helper。它证明软件映射、发布边界及公开推进仍可运行，**不证明实际 USB 枚举、视频传输、物理连接或整机调度**。

Git 中保留 `Tests/ProductIntegration/USB/evidence/run03/` 的原始 results、commands、stdout/stderr 同字节副本和原路径映射；依赖文件、AXF、对象、工具和运行库只保留在本机 output，不提交。实际加载的 Python 包与 Unicorn DLL 在执行前后均核对原字节 SHA。原始首轮 run01 仍在 output，最终 source SHA 采用 run03。完整固件、共享区登记、OLED 页面接线和实板状态仍为 `NOT_RUN`。
