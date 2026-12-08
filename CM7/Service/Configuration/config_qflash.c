#include "config_qflash.h"
#include <string.h>

//配置线格式必须与NOR扇区和独立提交页对应。
typedef char ConfigQflashGeometryCheck[(CONFIG_SLOT_BYTES == QFLASH_NOR_SECTOR_BYTES &&
    CONFIG_BODY_BYTES <= QFLASH_NOR_PAGE_BYTES && CONFIG_COMMIT_OFFSET == QFLASH_NOR_PAGE_BYTES &&
    CONFIG_COMMIT_BYTES <= QFLASH_NOR_PAGE_BYTES) ? 1 : -1];

//两个逻辑槽只映射到已保留的独立配置扇区。
static const uint32_t s_slots[] = {QFLASH_CONFIG_A, QFLASH_CONFIG_B};

static uint32_t ConfigQflash_Tick(void *context);
static bool ConfigQflash_Valid(uint32_t slot, uint32_t offset, const void *data,
    uint32_t size, uint32_t budget);
static SysResult_t ConfigQflash_Result(ConfigIoResult_t *io, const QflashNorIo_t *nor_io,
    SysResult_t result);
static bool ConfigQflash_Verified(const ConfigQflash_t *storage,
    const uint8_t *image, bool committed);
static SysResult_t ConfigQflash_Read(void *context, uint32_t slot, uint32_t offset,
    void *data, uint32_t size, uint32_t budget, ConfigIoResult_t *io);
static SysResult_t ConfigQflash_Erase(void *context, uint32_t slot, const void *original,
    uint32_t size, uint32_t budget, ConfigIoResult_t *io);
static SysResult_t ConfigQflash_Program(void *context, uint32_t slot, uint32_t offset,
    const void *data, uint32_t size, uint32_t budget, ConfigIoResult_t *io);

//配置和底层访问使用同一毫秒时间源。
static uint32_t ConfigQflash_Tick(void *context)
{
    const ConfigQflash_t *storage = context;

    return storage->nor.tick(storage->nor.context);
}

//先检查逻辑槽和减法边界，拒绝跨槽及溢出请求。
static bool ConfigQflash_Valid(uint32_t slot, uint32_t offset, const void *data,
    uint32_t size, uint32_t budget)
{
    return slot < sizeof(s_slots) / sizeof(s_slots[0]) && offset < CONFIG_SLOT_BYTES &&
        data != NULL && size != 0U && size <= CONFIG_SLOT_BYTES - offset &&
        budget != 0U && budget <= CONFIG_MAX_BUDGET_MS;
}

//只报告配置目标的确认字节数，备份写入量独立于目标。
static SysResult_t ConfigQflash_Result(ConfigIoResult_t *io, const QflashNorIo_t *nor_io,
    SysResult_t result)
{
    io->completed = nor_io->completed;
    io->primary_result = nor_io->primary_result;
    if (result != SYS_OK && io->primary_result == SYS_OK && nor_io->cleanup_result == SYS_OK)
        io->primary_result = result;
    io->cleanup_result = nor_io->cleanup_result;
    io->completion_unknown = nor_io->completion_unknown;
    return result;
}

//终结备份前确认整扇区与原始编程字节一致，并验证有效记录。
static bool ConfigQflash_Verified(const ConfigQflash_t *storage,
    const uint8_t *image, bool committed)
{
    ConfigSlotInfo_t info;
    uint32_t at;

    if (memcmp(image, storage->body, CONFIG_BODY_BYTES) != 0)
        return false;
    for (at = CONFIG_BODY_BYTES; at < CONFIG_SLOT_BYTES; at++)
    {
        if (committed && at >= CONFIG_COMMIT_OFFSET && at < CONFIG_COMMIT_OFFSET + CONFIG_COMMIT_BYTES)
        {
            if (image[at] != storage->commit[at - CONFIG_COMMIT_OFFSET])
                return false;
        }
        else if (image[at] != 0xFFU)
            return false;
    }
    return !committed || (Config_DecodeSlot(image, &info) == SYS_OK && info.state == CONFIG_SLOT_VALID);
}

