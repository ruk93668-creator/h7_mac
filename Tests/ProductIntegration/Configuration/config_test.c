#include "config_manager.h"
#include <stdio.h>
#include <string.h>

#define CHECK(value) do { ++s_assertions; if (!(value)) { printf("FAIL:%d:%s\n", __LINE__, #value); return false; } } while (0)

typedef enum
{
    FAULT_NONE, FAULT_ERASE, FAULT_BODY, FAULT_COMMIT, FAULT_READ,
    FAULT_SHORT_READ, FAULT_SHORT_BODY, FAULT_READ_CORRUPT, FAULT_PRIMARY,
    FAULT_CLEANUP
} FaultKind_t;

typedef struct
{
    uint8_t flash[2][CONFIG_SLOT_BYTES];
    uint8_t durable_backup[2][CONFIG_SLOT_BYTES];
    uint32_t tick;
    uint32_t latency;
    uint32_t reads;
    uint32_t erases;
    uint32_t programs;
    uint32_t read_at;
    uint32_t cut;
    uint32_t smallest_budget;
    FaultKind_t fault;
    bool owner;
    bool quiet;
    bool backup_allowed;
} Model_t;

static Model_t s_model;
static ConfigManager_t s_manager;
static ConfigManager_t s_reboot;
static ConfigValues_t s_defaults;
static uint8_t s_saved[CONFIG_SLOT_BYTES];
static uint8_t s_image[CONFIG_SLOT_BYTES];
static uint32_t s_assertions;
static uint32_t s_cut_points;

static uint32_t Model_Tick(void *context);
static SysResult_t Model_Guard(void *context, ConfigAccess_t operation);
static SysResult_t Model_Read(void *context, uint32_t slot, uint32_t offset,
    void *data, uint32_t size, uint32_t budget, ConfigIoResult_t *io);
static SysResult_t Model_Erase(void *context, uint32_t slot, const void *backup,
    uint32_t size, uint32_t budget, ConfigIoResult_t *io);
static SysResult_t Model_Program(void *context, uint32_t slot, uint32_t offset,
    const void *data, uint32_t size, uint32_t budget, ConfigIoResult_t *io);
static SysResult_t Model_InitManager(ConfigManager_t *ctx, bool backend);
static void Model_Reset(void);
static bool Model_Seed(void);
static bool Stage_Changed(uint32_t now);
static bool Test_CrcCodec(void);
static bool Test_Fields(void);
static bool Test_Selection(void);
static bool Test_DefaultAndNoBackend(void);
static bool Test_DebounceAndOwnership(void);
static bool Test_SaveRebootAndNoChange(void);
static bool Test_PreferencesAndRevision(void);
static bool Test_UnsupportedAndCorrupt(void);
static bool Test_ReadFailures(void);
static bool Test_ProgramAndVerifyFailures(void);
static bool Test_BackupAndExternalChange(void);
static bool Test_DeadlineWrap(void);
static bool Test_AllPowerCuts(void);

static uint32_t Model_Tick(void *context)
{
    return ((Model_t *)context)->tick;
}

static SysResult_t Model_Guard(void *context, ConfigAccess_t operation)
{
    Model_t *model = (Model_t *)context;

    if (!model->owner)
        return SYS_ERR_INVALID_STATE;
    if (operation == CONFIG_ACCESS_COMMIT && !model->quiet)
        return SYS_ERR_BUSY;
    return SYS_OK;
}

static void Model_Budget(Model_t *model, uint32_t budget)
{
    model->tick += model->latency;
    if (budget < model->smallest_budget)
        model->smallest_budget = budget;
}

