#ifndef H7MAC_CONFIG_MODEL_H
#define H7MAC_CONFIG_MODEL_H

#include "sys_result.h"
#include <stdbool.h>
#include <stdint.h>

//业务线格式固定版本，不依赖C结构体布局。
#define CONFIG_SCHEMA_VERSION 1U
//单副本占用独立4KiB擦除单元。
#define CONFIG_SLOT_BYTES 4096U
//正文180字节，包含64字节头和116字节业务数据。
#define CONFIG_BODY_BYTES 180U
//提交记录从第二个256字节物理页开始。
#define CONFIG_COMMIT_OFFSET 256U
//提交记录包含魔数、代次、正文CRC及其补码。
#define CONFIG_COMMIT_BYTES 16U
//现有OLED工具页的九个已确认偏好。
#define CONFIG_OLED_OPTIONS 9U

//稳定偏好号与现有工具页含义一致，不持久化界面内部结构。
typedef enum
{
    CONFIG_PREF_LAYOUT = 1,
    CONFIG_PREF_CURSOR,
    CONFIG_PREF_CURVE,
    CONFIG_PREF_FONT,
    CONFIG_PREF_WINDOW,
    CONFIG_PREF_DURATION,
    CONFIG_PREF_SPEED,
    CONFIG_PREF_LIGHT,
    CONFIG_PREF_FPS_OVERLAY,
    CONFIG_PREF_LAST_MENU,
    CONFIG_PREF_LAST_PAGE
} ConfigPreference_t;

//仅保存用户期望和参数，不保存FPS、连接、租约或临时错误。
typedef struct
{
    uint32_t oled[CONFIG_OLED_OPTIONS]; //布局、光标、动画、字体、窗口、时长、滚速、明暗、FPS叠加。
    uint32_t last_menu; //原固定菜单编号，范围0至15。
    uint32_t last_page; //原固定页面编号，范围0至15。
    uint32_t camera_enabled; //用户期望采集，不代表当前已采集。
    uint32_t camera_width; //产品模式宽度，单位像素。
    uint32_t camera_height; //产品模式高度，单位像素。
    uint32_t camera_format; //现有像素格式编号，Raw为2、JPEG为3。
    uint32_t camera_fps; //固定产品目标帧率，不是传感器实测值。
    uint32_t usb_enabled; //用户期望USB服务开启。
    uint32_t storage_enabled; //用户期望挂载，不包含自动开始录像。
    uint32_t storage_partition; //0自动选择，1至4指定MBR分区。
    uint32_t record_fps; //录像抽样目标，范围1至25。
    uint32_t segment_bytes; //单段容量上限，单位字节。
    uint32_t segment_ms; //单段时长上限，0表示不以时长停止。
    uint32_t network_enabled; //用户期望网络运行，不代表Link或IP就绪。
    uint32_t address_mode; //0固定板级地址，1为DHCP。
    uint32_t network_mode; //1为HTTP，2为UDP视频。
    uint32_t peer_ipv4; //UDP目标主机序IPv4整数，HTTP为零。
    uint32_t peer_port; //UDP目标端口，HTTP为零。
    uint32_t network_profile; //UDP视频为1，HTTP为零。
    uint32_t model_version; //System配置模型版本，不虚构未实现的设置。
} ConfigValues_t;

//副本解析状态与I/O状态分开，不能把读失败当作空白。
typedef enum
{
    CONFIG_SLOT_EMPTY = 0,
    CONFIG_SLOT_VALID,
    CONFIG_SLOT_CORRUPT,
    CONFIG_SLOT_UNCOMMITTED,
    CONFIG_SLOT_UNSUPPORTED,
    CONFIG_SLOT_IO_ERROR
} ConfigSlotState_t;

//解析成功后才公开已验证的代次和业务值。
typedef struct
{
    ConfigSlotState_t state; //完整副本的验证结论。
    uint32_t sequence; //已验证的持久代次。
    ConfigValues_t values; //仅VALID时有业务意义。
} ConfigSlotInfo_t;

//选择结论区分正常空白、损坏、版本冲突和代次歧义。
typedef enum
{
    CONFIG_SELECT_DEFAULT = 0,
    CONFIG_SELECT_A,
    CONFIG_SELECT_B,
    CONFIG_SELECT_BLOCKED,
    CONFIG_SELECT_CONFLICT,
    CONFIG_SELECT_AMBIGUOUS
} ConfigSelection_t;

//按当前固定Raw或JPEG产品模式建立默认值，默认不开启录像。
void Config_ModelDefaults(ConfigValues_t *values, bool jpeg);
//校验业务值和现有产品范围，不操作设备。
SysResult_t Config_ModelValidate(const ConfigValues_t *values);
//比较全部业务字段，不比较结构填充或运行状态。
bool Config_ModelEqual(const ConfigValues_t *left, const ConfigValues_t *right);
//CRC32/ISO-HDLC；空数据允许NULL，非空NULL返回零且不能作为输入校验。
uint32_t Config_Crc32(const void *data, uint32_t bytes);
//生成完整已提交或未提交的确定性4KiB副本。
SysResult_t Config_EncodeSlot(const ConfigValues_t *values, uint32_t sequence,
    bool committed, uint8_t image[CONFIG_SLOT_BYTES]);
//完整校验头、业务、CRC、提交页和其余FF字节。
SysResult_t Config_DecodeSlot(const uint8_t image[CONFIG_SLOT_BYTES], ConfigSlotInfo_t *info);
//只依据完整解析结果选择副本，支持序号回绕与半圈歧义。
ConfigSelection_t Config_SelectSlots(const ConfigSlotInfo_t slots[2]);
//修改一个正式OLED偏好，失败时不改变原业务值。
SysResult_t Config_SetPreference(ConfigValues_t *values, ConfigPreference_t field, uint32_t value);

#endif
