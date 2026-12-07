#ifndef CM7_BSP_QSPI_H
#define CM7_BSP_QSPI_H

#include "sys_result.h"
#include <stdint.h>

//预期JEDEC标识，由制造商、类型和容量三个字节组合。
#define BSP_QSPI_EXPECTED_ID 0xEF4018UL
//总容量16MiB，也是24位地址空间的排他上界。
#define BSP_QSPI_CAPACITY_BYTES 0x01000000UL
//完整读取事务允许的最大期限，单位为毫秒。
#define BSP_QSPI_MAX_READ_TIMEOUT_MS 60000U
//页编程最大页长，单位为字节，单次页操作不得跨页。
#define BSP_QSPI_PAGE_BYTES 256U
//扇区擦除大小及对齐，单位为字节。
#define BSP_QSPI_SECTOR_BYTES 4096U
//完整编程或擦除事务允许的最大期限，单位为毫秒。
#define BSP_QSPI_MAX_WRITE_TIMEOUT_MS 60000U

//区分单线普通、单线高速和四线输出读取协议。
typedef enum
{
    BSP_QSPI_READ_STANDARD = 0, //03h普通读取，实际串行时钟不得超过50MHz。
    BSP_QSPI_READ_FAST, //0Bh单线高速读取，使用24位地址和8个空周期。
    BSP_QSPI_READ_QUAD_OUTPUT //6Bh四线输出，命令和地址仍为单线。
} BspQspiReadMode_t;

//只读状态寄存器及解码位，不通过该结构改写Flash。
typedef struct
{
    uint32_t sr1; //SR1原始字节。
    uint32_t sr2; //SR2原始字节。
    uint32_t sr3; //SR3原始字节。
    uint32_t busy; //内部编程或擦除进行中。
    uint32_t wel; //写使能锁存状态。
    uint32_t qe; //四线数据输出使能状态。
    uint32_t sus; //内部编程或擦除挂起状态。
} BspQspiStatus_t;

//读取事务的最后执行阶段，用于定位失败位置。
typedef enum
{
    BSP_QSPI_READ_STAGE_IDLE = 0, //尚未开始读取。
    BSP_QSPI_READ_STAGE_CHECK, //校验前置条件和状态。
    BSP_QSPI_READ_STAGE_COMMAND, //发送只读命令。
    BSP_QSPI_READ_STAGE_RECEIVE, //接收并核验完整数据。
    BSP_QSPI_READ_STAGE_COPY, //提交已确认的有效数据。
    BSP_QSPI_READ_STAGE_COMPLETE //完整读取成功。
} BspQspiReadStage_t;

//显式初始化的进度，完整核验后才发布READY。
typedef enum
{
    BSP_QSPI_STAGE_IDLE = 0, //尚未开始初始化。
    BSP_QSPI_STAGE_PREPARE, //准备资源和硬件配置。
    BSP_QSPI_STAGE_HAL, //执行HAL初始化。
    BSP_QSPI_STAGE_COMMAND, //发送JEDEC读取指令。
    BSP_QSPI_STAGE_RECEIVE, //接收JEDEC标识。
    BSP_QSPI_STAGE_VERIFY, //复核标识、配置和执行上下文。
    BSP_QSPI_STAGE_READY //初始化全部成功。
} BspQspiStage_t;

