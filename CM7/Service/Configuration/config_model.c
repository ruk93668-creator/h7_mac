#include "config_model.h"
#include <stddef.h>
#include <string.h>

//固定小端线格式：64字节头、29个业务字和独立提交页。
#define CONFIG_HEADER_BYTES 64U
#define CONFIG_PAYLOAD_WORDS 29U
#define CONFIG_PAYLOAD_BYTES (CONFIG_PAYLOAD_WORDS * 4U)
//反射形式的CRC32/ISO-HDLC多项式。
#define CONFIG_CRC_POLYNOMIAL 0xEDB88320UL
//当前正式Static网络配置为192.168.50.2/24，不开放任意本机地址。
#define CONFIG_STATIC_IPV4 0xC0A83202UL
//固定板级地址模式要求UDP对端位于同一直连子网。
#define CONFIG_STATIC_MASK 0xFFFFFF00UL

//工具偏好的上界沿用现有OLED工具页。
static const uint32_t s_oled_limits[CONFIG_OLED_OPTIONS] = {1U, 5U, 2U, 3U, 1U, 600U, 300U, 1U, 1U};

//读写固定宽度小端字段，不依赖CPU端序或结构对齐。
static uint32_t Config_Read32(const uint8_t *data);
static void Config_Write32(uint8_t *data, uint32_t value);
//逐字节推进CRC并计算包含头部的记录校验。
static uint32_t Config_CrcByte(uint32_t crc, uint8_t value);
static uint32_t Config_RecordCrc(const uint8_t *data);
//显式映射全部业务字段，避免序列化C结构体。
static uint32_t Config_GetWord(const ConfigValues_t *values, uint32_t index);
static void Config_SetWord(ConfigValues_t *values, uint32_t index, uint32_t value);
//确认保留区仍为擦除值。
static bool Config_IsErased(const uint8_t *data, uint32_t bytes);

//读取一个小端32位字段。
static uint32_t Config_Read32(const uint8_t *data)
{
    return (uint32_t)data[0] | ((uint32_t)data[1] << 8) |
        ((uint32_t)data[2] << 16) | ((uint32_t)data[3] << 24);
}

//写入一个小端32位字段。
static void Config_Write32(uint8_t *data, uint32_t value)
{
    data[0] = (uint8_t)value;
    data[1] = (uint8_t)(value >> 8);
    data[2] = (uint8_t)(value >> 16);
    data[3] = (uint8_t)(value >> 24);
}

//推进一个字节，初值和最终异或由外层负责。
static uint32_t Config_CrcByte(uint32_t crc, uint8_t value)
{
    uint32_t bit;

    crc ^= value;
    for (bit = 0U; bit < 8U; ++bit)
        crc = (crc >> 1) ^ ((crc & 1U) != 0U ? CONFIG_CRC_POLYNOMIAL : 0U);
    return crc;
}

//计算标准CRC，调用者另行验证非空数据指针。
uint32_t Config_Crc32(const void *data, uint32_t bytes)
{
    const uint8_t *source = (const uint8_t *)data;
    uint32_t crc = UINT32_MAX;
    uint32_t i;

    if (data == NULL && bytes != 0U)
        return 0U;
    for (i = 0U; i < bytes; ++i)
        crc = Config_CrcByte(crc, source[i]);
    return crc ^ UINT32_MAX;
}

//记录CRC覆盖序号、长度和全部业务，CRC自身四字节按零计算。
static uint32_t Config_RecordCrc(const uint8_t *data)
{
    uint32_t crc = UINT32_MAX;
    uint32_t i;

    for (i = 0U; i < CONFIG_BODY_BYTES; ++i)
        crc = Config_CrcByte(crc, i >= 28U && i < 32U ? 0U : data[i]);
    return crc ^ UINT32_MAX;
}

//按固定字段表取得业务字，未知索引只在内部返回零。
static uint32_t Config_GetWord(const ConfigValues_t *values, uint32_t index)
{
    if (index < CONFIG_OLED_OPTIONS)
        return values->oled[index];
    switch (index)
    {
        case 9U: return values->last_menu;
        case 10U: return values->last_page;
        case 11U: return values->camera_enabled;
        case 12U: return values->camera_width;
        case 13U: return values->camera_height;
        case 14U: return values->camera_format;
        case 15U: return values->camera_fps;
        case 16U: return values->usb_enabled;
        case 17U: return values->storage_enabled;
        case 18U: return values->storage_partition;
        case 19U: return values->record_fps;
        case 20U: return values->segment_bytes;
        case 21U: return values->segment_ms;
        case 22U: return values->network_enabled;
        case 23U: return values->address_mode;
        case 24U: return values->network_mode;
        case 25U: return values->peer_ipv4;
        case 26U: return values->peer_port;
        case 27U: return values->network_profile;
        case 28U: return values->model_version;
        default: return 0U;
    }
}

