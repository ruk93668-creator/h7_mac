# M1 内存与静态资源审计

## 范围与状态

本报告由 `Tests/Ethernet/M1/audit_memory.py` 从实际正式 ARMCC5 MAP、生成工程、构建JSON和冻结Git输入生成。未操作开发板。

- 内存审计：**PASS**。
- 源码核验参考：`728c652715c4037237d2b6f16e3f4838babdf4a8`。
- main基线：`851c1115fe097f7fd2e0bdcaa5f7b3f8c03feb71`。
- 原始逐项证据：`Docs/Ethernet/Integration/M1_Evidence/MEMORY_AUDIT.json`。
- MPU/DCache寄存器读回、并行外设、运行期任务栈水位：**NOT_RUN**。

候选正式构建必须整体PASS。main历史构建的元记录FAIL原样保留；仅在原生exit0、0 Error/0 Warning、AXF/HEX/MAP均新鲜且现算SHA匹配、所有生产输入逐字节匹配851c111、源码清单差异仅含生成BAT时，独立接受其MAP作为增量比较基线。这不把原build FAIL改为PASS。

## 正式构建及取证分层

| 基线/目标 | 原生退出 | Error/Warning | 原build元状态 | 内存检查 | 生产输入Git校验 | BAT元例外 |
|---|---:|---:|---|---|---|---|
| 候选/cm7_jpeg | 0 | 0/0 | PASS | PASS | PASS | False |
| 候选/cm7_raw | 0 | 0/0 | PASS | PASS | PASS | False |
| 候选/cm4 | 0 | 0/0 | PASS | PASS | PASS | False |
| main/cm7_jpeg | 0 | 0/0 | FAIL | PASS | PASS | True |
| main/cm7_raw | 0 | 0/0 | FAIL | PASS | PASS | True |
| main/cm4 | 0 | 0/0 | FAIL | PASS | PASS | True |

所有构建与产物字段保留在JSON，未修改原始result.json。基线BAT变化的逐路径前后SHA：

| main目标 | 变化路径 | before SHA-256 | after SHA-256 |
|---|---|---|---|
| cm7_jpeg | `MDK-ARM/h7_mac_CM4.BAT` | `None` | `4b16d36e00431b5108d87c7fb42655c40411f41b58bc2f9b3f98997b54afb90e` |
| cm7_jpeg | `MDK-ARM/h7_mac_CM7.BAT` | `None` | `70316948132296197ee84fdb64680af9a0304fe5ff90aed368062059cf00ebc2` |
| cm7_raw | `MDK-ARM/h7_mac_CM4.BAT` | `None` | `4b16d36e00431b5108d87c7fb42655c40411f41b58bc2f9b3f98997b54afb90e` |
| cm7_raw | `MDK-ARM/h7_mac_CM7.BAT` | `34f4d28aaf6301c4b0bcfe4f84e04b0f450b689886198207d81c9e35690e2184` | `70316948132296197ee84fdb64680af9a0304fe5ff90aed368062059cf00ebc2` |
| cm4 | `MDK-ARM/h7_mac_CM4.BAT` | `None` | `4b16d36e00431b5108d87c7fb42655c40411f41b58bc2f9b3f98997b54afb90e` |

## 实际地址、容量及剩余空间

区间为左闭右开。MPU窗口与链接已用容量分别列出；未START网络不会撤销这些静态保留。

