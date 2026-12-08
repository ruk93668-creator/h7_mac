#include "config_qflash.h"
#include "qf1_nor_model.h"
#include "bsp_qspi.h"
#include <stdio.h>
#include <string.h>

//全部数据是合成NOR与BSP桩，不使用调试器或物理Flash。
static TestNor_t s_nor;
static ConfigQflash_t s_storage;
static QflashBackup_t s_journal;
static ConfigManager_t s_manager;
static ConfigBackend_t s_backend;
static ConfigValues_t s_defaults;
static uint8_t s_original[CONFIG_SLOT_BYTES];
static uint8_t s_active[CONFIG_SLOT_BYTES];
static uint8_t s_image[CONFIG_SLOT_BYTES];
static TestNorEvent_t s_success_trace[TEST_NOR_EVENTS];
static uint32_t s_success_events;
static uint32_t s_assertions, s_cuts, s_cases, s_failed;
static bool s_owner = true, s_quiet = true;
static uint32_t s_bsp_init, s_bsp_reads, s_platform_tick;
static bool s_platform_moves = true;
static uint32_t s_bsp_address, s_bsp_size;
static SysResult_t s_bsp_read_result = SYS_OK;

#define CHECK(value) do { ++s_assertions; if (!(value)) { printf("FAIL:%d:%s\n", __LINE__, #value); return false; } } while (0)
#define BUDGET 10000U

uint32_t Platform_TimeGetMs(void)
{
    if (s_platform_moves)
        ++s_platform_tick;
    return s_platform_tick;
}

SysResult_t BSP_QSPI_Init(void)
{
    ++s_bsp_init;
    return SYS_OK;
}

SysResult_t BSP_QSPI_Read(BspQspiReadMode_t mode, uint32_t address, void *data,
    uint32_t size, uint32_t *completed, uint32_t budget)
{
    ++s_bsp_reads;
    s_bsp_address = address;
    s_bsp_size = size;
    if (mode != BSP_QSPI_READ_FAST || budget == 0U || address >= TEST_NOR_CAPACITY ||
        size > TEST_NOR_CAPACITY - address)
        return SYS_ERR_INVALID_ARG;
    if (s_bsp_read_result != SYS_OK)
        return s_bsp_read_result;
    memcpy(data, s_nor.bytes + address, size);
    *completed = size;
    return SYS_OK;
}

SysResult_t BSP_QSPI_GetDiagnostics(BspQspiDiagnostics_t *diagnostics)
{
    memset(diagnostics, 0, sizeof(*diagnostics));
    diagnostics->read_address = s_bsp_address;
    diagnostics->read_requested = s_bsp_size;
    diagnostics->read_result = s_bsp_read_result;
    diagnostics->read_cleanup_result = SYS_ERR_TIMEOUT;
    return SYS_OK;
}

//只在离线模型绑定专用BSP调用，公共接口仍按原测试拒绝写入。
static SysResult_t Test_ConfigBspWrite(bool erase, uint32_t address, const void *data,
    uint32_t size, uint32_t budget, BspQspiWriteDiagnostics_t *diag)
{
    QflashNor_t model;
    QflashNorIo_t io = {0};
    SysResult_t result;

    TestNor_Bind(&s_nor, &model);
    result = erase ? model.erase(model.context, address, data, size, budget, &io) :
        model.program(model.context, address, data, size, budget, &io);
    memset(diag, 0, sizeof(*diag));
    diag->completed = io.completed;
    diag->cleanup_result = io.cleanup_result;
    diag->flash_completion_unknown = io.completion_unknown ? 1U : 0U;
    return result;
}

SysResult_t BSP_QSPI_ConfigProgram(uint32_t address, const void *data, uint32_t size,
    uint32_t budget, BspQspiWriteDiagnostics_t *diag)
{
    return Test_ConfigBspWrite(false, address, data, size, budget, diag);
}

SysResult_t BSP_QSPI_ConfigErase(uint32_t address, const void *data, uint32_t size,
    uint32_t budget, BspQspiWriteDiagnostics_t *diag)
{
    return Test_ConfigBspWrite(true, address, data, size, budget, diag);
}

static SysResult_t Guard(void *context, ConfigAccess_t operation)
{
    (void)context;
    if (!s_owner)
        return SYS_ERR_INVALID_STATE;
    return operation == CONFIG_ACCESS_COMMIT && !s_quiet ? SYS_ERR_BUSY : SYS_OK;
}

