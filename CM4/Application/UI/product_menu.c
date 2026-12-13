#include "product_menu.h"
#include "ipc_product_client.h"
#include "product_camera.h"
#include "product_network.h"
#include "product_storage.h"
#include "product_system_view.h"
#include "product_usb.h"
#include <stdio.h>
#include <string.h>

//确认和终结沿用原页面弹窗，等待态保持独立的请求身份。
#define PRODUCT_MENU_CONFIRM_MS 5000U
//暂时呈现终结后恢复原信息页。
#define PRODUCT_MENU_MESSAGE_MS 2200U
//显示工具和页面焦点短时连续变化，只同步稳定后的最终值。
#define PRODUCT_PREFERENCE_DELAY_MS 500U
//偏好观察使用与OLED刷新一致的上限，不在主循环逐次扫描参数。
#define PRODUCT_PREFERENCE_SAMPLE_MS 50U

//同一个OLED主循环持有意图、请求及完整只读状态副本。
static struct
{
    IpcProductSnapshot_t snapshot; //最近一次取得的本地产品视图。
    IpcProductCommand_t intent; //用户确认前只在本核保存的显式意图。
    OledUiPageId_t page; //发起操作的原页面。
    uint32_t confirmation_opened; //确认权限只属于本模块打开的这一弹窗。
    bool confirming; //本弹窗拥有确认权限。
    bool waiting; //已经把操作交给IPC执行者。
    bool usb_details; //旋钮在USB页切换两组三行数据。
    uint32_t network_row; //网络页可浏览速率和错误，最多移动到最后三个观测项。
    uint32_t file_index; //本次浏览的根目录序号。
    SysResult_t file_result; //当前目录请求的独立结果。
    bool files_open; //每次进入页面重新识别卡内容。
    bool file_detail; //短按显示文件大小。
    OledUiSystemStatus_t system; //仅用于本核原System页面的值类型副本。
    OledUiTaskCursor_t task_cursor; //原选择逻辑仍按任务身份恢复光标。
} s_menu;

//两个页面不会同时绘制；使用主循环独占的静态缓冲，避免在MSP上叠放渲染行。
static union
{
    ProductUsbView_t usb; //USB概览和传输诊断行。
    ProductNetworkView_t network; //网络、速率和恢复诊断行。
} s_render_text;

//本核仅合并已确认的偏好，逐项使用同一个有界命令通道。
static struct
{
    uint32_t values[IPC_PRODUCT_PREF_LAST_PAGE]; //最近观察的正式显示参数和页面位置。
    uint32_t dirty; //尚未提交当前值的字段位。
    uint32_t changed_ms; //最近实际变化的本核时间。
    uint32_t checked_ms; //最近一次观察本地设置的时刻。
    bool observed; //初始显示默认值，不作为一笔用户修改。
} s_preferences;

static const IpcProductServiceStatus_t *ProductMenu_Service(OledUiPageId_t page);
static SysResult_t ProductMenu_EnabledIntent(OledUiPageId_t page, uint32_t enabled);
static void ProductMenu_Result(OledUiPopup_t *popup, SysResult_t result, uint32_t now);
static bool ProductMenu_Confirm(OledUiPageId_t page, uint32_t event, uint32_t now, OledUiPopup_t *popup);
static SysResult_t ProductMenu_Select(OledUiPageId_t page, const char **prompt);

//启停依据来自新鲜的所有者状态，不把未发布或已过期的位当作关闭。
static const IpcProductServiceStatus_t *ProductMenu_Service(OledUiPageId_t page)
{
    //按当前页面选择同一份 IPC 快照中的服务状态。
    if (page == OLED_UI_PAGE_CAMERA_STATUS)
        return &s_menu.snapshot.camera.service;
    if (page == OLED_UI_PAGE_USB)
        return &s_menu.snapshot.usb.service;
    if (page == OLED_UI_PAGE_STORAGE_INFO || page == OLED_UI_PAGE_STORAGE_RECORD)
        return &s_menu.snapshot.storage.service;
    if (page == OLED_UI_PAGE_NETWORK_STATUS)
        return &s_menu.snapshot.network.service;
    return NULL;
}

