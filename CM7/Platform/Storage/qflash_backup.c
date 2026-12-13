#include "qflash_backup.h"
#include <stddef.h>
#include <string.h>

//上下文身份只用于防止重复初始化，不能代替固定调用者授权。
#define QFLASH_BACKUP_SIGNATURE 0x51464231UL
//持久记录版本，不认识的版本直接停止追加。
#define QFLASH_BACKUP_VERSION 1U
//页内CRC字段偏移，计算时该四字节按零处理。
#define QFLASH_BACKUP_CRC_OFFSET 48U
//描述、提交、意图和终结共六页，其余描述扇区必须保持FF。
#define QFLASH_BACKUP_USED_PAGES 6U
//低候选区边界只用于拒绝越界，不选择或分配任何实际子池。
#define QFLASH_BACKUP_LOW_START 0x00200000UL
#define QFLASH_BACKUP_LOW_END 0x00800000UL
//高候选区与低区隔离，中间旧Boot窗口始终禁止使用。
#define QFLASH_BACKUP_HIGH_START 0x00F00000UL
#define QFLASH_BACKUP_HIGH_END 0x00FFB000UL

//固定页类型即协议中的页序号，禁止改变已编程页用途。
typedef enum
{
    QFLASH_BACKUP_HEADER = 0,
    QFLASH_BACKUP_COMMIT,
    QFLASH_BACKUP_INTENT,
    QFLASH_BACKUP_INTENT_COMMIT,
    QFLASH_BACKUP_DONE,
    QFLASH_BACKUP_DONE_COMMIT
} QflashBackupPage_t;

//每页均绑定版本、卷、序号、目标和原件摘要，Magic区分提交边界。
static const uint8_t s_page_magic[QFLASH_BACKUP_USED_PAGES][8] =
{
    {'Q', 'F', 'B', 'H', '0', '0', '0', '1'},
    {'Q', 'F', 'B', 'C', '0', '0', '0', '1'},
    {'Q', 'F', 'B', 'I', '0', '0', '0', '1'},
    {'Q', 'F', 'B', 'J', '0', '0', '0', '1'},
    {'Q', 'F', 'B', 'D', '0', '0', '0', '1'},
    {'Q', 'F', 'B', 'E', '0', '0', '0', '1'}
};

static void QflashBackup_Write32(uint8_t *buffer, uint32_t value);
static uint32_t QflashBackup_Read32(const uint8_t *buffer);
static uint32_t QflashBackup_CrcUpdate(uint32_t crc, const uint8_t *data, uint32_t size);
static bool QflashBackup_Erased(const uint8_t *data, uint32_t size);
static bool QflashBackup_Inside(uint32_t start, uint32_t bytes, uint32_t low, uint32_t high);
static bool QflashBackup_Overlap(const void *left, uint32_t left_size,
    const void *right, uint32_t right_size);
static void QflashBackup_Result(QflashNorIo_t *io, SysResult_t result);
static SysResult_t QflashBackup_Observe(QflashNorIo_t *io, const QflashNorIo_t *step,
    SysResult_t result, uint32_t bytes);
static SysResult_t QflashBackup_Block(QflashBackup_t *ctx, QflashNorIo_t *io,
    SysResult_t result);
static SysResult_t QflashBackup_Read(QflashBackup_t *ctx, uint32_t address,
    void *buffer, uint32_t bytes, uint32_t started, uint32_t budget, QflashNorIo_t *io);
static SysResult_t QflashBackup_Program(QflashBackup_t *ctx, uint32_t address,
    const void *buffer, uint32_t started, uint32_t budget, QflashNorIo_t *io);
static uint32_t QflashBackup_Address(const QflashBackup_t *ctx);
static void QflashBackup_MakePage(QflashBackup_t *ctx, QflashBackupPage_t page);
static SysResult_t QflashBackup_Metadata(QflashBackup_t *ctx, uint32_t pages);
static SysResult_t QflashBackup_Data(QflashBackup_t *ctx, uint32_t address,
    const uint8_t *expected, uint32_t *crc, bool *erased,
    uint32_t started, uint32_t budget, QflashNorIo_t *io);
