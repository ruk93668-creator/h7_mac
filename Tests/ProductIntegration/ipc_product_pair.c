#include "ipc_platform.h"
#include "ipc_product_transport.h"
#if defined(CORE_CM7)
#include "ipc_product_server.h"
#else
#include "ipc_product_client.h"
#endif

//测试入口经两个独立ARMCC镜像访问同一共享窗口。
uint32_t ProductPair_Run(uint32_t step, uint32_t now);

//可在读屏障处改变发布序号，模拟跨核读取中断。
static bool s_tear;

static void ProductPair_Barrier(void);
static bool ProductPair_Thread(void);

//模拟端口保留普通线程和屏障接口，物理MPU/总线不在夹具范围内。
static const IpcCorePort_t s_port = {
    .barrier = ProductPair_Barrier,
    .is_thread = ProductPair_Thread
};

static void ProductPair_Barrier(void)
{
    if (s_tear)
    {
        g_ipc_product.server.sequence += 2U;
        s_tear = false;
    }
}

static bool ProductPair_Thread(void)
{
    return true;
}

const IpcCorePort_t *IPC_Platform_GetPort(void)
{
    return &s_port;
}

#define CHECK(condition) do { if (!(condition)) return __LINE__; } while (0)

#if defined(CORE_CM7)

//模拟业务所有者，真实请求经生产服务器执行身份核对后才能增加计数。
static uint32_t s_started;
static bool s_finish;
static SysResult_t ProductPair_Begin(const IpcProductCommand_t *command, bool *pending);
static SysResult_t ProductPair_Poll(bool *pending);
static void ProductPair_Snapshot(IpcProductSnapshot_t *snapshot);

static const IpcProductServerPort_t s_business = {
    ProductPair_Begin, ProductPair_Poll, ProductPair_Snapshot, ProductPair_Thread
};

static SysResult_t ProductPair_Begin(const IpcProductCommand_t *command, bool *pending)
{
    if (command->target != IPC_PRODUCT_USB || command->operation != IPC_PRODUCT_SET_ENABLED)
        return SYS_ERR_NOT_SUPPORTED;
    ++s_started;
    *pending = true;
    return SYS_OK;
}

static SysResult_t ProductPair_Poll(bool *pending)
{
    *pending = !s_finish;
    return SYS_ERR_IO;
}

static void ProductPair_Snapshot(IpcProductSnapshot_t *snapshot)
{
    snapshot->usb.frames_valid = 1U;
    snapshot->usb.completed_frames = s_started;
}

uint32_t ProductPair_Run(uint32_t step, uint32_t now)
{
    switch (step)
    {
    case 0U:
        CHECK(IPC_ProductServer_EarlyInit() == SYS_OK);
        CHECK(g_ipc_product.client.sequence == 0U && g_ipc_product.server.sequence == 0U);
        CHECK(IPC_ProductServer_EarlyInit() == SYS_ERR_ALREADY_EXISTS);
        break;
    case 1U:
        CHECK(IPC_ProductServer_Poll(&s_business, now, true) == SYS_OK);
        break;
    case 2U:
        CHECK(IPC_ProductServer_Poll(&s_business, now, true) == SYS_OK);
        CHECK(g_ipc_product.server.frame.response.phase == IPC_PRODUCT_RESPONSE_PENDING);
        CHECK(s_started == 1U);
        break;
    case 3U:
        s_finish = true;
        CHECK(IPC_ProductServer_Poll(&s_business, now, false) == SYS_OK);
        CHECK(g_ipc_product.server.frame.response.result == SYS_ERR_IO);
        CHECK(g_ipc_product.server.frame.response.phase == IPC_PRODUCT_RESPONSE_COMPLETE);
        CHECK(s_started == 1U);
        break;
    case 4U:
        CHECK(IPC_ProductServer_Poll(&s_business, now, true) == SYS_OK);
        CHECK(s_started == 1U);
        break;
    default:
        return __LINE__;
    }
    return 0U;
}
#else
//模拟在旧会话打开后尚未确认的操作。
static IpcProductCommand_t s_unconfirmed;

uint32_t ProductPair_Run(uint32_t step, uint32_t now)
{
    IpcProductSnapshot_t snapshot;
    IpcProductResponse_t response;
    IpcProductServerFrame_t frame;
    IpcProductCommand_t intent = {
        .target = IPC_PRODUCT_USB,
        .operation = IPC_PRODUCT_SET_ENABLED,
        .argument_words = 1U,
        .arguments = {1U}
    };
    bool pending;

    switch (step)
    {
    case 0U:
        IPC_ProductClient_Poll(now, false);
        CHECK(IPC_ProductClient_Request(&intent, now) == SYS_ERR_INVALID_STATE);
        break;
    case 1U:
        IPC_ProductClient_Poll(now, true);
        break;
    case 2U:
        IPC_ProductClient_Poll(now, true);
        CHECK(IPC_ProductClient_Read(&snapshot, now) == SYS_OK);
        CHECK(IPC_ProductClient_Request(&intent, now) == SYS_OK);
        CHECK(IPC_ProductClient_Request(&intent, now) == SYS_ERR_BUSY);
        IPC_ProductClient_Poll(now, true);
        break;
    case 3U:
        IPC_ProductClient_Poll(now, true);
        CHECK(IPC_ProductClient_ReadResponse(&response, &pending) == SYS_ERR_NOT_FOUND);
        CHECK(pending);
        break;
    case 4U:
        IPC_ProductClient_Poll(now, true);
        CHECK(IPC_ProductClient_ReadResponse(&response, &pending) == SYS_OK);
        CHECK(!pending && response.result == SYS_ERR_IO && response.request_id == 1U);
        CHECK(IPC_ProductClient_Read(&snapshot, now) == SYS_OK);
        CHECK(snapshot.usb.frames_valid == 1U && snapshot.usb.completed_frames == 1U);
        break;
    case 5U:
        frame.generation = 0x12345678UL;
        s_tear = true;
        CHECK(IPC_ProductTransport_ReadServer(&s_port, &frame) == SYS_ERR_BUSY);
        CHECK(frame.generation == 0x12345678UL);
        CHECK(IPC_ProductClient_Read(&snapshot, now + 2000U) == SYS_ERR_INVALID_STATE);
        break;
    case 6U:
        intent.arguments[0] = 0U;
        s_unconfirmed = intent;
        CHECK(IPC_ProductClient_BindIntent(&s_unconfirmed, now) == SYS_OK);
        CHECK(IPC_ProductClient_Request(&intent, now) == SYS_OK);
        IPC_ProductClient_Poll(now, true);
        break;
    case 7U:
        IPC_ProductClient_Poll(now, true);
        CHECK(IPC_ProductClient_ReadResponse(&response, &pending) == SYS_OK);
        CHECK(!pending && response.result == SYS_ERR_TIMEOUT && response.request_id == 2U);
        CHECK(response.status_revision == 0U);
        CHECK(g_ipc_product.client.frame.command.client_session == 2U);
        CHECK(g_ipc_product.client.frame.command.request_id == 0U);
        break;
    case 8U:
        IPC_ProductClient_Poll(now, true);
        CHECK(IPC_ProductClient_Read(&snapshot, now) == SYS_OK);
        CHECK(snapshot.usb.completed_frames == 1U);
        CHECK(IPC_ProductClient_Request(&s_unconfirmed, now) == SYS_ERR_INVALID_STATE);
        break;
    default:
        return __LINE__;
    }
    return 0U;
}
#endif