//从独立页面适配器取得明确的开启或关闭参数。
static SysResult_t ProductMenu_EnabledIntent(OledUiPageId_t page, uint32_t enabled)
{
    //页面适配器负责填写对应服务的目标和参数。
    if (page == OLED_UI_PAGE_CAMERA_STATUS)
        return ProductCamera_SetEnabledIntent(enabled, &s_menu.intent);
    if (page == OLED_UI_PAGE_USB)
        return ProductUsb_MakeEnabledIntent(enabled, &s_menu.intent);
    if (page == OLED_UI_PAGE_NETWORK_STATUS)
        return ProductNetwork_MakeEnabledIntent(enabled, &s_menu.intent);
    return SYS_ERR_NOT_SUPPORTED;
}

//保持原返回码。未能确定远端终结时单独提示状态未知。
static void ProductMenu_Result(OledUiPopup_t *popup, SysResult_t result, uint32_t now)
{
    char message[20U];

    //完成时显示状态已更新，失败时保留具体错误码供排查。
    if (result == SYS_OK)
    {
        OledUi_PopupOpen(popup, "COMPLETE", "STATE UPDATED", false, now, PRODUCT_MENU_MESSAGE_MS);
        return;
    }
    (void)snprintf(message, sizeof(message), "RESULT %ld", (long)result);
    OledUi_PopupOpen(popup, "REQUEST ERROR", message, false, now, PRODUCT_MENU_MESSAGE_MS);
}

//打开产品确认弹窗，将确认权限绑定到发起页和本次弹窗。
static void ProductMenu_OpenConfirmation(OledUiPageId_t page, OledUiPopup_t *popup,
    const char *title, const char *prompt, uint32_t now)
{
    //记住发起页，再记录弹窗实际打开时间，供后续按键复核。
    s_menu.page = page;
    s_menu.confirming = true;
    OledUi_PopupOpen(popup, title, prompt, true, now, PRODUCT_MENU_CONFIRM_MS);
    s_menu.confirmation_opened = popup->opened;
}

//复核当前页面的操作意图，处理确认或取消。
static bool ProductMenu_Confirm(OledUiPageId_t page, uint32_t event, uint32_t now, OledUiPopup_t *popup)
{
    const IpcProductServiceStatus_t *service = ProductMenu_Service(page);
    SysResult_t result;

    //确认窗口只消费选择和返回；返回立即撤销本次意图。
    if (event != OLED_UI_EVENT_SELECT && event != OLED_UI_EVENT_BACK)
        return true;
    popup->active = false;
    s_menu.confirming = false;
    if (event == OLED_UI_EVENT_BACK)
        return true;

    //用户确认时重新读取状态，防止对已变化的服务重复执行旧意图。
    result = IPC_ProductClient_Read(&s_menu.snapshot, now);
    if (result == SYS_OK && page == s_menu.page &&
        (service != NULL || s_menu.intent.operation == IPC_PRODUCT_SAVE_CONFIG) &&
        (s_menu.intent.operation != IPC_PRODUCT_SET_ENABLED ||
         ((service->valid_flags & IPC_PRODUCT_ENABLED) != 0U &&
          ((service->flags & IPC_PRODUCT_ENABLED) != 0U) != (s_menu.intent.arguments[0] != 0U))))
        result = IPC_ProductClient_Request(&s_menu.intent, now);
    else
        result = SYS_ERR_INVALID_STATE;
    //请求被接收后进入等待，终结结果由轮询处理。
    if (result == SYS_OK)
    {
        s_menu.waiting = true;
        OledUi_PopupOpen(popup, "REQUEST", "PROCESSING", false, now, PRODUCT_MENU_MESSAGE_MS);
    }
    else
        ProductMenu_Result(popup, result, now);
    return true;
}

