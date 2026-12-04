#include <stdint.h>
volatile unsigned g_compat_calls;
void NetworkFrames_RequestNext(void){++g_compat_calls;}
uint32_t eth_udp_video_wait_ms(uint32_t value){++g_compat_calls;return value;}
