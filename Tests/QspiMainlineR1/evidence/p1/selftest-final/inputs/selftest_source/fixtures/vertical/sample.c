//验证真实编译、汇编与模拟执行，不访问任何外设。
extern unsigned AsmValue(void);
volatile unsigned g_vertical_result;
int Test_Entry(void)
{
    g_vertical_result = AsmValue();
    return g_vertical_result == 7U ? 0 : 1;
}