static SysResult_t Model_Read(void *context, uint32_t slot, uint32_t offset,
    void *data, uint32_t size, uint32_t budget, ConfigIoResult_t *io)
{
    Model_t *model = (Model_t *)context;
    uint32_t count = size;

    if (slot > 1U || offset > CONFIG_SLOT_BYTES || size > CONFIG_SLOT_BYTES - offset)
        return SYS_ERR_INVALID_ARG;
    ++model->reads;
    Model_Budget(model, budget);
    if ((model->fault == FAULT_READ || model->fault == FAULT_SHORT_READ) && model->reads == model->read_at)
        count = size / 2U;
    memcpy(data, model->flash[slot] + offset, count);
    io->completed = count;
    if (model->fault == FAULT_READ && model->reads == model->read_at)
    {
        io->primary_result = SYS_ERR_IO;
        io->cleanup_result = SYS_ERR_TIMEOUT;
        return SYS_ERR_IO;
    }
    if (model->fault == FAULT_READ_CORRUPT && model->reads == model->read_at)
        ((uint8_t *)data)[64U] ^= 1U;
    if (model->fault == FAULT_PRIMARY && model->reads == model->read_at)
        io->primary_result = SYS_ERR_IO;
    if (model->fault == FAULT_CLEANUP && model->reads == model->read_at)
        io->cleanup_result = SYS_ERR_TIMEOUT;
    return SYS_OK;
}

static SysResult_t Model_Erase(void *context, uint32_t slot, const void *backup,
    uint32_t size, uint32_t budget, ConfigIoResult_t *io)
{
    Model_t *model = (Model_t *)context;
    uint32_t count = size;

    if (slot > 1U || size != CONFIG_SLOT_BYTES || backup == NULL)
        return SYS_ERR_INVALID_ARG;
    if (!model->backup_allowed)
        return SYS_ERR_NOT_SUPPORTED;
    if (memcmp(backup, model->flash[slot], size) != 0)
        return SYS_ERR_PROTOCOL;
    memcpy(model->durable_backup[slot], backup, size);
    ++model->erases;
    Model_Budget(model, budget);
    if (model->fault == FAULT_ERASE)
        count = model->cut;
    memset(model->flash[slot], 0xFF, count);
    io->completed = count;
    if (model->fault == FAULT_ERASE)
    {
        io->completion_unknown = true;
        io->primary_result = SYS_ERR_IO;
        return SYS_ERR_IO;
    }
    return SYS_OK;
}

static SysResult_t Model_Program(void *context, uint32_t slot, uint32_t offset,
    const void *data, uint32_t size, uint32_t budget, ConfigIoResult_t *io)
{
    Model_t *model = (Model_t *)context;
    const uint8_t *source = (const uint8_t *)data;
    uint32_t count = size;
    uint32_t i;
    bool cut = (model->fault == FAULT_BODY && offset == 0U) ||
        (model->fault == FAULT_COMMIT && offset == CONFIG_COMMIT_OFFSET);

    if (slot > 1U || offset > CONFIG_SLOT_BYTES || size > CONFIG_SLOT_BYTES - offset ||
        size == 0U || offset / 256U != (offset + size - 1U) / 256U)
        return SYS_ERR_INVALID_ARG;
    for (i = 0U; i < size; ++i)
        if (model->flash[slot][offset + i] != 0xFFU)
            return SYS_ERR_PROTOCOL;
    ++model->programs;
    Model_Budget(model, budget);
    if (cut)
        count = model->cut;
    if (model->fault == FAULT_SHORT_BODY && offset == 0U)
        count = size - 1U;
    for (i = 0U; i < count; ++i)
        model->flash[slot][offset + i] &= source[i];
    io->completed = count;
    if (cut)
    {
        io->completion_unknown = true;
        io->primary_result = SYS_ERR_IO;
        io->cleanup_result = SYS_ERR_TIMEOUT;
        return SYS_ERR_IO;
    }
    return SYS_OK;
}

static SysResult_t Model_InitManager(ConfigManager_t *ctx, bool backend)
{
    ConfigBackend_t port = {&s_model, Model_Tick, Model_Read, Model_Erase, Model_Program};
    ConfigGuard_t guard = {&s_model, Model_Guard};

    return ConfigManager_Init(ctx, &s_defaults, backend ? &port : NULL, &guard);
}

