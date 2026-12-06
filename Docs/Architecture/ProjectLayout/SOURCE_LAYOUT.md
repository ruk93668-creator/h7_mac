# 项目模块目录

本轮按职责和功能模块细分目录，不修改生产 API、业务逻辑、生命周期、任务优先级、静态队列、DMA/Cache/MPU 或内存地址。

## 目录职责

| 路径 | 内容 |
|---|---|
| CM7/BSP/Camera、SDMMC、SDRAM、USB | 硬件 BSP、对应 HAL 配置与 DMA 内存声明 |
| CM7/Platform/USB | USB Device 管理、官方 Core 适配与配置 |
| CM7/Platform/Storage | SD 块设备、FatFs 适配、单卷文件管理 |
| CM7/Platform/Network/Driver | 原独立 PHY/MAC/DMA/内存/板级驱动，保持原职责与 API |
| CM7/Platform/Network/LwIP | netif、地址维护、执行者校验、lwIP 配置和 arch |
| CM7/Platform/Network/Transport | TCP、UDP、UDP TX、Transport 接口 |
| CM7/Platform/IPC、Time、Sync、RTOS | 双核适配、时间、CPU 同步原语、RTOS 适配 |
| CM7/Service/USB、Network、Storage、IPC | UVC 与 USB 模式、HTTP/MJPEG/UDP Video、AVI、IPC 服务实现 |
| CM7/Media/Camera、JPEG | 采集/FIFO 与通用 JPEG 验证/CRC |
| CM7/Device/Core、Camera、Components/OV5640 | 注册/设备接口、相机适配与原组件 |
| CM7/ApplicationV3 | 保留原 Core/Runtime/Tasks 及四个 Services，不新增业务入口 |
| Common/IPC、Runtime、Framework、Media | 保持原公共定义唯一，按领域划分 Inc/Src |
| Common/Inc、Common/Src | 基础错误类型、共享启动代码，避免单文件目录碎片化 |
| CM4/Platform/IPC、Time；Service/IPC；Device/Core、OLED | 对应细分，OLED UI 和小规模 BSP 保持原组织 |

官方 Drivers、Middlewares、ThirdParty 内部不搬动或改写。历史报告和原始证据不改写；其中的旧源码路径通过本目录迁移表查找。空目录不会成为 Git 文件树的一部分。

## Keil 和路径维护

正式工程仍为 `MDK-ARM/h7_mac.uvprojx`。分组名称对应物理模块；两核 Target 的组与文件列表对齐，保留各自原有编译启用/排除及文件/组配置。相同物理模块若原来来自不同配置组，保留带原组名的分组后缀，避免合并不同编译设置。

测试生成器不得只依赖旧组名过滤生产模块；搬移文件后需同步源文件列表、include 搜索路径和派生工程。不得保留旧源码副本、转发头或符号链接来掩盖漏改路径。

`usb_test_device.c` 继续作为原 USB TEST 枚举兼容模块，保留原编译条件和行为；本轮没有依据名称将其删除或改变产品配置。

原用户工作区的 Keil/RTE 修改不纳入候选提交，也未被撤销。候选使用冻结主线工程进行目录迁移和测试。最终构建、历史失败与当前结论见本目录交付报告。

## 文件迁移索引

