# 函数注释规范

本规范适用于工程自维护 C 函数的新增和修改。参考 [IPC Service](../../CM7/Service/IPC/ipc_service.c) 的组织和 [Camera 采集实现](../../CM7/Media/Camera/camera_capture.c) 的函数体注释。

- 函数头用简短中文说明整体职责。每个函数体内至少有一条中文 `//` 注释，说明一个实际步骤、约束或这一步的目的。
- 多步骤函数按执行顺序写。参数校验、状态判断、实际操作、成功后的提交或状态更新、错误恢复等步骤出现时，在相关代码前单独说明。复杂分支的内部步骤也要说明。
- 对硬件错误优先级、缓冲区何时可交付、超时适用范围、ISR 与任务边界等容易误解的行为，写清原因或前提。短函数抓住一个关键步骤即可。
- 在代码审查时，顺着函数体的注释检查能否看清主流程、错误路径和状态变化。只有函数头说明、函数体内没有步骤说明，视为未达到本规范。

## Camera 示例

| 函数 | 函数体内应说明的关键步骤 |
| --- | --- |
| `CameraCapture_Process()` | 未初始化直接返回 → 处理遗留错误 → 仅在采集中推进 → 区分 JPEG 单帧、JPEG 连续流和固定长度采集 → 先查硬件错误，再处理数据 → JPEG 连续流解析后再次查 IRQ，避免交付受错误影响的数据 → Snapshot 超时检查 → 错误后停止硬件并收尾。 |
| `CameraCapture_GetFrame()` | 校验输出参数和初始化状态 → 确认 Snapshot 已到 READY → 校验缓冲地址及有效字节范围 → 填写帧描述并返回。 |

关键步骤的写法示例：

```c
// 只有 Snapshot 已完成，才允许交付单帧描述
if (s_capture.mode != CAMERA_CAPTURE_MODE_SNAPSHOT ||
    s_capture.state != CAMERA_CAPTURE_READY)
    return false;

// 校验缓冲区和实际采集长度，避免交付无效图像
if (s_capture.snapshot.framebuffer == NULL ||
    s_capture.snapshot.valid_bytes == 0U ||
    s_capture.snapshot.valid_bytes > s_capture.snapshot.frame_capacity)
{
    return false;
}
```