| 候选目标/Region | 起始 | 已用Bytes | 上限Bytes | 剩余Bytes |
|---|---:|---:|---:|---:|
| cm7_jpeg/RW_IRAM1 | `0x20000000` | 85056 | 131008 | 45952 |
| cm7_jpeg/RW_ETH_MDIO_FAULT | `0x2001FFC0` | 44 | 64 | 20 |
| cm7_jpeg/RW_SDMMC_DMA | `0x24000000` | 32768 | 32768 | 0 |
| cm7_jpeg/RW_ETHERNET_CPU | `0x24010000` | 43232 | 65536 | 22304 |
| cm7_jpeg/RW_NETWORK_JPEG | `0x24020000` | 61440 | 61440 | 0 |
| cm7_jpeg/RW_ETHERNET_DMA | `0x24078000` | 12544 | 32768 | 20224 |
| cm7_jpeg/RW_SHARED | `0x38000000` | 320 | 4096 | 3776 |
| cm7_raw/RW_IRAM1 | `0x20000000` | 85056 | 131008 | 45952 |
| cm7_raw/RW_ETH_MDIO_FAULT | `0x2001FFC0` | 44 | 64 | 20 |
| cm7_raw/RW_SDMMC_DMA | `0x24000000` | 32768 | 32768 | 0 |
| cm7_raw/RW_ETHERNET_CPU | `0x24010000` | 43232 | 65536 | 22304 |
| cm7_raw/RW_NETWORK_JPEG | `0x24020000` | 61440 | 61440 | 0 |
| cm7_raw/RW_ETHERNET_DMA | `0x24078000` | 12544 | 32768 | 20224 |
| cm7_raw/RW_SHARED | `0x38000000` | 320 | 4096 | 3776 |
| cm4/RW_IRAM1 | `0x10000000` | 4432 | 294912 | 290480 |
| cm4/RW_SHARED | `0x38000000` | 320 | 4096 | 3776 |

`s_jpeg`唯一归属`network_frames.o(.network_jpeg)`：`0x24020000`、61440B，容量指完整JPEG。Region6覆盖64KiB，Scatter仅分配60KiB；余4KiB不是本轮可任意复用空间。

`g_eth_dma_memory`：`0x24078000`、12544B。计算为两组4×32B描述符加两组4×1536B数据区；专用DMA窗口32KiB。DMA、lwIP CPU和私有JPEG区互不重叠。

DTCM普通区止于`0x2001FFC0`，顶端64B保留首MDIO故障；实际记录44B，UNINIT。SDMMC保留原32KiB专用AXI IDMA缓冲，IPC保留原4KiB共享窗口。

## MPU、DCache及外设边界

| Region | 起始 | 容量Bytes | 属性 |
|---|---:|---:|---|
| 2 | `0xD0000000` | 8388608 | 不可缓存/共享/禁止执行 |
| 3 | `0x24000000` | 32768 | 不可缓存/共享/禁止执行 |
| 4 | `0x24078000` | 32768 | 不可缓存/共享/禁止执行 |
| 5 | `0x24010000` | 65536 | 可缓存/不共享/禁止执行 |
| 6 | `0x24020000` | 65536 | 可缓存/不共享/禁止执行 |

Region2仍为原8MiB SDRAM，函数有效内容与main一致。Camera JPEG FIFO为512KiB，另有两个8KiB丢弃块，位于既有SDRAM窗口内；这些固定物理缓冲不作为新数组计入MAP RW/ZI。未扩大SDRAM或修改原FIFO所有权算法。

正式CM7定义ETH_NETWORK_SERVICE，因此即使未START，MPU4/5/6仍会配置，Framework完成SDMMC内存准备后仍开启DCache。此为明确静态副作用，不以业务开关为0推导零影响。SDMMC HAL IDMA只使用其不可缓存专用缓冲；USB为PIO且内部DMA禁用；Camera DMA仍使用不可缓存SDRAM；Ethernet DMA不直接读私有JPEG或PBUF。

`eth_memory_valid()`运行时只证明Region4专用DMA地址/属性及覆盖检查；本轮源代码属性核验不冒充全部MPU/DCache实板读回。

## ROM/RAM及增量

| 目标 | 候选RO | main RO | 候选ROM | main ROM | ROM增量 | 候选RW+ZI | main RW+ZI | RAM增量 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| cm7_jpeg | 224004 | 144260 | 224580 | 144632 | 79948 | 235404 | 102256 | 133148 |
| cm7_raw | 224004 | 144260 | 224580 | 144632 | 79948 | 235404 | 102256 | 133148 |
| cm4 | 62052 | 62052 | 62100 | 62100 | 0 | 4752 | 4752 | 0 |

