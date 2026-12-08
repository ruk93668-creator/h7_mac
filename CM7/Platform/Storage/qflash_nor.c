#include "qflash_nor.h"
#include "bsp_qspi_config_store.h"
#include "platform_time.h"
#include <stddef.h>

//启动时有界检查毫秒Tick确实前进。
#define QFLASH_NOR_TICK_PROBE_LIMIT 1000000U

//芯片几何和BSP超时约束必须保持一致。
typedef char QflashNorGeometryCheck[(QFLASH_NOR_CAPACITY_BYTES == BSP_QSPI_CAPACITY_BYTES &&
    QFLASH_NOR_SECTOR_BYTES == BSP_QSPI_SECTOR_BYTES && QFLASH_NOR_PAGE_BYTES == BSP_QSPI_PAGE_BYTES &&
    QFLASH_NOR_MAX_MS <= BSP_QSPI_MAX_READ_TIMEOUT_MS &&
    QFLASH_NOR_MAX_MS <= BSP_QSPI_MAX_WRITE_TIMEOUT_MS) ? 1 : -1];

//启动结果由CM7早期入口建立，访问时只读取该结果。
static SysResult_t s_bsp_result = SYS_ERR_INVALID_STATE;
static bool s_bsp_opened; //避免隐式重试或清除BSP故障。

static bool QflashNor_Valid(const QflashNor_t *nor, uint32_t address, const void *data,
    uint32_t size, uint32_t budget);
static SysResult_t QflashNor_Result(QflashNorIo_t *io, SysResult_t result, uint32_t expected,
    bool mutation);
static uint32_t QflashNor_BspTick(void *context);
static SysResult_t QflashNor_BspRead(void *context, uint32_t address, void *data, uint32_t size,
    uint32_t budget, QflashNorIo_t *io);

//公共BSP写权限保持关闭，产品端口无修改回调。
static const QflashNor_t s_bsp = {NULL, QflashNor_BspTick, QflashNor_BspRead, NULL, NULL};

//参数与区间在访问硬件前一次核对。
static bool QflashNor_Valid(const QflashNor_t *nor, uint32_t address, const void *data,
    uint32_t size, uint32_t budget)
{
    return nor != NULL && nor->tick != NULL && data != NULL &&
        address < QFLASH_NOR_CAPACITY_BYTES && size != 0U &&
        size <= QFLASH_NOR_CAPACITY_BYTES - address && budget != 0U &&
        budget <= QFLASH_NOR_MAX_MS;
}

//只有完整传输且没有首错、清理错或未知完成才报告成功。
static SysResult_t QflashNor_Result(QflashNorIo_t *io, SysResult_t result, uint32_t expected,
    bool mutation)
{
    if (io->primary_result != SYS_OK)
        return io->primary_result;
    if (result == SYS_OK && io->completed != expected)
    {
        io->completion_unknown = io->completion_unknown || mutation;
        result = SYS_ERR_PROTOCOL;
    }
    if (result == SYS_OK && io->completion_unknown)
        result = SYS_ERR_IO;
    io->primary_result = result;
    return result == SYS_OK ? io->cleanup_result : result;
}

//无符号差在半圈内处理Tick回绕。
uint32_t QflashNor_Remaining(const QflashNor_t *nor, uint32_t started, uint32_t budget)
{
    uint32_t elapsed = nor->tick(nor->context) - started;

    return elapsed < budget ? budget - elapsed : 0U;
}

//转发有界读取并独立保留有效长度和清理结果。
SysResult_t QflashNor_Read(const QflashNor_t *nor, uint32_t address, void *data,
    uint32_t size, uint32_t budget, QflashNorIo_t *io)
{
    SysResult_t result;

    if (io == NULL)
        return SYS_ERR_INVALID_ARG;
    *io = (QflashNorIo_t){0};
    if (!QflashNor_Valid(nor, address, data, size, budget) || nor->read == NULL)
        result = SYS_ERR_INVALID_ARG;
    else
        result = nor->read(nor->context, address, data, size, budget, io);
    return QflashNor_Result(io, result, size, false);
}

//拒绝跨页请求，已授权端口仍须执行擦除态及验读检查。
SysResult_t QflashNor_Program(const QflashNor_t *nor, uint32_t address, const void *data,
    uint32_t size, uint32_t budget, QflashNorIo_t *io)
{
    SysResult_t result;

    if (io == NULL)
        return SYS_ERR_INVALID_ARG;
    *io = (QflashNorIo_t){0};
    if (!QflashNor_Valid(nor, address, data, size, budget) ||
        size > QFLASH_NOR_PAGE_BYTES - address % QFLASH_NOR_PAGE_BYTES)
        result = SYS_ERR_INVALID_ARG;
    else if (nor->program == NULL)
        result = SYS_ERR_NOT_SUPPORTED;
    else
        result = nor->program(nor->context, address, data, size, budget, io);
    return QflashNor_Result(io, result, size, true);
}

