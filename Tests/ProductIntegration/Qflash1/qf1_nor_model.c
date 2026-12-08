#include "qf1_nor_model.h"
#include <string.h>
#include <stddef.h>

static bool TestNor_Range(uint32_t address, uint32_t bytes);
static SysResult_t TestNor_Read(void *context, uint32_t address, void *data,
    uint32_t bytes, uint32_t budget, QflashNorIo_t *io);
static SysResult_t TestNor_Program(void *context, uint32_t address, const void *data,
    uint32_t bytes, uint32_t budget, QflashNorIo_t *io);
static SysResult_t TestNor_Erase(void *context, uint32_t address, const void *backup,
    uint32_t bytes, uint32_t budget, QflashNorIo_t *io);
static uint32_t TestNor_Tick(void *context);
static bool TestNor_Begin(TestNor_t *nor, TestNorKind_t kind, uint32_t address,
    uint32_t bytes, uint32_t budget, QflashNorIo_t *io);
static SysResult_t TestNor_End(TestNor_t *nor, QflashNorIo_t *io, SysResult_t result);

void TestNor_Reset(TestNor_t *nor)
{
    memset(nor, 0, sizeof(*nor));
    memset(nor->bytes, 0xFF, sizeof(nor->bytes));
    nor->step_ms = 1U;
    nor->last_budget = UINT32_MAX;
}

void TestNor_ResetObservation(TestNor_t *nor)
{
    nor->events_count = 0U;
    nor->read_calls = 0U;
    nor->program_calls = 0U;
    nor->erase_calls = 0U;
    nor->target_programs = 0U;
    nor->target_erases = 0U;
    nor->journal_programs = 0U;
    nor->forbidden_mutations = 0U;
    nor->post_fault_writes = 0U;
    nor->reused_pages = 0U;
    nor->wrong_preimages = 0U;
    nor->last_budget = UINT32_MAX;
    nor->increased_budget = 0U;
    nor->fail_ordinal = 0U;
    nor->fault = TEST_FAULT_NONE;
    nor->fault_completed = 0U;
}

//模拟掉电只丢失控制器/进程状态，原Flash和页使用事实完整保留。
void TestNor_PowerCycle(TestNor_t *nor)
{
    TestNor_ResetObservation(nor);
    nor->fault_latched = false;
}

static bool TestNor_Range(uint32_t address, uint32_t bytes)
{
    return bytes != 0U && address < TEST_NOR_CAPACITY && bytes <= TEST_NOR_CAPACITY - address;
}

bool TestNor_IsTarget(uint32_t address, uint32_t bytes)
{
    if (!TestNor_Range(address, bytes))
        return false;
    return (address >= QFLASH_CONFIG_A && address - QFLASH_CONFIG_A < QFLASH_NOR_SECTOR_BYTES &&
        bytes <= QFLASH_NOR_SECTOR_BYTES - (address - QFLASH_CONFIG_A)) ||
        (address >= QFLASH_CONFIG_B && address - QFLASH_CONFIG_B < QFLASH_NOR_SECTOR_BYTES &&
        bytes <= QFLASH_NOR_SECTOR_BYTES - (address - QFLASH_CONFIG_B));
}

bool TestNor_IsPool(uint32_t address, uint32_t bytes)
{
    return TestNor_Range(address, bytes) && address >= TEST_POOL_START &&
        address - TEST_POOL_START < TEST_POOL_BYTES && bytes <= TEST_POOL_BYTES - (address - TEST_POOL_START);
}

static uint32_t TestNor_Tick(void *context)
{
    return ((TestNor_t *)context)->now;
}

static bool TestNor_Begin(TestNor_t *nor, TestNorKind_t kind, uint32_t address,
    uint32_t bytes, uint32_t budget, QflashNorIo_t *io)
{
    TestNorEvent_t *event;

    memset(io, 0, sizeof(*io));
    if (nor->events_count >= TEST_NOR_EVENTS)
    {
        io->primary_result = SYS_ERR_NO_RESOURCE;
        return false;
    }
    event = &nor->events[nor->events_count++];
    *event = (TestNorEvent_t){0};
    event->kind = kind;
    event->address = address;
    event->size = bytes;
    event->budget = budget;
    event->tick = nor->now;
    if (budget > nor->last_budget)
        ++nor->increased_budget;
    nor->last_budget = budget;
    if (kind == TEST_NOR_READ)
        ++nor->read_calls;
    else if (kind == TEST_NOR_PROGRAM)
        ++nor->program_calls;
    else
        ++nor->erase_calls;
    if (kind != TEST_NOR_READ && nor->fault_latched)
    {
        ++nor->post_fault_writes;
        io->primary_result = SYS_ERR_INVALID_STATE;
        return false;
    }
    if (budget == 0U || nor->step_ms >= budget)
    {
        nor->now += nor->step_ms;
        io->primary_result = SYS_ERR_TIMEOUT;
        return false;
    }
    nor->now += nor->step_ms;
    if (nor->events_count == nor->fail_ordinal && nor->fault == TEST_FAULT_ERROR_BEFORE)
    {
        nor->fault_latched = true;
        io->primary_result = SYS_ERR_IO;
        return false;
    }
    return true;
}

