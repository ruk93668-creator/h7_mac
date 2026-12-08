#ifndef CM7_SERVICE_CONFIG_QFLASH_H
#define CM7_SERVICE_CONFIG_QFLASH_H

#include "config_manager.h"
#include "../../Platform/Storage/qflash_backup.h"

//一次保存从目标擦除推进到独立提交页验读。
typedef enum
{
    CONFIG_QFLASH_IDLE = 0, //等待新的完整保存事务。
    CONFIG_QFLASH_BODY_PENDING, //允许编程正文。
    CONFIG_QFLASH_BODY_READBACK, //等待完整正文验读。
    CONFIG_QFLASH_COMMIT_PENDING, //允许编程提交页。
    CONFIG_QFLASH_COMMIT_READBACK, //等待完整槽验读和备份终结。
    CONFIG_QFLASH_STOPPED //已有错误，保留日志并拒绝新写入。
} ConfigQflashPhase_t;

//固定后端驻留内部静态RAM，由ConfigManager既有调用者独占。
typedef struct
{
    QflashNor_t nor; //初始化时复制固定访问端口。
    QflashBackup_t *backup; //写入时使用独立静态日志实例，只读时为空。
    ConfigQflashPhase_t phase; //当前保存阶段。
    uint32_t target; //本事务唯一逻辑槽。
    uint8_t body[CONFIG_BODY_BYTES]; //本次已确认的正文。
    uint8_t commit[CONFIG_COMMIT_BYTES]; //本次已确认的提交字节。
    bool bound; //后端只绑定一次。
    bool busy; //回调期间拒绝重入。
} ConfigQflash_t;

//初次绑定零初始化对象；NULL池只读，指定池启用持久原件保护。
SysResult_t ConfigQflash_Init(ConfigQflash_t *storage, const QflashNor_t *nor,
    const QflashBackupPool_t *pool, QflashBackup_t *journal, ConfigBackend_t *backend);

#endif