static void Reset(void)
{
    TestNor_Reset(&s_nor);
    memset(&s_storage, 0, sizeof(s_storage));
    memset(&s_journal, 0, sizeof(s_journal));
    memset(&s_manager, 0, sizeof(s_manager));
    memset(&s_backend, 0, sizeof(s_backend));
    Config_ModelDefaults(&s_defaults, true);
    s_owner = true;
    s_quiet = true;
}

//只设置启动前的合成Flash原字节，后续变更一律经被测公开接口。
static void Seed(uint32_t target, bool nonuniform)
{
    uint32_t other = target == QFLASH_CONFIG_A ? QFLASH_CONFIG_B : QFLASH_CONFIG_A;
    uint32_t index, value = 0x41C64E6DU;

    (void)Config_EncodeSlot(&s_defaults, 9U, true, s_nor.bytes + other);
    if (nonuniform)
    {
        for (index = 0U; index < CONFIG_SLOT_BYTES; ++index)
        {
            value ^= value << 13U;
            value ^= value >> 17U;
            value ^= value << 5U;
            s_nor.bytes[target + index] = (uint8_t)value;
        }
    }
    else
        (void)Config_EncodeSlot(&s_defaults, 8U, true, s_nor.bytes + target);
    memcpy(s_original, s_nor.bytes + target, CONFIG_SLOT_BYTES);
    memcpy(s_active, s_nor.bytes + other, CONFIG_SLOT_BYTES);
}

static bool Bind(bool writable, uint32_t pool_records)
{
    QflashNor_t nor;
    QflashBackupPool_t pool = {TEST_POOL_START, pool_records * TEST_POOL_RECORD_BYTES, 0x51463131U};
    ConfigGuard_t guard = {NULL, Guard};

    TestNor_Bind(&s_nor, &nor);
    CHECK(ConfigQflash_Init(&s_storage, &nor, writable ? &pool : NULL,
        writable ? &s_journal : NULL, &s_backend) == SYS_OK);
    CHECK(ConfigManager_Init(&s_manager, &s_defaults, &s_backend, &guard) == SYS_OK);
    CHECK(ConfigManager_Load(&s_manager, BUDGET) == SYS_OK);
    return true;
}

static bool Stage(uint32_t value)
{
    ConfigValues_t current;
    ConfigDiagnostics_t diagnostics;

    CHECK(ConfigManager_GetCurrent(&s_manager, &current) == SYS_OK);
    CHECK(ConfigManager_GetDiagnostics(&s_manager, &diagnostics) == SYS_OK);
    CHECK(Config_SetPreference(&current, CONFIG_PREF_LAYOUT, value) == SYS_OK);
    CHECK(ConfigManager_Stage(&s_manager, &current, diagnostics.revision, s_nor.now) == SYS_OK);
    s_nor.now += CONFIG_DEBOUNCE_MS;
    return true;
}

static bool HealthyStats(void)
{
    CHECK(s_nor.forbidden_mutations == 0U);
    CHECK(s_nor.post_fault_writes == 0U);
    CHECK(s_nor.reused_pages == 0U);
    CHECK(s_nor.wrong_preimages == 0U);
    CHECK(s_nor.increased_budget == 0U);
    return true;
}

