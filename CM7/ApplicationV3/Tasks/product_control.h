#ifndef CM7_V3_PRODUCT_CONTROL_H
#define CM7_V3_PRODUCT_CONTROL_H

//在原Control轮次处理产品IPC；所有外设动作仍由Supervisor和所属服务执行。
void AppV3_ProductControlPoll(void);

#endif