static void Model_Reset(void)
{
    memset(&s_model, 0, sizeof(s_model));
    memset(&s_manager, 0, sizeof(s_manager));
    memset(&s_reboot, 0, sizeof(s_reboot));
    memset(s_model.flash, 0xFF, sizeof(s_model.flash));
    s_model.owner = true;
    s_model.quiet = true;
    s_model.backup_allowed = true;
    s_model.latency = 1U;
    s_model.smallest_budget = UINT32_MAX;
    Config_ModelDefaults(&s_defaults, true);
}

static bool Model_Seed(void)
{
    ConfigValues_t older;

    Model_Reset();
    older = s_defaults;
    older.oled[1] = 0U;
    CHECK(Config_EncodeSlot(&s_defaults, 7U, true, s_model.flash[0]) == SYS_OK);
    CHECK(Config_EncodeSlot(&older, 6U, true, s_model.flash[1]) == SYS_OK);
    memcpy(s_saved, s_model.flash[0], CONFIG_SLOT_BYTES);
    CHECK(Model_InitManager(&s_manager, true) == SYS_OK);
    CHECK(ConfigManager_Load(&s_manager, 2000U) == SYS_OK);
    CHECK(s_manager.persisted_valid && s_manager.diagnostics.sequence == 7U);
    s_model.reads = 0U;
    return true;
}

static bool Stage_Changed(uint32_t now)
{
    ConfigValues_t changed = s_defaults;

    changed.oled[1] = 2U;
    CHECK(ConfigManager_Stage(&s_manager, &changed, s_manager.diagnostics.revision, now) == SYS_OK);
    CHECK(s_manager.diagnostics.dirty);
    return true;
}

static bool Test_CrcCodec(void)
{
    ConfigSlotInfo_t decoded;
    ConfigValues_t before;
    uint32_t i;

    Model_Reset();
    CHECK(Config_Crc32("123456789", 9U) == 0xCBF43926UL);
    CHECK(Config_Crc32(NULL, 0U) == 0U);
    CHECK(Config_ModelValidate(&s_defaults) == SYS_OK);
    CHECK(Config_EncodeSlot(&s_defaults, 0x12345678U, true, s_image) == SYS_OK);
    CHECK(memcmp(s_image, "S3CF", 4U) == 0);
    CHECK(s_image[8] == 0x78U && s_image[11] == 0x12U);
    CHECK(Config_DecodeSlot(s_image, &decoded) == SYS_OK);
    CHECK(decoded.state == CONFIG_SLOT_VALID && decoded.sequence == 0x12345678U);
    CHECK(Config_ModelEqual(&s_defaults, &decoded.values));
    memcpy(s_saved, s_image, CONFIG_SLOT_BYTES);
    for (i = 0U; i < CONFIG_SLOT_BYTES; ++i)
    {
        s_image[i] ^= 1U;
        CHECK(Config_DecodeSlot(s_image, &decoded) != SYS_OK);
        CHECK(decoded.state != CONFIG_SLOT_VALID);
        s_image[i] ^= 1U;
    }
    CHECK(memcmp(s_image, s_saved, CONFIG_SLOT_BYTES) == 0);
    before = s_defaults;
    CHECK(Config_EncodeSlot(NULL, 0U, true, s_image) == SYS_ERR_INVALID_ARG);
    CHECK(Config_DecodeSlot(NULL, &decoded) == SYS_ERR_INVALID_ARG);
    CHECK(Config_ModelEqual(&before, &s_defaults));
    CHECK(Config_EncodeSlot(&s_defaults, 3U, false, s_image) == SYS_OK);
    CHECK(Config_DecodeSlot(s_image, &decoded) == SYS_ERR_PROTOCOL && decoded.state == CONFIG_SLOT_UNCOMMITTED);
    return true;
}