static bool Test_PublicReadOnly(void)
{
    const QflashNor_t *nor = QflashNor_GetBsp();
    QflashNorIo_t io;
    ConfigIoResult_t config_io;
    ConfigQflash_t storage = {0};
    ConfigBackend_t backend;
    uint32_t reads;

    Reset();
    Seed(QFLASH_CONFIG_B, true);
    CHECK(nor != NULL && nor->read != NULL && nor->program == NULL && nor->erase == NULL);
    CHECK(QflashNor_Read(nor, QFLASH_CONFIG_A, s_image, sizeof(s_image), BUDGET, &io) == SYS_ERR_INVALID_STATE);
    CHECK(s_bsp_reads == 0U);
    CHECK(QflashNor_OpenBsp() == SYS_OK && s_bsp_init == 1U);
    CHECK(QflashNor_OpenBsp() == SYS_OK && s_bsp_init == 1U);
    CHECK(ConfigQflash_Init(&storage, nor, NULL, NULL, &backend) == SYS_OK);
    CHECK(backend.erase == NULL && backend.program == NULL);
    CHECK(backend.read(backend.context, 0U, 0U, s_image, sizeof(s_image), BUDGET, &config_io) == SYS_OK);
    CHECK(s_bsp_address == QFLASH_CONFIG_A && memcmp(s_image, s_nor.bytes + QFLASH_CONFIG_A, sizeof(s_image)) == 0);
    CHECK(backend.read(backend.context, 1U, 0U, s_image, sizeof(s_image), BUDGET, &config_io) == SYS_OK);
    CHECK(s_bsp_address == QFLASH_CONFIG_B);
    reads = s_bsp_reads;
    CHECK(QflashNor_Read(nor, 0x90FFC000U, s_image, sizeof(s_image), BUDGET, &io) == SYS_ERR_INVALID_ARG);
    CHECK(backend.read(backend.context, 2U, 0U, s_image, 1U, BUDGET, &config_io) == SYS_ERR_INVALID_ARG);
    CHECK(backend.read(backend.context, 0x90FFC000U, 0U, s_image, 1U, BUDGET, &config_io) == SYS_ERR_INVALID_ARG);
    CHECK(s_bsp_reads == reads);
    CHECK(QflashNor_Program(nor, QFLASH_CONFIG_A, s_image, 1U, BUDGET, &io) == SYS_ERR_NOT_SUPPORTED);
    CHECK(QflashNor_Erase(nor, QFLASH_CONFIG_A, s_image, CONFIG_SLOT_BYTES, BUDGET, &io) == SYS_ERR_NOT_SUPPORTED);
    s_bsp_read_result = SYS_ERR_IO;
    CHECK(QflashNor_Read(nor, QFLASH_CONFIG_A, s_image, sizeof(s_image), BUDGET, &io) == SYS_ERR_IO);
    CHECK(io.primary_result == SYS_ERR_IO && io.cleanup_result == SYS_ERR_TIMEOUT);
    s_bsp_read_result = SYS_OK;
    CHECK(Bind(false, TEST_POOL_RECORDS));
    CHECK(Stage(1U));
    CHECK(ConfigManager_Poll(&s_manager, s_nor.now, BUDGET) == SYS_ERR_NOT_SUPPORTED);
    CHECK(s_nor.program_calls == 0U && s_nor.erase_calls == 0U);
    return true;
}

static bool Test_SaveBothTargets(void)
{
    uint32_t target;

    for (target = QFLASH_CONFIG_A; target <= QFLASH_CONFIG_B; target += CONFIG_SLOT_BYTES)
    {
        ConfigDiagnostics_t diagnostics;
        ConfigValues_t values;
        ConfigSlotInfo_t info;
        uint32_t other = target == QFLASH_CONFIG_A ? QFLASH_CONFIG_B : QFLASH_CONFIG_A;

        Reset();
        Seed(target, true);
        CHECK(Bind(true, TEST_POOL_RECORDS));
        CHECK(Stage(1U));
        TestNor_ResetObservation(&s_nor);
        CHECK(ConfigManager_Poll(&s_manager, s_nor.now, BUDGET) == SYS_OK);
        CHECK(ConfigManager_GetDiagnostics(&s_manager, &diagnostics) == SYS_OK);
        CHECK(diagnostics.outcome == CONFIG_OUTCOME_COMMITTED && !diagnostics.write_blocked);
        CHECK(diagnostics.target_slot == (target == QFLASH_CONFIG_A ? 0U : 1U));
        CHECK(ConfigManager_GetPersisted(&s_manager, &values) == SYS_OK && values.oled[0] == 1U);
        CHECK(Config_DecodeSlot(s_nor.bytes + target, &info) == SYS_OK && info.state == CONFIG_SLOT_VALID && info.sequence == 10U);
        CHECK(memcmp(s_nor.bytes + other, s_active, CONFIG_SLOT_BYTES) == 0);
        CHECK(memcmp(s_nor.bytes + TEST_POOL_START + CONFIG_SLOT_BYTES, s_original, CONFIG_SLOT_BYTES) == 0);
        CHECK(memcmp(s_original, s_active, CONFIG_SLOT_BYTES) != 0);
        CHECK(s_nor.target_erases == 1U && s_nor.target_programs == 2U && s_nor.journal_programs != 0U);
        CHECK(HealthyStats());
        if (target == QFLASH_CONFIG_B)
        {
            s_success_events = s_nor.events_count;
            memcpy(s_success_trace, s_nor.events, s_success_events * sizeof(s_success_trace[0]));
        }
        printf("STATS:target=%08lX,io=%lu,reads=%lu,journal_programs=%lu,target_programs=%lu,target_erases=%lu\n",
            (unsigned long)target, (unsigned long)s_nor.events_count, (unsigned long)s_nor.read_calls,
            (unsigned long)s_nor.journal_programs, (unsigned long)s_nor.target_programs, (unsigned long)s_nor.target_erases);
    }
    return true;
}

