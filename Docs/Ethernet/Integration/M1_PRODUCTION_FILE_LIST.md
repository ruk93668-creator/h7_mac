# M1 生产文件清单

## 冻结点与清单范围

本表基于当前候选 `37d2a36dafb8ae53d1c79c42c640664f1acd8d3c`，main 为 `851c1115fe097f7fd2e0bdcaa5f7b3f8c03feb71`。生产C/H与 `ed90b85c98eeb0643d7114329d878c80be9e795a` 相同；后续仅修正Keil空AfterMake钩子，未改生产行为。M0为 `e7c4e2904418d652e4972f772b556ae71367b6d4`，选择性功能来源为 `78278968afafe881f8bda2584c490206ef9a191a`。

路径来自 [INTEGRATION_AUDIT.json](M1_Evidence/INTEGRATION_AUDIT.json)，逐一重新读取37d2的Git blob、与当前文件字节比较并计算SHA256。原机器审计快照关联3fb11a；37d2的uvprojx单字节修订由 [EMPTY_BUILD_HOOK_FIX.json](M1_Evidence/EMPTY_BUILD_HOOK_FIX.json)单独记录，本表使用修订后真实SHA而不沿用旧项目哈希。最终交付机器审计须与最终候选/输入重新关联。

这里的248是**本轮产品差异路径**，不是全仓库文件数，也不是编译单元数。原有未改变的Camera、USB、Storage、CM4等继续由正式工程引用，其完整Target输入在机器审计keil/baseline_keil中保留。

| 分类 | 路径数量 | 相对main |
| --- | ---: | --- |
| 自写生产C/H | 55 | 新增43、修改12 |
| 正式工程/Scatter | 2 | 修改2 |
| 官方lwIP库及原始说明/许可 | 191 | 新增191 |
| 合计 | 248 | 新增234、修改14，无删除/改名 |

自写55文件按职责为ApplicationV3 14、CM7主入口1、通用runtime身份1、网络Service8、Platform31。官方代码与自写代码分别列出；Tests、验收控制器、Mock、Fixture、测试BSP、历史证据和构建产物均不作为产品源。

## 正式Keil编译集合

正式目标为 `MDK-ARM/h7_mac.uvprojx` 的 `h7_mac_CM7` 和 `h7_mac_CM4`。审核按Target、Group、File层IncludeInBuild共同确定实际启用输入，不用“出现在工程XML中”代替参与编译。

| Target | main已启用输入 | 候选已启用输入 | 新增编译单元 | 删除 |
| --- | ---: | ---: | ---: | ---: |
| h7_mac_CM7 | 153 | 196 | 43（自写20、官方lwIP23） | 0 |
| h7_mac_CM4 | 81 | 81 | 0；网络组全部禁用 | 0 |

55个自写C/H中的“新增43个文件”与“CM7新增43个编译单元”恰好同数，但不是同一个集合：前者含头文件，后者为20个自写C与23个官方C。CM4有效输入集合与main相同，不编译网络源，不修改OLED、500ms延时或IPC ABI。

新增43个CM7编译单元：

| 文件 | 来源 |
| --- | --- |
| `CM7/ApplicationV3/Services/Network/network_frames.c` | 自写生产 |
| `CM7/ApplicationV3/Services/Network/network_service.c` | 自写生产 |
| `CM7/Service/Ethernet/eth_http.c` | 自写生产 |
| `CM7/Service/Ethernet/eth_jpeg_copy.c` | 自写生产 |
| `CM7/Service/Ethernet/eth_mjpeg.c` | 自写生产 |
| `CM7/Service/Ethernet/eth_udp_video.c` | 自写生产 |
| `Platform/Ethernet/eth_board_stm32h747.c` | 自写生产 |
| `Platform/Ethernet/eth_dma.c` | 自写生产 |
| `Platform/Ethernet/eth_execution.c` | 自写生产 |
| `Platform/Ethernet/eth_lwip_assert.c` | 自写生产 |
| `Platform/Ethernet/eth_lwip_time.c` | 自写生产 |
| `Platform/Ethernet/eth_mac.c` | 自写生产 |
| `Platform/Ethernet/eth_memory.c` | 自写生产 |
| `Platform/Ethernet/eth_netif.c` | 自写生产 |
| `Platform/Ethernet/eth_network.c` | 自写生产 |
| `Platform/Ethernet/eth_phy.c` | 自写生产 |
| `Platform/Ethernet/eth_tcp.c` | 自写生产 |
| `Platform/Ethernet/eth_transport.c` | 自写生产 |
| `Platform/Ethernet/eth_udp.c` | 自写生产 |
| `Platform/Ethernet/eth_udp_tx.c` | 自写生产 |
| `ThirdParty/lwip/src/core/def.c` | 官方lwIP |
| `ThirdParty/lwip/src/core/inet_chksum.c` | 官方lwIP |
| `ThirdParty/lwip/src/core/init.c` | 官方lwIP |
| `ThirdParty/lwip/src/core/ip.c` | 官方lwIP |
| `ThirdParty/lwip/src/core/ipv4/acd.c` | 官方lwIP |
| `ThirdParty/lwip/src/core/ipv4/dhcp.c` | 官方lwIP |
| `ThirdParty/lwip/src/core/ipv4/etharp.c` | 官方lwIP |
| `ThirdParty/lwip/src/core/ipv4/icmp.c` | 官方lwIP |
| `ThirdParty/lwip/src/core/ipv4/ip4.c` | 官方lwIP |
| `ThirdParty/lwip/src/core/ipv4/ip4_addr.c` | 官方lwIP |
| `ThirdParty/lwip/src/core/mem.c` | 官方lwIP |
| `ThirdParty/lwip/src/core/memp.c` | 官方lwIP |
| `ThirdParty/lwip/src/core/netif.c` | 官方lwIP |
| `ThirdParty/lwip/src/core/pbuf.c` | 官方lwIP |
| `ThirdParty/lwip/src/core/raw.c` | 官方lwIP |
| `ThirdParty/lwip/src/core/stats.c` | 官方lwIP |
| `ThirdParty/lwip/src/core/sys.c` | 官方lwIP |
| `ThirdParty/lwip/src/core/tcp.c` | 官方lwIP |
| `ThirdParty/lwip/src/core/tcp_in.c` | 官方lwIP |
| `ThirdParty/lwip/src/core/tcp_out.c` | 官方lwIP |
| `ThirdParty/lwip/src/core/timeouts.c` | 官方lwIP |
| `ThirdParty/lwip/src/core/udp.c` | 官方lwIP |
| `ThirdParty/lwip/src/netif/ethernet.c` | 官方lwIP |

## 自写生产C/H：55文件

A=相对main新增，M=相对main修改。SHA针对完整文件原字节；原main的GBK编码和局部Tab没有被全局转换。

