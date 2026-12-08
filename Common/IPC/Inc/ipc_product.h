#ifndef H7MAC_IPC_PRODUCT_H
#define H7MAC_IPC_PRODUCT_H

#include "sys_result.h"
#include <stdint.h>

//产品控制区使用独立版本，原IPC V3状态布局及版本不变。
#define IPC_PRODUCT_VERSION 3U

//每条命令按固定32位字传递参数，未使用字必须清零。
#define IPC_PRODUCT_ARGUMENT_WORDS 5U

//系统状态最多发布八个已有静态任务的统计。
#define IPC_PRODUCT_TASK_CAPACITY 8U

//显示工具设置依原有顺序占偏好号1到9，最后两个字段记录页面位置。
#define IPC_PRODUCT_OLED_PREFERENCE_COUNT 9U
#define IPC_PRODUCT_PREF_LAST_MENU 10U
#define IPC_PRODUCT_PREF_LAST_PAGE 11U

//请求涉及的业务目标，零保留给无效对象。
typedef enum
{
    IPC_PRODUCT_CAMERA = 1,
    IPC_PRODUCT_USB,
    IPC_PRODUCT_STORAGE,
    IPC_PRODUCT_NETWORK,
    IPC_PRODUCT_SYSTEM,
    IPC_PRODUCT_CONFIG
} IpcProductTarget_t;

//启停传递预期结果，配置按目标提交完整参数。
typedef enum
{
    IPC_PRODUCT_QUERY = 1,
    IPC_PRODUCT_SET_ENABLED,
    IPC_PRODUCT_SET_PROFILE,
    IPC_PRODUCT_RECOVER,
    IPC_PRODUCT_SET_PREFERENCE,
    IPC_PRODUCT_RESTORE_DEFAULTS,
    IPC_PRODUCT_SET_RECORDING,
    IPC_PRODUCT_BROWSE_FILE, //只读查询根目录中的第几个文件。
    IPC_PRODUCT_SAVE_CONFIG //显式保存当前配置与本次确认的OLED参数。
} IpcProductOperation_t;

//仅以真实终结确认命令完成，无对应结果时显示处理中。
typedef enum
{
    IPC_PRODUCT_RESPONSE_PENDING = 1,
    IPC_PRODUCT_RESPONSE_COMPLETE
} IpcProductResponsePhase_t;

//各服务的通用事实位，valid_flags标识哪些位有真实依据。
typedef enum
{
    IPC_PRODUCT_READY = 1U << 0,
    IPC_PRODUCT_ENABLED = 1U << 1,
    IPC_PRODUCT_CONNECTED = 1U << 2,
    IPC_PRODUCT_SESSION_READY = 1U << 3,
    IPC_PRODUCT_STREAMING = 1U << 4,
    IPC_PRODUCT_RECOVERING = 1U << 5,
    IPC_PRODUCT_FAULT = 1U << 6
} IpcProductServiceFlag_t;

//独立代次与序号共同标识请求，输运结构不使用枚举字段宽度。
typedef struct
{
    uint32_t server_generation; //CM7本次可用代次。
    uint32_t client_session; //CM4本次连接的会话号。
    uint32_t request_id; //当前会话中单调递增的非零请求号。
    uint32_t target; //取值为IpcProductTarget_t。
    uint32_t operation; //取值为IpcProductOperation_t。
    uint32_t argument_words; //有效参数个数，其余字置零。
    uint32_t arguments[IPC_PRODUCT_ARGUMENT_WORDS]; //按动作和目标解释的参数。
} IpcProductCommand_t;

//执行结果关联原请求和最新状态修订，入队与最终成功分别发布。
typedef struct
{
    uint32_t server_generation; //回显请求代次。
    uint32_t client_session; //回显请求会话。
    uint32_t request_id; //回显请求序号。
    uint32_t target; //回显业务目标。
    uint32_t operation; //回显业务动作。
    uint32_t phase; //取值为IpcProductResponsePhase_t。
    SysResult_t result; //终结时为实际结果，处理中为SYS_ERR_BUSY。
    uint32_t status_revision; //终结关联的状态修订号。
} IpcProductResponse_t;

//一份业务状态由所属服务提供，未知的位和数值不得推测。
typedef struct
{
    uint32_t valid_flags; //生产者已实际核验的事实位。
    uint32_t flags; //仅valid_flags中的位有意义。
    SysResult_t result; //最近一次明确结果。
    SysResult_t first_fault; //所属服务保留的首个业务故障。
} IpcProductServiceStatus_t;

//相机配置来自已确认运行或已登记的产品模式，帧率来自实际采样。
typedef struct
{
    IpcProductServiceStatus_t service; //READY表示Sensor准备，STREAMING表示采集活动。
    uint32_t profile_valid; //分辨率、格式及目标帧率有效。
    uint32_t width; //图像宽度，单位为像素。
    uint32_t height; //图像高度，单位为像素。
    uint32_t format; //生产Camera配置的像素格式。
    uint32_t target_fps; //已认可的目标帧率。
    uint32_t fps_valid; //实际帧率有当前采样依据。
    uint32_t fps_milli; //实测帧率乘以1000。
} IpcProductCameraStatus_t;