| 原路径 | 新路径 |
|---|---|
| `CM4/Device/Inc/device.h` | `CM4/Device/Core/device.h` |
| `CM4/Device/Inc/oled_device.h` | `CM4/Device/OLED/oled_device.h` |
| `CM4/Device/Src/device.c` | `CM4/Device/Core/device.c` |
| `CM4/Device/Src/oled_device.c` | `CM4/Device/OLED/oled_device.c` |
| `CM4/Platform/ipc_platform.c` | `CM4/Platform/IPC/ipc_platform.c` |
| `CM4/Platform/ipc_platform.h` | `CM4/Platform/IPC/ipc_platform.h` |
| `CM4/Platform/platform_time.c` | `CM4/Platform/Time/platform_time.c` |
| `CM4/Platform/platform_time.h` | `CM4/Platform/Time/platform_time.h` |
| `CM4/Service/ipc_service.c` | `CM4/Service/IPC/ipc_service.c` |
| `CM4/Service/ipc_service.h` | `CM4/Service/IPC/ipc_service.h` |
| `CM7/BSP/bsp_camera.c` | `CM7/BSP/Camera/bsp_camera.c` |
| `CM7/BSP/bsp_camera.h` | `CM7/BSP/Camera/bsp_camera.h` |
| `CM7/BSP/bsp_dcmi.c` | `CM7/BSP/Camera/bsp_dcmi.c` |
| `CM7/BSP/bsp_dcmi.h` | `CM7/BSP/Camera/bsp_dcmi.h` |
| `CM7/BSP/bsp_dcmi_hal_config.h` | `CM7/BSP/Camera/bsp_dcmi_hal_config.h` |
| `CM7/BSP/bsp_sdmmc.c` | `CM7/BSP/SDMMC/bsp_sdmmc.c` |
| `CM7/BSP/bsp_sdmmc.h` | `CM7/BSP/SDMMC/bsp_sdmmc.h` |
| `CM7/BSP/bsp_sdmmc_hal_config.h` | `CM7/BSP/SDMMC/bsp_sdmmc_hal_config.h` |
| `CM7/BSP/bsp_sdmmc_memory.c` | `CM7/BSP/SDMMC/bsp_sdmmc_memory.c` |
| `CM7/BSP/bsp_sdram.c` | `CM7/BSP/SDRAM/bsp_sdram.c` |
| `CM7/BSP/bsp_sdram.h` | `CM7/BSP/SDRAM/bsp_sdram.h` |
| `CM7/BSP/bsp_sdram_hal_config.h` | `CM7/BSP/SDRAM/bsp_sdram_hal_config.h` |
| `CM7/BSP/bsp_usb.c` | `CM7/BSP/USB/bsp_usb.c` |
| `CM7/BSP/bsp_usb.h` | `CM7/BSP/USB/bsp_usb.h` |
| `CM7/BSP/bsp_usb_hal_config.h` | `CM7/BSP/USB/bsp_usb_hal_config.h` |
| `CM7/Device/Inc/device.h` | `CM7/Device/Core/device.h` |
| `CM7/Device/Inc/ov5640_device.h` | `CM7/Device/Camera/ov5640_device.h` |
| `CM7/Device/Src/device.c` | `CM7/Device/Core/device.c` |
| `CM7/Device/Src/ov5640_device.c` | `CM7/Device/Camera/ov5640_device.c` |
| `CM7/Media/Inc/camera_capture.h` | `CM7/Media/Camera/camera_capture.h` |
| `CM7/Media/Inc/camera_mjpeg_fifo.h` | `CM7/Media/Camera/camera_mjpeg_fifo.h` |
| `CM7/Media/Src/camera_capture.c` | `CM7/Media/Camera/camera_capture.c` |
| `CM7/Media/Src/camera_mjpeg_fifo.c` | `CM7/Media/Camera/camera_mjpeg_fifo.c` |
| `CM7/Platform/FreeRTOSConfig.h` | `CM7/Platform/RTOS/FreeRTOSConfig.h` |
| `CM7/Platform/diskio.c` | `CM7/Platform/Storage/diskio.c` |
| `CM7/Platform/fatfs_diskio.h` | `CM7/Platform/Storage/fatfs_diskio.h` |
| `CM7/Platform/ffconf.h` | `CM7/Platform/Storage/ffconf.h` |
| `CM7/Platform/ipc_platform.c` | `CM7/Platform/IPC/ipc_platform.c` |
| `CM7/Platform/ipc_platform.h` | `CM7/Platform/IPC/ipc_platform.h` |
| `CM7/Platform/platform_hal_timebase.c` | `CM7/Platform/Time/platform_hal_timebase.c` |
| `CM7/Platform/platform_rtos.c` | `CM7/Platform/RTOS/platform_rtos.c` |
| `CM7/Platform/platform_rtos.h` | `CM7/Platform/RTOS/platform_rtos.h` |
| `CM7/Platform/platform_sync.c` | `CM7/Platform/Sync/platform_sync.c` |
| `CM7/Platform/platform_sync.h` | `CM7/Platform/Sync/platform_sync.h` |
| `CM7/Platform/platform_time.c` | `CM7/Platform/Time/platform_time.c` |
| `CM7/Platform/platform_time.h` | `CM7/Platform/Time/platform_time.h` |
| `CM7/Platform/sd_block.c` | `CM7/Platform/Storage/sd_block.c` |
| `CM7/Platform/sd_block.h` | `CM7/Platform/Storage/sd_block.h` |
| `CM7/Platform/storage_fs.c` | `CM7/Platform/Storage/storage_fs.c` |
| `CM7/Platform/storage_fs.h` | `CM7/Platform/Storage/storage_fs.h` |
| `CM7/Platform/usb_device.c` | `CM7/Platform/USB/usb_device.c` |
| `CM7/Platform/usb_device.h` | `CM7/Platform/USB/usb_device.h` |
| `CM7/Platform/usbd_conf.h` | `CM7/Platform/USB/usbd_conf.h` |
| `CM7/Service/Ethernet/eth_http.c` | `CM7/Service/Network/eth_http.c` |
| `CM7/Service/Ethernet/eth_http.h` | `CM7/Service/Network/eth_http.h` |
| `CM7/Service/Ethernet/eth_jpeg_copy.c` | `CM7/Service/Network/eth_jpeg_copy.c` |
| `CM7/Service/Ethernet/eth_jpeg_copy.h` | `CM7/Service/Network/eth_jpeg_copy.h` |
| `CM7/Service/Ethernet/eth_mjpeg.c` | `CM7/Service/Network/eth_mjpeg.c` |
| `CM7/Service/Ethernet/eth_mjpeg.h` | `CM7/Service/Network/eth_mjpeg.h` |
| `CM7/Service/Ethernet/eth_udp_video.c` | `CM7/Service/Network/eth_udp_video.c` |
| `CM7/Service/Ethernet/eth_udp_video.h` | `CM7/Service/Network/eth_udp_video.h` |
| `CM7/Service/ipc_service.c` | `CM7/Service/IPC/ipc_service.c` |
| `CM7/Service/ipc_service.h` | `CM7/Service/IPC/ipc_service.h` |
| `CM7/Service/jpeg_frame.c` | `CM7/Media/JPEG/jpeg_frame.c` |
| `CM7/Service/jpeg_frame.h` | `CM7/Media/JPEG/jpeg_frame.h` |
| `CM7/Service/mjpeg_avi.c` | `CM7/Service/Storage/mjpeg_avi.c` |
| `CM7/Service/mjpeg_avi.h` | `CM7/Service/Storage/mjpeg_avi.h` |
| `CM7/Service/usb_mode.c` | `CM7/Service/USB/usb_mode.c` |
| `CM7/Service/usb_mode.h` | `CM7/Service/USB/usb_mode.h` |
| `CM7/Service/usb_test_device.c` | `CM7/Service/USB/usb_test_device.c` |
| `CM7/Service/usb_uvc.h` | `CM7/Service/USB/usb_uvc.h` |
| `CM7/Service/usb_uvc_class.c` | `CM7/Service/USB/usb_uvc_class.c` |
| `CM7/Service/usb_uvc_desc.c` | `CM7/Service/USB/usb_uvc_desc.c` |
| `CM7/Service/usb_uvc_desc.h` | `CM7/Service/USB/usb_uvc_desc.h` |
| `CM7/Service/usb_uvc_payload.c` | `CM7/Service/USB/usb_uvc_payload.c` |
| `CM7/Service/usb_uvc_payload.h` | `CM7/Service/USB/usb_uvc_payload.h` |
| `Common/Inc/camera_config.h` | `Common/Media/Inc/camera_config.h` |
| `Common/Inc/framework_event.h` | `Common/Framework/Inc/framework_event.h` |
| `Common/Inc/framework_list.h` | `Common/Framework/Inc/framework_list.h` |
| `Common/Inc/framework_runtime.h` | `Common/Framework/Inc/framework_runtime.h` |
| `Common/Inc/framework_timer.h` | `Common/Framework/Inc/framework_timer.h` |
| `Common/Inc/ipc_application.h` | `Common/IPC/Inc/ipc_application.h` |
| `Common/Inc/ipc_config.h` | `Common/IPC/Inc/ipc_config.h` |
| `Common/Inc/ipc_core.h` | `Common/IPC/Inc/ipc_core.h` |
| `Common/Inc/ipc_fault.h` | `Common/IPC/Inc/ipc_fault.h` |
| `Common/Inc/ipc_runtime.h` | `Common/IPC/Inc/ipc_runtime.h` |
| `Common/Inc/ipc_shared.h` | `Common/IPC/Inc/ipc_shared.h` |
| `Common/Inc/ipc_status.h` | `Common/IPC/Inc/ipc_status.h` |
| `Common/Inc/runtime_event.h` | `Common/Runtime/Inc/runtime_event.h` |
| `Common/Inc/video_config_types.h` | `Common/Media/Inc/video_config_types.h` |
| `Common/Inc/video_frame_view.h` | `Common/Media/Inc/video_frame_view.h` |
| `Common/Src/ipc_application.c` | `Common/IPC/Src/ipc_application.c` |
| `Common/Src/ipc_core.c` | `Common/IPC/Src/ipc_core.c` |
| `Common/Src/ipc_runtime.c` | `Common/IPC/Src/ipc_runtime.c` |
| `Common/Src/ipc_shared.c` | `Common/IPC/Src/ipc_shared.c` |
| `Common/Src/runtime_event.c` | `Common/Runtime/Src/runtime_event.c` |
| `Platform/Ethernet/arch/bpstruct.h` | `CM7/Platform/Network/LwIP/arch/bpstruct.h` |
| `Platform/Ethernet/arch/cc.h` | `CM7/Platform/Network/LwIP/arch/cc.h` |
| `Platform/Ethernet/arch/epstruct.h` | `CM7/Platform/Network/LwIP/arch/epstruct.h` |
| `Platform/Ethernet/eth_board.h` | `CM7/Platform/Network/Driver/eth_board.h` |
| `Platform/Ethernet/eth_board_stm32h747.c` | `CM7/Platform/Network/Driver/eth_board_stm32h747.c` |
| `Platform/Ethernet/eth_dma.c` | `CM7/Platform/Network/Driver/eth_dma.c` |
| `Platform/Ethernet/eth_dma.h` | `CM7/Platform/Network/Driver/eth_dma.h` |
| `Platform/Ethernet/eth_execution.c` | `CM7/Platform/Network/LwIP/eth_execution.c` |
| `Platform/Ethernet/eth_execution.h` | `CM7/Platform/Network/LwIP/eth_execution.h` |
| `Platform/Ethernet/eth_lwip_assert.c` | `CM7/Platform/Network/LwIP/eth_lwip_assert.c` |
| `Platform/Ethernet/eth_lwip_time.c` | `CM7/Platform/Network/LwIP/eth_lwip_time.c` |
| `Platform/Ethernet/eth_mac.c` | `CM7/Platform/Network/Driver/eth_mac.c` |
| `Platform/Ethernet/eth_mac.h` | `CM7/Platform/Network/Driver/eth_mac.h` |
| `Platform/Ethernet/eth_memory.c` | `CM7/Platform/Network/Driver/eth_memory.c` |
| `Platform/Ethernet/eth_memory.h` | `CM7/Platform/Network/Driver/eth_memory.h` |
| `Platform/Ethernet/eth_netif.c` | `CM7/Platform/Network/LwIP/eth_netif.c` |
| `Platform/Ethernet/eth_netif.h` | `CM7/Platform/Network/LwIP/eth_netif.h` |
| `Platform/Ethernet/eth_network.c` | `CM7/Platform/Network/LwIP/eth_network.c` |
| `Platform/Ethernet/eth_network.h` | `CM7/Platform/Network/LwIP/eth_network.h` |
| `Platform/Ethernet/eth_phy.c` | `CM7/Platform/Network/Driver/eth_phy.c` |
| `Platform/Ethernet/eth_phy.h` | `CM7/Platform/Network/Driver/eth_phy.h` |
| `Platform/Ethernet/eth_tcp.c` | `CM7/Platform/Network/Transport/eth_tcp.c` |
| `Platform/Ethernet/eth_tcp.h` | `CM7/Platform/Network/Transport/eth_tcp.h` |
| `Platform/Ethernet/eth_transport.c` | `CM7/Platform/Network/Transport/eth_transport.c` |
| `Platform/Ethernet/eth_transport.h` | `CM7/Platform/Network/Transport/eth_transport.h` |
| `Platform/Ethernet/eth_types.h` | `CM7/Platform/Network/Driver/eth_types.h` |
| `Platform/Ethernet/eth_udp.c` | `CM7/Platform/Network/Transport/eth_udp.c` |
| `Platform/Ethernet/eth_udp.h` | `CM7/Platform/Network/Transport/eth_udp.h` |
| `Platform/Ethernet/eth_udp_tx.c` | `CM7/Platform/Network/Transport/eth_udp_tx.c` |
| `Platform/Ethernet/eth_udp_tx.h` | `CM7/Platform/Network/Transport/eth_udp_tx.h` |
| `Platform/Ethernet/lwipopts.h` | `CM7/Platform/Network/LwIP/lwipopts.h` |