static SysResult_t QflashBackup_Scan(QflashBackup_t *ctx, uint32_t started,
    uint32_t budget, QflashNorIo_t *io);
static SysResult_t QflashBackup_WritePage(QflashBackup_t *ctx, QflashBackupPage_t page,
    uint32_t started, uint32_t budget, QflashNorIo_t *io);
static SysResult_t QflashBackup_CheckActive(QflashBackup_t *ctx, uint32_t pages,
    uint32_t started, uint32_t budget, QflashNorIo_t *io);
static SysResult_t QflashBackup_Enter(QflashBackup_t *ctx, uint32_t budget,
    QflashNorIo_t *io);

//固定小端编码，禁止把含填充的C结构体直接写入Flash。
static void QflashBackup_Write32(uint8_t *buffer, uint32_t value)
{
    buffer[0] = (uint8_t)value;
    buffer[1] = (uint8_t)(value >> 8U);
    buffer[2] = (uint8_t)(value >> 16U);
    buffer[3] = (uint8_t)(value >> 24U);
}

//仅从已经完整读回的固定字段解析整数。
static uint32_t QflashBackup_Read32(const uint8_t *buffer)
{
    return (uint32_t)buffer[0] | ((uint32_t)buffer[1] << 8U) |
        ((uint32_t)buffer[2] << 16U) | ((uint32_t)buffer[3] << 24U);
}

//CRC32/ISO-HDLC原始累加器，入口FFFFFFFF、结束取反。
static uint32_t QflashBackup_CrcUpdate(uint32_t crc, const uint8_t *data, uint32_t size)
{
    uint32_t i;
    uint32_t bit;

    for (i = 0U; i < size; ++i)
    {
        crc ^= data[i];
        for (bit = 0U; bit < 8U; ++bit)
            crc = (crc >> 1U) ^ ((crc & 1U) != 0U ? 0xEDB88320UL : 0U);
    }
    return crc;
}

//只有完整读取的全FF字节才能成为尚未使用的空间。
static bool QflashBackup_Erased(const uint8_t *data, uint32_t size)
{
    uint32_t i;

    for (i = 0U; i < size; ++i)
        if (data[i] != 0xFFU)
            return false;
    return true;
}

//减法检查避免start+bytes溢出，也禁止跨两个候选区拼接。
static bool QflashBackup_Inside(uint32_t start, uint32_t bytes, uint32_t low, uint32_t high)
{
    return start >= low && start < high && bytes <= high - start;
}

//保护上下文、源原件和独立诊断，不能在清零输出时覆盖输入。
static bool QflashBackup_Overlap(const void *left, uint32_t left_size,
    const void *right, uint32_t right_size)
{
    uintptr_t a = (uintptr_t)left;
    uintptr_t b = (uintptr_t)right;

    if (a > UINTPTR_MAX - left_size || b > UINTPTR_MAX - right_size)
        return true;
    return a < b + right_size && b < a + left_size;
}

//首错保留，不能用清理结果或后续错误覆盖最初原因。
static void QflashBackup_Result(QflashNorIo_t *io, SysResult_t result)
{
    if (result != SYS_OK && result != io->cleanup_result && io->primary_result == SYS_OK)
        io->primary_result = result;
}

//即使端口返回成功，短传输、清理错误或未知完成也不能放行。
static SysResult_t QflashBackup_Observe(QflashNorIo_t *io, const QflashNorIo_t *step,
    SysResult_t result, uint32_t bytes)
{
    if (io->cleanup_result == SYS_OK && step->cleanup_result != SYS_OK)
        io->cleanup_result = step->cleanup_result;
    io->completion_unknown = io->completion_unknown || step->completion_unknown;
    if (step->primary_result != SYS_OK)
    {
        if (io->primary_result == SYS_OK)
            io->primary_result = step->primary_result;
        if (result == SYS_OK)
            result = step->primary_result;
    }
    if (result == SYS_OK && step->completed != bytes)
        result = SYS_ERR_PROTOCOL;
    if (result == SYS_OK && step->cleanup_result != SYS_OK)
        result = step->cleanup_result;
    if (result == SYS_OK && step->completion_unknown)
        result = SYS_ERR_IO;
    QflashBackup_Result(io, result);
    return result;
}