//信息页的启停只使用新鲜事实，录制由明确开始和停止项选择。
static SysResult_t ProductMenu_Select(OledUiPageId_t page, const char **prompt)
{
    const IpcProductServiceStatus_t *service = ProductMenu_Service(page);
    uint32_t enabled;

    if (page == OLED_UI_PAGE_STORAGE_RECORD)
    {
        //存储故障时优先提供恢复操作。
        if ((service->flags & IPC_PRODUCT_FAULT) != 0U)
        {
            *prompt = "CLEAR FAULT?";
            s_menu.intent = (IpcProductCommand_t){.target = IPC_PRODUCT_STORAGE, .operation = IPC_PRODUCT_RECOVER};
            return SYS_OK;
        }
        //只有已知录像状态或明确停用时才能决定下一步。
        if ((service->valid_flags & IPC_PRODUCT_STREAMING) == 0U &&
            ((service->valid_flags & IPC_PRODUCT_ENABLED) == 0U || (service->flags & IPC_PRODUCT_ENABLED) != 0U))
            return SYS_ERR_INVALID_STATE;
        enabled = (service->flags & IPC_PRODUCT_STREAMING) == 0U;
        *prompt = enabled ? "START RECORDING?" : "STOP RECORDING?";
        return ProductStorage_SetRecordingIntent(enabled, 0U, &s_menu.intent);
    }
    //普通服务依据有效的启用位生成显式启停命令。
    if (service == NULL || (service->valid_flags & IPC_PRODUCT_ENABLED) == 0U)
        return SYS_ERR_INVALID_STATE;
    enabled = (service->flags & IPC_PRODUCT_ENABLED) == 0U ? 1U : 0U;
    *prompt = enabled != 0U ? "ENABLE SERVICE?" : "DISABLE SERVICE?";
    if (page == OLED_UI_PAGE_NETWORK_STATUS)
        *prompt = enabled != 0U ? "START NETWORK?" : "STOP NETWORK?";
    return ProductMenu_EnabledIntent(page, enabled);
}

//浏览命令不申请写权限，按一次请求一次，等对应回执后再翻页。
static void ProductMenu_ReadFile(uint32_t index, uint32_t now)
{
    IpcProductCommand_t command = {.target = IPC_PRODUCT_STORAGE, .operation = IPC_PRODUCT_BROWSE_FILE,
        .argument_words = 1U};

    //按根目录序号发起读取；通道接收后才更新正在浏览的序号。
    command.arguments[0] = index;
    s_menu.file_result = IPC_ProductClient_Request(&command, now);
    if (s_menu.file_result == SYS_OK)
    {
        s_menu.file_index = index;
        s_menu.file_detail = false;
        s_menu.intent = command;
        s_menu.page = OLED_UI_PAGE_STORAGE_INFO;
        s_menu.waiting = true;
    }
}