static bool Test_StaleAndOtherPreimage(void)
{
    ConfigIoResult_t io;

    Reset();
    Seed(QFLASH_CONFIG_B, true);
    CHECK(Bind(true, TEST_POOL_RECORDS));
    TestNor_ResetObservation(&s_nor);
    CHECK(s_backend.erase(s_backend.context, 1U, s_nor.bytes + QFLASH_CONFIG_A,
        CONFIG_SLOT_BYTES, BUDGET, &io) == SYS_ERR_PROTOCOL);
    CHECK(s_nor.program_calls == 0U && s_nor.erase_calls == 0U);
    CHECK(memcmp(s_nor.bytes + QFLASH_CONFIG_B, s_original, CONFIG_SLOT_BYTES) == 0);
    Reset();
    Seed(QFLASH_CONFIG_B, true);
    CHECK(Bind(true, TEST_POOL_RECORDS));
    s_nor.bytes[QFLASH_CONFIG_B + CONFIG_SLOT_BYTES - 1U] ^= 0x01U;
    TestNor_ResetObservation(&s_nor);
    CHECK(s_backend.erase(s_backend.context, 1U, s_original,
        CONFIG_SLOT_BYTES, BUDGET, &io) == SYS_ERR_PROTOCOL);
    CHECK(s_nor.program_calls == 0U && s_nor.erase_calls == 0U);
    return true;
}

static bool Test_WholeBlankPairAndCapacity(void)
{
    ConfigDiagnostics_t diagnostics;
    uint32_t n;

    Reset();
    Seed(QFLASH_CONFIG_B, true);
    //元数据全FF不足以证明一条8KiB记录空闲，污染数据扇区最后字节。
    s_nor.bytes[TEST_POOL_START + TEST_POOL_RECORD_BYTES - 1U] = 0U;
    CHECK(Bind(true, TEST_POOL_RECORDS));
    CHECK(Stage(1U));
    TestNor_ResetObservation(&s_nor);
    CHECK(ConfigManager_Poll(&s_manager, s_nor.now, BUDGET) != SYS_OK);
    CHECK(s_nor.target_erases == 0U && s_nor.target_programs == 0U && s_nor.program_calls == 0U);
    CHECK(memcmp(s_nor.bytes + QFLASH_CONFIG_B, s_original, CONFIG_SLOT_BYTES) == 0);

    Reset();
    Seed(QFLASH_CONFIG_B, true);
    CHECK(Bind(true, TEST_POOL_RECORDS));
    for (n = 0U; n < TEST_POOL_RECORDS; ++n)
    {
        CHECK(Stage((n & 1U) == 0U ? 1U : 0U));
        TestNor_ResetObservation(&s_nor);
        CHECK(ConfigManager_Poll(&s_manager, s_nor.now, BUDGET) == SYS_OK);
        CHECK(HealthyStats());
    }
    CHECK(Stage(0U));
    TestNor_ResetObservation(&s_nor);
    CHECK(ConfigManager_Poll(&s_manager, s_nor.now, BUDGET) == SYS_ERR_NO_RESOURCE);
    CHECK(ConfigManager_GetDiagnostics(&s_manager, &diagnostics) == SYS_OK && diagnostics.write_blocked);
    CHECK(s_nor.program_calls == 0U && s_nor.erase_calls == 0U);
    return true;
}

