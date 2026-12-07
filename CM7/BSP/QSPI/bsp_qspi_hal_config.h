#ifndef CM7_BSP_QSPI_HAL_CONFIG_H
#define CM7_BSP_QSPI_HAL_CONFIG_H

//CM7预包含启用QSPI模块，不修改共享HAL配置或CM4编译环境。
#ifndef HAL_QSPI_MODULE_ENABLED
//仅为登记QSPI源文件的CM7目标打开HAL声明及实现。
#define HAL_QSPI_MODULE_ENABLED
#endif

#endif