//仅在原页面接受明确输入，确认取消和普通返回均不提交命令。
bool ProductMenu_Handle(OledUiPageId_t page, uint32_t event, uint32_t now, OledUiPopup_t *popup)
{
    const char *prompt = NULL;
    SysResult_t result;

    //弹窗超时或被替换后，旧确认失效。
    OledUi_PopupTick(popup, now);
    if (s_menu.confirming && (!popup->active || !popup->confirm || popup->opened != s_menu.confirmation_opened))
        s_menu.confirming = false;
    if (s_menu.confirming)
        return ProductMenu_Confirm(page, event, now, popup);
    //任务页的滚动和堆栈详情只改变本地浏览状态。
    if (!popup->active && page == OLED_UI_PAGE_TASKS &&
        (event == OLED_UI_EVENT_NEXT || event == OLED_UI_EVENT_PREVIOUS || event == OLED_UI_EVENT_SELECT))
    {
        if (event == OLED_UI_EVENT_SELECT)
            s_menu.task_cursor.stack_detail = !s_menu.task_cursor.stack_detail;
        else
            (void)OledUi_SystemTaskSelect(&s_menu.system, &s_menu.task_cursor, event == OLED_UI_EVENT_NEXT ? 1 : -1);
        return true;
    }
    if (popup->active || ProductMenu_Service(page) == NULL)
        return false;
    //USB 旋钮只切换显示组。
    if (page == OLED_UI_PAGE_USB && (event == OLED_UI_EVENT_NEXT || event == OLED_UI_EVENT_PREVIOUS))
    {
        s_menu.usb_details = event == OLED_UI_EVENT_NEXT;
        return true;
    }
    if (page == OLED_UI_PAGE_STORAGE_INFO)
    {
        //目录请求尚在等待时保留当前条目，返回键仍交给页面导航。
        if (event == OLED_UI_EVENT_BACK)
            return false;
        if (s_menu.waiting)
            return true;
        //读取失败可重试，成功后可按序号翻页或查看文件大小。
        if (s_menu.file_result != SYS_OK && event == OLED_UI_EVENT_SELECT)
            ProductMenu_ReadFile(0U, now);
        else if (event == OLED_UI_EVENT_NEXT && s_menu.snapshot.storage.browse_more != 0U)
            ProductMenu_ReadFile(s_menu.file_index + 1U, now);
        else if (event == OLED_UI_EVENT_PREVIOUS && s_menu.file_index != 0U)
            ProductMenu_ReadFile(s_menu.file_index - 1U, now);
        else if (event == OLED_UI_EVENT_SELECT)
            s_menu.file_detail = !s_menu.file_detail;
        return true;
    }
    //网络页每次显示三行，滚动时保留完整的最后一屏。
    if (page == OLED_UI_PAGE_NETWORK_STATUS && (event == OLED_UI_EVENT_NEXT || event == OLED_UI_EVENT_PREVIOUS))
    {
        if (event == OLED_UI_EVENT_NEXT && s_menu.network_row + 3U < PRODUCT_NETWORK_LINE_COUNT)
            ++s_menu.network_row;
        if (event == OLED_UI_EVENT_PREVIOUS && s_menu.network_row != 0U)
            --s_menu.network_row;
        return true;
    }
    //仅选择键可发起操作，上一请求未结束时提示忙。
    if (event != OLED_UI_EVENT_SELECT)
        return false;
    if (s_menu.waiting)
    {
        ProductMenu_Result(popup, SYS_ERR_BUSY, now);
        return true;
    }
    //根据最新服务状态生成操作，并绑定确认时需要复核的身份。
    result = IPC_ProductClient_Read(&s_menu.snapshot, now);
    if (result == SYS_OK)
        result = ProductMenu_Select(page, &prompt);
    if (result == SYS_OK)
        result = IPC_ProductClient_BindIntent(&s_menu.intent, now);
    if (result != SYS_OK)
        ProductMenu_Result(popup, result, now);
    else if (s_menu.intent.operation == IPC_PRODUCT_SET_RECORDING && s_menu.intent.arguments[0] != 0U)
    {
        //启动录像直接发送，打开等待提示直到收到结果。
        s_menu.page = page;
        result = IPC_ProductClient_Request(&s_menu.intent, now);
        s_menu.waiting = result == SYS_OK;
        if (s_menu.waiting)
            OledUi_PopupOpen(popup, "RECORD", "STARTING", false, now, PRODUCT_MENU_MESSAGE_MS);
        else
            ProductMenu_Result(popup, result, now);
    }
    else
    {
        //其余操作先保留意图，由本次弹窗接收确认。
        ProductMenu_OpenConfirmation(page, popup, "CONFIRM", prompt, now);
    }
    return true;
}

//已经离开对应页面时消化旧响应，保持新页面的输入和弹窗归属。
void ProductMenu_Poll(OledUiPageId_t page, uint32_t now, OledUiPopup_t *popup)
{
    IpcProductResponse_t response;
    bool pending = true;

    //进入文件页时从第一项开始读取；离页后下次重新打开。
    if (page != OLED_UI_PAGE_STORAGE_INFO)
        s_menu.files_open = false;
    else if (!s_menu.files_open && !s_menu.waiting)
    {
        s_menu.files_open = true;
        ProductMenu_ReadFile(0U, now);
    }
    //只接收当前请求的终结回执。
    if (!s_menu.waiting || IPC_ProductClient_ReadResponse(&response, &pending) != SYS_OK || pending ||
        response.target != s_menu.intent.target || response.operation != s_menu.intent.operation)
        return;
    //释放等待状态，旧页面的结果不占用新页面弹窗。
    s_menu.waiting = false;
    if (page != s_menu.page)
        return;
    if (response.operation == IPC_PRODUCT_BROWSE_FILE)
    {
        s_menu.file_result = response.status_revision == 0U ? SYS_ERR_INVALID_STATE : response.result;
        return;
    }
    //没有状态修订号时显示结果未知，保存配置单独反馈。
    if (response.status_revision == 0U)
        OledUi_PopupOpen(popup, "REQUEST ERROR", "STATE UNKNOWN", false, now, PRODUCT_MENU_MESSAGE_MS);
    else if (response.operation == IPC_PRODUCT_SAVE_CONFIG && response.result == SYS_OK)
        OledUi_PopupOpen(popup, "QFLASH", "CONFIG SAVED", false, now, PRODUCT_MENU_MESSAGE_MS);
    else if (response.operation == IPC_PRODUCT_SAVE_CONFIG && response.result == SYS_ERR_NOT_SUPPORTED)
        OledUi_PopupOpen(popup, "QFLASH", "SAVE BLOCKED", false, now, PRODUCT_MENU_MESSAGE_MS);
    else
        ProductMenu_Result(popup, response.result, now);
}

