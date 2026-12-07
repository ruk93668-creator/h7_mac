#if defined(QSPI_QUAD_ID_DIAGNOSTIC)
    if (opcode == 0x94U)
    {
        //Figure 41：地址后发送 Fxh 模式字节，再进入空周期。
        command.AlternateByteMode = QSPI_ALTERNATE_BYTES_4_LINES;
        command.AlternateBytesSize = QSPI_ALTERNATE_BYTES_8_BITS;
        command.AlternateBytes = 0xF0U;
    }
#endif
