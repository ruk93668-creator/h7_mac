        AREA |.text|, CODE, READONLY
        THUMB
        EXPORT AsmValue
AsmValue PROC
        MOVS r0, #7
        BX lr
        ENDP
        END