//采样一份完整OLED意图，同一确认请求不依赖前一条偏好命令成功。
void ProductMenu_ConfirmSave(const int32_t *values, uint32_t now, OledUiPopup_t *popup)
{
    static const uint8_t nibble_index[] = {0U, 1U, 2U, 3U, 4U, 7U, 8U};
    IpcProductCommand_t command = {.target = IPC_PRODUCT_CONFIG, .operation = IPC_PRODUCT_SAVE_CONFIG,
        .argument_words = 5U};
    uint32_t i;
    SysResult_t result;

    if (s_menu.waiting)
    {
        ProductMenu_Result(popup, SYS_ERR_BUSY, now);
        return;
    }
    //将七个紧凑显示参数打包，其余参数及菜单位置使用独立参数字。
    for (i = 0U; i < sizeof(nibble_index); ++i)
        command.arguments[0] |= (uint32_t)values[nibble_index[i]] << (4U * i);
    command.arguments[1] = (uint32_t)values[5];
    command.arguments[2] = (uint32_t)values[6];
    command.arguments[3] = s_preferences.values[IPC_PRODUCT_PREF_LAST_MENU - 1U];
    command.arguments[4] = OLED_UI_PAGE_TOOLS;
    //保留确认时的命令身份，按键确认后再发送。
    result = IPC_ProductClient_BindIntent(&command, now);
    if (result != SYS_OK)
    {
        ProductMenu_Result(popup, result, now);
        return;
    }
    s_menu.intent = command;
    ProductMenu_OpenConfirmation(OLED_UI_PAGE_TOOLS, popup, "QFLASH", "SAVE CONFIG?", now);
}

//启动快照只应用一次；后续状态发布不会覆盖旋钮修改。
void ProductMenu_RestoreDisplay(int32_t *values, uint32_t now)
{
    static bool initialized;
    uint32_t i;

    //等待首份带配置版本的快照，后续刷新保留本地调节值。
    if (initialized || IPC_ProductClient_Read(&s_menu.snapshot, now) != SYS_OK ||
        s_menu.snapshot.config.schema_version == 0U)
        return;
    initialized = true;
    if (s_menu.snapshot.config.boot_oled_valid != 0U)
    {
        //同步显示值和偏好比较基线，避免把启动恢复当成新修改。
        for (i = 0U; i < IPC_PRODUCT_OLED_PREFERENCE_COUNT; ++i)
        {
            values[i] = (int32_t)s_menu.snapshot.config.boot_oled[i];
            s_preferences.values[i] = s_menu.snapshot.config.boot_oled[i];
        }
        s_preferences.dirty &= ~((1UL << IPC_PRODUCT_OLED_PREFERENCE_COUNT) - 1U);
    }
}