static bool Test_Fields(void)
{
    ConfigValues_t values;

    Model_Reset();
    values = s_defaults;
    values.storage_partition = 5U;
    CHECK(Config_ModelValidate(&values) == SYS_ERR_INVALID_ARG);
    values = s_defaults;
    values.record_fps = 0U;
    CHECK(Config_ModelValidate(&values) == SYS_ERR_INVALID_ARG);
    values = s_defaults;
    values.segment_bytes = UINT32_MAX;
    CHECK(Config_ModelValidate(&values) == SYS_ERR_INVALID_ARG);
    values = s_defaults;
    values.segment_ms = 0x80000000U;
    CHECK(Config_ModelValidate(&values) == SYS_ERR_INVALID_ARG);
    values = s_defaults;
    values.network_mode = 2U;
    values.peer_ipv4 = 0xC0A83203U;
    values.peer_port = 5004U;
    values.network_profile = 1U;
    CHECK(Config_ModelValidate(&values) == SYS_OK);
    values.peer_ipv4 = 0xC0A83202U;
    CHECK(Config_ModelValidate(&values) == SYS_ERR_INVALID_ARG);
    values.peer_ipv4 = 0xC0A83303U;
    CHECK(Config_ModelValidate(&values) == SYS_ERR_INVALID_ARG);
    values.peer_ipv4 = 0xC0A832FFU;
    CHECK(Config_ModelValidate(&values) == SYS_ERR_INVALID_ARG);
    values.address_mode = 1U;
    values.peer_ipv4 = 0x0A010103U;
    CHECK(Config_ModelValidate(&values) == SYS_OK);
    values.peer_ipv4 = 0xE0000001U;
    CHECK(Config_ModelValidate(&values) == SYS_ERR_INVALID_ARG);
    Config_ModelDefaults(&values, false);
    CHECK(Config_ModelValidate(&values) == SYS_OK);
    CHECK(values.camera_format == 2U && values.camera_width == 160U && values.camera_fps == 10U);
    return true;
}

static bool Test_Selection(void)
{
    ConfigSlotInfo_t slots[2];
    ConfigValues_t changed;

    Model_Reset();
    memset(slots, 0, sizeof(slots));
    CHECK(Config_SelectSlots(slots) == CONFIG_SELECT_DEFAULT);
    CHECK(Config_EncodeSlot(&s_defaults, UINT32_MAX, true, s_image) == SYS_OK);
    CHECK(Config_DecodeSlot(s_image, &slots[0]) == SYS_OK);
    CHECK(Config_SelectSlots(slots) == CONFIG_SELECT_A);
    CHECK(Config_EncodeSlot(&s_defaults, 0U, true, s_image) == SYS_OK);
    CHECK(Config_DecodeSlot(s_image, &slots[1]) == SYS_OK);
    CHECK(Config_SelectSlots(slots) == CONFIG_SELECT_B);
    slots[0].sequence = 0x80000000UL;
    CHECK(Config_SelectSlots(slots) == CONFIG_SELECT_AMBIGUOUS);
    slots[0].sequence = 0U;
    CHECK(Config_SelectSlots(slots) == CONFIG_SELECT_A);
    changed = s_defaults;
    changed.oled[0] = 1U;
    slots[1].values = changed;
    CHECK(Config_SelectSlots(slots) == CONFIG_SELECT_CONFLICT);
    slots[0].state = CONFIG_SLOT_IO_ERROR;
    CHECK(Config_SelectSlots(slots) == CONFIG_SELECT_BLOCKED);
    slots[0].state = CONFIG_SLOT_UNSUPPORTED;
    CHECK(Config_SelectSlots(slots) == CONFIG_SELECT_BLOCKED);
    return true;
}

