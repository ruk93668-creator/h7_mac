//NO_SYS 协议栈配置：正式 Service 由唯一任务串行执行，独立验证保留原配置入口。
#ifndef ETH_LWIPOPTS_H
#define ETH_LWIPOPTS_H

//保留Raw API单拥有者模型，FreeRTOS其他任务通过Service邮箱请求
#define NO_SYS 1
#define SYS_LIGHTWEIGHT_PROT 0
#define LWIP_TIMERS 1
#define MEMP_NUM_SYS_TIMEOUT (LWIP_NUM_SYS_TIMEOUT_INTERNAL + 2)
#define LWIP_IPV4 1
#define LWIP_IPV6 0
#define LWIP_ETHERNET 1
#define LWIP_ARP 1
#define LWIP_ICMP 1
#define LWIP_RAW 1
#if defined(ETH_NETWORK_SERVICE) || defined(ETH_LWIP_DHCP)
#define LWIP_UDP 1
#define LWIP_DHCP 1
#if defined(ETH_NETWORK_SERVICE) || defined(ETH_LWIP_E5)
//DHCP与当前模式的一个UDP端点共享两个槽，视频和Echo必须互斥
#define MEMP_NUM_UDP_PCB 2
#else
#define MEMP_NUM_UDP_PCB 1
#endif
#else
#define LWIP_UDP 0
#define LWIP_DHCP 0
#endif
#if defined(ETH_NETWORK_SERVICE) || defined(ETH_LWIP_E5)
#define LWIP_TCP 1
//链路或地址恢复后允许重建监听，旧TIME_WAIT仍由定时器退休
#define SO_REUSE 1
#define TCP_MSS 1460
#define TCP_WND (2 * TCP_MSS)
#define TCP_SND_BUF (2 * TCP_MSS)
#define TCP_SND_QUEUELEN 8
//不缓存乱序TCP段，保留当前受限静态资源预算
#define TCP_QUEUE_OOSEQ 0
#define MEMP_NUM_TCP_PCB 6
#define MEMP_NUM_TCP_PCB_LISTEN 1
#define MEMP_NUM_TCP_SEG 24
#define IP_SOF_BROADCAST 1
#else
#define LWIP_TCP 0
#endif
#define LWIP_AUTOIP 0
#define LWIP_DNS 0
#define LWIP_IGMP 0
#define LWIP_UDPLITE 0
#define LWIP_NETCONN 0
#define LWIP_SOCKET 0
//不接受IP分片重组，也不依赖发送端IP分片
#define IP_REASSEMBLY 0
#define IP_FRAG 0
#define ETHARP_SUPPORT_VLAN 0
#define ETH_PAD_SIZE 0
#if defined(_WIN64)
#define MEM_ALIGNMENT 8
#else
#define MEM_ALIGNMENT 4
#endif
#if defined(ETH_NETWORK_SERVICE) || defined(ETH_LWIP_E5)
//CPU协议内存预算独立于Ethernet DMA和JPEG私有缓冲
#define MEM_SIZE (12 * 1024)
#define PBUF_POOL_SIZE 24
#else
#define MEM_SIZE (8 * 1024)
#define PBUF_POOL_SIZE 16
#endif
//接收帧可以跨多个pool节点，netif输入前复制到协议栈所有的pbuf
#define PBUF_POOL_BUFSIZE 512
#define LWIP_STATS 1
#define LWIP_STATS_DISPLAY 0

#ifdef ETH_NETWORK_SERVICE
//由生产唯一拥有者执行所有带核心断言的 Raw API。
void eth_execution_assert(void);
#define LWIP_ASSERT_CORE_LOCKED() eth_execution_assert()
#endif

#endif
