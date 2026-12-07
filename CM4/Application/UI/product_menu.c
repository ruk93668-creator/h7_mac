#include "product_menu.h"
#include "ipc_product_client.h"
#include "product_camera.h"
#include "product_usb.h"
#include <stdio.h>
#include <string.h>

//确认和终结沿用原页面弹窗，等待态保持独立的请求身份。
#define PRODUCT_MENU_CONFIRM_MS 5000U
//暂时呈现终结后恢复原信息页。
#define PRODUCT_MENU_MESSAGE_MS 2200U

//同一个OLED主循环持有意图、请求及完整只读状态副本。
static struct
{
    IpcProductSnapshot_t snapshot; //最近一次取得的本地产品视图。
    IpcProductCommand_t intent; //用户确认前只在本核保存的显式意图。
    OledUiPageId_t page; //发起操作的原页面。
    bool confirming; //本弹窗拥有确认权限。
    bool waiting; //已经把操作交给IPC执行者。
    bool usb_details; //旋钮在USB页切换两组三行数据。
} s_menu;

static const IpcProductServiceStatus_t *ProductMenu_Service(OledUiPageId_t page);
static SysResult_t ProductMenu_EnabledIntent(OledUiPageId_t page, uint32_t enabled);
static void ProductMenu_Result(OledUiPopup_t *popup, SysResult_t result, uint32_t now);

//启停依据来自新鲜的所有者状态，不把未发布或已过期的位当作关闭。
static const IpcProductServiceStatus_t *ProductMenu_Service(OledUiPageId_t page)
{
    if (page == OLED_UI_PAGE_CAMERA_STATUS)
        return &s_menu.snapshot.camera.service;
    if (page == OLED_UI_PAGE_USB)
        return &s_menu.snapshot.usb.service;
    return NULL;
}

//从独立页面适配器取得明确的开启或关闭参数。
static SysResult_t ProductMenu_EnabledIntent(OledUiPageId_t page, uint32_t enabled)
{
    if (page == OLED_UI_PAGE_CAMERA_STATUS)
        return ProductCamera_SetEnabledIntent(enabled, &s_menu.intent);
    if (page == OLED_UI_PAGE_USB)
        return ProductUsb_MakeEnabledIntent(enabled, &s_menu.intent);
    return SYS_ERR_NOT_SUPPORTED;
}

//保持原返回码。未能确定远端终结时单独提示状态未知。
static void ProductMenu_Result(OledUiPopup_t *popup, SysResult_t result, uint32_t now)
{
    char message[20U];

    if (result == SYS_OK)
    {
        OledUi_PopupOpen(popup, "COMPLETE", "STATE UPDATED", false, now, PRODUCT_MENU_MESSAGE_MS);
        return;
    }
    (void)snprintf(message, sizeof(message), "RESULT %ld", (long)result);
    OledUi_PopupOpen(popup, "REQUEST ERROR", message, false, now, PRODUCT_MENU_MESSAGE_MS);
}

