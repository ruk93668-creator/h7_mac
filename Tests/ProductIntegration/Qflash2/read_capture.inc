//只读验收每次只消费一块，主机导出后才允许下一次读取。
volatile uint32_t g_qf2_read_arm;
volatile uint32_t g_qf2_read_index;
volatile uint32_t g_qf2_read_address;
volatile uint32_t g_qf2_read_completed;
volatile int32_t g_qf2_read_result = SYS_ERR_INVALID_STATE;
uint8_t g_qf2_read_data[4096] __attribute__((aligned(32)));

//258块覆盖备份候选池与配置双槽，不发出任何修改指令。
static void Qf2_ReadCapture(void)
{
    uint32_t index, completed = 0U, address;

    if (g_qf2_read_arm != 0x51463252U)
        return;
    g_qf2_read_arm = 0U;
    index = g_qf2_read_index;
    g_qf2_read_completed = 0U;
    if (index > 257U)
    {
        g_qf2_read_result = SYS_ERR_INVALID_ARG;
        return;
    }
    address = index < 256U ? 0x00200000U + index * 4096U :
        (index == 256U ? 0x00FFC000U : 0x00FFD000U);
    g_qf2_read_address = address;
    g_qf2_read_result = BSP_QSPI_Read(BSP_QSPI_READ_FAST, address, g_qf2_read_data,
        sizeof(g_qf2_read_data), &completed, 1000U);
    g_qf2_read_completed = completed;
}