//任一历史或I/O错误都停止追加，原页不擦除、不重写。
static SysResult_t QflashBackup_Block(QflashBackup_t *ctx, QflashNorIo_t *io,
    SysResult_t result)
{
    QflashBackup_Result(io, result);
    if (!ctx->blocked)
        ctx->first_error = *io;
    ctx->blocked = true;
    return result;
}

//每次物理读取只获得整次调用剩余期限，完成后还要检查期限。
static SysResult_t QflashBackup_Read(QflashBackup_t *ctx, uint32_t address,
    void *buffer, uint32_t bytes, uint32_t started, uint32_t budget, QflashNorIo_t *io)
{
    QflashNorIo_t step = {0};
    uint32_t remaining = QflashNor_Remaining(&ctx->nor, started, budget);
    SysResult_t result;

    if (remaining == 0U)
    {
        QflashBackup_Result(io, SYS_ERR_TIMEOUT);
        return SYS_ERR_TIMEOUT;
    }
    result = QflashNor_Read(&ctx->nor, address, buffer, bytes, remaining, &step);
    result = QflashBackup_Observe(io, &step, result, bytes);
    if (result == SYS_OK && QflashNor_Remaining(&ctx->nor, started, budget) == 0U)
    {
        result = SYS_ERR_TIMEOUT;
        QflashBackup_Result(io, result);
    }
    return result;
}

//只编程一个256B页并从独立缓冲验读，本模块没有任何擦除调用。
static SysResult_t QflashBackup_Program(QflashBackup_t *ctx, uint32_t address,
    const void *buffer, uint32_t started, uint32_t budget, QflashNorIo_t *io)
{
    QflashNorIo_t step = {0};
    uint32_t remaining = QflashNor_Remaining(&ctx->nor, started, budget);
    SysResult_t result;

    if (remaining == 0U)
    {
        QflashBackup_Result(io, SYS_ERR_TIMEOUT);
        return SYS_ERR_TIMEOUT;
    }
    result = QflashNor_Program(&ctx->nor, address, buffer, QFLASH_NOR_PAGE_BYTES,
        remaining, &step);
    result = QflashBackup_Observe(io, &step, result, QFLASH_NOR_PAGE_BYTES);
    if (result == SYS_OK && QflashNor_Remaining(&ctx->nor, started, budget) == 0U)
    {
        result = SYS_ERR_TIMEOUT;
        QflashBackup_Result(io, result);
    }
    if (result == SYS_OK)
        result = QflashBackup_Read(ctx, address, ctx->verify, QFLASH_NOR_PAGE_BYTES,
            started, budget, io);
    if (result == SYS_OK && memcmp(ctx->verify, buffer, QFLASH_NOR_PAGE_BYTES) != 0)
    {
        result = SYS_ERR_PROTOCOL;
        QflashBackup_Result(io, result);
    }
    return result;
}

//地址只从固定子池和已扫描确认的记录序号推导。
static uint32_t QflashBackup_Address(const QflashBackup_t *ctx)
{
    return ctx->pool.start + ctx->active_record * QFLASH_BACKUP_RECORD_BYTES;
}