//确认后重新证明页面和目标状态，取消、过期或新事实都不会触发旧动作。
bool ProductMenu_Handle(OledUiPageId_t page, uint32_t event, uint32_t now, OledUiPopup_t *popup)
{
    const IpcProductServiceStatus_t *service = ProductMenu_Service(page);
    SysResult_t result;
    uint32_t enabled;

    OledUi_PopupTick(popup, now);
    if (s_menu.confirming && !popup->active)
        s_menu.confirming = false;
    if (s_menu.confirming)
    {
        if (event != OLED_UI_EVENT_SELECT && event != OLED_UI_EVENT_BACK)
            return true;
        popup->active = false;
        s_menu.confirming = false;
        if (event == OLED_UI_EVENT_BACK)
            return true;

        result = IPC_ProductClient_Read(&s_menu.snapshot, now);
        if (result == SYS_OK && page == s_menu.page && service != NULL &&
            (service->valid_flags & IPC_PRODUCT_ENABLED) != 0U &&
            ((service->flags & IPC_PRODUCT_ENABLED) != 0U) != (s_menu.intent.arguments[0] != 0U))
            result = IPC_ProductClient_Request(&s_menu.intent, now);
        else
            result = SYS_ERR_INVALID_STATE;
        if (result == SYS_OK)
        {
            s_menu.waiting = true;
            OledUi_PopupOpen(popup, "REQUEST", "PROCESSING", false, now, PRODUCT_MENU_MESSAGE_MS);
        }
        else
            ProductMenu_Result(popup, result, now);
        return true;
    }
    if (popup->active || service == NULL)
        return false;
    if (page == OLED_UI_PAGE_USB && (event == OLED_UI_EVENT_NEXT || event == OLED_UI_EVENT_PREVIOUS))
    {
        s_menu.usb_details = event == OLED_UI_EVENT_NEXT;
        return true;
    }
    if (event != OLED_UI_EVENT_SELECT)
        return false;
    if (s_menu.waiting)
    {
        ProductMenu_Result(popup, SYS_ERR_BUSY, now);
        return true;
    }
    result = IPC_ProductClient_Read(&s_menu.snapshot, now);
    if (result != SYS_OK || (service->valid_flags & IPC_PRODUCT_ENABLED) == 0U)
    {
        ProductMenu_Result(popup, SYS_ERR_INVALID_STATE, now);
        return true;
    }

    enabled = (service->flags & IPC_PRODUCT_ENABLED) == 0U ? 1U : 0U;
    result = ProductMenu_EnabledIntent(page, enabled);
    if (result != SYS_OK)
        ProductMenu_Result(popup, result, now);
    else
    {
        s_menu.page = page;
        s_menu.confirming = true;
        OledUi_PopupOpen(popup, "CONFIRM", enabled != 0U ? "ENABLE SERVICE?" : "DISABLE SERVICE?",
            true, now, PRODUCT_MENU_CONFIRM_MS);
    }
    return true;
}

//已经离开对应页面时消化旧响应，保持新页面的输入和弹窗归属。
void ProductMenu_Poll(OledUiPageId_t page, uint32_t now, OledUiPopup_t *popup)
{
    IpcProductResponse_t response;
    bool pending = true;

    if (!s_menu.waiting || IPC_ProductClient_ReadResponse(&response, &pending) != SYS_OK || pending ||
        response.target != s_menu.intent.target || response.operation != s_menu.intent.operation)
        return;
    s_menu.waiting = false;
    if (page != s_menu.page)
        return;
    if (response.status_revision == 0U)
        OledUi_PopupOpen(popup, "REQUEST ERROR", "STATE UNKNOWN", false, now, PRODUCT_MENU_MESSAGE_MS);
    else
        ProductMenu_Result(popup, response.result, now);
}

//既有OLED控件每次显示三行，USB状态可用旋钮切到统计和诊断一组。
bool ProductMenu_BuildStatus(OledUiPageId_t page, uint32_t now, OledUiStatus_t *status)
{
    ProductUsbView_t usb;
    bool fresh;
    bool built;
    uint32_t row;

    if (status == NULL || (ProductMenu_Service(page) == NULL && page != OLED_UI_PAGE_CAMERA_FORMAT))
        return false;
    fresh = IPC_ProductClient_Read(&s_menu.snapshot, now) == SYS_OK;
    if (page == OLED_UI_PAGE_CAMERA_STATUS)
    {
        built = ProductCamera_BuildStatus(&s_menu.snapshot.camera, fresh, status);
        if (built && s_menu.waiting && s_menu.page == page)
            memcpy(status->lines[2], "REQ: PROCESSING", sizeof("REQ: PROCESSING"));
        return built;
    }
    if (page == OLED_UI_PAGE_CAMERA_FORMAT)
        return ProductCamera_BuildProfile(&s_menu.snapshot.camera, fresh, status);
    if (ProductUsb_Render(&s_menu.snapshot.usb, fresh, s_menu.waiting && s_menu.page == page, &usb) != SYS_OK)
        return false;
    status->first_row = 1U;
    for (row = 0U; row < 3U; ++row)
        memcpy(status->lines[row], usb.lines[row + (s_menu.usb_details ? 3U : 0U)], sizeof(status->lines[row]));
    return true;
}