//写事务只在完整验读成功后推进，未决记录允许只读诊断。
static SysResult_t ConfigQflash_Read(void *context, uint32_t slot, uint32_t offset,
    void *data, uint32_t size, uint32_t budget, ConfigIoResult_t *io)
{
    ConfigQflash_t *storage = context;
    QflashNorIo_t nor_io = {0};
    uint32_t started;
    uint32_t remaining;
    SysResult_t result;
    bool verify_body;
    bool verify_commit;

    if (io == NULL)
        return SYS_ERR_INVALID_ARG;
    if (storage == NULL || !ConfigQflash_Valid(slot, offset, data, size, budget))
        return ConfigQflash_Result(io, &nor_io, SYS_ERR_INVALID_ARG);
    if (storage->busy)
        return ConfigQflash_Result(io, &nor_io, SYS_ERR_BUSY);
    verify_body = storage->phase == CONFIG_QFLASH_BODY_READBACK;
    verify_commit = storage->phase == CONFIG_QFLASH_COMMIT_READBACK;
    if ((verify_body || verify_commit) &&
        (slot != storage->target || offset != 0U || size != CONFIG_SLOT_BYTES))
        return ConfigQflash_Result(io, &nor_io, SYS_ERR_INVALID_STATE);
    if (storage->phase == CONFIG_QFLASH_BODY_PENDING || storage->phase == CONFIG_QFLASH_COMMIT_PENDING)
        return ConfigQflash_Result(io, &nor_io, SYS_ERR_INVALID_STATE);

    storage->busy = true;
    started = ConfigQflash_Tick(storage);
    result = QflashNor_Read(&storage->nor, s_slots[slot] + offset, data, size, budget, &nor_io);
    if ((verify_body || verify_commit) && result == SYS_OK &&
        !ConfigQflash_Verified(storage, data, verify_commit))
        result = SYS_ERR_PROTOCOL;
    if (verify_commit && result == SYS_OK)
    {
        //提交页已验明，再使用本次读取的剩余预算写备份终结记录。
        remaining = QflashNor_Remaining(&storage->nor, started, budget);
        if (remaining == 0U)
            result = SYS_ERR_TIMEOUT;
        else
        {
            QflashNorIo_t log_io = {0};

            result = QflashBackup_Finish(storage->backup, remaining, &log_io);
            nor_io.primary_result = log_io.primary_result;
            nor_io.cleanup_result = log_io.cleanup_result;
            nor_io.completion_unknown = log_io.completion_unknown;
        }
    }
    if (verify_commit)
        storage->phase = result == SYS_OK ? CONFIG_QFLASH_IDLE : CONFIG_QFLASH_STOPPED;
    else if (verify_body)
        storage->phase = result == SYS_OK ? CONFIG_QFLASH_COMMIT_PENDING : CONFIG_QFLASH_STOPPED;
    storage->busy = false;
    return ConfigQflash_Result(io, &nor_io, result);
}