//页协议为8B Magic及小端u32：8版本、12类型、16卷、20一基序号、24目标、
//28原件4096B、32数据CRC、36描述CRC、40前序页CRC、44记录8192B、48本页CRC。
//页内52..255始终FF；页CRC覆盖完整256B，其中48..51按零计算。
//描述页的36/40均为零；其他页绑定描述，提交页分别引用其前序内容页。
static void QflashBackup_MakePage(QflashBackup_t *ctx, QflashBackupPage_t page)
{
    uint32_t reference = 0U;
    uint32_t crc;

    memset(ctx->page, 0xFF, sizeof(ctx->page));
    memcpy(ctx->page, s_page_magic[page], sizeof(s_page_magic[page]));
    QflashBackup_Write32(ctx->page + 8U, QFLASH_BACKUP_VERSION);
    QflashBackup_Write32(ctx->page + 12U, (uint32_t)page);
    QflashBackup_Write32(ctx->page + 16U, ctx->pool.volume_id);
    QflashBackup_Write32(ctx->page + 20U, ctx->active_record + 1U);
    QflashBackup_Write32(ctx->page + 24U, ctx->target);
    QflashBackup_Write32(ctx->page + 28U, QFLASH_NOR_SECTOR_BYTES);
    QflashBackup_Write32(ctx->page + 32U, ctx->data_crc);
    QflashBackup_Write32(ctx->page + 36U,
        page == QFLASH_BACKUP_HEADER ? 0U : ctx->header_crc);
    if (page == QFLASH_BACKUP_COMMIT || page == QFLASH_BACKUP_INTENT)
        reference = ctx->header_crc;
    else if (page == QFLASH_BACKUP_INTENT_COMMIT || page == QFLASH_BACKUP_DONE)
        reference = ctx->intent_crc;
    else if (page == QFLASH_BACKUP_DONE_COMMIT)
        reference = ctx->done_crc;
    QflashBackup_Write32(ctx->page + 40U, reference);
    QflashBackup_Write32(ctx->page + 44U, QFLASH_BACKUP_RECORD_BYTES);
    QflashBackup_Write32(ctx->page + QFLASH_BACKUP_CRC_OFFSET, 0U);
    crc = ~QflashBackup_CrcUpdate(UINT32_MAX, ctx->page, sizeof(ctx->page));
    QflashBackup_Write32(ctx->page + QFLASH_BACKUP_CRC_OFFSET, crc);
    if (page == QFLASH_BACKUP_HEADER)
        ctx->header_crc = crc;
    else if (page == QFLASH_BACKUP_INTENT)
        ctx->intent_crc = crc;
    else if (page == QFLASH_BACKUP_DONE)
        ctx->done_crc = crc;
}

//逐字节重建所有已提交页，剩余页严格全FF，拒绝未知字段和部分提交。
static SysResult_t QflashBackup_Metadata(QflashBackup_t *ctx, uint32_t pages)
{
    uint32_t i;

    for (i = 0U; i < pages; ++i)
    {
        QflashBackup_MakePage(ctx, (QflashBackupPage_t)i);
        if (memcmp(ctx->metadata + i * QFLASH_NOR_PAGE_BYTES,
            ctx->page, QFLASH_NOR_PAGE_BYTES) != 0)
            return SYS_ERR_PROTOCOL;
    }
    return QflashBackup_Erased(ctx->metadata + pages * QFLASH_NOR_PAGE_BYTES,
        QFLASH_NOR_SECTOR_BYTES - pages * QFLASH_NOR_PAGE_BYTES) ? SYS_OK : SYS_ERR_PROTOCOL;
}

//完整读取4096B数据，可与独占源原件逐字节比较，不能只检查摘要或首个页面。
static SysResult_t QflashBackup_Data(QflashBackup_t *ctx, uint32_t address,
    const uint8_t *expected, uint32_t *crc, bool *erased,
    uint32_t started, uint32_t budget, QflashNorIo_t *io)
{
    uint32_t offset;
    uint32_t value = UINT32_MAX;
    bool blank = true;
    SysResult_t result;

    for (offset = 0U; offset < QFLASH_NOR_SECTOR_BYTES; offset += QFLASH_NOR_PAGE_BYTES)
    {
        result = QflashBackup_Read(ctx, address + offset, ctx->verify,
            QFLASH_NOR_PAGE_BYTES, started, budget, io);
        if (result != SYS_OK)
            return result;
        if (expected != NULL && memcmp(ctx->verify, expected + offset, QFLASH_NOR_PAGE_BYTES) != 0)
            return SYS_ERR_PROTOCOL;
        value = QflashBackup_CrcUpdate(value, ctx->verify, QFLASH_NOR_PAGE_BYTES);
        if (!QflashBackup_Erased(ctx->verify, QFLASH_NOR_PAGE_BYTES))
            blank = false;
    }
    if (crc != NULL)
        *crc = ~value;
    if (erased != NULL)
        *erased = blank;
    if (QflashNor_Remaining(&ctx->nor, started, budget) == 0U)
    {
        QflashBackup_Result(io, SYS_ERR_TIMEOUT);
        return SYS_ERR_TIMEOUT;
    }
    return SYS_OK;
}

