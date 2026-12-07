#if defined(QSPI_SFDP_DIAGNOSTIC)
SysResult_t QspiDiagnostic_ReadSfdp(uint8_t data[QSPI_SFDP_BYTES])
{
    const uint32_t budget = 100U;
    uint32_t started;
    SysResult_t result;
    if (data == NULL)
        return SYS_ERR_INVALID_ARG;
    if (!Qspi_ContextValid())
        return SYS_ERR_INVALID_STATE;
    if (!Qspi_Take())
        return SYS_ERR_BUSY;
    if (s_diag.ready == 0U || s_diag.fault != 0U ||
        s_diag.serial_clock_hz == 0U || s_diag.serial_clock_hz > QSPI_TARGET_HZ)
    {
        Qspi_Give();
        return SYS_ERR_INVALID_STATE;
    }
    started = HAL_GetTick();
    Qspi_ReadBegin(UINT32_MAX, 0U, QSPI_SFDP_BYTES);
    result = Qspi_ReadTransfer(0x5AU, 0U, QSPI_ADDRESS_1_LINE,
        QSPI_DATA_1_LINE, 8U, QSPI_SFDP_BYTES, started, budget);
    if (result == SYS_OK)
    {
        memcpy(data, s_read_buffer, QSPI_SFDP_BYTES);
        s_diag.read_completed = QSPI_SFDP_BYTES;
    }
    return Qspi_ReadFinish(result, started);
}
#endif