//初始化和读取快照，HAL就绪与计算时钟不代表实板通信已验证。
typedef struct
{
    uint32_t stage; //最后执行阶段。
    uint32_t ready; //初始化完整成功且当前没有锁存故障。
    uint32_t fault; //设备级故障锁存状态。
    uint32_t attempts; //已进入硬件准备的初始化次数。
    uint32_t msp_called; //本次初始化调用MSP的次数。
    SysResult_t prepare_result; //独立硬件准备结果。
    SysResult_t msp_result; //MSP硬件读回核验结果。
    SysResult_t result; //本次操作的主要结果。
    SysResult_t cleanup_result; //首次或本次操作对应的独立清理结果。
    uint32_t hal_status; //最近一次或首错对应的HAL返回值。
    uint32_t hal_error; //操作结束或首错时的HAL错误位。
    uint32_t hal_state; //操作结束或首错时的HAL状态。
    uint32_t kernel_clock_hz; //读回HCLK作为QSPI内核时钟，单位为Hz。
    uint32_t serial_clock_hz; //由内核时钟和分频计算的串行时钟，单位为Hz。
    uint32_t prescaler; //控制器分频值，实际除数为该值加一。
    uint32_t init_timeout_ms; //真实HAL初始化默认超时，单位为毫秒。
    uint32_t elapsed_ms; //完整事务耗时，单位为毫秒。
    uint32_t cleanup_elapsed_ms; //对应清理过程耗时，单位为毫秒。
    uint32_t cr; //控制寄存器快照。
    uint32_t dcr; //设备配置寄存器快照。
    uint32_t sr; //控制器状态快照。
    uint32_t jedec_id; //初始化读取并核验的JEDEC标识。
    uint32_t received_bytes; //JEDEC标识实际接收字节数。
    uint32_t read_mode; //最近读取模式，状态查询使用非数据读取标记。
    uint32_t read_address; //最近读取请求的芯片内部起始偏移。
    uint32_t read_requested; //完整读取请求长度，单位为字节。
    uint32_t read_completed; //已经核验并提交的有效前缀字节数。
    uint32_t read_stage; //最近读取的最后执行阶段。
    uint32_t read_opcode; //最近尝试的只读指令。
    uint32_t read_elapsed_ms; //最近完整读取耗时，单位为毫秒。
    uint32_t read_hal_status; //最近读取HAL返回值。
    uint32_t read_hal_error; //读取结束时的HAL错误位。
    uint32_t read_hal_state; //读取结束时的HAL状态。
    uint32_t read_cr; //读取结束时控制寄存器快照。
    uint32_t read_dcr; //读取结束时设备配置寄存器快照。
    uint32_t read_sr; //读取结束时控制器状态快照。
    uint32_t status_valid_mask; //本次有效SR1、SR2、SR3分别对应位0、1、2。
    SysResult_t read_result; //最近读取的主要结果。
    SysResult_t read_cleanup_result; //读取失败后的独立清理结果。
    uint32_t read_cleanup_elapsed_ms; //读取失败后清理耗时，单位为毫秒。
    BspQspiStatus_t status; //本次读取阶段实际取得的状态快照。
} BspQspiDiagnostics_t;

//编程和擦除共用的事务阶段，不等同于Flash内部操作已完成。
typedef enum
{
    BSP_QSPI_WRITE_CHECK = 0, //检查完整请求和固定授权窗口。
    BSP_QSPI_WRITE_STATUS, //核对写入前设备状态。
    BSP_QSPI_WRITE_PREFLIGHT, //核对完整目标内容或当前备份。
    BSP_QSPI_WRITE_ENABLE, //尝试发送写使能。
    BSP_QSPI_WRITE_WEL, //确认写使能已建立。
    BSP_QSPI_WRITE_COMMAND, //尝试发送编程或擦除指令。
    BSP_QSPI_WRITE_TRANSMIT, //发送页编程数据。
    BSP_QSPI_WRITE_BUSY, //等待内部修改完成。
    BSP_QSPI_WRITE_VERIFY, //逐字节验读修改后的内容。
    BSP_QSPI_WRITE_COMPLETE //完整请求通过验读。
} BspQspiWriteStage_t;

//整次编程或擦除诊断，部分完成与内部完成未知分别记录。
typedef struct
{
    SysResult_t result; //本次操作的主要结果。
    SysResult_t cleanup_result; //首次或本次操作对应的独立清理结果。
    BspQspiWriteStage_t stage; //最后执行阶段。
    uint32_t opcode; //公共请求类型，编程02h或擦除20h。
    uint32_t wire_opcode; //最近实际尝试发送的Flash指令。
    uint32_t address; //完整请求的芯片内部起始偏移。
    uint32_t requested; //完整请求长度，单位为字节。
    uint32_t completed; //已逐字节验读成功的有效前缀字节数。
    uint32_t failed_address; //首个失败偏移，完整成功时为UINT32_MAX。
    uint32_t hal_status; //最近一次或首错对应的HAL返回值。
    uint32_t hal_error; //操作结束或首错时的HAL错误位。
    uint32_t hal_state; //操作结束或首错时的HAL状态。
    uint32_t cr; //控制寄存器快照。
    uint32_t dcr; //设备配置寄存器快照。
    uint32_t sr; //控制器状态快照。
    uint32_t sr1; //SR1原始字节。
    uint32_t sr2; //SR2原始字节。
    uint32_t sr3; //SR3原始字节。
    uint32_t status_valid_mask; //本次有效SR1、SR2、SR3分别对应位0、1、2。
    uint32_t elapsed_ms; //完整事务耗时，单位为毫秒。
    uint32_t cleanup_elapsed_ms; //对应清理过程耗时，单位为毫秒。
    uint32_t fault; //设备级故障锁存状态。
    uint32_t flash_completion_unknown; //修改命令可能已发出且内部完成状态尚未证明。
} BspQspiWriteDiagnostics_t;

