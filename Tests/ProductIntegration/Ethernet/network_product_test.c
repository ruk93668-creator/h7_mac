#include <string.h>
#include <limits.h>
#include "../../../CM7/ApplicationV3/Services/Network/network_product.c"
#include "../../../CM4/Application/UI/product_network.h"

volatile uint32_t g_failure;
volatile uint32_t g_assertions;
static uint32_t t_now;
static uint32_t t_exception;
static uint32_t t_mask;
static uint32_t t_basepri;
static uint32_t t_owner_queries;
static bool t_owner;

#define CHECK(condition) do { g_assertions++; if (!(condition)) { g_failure = __LINE__; return __LINE__; } } while (0)

uint32_t Platform_TimeGetMs(void) { return t_now; }
uint32_t Platform_SyncGetException(void) { return t_exception; }
uint32_t Platform_SyncGetPrimask(void) { return t_mask; }
uint32_t Platform_SyncGetBasepri(void) { return t_basepri; }
void Platform_SyncDisableIrq(void) { t_mask = 1U; }
void Platform_SyncRestoreIrq(uint32_t mask) { t_mask = mask; }
void Platform_SyncMemoryBarrier(void) { }
bool App_MessagesIsOwner(RuntimeEventTarget_t owner)
{
    t_owner_queries++;
    return t_owner && owner == RUNTIME_TARGET_NETWORK;
}