| 文件 | 状态 | 分层 | SHA256 |
| --- | --- | --- | --- |
| `CM7/ApplicationV3/Core/app_messages.c` | M | ApplicationV3 | `92cdd65f53dedc10fc3faf8baa7fa1427f9fb0f76f7c5a1b9cb7f42d2d951044` |
| `CM7/ApplicationV3/Core/app_messages.h` | M | ApplicationV3 | `9f2e218922b409943d75ea5165d71105115521d98af6e44c9f24e03c67d2bd27` |
| `CM7/ApplicationV3/Core/app_services.c` | M | ApplicationV3 | `7e08a7b83b6b2935df519c0c11b3099a0bf74e47446f9a72f35b29ac9247f678` |
| `CM7/ApplicationV3/Core/app_services.h` | M | ApplicationV3 | `bdbc4a022a716d9883ebcb1fc31ffb4fc08dc4ea03bb18f58cb31d553c399be7` |
| `CM7/ApplicationV3/Runtime/queue_pool.c` | M | ApplicationV3 | `5e9fc1aec272b07506e4908fa4f479de29e2e32d02286492d5658ae915ff8961` |
| `CM7/ApplicationV3/Runtime/service_mailbox.c` | M | ApplicationV3 | `e9f15b56da1c06ba67df609e52dbdabddea087ec0be475ea2203e314b1176ba2` |
| `CM7/ApplicationV3/Runtime/service_mailbox.h` | M | ApplicationV3 | `a6fdfc04b9f9c2f3ed56e4cbade26ecfd6b313050c8d589639782256b3c4edca` |
| `CM7/ApplicationV3/Services/Camera/camera_service.c` | M | ApplicationV3 | `203b50e8a49c51f668b43c179874e39e3923deab9efeab757cc3392982356e52` |
| `CM7/ApplicationV3/Services/Network/network_frames.c` | A | ApplicationV3 | `7eee88116cd8286ba3cb60b183c66d3b8d1652bda75db29340d2babe38bfcb2a` |
| `CM7/ApplicationV3/Services/Network/network_frames.h` | A | ApplicationV3 | `fcdaf366a39b52988c63511bec0bea2388d267976543411ceb0763ad55f33eaf` |
| `CM7/ApplicationV3/Services/Network/network_service.c` | A | ApplicationV3 | `3145f823f23b691cfdf4823d657e43912fb9e255e9eeb9faf1cff5de502afb43` |
| `CM7/ApplicationV3/Services/Network/network_service.h` | A | ApplicationV3 | `ac211eee891efd9a9d96c6865956b1cb2c664308a242c54dbbf0ad100b812f61` |
| `CM7/ApplicationV3/Tasks/service_tasks.c` | M | ApplicationV3 | `57421915e628b63ef6ddb135a233af118f1163580c1fd0010c36a0c9dc799cb3` |
| `CM7/ApplicationV3/Tasks/supervisor.h` | M | ApplicationV3 | `59e067d6fc72dbd16afb85e70c19557d56593a4cefaaa1b9888fbebf89f9d555` |
| `CM7/Core/Src/main.c` | M | CM7启动 / MPU | `1d2ec8e6e5c3ee204f3c571e0e05f8983d4472af936965273d6ae41d5d2e8b24` |
| `CM7/Service/Ethernet/eth_http.c` | A | Service | `322bc556f28bdbf0ab0c0b9dca17580a64a4d3fe74f281ef41ee0fff95fec09f` |
| `CM7/Service/Ethernet/eth_http.h` | A | Service | `db312624e941025e0fc67d431117b8b415f1589129a6437ced69b50bedff47e0` |
| `CM7/Service/Ethernet/eth_jpeg_copy.c` | A | Service | `e881721a41ec97c35e2db7e7c06c18c145e2a873994cf93650b7db87d7b018c5` |
| `CM7/Service/Ethernet/eth_jpeg_copy.h` | A | Service | `08fe8dfb0c264fdc245149ecfa7405f9271c2ea5afca1141cc26c87fcf1cde11` |
| `CM7/Service/Ethernet/eth_mjpeg.c` | A | Service | `345910c3762297032204d4883edf8490276532ebdb6b5c96625c6a253eb52c81` |
| `CM7/Service/Ethernet/eth_mjpeg.h` | A | Service | `970ca403e3eecec3c68ed39a33c7277222e6ffd0987a2d871de791b18ea245b3` |
| `CM7/Service/Ethernet/eth_udp_video.c` | A | Service | `88cc96fc62289025aa4a82d663246ed2899efcab9c0cc6a39cd5e827823d9e61` |
| `CM7/Service/Ethernet/eth_udp_video.h` | A | Service | `5017c64d0162d5fde526e8ac8b22abfbc46f3d614ae01361f06e4296756198c8` |
| `Common/Inc/runtime_event.h` | M | Common任务身份 | `20e4073b5f0222ced48233c4151aff245ebfd115003c01b1d30f4baae6a73979` |
| `Platform/Ethernet/arch/bpstruct.h` | A | Platform / lwIP自写端口 | `c44f8ba9a3f99a2275f6cf891df222188e542a67ddfe985f3043c5bac4aa59ff` |
| `Platform/Ethernet/arch/cc.h` | A | Platform / lwIP自写端口 | `fd2ad32d10dfc7f333a92dc82e1953c846ee419d1ae6b4a54076db6eeff8805a` |
| `Platform/Ethernet/arch/epstruct.h` | A | Platform / lwIP自写端口 | `82e486a475d7fe9c985362558e16e213e36662fa016e6de4def50207bd42a10a` |
| `Platform/Ethernet/eth_board.h` | A | Platform / lwIP自写端口 | `a29041bfc4aedbefb2d9848e9312de78d25eafd2c9459e3bab24aa6847c4c6d0` |
| `Platform/Ethernet/eth_board_stm32h747.c` | A | Platform / lwIP自写端口 | `a08820aa39b9bbdebaa814f0d1c42bb8282b60890635e6d60024bd50c64f2e17` |
| `Platform/Ethernet/eth_dma.c` | A | Platform / lwIP自写端口 | `cad75ce693f5c421d558cd047976c4a30444dbc8cf2f0ffd95ae858564d38206` |
| `Platform/Ethernet/eth_dma.h` | A | Platform / lwIP自写端口 | `9fd57a13d9f0ba90ffecd77c4df22ac0804ef4d3dc7afa91b3cd879947ad5ada` |
| `Platform/Ethernet/eth_execution.c` | A | Platform / lwIP自写端口 | `40de6bbf0d44d5eb7f155799268e7549813f9ba78206e6ca6b192f7494d843f4` |
| `Platform/Ethernet/eth_execution.h` | A | Platform / lwIP自写端口 | `cf88ae36c322ece7e85a8d75f3d745096d60611472a54185ae5811b68540323c` |
| `Platform/Ethernet/eth_lwip_assert.c` | A | Platform / lwIP自写端口 | `11e003a7d5d5afa65fab16dadfc9730e82309912814e514653d8fa3024701ee5` |
| `Platform/Ethernet/eth_lwip_time.c` | A | Platform / lwIP自写端口 | `04062cba4afc887217231494ffb774fa07ca003195b35c8ece1065aa77de5916` |
| `Platform/Ethernet/eth_mac.c` | A | Platform / lwIP自写端口 | `dd03fb010e2b20da7149ec3c89025e7a5be83c44f24379587a244a8379a8a08e` |
| `Platform/Ethernet/eth_mac.h` | A | Platform / lwIP自写端口 | `c241e64806f9d12910b749619f6878687dc01a0143296ca230d5398a029c2dfe` |
| `Platform/Ethernet/eth_memory.c` | A | Platform / lwIP自写端口 | `902a75dc700a91bbd9fa89ba09e51c8fadd50eeaf8222d5fa4b1b2b7c6f90dff` |
| `Platform/Ethernet/eth_memory.h` | A | Platform / lwIP自写端口 | `a3cf91738385f311d06b8424ea0e437dab71b62ba8682fb8884fc0fdab4d6b40` |
| `Platform/Ethernet/eth_netif.c` | A | Platform / lwIP自写端口 | `5bfa0226d0de63578e7ab110fc309f2cd380b4c86414ccddc1a012976a83683d` |
| `Platform/Ethernet/eth_netif.h` | A | Platform / lwIP自写端口 | `d9b102624ed8f854484e89c8861f2558b82704327804353d7fdd97f77496a774` |
| `Platform/Ethernet/eth_network.c` | A | Platform / lwIP自写端口 | `71349cf1b7c20138273c824eac1e4d3df77468cd4f72c3babd7f7a9d045b4674` |
| `Platform/Ethernet/eth_network.h` | A | Platform / lwIP自写端口 | `de2581617feb6794ea936286762224d32a2e91668dcf25c29b97a1dec1fd7f85` |
| `Platform/Ethernet/eth_phy.c` | A | Platform / lwIP自写端口 | `2e4674e9e971920f3bfaec4972e964247ef7a78b0d826ead9502d26e2e756db1` |
| `Platform/Ethernet/eth_phy.h` | A | Platform / lwIP自写端口 | `0d71792d9d2a091e337544b85db0b92ab779e8c79799866343e97dd79cd63694` |
| `Platform/Ethernet/eth_tcp.c` | A | Platform / lwIP自写端口 | `aa7e04396b9f07d4473421b78e24fbe2a5352f52ab273f6bc9312a56eab2aee4` |
| `Platform/Ethernet/eth_tcp.h` | A | Platform / lwIP自写端口 | `8331e87fc4e6d7a7b5b4ba48579c326e68ff9d6546a64cda5aef1d93282b3833` |
| `Platform/Ethernet/eth_transport.c` | A | Platform / lwIP自写端口 | `6ffab719a24115763e3226c5c43880a2d8295eb03305cf1daffc71991151bef5` |
| `Platform/Ethernet/eth_transport.h` | A | Platform / lwIP自写端口 | `8b2b613689b555cf3e3983dc36a67cd46dd8794366c84c4ed77e0196d12e39e0` |
| `Platform/Ethernet/eth_types.h` | A | Platform / lwIP自写端口 | `41218548e77444b3f99251955e563025fb05fddabfa528078755b636e9167502` |
| `Platform/Ethernet/eth_udp.c` | A | Platform / lwIP自写端口 | `c330ea68082940cc0ce95e5fbd4a8025ac1dc6e30730551202005c4e70c2b9bf` |
| `Platform/Ethernet/eth_udp.h` | A | Platform / lwIP自写端口 | `ecfa7d704b84e4c84613e1c8b2dd75be265a0fc20b5242486df5fbc663611b72` |
| `Platform/Ethernet/eth_udp_tx.c` | A | Platform / lwIP自写端口 | `37a7153f5584dd6adc9a9ac4e06fe5d132530dcad82dc09497e8f7b96f31a306` |
| `Platform/Ethernet/eth_udp_tx.h` | A | Platform / lwIP自写端口 | `e18ef2a7524f72b4b0315df6f3bec5f8f14b8cb615371a955c5bc91e280f5695` |
| `Platform/Ethernet/lwipopts.h` | A | Platform / lwIP自写端口 | `efdc8a9bc8fcee0f1c12aea2017f7fd8e123cc55dd0780d5a32024c04819a775` |