//首个故障来源，后续清理和恢复不能覆盖原始错误。
typedef enum
{
    BSP_QSPI_FAULT_NONE = 0, //未记录故障来源。
    BSP_QSPI_FAULT_PREPARE, //资源或硬件准备失败。
    BSP_QSPI_FAULT_HAL_INIT, //HAL初始化阶段失败。
    BSP_QSPI_FAULT_INIT_IDENTIFY, //初始化识别或最终核验失败。
    BSP_QSPI_FAULT_READ, //只读事务失败。
    BSP_QSPI_FAULT_WRITE_PREFLIGHT, //写入前内容核验失败。
    BSP_QSPI_FAULT_WREN, //写使能失败或安全状态未能证明。
    BSP_QSPI_FAULT_MUTATION_COMMAND, //修改命令可能已经发出。
    BSP_QSPI_FAULT_FLASH_PENDING, //内部修改完成状态未确认。
    BSP_QSPI_FAULT_WRITE_VERIFY, //修改后内容验读失败。
    BSP_QSPI_FAULT_CLEANUP //显式资源清理失败。
} BspQspiFaultOrigin_t;

//资源清理进度，必须读回成功后才释放资源。
typedef enum
{
    BSP_QSPI_CLEANUP_NONE = 0, //没有本模块资源或尚未清理。
    BSP_QSPI_CLEANUP_CHECK, //检查上下文及控制器状态。
    BSP_QSPI_CLEANUP_ABORT, //停止MCU侧HAL事务。
    BSP_QSPI_CLEANUP_DEINIT, //关闭HAL控制器状态。
    BSP_QSPI_CLEANUP_PINS, //恢复并读回所属GPIO。
    BSP_QSPI_CLEANUP_MUX, //恢复并读回时钟选择。
    BSP_QSPI_CLEANUP_GATE, //关闭并读回控制器时钟门。
    BSP_QSPI_CLEANUP_COMPLETE //清理完成并归还所有权。
} BspQspiCleanupStage_t;

//显式恢复进度，写风险未解除时拒绝恢复。
typedef enum
{
    BSP_QSPI_RECOVERY_NONE = 0, //尚未尝试恢复。
    BSP_QSPI_RECOVERY_BLOCKED, //写历史风险使恢复被拒绝。
    BSP_QSPI_RECOVERY_TICK, //探测真实Tick前进。
    BSP_QSPI_RECOVERY_CLEANUP, //重新清理并核验资源。
    BSP_QSPI_RECOVERY_INIT, //重新初始化并识别JEDEC。
    BSP_QSPI_RECOVERY_STATUS, //实际核对BUSY、SUS和WEL。
    BSP_QSPI_RECOVERY_READY //全部恢复证明完成。
} BspQspiRecoveryStage_t;

