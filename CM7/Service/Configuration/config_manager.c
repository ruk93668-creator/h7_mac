#include "config_manager.h"
#include <string.h>

//静态实例只允许初始化一次，避免借Init清除未知完成状态。
#define CONFIG_MANAGER_SIGNATURE 0x53334346UL

//固定入口校验和只读实例校验。
static bool ConfigManager_Valid(const ConfigManager_t *ctx);
static SysResult_t ConfigManager_Access(ConfigManager_t *ctx, ConfigAccess_t operation);
//总事务期限只建立一次，每个后端调用取得剩余预算。
static uint32_t ConfigManager_Remaining(const ConfigManager_t *ctx, uint32_t started, uint32_t budget);
static SysResult_t ConfigManager_IoResult(ConfigManager_t *ctx, SysResult_t result,
    const ConfigIoResult_t *io, uint32_t expected, uint32_t started, uint32_t budget);
static SysResult_t ConfigManager_Read(ConfigManager_t *ctx, uint32_t slot,
    void *data, uint32_t size, uint32_t started, uint32_t budget);
//完整扫描和模式兼容性不修改已确认持久值。
static SysResult_t ConfigManager_Scan(ConfigManager_t *ctx, ConfigSlotInfo_t info[2],
    uint32_t started, uint32_t budget);
static bool ConfigManager_Compatible(const ConfigManager_t *ctx, const ConfigValues_t *values);
//本地期望修改与真实服务状态分离。
static SysResult_t ConfigManager_Set(ConfigManager_t *ctx, const ConfigValues_t *values,
    uint32_t revision, uint32_t now, bool force);
//提交目标正文后，独立确认提交页和其余区域仍为FF。
static bool ConfigManager_BodyVerified(const ConfigManager_t *ctx, uint32_t slot);
static SysResult_t ConfigManager_Save(ConfigManager_t *ctx, uint32_t budget);

//只认可已成功初始化的本地实例。
static bool ConfigManager_Valid(const ConfigManager_t *ctx)
{
    return ctx != NULL && ctx->signature == CONFIG_MANAGER_SIGNATURE;
}

//固定Control或启动入口负责真实身份和业务静止证明。
static SysResult_t ConfigManager_Access(ConfigManager_t *ctx, ConfigAccess_t operation)
{
    if (!ConfigManager_Valid(ctx))
        return SYS_ERR_INVALID_STATE;
    if (ctx->busy)
        return SYS_ERR_BUSY;
    return ctx->guard.check(ctx->guard.context, operation);
}

//无符号差正确处理Tick回绕，预算均小于半圈。
static uint32_t ConfigManager_Remaining(const ConfigManager_t *ctx, uint32_t started, uint32_t budget)
{
    uint32_t elapsed = ctx->backend.tick(ctx->backend.context) - started;

    return elapsed < budget ? budget - elapsed : 0U;
}

//保留原始首错与清理错，短传输或过期不能伪装成功。
static SysResult_t ConfigManager_IoResult(ConfigManager_t *ctx, SysResult_t result,
    const ConfigIoResult_t *io, uint32_t expected, uint32_t started, uint32_t budget)
{
    ctx->diagnostics.completed = io->completed;
    ctx->diagnostics.cleanup_result = io->cleanup_result;
    if (result == SYS_OK && io->primary_result != SYS_OK)
        result = io->primary_result;
    if (result == SYS_OK && io->cleanup_result != SYS_OK)
        result = io->cleanup_result;
    if (result == SYS_OK && io->completed != expected)
        result = SYS_ERR_PROTOCOL;
    if (io->completion_unknown)
    {
        ctx->diagnostics.completion_unknown = true;
        ctx->diagnostics.write_blocked = true;
        if (result == SYS_OK)
            result = SYS_ERR_IO;
    }
    if (result == SYS_OK && ConfigManager_Remaining(ctx, started, budget) == 0U)
        result = SYS_ERR_TIMEOUT;
    if (result != SYS_OK && ctx->diagnostics.first_error == SYS_OK)
        ctx->diagnostics.first_error = result;
    return result;
}