//仅提交一次当前值，待后续用户实际修改才再次标记该字段。
void ProductMenu_StagePreferences(const int32_t values[IPC_PRODUCT_OLED_PREFERENCE_COUNT],
    OledUiPageId_t page, uint32_t now)
{
    const OledUiPage_t *info;
    IpcProductCommand_t command = {.target = IPC_PRODUCT_CONFIG, .operation = IPC_PRODUCT_SET_PREFERENCE,
        .argument_words = 2U};
    uint32_t current[IPC_PRODUCT_PREF_LAST_PAGE];
    uint32_t index;

    //按采样周期观察旋钮，降低主循环的 IPC 工作量。
    if (s_preferences.observed && now - s_preferences.checked_ms < PRODUCT_PREFERENCE_SAMPLE_MS)
        return;
    s_preferences.checked_ms = now;
    for (index = 0U; index < IPC_PRODUCT_OLED_PREFERENCE_COUNT; ++index)
        current[index] = (uint32_t)values[index];
    current[IPC_PRODUCT_PREF_LAST_MENU - 1U] = s_preferences.values[IPC_PRODUCT_PREF_LAST_MENU - 1U];
    if (OledUi_PageGet(page, &info) == SYS_OK && info->type == OLED_UI_PAGE_TYPE_MENU)
        current[IPC_PRODUCT_PREF_LAST_MENU - 1U] = (uint32_t)page;
    //新增子页继承父菜单的持久身份，保持已有配置格式。
    if (page == OLED_UI_PAGE_STORAGE_RECORD)
        current[IPC_PRODUCT_PREF_LAST_PAGE - 1U] = OLED_UI_PAGE_STORAGE;
    else
        current[IPC_PRODUCT_PREF_LAST_PAGE - 1U] = (uint32_t)(page == OLED_UI_PAGE_NETWORK_STATUS ? OLED_UI_PAGE_NETWORK : page);

    //首轮建立基线，之后只为发生变化的字段置位并延后提交。
    for (index = 0U; index < IPC_PRODUCT_PREF_LAST_PAGE; ++index)
    {
        if (s_preferences.observed && current[index] != s_preferences.values[index])
        {
            s_preferences.dirty |= 1UL << index;
            s_preferences.changed_ms = now;
        }
        s_preferences.values[index] = current[index];
    }
    s_preferences.observed = true;
    if (s_preferences.dirty == 0U || s_menu.waiting || s_menu.confirming ||
        now - s_preferences.changed_ms < PRODUCT_PREFERENCE_DELAY_MS)
        return;

    //每轮最多发送一个字段，提交失败时保留脏位等待重试。
    for (index = 0U; index < IPC_PRODUCT_PREF_LAST_PAGE; ++index)
    {
        uint32_t bit = 1UL << index;

        if ((s_preferences.dirty & bit) == 0U)
            continue;
        command.arguments[0] = index + 1U;
        command.arguments[1] = s_preferences.values[index];
        if (IPC_ProductClient_Request(&command, now) == SYS_OK)
            s_preferences.dirty &= ~bit;
        return;
    }
}

//既有OLED控件每次显示三行，USB状态可用旋钮切到统计和诊断一组。
bool ProductMenu_BuildStatus(OledUiPageId_t page, uint32_t now, OledUiStatus_t *status)
{
    bool fresh;
    bool built;
    uint32_t row;

    //仅处理本模块接管的状态页，一次渲染读取一份快照。
    if (status == NULL || (ProductMenu_Service(page) == NULL && page != OLED_UI_PAGE_CAMERA_FORMAT))
        return false;
    fresh = IPC_ProductClient_Read(&s_menu.snapshot, now) == SYS_OK;
    if (page == OLED_UI_PAGE_CAMERA_STATUS)
    {
        built = ProductCamera_BuildStatus(&s_menu.snapshot.camera, fresh, status);
        //只在发起操作的相机页显示等待提示。
        if (built && s_menu.waiting && s_menu.page == page)
            memcpy(status->lines[2], "REQ: PROCESSING", sizeof("REQ: PROCESSING"));
        return built;
    }
    if (page == OLED_UI_PAGE_CAMERA_FORMAT)
        return ProductCamera_BuildProfile(&s_menu.snapshot.camera, fresh, status);
    if (page == OLED_UI_PAGE_STORAGE_INFO)
    {
        const IpcProductStorageStatus_t *storage = &s_menu.snapshot.storage;

        memset(status, 0, sizeof(*status));
        status->first_row = 1U;
        //先显示过期、录像占用或读取进度，再显示目录内容。
        if (!fresh)
            strcpy(status->lines[0], "STORAGE STALE");
        else if ((storage->service.flags & IPC_PRODUCT_STREAMING) != 0U)
            strcpy(status->lines[0], "RECORDING ACTIVE");
        else if (s_menu.waiting || !s_menu.files_open)
            strcpy(status->lines[0], "READING...");
        else if (s_menu.file_result != SYS_OK)
        {
            (void)snprintf(status->lines[0], sizeof(status->lines[0]), "READ ERROR %ld", (long)s_menu.file_result);
            strcpy(status->lines[1], "PRESS TO RETRY");
        }
        else if (storage->browse_index != s_menu.file_index || storage->browse_name[0] == 0)
            strcpy(status->lines[0], "NO FILES");
        else
        {
            //目录索引匹配后，展示文件名及当前选择的大小或翻页提示。
            (void)snprintf(status->lines[0], sizeof(status->lines[0]), "%.12s", storage->browse_name);
            if (s_menu.file_detail)
                (void)snprintf(status->lines[1], sizeof(status->lines[1]), "%lu BYTES", (unsigned long)storage->browse_size);
            else
                strcpy(status->lines[1], "PRESS FOR SIZE");
            strcpy(status->lines[2], storage->browse_more ? "TURN FOR NEXT" : "LAST FILE");
        }
        return true;
    }
    if (page == OLED_UI_PAGE_STORAGE_RECORD)
    {
        built = ProductStorage_BuildRecording(&s_menu.snapshot.storage, fresh, status);
        //故障时显示清除提示；有有效状态时才显示录像启停。
        if (built && fresh && (s_menu.snapshot.storage.service.flags & IPC_PRODUCT_FAULT) != 0U)
            strcpy(status->lines[0], "PRESS TO CLEAR");
        else if (built && fresh && ((s_menu.snapshot.storage.service.valid_flags & IPC_PRODUCT_STREAMING) != 0U ||
            ((s_menu.snapshot.storage.service.valid_flags & IPC_PRODUCT_ENABLED) != 0U &&
             (s_menu.snapshot.storage.service.flags & IPC_PRODUCT_ENABLED) == 0U)))
            strcpy(status->lines[0], (s_menu.snapshot.storage.service.flags & IPC_PRODUCT_STREAMING) ?
                "STOP RECORDING" : "START RECORDING");
        return built;
    }
    if (page == OLED_UI_PAGE_NETWORK_STATUS)
    {
        if (ProductNetwork_Render(&s_menu.snapshot.network, fresh,
            s_menu.waiting && s_menu.page == page, &s_render_text.network) != SYS_OK)
            return false;
        //从当前滚动位置复制三行网络状态。
        status->first_row = 1U;
        for (row = 0U; row < 3U; ++row)
            memcpy(status->lines[row], s_render_text.network.lines[s_menu.network_row + row], sizeof(status->lines[row]));
        return true;
    }
    //USB 页按概览或诊断组选择三行。
    if (ProductUsb_Render(&s_menu.snapshot.usb, fresh,
        s_menu.waiting && s_menu.page == page, &s_render_text.usb) != SYS_OK)
        return false;
    status->first_row = 1U;
    for (row = 0U; row < 3U; ++row)
        memcpy(status->lines[row], s_render_text.usb.lines[row + (s_menu.usb_details ? 3U : 0U)],
            sizeof(status->lines[row]));
    return true;
}

