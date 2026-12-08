#ifndef CM7_PLATFORM_QFLASH_NOR_H
#define CM7_PLATFORM_QFLASH_NOR_H

#include "sys_result.h"
#include "qflash_config_layout.h"
#include <stdbool.h>
#include <stdint.h>

//W25Q128芯片容量、擦除单元和编程页，单位为字节。
#define QFLASH_NOR_CAPACITY_BYTES 0x01000000U
#define QFLASH_NOR_SECTOR_BYTES 4096U
#define QFLASH_NOR_PAGE_BYTES 256U
//单次同步访问的毫秒上限。
#define QFLASH_NOR_MAX_MS 60000U


//完成长度和底层首错独立记录，清理结果不覆盖首错。
typedef struct
{
    uint32_t completed; //已确认字节数。
    SysResult_t primary_result; //底层首个访问结果。
    SysResult_t cleanup_result; //独立清理结果。
    bool completion_unknown; //内部修改完成状态未知。
} QflashNorIo_t;

//固定端口，构建时绑定的硬件策略决定操作资格。
typedef struct
{
    void *context; //端口私有状态。
    uint32_t (*tick)(void *context); //单调毫秒Tick，允许回绕。
    SysResult_t (*read)(void *context, uint32_t address, void *data, uint32_t size,
        uint32_t budget, QflashNorIo_t *io); //实际读取指定芯片偏移。
    SysResult_t (*program)(void *context, uint32_t address, const void *data, uint32_t size,
        uint32_t budget, QflashNorIo_t *io); //受限页编程，允许缺省。
    SysResult_t (*erase)(void *context, uint32_t address, const void *original, uint32_t size,
        uint32_t budget, QflashNorIo_t *io); //扇区擦除，调用者先独立持久备份。
} QflashNor_t;

//从唯一事务起点推导剩余毫秒数，调用者须先绑定端口。
uint32_t QflashNor_Remaining(const QflashNor_t *nor, uint32_t started, uint32_t budget);
//读取合法芯片范围，保留已确认长度。
SysResult_t QflashNor_Read(const QflashNor_t *nor, uint32_t address, void *data,
    uint32_t size, uint32_t budget, QflashNorIo_t *io);
//只接受同一物理页内的编程请求。
SysResult_t QflashNor_Program(const QflashNor_t *nor, uint32_t address, const void *data,
    uint32_t size, uint32_t budget, QflashNorIo_t *io);
//只接受对齐的完整扇区和对应原件。
SysResult_t QflashNor_Erase(const QflashNor_t *nor, uint32_t address, const void *original,
    uint32_t size, uint32_t budget, QflashNorIo_t *io);

//仅由CM7启动入口显式调用，记录一次初始化结果。
SysResult_t QflashNor_OpenBsp(void);
//返回当前产品固定的只读W25Q128端口。
const QflashNor_t *QflashNor_GetBsp(void);

//配置业务固定端口，未准入构建仅返回读取能力。
const QflashNor_t *QflashNor_GetConfigBsp(void);

#endif