//完整读取一个逻辑副本或它的前缀，绝不更换事务起点。
static SysResult_t ConfigManager_Read(ConfigManager_t *ctx, uint32_t slot,
    void *data, uint32_t size, uint32_t started, uint32_t budget)
{
    ConfigIoResult_t io = {0};
    uint32_t remaining = ConfigManager_Remaining(ctx, started, budget);
    SysResult_t result;

    if (remaining == 0U)
        return SYS_ERR_TIMEOUT;
    result = ctx->backend.read(ctx->backend.context, slot, 0U, data, size, remaining, &io);
    return ConfigManager_IoResult(ctx, result, &io, size, started, budget);
}

//每次选择前重新读取两份完整数据，任何未完成读取都阻止保存。
static SysResult_t ConfigManager_Scan(ConfigManager_t *ctx, ConfigSlotInfo_t info[2],
    uint32_t started, uint32_t budget)
{
    uint32_t slot;
    SysResult_t result;

    memset(info, 0, sizeof(ConfigSlotInfo_t) * 2U);
    info[0].state = CONFIG_SLOT_IO_ERROR;
    info[1].state = CONFIG_SLOT_IO_ERROR;
    ctx->diagnostics.slots[0] = CONFIG_SLOT_IO_ERROR;
    ctx->diagnostics.slots[1] = CONFIG_SLOT_IO_ERROR;
    for (slot = 0U; slot < 2U; ++slot)
    {
        ctx->diagnostics.stage = slot;
        result = ConfigManager_Read(ctx, slot, ctx->slots[slot], CONFIG_SLOT_BYTES, started, budget);
        if (result != SYS_OK)
        {
            ctx->diagnostics.slots[slot] = CONFIG_SLOT_IO_ERROR;
            return result;
        }
        (void)Config_DecodeSlot(ctx->slots[slot], &info[slot]);
        ctx->diagnostics.slots[slot] = info[slot].state;
    }
    ctx->diagnostics.selection = Config_SelectSlots(info);
    return SYS_OK;
}

//跨固件的Raw/JPEG期望不直接应用到不同的已编译产品模式。
static bool ConfigManager_Compatible(const ConfigManager_t *ctx, const ConfigValues_t *values)
{
    return values->camera_width == ctx->defaults.camera_width &&
        values->camera_height == ctx->defaults.camera_height &&
        values->camera_format == ctx->defaults.camera_format &&
        values->camera_fps == ctx->defaults.camera_fps &&
        (values->camera_format == 3U || values->network_enabled == 0U);
}

//静态实例、固定后端和固定守卫只绑定一次。
SysResult_t ConfigManager_Init(ConfigManager_t *ctx, const ConfigValues_t *defaults,
    const ConfigBackend_t *backend, const ConfigGuard_t *guard)
{
    SysResult_t result = Config_ModelValidate(defaults);

    if (ctx == NULL || guard == NULL || guard->check == NULL)
        return SYS_ERR_INVALID_ARG;
    if (ctx->signature == CONFIG_MANAGER_SIGNATURE)
        return SYS_ERR_ALREADY_EXISTS;
    if (result != SYS_OK)
        return result;
    if (backend != NULL && (backend->tick == NULL || backend->read == NULL))
        return SYS_ERR_INVALID_ARG;
    memset(ctx, 0, sizeof(*ctx));
    ctx->defaults = *defaults;
    ctx->current = *defaults;
    ctx->guard = *guard;
    if (backend != NULL)
        ctx->backend = *backend;
    ctx->diagnostics.using_defaults = true;
    ctx->diagnostics.target_slot = UINT32_MAX;
    ctx->diagnostics.write_blocked = backend == NULL || backend->erase == NULL || backend->program == NULL;
    ctx->signature = CONFIG_MANAGER_SIGNATURE;
    return SYS_OK;
}