static bool Test_DefaultAndNoBackend(void)
{
    ConfigDiagnostics_t diagnostics;
    ConfigValues_t values;

    Model_Reset();
    CHECK(Model_InitManager(&s_manager, false) == SYS_OK);
    CHECK(ConfigManager_Load(&s_manager, 2000U) == SYS_OK);
    CHECK(ConfigManager_GetDiagnostics(&s_manager, &diagnostics) == SYS_OK);
    CHECK(diagnostics.using_defaults && diagnostics.write_blocked && diagnostics.last_result == SYS_ERR_NOT_SUPPORTED);
    CHECK(ConfigManager_GetPersisted(&s_manager, &values) == SYS_ERR_NOT_FOUND);
    CHECK(Stage_Changed(0U));
    CHECK(ConfigManager_Poll(&s_manager, 3000U, 2000U) == SYS_ERR_NOT_SUPPORTED);
    CHECK(s_model.reads == 0U && s_model.erases == 0U && s_model.programs == 0U);
    CHECK(Model_InitManager(&s_manager, true) == SYS_ERR_ALREADY_EXISTS);
    Model_Reset();
    CHECK(Model_InitManager(&s_manager, true) == SYS_OK);
    CHECK(ConfigManager_Load(&s_manager, 2000U) == SYS_OK);
    CHECK(!s_manager.persisted_valid && !s_manager.diagnostics.dirty);
    CHECK(ConfigManager_Poll(&s_manager, 9000U, 2000U) == SYS_OK && s_model.erases == 0U);
    CHECK(ConfigManager_StageDefaults(&s_manager, 0U, 10000U) == SYS_OK);
    CHECK(ConfigManager_Poll(&s_manager, 13000U, 2000U) == SYS_OK);
    CHECK(s_manager.persisted_valid && s_manager.diagnostics.sequence == 0U);
    CHECK(s_manager.diagnostics.target_slot == 0U && s_model.erases == 1U && s_model.programs == 2U);
    return true;
}

static bool Test_DebounceAndOwnership(void)
{
    uint32_t reads;

    CHECK(Model_Seed());
    CHECK(Stage_Changed(100U));
    reads = s_model.reads;
    CHECK(ConfigManager_Poll(&s_manager, 3099U, 2000U) == SYS_ERR_BUSY);
    CHECK(s_model.reads == reads && s_model.erases == 0U);
    s_model.owner = false;
    CHECK(ConfigManager_Poll(&s_manager, 3100U, 2000U) == SYS_ERR_INVALID_STATE);
    CHECK(ConfigManager_StageDefaults(&s_manager, 1U, 3100U) == SYS_ERR_INVALID_STATE);
    s_model.owner = true;
    s_model.quiet = false;
    CHECK(ConfigManager_Poll(&s_manager, 3100U, 2000U) == SYS_ERR_BUSY);
    CHECK(s_model.reads == reads && s_model.programs == 0U);
    s_model.quiet = true;
    CHECK(ConfigManager_Poll(&s_manager, 3100U, 2000U) == SYS_OK);
    CHECK(memcmp(s_saved, s_model.flash[0], CONFIG_SLOT_BYTES) == 0);
    return true;
}

static bool Test_SaveRebootAndNoChange(void)
{
    ConfigValues_t values;
    uint32_t writes;

    CHECK(Model_Seed());
    CHECK(Stage_Changed(0U));
    CHECK(ConfigManager_GetPersisted(&s_manager, &values) == SYS_OK && values.oled[1] == 1U);
    CHECK(ConfigManager_Poll(&s_manager, 3000U, 2000U) == SYS_OK);
    CHECK(s_manager.diagnostics.sequence == 8U && !s_manager.diagnostics.dirty);
    CHECK(s_manager.diagnostics.target_slot == 1U && s_model.programs == 2U);
    CHECK(ConfigManager_GetPersisted(&s_manager, &values) == SYS_OK && values.oled[1] == 2U);
    CHECK(Model_InitManager(&s_reboot, true) == SYS_OK);
    CHECK(ConfigManager_Load(&s_reboot, 2000U) == SYS_OK);
    CHECK(s_reboot.current.oled[1] == 2U && s_reboot.diagnostics.sequence == 8U);
    writes = s_model.programs + s_model.erases;
    CHECK(ConfigManager_Stage(&s_manager, &values, 1U, 4000U) == SYS_OK);
    CHECK(ConfigManager_Poll(&s_manager, 9000U, 2000U) == SYS_OK);
    CHECK(writes == s_model.programs + s_model.erases);
    memcpy(s_saved, s_model.flash[1], CONFIG_SLOT_BYTES);
    CHECK(ConfigManager_StageDefaults(&s_manager, 1U, 10000U) == SYS_OK);
    CHECK(ConfigManager_Poll(&s_manager, 13000U, 2000U) == SYS_OK);
    CHECK(s_manager.diagnostics.sequence == 9U && s_manager.diagnostics.target_slot == 0U);
    CHECK(memcmp(s_saved, s_model.flash[1], CONFIG_SLOT_BYTES) == 0);
    return true;
}

