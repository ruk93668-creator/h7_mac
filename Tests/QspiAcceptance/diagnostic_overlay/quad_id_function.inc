#if defined(QSPI_QUAD_ID_DIAGNOSTIC)
SysResult_t QspiDiagnostic_ReadQuadId(uint8_t id[QSPI_QUAD_ID_BYTES])
{
    const uint32_t budget = 100U;
    uint32_t started;
    SysResult_t result;
    if (id == NULL)
        return SYS_ERR_INVALID_ARG;
    if (!Qspi_ContextValid())
        return SYS_ERR_INVALID_STATE;
    if (!Qspi_Take())
        return SYS_ERR_BUSY;
    if (s_diag.ready == 0U || s_diag.fault != 0U ||
        s_diag.serial_clock_hz != QSPI_TARGET_HZ)
    {
        Qspi_Give();
        return SYS_ERR_INVALID_STATE;
    }
    started = HAL_GetTick();
    Qspi_ReadBegin(UINT32_MAX, 0U, QSPI_QUAD_ID_BYTES);
    result = Qspi_ReadStatusLocked(started, budget);
    if (result == SYS_OK && s_diag.status.busy != 0U)
        result = SYS_ERR_BUSY;
    if (result == SYS_OK && s_diag.status.sus != 0U)
        result = SYS_ERR_INVALID_STATE;
    if (result == SYS_OK && s_diag.status.qe == 0U)
        result = SYS_ERR_NOT_SUPPORTED;
    if (result == SYS_OK)
        result = Qspi_ReadTransfer(0x94U, 0U, QSPI_ADDRESS_4_LINES,
            QSPI_DATA_4_LINES, 4U, QSPI_QUAD_ID_BYTES, started, budget);
    if (result == SYS_OK)
    {
        memcpy(id, s_read_buffer, QSPI_QUAD_ID_BYTES);
        s_diag.read_completed = QSPI_QUAD_ID_BYTES;
    }
    return Qspi_ReadFinish(result, started);
}
#endif