uint32_t NetworkProduct_TestRun(uint32_t id)
{
    NetworkProductFacts_t facts = {0};
    IpcProductNetworkStatus_t status;
    IpcProductNetworkStatus_t previous;
    IpcProductCommand_t command;
    IpcProductCommand_t untouched;
    ProductNetworkView_t view;
    ProductNetworkView_t old_view;
    uint32_t queries;
    uint32_t i;

    t_owner = true; t_now = 100U; t_exception = 0U; t_mask = 0U; t_basepri = 0U;
    NetworkProduct_Invalidate(); g_failure = 0U; g_assertions = 0U;
    memset(&status, 0xA5, sizeof(status)); previous = status;
    if (id == 0U)
    {
        CHECK(NetworkService_ReadProductStatus(NULL) == SYS_ERR_INVALID_ARG);
        CHECK(NetworkService_ReadProductStatus(&status) == SYS_ERR_INVALID_STATE);
        CHECK(memcmp(&status, &previous, sizeof(status)) == 0); return 0U;
    }
    facts.initialized = true; facts.result = SYS_OK;
    CHECK(NetworkProduct_Publish(&facts) == SYS_OK);
    CHECK(NetworkService_ReadProductStatus(&status) == SYS_OK);
    if (id == 1U)
    {
        CHECK((status.service.flags & IPC_PRODUCT_READY) != 0U);
        CHECK((status.service.flags & IPC_PRODUCT_ENABLED) == 0U);
        CHECK((status.service.valid_flags & IPC_PRODUCT_CONNECTED) == 0U);
        CHECK(status.rate_valid == 0U && status.ipv4_valid == 0U); return 0U;
    }
    facts.instance = true; facts.ipv4_valid = true; facts.ipv4 = UINT32_C(0xC0A83202);
    facts.link_valid = true; facts.link_up = true; facts.endpoint_ready = true;
    facts.udp_mode = true; facts.udp_running = true;
    CHECK(NetworkProduct_BeginInstance(100U) == SYS_OK); facts.send_errors = 100U;
    if (id == 2U) facts.link_valid = false;
    if (id == 3U) facts.link_up = false;
    if (id == 4U) facts.endpoint_ready = false;
    if (id == 5U) facts.udp_mode = false;
    if (id == 13U)
    {
        facts.frames_sent = UINT32_MAX - 1U; facts.bytes_sent = UINT32_MAX - 100U;
    }
    if (id == 14U) t_now = UINT32_MAX - 255U;
    CHECK(NetworkProduct_Publish(&facts) == SYS_OK);
    CHECK(NetworkService_ReadProductStatus(&status) == SYS_OK);
    if (id == 2U)
    {
        CHECK((status.service.flags & IPC_PRODUCT_ENABLED) != 0U);
        CHECK((status.service.valid_flags & IPC_PRODUCT_CONNECTED) == 0U);
        CHECK((status.service.valid_flags & IPC_PRODUCT_SESSION_READY) == 0U); return 0U;
    }
    if (id == 3U)
    {
        CHECK((status.service.valid_flags & IPC_PRODUCT_CONNECTED) != 0U);
        CHECK((status.service.flags & (IPC_PRODUCT_CONNECTED | IPC_PRODUCT_SESSION_READY)) == 0U); return 0U;
    }
    if (id == 4U)
    {
        CHECK(status.ipv4_valid != 0U && status.ipv4 == UINT32_C(0xC0A83202));
        CHECK((status.service.flags & IPC_PRODUCT_SESSION_READY) == 0U); return 0U;
    }
    if (id == 5U)
    {
        CHECK((status.service.flags & IPC_PRODUCT_SESSION_READY) != 0U);
        CHECK(status.rate_valid == 0U && (status.service.flags & IPC_PRODUCT_STREAMING) == 0U); return 0U;
    }
    if (id == 6U)
    {
        CHECK(status.rate_valid == 0U && (status.service.valid_flags & IPC_PRODUCT_STREAMING) == 0U); return 0U;
    }

    t_now += id == 9U ? 0U : id == 10U ? 499U : id == 11U ? 1000U : id == 12U ? 1001U : 500U;
    facts.frames_sent = id == 8U ? 0U : id == 13U ? 2U : 10U;
    facts.bytes_sent = id == 8U ? 0U : id == 13U ? 99U : 50000U;
    facts.send_errors = 103U;
    CHECK(NetworkProduct_Publish(&facts) == SYS_OK);
    CHECK(NetworkService_ReadProductStatus(&status) == SYS_OK);
    if (id == 7U || id == 14U)
    {
        CHECK(status.rate_valid == 1U && status.fps_milli == 20000U);
        CHECK(status.bytes_per_second == 100000U && status.error_count == 3U);
        CHECK((status.service.flags & IPC_PRODUCT_STREAMING) != 0U); return 0U;
    }
    if (id == 8U)
    {
        CHECK(status.rate_valid == 1U && status.fps_milli == 0U && status.bytes_per_second == 0U);
        CHECK((status.service.valid_flags & IPC_PRODUCT_STREAMING) != 0U);
        CHECK((status.service.flags & IPC_PRODUCT_STREAMING) == 0U); return 0U;
    }
    if (id == 9U || id == 10U || id == 12U)
    {
        CHECK(status.rate_valid == 0U && status.fps_milli == 0U && status.bytes_per_second == 0U); return 0U;
    }
    if (id == 11U)
    {
        CHECK(status.rate_valid == 1U && status.fps_milli == 10000U && status.bytes_per_second == 50000U); return 0U;
    }
    if (id == 13U)
    {
        CHECK(status.rate_valid == 1U && status.fps_milli == 8000U && status.bytes_per_second == 400U); return 0U;
    }
    if (id == 15U)
    {
        t_now += 100U; CHECK(NetworkProduct_Publish(&facts) == SYS_OK);
        CHECK(NetworkService_ReadProductStatus(&status) == SYS_OK);
        CHECK(status.rate_valid == 1U && status.fps_milli == 20000U); return 0U;
    }
    if (id >= 16U && id <= 21U)
    {
        if (id == 16U) facts.link_up = false;
        if (id == 17U) facts.ipv4 = UINT32_C(0xC0A83203);
        if (id == 18U) CHECK(NetworkProduct_BeginInstance(facts.send_errors) == SYS_OK);
        if (id == 19U) { facts.current_fault = true; facts.first_fault = SYS_ERR_IO; }
        if (id == 20U) { facts.current_fault = false; facts.first_fault = SYS_ERR_IO; }
        if (id == 21U) facts.recovering = true;
        t_now++; CHECK(NetworkProduct_Publish(&facts) == SYS_OK);
        CHECK(NetworkService_ReadProductStatus(&status) == SYS_OK);
        if (id != 20U) CHECK(status.rate_valid == 0U);
        if (id == 19U) CHECK((status.service.flags & IPC_PRODUCT_FAULT) != 0U && (status.service.flags & IPC_PRODUCT_READY) == 0U);
        if (id == 20U) CHECK(status.service.first_fault == SYS_ERR_IO && (status.service.flags & IPC_PRODUCT_FAULT) == 0U && (status.service.flags & IPC_PRODUCT_READY) != 0U);
        if (id == 21U) CHECK((status.service.flags & IPC_PRODUCT_RECOVERING) != 0U && (status.service.flags & IPC_PRODUCT_SESSION_READY) == 0U);
        return 0U;
    }
    if (id == 22U)
    {
        CHECK(NetworkProduct_BeginInstance(UINT32_MAX - 1U) == SYS_OK); facts.send_errors = 1U;
        CHECK(NetworkProduct_Publish(&facts) == SYS_OK); CHECK(NetworkService_ReadProductStatus(&status) == SYS_OK);
        CHECK(status.error_count == 3U); return 0U;
    }
    if (id == 23U)
    {
        previous = status; t_owner = false;
        CHECK(NetworkProduct_Publish(&facts) == SYS_ERR_INVALID_STATE);
        CHECK(NetworkProduct_BeginInstance(0U) == SYS_ERR_INVALID_STATE);
        CHECK(NetworkService_ReadProductStatus(&status) == SYS_OK);
        CHECK(memcmp(&status, &previous, sizeof(status)) == 0); return 0U;
    }
    if (id == 24U)
    {
        previous = status; t_exception = 1U;
        CHECK(NetworkProduct_Publish(&facts) == SYS_ERR_INVALID_STATE);
        CHECK(NetworkService_ReadProductStatus(&status) == SYS_ERR_INVALID_STATE);
        CHECK(memcmp(&status, &previous, sizeof(status)) == 0); return 0U;
    }
    if (id == 25U)
    {
        t_mask = 1U; CHECK(NetworkProduct_Publish(&facts) == SYS_ERR_INVALID_STATE);
        CHECK(NetworkService_ReadProductStatus(&status) == SYS_OK); CHECK(t_mask == 1U); return 0U;
    }
    if (id == 26U || id == 27U)
    {
        previous = status; t_now += id == 26U ? 1001U : 1000U;
        CHECK(NetworkService_ReadProductStatus(&status) == (id == 26U ? SYS_ERR_TIMEOUT : SYS_OK));
        CHECK(memcmp(&status, &previous, sizeof(status)) == 0); return 0U;
    }
    if (id == 28U)
    {
        previous = status; facts.initialized = false;
        CHECK(NetworkProduct_Publish(&facts) == SYS_ERR_INVALID_STATE);
        CHECK(NetworkService_ReadProductStatus(&status) == SYS_ERR_INVALID_STATE);
        CHECK(memcmp(&status, &previous, sizeof(status)) == 0); return 0U;
    }
    if (id == 29U)
    {
        previous = status; CHECK(NetworkProduct_Publish(NULL) == SYS_ERR_INVALID_ARG);
        CHECK(NetworkService_ReadProductStatus(&status) == SYS_OK);
        CHECK(memcmp(&status, &previous, sizeof(status)) == 0); return 0U;
    }
    if (id == 30U || id == 31U)
    {
        CHECK(NetworkProduct_BeginInstance(0U) == SYS_OK); facts.frames_sent = 0U; facts.bytes_sent = 0U;
        CHECK(NetworkProduct_Publish(&facts) == SYS_OK); t_now += 500U;
        facts.frames_sent = id == 30U ? UINT32_MAX : 1U; facts.bytes_sent = id == 31U ? UINT32_MAX : 1U;
        CHECK(NetworkProduct_Publish(&facts) == SYS_OK); CHECK(NetworkService_ReadProductStatus(&status) == SYS_OK);
        CHECK(status.rate_valid == 0U); return 0U;
    }
    if (id == 32U || id == 33U)
    {
        CHECK(ProductNetwork_MakeProfileIntent(PRODUCT_NETWORK_STATIC,
            id == 32U ? PRODUCT_NETWORK_HTTP : PRODUCT_NETWORK_UDP_VIDEO,
            id == 32U ? 0U : UINT32_C(0xC0A83264), id == 32U ? 0U : 5004U, id == 32U ? 0U : 1U, &command) == SYS_OK);
        CHECK(command.target == IPC_PRODUCT_NETWORK && command.operation == IPC_PRODUCT_SET_PROFILE);
        CHECK(command.argument_words == 5U && command.arguments[0] == PRODUCT_NETWORK_STATIC);
        CHECK(command.arguments[1] == (id == 32U ? PRODUCT_NETWORK_HTTP : PRODUCT_NETWORK_UDP_VIDEO));
        CHECK(command.server_generation == 0U && command.client_session == 0U && command.request_id == 0U);
        CHECK(command.arguments[2] == (id == 32U ? 0U : UINT32_C(0xC0A83264))); return 0U;
    }
    if (id == 34U)
    {
        CHECK(ProductNetwork_MakeProfileIntent(PRODUCT_NETWORK_DHCP, PRODUCT_NETWORK_UDP_VIDEO, UINT32_C(0x0A000002), 5004U, 1U, &command) == SYS_OK);
        CHECK(ProductNetwork_MakeProfileIntent(PRODUCT_NETWORK_STATIC, PRODUCT_NETWORK_UDP_VIDEO, UINT32_C(0x0A000002), 5004U, 1U, &command) == SYS_ERR_INVALID_ARG); return 0U;
    }
    if (id == 35U)
    {
        memset(&command, 0xA5, sizeof(command)); untouched = command;
        CHECK(ProductNetwork_MakeProfileIntent(0U, 2U, UINT32_C(0xC0A83264), 65536U, 1U, &command) == SYS_ERR_INVALID_ARG);
        CHECK(ProductNetwork_MakeProfileIntent(0U, 2U, UINT32_C(0xC0A83264), 0U, 1U, &command) == SYS_ERR_INVALID_ARG);
        CHECK(ProductNetwork_MakeProfileIntent(0U, 2U, UINT32_C(0xC0A83202), 5004U, 1U, &command) == SYS_ERR_INVALID_ARG);
        CHECK(ProductNetwork_MakeProfileIntent(0U, 2U, UINT32_C(0xC0A832FF), 5004U, 1U, &command) == SYS_ERR_INVALID_ARG);
        CHECK(ProductNetwork_MakeProfileIntent(0U, 2U, UINT32_C(0xE0000001), 5004U, 1U, &command) == SYS_ERR_INVALID_ARG);
        CHECK(ProductNetwork_MakeProfileIntent(0U, 1U, 1U, 0U, 0U, &command) == SYS_ERR_INVALID_ARG);
        CHECK(ProductNetwork_MakeProfileIntent(3U, 0U, 0U, 0U, 0U, &command) == SYS_ERR_INVALID_ARG);
        CHECK(memcmp(&command, &untouched, sizeof(command)) == 0); return 0U;
    }
    if (id == 36U || id == 37U)
    {
        CHECK(ProductNetwork_MakeEnabledIntent(id - 36U, &command) == SYS_OK);
        CHECK(command.target == IPC_PRODUCT_NETWORK && command.operation == IPC_PRODUCT_SET_ENABLED && command.argument_words == 1U);
        CHECK(command.arguments[0] == id - 36U && command.request_id == 0U);
        for (i = 1U; i < 5U; i++) CHECK(command.arguments[i] == 0U); return 0U;
    }
    if (id == 38U)
    {
        memset(&command, 0xA5, sizeof(command)); untouched = command;
        CHECK(ProductNetwork_MakeEnabledIntent(2U, &command) == SYS_ERR_INVALID_ARG);
        CHECK(memcmp(&command, &untouched, sizeof(command)) == 0);
        CHECK(ProductNetwork_MakeEnabledIntent(0U, NULL) == SYS_ERR_INVALID_ARG); return 0U;
    }
    if (id >= 39U && id <= 41U)
    {
        status.fps_milli = id == 41U ? UINT32_MAX : 20333U;
        status.bytes_per_second = UINT32_MAX; status.error_count = UINT32_MAX;
        status.service.result = INT32_MIN; status.service.first_fault = INT32_MIN;
        CHECK(ProductNetwork_Render(&status, id != 40U, true, &view) == SYS_OK);
        CHECK(strstr(view.lines[0], "PROCESSING") != NULL);
        for (i = 0U; i < PRODUCT_NETWORK_LINE_COUNT; i++) CHECK(memchr(view.lines[i], 0, PRODUCT_NETWORK_LINE_BYTES) != NULL);
        if (id == 40U) CHECK(strcmp(view.lines[2], "IP N/A") == 0 && strstr(view.lines[3], "N/A") != NULL);
        else CHECK(strcmp(view.lines[2], "IP 192.168.50.2") == 0 && strcmp(view.lines[4], "B/s 4294967295") == 0);
        if (id == 39U) CHECK(strcmp(view.lines[3], "UDP FPS 20.333") == 0);
        if (id == 41U) CHECK(strcmp(view.lines[6], "RC -2147483648 F -2147483648") == 0); return 0U;
    }
    if (id == 42U)
    {
        memset(&view, 0xA5, sizeof(view)); old_view = view;
        CHECK(ProductNetwork_Render(NULL, true, false, &view) == SYS_ERR_INVALID_ARG);
        CHECK(memcmp(&view, &old_view, sizeof(view)) == 0);
        CHECK(ProductNetwork_Render(&status, true, false, NULL) == SYS_ERR_INVALID_ARG); return 0U;
    }
    if (id == 43U)
    {
        queries = t_owner_queries; CHECK(NetworkService_ReadProductStatus(&status) == SYS_OK);
        CHECK(t_owner_queries == queries); return 0U;
    }
    if (id == 44U || id == 45U || id == 46U || id == 47U)
    {
        if (id == 44U) facts.udp_mode = false;
        if (id == 45U) { facts.endpoint_ready = false; facts.udp_running = false; }
        if (id == 46U) facts.ipv4_valid = false;
        if (id == 47U) { facts.link_valid = false; facts.link_up = true; facts.result = SYS_ERR_IO; }
        t_now++; CHECK(NetworkProduct_Publish(&facts) == SYS_OK); CHECK(NetworkService_ReadProductStatus(&status) == SYS_OK);
        CHECK(status.rate_valid == 0U);
        if (id == 46U) CHECK(status.ipv4_valid == 0U && status.ipv4 == 0U);
        if (id == 47U) CHECK((status.service.valid_flags & IPC_PRODUCT_CONNECTED) == 0U && (status.service.flags & IPC_PRODUCT_FAULT) == 0U && status.service.result == SYS_ERR_IO);
        return 0U;
    }
    return 0U;
}