//没有新鲜的产品数据时，让原渲染器显示未发布或陈旧状态。
bool ProductMenu_BuildSystem(OledUiPageId_t page, const IpcApplicationView_t *ipc,
    uint32_t now, OledUiStatus_t *status)
{
    uint32_t generation;
    uint32_t received;
    const OledUiSystemStatus_t *system = NULL;
    bool rendered;

    //只接管任务、内存、CPU 和运行时四个系统页。
    if (page != OLED_UI_PAGE_TASKS && page != OLED_UI_PAGE_MEMORY &&
        page != OLED_UI_PAGE_CPU && page != OLED_UI_PAGE_RUNTIME)
        return false;
    //快照与接收时间均有效时才交付系统视图。
    if (IPC_ProductClient_Read(&s_menu.snapshot, now) == SYS_OK &&
        IPC_ProductClient_ReadStamp(&generation, &received, now) == SYS_OK &&
        ProductSystemView_Build(&s_menu.snapshot, generation, received, &s_menu.system) == SYS_OK)
    {
        system = &s_menu.system;
        if (page == OLED_UI_PAGE_TASKS)
            (void)OledUi_SystemTaskSelect(system, &s_menu.task_cursor, 0);
    }
    //缺少系统视图时由渲染器显示状态；运行时页可附加配置结果。
    rendered = OledUi_SystemBuild(page, ipc, system, &s_menu.task_cursor, now, status);
    if (rendered && page == OLED_UI_PAGE_RUNTIME && system != NULL)
    {
        uint32_t used = strlen(status->lines[2]);
        const IpcProductConfigStatus_t *config = &s_menu.snapshot.config;

        if (config->last_result != SYS_OK)
            (void)snprintf(&status->lines[2][used], sizeof(status->lines[2]) - used,
                " CFG %ld", (long)config->last_result);
        else if (config->pending_save != 0U)
            (void)snprintf(&status->lines[2][used], sizeof(status->lines[2]) - used, " CFG WAIT");
    }
    return rendered;
}