static bool Test_RebootDoneAndPending(void)
{
    ConfigIoResult_t io;
    QflashNor_t nor;
    static QflashBackup_t scan;
    QflashNorIo_t journal_io;
    QflashBackupPool_t pool = {TEST_POOL_START, TEST_POOL_BYTES, 0x51463131U};

    Reset();
    Seed(QFLASH_CONFIG_B, true);
    CHECK(Bind(true, TEST_POOL_RECORDS));
    CHECK(Stage(1U));
    CHECK(ConfigManager_Poll(&s_manager, s_nor.now, BUDGET) == SYS_OK);
    TestNor_PowerCycle(&s_nor);
    memset(&s_storage, 0, sizeof(s_storage));
    memset(&s_journal, 0, sizeof(s_journal));
    memset(&s_manager, 0, sizeof(s_manager));
    CHECK(Bind(true, TEST_POOL_RECORDS));
    CHECK(Stage(0U));
    TestNor_ResetObservation(&s_nor);
    CHECK(ConfigManager_Poll(&s_manager, s_nor.now, BUDGET) == SYS_OK);
    CHECK(s_nor.events[0].kind == TEST_NOR_READ);
    CHECK(HealthyStats());
    CHECK(memcmp(s_nor.bytes + TEST_POOL_START + CONFIG_SLOT_BYTES, s_original, CONFIG_SLOT_BYTES) == 0);

    Reset();
    Seed(QFLASH_CONFIG_B, true);
    CHECK(Bind(true, TEST_POOL_RECORDS));
    CHECK(s_backend.erase(s_backend.context, 1U, s_original, CONFIG_SLOT_BYTES, BUDGET, &io) == SYS_OK);
    //目标还未写新配置，掉电后INTENT没有DONE，不能重新获得写资格。
    TestNor_PowerCycle(&s_nor);
    TestNor_Bind(&s_nor, &nor);
    memset(&scan, 0, sizeof(scan));
    CHECK(QflashBackup_Init(&scan, &nor, &pool) == SYS_OK);
    CHECK(QflashBackup_Begin(&scan, QFLASH_CONFIG_B, s_nor.bytes + QFLASH_CONFIG_B,
        BUDGET, &journal_io) != SYS_OK);
    CHECK(s_nor.program_calls == 0U && s_nor.erase_calls == 0U);
    return true;
}

static bool Test_ParametersAndProtected(void)
{
    static const QflashBackupPool_t invalid[] = {
        {0x00000000U, 8192U, 1U}, {0x00800000U, 8192U, 1U},
        {0x00EFFFFFU, 8192U, 1U}, {0x00FFB000U, 8192U, 1U},
        {QFLASH_CONFIG_A, 8192U, 1U}, {0x00FFE000U, 8192U, 1U},
        {0x90200000U, 8192U, 1U}, {TEST_POOL_START, 4096U, 1U},
        {TEST_POOL_START, 8192U, 0U}
    };
    QflashNor_t nor;
    ConfigIoResult_t io;
    uint32_t n;

    Reset();
    TestNor_Bind(&s_nor, &nor);
    for (n = 0U; n < sizeof(invalid) / sizeof(invalid[0]); ++n)
    {
        ConfigQflash_t rejected = {0};
        static QflashBackup_t journal;
        ConfigBackend_t backend;

        memset(&journal, 0, sizeof(journal));
        CHECK(ConfigQflash_Init(&rejected, &nor, &invalid[n], &journal, &backend) != SYS_OK);
        CHECK(s_nor.read_calls == 0U && s_nor.program_calls == 0U && s_nor.erase_calls == 0U);
    }
    CHECK(Bind(true, TEST_POOL_RECORDS));
    TestNor_ResetObservation(&s_nor);
    CHECK(s_backend.read(s_backend.context, 2U, 0U, s_image, 1U, BUDGET, &io) == SYS_ERR_INVALID_ARG);
    CHECK(s_backend.read(s_backend.context, 0U, CONFIG_SLOT_BYTES - 1U, s_image, 2U, BUDGET, &io) == SYS_ERR_INVALID_ARG);
    CHECK(s_backend.erase(s_backend.context, 0x90FFC000U, s_image, CONFIG_SLOT_BYTES, BUDGET, &io) == SYS_ERR_INVALID_ARG);
    CHECK(s_backend.program(s_backend.context, 0U, 0U, s_image, CONFIG_BODY_BYTES, BUDGET, &io) == SYS_ERR_INVALID_STATE);
    CHECK(s_nor.events_count == 0U);
    return true;
}