//USB枚举、业务启动及UVC视频传输各自独立。
typedef struct
{
    IpcProductServiceStatus_t service; //CONNECTED为设备连接，SESSION_READY为已枚举。
    uint32_t frames_valid; //完成传输计数有当前实例依据。
    uint32_t completed_frames; //当前UVC实例实际完成的帧数。
} IpcProductUsbStatus_t;

//容量和文件编号取自Storage所有者完成的查询。
typedef struct
{
    IpcProductServiceStatus_t service; //CONNECTED为卡存在，SESSION_READY为卷挂载。
    uint32_t capacity_valid; //可用空间有成功查询依据。
    uint32_t available_kib; //可用空间，单位为KiB。
    uint32_t file_valid; //存在可关联的当前录像文件。
    uint32_t file_number; //当前录像文件编号。
    uint32_t written_frames; //当前录像实际写入的帧数。
    uint32_t browse_index; //本次查询的普通文件序号，从零开始。
    uint32_t browse_size; //当前目录项大小，单位为字节。
    uint32_t browse_more; //当前目录项之后还有文件。
    char browse_name[16]; //当前卷的短文件名，目录为空时首字节为零。
} IpcProductStorageStatus_t;

//网络链路、IPv4就绪及视频流各自独立。
typedef struct
{
    IpcProductServiceStatus_t service; //CONNECTED为PHY Link，SESSION_READY为地址与端点就绪。
    uint32_t ipv4_valid; //当前IPv4有实际网络查询依据。
    uint32_t ipv4; //按字节顺序打包的实际IPv4地址。
    uint32_t rate_valid; //速率来自两个有效采样点。
    uint32_t fps_milli; //实际提交的UDP帧率乘以1000。
    uint32_t bytes_per_second; //实际已提交UDP数据字节数每秒。
    uint32_t error_count; //当前实例观测的发送错误累计值。
} IpcProductNetworkStatus_t;

//栈水位取自已有任务的历史最小余量。
typedef struct
{
    uint32_t target; //既有任务身份编号。
    uint32_t stack_bytes; //已知静态栈总字节数。
    uint32_t minimum_free_bytes; //调度启动以来最小剩余栈字节数。
} IpcProductTaskStatus_t;

//系统信息只发布已采样的统计，与屏幕刷新周期无关。
typedef struct
{
    uint32_t uptime_ms; //CM7启动以来的本地毫秒数。
    uint32_t ipc_peer_state; //现有IPC运行期观察到的连接状态。
    SysResult_t ipc_result; //现有IPC最近一次读取结果。
    uint32_t task_count; //快照中有效的任务条目数。
    IpcProductTaskStatus_t tasks[IPC_PRODUCT_TASK_CAPACITY]; //由Control任务采集的栈水位。
} IpcProductSystemStatus_t;

//配置持久状态独立于各服务实际运行状态。
typedef struct
{
    SysResult_t last_result; //最近一次加载或保存错误。
    uint32_t schema_version; //已解释的业务配置版本。
    uint32_t saved_sequence; //最后确认有效的存储代次。
    uint32_t pending_save; //存在待合并保存的改动。
    uint32_t using_defaults; //当前运行配置使用默认值。
    uint32_t boot_oled_valid; //本次启动从有效配置槽取得显示设置。
    uint32_t boot_oled[IPC_PRODUCT_OLED_PREFERENCE_COUNT]; //启动冻结值，仅由CM4初始化时取用。
} IpcProductConfigStatus_t;

//CM7发布的完整产品状态；CM4使用本地接收时间判断新鲜度。
typedef struct
{
    uint32_t revision; //新的可靠状态提交时递增。
    uint32_t changed_targets; //本次变化目标的位图，位号为目标值减一。
    IpcProductCameraStatus_t camera; //摄像头和采集状态。
    IpcProductUsbStatus_t usb; //USB连接与视频状态。
    IpcProductStorageStatus_t storage; //SD卷与录像状态。
    IpcProductNetworkStatus_t network; //网络和UDP视频状态。
    IpcProductSystemStatus_t system; //既有任务与IPC统计。
    IpcProductConfigStatus_t config; //用户配置存储状态。
} IpcProductSnapshot_t;

//ARMCC5编译期核对传输布局，两核不能对同一共享字节采用不同结构宽度。
typedef char IpcProductCommandSizeCheck[(sizeof(IpcProductCommand_t) == 44U) ? 1 : -1];
typedef char IpcProductResponseSizeCheck[(sizeof(IpcProductResponse_t) == 32U) ? 1 : -1];
typedef char IpcProductSnapshotSizeCheck[(sizeof(IpcProductSnapshot_t) == 352U) ? 1 : -1];

//校验报文身份、动作、参数长度和独立字段，业务能力由所属服务复核。
SysResult_t IPC_Product_ValidateCommand(const IpcProductCommand_t *command);

#endif