//按固定字段表装配本地值，不向业务暴露Flash指针。
static void Config_SetWord(ConfigValues_t *values, uint32_t index, uint32_t value)
{
    //存储格式的起始字按原索引写入 OLED 选项。
    if (index < CONFIG_OLED_OPTIONS)
    {
        values->oled[index] = value;
        return;
    }
    //其余字按持久化协议的固定位置映射到命名字段，未知索引保持原值。
    switch (index)
    {
        case 9U:
            values->last_menu = value;
            break;
        case 10U:
            values->last_page = value;
            break;
        //相机字段顺次保存启用、尺寸、格式和帧率。
        case 11U:
            values->camera_enabled = value;
            break;
        case 12U:
            values->camera_width = value;
            break;
        case 13U:
            values->camera_height = value;
            break;
        case 14U:
            values->camera_format = value;
            break;
        case 15U:
            values->camera_fps = value;
            break;
        case 16U:
            values->usb_enabled = value;
            break;
        //存储字段描述启用、分区及录像分段策略。
        case 17U:
            values->storage_enabled = value;
            break;
        case 18U:
            values->storage_partition = value;
            break;
        case 19U:
            values->record_fps = value;
            break;
        case 20U:
            values->segment_bytes = value;
            break;
        case 21U:
            values->segment_ms = value;
            break;
        //网络字段覆盖启用、地址模式、对端和服务配置。
        case 22U:
            values->network_enabled = value;
            break;
        case 23U:
            values->address_mode = value;
            break;
        case 24U:
            values->network_mode = value;
            break;
        case 25U:
            values->peer_ipv4 = value;
            break;
        case 26U:
            values->peer_port = value;
            break;
        case 27U:
            values->network_profile = value;
            break;
        case 28U:
            values->model_version = value;
            break;
        default:
            break;
    }
}

//检查完整区间，不能只凭首字节FF认定空白。
static bool Config_IsErased(const uint8_t *data, uint32_t bytes)
{
    uint32_t i;

    for (i = 0U; i < bytes; ++i)
        if (data[i] != 0xFFU)
            return false;
    return true;
}

//构造保守默认，录像始终由用户显式请求。
void Config_ModelDefaults(ConfigValues_t *values, bool jpeg)
{
    if (values == NULL)
        return;
    memset(values, 0, sizeof(*values));
    values->oled[1] = 1U;
    values->oled[5] = 120U;
    values->camera_width = jpeg ? 320U : 160U;
    values->camera_height = jpeg ? 240U : 120U;
    values->camera_format = jpeg ? 3U : 2U;
    values->camera_fps = jpeg ? 25U : 10U;
    values->storage_partition = 3U;
    values->record_fps = 25U;
    values->segment_bytes = 256UL * 1024UL * 1024UL;
    values->network_mode = 1U;
    values->model_version = CONFIG_SCHEMA_VERSION;
}