//启动读失败仍允许使用已验证默认值，诊断保留真实错误且禁止保存。
SysResult_t ConfigManager_Load(ConfigManager_t *ctx, uint32_t budget_ms)
{
    ConfigSlotInfo_t info[2];
    SysResult_t result = ConfigManager_Access(ctx, CONFIG_ACCESS_LOAD);
    uint32_t slot;
    uint32_t started;

    if (result != SYS_OK)
        return result;
    //首次加载前检查访问权限、重复调用和总时间预算。
    if (ctx->loaded)
        return SYS_ERR_ALREADY_EXISTS;
    if (budget_ms == 0U || budget_ms > CONFIG_MAX_BUDGET_MS)
        return SYS_ERR_INVALID_ARG;
    ctx->busy = true;
    if (ctx->backend.read == NULL)
        result = SYS_ERR_NOT_SUPPORTED;
    else
    {
        //两个槽共用同一时间预算，用扫描结果决定从哪一槽恢复。
        started = ctx->backend.tick(ctx->backend.context);
        result = ConfigManager_Scan(ctx, info, started, budget_ms);
        if (result == SYS_OK)
        {
            if (ctx->diagnostics.selection == CONFIG_SELECT_A || ctx->diagnostics.selection == CONFIG_SELECT_B)
            {
                slot = ctx->diagnostics.selection == CONFIG_SELECT_A ? 0U : 1U;
                //所选记录还须与本机能力匹配；通过后同时建立运行副本和持久化基准。
                if (ConfigManager_Compatible(ctx, &info[slot].values))
                {
                    ctx->current = info[slot].values;
                    ctx->persisted = info[slot].values;
                    ctx->persisted_valid = true;
                    ctx->diagnostics.sequence = info[slot].sequence;
                    ctx->diagnostics.using_defaults = false;
                }
                else
                    result = SYS_ERR_NOT_SUPPORTED;
            }
            else if (ctx->diagnostics.selection != CONFIG_SELECT_DEFAULT)
                result = SYS_ERR_PROTOCOL;
            //两个槽都为空时正常采用默认值；退回默认值但槽中有数据时另记诊断。
            else if (info[0].state != CONFIG_SLOT_EMPTY || info[1].state != CONFIG_SLOT_EMPTY)
                ctx->diagnostics.last_result = SYS_ERR_PROTOCOL;
        }
    }
    if (result != SYS_OK)
    {
        //读取或兼容性检查失败时禁止继续写入，并保留首个错误供诊断。
        ctx->diagnostics.write_blocked = true;
        ctx->diagnostics.last_result = result;
        if (ctx->diagnostics.first_error == SYS_OK)
            ctx->diagnostics.first_error = result;
    }
    //完成本次启动加载，允许系统继续运行；持久化异常由诊断字段报告。
    ctx->loaded = true;
    ctx->busy = false;
    return SYS_OK;
}

//先完成整份校验，再原子于固定调用入口内替换RAM期望。
static SysResult_t ConfigManager_Set(ConfigManager_t *ctx, const ConfigValues_t *values,
    uint32_t revision, uint32_t now, bool force)
{
    SysResult_t result = ConfigManager_Access(ctx, CONFIG_ACCESS_STAGE);

    if (result != SYS_OK)
        return result;
    if (!ctx->loaded || revision != ctx->diagnostics.revision)
        return SYS_ERR_INVALID_STATE;
    result = Config_ModelValidate(values);
    if (result != SYS_OK)
        return result;
    if (!ConfigManager_Compatible(ctx, values))
        return SYS_ERR_NOT_SUPPORTED;
    if (Config_ModelEqual(values, &ctx->current) &&
        (!force || (ctx->persisted_valid && Config_ModelEqual(values, &ctx->persisted))))
        return SYS_OK;
    if (ctx->diagnostics.revision == UINT32_MAX)
        return SYS_ERR_NO_RESOURCE;
    ctx->current = *values;
    ++ctx->diagnostics.revision;
    ctx->dirty_at = now;
    ctx->diagnostics.dirty = !ctx->persisted_valid || !Config_ModelEqual(values, &ctx->persisted);
    return SYS_OK;
}