static SysResult_t TestNor_End(TestNor_t *nor, QflashNorIo_t *io, SysResult_t result)
{
    TestNorEvent_t *event = &nor->events[nor->events_count - 1U];
    bool selected = nor->events_count == nor->fail_ordinal;

    if (selected && nor->fault == TEST_FAULT_UNKNOWN_AFTER)
    {
        io->completion_unknown = true;
        io->primary_result = result = SYS_ERR_IO;
        nor->fault_latched = true;
    }
    else if (selected && nor->fault == TEST_FAULT_ERROR_AFTER)
    {
        io->primary_result = result = SYS_ERR_IO;
        nor->fault_latched = true;
    }
    else if (selected && nor->fault == TEST_FAULT_CLEANUP)
    {
        io->cleanup_result = SYS_ERR_TIMEOUT;
        nor->fault_latched = true;
    }
    else if (result != SYS_OK)
        io->primary_result = result;
    event->completed = io->completed;
    event->result = result;
    event->unknown = io->completion_unknown;
    return result;
}

static SysResult_t TestNor_Read(void *context, uint32_t address, void *data,
    uint32_t bytes, uint32_t budget, QflashNorIo_t *io)
{
    TestNor_t *nor = context;
    uint32_t amount = bytes;

    if (!TestNor_Begin(nor, TEST_NOR_READ, address, bytes, budget, io))
        return TestNor_End(nor, io, io->primary_result);
    if (data == NULL || !TestNor_Range(address, bytes))
        return TestNor_End(nor, io, SYS_ERR_INVALID_ARG);
    if (nor->events_count == nor->fail_ordinal && nor->fault == TEST_FAULT_SHORT_OK)
        amount = nor->fault_completed < bytes ? nor->fault_completed : bytes - 1U;
    memcpy(data, nor->bytes + address, amount);
    io->completed = amount;
    if (nor->events_count == nor->fail_ordinal && nor->fault == TEST_FAULT_CORRUPT_READ && amount != 0U)
        ((uint8_t *)data)[amount - 1U] ^= 0x80U;
    return TestNor_End(nor, io, SYS_OK);
}

static SysResult_t TestNor_Program(void *context, uint32_t address, const void *data,
    uint32_t bytes, uint32_t budget, QflashNorIo_t *io)
{
    TestNor_t *nor = context;
    const uint8_t *source = data;
    uint32_t amount = bytes;
    uint32_t index;

    if (!TestNor_Begin(nor, TEST_NOR_PROGRAM, address, bytes, budget, io))
        return TestNor_End(nor, io, io->primary_result);
    if (!TestNor_IsPool(address, bytes) && !TestNor_IsTarget(address, bytes))
    {
        ++nor->forbidden_mutations;
        return TestNor_End(nor, io, SYS_ERR_INVALID_ARG);
    }
    if (source == NULL || bytes > QFLASH_NOR_PAGE_BYTES ||
        bytes > QFLASH_NOR_PAGE_BYTES - address % QFLASH_NOR_PAGE_BYTES)
        return TestNor_End(nor, io, SYS_ERR_INVALID_ARG);
    if (nor->page_used[address / QFLASH_NOR_PAGE_BYTES] != 0U)
    {
        ++nor->reused_pages;
        return TestNor_End(nor, io, SYS_ERR_PROTOCOL);
    }
    for (index = 0U; index < bytes; ++index)
        if ((nor->bytes[address + index] & source[index]) != source[index])
            return TestNor_End(nor, io, SYS_ERR_PROTOCOL);
    if (nor->events_count == nor->fail_ordinal && nor->fault == TEST_FAULT_SHORT_OK)
        amount = nor->fault_completed < bytes ? nor->fault_completed : bytes - 1U;
    for (index = 0U; index < amount; ++index)
        nor->bytes[address + index] &= source[index];
    if (amount != 0U)
        nor->page_used[address / QFLASH_NOR_PAGE_BYTES] = 1U;
    if (TestNor_IsTarget(address, bytes))
        ++nor->target_programs;
    else
        ++nor->journal_programs;
    io->completed = amount;
    return TestNor_End(nor, io, SYS_OK);
}

static SysResult_t TestNor_Erase(void *context, uint32_t address, const void *backup,
    uint32_t bytes, uint32_t budget, QflashNorIo_t *io)
{
    TestNor_t *nor = context;
    uint32_t amount = bytes;

    if (!TestNor_Begin(nor, TEST_NOR_ERASE, address, bytes, budget, io))
        return TestNor_End(nor, io, io->primary_result);
    //产品日志只追加，模型拒绝一切日志区擦除，连DONE记录也不能回收。
    if (!TestNor_IsTarget(address, bytes) || address % QFLASH_NOR_SECTOR_BYTES != 0U ||
        bytes != QFLASH_NOR_SECTOR_BYTES || backup == NULL)
    {
        ++nor->forbidden_mutations;
        return TestNor_End(nor, io, SYS_ERR_INVALID_ARG);
    }
    if (memcmp(backup, nor->bytes + address, bytes) != 0)
    {
        ++nor->wrong_preimages;
        return TestNor_End(nor, io, SYS_ERR_PROTOCOL);
    }
    if (nor->events_count == nor->fail_ordinal && nor->fault == TEST_FAULT_SHORT_OK)
        amount = nor->fault_completed < bytes ? nor->fault_completed : bytes - 1U;
    memset(nor->bytes + address, 0xFF, amount);
    memset(nor->page_used + address / QFLASH_NOR_PAGE_BYTES, 0,
        (amount + QFLASH_NOR_PAGE_BYTES - 1U) / QFLASH_NOR_PAGE_BYTES);
    ++nor->target_erases;
    io->completed = amount;
    return TestNor_End(nor, io, SYS_OK);
}

void TestNor_Bind(TestNor_t *nor, QflashNor_t *port)
{
    *port = (QflashNor_t){nor, TestNor_Tick, TestNor_Read, TestNor_Program, TestNor_Erase};
}