## 正式工程和链接：2文件

uvprojx按现有main逐项增补Group/include/宏和源文件排除，未直接覆盖整个候选项目；Scatter负责DMA/lwIP/JPEG/首故障等区段，细节由内存审计报告核对。空AfterMake修正仅将CM4的空UserProg2使能由1改0，保留其余全部项目原字节。

| 文件 | 状态 | SHA256 |
| --- | --- | --- |
| `MDK-ARM/h7_mac.uvprojx` | M | `572ed2345fe595bf6441e15bf2a52faff8551ffc43d7e47b49c198231914d467` |
| `MDK-ARM/h7_mac_CM7_custom.sct` | M | `acafa7edb1fb1246d48606272265d57a19860a95e11031e4ca6d056472bb680b` |

## 官方lwIP：191文件

版本2.2.1，`STABLE-2_2_1_RELEASE`，上游提交 `77dcd25a72509eb83f72b033d219b1d40cd8eb95`，来源见 `ThirdParty/lwip/UPSTREAM.md`。191项包括官方C/H和原有说明、许可、配置模板等，不意味着191个编译单元；本工程实际新增编译23个官方C。相对冻结来源字节一致，不进行中文注释或风格重写。`UPSTREAM.md`是本项目的来源登记，按第三方包目录归类，不将它当作lwIP官方C/H。