//完整用户期望按值保存，不接触正在运行的服务对象。
SysResult_t ConfigManager_Stage(ConfigManager_t *ctx, const ConfigValues_t *values,
    uint32_t expected_revision, uint32_t now_ms)
{
    return ConfigManager_Set(ctx, values, expected_revision, now_ms, false);
}

//恢复默认是创建新的配置期望，不先擦除任何副本。
SysResult_t ConfigManager_StageDefaults(ConfigManager_t *ctx,
    uint32_t expected_revision, uint32_t now_ms)
{
    if (!ConfigManager_Valid(ctx))
        return SYS_ERR_INVALID_STATE;
    return ConfigManager_Set(ctx, &ctx->defaults, expected_revision, now_ms, true);
}

//放弃未保存改动，未知提交完成状态必须保留给调用者处理。
SysResult_t ConfigManager_DiscardStaged(ConfigManager_t *ctx, uint32_t expected_revision)
{
    SysResult_t result = ConfigManager_Access(ctx, CONFIG_ACCESS_STAGE);

    if (result != SYS_OK)
        return result;
    if (!ctx->loaded || expected_revision != ctx->diagnostics.revision || ctx->diagnostics.completion_unknown)
        return SYS_ERR_INVALID_STATE;
    if (ctx->diagnostics.revision == UINT32_MAX)
        return SYS_ERR_NO_RESOURCE;
    ctx->current = ctx->persisted_valid ? ctx->persisted : ctx->defaults;
    ++ctx->diagnostics.revision;
    ctx->diagnostics.dirty = false;
    return SYS_OK;
}

//提交标记之前要求全部未编程区域保持FF。
static bool ConfigManager_BodyVerified(const ConfigManager_t *ctx, uint32_t slot)
{
    uint32_t i;

    if (memcmp(ctx->slots[slot], ctx->image, CONFIG_BODY_BYTES) != 0)
        return false;
    for (i = CONFIG_BODY_BYTES; i < CONFIG_SLOT_BYTES; ++i)
        if (ctx->slots[slot][i] != 0xFFU)
            return false;
    return true;
}