static bool Test_PreferencesAndRevision(void)
{
    ConfigValues_t values;

    CHECK(Model_Seed());
    values = s_defaults;
    CHECK(Config_SetPreference(&values, CONFIG_PREF_DURATION, 21U) == SYS_ERR_INVALID_ARG);
    CHECK(values.oled[5] == 120U);
    CHECK(Config_SetPreference(&values, CONFIG_PREF_DURATION, 600U) == SYS_OK);
    CHECK(Config_SetPreference(&values, CONFIG_PREF_LAST_PAGE, 16U) == SYS_ERR_INVALID_ARG);
    CHECK(ConfigManager_Stage(&s_manager, &values, 1U, 0U) == SYS_ERR_INVALID_STATE);
    CHECK(ConfigManager_Stage(&s_manager, &values, 0U, 0U) == SYS_OK);
    CHECK(ConfigManager_DiscardStaged(&s_manager, 1U) == SYS_OK);
    CHECK(!s_manager.diagnostics.dirty && s_manager.current.oled[5] == 120U);
    s_manager.diagnostics.revision = UINT32_MAX;
    CHECK(ConfigManager_Stage(&s_manager, &values, UINT32_MAX, 0U) == SYS_ERR_NO_RESOURCE);
    CHECK(!s_manager.diagnostics.dirty);
    return true;
}

static bool Test_UnsupportedAndCorrupt(void)
{
    CHECK(Model_Seed());
    memset(&s_reboot, 0, sizeof(s_reboot));
    s_model.flash[1][4] = 2U;
    CHECK(Model_InitManager(&s_reboot, true) == SYS_OK);
    CHECK(ConfigManager_Load(&s_reboot, 2000U) == SYS_OK);
    CHECK(s_reboot.diagnostics.using_defaults && s_reboot.diagnostics.write_blocked);
    CHECK(s_reboot.diagnostics.selection == CONFIG_SELECT_BLOCKED);
    Model_Reset();
    s_model.flash[0][0] = 0U;
    s_model.flash[1][0] = 0U;
    CHECK(Model_InitManager(&s_manager, true) == SYS_OK);
    CHECK(ConfigManager_Load(&s_manager, 2000U) == SYS_OK);
    CHECK(s_manager.diagnostics.using_defaults && s_manager.diagnostics.last_result == SYS_ERR_PROTOCOL);
    CHECK(s_model.erases == 0U && s_model.programs == 0U);
    return true;
}

static bool Test_ReadFailures(void)
{
    FaultKind_t faults[] = {FAULT_READ, FAULT_SHORT_READ, FAULT_PRIMARY, FAULT_CLEANUP};
    uint32_t i;

    for (i = 0U; i < sizeof(faults) / sizeof(faults[0]); ++i)
    {
        Model_Reset();
        s_model.fault = faults[i];
        s_model.read_at = 1U;
        CHECK(Model_InitManager(&s_manager, true) == SYS_OK);
        CHECK(ConfigManager_Load(&s_manager, 2000U) == SYS_OK);
        CHECK(s_manager.diagnostics.write_blocked && s_manager.diagnostics.using_defaults);
        CHECK(s_manager.diagnostics.slots[0] == CONFIG_SLOT_IO_ERROR);
        CHECK(s_manager.diagnostics.slots[1] == CONFIG_SLOT_IO_ERROR);
        CHECK(s_manager.diagnostics.last_result != SYS_OK);
        CHECK(s_model.erases == 0U && s_model.programs == 0U);
    }
    return true;
}

