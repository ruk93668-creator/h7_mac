#ifndef CM4_PRODUCT_USB_H
#define CM4_PRODUCT_USB_H

#include "ipc_product.h"
#include <stdbool.h>

//六行本地显示模型，不直接写OLED或共享内存。
#define PRODUCT_USB_LINE_COUNT 6U
//每行预留NUL，最长有符号结果与首错也不能越过缓冲区。
#define PRODUCT_USB_LINE_BYTES 32U

//显示使用收到的事实副本，未知与陈旧信息不能显示为关闭或成功。
typedef struct
{
    char lines[PRODUCT_USB_LINE_COUNT][PRODUCT_USB_LINE_BYTES]; //固定宽度ASCII文本。
} ProductUsbView_t;

//纯格式化：fresh由IPC接收方使用CM4本地接收时间判断，不在此读取外设。
//pending只显示处理中，不修改收到的启停、枚举或传输事实。
SysResult_t ProductUsb_Render(const IpcProductUsbStatus_t *status, bool fresh,
    bool pending, ProductUsbView_t *view);

//构造明确的开启或关闭意图，enabled只能为0或1，禁止按旧状态推测切换。
//返回意图中的会话身份为零，由唯一IPC客户端完成身份绑定及提交。
SysResult_t ProductUsb_MakeEnabledIntent(uint32_t enabled, IpcProductCommand_t *intent);

#endif
