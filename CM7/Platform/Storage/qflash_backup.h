#ifndef CM7_QFLASH_BACKUP_H
#define CM7_QFLASH_BACKUP_H

#include "qflash_nor.h"
#include <stdbool.h>
#include <stdint.h>

//每份完整扇区原件固定占用一个描述扇区和一个数据扇区，单位为字节。
#define QFLASH_BACKUP_RECORD_BYTES 8192U

//固定构建调用者提供已授权的连续子池，本模块不分配硬件地址。
typedef struct
{
    uint32_t start; //首个描述扇区的物理偏移，须为4KiB对齐。
    uint32_t bytes; //完整8KiB记录的总空间，不包含其他owner。
    uint32_t volume_id; //非零持久卷身份，重启后必须保持一致。
} QflashBackupPool_t;

//静态内部RAM由唯一配置后端持有，禁止运行期改写内部成员或重新初始化解锁。
typedef struct
{
    QflashNor_t nor; //初始化时复制的固定NOR访问端口。
    QflashBackupPool_t pool; //初始化后不可变的精确授权子池。
    uint32_t signature; //防止重复Init掩盖未决事务。
    uint32_t next_record; //完整扫描确认的连续已占记录数。
    uint32_t active_record; //本次记录的零起始序号。
    uint32_t target; //本次精确配置槽物理地址。
    uint32_t data_crc; //已保存完整4096B原字节的CRC32。
    uint32_t header_crc; //本次描述页的CRC32。
    uint32_t intent_crc; //本次目标修改意图页的CRC32。
    uint32_t done_crc; //已验证整槽完成后写入的终结页CRC32。
    QflashNorIo_t first_error; //首错、清理错和底层完成未知独立保存。
    bool busy; //阻止同一固定入口及回调递归进入本上下文。
    bool active; //备份开始后直到独立DONE完整验读前一直占用。
    bool blocked; //破损、未决或I/O失败锁住后续追加。
    bool finish_attempted; //终结只允许一次物理写入尝试，禁止错误后重试。
    uint8_t metadata[QFLASH_NOR_SECTOR_BYTES]; //完整描述扇区扫描缓冲，不依赖SDRAM。
    uint8_t page[QFLASH_NOR_PAGE_BYTES]; //固定字节协议的待编程页。
    uint8_t verify[QFLASH_NOR_PAGE_BYTES]; //与写入源独立的重读缓冲。
} QflashBackup_t;

//只绑定调用者已指定的精确子池，不访问NOR、不格式化；ctx必须零初始化且静态驻留。
//公共BSP仍默认拒绝写入，调用者不得把此形状校验当作物理分配或擦写授权。
SysResult_t QflashBackup_Init(QflashBackup_t *ctx, const QflashNor_t *nor,
    const QflashBackupPool_t *pool);

//全池扫描、原件全量比较及持久提交、INTENT独立验读成功后才允许修改目标。
//仅接受精确Config A/B；original为当前完整4096B，整个调用期间独占有效且不与ctx/io重叠。
//一次事务只处理一槽；所有步骤共享budget，io.completed只表示已验原件字节而非目标写入量。
SysResult_t QflashBackup_Begin(QflashBackup_t *ctx, uint32_t target,
    const void *original, uint32_t budget, QflashNorIo_t *io);

//仅固定适配器在完整新配置槽已独立验读后调用；本模块不替调用者证明目标业务内容。
//只追加预留的独立DONE页并验读；失败不重试，不擦除，不清FAULT或UNKNOWN。
SysResult_t QflashBackup_Finish(QflashBackup_t *ctx, uint32_t budget, QflashNorIo_t *io);

#endif
