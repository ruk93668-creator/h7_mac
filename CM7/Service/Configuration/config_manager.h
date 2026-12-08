#ifndef H7MAC_CONFIG_MANAGER_H
#define H7MAC_CONFIG_MANAGER_H

#include "config_model.h"
#include <stddef.h>

//旋钮或菜单连续修改在静止三秒后合并保存。
#define CONFIG_DEBOUNCE_MS 3000U
//统一事务期限小于半圈，便于无符号Tick差比较。
#define CONFIG_MAX_BUDGET_MS 60000U

//固定调用入口在初始化时绑定，模块不创建任务或修改调用者身份。
typedef enum
{
    CONFIG_ACCESS_LOAD = 0,
    CONFIG_ACCESS_STAGE,
    CONFIG_ACCESS_COMMIT
} ConfigAccess_t;

//底层首错与清理错独立，未知完成不能通过重试掩盖。
typedef struct
{
    uint32_t completed; //本次调用已确认的字节数。
    SysResult_t primary_result; //底层保留的原始结果。
    SysResult_t cleanup_result; //独立清理结果。
    bool completion_unknown; //硬件内部操作完成状态不能证明。
} ConfigIoResult_t;

//只允许两个已独占的逻辑扇区；本模块不选择物理地址或开放BSP写窗口。
typedef struct
{
    void *context; //由唯一后端拥有，初始化后保持有效。
    uint32_t (*tick)(void *context); //与事务预算一致的单调毫秒Tick。
    //只读取指定逻辑扇区内的数据，必须报告实际完成长度。
    SysResult_t (*read)(void *context, uint32_t slot, uint32_t offset,
        void *data, uint32_t size, uint32_t budget, ConfigIoResult_t *result);
    //实现者必须先完成现行EraseSector所要求的持久完整备份，RAM不是持久备份。
    SysResult_t (*erase)(void *context, uint32_t slot,
        const void *backup, uint32_t size, uint32_t budget, ConfigIoResult_t *result);
    //只编程当前逻辑扇区的已擦除区间，不暴露物理地址选择。
    SysResult_t (*program)(void *context, uint32_t slot, uint32_t offset,
        const void *data, uint32_t size, uint32_t budget, ConfigIoResult_t *result);
} ConfigBackend_t;

//LOAD只授权启动入口，STAGE只授权Control，COMMIT还须证明业务静止。
typedef struct
{
    void *context; //固定入口的本地状态，不来自IPC可写参数。
    SysResult_t (*check)(void *context, ConfigAccess_t operation);
} ConfigGuard_t;

//保存结论包含提交响应可能丢失的情况。
typedef enum
{
    CONFIG_OUTCOME_NONE = 0,
    CONFIG_OUTCOME_NO_CHANGE,
    CONFIG_OUTCOME_COMMITTED,
    CONFIG_OUTCOME_UNCOMMITTED,
    CONFIG_OUTCOME_UNKNOWN
} ConfigOutcome_t;

//只读诊断保留首次实际错误、当前阶段和最后确认代次。
typedef struct
{
    SysResult_t last_result; //最近一次明确接口结果。
    SysResult_t first_error; //本次启动的首个实际I/O或协议错误。
    SysResult_t cleanup_result; //对应底层操作的独立清理结果。
    uint32_t stage; //0扫描A、1扫描B、2擦除、3写体、4验体、5提交、6验全页。
    uint32_t sequence; //最后确认有效的持久代次。
    uint32_t revision; //RAM期望值修订，耗尽时拒绝继续修改。
    uint32_t target_slot; //本次写目标，0和1之外表示未选择。
    uint32_t completed; //最后一次底层调用确认的字节数。
    ConfigOutcome_t outcome; //本次保存是否明确提交。
    ConfigSelection_t selection; //加载或提交前的双副本选择结果。
    ConfigSlotState_t slots[2]; //最近完整读取后各副本状态。
    bool using_defaults; //尚未取得有效的持久用户配置。
    bool dirty; //RAM期望与最后已保存配置不同。
    bool write_blocked; //缺少准入、读取失败或歧义时禁止保存。
    bool completion_unknown; //未知写结果的锁存，不允许普通Load清除。
} ConfigDiagnostics_t;

//静态内部RAM由调用方提供；不得放在任务栈或依赖SDRAM初始化。
typedef struct
{
    uint32_t signature; //初始化身份，禁止重复Init清除未知完成锁存。
    ConfigValues_t defaults; //已校验的产品编译默认值。
    ConfigValues_t current; //RAM最新用户期望，不等于服务实际状态。
    ConfigValues_t persisted; //最近一次确认有效的持久值。
    ConfigBackend_t backend; //固定后端，无运行期解锁Setter。
    ConfigGuard_t guard; //固定入口授权与静止证明。
    ConfigDiagnostics_t diagnostics; //首错和当前状态。
    uint32_t dirty_at; //最后一次实际修改的毫秒时刻。
    uint8_t slots[2][CONFIG_SLOT_BYTES]; //完整当前扇区，供解析及擦除前精确核验。
    uint8_t image[CONFIG_BODY_BYTES]; //本次不可变待写入体。
    uint8_t commit[CONFIG_COMMIT_BYTES]; //位于独立物理页的提交记录。
    bool loaded; //启动加载已经取得明确结论。
    bool persisted_valid; //persisted具有完整存储验证依据。
    bool busy; //防止后端回调或固定入口重复进入同一事务。
} ConfigManager_t;

//ctx须为零初始化静态对象；backend为NULL时仍可管理RAM且真实写入保持禁用。
SysResult_t ConfigManager_Init(ConfigManager_t *ctx, const ConfigValues_t *defaults,
    const ConfigBackend_t *backend, const ConfigGuard_t *guard);
//启动仅执行一次只读加载；失败可默认降级，底层错误保留于诊断。
SysResult_t ConfigManager_Load(ConfigManager_t *ctx, uint32_t budget_ms);
//经产品能力校验的完整期望值由Control提交，不代表当前服务已经成功运行。
SysResult_t ConfigManager_Stage(ConfigManager_t *ctx, const ConfigValues_t *values,
    uint32_t expected_revision, uint32_t now_ms);
//显式请求默认值；不自动清空双槽或开始录像。
SysResult_t ConfigManager_StageDefaults(ConfigManager_t *ctx,
    uint32_t expected_revision, uint32_t now_ms);
//放弃未保存期望，未知完成时禁止伪造已知状态。
SysResult_t ConfigManager_DiscardStaged(ConfigManager_t *ctx, uint32_t expected_revision);
//由既有Control低频调用，未满三秒或业务未静止时保持待保存。
SysResult_t ConfigManager_Poll(ConfigManager_t *ctx, uint32_t now_ms, uint32_t budget_ms);
//显式保存当前完整期望，复用原备份、验读和静止门禁。
SysResult_t ConfigManager_Commit(ConfigManager_t *ctx, uint32_t budget_ms);
//取得RAM期望副本，不向调用者暴露可写内部指针。
SysResult_t ConfigManager_GetCurrent(const ConfigManager_t *ctx, ConfigValues_t *values);
//仅在完整提交已证明时返回持久副本。
SysResult_t ConfigManager_GetPersisted(const ConfigManager_t *ctx, ConfigValues_t *values);
//复制配置诊断，不调用HAL、RTOS或任何恢复接口。
SysResult_t ConfigManager_GetDiagnostics(const ConfigManager_t *ctx, ConfigDiagnostics_t *diagnostics);

#endif
