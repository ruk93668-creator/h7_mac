#include "product_system.h"
#include "product_system_view.h"
#include "app_events.h"
#include "ipc_service.h"
#include <stdio.h>
#include <string.h>

#define CHECK(value) do { ++s_assertions; if (!(value)) { printf("FAIL:%d:%s\n", __LINE__, #value); return false; } } while (0)

static bool s_owner = true;
static bool s_stack_available = true;
static uint32_t s_bad_target = UINT32_MAX;
static uint32_t s_bad_watermark = UINT32_MAX;
static uint32_t s_ipc_calls;
static uint32_t s_stack_calls;
static uint32_t s_assertions;
static SysResult_t s_ipc_result = SYS_OK;
static IpcRuntimeStatus_t s_runtime = {.peer_state = IPC_PEER_ONLINE};
static IpcProductSnapshot_t s_snapshot;
static OledUiSystemStatus_t s_view;
static uint32_t s_sizes[RUNTIME_TARGET_COUNT] = {6144U, 8192U, 3072U, 2048U, 8192U, 8192U};

bool App_EventsIsOwner(RuntimeEventTarget_t target)
{
    return s_owner && target == RUNTIME_TARGET_CONTROL;
}

bool App_EventsReadStackWatermarks(UBaseType_t remaining_words[RUNTIME_TARGET_COUNT])
{
    uint32_t target;

    ++s_stack_calls;
    if (!s_stack_available)
        return false;
    for (target = 0U; target < RUNTIME_TARGET_COUNT; ++target)
        remaining_words[target] = target == s_bad_watermark ? UINT32_MAX : s_sizes[target] / 8U;
    return true;
}

bool AppV3_ReadStaticStackBytes(RuntimeEventTarget_t target, uint32_t *bytes)
{
    if ((uint32_t)target >= RUNTIME_TARGET_COUNT || (uint32_t)target == s_bad_target)
        return false;
    *bytes = s_sizes[target];
    return true;
}

SysResult_t IPC_Service_GetRuntimeStatus(IpcRuntimeStatus_t *status)
{
    ++s_ipc_calls;
    if (s_ipc_result == SYS_OK)
        *status = s_runtime;
    return s_ipc_result;
}

static bool Test_OwnerAndRate(void)
{
    IpcProductSystemStatus_t untouched;
    uint32_t calls;

    memset(&s_snapshot, 0, sizeof(s_snapshot));
    memset(&untouched, 0xA5, sizeof(untouched));
    s_snapshot.system = untouched;
    s_owner = false;
    CHECK(ProductSystem_Sample(0U, &s_snapshot.system) == SYS_ERR_INVALID_STATE);
    CHECK(memcmp(&s_snapshot.system, &untouched, sizeof(untouched)) == 0);
    CHECK(s_ipc_calls == 0U && s_stack_calls == 0U);
    s_owner = true;
    CHECK(ProductSystem_Sample(0U, NULL) == SYS_ERR_INVALID_ARG);
    CHECK(ProductSystem_Sample(0U, &s_snapshot.system) == SYS_OK);
    CHECK(s_snapshot.system.task_count == RUNTIME_TARGET_COUNT);
    CHECK(s_snapshot.system.ipc_peer_state == IPC_PEER_ONLINE);
    CHECK(s_snapshot.system.tasks[0].minimum_free_bytes == 3072U);
    untouched = s_snapshot.system;
    calls = s_stack_calls + s_ipc_calls;
    CHECK(ProductSystem_Sample(999U, &s_snapshot.system) == SYS_ERR_BUSY);
    CHECK(memcmp(&s_snapshot.system, &untouched, sizeof(untouched)) == 0);
    CHECK(calls == s_stack_calls + s_ipc_calls);
    CHECK(ProductSystem_Sample(1000U, &s_snapshot.system) == SYS_OK);
    CHECK(s_snapshot.system.uptime_ms == 1000U);
    return true;
}