static bool Test_BudgetAndWrap(void)
{
    ConfigDiagnostics_t diagnostics;

    Reset();
    Seed(QFLASH_CONFIG_B, true);
    s_nor.now = UINT32_MAX - 1000U;
    CHECK(Bind(true, TEST_POOL_RECORDS));
    CHECK(Stage(1U));
    TestNor_ResetObservation(&s_nor);
    CHECK(ConfigManager_Poll(&s_manager, s_nor.now, BUDGET) == SYS_OK);
    CHECK(HealthyStats());

    Reset();
    Seed(QFLASH_CONFIG_B, true);
    CHECK(Bind(true, TEST_POOL_RECORDS));
    CHECK(Stage(1U));
    TestNor_ResetObservation(&s_nor);
    CHECK(ConfigManager_Poll(&s_manager, s_nor.now, 3U) == SYS_ERR_TIMEOUT);
    CHECK(ConfigManager_GetDiagnostics(&s_manager, &diagnostics) == SYS_OK && diagnostics.write_blocked);
    CHECK(s_nor.target_erases == 0U && s_nor.target_programs == 0U);
    return true;
}

//重启扫描必须拒绝已使用记录的损坏、空洞及没有终结的旧意图。
static bool Test_RebootJournalValidation(void)
{
    static uint8_t saved_slots[2U * CONFIG_SLOT_BYTES];
    uint32_t variant;

    for (variant = 0U; variant < 6U; ++variant)
    {
        ConfigDiagnostics_t diagnostics;

        Reset();
        Seed(QFLASH_CONFIG_B, true);
        CHECK(Bind(true, TEST_POOL_RECORDS));
        CHECK(Stage(1U));
        CHECK(ConfigManager_Poll(&s_manager, s_nor.now, BUDGET) == SYS_OK);
        memcpy(saved_slots, s_nor.bytes + QFLASH_CONFIG_A, sizeof(saved_slots));
        //以下是重启前持久介质故障样本，不声称物理NOR能够执行零到一变更。
        if (variant == 0U)
            s_nor.bytes[TEST_POOL_START + 48U] ^= 0x01U;
        else if (variant == 1U)
            s_nor.bytes[TEST_POOL_START + CONFIG_SLOT_BYTES + 3973U] ^= 0x04U;
        else if (variant == 2U)
            s_nor.bytes[TEST_POOL_START + 6U * QFLASH_NOR_PAGE_BYTES] = 0U;
        else if (variant == 3U)
        {
            memcpy(s_nor.bytes + TEST_POOL_START + TEST_POOL_RECORD_BYTES,
                s_nor.bytes + TEST_POOL_START, TEST_POOL_RECORD_BYTES);
            memset(s_nor.bytes + TEST_POOL_START, 0xFF, TEST_POOL_RECORD_BYTES);
        }
        else if (variant == 4U)
            memset(s_nor.bytes + TEST_POOL_START + 4U * QFLASH_NOR_PAGE_BYTES,
                0xFF, 2U * QFLASH_NOR_PAGE_BYTES);
        else
            s_nor.bytes[TEST_POOL_START + 5U * QFLASH_NOR_PAGE_BYTES + 12U] ^= 0x40U;
        TestNor_PowerCycle(&s_nor);
        memset(&s_storage, 0, sizeof(s_storage));
        memset(&s_journal, 0, sizeof(s_journal));
        memset(&s_manager, 0, sizeof(s_manager));
        CHECK(Bind(true, TEST_POOL_RECORDS));
        CHECK(Stage(0U));
        TestNor_ResetObservation(&s_nor);
        CHECK(ConfigManager_Poll(&s_manager, s_nor.now, BUDGET) != SYS_OK);
        CHECK(ConfigManager_GetDiagnostics(&s_manager, &diagnostics) == SYS_OK && diagnostics.write_blocked);
        CHECK(s_nor.program_calls == 0U && s_nor.erase_calls == 0U);
        CHECK(memcmp(s_nor.bytes + QFLASH_CONFIG_A, saved_slots, sizeof(saved_slots)) == 0);
        CHECK(HealthyStats());
        printf("REBOOT_REJECT:variant=%lu,programs=%lu,erases=%lu\n", (unsigned long)variant,
            (unsigned long)s_nor.program_calls, (unsigned long)s_nor.erase_calls);
    }
    return true;
}

