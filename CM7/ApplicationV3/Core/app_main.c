#include "app_context.h"
#include "app_main.h"
#include "product_configuration.h"
#include "framework_init.h"
#include "../Runtime/service_record.h"
#include <stddef.h>

//Framework 在 BOOT 前写一次，之后各服务只读。
static AppV3Context_t s_context;
//启动时确定板级分区和录像参数，浏览与录像共用这份只读配置。
static AppStorageConfig_t s_storage;

//框架初始化阶段准备V3共享配置和Record槽
SysResult_t App_Init(void)
{
    s_context.video = VideoConfig_GetDefault();
    if (AppV3ProductConfig_FreezeStorage(&s_storage) != SYS_OK)
        return SYS_ERR_INVALID_STATE;
    s_context.storage = &s_storage;

    //缺少配置时不放行业务任务。
    if (s_context.video == NULL || s_context.storage == NULL)
        return SYS_ERR_INVALID_STATE;
    return AppV3Record_Init();
}

//提供调度启动后只读的共享上下文
const AppV3Context_t *AppV3_GetContext(void)
{
    return &s_context;
}

FRAMEWORK_INIT_REGISTER(App_Init, INIT_LEVEL_APPLICATION);
