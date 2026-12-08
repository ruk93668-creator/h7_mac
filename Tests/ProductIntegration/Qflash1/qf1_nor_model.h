#ifndef QF1_NOR_MODEL_H
#define QF1_NOR_MODEL_H

#include "qflash_nor.h"
#include <stdint.h>
#include <stdbool.h>

//仅独立软件模型使用的合成日志池，不是产品分区分配或实板授权。
#define TEST_NOR_CAPACITY 0x01000000U
#define TEST_POOL_START 0x00200000U
#define TEST_POOL_RECORD_BYTES 8192U
#define TEST_POOL_RECORDS 3U
#define TEST_POOL_BYTES (TEST_POOL_RECORD_BYTES * TEST_POOL_RECORDS)
#define TEST_NOR_EVENTS 8192U

typedef enum
{
    TEST_NOR_READ = 1,
    TEST_NOR_PROGRAM,
    TEST_NOR_ERASE
} TestNorKind_t;

typedef enum
{
    TEST_FAULT_NONE = 0,
    TEST_FAULT_ERROR_BEFORE,
    TEST_FAULT_SHORT_OK,
    TEST_FAULT_UNKNOWN_AFTER,
    TEST_FAULT_ERROR_AFTER,
    TEST_FAULT_CLEANUP,
    TEST_FAULT_CORRUPT_READ
} TestNorFault_t;

typedef struct
{
    uint32_t kind;
    uint32_t address;
    uint32_t size;
    uint32_t completed;
    uint32_t budget;
    uint32_t tick;
    SysResult_t result;
    bool unknown;
} TestNorEvent_t;

typedef struct
{
    uint8_t bytes[TEST_NOR_CAPACITY];
    uint8_t page_used[TEST_NOR_CAPACITY / QFLASH_NOR_PAGE_BYTES];
    TestNorEvent_t events[TEST_NOR_EVENTS];
    uint32_t events_count;
    uint32_t read_calls;
    uint32_t program_calls;
    uint32_t erase_calls;
    uint32_t target_programs;
    uint32_t target_erases;
    uint32_t journal_programs;
    uint32_t forbidden_mutations;
    uint32_t post_fault_writes;
    uint32_t reused_pages;
    uint32_t wrong_preimages;
    uint32_t now;
    uint32_t step_ms;
    uint32_t fail_ordinal;
    uint32_t fault_completed;
    uint32_t last_budget;
    uint32_t increased_budget;
    TestNorFault_t fault;
    bool fault_latched;
} TestNor_t;

void TestNor_Reset(TestNor_t *nor);
void TestNor_ResetObservation(TestNor_t *nor);
void TestNor_PowerCycle(TestNor_t *nor);
void TestNor_Bind(TestNor_t *nor, QflashNor_t *port);
bool TestNor_IsTarget(uint32_t address, uint32_t bytes);
bool TestNor_IsPool(uint32_t address, uint32_t bytes);

#endif