| 文件 | 状态 | SHA256 |
| --- | --- | --- |
| `ThirdParty/lwip/CHANGELOG` | A | `857b9578be5d4383d11923504dc123dfed0d913bea25e031007c44a52dc3ba56` |
| `ThirdParty/lwip/COPYING` | A | `ef4aac92e05e87cd1cdc140870ed52206ba03d4a7fe46c1e11d7ffa6c87d252b` |
| `ThirdParty/lwip/README` | A | `382adcbaff80ccbcabbee4e0a747eeb914453d4e7f9c97ed7ba872a1a49835d1` |
| `ThirdParty/lwip/UPSTREAM.md` | A | `fb2387b70c2aa3687a8597b90bc759150580f9155c5f39938c7daafe8cae2938` |
| `ThirdParty/lwip/src/core/def.c` | A | `a12f3ef6c087efb6d4ec524cf332ff438d2504c17d60c263d0bb1b82b79eb2cd` |
| `ThirdParty/lwip/src/core/inet_chksum.c` | A | `fc82b44fc866704a51c0aacd6037b10802b88e8576e1b691917cd2b863878b1b` |
| `ThirdParty/lwip/src/core/init.c` | A | `e79eface962c17e082bc6d2f9bc0eef16be4cbef1deca3e8248fc7b171b0a49f` |
| `ThirdParty/lwip/src/core/ip.c` | A | `82d0fc6b45c6d1af88bdece3229fc9821274263c261369de4f81b8d6c80751e7` |
| `ThirdParty/lwip/src/core/ipv4/acd.c` | A | `40132cfec33d8efa2b645754b6d5c1bf6ecb6341fb5dbf72cd51448b11ec8bd2` |
| `ThirdParty/lwip/src/core/ipv4/dhcp.c` | A | `f89cf1aacbd9a04dcb47a03c81a1a231331f4edb323d2e0cf26e640ca78c3453` |
| `ThirdParty/lwip/src/core/ipv4/etharp.c` | A | `8ee2c65e26eacf265ef34798aefd39aa9678296a64154d3d049b10f32e658f5d` |
| `ThirdParty/lwip/src/core/ipv4/icmp.c` | A | `d53c96e7ce02514d6c88b41df7c2e37d8e0212a297466f50590305c5e3504285` |
| `ThirdParty/lwip/src/core/ipv4/ip4.c` | A | `d4973142adede3b868036d5404df9a258ed632788d98969539dc21470b748ae6` |
| `ThirdParty/lwip/src/core/ipv4/ip4_addr.c` | A | `b440b85c9e49e60510cfa61d40e24b0e2ad480e23a821a94017e42df09dcf8be` |
| `ThirdParty/lwip/src/core/mem.c` | A | `b5316284f3f42782d8b55a750f3f0557d3031edd0c280e653f2fb6dec3f74ed3` |
| `ThirdParty/lwip/src/core/memp.c` | A | `91ca3a00487d61849324ae571ac9ede550a879365c557aba38667ace122b6c00` |
| `ThirdParty/lwip/src/core/netif.c` | A | `62e386985e3f2c9b943466ef01d3dcda798ee0167d56fd59c057e928f979cbc2` |
| `ThirdParty/lwip/src/core/pbuf.c` | A | `2f953eb2bc5b696b2eea156386cc4f99c793859bbf65cee967653bdf3374db61` |
| `ThirdParty/lwip/src/core/raw.c` | A | `3ba4f2e5d2b61bbfbe813653c7f4e88e2542d567808d3f03be000e0876ce0392` |
| `ThirdParty/lwip/src/core/stats.c` | A | `a18b76cde437213ca9f00137bdb61adb00f6f931fe28c40c81f811a5e674caea` |
| `ThirdParty/lwip/src/core/sys.c` | A | `86e336dedec36e042aadaebe93c8be944675210841ccabf180200e82c91b0f8d` |
| `ThirdParty/lwip/src/core/tcp.c` | A | `76d701944a20dae435fb09a37046fea046ba1d996038362e37eae57157ba586f` |
| `ThirdParty/lwip/src/core/tcp_in.c` | A | `f79b20e6b123af2ed2cfc2b470fe982d0c88d1357fc5a11537bab9cd20d4b639` |
| `ThirdParty/lwip/src/core/tcp_out.c` | A | `d8d8d5a54097114904f89f8c5602c937ef3b086933f2132a557698fc65d7e4af` |
| `ThirdParty/lwip/src/core/timeouts.c` | A | `930bcfaf5b12b97f975fca7b8c2f7ab999cffa37f7c840ea91b340aa4ef62115` |
| `ThirdParty/lwip/src/core/udp.c` | A | `6454ba858cf8a2c71e4a27e0da4b1569160f923c2adce19842dbb6f90da61af7` |
| `ThirdParty/lwip/src/include/compat/posix/arpa/inet.h` | A | `8b3edc25121de40cd1c3338d5d68be93091f0713ee8a23eba9789f14d41e0f6d` |
| `ThirdParty/lwip/src/include/compat/posix/net/if.h` | A | `b1cc52bb828e7cc23f070269a60a6ea33f3fd828190b0248f4cd589f06fcab6e` |
| `ThirdParty/lwip/src/include/compat/posix/netdb.h` | A | `ec3cb99596ef6bf11b39870541bf6607a7cff6011cfef99bf5d53f2abed05948` |
| `ThirdParty/lwip/src/include/compat/posix/sys/socket.h` | A | `8b3edc25121de40cd1c3338d5d68be93091f0713ee8a23eba9789f14d41e0f6d` |
| `ThirdParty/lwip/src/include/compat/stdc/errno.h` | A | `9fdac7c52c9fe0cfdf50f96eae29c5f341a9afde5a56166d21500c656a8a0728` |
| `ThirdParty/lwip/src/include/lwip/acd.h` | A | `ac7477d81a56bedf62e3db9e502a6d9a46ddf6f8705fd420df91e9f8a2398275` |
| `ThirdParty/lwip/src/include/lwip/altcp.h` | A | `9140dba340b590f329b0d8653c71104d0509d1e7dbb6c184a99afe980474c958` |
| `ThirdParty/lwip/src/include/lwip/altcp_tcp.h` | A | `e6b325b516d9e2af49b3187e01cd324066ef2c6508a2d9c06016fc0570148d43` |
| `ThirdParty/lwip/src/include/lwip/altcp_tls.h` | A | `cf34454f5e63c8f766b0653ffe492bebf763ee767cacfa7277ee84336a9ac55d` |
| `ThirdParty/lwip/src/include/lwip/api.h` | A | `39a93870e9151ab0a4a70c007c931cf3b642b0704eee43aa662aba9cb9d14f4a` |
| `ThirdParty/lwip/src/include/lwip/apps/FILES` | A | `1baacff539b72c79be4fb5491be4963f0103557286405b3b4b4dd3396bdb0196` |
| `ThirdParty/lwip/src/include/lwip/apps/altcp_proxyconnect.h` | A | `c4b47d012ce46a6aa25d4038ecfe0844b0f3cdfe40e6234d622de298aa48ab13` |
| `ThirdParty/lwip/src/include/lwip/apps/altcp_tls_mbedtls_opts.h` | A | `7fb4fef6a302f23316bad885be4d108a9227377c00948df5be82c9a49fefb0b9` |
| `ThirdParty/lwip/src/include/lwip/apps/fs.h` | A | `7b262fbde86e0217750e1254db7fe2660f7d79f11a9c7cc4b039d75870582bfe` |
| `ThirdParty/lwip/src/include/lwip/apps/http_client.h` | A | `ff927c68dd58bb9eeeb99f407b72849dc0da7d39253dd601707269d478a3ad86` |
| `ThirdParty/lwip/src/include/lwip/apps/httpd.h` | A | `d9b70d5da0ad3d525cf2a2c3d18bc5403fa6d693365db583dd64b3de94d60087` |
| `ThirdParty/lwip/src/include/lwip/apps/httpd_opts.h` | A | `d7dec61f4a8f4856504f21734290396588116ec09c8fe1ff9f89ec8ba2510cb9` |
| `ThirdParty/lwip/src/include/lwip/apps/lwiperf.h` | A | `894124ebd57d7aa493072e19981781a642d6d7f0ebdd58af5f792dfde20d101e` |
| `ThirdParty/lwip/src/include/lwip/apps/mdns.h` | A | `359d459f2d0a4d00eab082d28699478bfb175bd015ecd00a7b601f3494a5d0ca` |
| `ThirdParty/lwip/src/include/lwip/apps/mdns_domain.h` | A | `6fd124cb463e07bf6ee81aa816db0cc86204c739f57e98be2f31691fea9bc456` |
| `ThirdParty/lwip/src/include/lwip/apps/mdns_opts.h` | A | `f98772a9ec77cb8ff02853f77d2fa9538d7f4e96561ee5a64a1e39b36952383b` |
| `ThirdParty/lwip/src/include/lwip/apps/mdns_out.h` | A | `2bff804ddd536e3b1daa97d6322a5279aac56288851de1f277c9c131f16dc365` |
| `ThirdParty/lwip/src/include/lwip/apps/mdns_priv.h` | A | `46167eba46afba0bc2ecede799441e1f6916e6dd864f2a4ecb75a90ba6474e4d` |
| `ThirdParty/lwip/src/include/lwip/apps/mqtt.h` | A | `f7732e962845c1870905d6c6e2cf589cf646b86f82ab3e88bf0bbe31e2de55ee` |
| `ThirdParty/lwip/src/include/lwip/apps/mqtt_opts.h` | A | `b8bb920a04472488f3fa1371cbb9c934bfead7cc8ba7f06316da4bdb2e354feb` |
| `ThirdParty/lwip/src/include/lwip/apps/mqtt_priv.h` | A | `e4903b34c12c941650045977e2629d41b1ca8407e48dc28d9ba36382825bb2d9` |
| `ThirdParty/lwip/src/include/lwip/apps/netbiosns.h` | A | `438a8e5cb80794959e0ebb0989a8d0615dc8d2d737fa97c231b10d4040e8f715` |
| `ThirdParty/lwip/src/include/lwip/apps/netbiosns_opts.h` | A | `6d83f549e1ce36325382c0a776bddb1b66fc1d3cb1cd573aa92eb2cc719ac313` |
| `ThirdParty/lwip/src/include/lwip/apps/smtp.h` | A | `61d670c0c914cc4d39f6c9e4661a1ac5e2b3cdfc45bb972b35cbf7ad3ea3d569` |
| `ThirdParty/lwip/src/include/lwip/apps/smtp_opts.h` | A | `6f3e0517c42b198078615074a72d8d158304264c8fa56a1dea79636bdd1898be` |
| `ThirdParty/lwip/src/include/lwip/apps/snmp.h` | A | `5fd93bca18a358edc4771ec850278d1615c1b6869d30bd51d6bddaa37fefaae9` |
| `ThirdParty/lwip/src/include/lwip/apps/snmp_core.h` | A | `226888829e92f37f5e34e04f8472c2bc00f16817f41253288b7746eb1afeeb7a` |
| `ThirdParty/lwip/src/include/lwip/apps/snmp_mib2.h` | A | `6f40a24aedc34c24f13d4e4dba0fc49237bc692ee30e2a2d43b6bbe9446087b0` |
| `ThirdParty/lwip/src/include/lwip/apps/snmp_opts.h` | A | `fcd7d37a9418f6b25fc367ad1252c193a62915099b5bbc9f6693f0526d915bd4` |
| `ThirdParty/lwip/src/include/lwip/apps/snmp_scalar.h` | A | `f88ed96f2010bb383af723c50f8e0b93a9a5d566599ef0f35c11102124805c09` |
| `ThirdParty/lwip/src/include/lwip/apps/snmp_snmpv2_framework.h` | A | `8397074e6d74aceb6430e077537eff4330f6c712d00647a13f2832093a7f9eeb` |
| `ThirdParty/lwip/src/include/lwip/apps/snmp_snmpv2_usm.h` | A | `ddd777bac19a3f0c6823854f121e52e1c16a9f788540e1f172920b45a01713bc` |
| `ThirdParty/lwip/src/include/lwip/apps/snmp_table.h` | A | `1d0ef0508b2a00f55e6a90c27d484e526a2db5cde41c13b2aafcc6f2c8d7e25b` |
| `ThirdParty/lwip/src/include/lwip/apps/snmp_threadsync.h` | A | `730f06bbad7d1fc61cf30fb43f27c4b90c6da50685630563c2f9b1763576f74b` |
| `ThirdParty/lwip/src/include/lwip/apps/snmpv3.h` | A | `7d1be4c7469ae8108d3657433f965c8884e66475178fee2a474fbbf01aee3fe0` |
| `ThirdParty/lwip/src/include/lwip/apps/sntp.h` | A | `c7b56e4653387585d4d5073c1917f93114027ccae13ef842880441477b471653` |
| `ThirdParty/lwip/src/include/lwip/apps/sntp_opts.h` | A | `368b754a6fb6ddfaa050df58f0db975937ca49b49803cd647baee8cdd295c0d3` |
| `ThirdParty/lwip/src/include/lwip/apps/tftp_client.h` | A | `afe8265f9b7c7746c5bf86b5a739e1eae6c064c7af7e116959a7b52c66064ed3` |
| `ThirdParty/lwip/src/include/lwip/apps/tftp_common.h` | A | `76b2fb20cbe1212c6e691e9216ced22cc959f602ce76e0fed06dd3c474fb6f31` |
| `ThirdParty/lwip/src/include/lwip/apps/tftp_opts.h` | A | `185e13e074f0ca14271e187fe15fbe8411de355d55ec6cd4fbb5b271776f8479` |
| `ThirdParty/lwip/src/include/lwip/apps/tftp_server.h` | A | `627e19deb28320005781f9052d090aa6fc7d5785ccb0a4315c50beee4180d0c8` |
| `ThirdParty/lwip/src/include/lwip/arch.h` | A | `9801c4638064a3f7f27a90ed4b01867fa65128c67303d40536867dad1ad03f78` |
| `ThirdParty/lwip/src/include/lwip/autoip.h` | A | `d7b0a366fc1442033df3e7247fff0cf28851c1ef7ad6539ac2728fb5f483f707` |
| `ThirdParty/lwip/src/include/lwip/debug.h` | A | `1f3545fc48dec531f2dff50fffa1094bd4bdd0fca5bb96e32f82c559e33a4fce` |
| `ThirdParty/lwip/src/include/lwip/def.h` | A | `224152c2266e14b418ee0e7e1704df9c103011630240548221a91cf6aff64d90` |
| `ThirdParty/lwip/src/include/lwip/dhcp.h` | A | `babfa093330aa0b8039badc8c373f11dda5dd8f0e94c55e4440a6643b9996f7e` |
| `ThirdParty/lwip/src/include/lwip/dhcp6.h` | A | `dbac3f610e3e76547691af73a667bd5fd6564a7fbfa5ac382ef77604938d4afa` |
| `ThirdParty/lwip/src/include/lwip/dns.h` | A | `962c462c90afd41ed010b961f539c11b2baba3e8a6bfe584f331a5e4d43c1b05` |
| `ThirdParty/lwip/src/include/lwip/err.h` | A | `af26b573fc5c6a31877fdcde35e15382ac0c8b01f35af3f5a4429f9cf5dd323d` |
| `ThirdParty/lwip/src/include/lwip/errno.h` | A | `79dc6e03887ccf301e01a5129d1a732e21fb05308a8e38f04ada44e0928c075a` |
| `ThirdParty/lwip/src/include/lwip/etharp.h` | A | `bd50bec728d92dbd790a1504e52f42e4e1bdd018380c2b116f0dd8d3ed44e3f9` |
| `ThirdParty/lwip/src/include/lwip/ethip6.h` | A | `7a7e744ae373a720261be3651adaa0f35ff00ebb1bcf38e5330e371ddfd162b7` |
| `ThirdParty/lwip/src/include/lwip/icmp.h` | A | `84f63c9fbc6f6d66ef437f834279c25c20bfa78834eb0ee347c70377f7f8d8c8` |
| `ThirdParty/lwip/src/include/lwip/icmp6.h` | A | `f790cd444ecbe2e605b2f1a1deab3e6e9662ba6e87fd47b401912c5a118ee836` |
| `ThirdParty/lwip/src/include/lwip/if_api.h` | A | `6f6945cccbf0721180ddc7ff589d9f7b47f825ce62ae8b3cf6c186f5d2750822` |
| `ThirdParty/lwip/src/include/lwip/igmp.h` | A | `abf5ff1e19ec61690b6e8d55c8ee11afd1556b77c8b0fc452d5eb490810cc27f` |
| `ThirdParty/lwip/src/include/lwip/inet.h` | A | `27abe1e75d1d8a1901875360ac4444199ff0193bc8f83368c182c08c0240db36` |
| `ThirdParty/lwip/src/include/lwip/inet_chksum.h` | A | `df6720f78e47afde2315d6a9dee1bb5b26f76692ce3e040c574409493435c933` |
| `ThirdParty/lwip/src/include/lwip/init.h` | A | `b5ab1373f83c2ead8413d681351d1275ce6c6375c25e2bc555c4098d2d9a5307` |
| `ThirdParty/lwip/src/include/lwip/init.h.cmake.in` | A | `38df819f1ae753f240e9adb27398c14d6cf3e2e9065547a8ceb7694a9d132216` |
| `ThirdParty/lwip/src/include/lwip/ip.h` | A | `dc040fd513b7fff5de699e235e2a09623f2a80d813c09ae91f9c6af067f756e8` |
| `ThirdParty/lwip/src/include/lwip/ip4.h` | A | `188a62765c765fb07cda26a695f17c9c1674c0da7539c71e4d8f79b3f6f6ba21` |
| `ThirdParty/lwip/src/include/lwip/ip4_addr.h` | A | `58f6c9a179e8719fb91f2b76b489be45e05365c3958dbba55f00a4d134adf535` |
| `ThirdParty/lwip/src/include/lwip/ip4_frag.h` | A | `8b0bb67655cba6da8cddc360e655c711553ad35e6306dbae618637e80be9911c` |
| `ThirdParty/lwip/src/include/lwip/ip6.h` | A | `7681c2948f700aa565c387ca20654f7322991ca15de7fd4e8f342a8ce44abe57` |
| `ThirdParty/lwip/src/include/lwip/ip6_addr.h` | A | `9dea395e61fdcc6676afdfd322838c185cb87d8b38c39b0ad0b83b206f300c00` |
| `ThirdParty/lwip/src/include/lwip/ip6_frag.h` | A | `3ab1bdb9220a3c87c8187fb26b1150cd03c4401b0a0c6db2ea4a22674141dd3b` |
| `ThirdParty/lwip/src/include/lwip/ip6_zone.h` | A | `4b1dfc44be4c4c138ac41d17fdfc88712fab42557c899193e46bc4e6972e4641` |
| `ThirdParty/lwip/src/include/lwip/ip_addr.h` | A | `90e9886f4fc5e96058d19d3504415d52ee37d8ebd7d29aeede3435f247cb4146` |
| `ThirdParty/lwip/src/include/lwip/mem.h` | A | `6a3403dd83cc564cdb1b2f712baf925b522fe2755ccebef3dc17ffd3c19319c6` |
| `ThirdParty/lwip/src/include/lwip/memp.h` | A | `79dfd019219330cf08deb1360483eb7d1da7a1a7a304034ef65ad52feefba1ef` |
| `ThirdParty/lwip/src/include/lwip/mld6.h` | A | `026348d23012aa1c2210ae53f2a5ddf3a273cf004ef597a1861266a01d4ca86e` |
| `ThirdParty/lwip/src/include/lwip/nd6.h` | A | `79fa57b4bded6763d38f5e4fa56aa2fac8117bf76ffc69869e05357af88951d6` |
| `ThirdParty/lwip/src/include/lwip/netbuf.h` | A | `1aa92014d8919c5073b5123c92881e00b0c507ca485667ccdebbf31afa214ff3` |
| `ThirdParty/lwip/src/include/lwip/netdb.h` | A | `582518497fefd57cd1d227947965c71b1dc16846add471af0fddfbb461c7aca0` |
| `ThirdParty/lwip/src/include/lwip/netif.h` | A | `6e958aa1bd23b7381c09a873f7af919323f87ec50a2d3055a46f75275c2a121b` |
| `ThirdParty/lwip/src/include/lwip/netifapi.h` | A | `2c087eac81246ac74e3ba2c3922de0612890587f0cca7c1360f379a57ab45518` |
| `ThirdParty/lwip/src/include/lwip/opt.h` | A | `d750b825d4e399eca387bdeb98a78dc96267095eb8f15cdb39e4e88d23c14360` |
| `ThirdParty/lwip/src/include/lwip/pbuf.h` | A | `0b84e49877d81241874c101d24aa6fd815e6e78407f0894f88af371e04437196` |
| `ThirdParty/lwip/src/include/lwip/priv/altcp_priv.h` | A | `8b1c271129eea8f8d125ee8e653e143d5099683c2fddb9bc64524fcfdadcabd1` |
| `ThirdParty/lwip/src/include/lwip/priv/api_msg.h` | A | `e2458063868f0813bc26f41709bbf78d994760e72667b646b88f15e16e235f48` |
| `ThirdParty/lwip/src/include/lwip/priv/mem_priv.h` | A | `c90c9b64c8ea95c05d5b8b10d706acb53b6cc124166e8dd85b397698679f7920` |
| `ThirdParty/lwip/src/include/lwip/priv/memp_priv.h` | A | `37aff2894bbe25f1888e43b96be80f4c1a43a24867c0fc9aceb4093328682937` |
| `ThirdParty/lwip/src/include/lwip/priv/memp_std.h` | A | `86cdf1d80f2716a07011dc763e5fa614cd2b555382cb7d6750176116def67a0f` |
| `ThirdParty/lwip/src/include/lwip/priv/nd6_priv.h` | A | `0f8b44f4163523c10c2085a8b9393b87e81d054c9a40cf0887be2885d8b2fa35` |
| `ThirdParty/lwip/src/include/lwip/priv/raw_priv.h` | A | `0b2b019a55fab8eed89d668f13402778835117fe472464046472cd04b93c2bb2` |
| `ThirdParty/lwip/src/include/lwip/priv/sockets_priv.h` | A | `2efcf39c42b1a7055628461915d42521a4df3cb285b6f5635a5c6a961aff4f93` |
| `ThirdParty/lwip/src/include/lwip/priv/tcp_priv.h` | A | `07df02da365d83e5a488b4cf9e61d8319132d11b6830a7fe6b04c2912fd3d4c9` |
| `ThirdParty/lwip/src/include/lwip/priv/tcpip_priv.h` | A | `13fb2e7159ebcafc4ddda4961a9d70b2f8182f9e201aa990cb9148d8897bf598` |
| `ThirdParty/lwip/src/include/lwip/prot/acd.h` | A | `3d5d347182390f367afd107322bdbc2b4997806cd0bc83a7ccc5579248e956a5` |
| `ThirdParty/lwip/src/include/lwip/prot/autoip.h` | A | `a0b78c818f6642e68c1d9c0b5c3ad12fc6595b66ac5ae41724c52decc6de760c` |
| `ThirdParty/lwip/src/include/lwip/prot/dhcp.h` | A | `bc74edb6abff7b5182e04e2e588292401ecba3875bb6673156b026a5c391dbc4` |
| `ThirdParty/lwip/src/include/lwip/prot/dhcp6.h` | A | `72c645a6153694229ca535f044af2d1520ebc7860baa98121747218a08c2b74b` |
| `ThirdParty/lwip/src/include/lwip/prot/dns.h` | A | `34049c0f7f489aaec12d0589dc51ecfb24408dba422f605d8deb207c44d02b8f` |
| `ThirdParty/lwip/src/include/lwip/prot/etharp.h` | A | `55164c0d047f1279982fef9681491c8811f8482976aff7fab9b63a9a589ded76` |
| `ThirdParty/lwip/src/include/lwip/prot/ethernet.h` | A | `0d8dab96e78a88835525ef03299666e7007434874a6b63c0206aee499c7e3ad9` |
| `ThirdParty/lwip/src/include/lwip/prot/iana.h` | A | `745c2d70a5d4839e3df5a34f7e37b83bcc7fe58f39eba1d2f5e238242d74c878` |
| `ThirdParty/lwip/src/include/lwip/prot/icmp.h` | A | `5acac93c34363f3ca07f3f14c8861f09cf822096e6654941a307f1c78914cf5c` |
| `ThirdParty/lwip/src/include/lwip/prot/icmp6.h` | A | `a3fdc254460b9e2c45cbfb1ad2402c055b34b907a09fb5337a0f26e068302074` |
| `ThirdParty/lwip/src/include/lwip/prot/ieee.h` | A | `ec85a505aba178178743b34429f463a41ac43d3750d63901c7e1273dcd0a2ba6` |
| `ThirdParty/lwip/src/include/lwip/prot/igmp.h` | A | `9adb3a0b03feff302b057020aa860fd958f6ef4528225014c104bd4175ebdff7` |
| `ThirdParty/lwip/src/include/lwip/prot/ip.h` | A | `eb5371e5ac58467253d813bc58726e317f91abadb10336497de0d64645ec01cd` |
| `ThirdParty/lwip/src/include/lwip/prot/ip4.h` | A | `033570c0b7657f5475959f7b74d9e23c6f8e81498495d5b23d8c2eeb0640d7a7` |
| `ThirdParty/lwip/src/include/lwip/prot/ip6.h` | A | `c0514e97f153f2e5cf514e6f1f4350fd2cbcb7073ebc05495b436c638bd32109` |
| `ThirdParty/lwip/src/include/lwip/prot/mld6.h` | A | `9601cee67b48c4b7cadb75caf3d83c05f5409d367341af70af7e7e4f46f173f8` |
| `ThirdParty/lwip/src/include/lwip/prot/nd6.h` | A | `20f5b3bf8edd5be9b6241df2a5448a7ed4f08ae35714ac7c36383efbba012edf` |
| `ThirdParty/lwip/src/include/lwip/prot/tcp.h` | A | `db67bb5ea0517a8cd9e30ebf655743f69ce05e77ca6e4a113e8c60e69bd7c48a` |
| `ThirdParty/lwip/src/include/lwip/prot/udp.h` | A | `b56daa8ff1e8e52cdd4f720297f07af2a96feea254db86768e20e157d7ce2784` |
| `ThirdParty/lwip/src/include/lwip/raw.h` | A | `e9efc60e31f2ff39a98b1367968ac724fc91ecdc115a74fc44813b761f02caf7` |
| `ThirdParty/lwip/src/include/lwip/sio.h` | A | `d5b13bb9fe2010b215d0c8b9453890b564c12b58471968bcd099563b02469d34` |
| `ThirdParty/lwip/src/include/lwip/snmp.h` | A | `6cdfd8137209605ed6623ba081d37cc291840d85b40fb5120eaa6d93b83dd1a7` |
| `ThirdParty/lwip/src/include/lwip/sockets.h` | A | `cd8af60d7acd3158103cd2b141884cecea79d4011daaa6c9e3f987bb21f8ad84` |
| `ThirdParty/lwip/src/include/lwip/stats.h` | A | `02d5512b59cce1c006388c6535134dd7f84e866ecca5f72bc632fb0718634b9f` |
| `ThirdParty/lwip/src/include/lwip/sys.h` | A | `3455bc027fd97de759f962f664c6084242f08dd80e5c65834cc05aa0a0802e8e` |
| `ThirdParty/lwip/src/include/lwip/tcp.h` | A | `eb514477b21ed78dd4d527f4aea3bed5585200e285b85c666689b9c43b77a89a` |
| `ThirdParty/lwip/src/include/lwip/tcpbase.h` | A | `cf4b048f3bc228ab364cde15eb6be5eca961fab09036c699c2c4b1437ab90aff` |
| `ThirdParty/lwip/src/include/lwip/tcpip.h` | A | `c772dbff8e46a86ffa65ec62e5b304e75525b6bcfef94917fb7de1045449f603` |
| `ThirdParty/lwip/src/include/lwip/timeouts.h` | A | `a383b43e3ba021d06ff3791d223db46cb3385e8dcdfcec0221ef2a006243c022` |
| `ThirdParty/lwip/src/include/lwip/udp.h` | A | `f9783bca6b68b10c229185559e0ae7e79bb793e1d6c244c7b26408516187f1f8` |
| `ThirdParty/lwip/src/include/netif/bridgeif.h` | A | `39d409d880187e2a7b372ddae2b1cfc004b88a0dd786dbe9070945420b8e42c8` |
| `ThirdParty/lwip/src/include/netif/bridgeif_opts.h` | A | `bc6e5f0677c621a5a8adb315e1cdb06210e1391efea6d308684103fd38edfe66` |
| `ThirdParty/lwip/src/include/netif/etharp.h` | A | `2e1ab81eced65420cdee5940d2e547cae7b0fa70088f452692363676ecfc66dc` |
| `ThirdParty/lwip/src/include/netif/ethernet.h` | A | `1dd88263e583593e47f7c891680d67838287160551b8c06562c9feca1ddee443` |
| `ThirdParty/lwip/src/include/netif/ieee802154.h` | A | `02f21d8b3e143fa77d8fa3f0d3db9ac1683507436ab441a61d5012ddb6037699` |
| `ThirdParty/lwip/src/include/netif/lowpan6.h` | A | `538ac2429cedf9193b6538998f3ba5bdd003fbf0840fd03b46d4ad5bcfaa4c20` |
| `ThirdParty/lwip/src/include/netif/lowpan6_ble.h` | A | `5c40e2a9640810cebaa8a0e501913cae093368da21f1226e9476b078f34f247f` |
| `ThirdParty/lwip/src/include/netif/lowpan6_common.h` | A | `eed0a8f45ea6e62ba4238d6bc139a1bef5fe625ec7527b52856fbf885c12f8ba` |
| `ThirdParty/lwip/src/include/netif/lowpan6_opts.h` | A | `fc57628292ff0ccece9770a9c101b992f350c55088af2bb364246fbcf6f3f024` |
| `ThirdParty/lwip/src/include/netif/ppp/ccp.h` | A | `b6e681ffe6855a6772c6d0a9077f144676c30db0c9ec0ea461e816f7647d6d43` |
| `ThirdParty/lwip/src/include/netif/ppp/chap-md5.h` | A | `f67cd93664262575ded862c17bac7c1003e2eb690224b89ba2b0cdd221c2f725` |
| `ThirdParty/lwip/src/include/netif/ppp/chap-new.h` | A | `f7bfb4e194fedcd1e6d499320826ecca7f14add5170c8fb7d4832b8e831bc2ac` |
| `ThirdParty/lwip/src/include/netif/ppp/chap_ms.h` | A | `77316bd6366248a0d0715e19e231667c1564f3ef081dc3ba839cd673a5d4984e` |
| `ThirdParty/lwip/src/include/netif/ppp/eap.h` | A | `1f52215c54298f1b93049cda01f2a9a6dfd254f52b5ba4507bcf755fee16a2c1` |
| `ThirdParty/lwip/src/include/netif/ppp/ecp.h` | A | `4936fccc29a900ced5b67906f97f192ea634642b6a003605dc1cb40d65d011f6` |
| `ThirdParty/lwip/src/include/netif/ppp/eui64.h` | A | `fc79081c31fd7333b0e2b3cf61c870727a3b066d82482c894b02c81cdbf464c7` |
| `ThirdParty/lwip/src/include/netif/ppp/fsm.h` | A | `8751104f5cdeb3ace720744016431ee2d704983e8a94de7add0830e63dfdef0e` |
| `ThirdParty/lwip/src/include/netif/ppp/ipcp.h` | A | `60bb47d15951954c865393be49b64f6daecc966f7146aeee187530a111d9008a` |
| `ThirdParty/lwip/src/include/netif/ppp/ipv6cp.h` | A | `69de1cc233f9ec05312a6cd4d5b558d91d04e39626ad6f9e0fbc4ee61a5709d0` |
| `ThirdParty/lwip/src/include/netif/ppp/lcp.h` | A | `0278457347c50aeaa4636124d0265fb8064511f461de2b3ff7fa51e3dacb0345` |
| `ThirdParty/lwip/src/include/netif/ppp/magic.h` | A | `44881d887c9d1cb351115eabdb54e276fcbaf7e631ef310ef59195b299e5fc2a` |
| `ThirdParty/lwip/src/include/netif/ppp/mppe.h` | A | `8dd28c994f67ca45b11586ecc195fabedd5d51efa0bd99872336d82886477c9f` |
| `ThirdParty/lwip/src/include/netif/ppp/polarssl/arc4.h` | A | `970bc9075bf7aef36f4a225ba8a3dcb89c16a1948016f3521ca4a7609b7ba284` |
| `ThirdParty/lwip/src/include/netif/ppp/polarssl/des.h` | A | `f0a3ea812ead16f7d8fba08115429b5bd7deed1d9ffc6dddf66ec44b1d95ef0a` |
| `ThirdParty/lwip/src/include/netif/ppp/polarssl/md4.h` | A | `d1982ff627c1176d03c60fa8ae307af09626a2655e08525a146019276edb9058` |
| `ThirdParty/lwip/src/include/netif/ppp/polarssl/md5.h` | A | `1962ff0d88f8a7efbb6c8592eb13154129cfc7012c8cc22be7981df35e3c8ba4` |
| `ThirdParty/lwip/src/include/netif/ppp/polarssl/sha1.h` | A | `2951ad6ae5b5797112ae1899cd814536c445334bf59cbd91bf5414db0613980d` |
| `ThirdParty/lwip/src/include/netif/ppp/ppp.h` | A | `980aca3ab5ad5e5d90922728b1e0779f53fc747bcd1e47b7e2cf0c63e1d17863` |
| `ThirdParty/lwip/src/include/netif/ppp/ppp_impl.h` | A | `6470c520bf42767fdb850ce6028e494ea67ed12258499c3f7c4eb86d58d2998e` |
| `ThirdParty/lwip/src/include/netif/ppp/ppp_opts.h` | A | `4a3507a0cc400a05592d15252ac6513044f1e514be26ba6502fe0b055daa2bc8` |
| `ThirdParty/lwip/src/include/netif/ppp/pppapi.h` | A | `f1520293792605ad0f0c78c93a5907d478affbebea8d6be1b0f8a8bdc9c4b427` |
| `ThirdParty/lwip/src/include/netif/ppp/pppcrypt.h` | A | `954943c6c1286c707c0f1182428eb514dc8cf87a704a4e8f26a926553f260d58` |
| `ThirdParty/lwip/src/include/netif/ppp/pppdebug.h` | A | `fab025981023c13721fac50978c5416ce2c9a0f40db200ef78ce4cd36d3b9b63` |
| `ThirdParty/lwip/src/include/netif/ppp/pppoe.h` | A | `0288d2c8921899c66d0c5f4be01d3173eba6d68473b1af0a8d2e21220ea58238` |
| `ThirdParty/lwip/src/include/netif/ppp/pppol2tp.h` | A | `ae9a819aaf816ae4ff25c35bddaf7c10654a54b95451b247fd5d2824229d3cf7` |
| `ThirdParty/lwip/src/include/netif/ppp/pppos.h` | A | `afaafbc40596ccc0511cf3352deec609f5a114e181cfeb3eb804525abecf49e3` |
| `ThirdParty/lwip/src/include/netif/ppp/upap.h` | A | `7cf555545ed20e7d7897ed935c6333e77d629b1862e4e2136df87ebebfcb3907` |
| `ThirdParty/lwip/src/include/netif/ppp/vj.h` | A | `9fc361a36a938d2044d9449bd82d4f3c36e3145a1585596b64fe10b6cb1d13cd` |
| `ThirdParty/lwip/src/include/netif/slipif.h` | A | `f58cc6842251be4358904b2475021fc2da592de3756fbb358b615b0173efd791` |
| `ThirdParty/lwip/src/include/netif/zepif.h` | A | `7b3a4c9094483c14eb3c4da651874aca325e3927fde02eb28e226040deef4714` |
| `ThirdParty/lwip/src/netif/ethernet.c` | A | `7c493427956150ca9e97decd87784df0d2adb0f1504fa262b7e732bee1892eaf` |

## 启用策略、隔离与审核状态

NetworkTask正式登记，启动阶段只准备软件服务与静态资源；默认不启动MAC/DMA、DHCP、HTTP或UDP Video。上层Control必须经过Supervisor显式提交合法配置和START；HTTP与UDP Video互斥，NetworkTask唯一执行lwIP。Supervisor正式入口保留在产品链接中，不引用验收专用ControlTask。

`INTEGRATION_AUDIT`的保护模块、官方字节、允许清单、测试隔离和仅Supervisor发资源命令等静态核对不等于最终完整构建或实板PASS。正式CM7 JPEG/Raw、CM4、九独立目标和最终软件矩阵须以新运行目录的真实记录及SHA清单为准。本表不提前标记尚未完成构建通过。

本轮状态目标仅为 `M1_READY_FOR_REVIEW`；仍需独立审核与用户源码检查，不是 `READY_FOR_MERGE`。本清单不授权PR、合并main或烧录。