//保留BSP当前原件契约，擦除端口不改变持久备份职责。
SysResult_t QflashNor_Erase(const QflashNor_t *nor, uint32_t address, const void *original,
    uint32_t size, uint32_t budget, QflashNorIo_t *io)
{
    SysResult_t result;

    if (io == NULL)
        return SYS_ERR_INVALID_ARG;
    *io = (QflashNorIo_t){0};
    if (!QflashNor_Valid(nor, address, original, size, budget) || size != QFLASH_NOR_SECTOR_BYTES ||
        address % QFLASH_NOR_SECTOR_BYTES != 0U)
        result = SYS_ERR_INVALID_ARG;
    else if (nor->erase == NULL)
        result = SYS_ERR_NOT_SUPPORTED;
    else
        result = nor->erase(nor->context, address, original, size, budget, io);
    return QflashNor_Result(io, result, size, true);
}

//使用与BSP超时一致的TIM6毫秒时基。
static uint32_t QflashNor_BspTick(void *context)
{
    (void)context;
    return Platform_TimeGetMs();
}

//实际读取走0Bh，固定配置下无需变更时钟或QE。
static SysResult_t QflashNor_BspRead(void *context, uint32_t address, void *data, uint32_t size,
    uint32_t budget, QflashNorIo_t *io)
{
    BspQspiDiagnostics_t diagnostics;
    SysResult_t result = s_bsp_result;

    (void)context;
    if (result != SYS_OK)
        return result;
    result = BSP_QSPI_Read(BSP_QSPI_READ_FAST, address, data, size, &io->completed, budget);
    if (result != SYS_OK && BSP_QSPI_GetDiagnostics(&diagnostics) == SYS_OK &&
        diagnostics.read_address == address && diagnostics.read_requested == size &&
        diagnostics.read_result == result)
        io->cleanup_result = diagnostics.read_cleanup_result;
    return result;
}

//CM4释放前串行初始化，失败原样交给配置加载降级。
SysResult_t QflashNor_OpenBsp(void)
{
    uint32_t started;
    uint32_t count;

    if (s_bsp_opened)
        return s_bsp_result;
    s_bsp_opened = true;
    started = Platform_TimeGetMs();
    for (count = 0U; count < QFLASH_NOR_TICK_PROBE_LIMIT; count++)
    {
        if (Platform_TimeGetMs() != started)
        {
            s_bsp_result = BSP_QSPI_Init();
            return s_bsp_result;
        }
    }
    s_bsp_result = SYS_ERR_TIMEOUT;
    return s_bsp_result;
}

//物理端口不接收调用方提供的地址授权或写入策略。
const QflashNor_t *QflashNor_GetBsp(void)
{
    return &s_bsp;
}

#if QFLASH_CONFIG_FIELD_ADMITTED
//转交本次写诊断，部分成功和清理失败单独保留。
static SysResult_t QflashNor_StoreResult(SysResult_t result, const BspQspiWriteDiagnostics_t *diag,
    QflashNorIo_t *io)
{
    io->completed = diag->completed;
    io->primary_result = result;
    io->cleanup_result = diag->cleanup_result;
    io->completion_unknown = diag->flash_completion_unknown != 0U;
    return result;
}

static SysResult_t QflashNor_ConfigProgram(void *context, uint32_t address, const void *data,
    uint32_t size, uint32_t budget, QflashNorIo_t *io)
{
    BspQspiWriteDiagnostics_t diag = {0};
    SysResult_t result = s_bsp_result;

    (void)context;
    if (result == SYS_OK)
        result = BSP_QSPI_ConfigProgram(address, data, size, budget, &diag);
    return QflashNor_StoreResult(result, &diag, io);
}

static SysResult_t QflashNor_ConfigErase(void *context, uint32_t address, const void *original,
    uint32_t size, uint32_t budget, QflashNorIo_t *io)
{
    BspQspiWriteDiagnostics_t diag = {0};
    SysResult_t result = s_bsp_result;

    (void)context;
    if (result == SYS_OK)
        result = BSP_QSPI_ConfigErase(address, original, size, budget, &diag);
    return QflashNor_StoreResult(result, &diag, io);
}
#endif

const QflashNor_t *QflashNor_GetConfigBsp(void)
{
#if QFLASH_CONFIG_FIELD_ADMITTED
    static const QflashNor_t port = {NULL, QflashNor_BspTick, QflashNor_BspRead,
        QflashNor_ConfigProgram, QflashNor_ConfigErase};
    return &port;
#else
    return &s_bsp;
#endif
}