//完整原件和INTENT经持久验读后才允许同一目标擦除。
static SysResult_t ConfigQflash_Erase(void *context, uint32_t slot, const void *original,
    uint32_t size, uint32_t budget, ConfigIoResult_t *io)
{
    ConfigQflash_t *storage = context;
    QflashNorIo_t nor_io = {0};
    uint32_t started;
    uint32_t remaining;
    SysResult_t result;

    if (io == NULL)
        return SYS_ERR_INVALID_ARG;
    if (storage == NULL || size != CONFIG_SLOT_BYTES ||
        !ConfigQflash_Valid(slot, 0U, original, size, budget))
        return ConfigQflash_Result(io, &nor_io, SYS_ERR_INVALID_ARG);
    if (storage->busy)
        return ConfigQflash_Result(io, &nor_io, SYS_ERR_BUSY);
    if (storage->phase != CONFIG_QFLASH_IDLE)
        return ConfigQflash_Result(io, &nor_io, SYS_ERR_INVALID_STATE);

    storage->busy = true;
    started = ConfigQflash_Tick(storage);
    result = QflashBackup_Begin(storage->backup, s_slots[slot], original, budget, &nor_io);
    nor_io.completed = 0U;
    if (result == SYS_OK)
    {
        remaining = QflashNor_Remaining(&storage->nor, started, budget);
        result = remaining == 0U ? SYS_ERR_TIMEOUT :
            QflashNor_Erase(&storage->nor, s_slots[slot], original, size, remaining, &nor_io);
    }
    storage->target = slot;
    storage->phase = result == SYS_OK ? CONFIG_QFLASH_BODY_PENDING : CONFIG_QFLASH_STOPPED;
    storage->busy = false;
    return ConfigQflash_Result(io, &nor_io, result);
}

//严格按正文、完整读回、独立提交页的顺序编程同一个目标槽。
static SysResult_t ConfigQflash_Program(void *context, uint32_t slot, uint32_t offset,
    const void *data, uint32_t size, uint32_t budget, ConfigIoResult_t *io)
{
    ConfigQflash_t *storage = context;
    QflashNorIo_t nor_io = {0};
    SysResult_t result;
    bool body;

    if (io == NULL)
        return SYS_ERR_INVALID_ARG;
    if (storage == NULL || !ConfigQflash_Valid(slot, offset, data, size, budget))
        return ConfigQflash_Result(io, &nor_io, SYS_ERR_INVALID_ARG);
    if (storage->busy)
        return ConfigQflash_Result(io, &nor_io, SYS_ERR_BUSY);
    body = storage->phase == CONFIG_QFLASH_BODY_PENDING;
    if (slot != storage->target || (body && (offset != 0U || size != CONFIG_BODY_BYTES)) ||
        (!body && (storage->phase != CONFIG_QFLASH_COMMIT_PENDING ||
            offset != CONFIG_COMMIT_OFFSET || size != CONFIG_COMMIT_BYTES)))
        return ConfigQflash_Result(io, &nor_io, SYS_ERR_INVALID_STATE);

    storage->busy = true;
    result = QflashNor_Program(&storage->nor, s_slots[slot] + offset, data, size, budget, &nor_io);
    if (result == SYS_OK)
    {
        memcpy(body ? storage->body : storage->commit, data, size);
        storage->phase = body ? CONFIG_QFLASH_BODY_READBACK : CONFIG_QFLASH_COMMIT_READBACK;
    }
    else
        storage->phase = CONFIG_QFLASH_STOPPED;
    storage->busy = false;
    return ConfigQflash_Result(io, &nor_io, result);
}

//生产端口没有已登记备份池时，仅输出读取能力。
SysResult_t ConfigQflash_Init(ConfigQflash_t *storage, const QflashNor_t *nor,
    const QflashBackupPool_t *pool, QflashBackup_t *journal, ConfigBackend_t *backend)
{
    SysResult_t result;

    if (storage == NULL || nor == NULL || nor->read == NULL || nor->tick == NULL || backend == NULL ||
        (pool == NULL) != (journal == NULL))
        return SYS_ERR_INVALID_ARG;
    if (storage->bound)
        return SYS_ERR_ALREADY_EXISTS;
    storage->nor = *nor;
    if (pool != NULL)
    {
        if (nor->program == NULL || nor->erase == NULL)
            return SYS_ERR_NOT_SUPPORTED;
        result = QflashBackup_Init(journal, &storage->nor, pool);
        if (result != SYS_OK)
            return result;
    }
    storage->backup = journal;
    storage->bound = true;
    *backend = (ConfigBackend_t){storage, ConfigQflash_Tick, ConfigQflash_Read,
        pool == NULL ? NULL : ConfigQflash_Erase, pool == NULL ? NULL : ConfigQflash_Program};
    return SYS_OK;
}