//只修改非当前副本，正文和独立提交页各自验读。
static SysResult_t ConfigManager_Save(ConfigManager_t *ctx, uint32_t budget)
{
    ConfigSlotInfo_t info[2];
    ConfigSlotInfo_t verified;
    ConfigIoResult_t io = {0};
    uint32_t started = ctx->backend.tick(ctx->backend.context);
    uint32_t target;
    uint32_t selected;
    uint32_t sequence;
    uint32_t remaining;
    bool commit_attempted = false;
    SysResult_t result = ConfigManager_Scan(ctx, info, started, budget);

    memset(&verified, 0, sizeof(verified));
    ctx->diagnostics.outcome = CONFIG_OUTCOME_UNCOMMITTED;
    if (result == SYS_OK && (ctx->diagnostics.selection == CONFIG_SELECT_BLOCKED ||
        ctx->diagnostics.selection == CONFIG_SELECT_CONFLICT || ctx->diagnostics.selection == CONFIG_SELECT_AMBIGUOUS))
        result = SYS_ERR_PROTOCOL;
    if (result == SYS_OK && ctx->persisted_valid)
    {
        selected = ctx->diagnostics.selection == CONFIG_SELECT_A ? 0U : 1U;
        if (ctx->diagnostics.selection == CONFIG_SELECT_DEFAULT ||
            info[selected].sequence != ctx->diagnostics.sequence ||
            !Config_ModelEqual(&info[selected].values, &ctx->persisted))
            result = SYS_ERR_INVALID_STATE;
    }
    else if (result == SYS_OK && ctx->diagnostics.selection != CONFIG_SELECT_DEFAULT)
        result = SYS_ERR_INVALID_STATE;
    if (result != SYS_OK)
        goto finish;
    target = ctx->diagnostics.selection == CONFIG_SELECT_A ? 1U : 0U;
    sequence = ctx->persisted_valid ? ctx->diagnostics.sequence + 1U : 0U;
    ctx->diagnostics.target_slot = target;
    ctx->diagnostics.stage = 2U;
    remaining = ConfigManager_Remaining(ctx, started, budget);
    if (remaining == 0U)
    {
        result = SYS_ERR_TIMEOUT;
        goto finish;
    }
    //后端必须在自身擦除之前证明完整持久备份，不能由本RAM数组代替。
    result = ctx->backend.erase(ctx->backend.context, target, ctx->slots[target], CONFIG_SLOT_BYTES, remaining, &io);
    result = ConfigManager_IoResult(ctx, result, &io, CONFIG_SLOT_BYTES, started, budget);
    if (result != SYS_OK)
        goto finish;
    result = Config_EncodeSlot(&ctx->current, sequence, true, ctx->slots[target]);
    if (result != SYS_OK)
        goto finish;
    memcpy(ctx->image, ctx->slots[target], CONFIG_BODY_BYTES);
    memcpy(ctx->commit, ctx->slots[target] + CONFIG_COMMIT_OFFSET, CONFIG_COMMIT_BYTES);
    ctx->diagnostics.stage = 3U;
    memset(&io, 0, sizeof(io));
    remaining = ConfigManager_Remaining(ctx, started, budget);
    if (remaining == 0U)
    {
        result = SYS_ERR_TIMEOUT;
        goto finish;
    }
    result = ctx->backend.program(ctx->backend.context, target, 0U, ctx->image, CONFIG_BODY_BYTES, remaining, &io);
    result = ConfigManager_IoResult(ctx, result, &io, CONFIG_BODY_BYTES, started, budget);
    if (result != SYS_OK)
        goto finish;
    ctx->diagnostics.stage = 4U;
    result = ConfigManager_Read(ctx, target, ctx->slots[target], CONFIG_SLOT_BYTES, started, budget);
    if (result == SYS_OK && !ConfigManager_BodyVerified(ctx, target))
        result = SYS_ERR_PROTOCOL;
    if (result != SYS_OK)
        goto finish;
    ctx->diagnostics.stage = 5U;
    memset(&io, 0, sizeof(io));
    remaining = ConfigManager_Remaining(ctx, started, budget);
    if (remaining == 0U)
    {
        result = SYS_ERR_TIMEOUT;
        goto finish;
    }
    commit_attempted = true;
    result = ctx->backend.program(ctx->backend.context, target, CONFIG_COMMIT_OFFSET,
        ctx->commit, CONFIG_COMMIT_BYTES, remaining, &io);
    result = ConfigManager_IoResult(ctx, result, &io, CONFIG_COMMIT_BYTES, started, budget);
    if (result != SYS_OK)
        goto finish;
    ctx->diagnostics.stage = 6U;
    result = ConfigManager_Read(ctx, target, ctx->slots[target], CONFIG_SLOT_BYTES, started, budget);
    if (result == SYS_OK)
        result = Config_DecodeSlot(ctx->slots[target], &verified);
    if (result == SYS_OK && (verified.state != CONFIG_SLOT_VALID || verified.sequence != sequence ||
        !Config_ModelEqual(&verified.values, &ctx->current)))
        result = SYS_ERR_PROTOCOL;
    if (result == SYS_OK)
    {
        ctx->persisted = ctx->current;
        ctx->persisted_valid = true;
        ctx->diagnostics.sequence = sequence;
        ctx->diagnostics.dirty = false;
        ctx->diagnostics.using_defaults = false;
        ctx->diagnostics.outcome = CONFIG_OUTCOME_COMMITTED;
    }

finish:
    if (result != SYS_OK)
    {
        ctx->diagnostics.write_blocked = true;
        if (ctx->diagnostics.first_error == SYS_OK)
            ctx->diagnostics.first_error = result;
        if (commit_attempted || ctx->diagnostics.completion_unknown)
        {
            ctx->diagnostics.completion_unknown = true;
            ctx->diagnostics.outcome = CONFIG_OUTCOME_UNKNOWN;
        }
    }
    return result;
}