ROM使用MAP的压缩后`Total ROM Size`，RAM使用`RW Data + ZI Data`。不能用Program Size的未压缩RW直接相加替代ROM，也不能把MPU预留上限相加当作已用RAM。具体Code/RO/RW/ZI及Flash load跨度在JSON保留。

## 静态任务、TCB与队列

以下来自候选CM7 JPEG真实符号，Raw使用同一预算并独立校验。

| 任务栈 | Words | Bytes | 优先级 | 实际地址 |
|---|---:|---:|---:|---:|
| s_camera_stack | 1536 | 6144 | 3 | `0x200004E8` |
| s_usb_stack | 2048 | 8192 | 4 | `0x20001CE8` |
| s_storage_stack | 2048 | 8192 | 1 | `0x20003CE8` |
| s_network_stack | 2048 | 8192 | 2 | `0x20005CE8` |
| s_control_stack | 768 | 3072 | 2 | `0x2000AD48` |
| s_ipc_stack | 512 | 2048 | 1 | `0x2000A530` |
| s_idle_stack | 256 | 1024 | 0 | `0x20012DC0` |

全部静态栈：36864B。新增Network栈8192B；原Camera/USB/Storage/Control/IPC/Idle尺寸与优先级均保持，未创建FreeRTOS Timer Task或动态内核堆。

真实ARMCC `StaticTask_t`：76B。公共TCB数组6槽加原IPC专用TCB和Idle TCB，合计608B、8个静态槽；实际创建7个任务含Idle。公共数组的IPC槽沿用原设计未使用，不能把8个分配槽误报为8个活动任务。

静态对象增量（与同配置main MAP逐对象比较）：

| 目标/对象 | main Bytes | 候选Bytes | 增量 |
|---|---:|---:|---:|
| cm7_jpeg/s_task_controls@service_tasks.o | 380 | 456 | 76 |
| cm7_jpeg/s_supervisor@service_tasks.o | 184 | 348 | 164 |
| cm7_jpeg/s_slots@queue_pool.o | 1056 | 1408 | 352 |
| cm7_jpeg/s_messages@queue_pool.o | 1872 | 2496 | 624 |
| cm7_jpeg/s_signals@queue_pool.o | 12 | 16 | 4 |
| cm7_raw/s_task_controls@service_tasks.o | 380 | 456 | 76 |
| cm7_raw/s_supervisor@service_tasks.o | 184 | 348 | 164 |
| cm7_raw/s_slots@queue_pool.o | 1056 | 1408 | 352 |
| cm7_raw/s_messages@queue_pool.o | 1872 | 2496 | 624 |
| cm7_raw/s_signals@queue_pool.o | 12 | 16 | 4 |

队列池增加的固定槽与有效载荷不能按动态可用内存计算；发送背压仍返回BUSY/NO_RESOURCE。静态栈容量校验不等于运行期栈余量验证，硬件高水位与30分钟负载仍NOT_RUN。

## 产物原始SHA-256