static bool Test_AllPhaseCuts(void)
{
    uint32_t ordinal, fault;
    uint32_t erase_ordinal = 0U;

    CHECK(s_success_events != 0U);
    for (ordinal = 1U; ordinal <= s_success_events; ++ordinal)
        if (s_success_trace[ordinal - 1U].kind == TEST_NOR_ERASE)
            erase_ordinal = ordinal;
    CHECK(erase_ordinal != 0U);
    for (ordinal = 1U; ordinal <= s_success_events; ++ordinal)
    {
        uint32_t kind = s_success_trace[ordinal - 1U].kind;
        for (fault = TEST_FAULT_ERROR_BEFORE; fault <= TEST_FAULT_CORRUPT_READ; ++fault)
        {
            ConfigDiagnostics_t diagnostics;
            ConfigValues_t value;
            uint32_t writes;
            SysResult_t result;

            if ((fault == TEST_FAULT_CORRUPT_READ && kind != TEST_NOR_READ) ||
                (fault == TEST_FAULT_UNKNOWN_AFTER && kind == TEST_NOR_READ))
                continue;
            Reset();
            Seed(QFLASH_CONFIG_B, true);
            CHECK(Bind(true, TEST_POOL_RECORDS));
            CHECK(Stage(1U));
            TestNor_ResetObservation(&s_nor);
            s_nor.fail_ordinal = ordinal;
            s_nor.fault = (TestNorFault_t)fault;
            s_nor.fault_completed = s_success_trace[ordinal - 1U].size / 2U;
            result = ConfigManager_Poll(&s_manager, s_nor.now, BUDGET);
            ++s_cuts;
            CHECK(result != SYS_OK);
            CHECK(ConfigManager_GetDiagnostics(&s_manager, &diagnostics) == SYS_OK);
            CHECK(diagnostics.write_blocked && diagnostics.first_error != SYS_OK);
            CHECK(ConfigManager_GetPersisted(&s_manager, &value) == SYS_OK && value.oled[0] == s_defaults.oled[0]);
            CHECK(memcmp(s_nor.bytes + QFLASH_CONFIG_A, s_active, CONFIG_SLOT_BYTES) == 0);
            CHECK(s_nor.post_fault_writes == 0U && s_nor.forbidden_mutations == 0U);
            if (ordinal < erase_ordinal)
                CHECK(s_nor.target_erases == 0U && s_nor.target_programs == 0U);
            if (fault == TEST_FAULT_CLEANUP)
                CHECK(diagnostics.cleanup_result == SYS_ERR_TIMEOUT);
            if (fault == TEST_FAULT_UNKNOWN_AFTER)
                CHECK(diagnostics.completion_unknown && diagnostics.outcome == CONFIG_OUTCOME_UNKNOWN);
            writes = s_nor.program_calls + s_nor.erase_calls;
            CHECK(ConfigManager_Poll(&s_manager, s_nor.now + CONFIG_DEBOUNCE_MS, BUDGET) == SYS_ERR_NOT_SUPPORTED);
            CHECK(s_nor.program_calls + s_nor.erase_calls == writes);
            printf("CUT:ordinal=%lu,kind=%lu,address=%08lX,fault=%lu,result=%ld,target_erases=%lu,target_programs=%lu,postfault=%lu,first=%ld,cleanup=%ld,unknown=%lu,completed=%lu\n",
                (unsigned long)ordinal, (unsigned long)kind, (unsigned long)s_success_trace[ordinal - 1U].address,
                (unsigned long)fault, (long)result, (unsigned long)s_nor.target_erases,
                (unsigned long)s_nor.target_programs, (unsigned long)s_nor.post_fault_writes,
                (long)diagnostics.first_error, (long)diagnostics.cleanup_result,
                (unsigned long)diagnostics.completion_unknown, (unsigned long)diagnostics.completed);
        }
    }
    return true;
}

static void Run(uint32_t id, const char *name, bool (*function)(void))
{
    uint32_t before = s_assertions;
    bool passed = function();

    ++s_cases;
    if (!passed)
        ++s_failed;
    printf("CASE:%lu:%s:%s:%lu\n", (unsigned long)id, name, passed ? "PASS" : "FAIL", (unsigned long)(s_assertions - before));
}

