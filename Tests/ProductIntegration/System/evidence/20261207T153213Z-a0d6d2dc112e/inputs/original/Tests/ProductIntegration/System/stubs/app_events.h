#ifndef PRODUCT_SYSTEM_HOST_APP_EVENTS_H
#define PRODUCT_SYSTEM_HOST_APP_EVENTS_H

#include "runtime_event.h"
#include <stdbool.h>

//Host仅替换RTOS边界；真实ARMCC编译使用正式app_events/FreeRTOS头。
typedef uint32_t UBaseType_t;
typedef uint32_t StackType_t;
bool App_EventsIsOwner(RuntimeEventTarget_t target);
bool App_EventsReadStackWatermarks(UBaseType_t remaining_words[RUNTIME_TARGET_COUNT]);

#endif