static bool Test_UnavailableAndWrap(void)
{
    uint32_t i;

    s_stack_available = false;
    CHECK(ProductSystem_Sample(2000U, &s_snapshot.system) == SYS_OK);
    CHECK(s_snapshot.system.task_count == 0U);
    for (i = 0U; i < IPC_PRODUCT_TASK_CAPACITY; ++i)
        CHECK(s_snapshot.system.tasks[i].stack_bytes == 0U);
    s_stack_available = true;
    s_bad_target = RUNTIME_TARGET_STORAGE;
    CHECK(ProductSystem_Sample(3000U, &s_snapshot.system) == SYS_OK);
    CHECK(s_snapshot.system.task_count == 0U);
    s_bad_target = UINT32_MAX;
    s_bad_watermark = RUNTIME_TARGET_CAMERA;
    CHECK(ProductSystem_Sample(4000U, &s_snapshot.system) == SYS_OK);
    CHECK(s_snapshot.system.task_count == 0U);
    s_bad_watermark = UINT32_MAX;
    s_ipc_result = SYS_ERR_IO;
    CHECK(ProductSystem_Sample(5000U, &s_snapshot.system) == SYS_OK);
    CHECK(s_snapshot.system.ipc_result == SYS_ERR_IO && s_snapshot.system.task_count == RUNTIME_TARGET_COUNT);
    s_ipc_result = SYS_OK;
    s_runtime.peer_state = UINT32_MAX;
    CHECK(ProductSystem_Sample(6000U, &s_snapshot.system) == SYS_OK);
    CHECK(s_snapshot.system.ipc_result == SYS_ERR_PROTOCOL);
    s_runtime.peer_state = IPC_PEER_ONLINE;
    CHECK(ProductSystem_Sample(UINT32_MAX - 499U, &s_snapshot.system) == SYS_OK);
    CHECK(ProductSystem_Sample(499U, &s_snapshot.system) == SYS_ERR_BUSY);
    CHECK(ProductSystem_Sample(500U, &s_snapshot.system) == SYS_OK);
    return true;
}

static bool Test_ConvertAndUnknown(void)
{
    IpcApplicationView_t ipc = {0};
    OledUiStatus_t rendered;
    OledUiTaskCursor_t cursor = {0};

    s_snapshot.revision = 1U;
    CHECK(ProductSystemView_Build(&s_snapshot, 17U, 100U, &s_view) == SYS_OK);
    CHECK(s_view.count == RUNTIME_TARGET_COUNT && s_view.tasks[0].id == 1U);
    CHECK(strcmp(s_view.tasks[0].name, "Camera") == 0);
    CHECK(s_view.tasks[0].state == OLED_UI_TASK_VALUE_UNKNOWN);
    CHECK(s_view.tasks[0].priority == OLED_UI_TASK_VALUE_UNKNOWN);
    CHECK((s_view.flags & (OLED_UI_SYSTEM_CPU | OLED_UI_SYSTEM_HEAP | OLED_UI_SYSTEM_ALLOC_FAILURES)) == 0U);
    CHECK((s_view.tasks[0].flags & OLED_UI_TASK_CPU) == 0U);
    ipc.peer_state = IPC_PEER_ONLINE;
    ipc.read_result = SYS_OK;
    CHECK(OledUi_SystemBuild(OLED_UI_PAGE_TASKS, &ipc, &s_view, &cursor, 101U, &rendered));
    CHECK(strcmp(rendered.lines[0], "REGISTERED 6") == 0);
    CHECK(strstr(rendered.lines[2], "STATE N/A") != NULL);
    CHECK(strstr(rendered.lines[2], " P N/A") != NULL);
    CHECK(OledUi_SystemBuild(OLED_UI_PAGE_CPU, &ipc, &s_view, &cursor, 101U, &rendered));
    CHECK(strcmp(rendered.lines[0], "CPU N/A") == 0);
    CHECK(OledUi_SystemBuild(OLED_UI_PAGE_MEMORY, &ipc, &s_view, &cursor, 101U, &rendered));
    CHECK(strstr(rendered.lines[0], "HEAP N/A") != NULL);
    CHECK(strstr(rendered.lines[2], "SUM PEAK ") != NULL);
    return true;
}