//全池必须是完整DONE前缀加完整空白后缀，空洞、未决和破损记录均不跳过。
static SysResult_t QflashBackup_Scan(QflashBackup_t *ctx, uint32_t started,
    uint32_t budget, QflashNorIo_t *io)
{
    uint32_t count = ctx->pool.bytes / QFLASH_BACKUP_RECORD_BYTES;
    uint32_t first_free = count;
    uint32_t record;
    uint32_t crc = 0U;
    bool data_erased = false;
    bool metadata_erased;
    SysResult_t result;

    //从池首依次检查每条记录的元数据和备份数据，共用调用者的超时预算。
    for (record = 0U; record < count; ++record)
    {
        ctx->active_record = record;
        result = QflashBackup_Read(ctx, QflashBackup_Address(ctx), ctx->metadata,
            QFLASH_NOR_SECTOR_BYTES, started, budget, io);
        if (result != SYS_OK)
            return result;
        metadata_erased = QflashBackup_Erased(ctx->metadata, sizeof(ctx->metadata));
        result = QflashBackup_Data(ctx, QflashBackup_Address(ctx) + QFLASH_NOR_SECTOR_BYTES,
            NULL, &crc, &data_erased, started, budget, io);
        if (result != SYS_OK)
            return result;
        //只有两部分都处于擦除态才算空槽，保留遇到的首个空槽位置。
        if (metadata_erased && data_erased)
        {
            if (first_free == count)
                first_free = record;
            continue;
        }
        //空槽之后再次发现非空记录表示日志不连续，禁止在该池中追加。
        if (first_free != count)
            return SYS_ERR_PROTOCOL;
        //核对备份目标、数据 CRC 和元数据记录，任何一项损坏都终止扫描。
        ctx->target = QflashBackup_Read32(ctx->metadata + 24U);
        ctx->data_crc = QflashBackup_Read32(ctx->metadata + 32U);
        if ((ctx->target != QFLASH_CONFIG_A && ctx->target != QFLASH_CONFIG_B) ||
            ctx->data_crc != crc)
            return SYS_ERR_PROTOCOL;
        result = QflashBackup_Metadata(ctx, QFLASH_BACKUP_USED_PAGES);
        if (result != SYS_OK)
            return result;
    }
    //全池扫描完成后才确定可追加位置，池满时通知调用者。
    ctx->next_record = first_free;
    return first_free == count ? SYS_ERR_NO_RESOURCE : SYS_OK;
}

//描述、提交、INTENT和DONE分别只写各自空白页，不在原页上补位。
static SysResult_t QflashBackup_WritePage(QflashBackup_t *ctx, QflashBackupPage_t page,
    uint32_t started, uint32_t budget, QflashNorIo_t *io)
{
    QflashBackup_MakePage(ctx, page);
    return QflashBackup_Program(ctx, QflashBackup_Address(ctx) +
        (uint32_t)page * QFLASH_NOR_PAGE_BYTES, ctx->page, started, budget, io);
}

//以本次不可变身份检查整个描述扇区及完整原件，不能仅检查最后一个标志。
static SysResult_t QflashBackup_CheckActive(QflashBackup_t *ctx, uint32_t pages,
    uint32_t started, uint32_t budget, QflashNorIo_t *io)
{
    uint32_t crc = 0U;
    SysResult_t result = QflashBackup_Read(ctx, QflashBackup_Address(ctx), ctx->metadata,
        QFLASH_NOR_SECTOR_BYTES, started, budget, io);

    if (result == SYS_OK)
        result = QflashBackup_Metadata(ctx, pages);
    if (result == SYS_OK)
    {
        result = QflashBackup_Data(ctx, QflashBackup_Address(ctx) + QFLASH_NOR_SECTOR_BYTES,
            NULL, &crc, NULL, started, budget, io);
        if (result == SYS_OK && crc != ctx->data_crc)
            result = SYS_ERR_PROTOCOL;
    }
    return result;
}