//直接使用产品NOR端口，首次空槽提交、立即重读启动、再保存且保留旧槽。
static bool Test_ExplicitProductCommit(void)
{
    const QflashBackupPool_t pool = {QFLASH_CONFIG_BACKUP_BASE,
        QFLASH_CONFIG_BACKUP_BYTES, QFLASH_CONFIG_BACKUP_VOLUME};
    const ConfigGuard_t guard = {NULL, Guard};
    ConfigValues_t value;
    ConfigDiagnostics_t facts;
    uint32_t writes;

    Reset();
    CHECK(ConfigQflash_Init(&s_storage, QflashNor_GetConfigBsp(), &pool, &s_journal, &s_backend) == SYS_OK);
    CHECK(ConfigManager_Init(&s_manager, &s_defaults, &s_backend, &guard) == SYS_OK);
    CHECK(ConfigManager_Load(&s_manager, BUDGET) == SYS_OK);
    CHECK(ConfigManager_Commit(&s_manager, BUDGET) == SYS_OK);
    CHECK(ConfigManager_GetPersisted(&s_manager, &value) == SYS_OK);
    CHECK(Config_ModelEqual(&value, &s_defaults));
    writes = s_nor.program_calls;
    CHECK(ConfigManager_Commit(&s_manager, BUDGET) == SYS_OK);
    CHECK(s_nor.program_calls == writes);

    CHECK(ConfigManager_GetDiagnostics(&s_manager, &facts) == SYS_OK);
    value.oled[1] = 2U;
    CHECK(ConfigManager_Stage(&s_manager, &value, facts.revision, s_nor.now) == SYS_OK);
    s_quiet = false;
    CHECK(ConfigManager_Commit(&s_manager, BUDGET) == SYS_ERR_BUSY);
    CHECK(s_nor.program_calls == writes);
    s_quiet = true;
    CHECK(ConfigManager_Commit(&s_manager, BUDGET) == SYS_OK);
    CHECK(s_journal.next_record == 2U);
    CHECK(s_nor.forbidden_mutations == 0U && s_nor.wrong_preimages == 0U);
    memset(&s_storage, 0, sizeof(s_storage));
    memset(&s_journal, 0, sizeof(s_journal));
    memset(&s_manager, 0, sizeof(s_manager));
    CHECK(ConfigQflash_Init(&s_storage, QflashNor_GetConfigBsp(), &pool, &s_journal, &s_backend) == SYS_OK);
    CHECK(ConfigManager_Init(&s_manager, &s_defaults, &s_backend, &guard) == SYS_OK);
    CHECK(ConfigManager_Load(&s_manager, BUDGET) == SYS_OK);
    CHECK(ConfigManager_GetPersisted(&s_manager, &value) == SYS_OK && value.oled[1] == 2U);
    return true;
}

int main(int argc, char **argv)
{
    if (argc == 2 && strcmp(argv[1], "--bsp-stalled") == 0)
    {
        s_platform_moves = false;
        if (QflashNor_OpenBsp() != SYS_ERR_TIMEOUT || QflashNor_OpenBsp() != SYS_ERR_TIMEOUT || s_bsp_init != 0U)
            return 1;
        puts("STALLED_TICK:PASS:init_calls=0");
        return 0;
    }
    Run(1U, "public_read_only", Test_PublicReadOnly);
    Run(2U, "real_manager_both_targets", Test_SaveBothTargets);
    Run(3U, "exact_current_full_preimage", Test_StaleAndOtherPreimage);
    Run(4U, "whole_blank_pair_and_full_pool", Test_WholeBlankPairAndCapacity);
    Run(5U, "reboot_done_and_pending", Test_RebootDoneAndPending);
    Run(6U, "parameters_and_protected_ranges", Test_ParametersAndProtected);
    Run(7U, "shared_budget_and_tick_wrap", Test_BudgetAndWrap);
    Run(8U, "all_actual_io_phase_faults", Test_AllPhaseCuts);
    Run(9U, "reboot_journal_validation", Test_RebootJournalValidation);
    Run(10U, "explicit_product_commit_and_reboot", Test_ExplicitProductCommit);
    printf("COMPLETE:cases=%lu,failed=%lu,assertions=%lu,phase_cuts=%lu,adapter_bytes=%lu,journal_bytes=%lu\n",
        (unsigned long)s_cases, (unsigned long)s_failed, (unsigned long)s_assertions,
        (unsigned long)s_cuts, (unsigned long)sizeof(ConfigQflash_t), (unsigned long)sizeof(QflashBackup_t));
    return s_failed != 0U;
}