static bool Test_InvalidInputAndFreshness(void)
{
    OledUiSystemStatus_t previous = s_view;
    IpcApplicationView_t ipc = {0};
    OledUiStatus_t rendered;

    CHECK(ProductSystemView_Build(&s_snapshot, 0U, 100U, &s_view) == SYS_ERR_INVALID_STATE);
    CHECK(memcmp(&previous, &s_view, sizeof(previous)) == 0);
    s_snapshot.system.tasks[1].target = s_snapshot.system.tasks[0].target;
    CHECK(ProductSystemView_Build(&s_snapshot, 17U, 100U, &s_view) == SYS_ERR_PROTOCOL);
    CHECK(memcmp(&previous, &s_view, sizeof(previous)) == 0);
    s_snapshot.system.tasks[1].target = RUNTIME_TARGET_USB;
    s_snapshot.system.tasks[1].minimum_free_bytes = UINT32_MAX;
    CHECK(ProductSystemView_Build(&s_snapshot, 17U, 100U, &s_view) == SYS_ERR_PROTOCOL);
    s_snapshot.system.tasks[1].minimum_free_bytes = s_snapshot.system.tasks[1].stack_bytes / 2U;
    s_snapshot.system.task_count = IPC_PRODUCT_TASK_CAPACITY + 1U;
    CHECK(ProductSystemView_Build(&s_snapshot, 17U, 100U, &s_view) == SYS_ERR_PROTOCOL);
    s_snapshot.system.task_count = RUNTIME_TARGET_COUNT;
    CHECK(ProductSystemView_Build(&s_snapshot, 18U, UINT32_MAX - 100U, &s_view) == SYS_OK);
    ipc.peer_state = IPC_PEER_ONLINE;
    ipc.read_result = SYS_OK;
    CHECK(OledUi_SystemBuild(OLED_UI_PAGE_TASKS, &ipc, &s_view, NULL, 1898U, &rendered));
    CHECK(strstr(rendered.lines[0], "REGISTERED") != NULL);
    CHECK(OledUi_SystemBuild(OLED_UI_PAGE_TASKS, &ipc, &s_view, NULL, 1899U, &rendered));
    CHECK(strcmp(rendered.lines[0], "STALE SNAPSHOT") == 0);
    ipc.peer_state = IPC_PEER_TIMEOUT;
    CHECK(OledUi_SystemBuild(OLED_UI_PAGE_RUNTIME, &ipc, &s_view, NULL, 2000U, &rendered));
    CHECK(strstr(rendered.lines[1], "OFFLINE") != NULL);
    CHECK(strstr(rendered.lines[2], "N/A") != NULL);
    return true;
}

static bool Test_LegacyValidRendering(void)
{
    IpcApplicationView_t ipc = {0};
    OledUiSystemStatus_t legacy = {0};
    OledUiStatus_t rendered;

    ipc.peer_state = IPC_PEER_ONLINE;
    ipc.read_result = SYS_OK;
    legacy.version = OLED_UI_SYSTEM_VERSION;
    legacy.session = 1U;
    legacy.count = 1U;
    legacy.total = 1U;
    legacy.flags = OLED_UI_SYSTEM_TASKS | OLED_UI_SYSTEM_CPU;
    legacy.tasks[0].id = 1U;
    legacy.tasks[0].state = 0U;
    legacy.tasks[0].priority = 4U;
    legacy.cpu_permille = 420U;
    memcpy(legacy.tasks[0].name, "Legacy", 7U);
    CHECK(OledUi_SystemBuild(OLED_UI_PAGE_TASKS, &ipc, &legacy, NULL, 0U, &rendered));
    CHECK(strcmp(rendered.lines[0], "TASKS 1") == 0);
    CHECK(strstr(rendered.lines[2], "RUN P4") != NULL);
    CHECK(OledUi_SystemBuild(OLED_UI_PAGE_CPU, &ipc, &legacy, NULL, 0U, &rendered));
    CHECK(strcmp(rendered.lines[0], "CPU 42%") == 0);
    return true;
}

int main(void)
{
    const struct { const char *name; bool (*run)(void); } cases[] =
    {
        {"actual_owner_and_one_second_rate", Test_OwnerAndRate},
        {"unavailable_stack_ipc_and_tick_wrap", Test_UnavailableAndWrap},
        {"system_conversion_unknown_metrics", Test_ConvertAndUnknown},
        {"invalid_inputs_stale_and_offline", Test_InvalidInputAndFreshness},
        {"legacy_valid_renderer_semantics", Test_LegacyValidRendering}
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
    printf("COMPLETE:cases=5,failed=%u,assertions=%u\n", (unsigned)failed, (unsigned)s_assertions);
    return failed == 0U ? 0 : 1;
}