static bool Test_ProgramAndVerifyFailures(void)
{
    uint32_t before;

    CHECK(Model_Seed());
    CHECK(Stage_Changed(0U));
    s_model.fault = FAULT_SHORT_BODY;
    CHECK(ConfigManager_Poll(&s_manager, 3000U, 2000U) == SYS_ERR_PROTOCOL);
    CHECK(s_manager.diagnostics.write_blocked && !s_manager.diagnostics.completion_unknown);
    CHECK(s_model.programs == 1U && memcmp(s_saved, s_model.flash[0], CONFIG_SLOT_BYTES) == 0);
    CHECK(Model_Seed());
    CHECK(Stage_Changed(0U));
    s_model.fault = FAULT_READ_CORRUPT;
    s_model.read_at = 3U;
    CHECK(ConfigManager_Poll(&s_manager, 3000U, 2000U) == SYS_ERR_PROTOCOL);
    CHECK(s_model.programs == 1U && s_manager.diagnostics.outcome == CONFIG_OUTCOME_UNCOMMITTED);
    CHECK(Model_Seed());
    CHECK(Stage_Changed(0U));
    s_model.fault = FAULT_READ_CORRUPT;
    s_model.read_at = 4U;
    CHECK(ConfigManager_Poll(&s_manager, 3000U, 2000U) != SYS_OK);
    CHECK(s_manager.diagnostics.completion_unknown && s_manager.diagnostics.outcome == CONFIG_OUTCOME_UNKNOWN);
    before = s_model.reads + s_model.erases + s_model.programs;
    CHECK(ConfigManager_Poll(&s_manager, 9000U, 2000U) == SYS_ERR_NOT_SUPPORTED);
    CHECK(ConfigManager_Load(&s_manager, 2000U) == SYS_ERR_ALREADY_EXISTS);
    CHECK(Model_InitManager(&s_manager, true) == SYS_ERR_ALREADY_EXISTS);
    CHECK(ConfigManager_DiscardStaged(&s_manager, 1U) == SYS_ERR_INVALID_STATE);
    CHECK(before == s_model.reads + s_model.erases + s_model.programs);
    return true;
}

static bool Test_BackupAndExternalChange(void)
{
    CHECK(Model_Seed());
    CHECK(Stage_Changed(0U));
    s_model.backup_allowed = false;
    CHECK(ConfigManager_Poll(&s_manager, 3000U, 2000U) == SYS_ERR_NOT_SUPPORTED);
    CHECK(s_model.erases == 0U && s_model.programs == 0U);
    CHECK(memcmp(s_saved, s_model.flash[0], CONFIG_SLOT_BYTES) == 0);
    CHECK(Model_Seed());
    CHECK(Stage_Changed(0U));
    CHECK(Config_EncodeSlot(&s_defaults, 99U, true, s_model.flash[1]) == SYS_OK);
    CHECK(ConfigManager_Poll(&s_manager, 3000U, 2000U) == SYS_ERR_INVALID_STATE);
    CHECK(s_model.erases == 0U && s_model.programs == 0U);
    return true;
}

static bool Test_DeadlineWrap(void)
{
    CHECK(Model_Seed());
    CHECK(Stage_Changed(UINT32_MAX - 2000U));
    CHECK(ConfigManager_Poll(&s_manager, 998U, 2000U) == SYS_ERR_BUSY);
    CHECK(ConfigManager_Poll(&s_manager, 999U, 2000U) == SYS_OK);
    CHECK(Model_Seed());
    CHECK(Stage_Changed(0U));
    s_model.tick = UINT32_MAX - 8U;
    s_model.latency = 5U;
    CHECK(ConfigManager_Poll(&s_manager, 3000U, 11U) == SYS_ERR_TIMEOUT);
    CHECK(s_model.erases == 1U && s_model.programs == 0U);
    CHECK(s_model.smallest_budget == 1U);
    CHECK(memcmp(s_saved, s_model.flash[0], CONFIG_SLOT_BYTES) == 0);
    return true;
}