| 基线/目标 | 产物 | SHA-256 |
|---|---|---|
| 候选/cm7_jpeg | axf | `67cfe85c98c9f1a6afbae058fed705425c7d72643f65939291a1d60555e90628` |
| 候选/cm7_jpeg | hex | `f24ba3763ed905ba2f8edd789a2f68bca6d16c7f580801351832c71fc8894e8b` |
| 候选/cm7_jpeg | map | `ac8912138bfe93d8dc394c80578804110fc243e1b9ec0ec9d4ce8f6d2960785a` |
| 候选/cm7_raw | axf | `a8b5b328d0626d81663ac9207cc60ace22d338485b8b914cae3f9171fa9428b7` |
| 候选/cm7_raw | hex | `4bfb3bd32dbae69070e74a3f4bad5984ebf159fd6553c62fb6d01c60b98f3c0d` |
| 候选/cm7_raw | map | `ac8912138bfe93d8dc394c80578804110fc243e1b9ec0ec9d4ce8f6d2960785a` |
| 候选/cm4 | axf | `ee1741eaeedbba690cf225d20b3cd35f2669f843c8db5d3de4dff1ab36fa21ff` |
| 候选/cm4 | hex | `bf555747c73c784cde252adc8f43624780e55b7de7857f93cdba17a71b8a5ca7` |
| 候选/cm4 | map | `f0f36078eb1acd364f08fdd7358d963d7408d0e405dabd9fd1f8091f96ef5a8e` |
| main/cm7_jpeg | axf | `0ba7cc7299f79a33d903e881a933de803f460f9419b2928ca9725c70daa8aa57` |
| main/cm7_jpeg | hex | `c981f1ebd61e14864e4a1a433d031363f7a767f427a24c5aca635d9c58fa686b` |
| main/cm7_jpeg | map | `1769da14be8f64a1a381665be76356549c2a9d66e0db6c67b1e8aeb0eece34a4` |
| main/cm7_raw | axf | `c1df499fe27030cf2ae335cbd2b4cbdd13c28b16ef4da822ca913bd3dc580842` |
| main/cm7_raw | hex | `552fe5c5b76f71ad297071a8ff110a2c2475331cfa221a927fb39fe252ed3581` |
| main/cm7_raw | map | `1769da14be8f64a1a381665be76356549c2a9d66e0db6c67b1e8aeb0eece34a4` |
| main/cm4 | axf | `ece9acce4e9ec796ffd8e9625422c4d5a52671f34b9a40cd6838730d18513f32` |
| main/cm4 | hex | `bf555747c73c784cde252adc8f43624780e55b7de7857f93cdba17a71b8a5ca7` |
| main/cm4 | map | `21e6ccc66ec34071c3a773b2f91f0223b7f6e81ed9fc75e1f82725c941d964b2` |

## 重跑与未验证事项

解析器正反向自测：`python -B Tests/Ethernet/M1/audit_memory.py --self-test`，37次断言。

复跑须指定新的JSON输出路径以保留旧失败记录：

```powershell
python -B Tests/Ethernet/M1/audit_memory.py `
  --candidate-root "D:\32\STM32H7\h7_mac_wk\output\ethernet_m1_validation_20261205_02\formal" `
  --main-root "D:\32\STM32H7\h7_mac_wk\output\ethernet_m1_validation_20261205_01\main_formal" `
  --output "Docs/Ethernet/Integration/M1_Evidence/MEMORY_AUDIT_RECHECK_01.json"
```

初次构建因UV4生成BAT进入源码清单而整体FAIL的JSON、原始MAP及初步审计记录均保留。候选最终结果使用新的清洁构建，未覆盖失败记录。

MDIO新增66次超时根因仍NOT_PROVEN；25.673FPS只是100帧短测。本报告不改变H2最终STOP证据核对及H3/H4/H5、正式产品并行实板未完成状态，不批准合并、烧录或开启新的硬件阶段。

## 审计工具初次失败的归档说明

`M1_Evidence/MEMORY_AUDIT_ATTEMPT_01_FAIL.json` 与 `M1_MEMORY_AUDIT_ATTEMPT_01_FAIL.md` 保留首次最终审计的原始FAIL。该失败是工具把先前生成的 `MDK-ARM/h7_mac_CM7.BAT` 误列为需要存在于851c111的生产输入；当时候选三个构建、全部内存布局及产物检查均通过，不是生产源码或固件的内存失败。

修复仅将两个确定的生成路径 `MDK-ARM/h7_mac_CM7.BAT`、`MDK-ARM/h7_mac_CM4.BAT` 从生产Git输入分类中排除，其他路径没有排除。完整before/after SHA、BAT-only差异及基线原build元FAIL仍在本次JSON保留。新增正反向路径断言后自测为37次，最终再次执行全量输入与产物核验得到本报告的新PASS事实；未覆盖旧FAIL，也未把原build元FAIL改为PASS。
