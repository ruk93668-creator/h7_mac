#include "eth_jpeg_copy.h"
#include <stddef.h>
#include <string.h>

//复制单个连续片段，可由调用者在每段读取后插入屏障
static void EthJpeg_CopySpan(uint8_t *dst, const uint8_t *src,
    uint32_t length, void (*barrier)(void))
{
    //普通CPU内存可整段复制，SDRAM源由调用者提供屏障
    if (barrier == NULL)
    {
        memcpy(dst, src, length);
        return;
    }
    //分段读取限制连续总线占用，最后一段可以不足八字节
    while (length != 0U)
    {
        uint32_t amount = length > 8U ? 8U : length;
        memcpy(dst, src, amount);
        barrier();
        dst += amount;
        src += amount;
        length -= amount;
    }
}

//校验源环和目标范围，复制完整JPEG并计算同一长度的CRC
bool eth_jpeg_copy(const EthJpegView_t *view, uint8_t *dst,
    uint32_t capacity, void (*barrier)(void), uint32_t *crc)
{
    static const uint32_t table[16] =
    {
        0x00000000U, 0x1db71064U, 0x3b6e20c8U, 0x26d930acU,
        0x76dc4190U, 0x6b6b51f4U, 0x4db26158U, 0x5005713cU,
        0xedb88320U, 0xf00f9344U, 0xd6d6a3e8U, 0xcb61b38cU,
        0x9b64c2b0U, 0x86d3d2d4U, 0xa00ae278U, 0xbdbdf21cU
    };
    uintptr_t base, start, target;
    uint32_t first, value = UINT32_MAX, index;
    //先校验输出和总长度，失败不发布目标副本或CRC
    if (view == NULL || dst == NULL || crc == NULL || view->fifo == NULL ||
        view->data == NULL || view->length < 4U || view->length > capacity ||
        view->length > UINT16_MAX || view->tail >= view->length)
        return false;
    base = (uintptr_t)view->fifo;
    start = (uintptr_t)view->data;
    target = (uintptr_t)dst;
    //用减法校验地址范围，并禁止目标与整个源环重叠
    if (view->fifo_size > UINTPTR_MAX - base || capacity > UINTPTR_MAX - target ||
        start < base || start - base >= view->fifo_size ||
        (target < base + view->fifo_size && target + capacity > base))
        return false;
    //跨尾第二段只能从FIFO首地址开始，且两段不能互相覆盖
    first = view->length - view->tail;
    if (first > view->fifo_size - (start - base) ||
        (view->tail && (first != view->fifo_size - (start - base) ||
            view->data2 != view->fifo || view->tail > start - base)) ||
        (!view->tail && view->data2 != NULL))
        return false;
    //源租约在两段复制和屏障完成前一直由调用者保持
    EthJpeg_CopySpan(dst, view->data, first, barrier);
    if (view->tail)
        EthJpeg_CopySpan(dst + first, view->data2, view->tail, barrier);
    //只验证已有首尾标记，不生成标记，也不解析完整JPEG结构
    if (dst[0] != 0xffU || dst[1] != 0xd8U ||
        dst[view->length - 2U] != 0xffU || dst[view->length - 1U] != 0xd9U)
        return false;
    //CRC覆盖完整私有副本，初值和最终取反与接收工具一致
    for (index = 0U; index < view->length; ++index)
    {
        value ^= dst[index];
        value = table[value & 15U] ^ (value >> 4U);
        value = table[value & 15U] ^ (value >> 4U);
    }
    *crc = ~value;
    return true;
}