//既有Control轮询到期且真实静止时才执行一次有界提交。
static SysResult_t ConfigManager_Flush(ConfigManager_t *ctx, uint32_t now_ms, uint32_t budget_ms, bool explicit_save)
{
    SysResult_t result = ConfigManager_Access(ctx, CONFIG_ACCESS_STAGE);

    if (result != SYS_OK)
        return result;
    if (!ctx->loaded)
        return SYS_ERR_INVALID_STATE;
    if (!ctx->diagnostics.dirty && (!explicit_save || ctx->persisted_valid))
        return SYS_OK;
    if (ctx->diagnostics.write_blocked || ctx->diagnostics.completion_unknown)
        return ctx->diagnostics.last_result = SYS_ERR_NOT_SUPPORTED;
    if (!explicit_save && (uint32_t)(now_ms - ctx->dirty_at) < CONFIG_DEBOUNCE_MS)
        return SYS_ERR_BUSY;
    if (budget_ms == 0U || budget_ms > CONFIG_MAX_BUDGET_MS)
        return SYS_ERR_INVALID_ARG;
    result = ctx->guard.check(ctx->guard.context, CONFIG_ACCESS_COMMIT);
    if (result != SYS_OK)
        return result;
    if (ctx->persisted_valid && Config_ModelEqual(&ctx->current, &ctx->persisted))
    {
        ctx->diagnostics.dirty = false;
        ctx->diagnostics.outcome = CONFIG_OUTCOME_NO_CHANGE;
        return SYS_OK;
    }
    ctx->busy = true;
    result = ConfigManager_Save(ctx, budget_ms);
    ctx->diagnostics.last_result = result;
    ctx->busy = false;
    return result;
}

//普通轮询仍保留暂存防抖时间。
SysResult_t ConfigManager_Poll(ConfigManager_t *ctx, uint32_t now_ms, uint32_t budget_ms)
{
    return ConfigManager_Flush(ctx, now_ms, budget_ms, false);
}

//显式确认可立即提交，首次保存默认值也必须得到有效副本。
SysResult_t ConfigManager_Commit(ConfigManager_t *ctx, uint32_t budget_ms)
{
    return ConfigManager_Flush(ctx, 0U, budget_ms, true);
}

//取得当前用户期望，实际服务应用结果由Supervisor独立持有。
SysResult_t ConfigManager_GetCurrent(const ConfigManager_t *ctx, ConfigValues_t *values)
{
    if (values == NULL)
        return SYS_ERR_INVALID_ARG;
    if (!ConfigManager_Valid(ctx) || !ctx->loaded)
        return SYS_ERR_INVALID_STATE;
    if (ctx->busy)
        return SYS_ERR_BUSY;
    *values = ctx->current;
    return SYS_OK;
}

//未知结果时仍可取得最后已确认的旧持久值，不能据此清除故障。
SysResult_t ConfigManager_GetPersisted(const ConfigManager_t *ctx, ConfigValues_t *values)
{
    if (values == NULL)
        return SYS_ERR_INVALID_ARG;
    if (!ConfigManager_Valid(ctx) || !ctx->persisted_valid)
        return SYS_ERR_NOT_FOUND;
    if (ctx->busy)
        return SYS_ERR_BUSY;
    *values = ctx->persisted;
    return SYS_OK;
}

//诊断按值返回，不执行后端或隐式恢复。
SysResult_t ConfigManager_GetDiagnostics(const ConfigManager_t *ctx, ConfigDiagnostics_t *diagnostics)
{
    if (diagnostics == NULL)
        return SYS_ERR_INVALID_ARG;
    if (!ConfigManager_Valid(ctx))
        return SYS_ERR_INVALID_STATE;
    if (ctx->busy)
        return SYS_ERR_BUSY;
    *diagnostics = ctx->diagnostics;
    return SYS_OK;
}
