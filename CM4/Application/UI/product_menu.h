#ifndef CM4_PRODUCT_MENU_H
#define CM4_PRODUCT_MENU_H

#include "oled_ui_anim.h"
#include "oled_ui_status.h"

//在既有信息页拦截显式操作和弹窗确认，返回是否消费输入。
bool ProductMenu_Handle(OledUiPageId_t page, uint32_t event, uint32_t now, OledUiPopup_t *popup);

//把完成结果送回原页面，同一操作只显示一次终结。
void ProductMenu_Poll(OledUiPageId_t page, uint32_t now, OledUiPopup_t *popup);

//生成当前产品页的三行真实状态，其他页面仍由原渲染器处理。
bool ProductMenu_BuildStatus(OledUiPageId_t page, uint32_t now, OledUiStatus_t *status);

#endif
