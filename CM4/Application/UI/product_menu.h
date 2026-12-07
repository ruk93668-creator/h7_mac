#ifndef CM4_PRODUCT_MENU_H
#define CM4_PRODUCT_MENU_H

#include "oled_ui_anim.h"
#include "oled_ui_status.h"
#include "ipc_product.h"

//在既有信息页拦截显式操作和弹窗确认，返回是否消费输入。
bool ProductMenu_Handle(OledUiPageId_t page, uint32_t event, uint32_t now, OledUiPopup_t *popup);

//把完成结果送回原页面，同一操作只显示一次终结。
void ProductMenu_Poll(OledUiPageId_t page, uint32_t now, OledUiPopup_t *popup);

//把已确认修改合并成RAM偏好请求，独立于操作弹窗和QSPI访问。
void ProductMenu_StagePreferences(const int32_t values[IPC_PRODUCT_OLED_PREFERENCE_COUNT],
    OledUiPageId_t page, uint32_t now);

//生成当前产品页的三行真实状态，其他页面仍由原渲染器处理。
bool ProductMenu_BuildStatus(OledUiPageId_t page, uint32_t now, OledUiStatus_t *status);

//将当前有时效证明的System数据交给原页面渲染器。
bool ProductMenu_BuildSystem(OledUiPageId_t page, const IpcApplicationView_t *ipc,
    uint32_t now, OledUiStatus_t *status);

#endif
