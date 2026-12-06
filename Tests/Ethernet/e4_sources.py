"""Shared source lists for the isolated E4 Keil and host builds."""

PORT = ['CM7/Platform/Network/LwIP/eth_execution.c', 'CM7/Platform/Network/LwIP/eth_netif.c', 'CM7/Platform/Network/LwIP/eth_network.c']
LWIP = ['ThirdParty/lwip/src/' + name for name in (
    'core/def.c', 'core/init.c', 'core/inet_chksum.c', 'core/ip.c',
    'core/mem.c', 'core/memp.c', 'core/netif.c', 'core/pbuf.c', 'core/raw.c',
    'core/stats.c', 'core/sys.c', 'core/timeouts.c',
    'core/ipv4/etharp.c', 'core/ipv4/icmp.c', 'core/ipv4/ip4.c',
    'core/ipv4/ip4_addr.c', 'netif/ethernet.c',
)]
LWIP_DHCP = ['ThirdParty/lwip/src/' + name for name in
             ('core/udp.c', 'core/ipv4/dhcp.c', 'core/ipv4/acd.c')]
LWIP_TCP = ['ThirdParty/lwip/src/core/' + name + '.c' for name in ('tcp', 'tcp_in', 'tcp_out')]
TRANSPORT = ['CM7/Platform/Network/Transport/eth_udp.c', 'CM7/Platform/Network/Transport/eth_tcp.c', 'CM7/Platform/Network/Transport/eth_transport.c']
UDP_VIDEO = ['CM7/Platform/Network/Transport/eth_udp_tx.c', 'CM7/Service/Network/eth_udp_video.c']
BENCH = ['Tests/Ethernet/e5_protocol.c', 'Tests/Ethernet/e5_bench.c']
BOARD = ['Tests/Ethernet/eth_test_board.c']
CLOCK = ['CM7/Platform/Network/LwIP/eth_lwip_time.c', 'CM7/Platform/Time/platform_time.c']
SERVICE = ['CM7/Service/Network/eth_http.c', 'CM7/Service/Network/eth_mjpeg.c', 'CM7/Service/Network/eth_jpeg_copy.c']
HTTP = SERVICE + [
        'Tests/Ethernet/e6_jpeg_fixtures/e6_jpeg_fixtures.c']
