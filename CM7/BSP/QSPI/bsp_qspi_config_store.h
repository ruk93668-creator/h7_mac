#ifndef H7MAC_BSP_QSPI_CONFIG_STORE_H
#define H7MAC_BSP_QSPI_CONFIG_STORE_H

#include "bsp_qspi.h"
#include "qflash_config_layout.h"

#if QFLASH_CONFIG_FIELD_ADMITTED
//配置后端专用，页编程限于日志和两个配置槽。
SysResult_t BSP_QSPI_ConfigProgram(uint32_t address, const void *data, uint32_t size,
    uint32_t budget, BspQspiWriteDiagnostics_t *diag);
//擦除只接受配置槽的完整原件，日志区永不擦除。
SysResult_t BSP_QSPI_ConfigErase(uint32_t address, const void *original, uint32_t size,
    uint32_t budget, BspQspiWriteDiagnostics_t *diag);
#endif

#endif