//只验证独立诊断和调用状态，失败不清除既有未决或首错。
static SysResult_t QflashBackup_Enter(QflashBackup_t *ctx, uint32_t budget,
    QflashNorIo_t *io)
{
    if (ctx == NULL || io == NULL ||
        QflashBackup_Overlap(ctx, sizeof(*ctx), io, sizeof(*io)))
        return SYS_ERR_INVALID_ARG;
    memset(io, 0, sizeof(*io));
    if (ctx->signature != QFLASH_BACKUP_SIGNATURE || budget == 0U || budget > QFLASH_NOR_MAX_MS)
    {
        QflashBackup_Result(io, SYS_ERR_INVALID_ARG);
        return SYS_ERR_INVALID_ARG;
    }
    if (ctx->busy)
    {
        QflashBackup_Result(io, SYS_ERR_BUSY);
        return SYS_ERR_BUSY;
    }
    if (ctx->blocked)
    {
        *io = ctx->first_error;
        QflashBackup_Result(io, SYS_ERR_INVALID_STATE);
        return SYS_ERR_INVALID_STATE;
    }
    return SYS_OK;
}

//这里只校验子池形状和固定端口，既不扫描设备也不创建格式。
SysResult_t QflashBackup_Init(QflashBackup_t *ctx, const QflashNor_t *nor,
    const QflashBackupPool_t *pool)
{
    if (ctx == NULL || nor == NULL || pool == NULL || nor->tick == NULL ||
        nor->read == NULL || nor->program == NULL || pool->volume_id == 0U ||
        pool->bytes == 0U || (pool->start % QFLASH_NOR_SECTOR_BYTES) != 0U ||
        (pool->bytes % QFLASH_BACKUP_RECORD_BYTES) != 0U ||
        (!QflashBackup_Inside(pool->start, pool->bytes, QFLASH_BACKUP_LOW_START,
          QFLASH_BACKUP_LOW_END) && !QflashBackup_Inside(pool->start, pool->bytes,
          QFLASH_BACKUP_HIGH_START, QFLASH_BACKUP_HIGH_END)) ||
        QflashBackup_Overlap(ctx, sizeof(*ctx), nor, sizeof(*nor)) ||
        QflashBackup_Overlap(ctx, sizeof(*ctx), pool, sizeof(*pool)))
        return SYS_ERR_INVALID_ARG;
    if (ctx->signature == QFLASH_BACKUP_SIGNATURE)
        return SYS_ERR_ALREADY_EXISTS;
    memset(ctx, 0, sizeof(*ctx));
    ctx->nor = *nor;
    ctx->pool = *pool;
    ctx->signature = QFLASH_BACKUP_SIGNATURE;
    return SYS_OK;
}