//独立保存首错、清理和显式恢复证据及最后已确认写入范围。
typedef struct
{
    BspQspiFaultOrigin_t fault_origin; //首个故障来源。
    uint32_t fault_stage; //首错对应的初始化、读取或写入阶段。
    uint32_t fault_latched; //获取快照时的设备故障锁存状态。
    SysResult_t primary_result; //首个事务错误，不被清理或恢复结果覆盖。
    SysResult_t cleanup_result; //首次或本次操作对应的独立清理结果。
    SysResult_t last_cleanup_result; //最近一次资源清理结果。
    BspQspiCleanupStage_t cleanup_stage; //首次资源清理停止阶段。
    BspQspiCleanupStage_t last_cleanup_stage; //最近一次资源清理停止阶段。
    uint32_t cleanup_attempted; //是否已保存首次清理结果。
    uint32_t cleanup_hal_status; //首次清理的HAL返回值。
    uint32_t last_cleanup_hal_status; //最近一次清理的HAL返回值。
    uint32_t fault_address; //首错对应的芯片内部偏移。
    uint32_t fault_opcode; //首错对应的最近指令。
    uint32_t hal_status; //最近一次或首错对应的HAL返回值。
    uint32_t hal_error; //操作结束或首错时的HAL错误位。
    uint32_t hal_state; //操作结束或首错时的HAL状态。
    uint32_t flash_completion_unknown; //修改命令可能已发出且内部完成状态尚未证明。
    uint32_t wren_possible; //本次失败公共调用曾尝试写使能。
    uint32_t mutation_possible; //本次失败公共调用曾尝试编程或擦除。
    uint32_t recovery_attempts; //显式恢复调用次数，达到上限后不回绕。
    SysResult_t recovery_result; //最近一次显式恢复结果。
    BspQspiRecoveryStage_t recovery_stage; //最近一次显式恢复停止阶段。
    uint32_t recovery_elapsed_ms; //最近一次显式恢复耗时，单位为毫秒。
    uint32_t controller_idle_verified; //已经读回证明MCU控制器停止。
    uint32_t flash_idle_verified; //已经实际读取并证明Flash空闲且状态安全。
    uint32_t confirmed_write_address; //最近一次已确认写入请求的起始偏移。
    uint32_t confirmed_write_bytes; //该请求逐字节验读成功的前缀长度。
    uint32_t confirmed_write_opcode; //该请求的编程或擦除类型。
} BspQspiFaultDiagnostics_t;

//复制首错、清理和显式恢复诊断，事务占用时返回BUSY。
SysResult_t BSP_QSPI_GetFaultDiagnostics(BspQspiFaultDiagnostics_t *diagnostics);

//只允许 HAL Tick 可运行的普通线程；不注册 Initcall，不创建任务，不写 Flash。
//操作权只保护本核QSPI事务，调用方须与其他任务或CM4的GPIO/RCC重配串行安排。
SysResult_t BSP_QSPI_Init(void);

//释放本模块资源。DeInit 不会清除故障锁存。
SysResult_t BSP_QSPI_DeInit(void);

//仅显式恢复无写风险的锁存故障。写使能或写事务可能发出时仍保留锁存。
SysResult_t BSP_QSPI_Recover(void);

//仅返回已验证的缓存 ID；未 READY 时不修改输出，不再次发送命令。
SysResult_t BSP_QSPI_GetId(uint32_t *jedec_id);

//复制最近一次诊断；操作占用时返回 BUSY，避免读取撕裂状态。
SysResult_t BSP_QSPI_GetDiagnostics(BspQspiDiagnostics_t *diagnostics);

//只读三组状态；失败时不修改 status，诊断 valid_mask 标识本次已取得的原始字节。
SysResult_t BSP_QSPI_ReadStatus(BspQspiStatus_t *status, uint32_t timeout_ms);

//timeout_ms 为整次读取期限（1..60000ms），包括状态检查和所有分段。
//合法参数后 completed 先置零；失败仅 buffer[0..*completed) 已确认有效，后部保持原值。
//buffer/completed 必须为调用者独占、有效且不重叠的可写内存；不允许指向 BSP 私有资源。
//STANDARD 超过50MHz返回 NOT_SUPPORTED，不动态改频；Quad 仅为1-1-4输出。
SysResult_t BSP_QSPI_Read(BspQspiReadMode_t mode, uint32_t address,
    void *buffer, uint32_t size, uint32_t *completed, uint32_t timeout_ms);

//仅编程已擦除的完整请求。诊断中的 completed 是逐页验读通过的字节数。
//源缓冲区与诊断必须有效且互不重叠，操作期间由调用者独占。
SysResult_t BSP_QSPI_Program(uint32_t address, const void *buffer, uint32_t size,
    uint32_t timeout_ms, BspQspiWriteDiagnostics_t *diagnostics);

//仅擦除一个 4 KiB 对齐扇区。backup 必须是当前扇区的完整已保存副本。
//其有效性、独占和不重叠要求与 Program 一致，由调用者保证持久化备份。
SysResult_t BSP_QSPI_EraseSector(uint32_t address, const void *backup, uint32_t backup_size,
    uint32_t timeout_ms, BspQspiWriteDiagnostics_t *diagnostics);

#endif