static bool Test_AllPowerCuts(void)
{
    const FaultKind_t kinds[] = {FAULT_ERASE, FAULT_BODY, FAULT_COMMIT};
    const uint32_t lengths[] = {CONFIG_SLOT_BYTES, CONFIG_BODY_BYTES, CONFIG_COMMIT_BYTES};
    ConfigValues_t changed;
    uint32_t phase;
    uint32_t cut;
    uint32_t commands;

    for (phase = 0U; phase < 3U; ++phase)
    {
        for (cut = 0U; cut <= lengths[phase]; ++cut)
        {
            CHECK(Model_Seed());
            CHECK(Stage_Changed(0U));
            changed = s_manager.current;
            s_model.fault = kinds[phase];
            s_model.cut = cut;
            CHECK(ConfigManager_Poll(&s_manager, 3000U, 2000U) == SYS_ERR_IO);
            CHECK(s_manager.diagnostics.completion_unknown && s_manager.diagnostics.write_blocked);
            CHECK(s_manager.diagnostics.first_error == SYS_ERR_IO);
            CHECK(s_manager.diagnostics.cleanup_result == (phase == 0U ? SYS_OK : SYS_ERR_TIMEOUT));
            CHECK(s_manager.diagnostics.sequence == 7U && s_manager.persisted.oled[1] == 1U);
            CHECK(memcmp(s_saved, s_model.flash[0], CONFIG_SLOT_BYTES) == 0);
            commands = s_model.erases + s_model.programs;
            CHECK(ConfigManager_Poll(&s_manager, 9000U, 2000U) == SYS_ERR_NOT_SUPPORTED);
            CHECK(commands == s_model.erases + s_model.programs);
            s_model.fault = FAULT_NONE;
            CHECK(Model_InitManager(&s_reboot, true) == SYS_OK);
            CHECK(ConfigManager_Load(&s_reboot, 2000U) == SYS_OK);
            CHECK(s_reboot.persisted_valid);
            CHECK(Config_ModelEqual(&s_reboot.current, &s_defaults) || Config_ModelEqual(&s_reboot.current, &changed));
            CHECK(!s_reboot.diagnostics.write_blocked);
            ++s_cut_points;
        }
    }
    CHECK(s_cut_points == 4295U);
    return true;
}

int main(void)
{
    const struct { const char *name; bool (*run)(void); } cases[] =
    {
        {"crc_codec_all_byte_corruption", Test_CrcCodec},
        {"field_bounds_and_profiles", Test_Fields},
        {"equal_wrap_half_turn_conflict", Test_Selection},
        {"default_no_physical_backend", Test_DefaultAndNoBackend},
        {"debounce_owner_quiescence", Test_DebounceAndOwnership},
        {"save_reboot_no_change_alternation", Test_SaveRebootAndNoChange},
        {"preferences_and_revision", Test_PreferencesAndRevision},
        {"unsupported_and_corrupt_defaults", Test_UnsupportedAndCorrupt},
        {"io_short_primary_cleanup", Test_ReadFailures},
        {"body_final_verify_unknown_latch", Test_ProgramAndVerifyFailures},
        {"durable_backup_and_external_change", Test_BackupAndExternalChange},
        {"deadline_and_tick_wrap", Test_DeadlineWrap},
        {"every_erase_body_commit_cut", Test_AllPowerCuts}
    };
    uint32_t i;
    uint32_t failed = 0U;

    for (i = 0U; i < sizeof(cases) / sizeof(cases[0]); ++i)
    {
        uint32_t before = s_assertions;
        bool passed = cases[i].run();

        printf("CASE:%u:%s:%s:%u\n", (unsigned)i, cases[i].name,
            passed ? "PASS" : "FAIL", (unsigned)(s_assertions - before));
        if (!passed)
            ++failed;
    }
    printf("COMPLETE:cases=%u,failed=%u,assertions=%u,cut_points=%u,manager_bytes=%u\n",
        (unsigned)(sizeof(cases) / sizeof(cases[0])), (unsigned)failed,
        (unsigned)s_assertions, (unsigned)s_cut_points, (unsigned)sizeof(ConfigManager_t));
    return failed != 0U ? 1 : 0;
}