//只接受现有产品参数，不把底层可能支持的格式当产品能力。
SysResult_t Config_ModelValidate(const ConfigValues_t *values)
{
    uint32_t i;
    uint32_t first_octet;
    uint32_t maximum_ms;
    bool jpeg;
    bool raw;

    if (values == NULL)
        return SYS_ERR_INVALID_ARG;
    //检查 OLED 每项的范围及选项步长，并核对页面编号和模型版本。
    for (i = 0U; i < CONFIG_OLED_OPTIONS; ++i)
        if (values->oled[i] > s_oled_limits[i])
            return SYS_ERR_INVALID_ARG;
    if (values->oled[5] % 20U != 0U || values->oled[6] % 25U != 0U ||
        values->last_menu > 15U || values->last_page > 15U || values->model_version != CONFIG_SCHEMA_VERSION)
        return SYS_ERR_INVALID_ARG;
    if (values->camera_enabled > 1U || values->usb_enabled > 1U ||
        values->storage_enabled > 1U || values->network_enabled > 1U)
        return SYS_ERR_INVALID_ARG;
    //尺寸、格式和帧率必须成组匹配某一已支持的相机模式。
    jpeg = values->camera_width == 320U && values->camera_height == 240U &&
        values->camera_format == 3U && values->camera_fps == 25U;
    raw = values->camera_width == 160U && values->camera_height == 120U &&
        values->camera_format == 2U && values->camera_fps == 10U;
    if (!jpeg && !raw)
        return SYS_ERR_NOT_SUPPORTED;
    if (values->storage_partition > 4U || values->record_fps == 0U || values->record_fps > 25U ||
        values->segment_bytes < 1024UL * 1024UL || values->segment_bytes > 256UL * 1024UL * 1024UL)
        return SYS_ERR_INVALID_ARG;
    //按录像帧率限制单段最长时间，避免超过每段可记录的帧数。
    maximum_ms = 65535U * (1000U / values->record_fps);
    if (maximum_ms > 86400000U)
        maximum_ms = 86400000U;
    if (values->segment_ms != 0U && (values->segment_ms < 1000U || values->segment_ms > maximum_ms))
        return SYS_ERR_INVALID_ARG;
    if (values->address_mode > 1U || (values->network_mode != 1U && values->network_mode != 2U))
        return SYS_ERR_INVALID_ARG;
    //不使用对端的网络模式要求三个对端字段清零，其他模式继续检查目标地址。
    if (values->network_mode == 1U)
        return values->peer_ipv4 == 0U && values->peer_port == 0U && values->network_profile == 0U ?
            SYS_OK : SYS_ERR_INVALID_ARG;
    first_octet = values->peer_ipv4 >> 24;
    if (first_octet == 0U || first_octet == 127U || first_octet >= 224U ||
        values->peer_port == 0U || values->peer_port > 65535U || values->network_profile != 1U)
        return SYS_ERR_INVALID_ARG;
    //静态地址模式还要求对端在本网段，并排除本机、网络和广播地址。
    if (values->address_mode == 0U &&
        ((values->peer_ipv4 & CONFIG_STATIC_MASK) != (CONFIG_STATIC_IPV4 & CONFIG_STATIC_MASK) ||
         values->peer_ipv4 == CONFIG_STATIC_IPV4 || (values->peer_ipv4 & 0xFFU) == 0U ||
         (values->peer_ipv4 & 0xFFU) == 255U))
        return SYS_ERR_INVALID_ARG;
    return SYS_OK;
}

//逐字段比较，避免把内存填充误当配置变化。
bool Config_ModelEqual(const ConfigValues_t *left, const ConfigValues_t *right)
{
    uint32_t i;

    if (left == NULL || right == NULL)
        return false;
    for (i = 0U; i < CONFIG_PAYLOAD_WORDS; ++i)
        if (Config_GetWord(left, i) != Config_GetWord(right, i))
            return false;
    return true;
}

//输出固定副本，提交记录不会与正文共用物理页。
SysResult_t Config_EncodeSlot(const ConfigValues_t *values, uint32_t sequence,
    bool committed, uint8_t image[CONFIG_SLOT_BYTES])
{
    uint32_t i;
    uint32_t crc;
    SysResult_t result = Config_ModelValidate(values);

    if (image == NULL)
        return SYS_ERR_INVALID_ARG;
    if (result != SYS_OK)
        return result;
    memset(image, 0xFF, CONFIG_SLOT_BYTES);
    memcpy(image, "S3CF", 4U);
    image[4] = CONFIG_SCHEMA_VERSION;
    image[5] = 0U;
    image[6] = CONFIG_HEADER_BYTES;
    image[7] = 0U;
    Config_Write32(image + 8U, sequence);
    Config_Write32(image + 12U, CONFIG_PAYLOAD_BYTES);
    Config_Write32(image + 16U, 1U);
    Config_Write32(image + 20U, 0U);
    Config_Write32(image + 24U, 0U);
    Config_Write32(image + 28U, 0U);
    for (i = 0U; i < CONFIG_PAYLOAD_WORDS; ++i)
        Config_Write32(image + CONFIG_HEADER_BYTES + 4U * i, Config_GetWord(values, i));
    crc = Config_RecordCrc(image);
    Config_Write32(image + 28U, crc);
    if (committed)
    {
        memcpy(image + CONFIG_COMMIT_OFFSET, "CMIT", 4U);
        Config_Write32(image + CONFIG_COMMIT_OFFSET + 4U, sequence);
        Config_Write32(image + CONFIG_COMMIT_OFFSET + 8U, crc);
        Config_Write32(image + CONFIG_COMMIT_OFFSET + 12U, ~crc);
    }
    return SYS_OK;
}