//独立保存完整原件和INTENT，成功前调用者不得发送任何目标修改命令。
SysResult_t QflashBackup_Begin(QflashBackup_t *ctx, uint32_t target,
    const void *original, uint32_t budget, QflashNorIo_t *io)
{
    const uint8_t *source = (const uint8_t *)original;
    uint32_t started;
    uint32_t offset;
    uint32_t crc = 0U;
    SysResult_t result;

    if (original == NULL || ctx == NULL || io == NULL ||
        (target != QFLASH_CONFIG_A && target != QFLASH_CONFIG_B) ||
        QflashBackup_Overlap(original, QFLASH_NOR_SECTOR_BYTES, ctx, sizeof(*ctx)) ||
        QflashBackup_Overlap(original, QFLASH_NOR_SECTOR_BYTES, io, sizeof(*io)))
    {
        if (io != NULL && (ctx == NULL ||
            !QflashBackup_Overlap(ctx, sizeof(*ctx), io, sizeof(*io))) &&
            (original == NULL || !QflashBackup_Overlap(original, QFLASH_NOR_SECTOR_BYTES,
             io, sizeof(*io))))
        {
            memset(io, 0, sizeof(*io));
            QflashBackup_Result(io, SYS_ERR_INVALID_ARG);
        }
        return SYS_ERR_INVALID_ARG;
    }
    result = QflashBackup_Enter(ctx, budget, io);
    if (result != SYS_OK)
        return result;
    if (ctx->active)
    {
        QflashBackup_Result(io, SYS_ERR_INVALID_STATE);
        return SYS_ERR_INVALID_STATE;
    }
    ctx->busy = true;
    started = ctx->nor.tick(ctx->nor.context);
    result = QflashBackup_Scan(ctx, started, budget, io);
    if (result == SYS_ERR_NO_RESOURCE)
    {
        QflashBackup_Result(io, result);
        ctx->busy = false;
        return result;
    }
    if (result == SYS_OK)
        result = QflashBackup_Data(ctx, target, source, &crc, NULL, started, budget, io);
    if (result == SYS_OK)
    {
        ctx->active_record = ctx->next_record;
        ctx->target = target;
        ctx->data_crc = crc;
        ctx->header_crc = 0U;
        ctx->intent_crc = 0U;
        ctx->done_crc = 0U;
        ctx->active = true;
        ctx->finish_attempted = false;
        //先写可识别描述声明占用，再保存数据；任何中断都不能把非空记录当作空闲。
        result = QflashBackup_WritePage(ctx, QFLASH_BACKUP_HEADER, started, budget, io);
    }
    for (offset = 0U; result == SYS_OK && offset < QFLASH_NOR_SECTOR_BYTES;
        offset += QFLASH_NOR_PAGE_BYTES)
        result = QflashBackup_Program(ctx, QflashBackup_Address(ctx) +
            QFLASH_NOR_SECTOR_BYTES + offset, source + offset, started, budget, io);
    if (result == SYS_OK)
        result = QflashBackup_Data(ctx, QflashBackup_Address(ctx) + QFLASH_NOR_SECTOR_BYTES,
            source, &crc, NULL, started, budget, io);
    if (result == SYS_OK && crc != ctx->data_crc)
        result = SYS_ERR_PROTOCOL;
    if (result == SYS_OK)
    {
        io->completed = QFLASH_NOR_SECTOR_BYTES;
        result = QflashBackup_WritePage(ctx, QFLASH_BACKUP_COMMIT, started, budget, io);
    }
    if (result == SYS_OK)
        result = QflashBackup_CheckActive(ctx, 2U, started, budget, io);
    if (result == SYS_OK)
        result = QflashBackup_WritePage(ctx, QFLASH_BACKUP_INTENT, started, budget, io);
    if (result == SYS_OK)
        result = QflashBackup_WritePage(ctx, QFLASH_BACKUP_INTENT_COMMIT, started, budget, io);
    if (result == SYS_OK)
        result = QflashBackup_CheckActive(ctx, 4U, started, budget, io);
    if (result == SYS_OK && QflashNor_Remaining(&ctx->nor, started, budget) == 0U)
        result = SYS_ERR_TIMEOUT;
    if (result != SYS_OK)
        result = QflashBackup_Block(ctx, io, result);
    ctx->busy = false;
    return result;
}

//新目标整槽由固定调用者验读成功后，才允许一次性追加DONE及其独立提交。
SysResult_t QflashBackup_Finish(QflashBackup_t *ctx, uint32_t budget, QflashNorIo_t *io)
{
    uint32_t started;
    SysResult_t result = QflashBackup_Enter(ctx, budget, io);

    if (result != SYS_OK)
        return result;
    if (!ctx->active || ctx->finish_attempted)
    {
        QflashBackup_Result(io, SYS_ERR_INVALID_STATE);
        return SYS_ERR_INVALID_STATE;
    }
    ctx->busy = true;
    ctx->finish_attempted = true;
    started = ctx->nor.tick(ctx->nor.context);
    result = QflashBackup_CheckActive(ctx, 4U, started, budget, io);
    if (result == SYS_OK)
        result = QflashBackup_WritePage(ctx, QFLASH_BACKUP_DONE, started, budget, io);
    if (result == SYS_OK)
        result = QflashBackup_WritePage(ctx, QFLASH_BACKUP_DONE_COMMIT, started, budget, io);
    if (result == SYS_OK)
        result = QflashBackup_CheckActive(ctx, QFLASH_BACKUP_USED_PAGES, started, budget, io);
    if (result == SYS_OK && QflashNor_Remaining(&ctx->nor, started, budget) == 0U)
        result = SYS_ERR_TIMEOUT;
    if (result == SYS_OK)
    {
        ctx->active = false;
        ctx->next_record = ctx->active_record + 1U;
    }
    else
        result = QflashBackup_Block(ctx, io, result);
    ctx->busy = false;
    return result;
}