//严格解释已知格式，未知版本不降格成可自动擦除的坏副本。
SysResult_t Config_DecodeSlot(const uint8_t image[CONFIG_SLOT_BYTES], ConfigSlotInfo_t *info)
{
    uint32_t i;
    uint32_t sequence;
    uint32_t crc;
    SysResult_t result;

    if (image == NULL || info == NULL)
        return SYS_ERR_INVALID_ARG;
    memset(info, 0, sizeof(*info));
    if (Config_IsErased(image, CONFIG_SLOT_BYTES))
        return SYS_OK;
    info->state = CONFIG_SLOT_CORRUPT;
    if (memcmp(image, "S3CF", 4U) != 0)
        return SYS_ERR_PROTOCOL;
    //正文先于提交写入，版本尚未写完时不能冒充已提交的新版本。
    sequence = Config_Read32(image + 8U);
    crc = Config_Read32(image + 28U);
    if (memcmp(image + CONFIG_COMMIT_OFFSET, "CMIT", 4U) != 0 ||
        Config_Read32(image + CONFIG_COMMIT_OFFSET + 4U) != sequence ||
        Config_Read32(image + CONFIG_COMMIT_OFFSET + 8U) != crc ||
        Config_Read32(image + CONFIG_COMMIT_OFFSET + 12U) != ~crc)
    {
        info->state = CONFIG_SLOT_UNCOMMITTED;
        return SYS_ERR_PROTOCOL;
    }
    if (image[4] != CONFIG_SCHEMA_VERSION || image[5] != 0U)
    {
        info->state = CONFIG_SLOT_UNSUPPORTED;
        return SYS_ERR_NOT_SUPPORTED;
    }
    if (image[6] != CONFIG_HEADER_BYTES || image[7] != 0U ||
        Config_Read32(image + 12U) != CONFIG_PAYLOAD_BYTES || Config_Read32(image + 16U) != 1U ||
        Config_Read32(image + 20U) != 0U || Config_Read32(image + 24U) != 0U ||
        !Config_IsErased(image + 32U, 32U) ||
        !Config_IsErased(image + CONFIG_BODY_BYTES, CONFIG_COMMIT_OFFSET - CONFIG_BODY_BYTES) ||
        !Config_IsErased(image + CONFIG_COMMIT_OFFSET + CONFIG_COMMIT_BYTES,
            CONFIG_SLOT_BYTES - CONFIG_COMMIT_OFFSET - CONFIG_COMMIT_BYTES))
        return SYS_ERR_PROTOCOL;
    if (crc != Config_RecordCrc(image))
        return SYS_ERR_PROTOCOL;
    for (i = 0U; i < CONFIG_PAYLOAD_WORDS; ++i)
        Config_SetWord(&info->values, i, Config_Read32(image + CONFIG_HEADER_BYTES + 4U * i));
    result = Config_ModelValidate(&info->values);
    if (result != SYS_OK)
        return result;
    info->state = CONFIG_SLOT_VALID;
    info->sequence = sequence;
    return SYS_OK;
}

//有效性先于代次比较，半圈与同代冲突均禁止猜测。
ConfigSelection_t Config_SelectSlots(const ConfigSlotInfo_t slots[2])
{
    uint32_t difference;

    if (slots == NULL)
        return CONFIG_SELECT_BLOCKED;
    if (slots[0].state == CONFIG_SLOT_UNSUPPORTED || slots[1].state == CONFIG_SLOT_UNSUPPORTED ||
        slots[0].state == CONFIG_SLOT_IO_ERROR || slots[1].state == CONFIG_SLOT_IO_ERROR)
        return CONFIG_SELECT_BLOCKED;
    if (slots[0].state != CONFIG_SLOT_VALID)
        return slots[1].state == CONFIG_SLOT_VALID ? CONFIG_SELECT_B : CONFIG_SELECT_DEFAULT;
    if (slots[1].state != CONFIG_SLOT_VALID)
        return CONFIG_SELECT_A;
    difference = slots[0].sequence - slots[1].sequence;
    if (difference == 0U)
        return Config_ModelEqual(&slots[0].values, &slots[1].values) ? CONFIG_SELECT_A : CONFIG_SELECT_CONFLICT;
    if (difference == 0x80000000UL)
        return CONFIG_SELECT_AMBIGUOUS;
    return difference < 0x80000000UL ? CONFIG_SELECT_A : CONFIG_SELECT_B;
}

//先在局部副本验证，非法偏好不会污染RAM期望。
SysResult_t Config_SetPreference(ConfigValues_t *values, ConfigPreference_t field, uint32_t value)
{
    ConfigValues_t candidate;
    SysResult_t result;

    if (values == NULL || field < CONFIG_PREF_LAYOUT || field > CONFIG_PREF_LAST_PAGE)
        return SYS_ERR_INVALID_ARG;
    candidate = *values;
    if (field <= CONFIG_PREF_FPS_OVERLAY)
        candidate.oled[(uint32_t)field - 1U] = value;
    else if (field == CONFIG_PREF_LAST_MENU)
        candidate.last_menu = value;
    else
        candidate.last_page = value;
    result = Config_ModelValidate(&candidate);
    if (result == SYS_OK)
        *values = candidate;
    return result;
}
