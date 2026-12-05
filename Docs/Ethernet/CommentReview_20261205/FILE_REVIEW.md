# 逐文件注释整改

基线：`85353f47c2ded5f393ef2f3c9b7eeb5128d6b6eb`。全部改动仅注释，表中计数只是审查辅助，不作为质量门槛。

| 文件 | 注释数（前→后） | 有效记号数 | Token/指令 | 最终SHA-256 |
|---|---:|---:|---|---|
| `CM7/ApplicationV3/Core/app_messages.c` | 21 → 26 | 851 | PASS | `92cdd65f53dedc10fc3faf8baa7fa1427f9fb0f76f7c5a1b9cb7f42d2d951044` |
| `CM7/ApplicationV3/Core/app_messages.h` | 20 → 21 | 144 | PASS | `9f2e218922b409943d75ea5165d71105115521d98af6e44c9f24e03c67d2bd27` |
| `CM7/ApplicationV3/Core/app_services.c` | 41 → 42 | 1097 | PASS | `7e08a7b83b6b2935df519c0c11b3099a0bf74e47446f9a72f35b29ac9247f678` |
| `CM7/ApplicationV3/Runtime/queue_pool.c` | 54 → 54 | 1472 | PASS | `5e9fc1aec272b07506e4908fa4f479de29e2e32d02286492d5658ae915ff8961` |
| `CM7/ApplicationV3/Runtime/service_mailbox.c` | 16 → 29 | 1608 | PASS | `e9f15b56da1c06ba67df609e52dbdabddea087ec0be475ea2203e314b1176ba2` |
| `CM7/ApplicationV3/Runtime/service_mailbox.h` | 35 → 40 | 283 | PASS | `a6fdfc04b9f9c2f3ed56e4cbade26ecfd6b313050c8d589639782256b3c4edca` |
| `CM7/ApplicationV3/Services/Camera/camera_service.c` | 79 → 83 | 3226 | PASS | `203b50e8a49c51f668b43c179874e39e3923deab9efeab757cc3392982356e52` |
| `CM7/ApplicationV3/Services/Network/network_frames.c` | 11 → 62 | 1638 | PASS | `7eee88116cd8286ba3cb60b183c66d3b8d1652bda75db29340d2babe38bfcb2a` |
| `CM7/ApplicationV3/Services/Network/network_frames.h` | 22 → 25 | 139 | PASS | `fcdaf366a39b52988c63511bec0bea2388d267976543411ceb0763ad55f33eaf` |
| `CM7/ApplicationV3/Services/Network/network_service.c` | 40 → 108 | 4339 | PASS | `e7645f870e58591f5b34464e1c6009e917d6f36a20e173fa7f6873db6140f2fe` |
| `CM7/ApplicationV3/Services/Network/network_service.h` | 64 → 66 | 266 | PASS | `db832930870aacf2f9b3809f8db81aef0c52821b9e07d8056972b8533090ac0b` |
| `CM7/ApplicationV3/Tasks/service_tasks.c` | 66 → 67 | 2509 | PASS | `66b7ba6593aebcb2388147f41f66ce86cbb8e366012ba5b841464c8c7bc4973f` |
| `CM7/ApplicationV3/Tasks/supervisor.h` | 21 → 21 | 104 | PASS | `726754462eaf985106ac74c1652b031d51b027d0fdcf7ff0d639b5d6f86f52ec` |
| `CM7/Core/Src/main.c` | 97 → 97 | 837 | PASS | `1d2ec8e6e5c3ee204f3c571e0e05f8983d4472af936965273d6ae41d5d2e8b24` |
| `CM7/Service/Ethernet/eth_http.c` | 9 → 42 | 2517 | PASS | `5e9dbc5be9d9dc3a7b21447d8598faea7b29ea7514b3f2bebf789d1c19467844` |
| `CM7/Service/Ethernet/eth_http.h` | 13 → 30 | 163 | PASS | `db312624e941025e0fc67d431117b8b415f1589129a6437ced69b50bedff47e0` |
| `CM7/Service/Ethernet/eth_jpeg_copy.c` | 0 → 10 | 530 | PASS | `e881721a41ec97c35e2db7e7c06c18c145e2a873994cf93650b7db87d7b018c5` |
| `CM7/Service/Ethernet/eth_jpeg_copy.h` | 8 → 8 | 73 | PASS | `08fe8dfb0c264fdc245149ecfa7405f9271c2ea5afca1141cc26c87fcf1cde11` |
| `CM7/Service/Ethernet/eth_mjpeg.c` | 5 → 25 | 1103 | PASS | `345910c3762297032204d4883edf8490276532ebdb6b5c96625c6a253eb52c81` |
| `CM7/Service/Ethernet/eth_mjpeg.h` | 19 → 44 | 294 | PASS | `970ca403e3eecec3c68ed39a33c7277222e6ffd0987a2d871de791b18ea245b3` |
| `CM7/Service/Ethernet/eth_udp_video.c` | 6 → 34 | 1428 | PASS | `88cc96fc62289025aa4a82d663246ed2899efcab9c0cc6a39cd5e827823d9e61` |
| `CM7/Service/Ethernet/eth_udp_video.h` | 29 → 33 | 222 | PASS | `5017c64d0162d5fde526e8ac8b22abfbc46f3d614ae01361f06e4296756198c8` |
| `Common/Inc/runtime_event.h` | 6 → 7 | 154 | PASS | `20e4073b5f0222ced48233c4151aff245ebfd115003c01b1d30f4baae6a73979` |
| `Platform/Ethernet/arch/bpstruct.h` | 1 → 1 | 8 | PASS | `c44f8ba9a3f99a2275f6cf891df222188e542a67ddfe985f3043c5bac4aa59ff` |
| `Platform/Ethernet/arch/cc.h` | 1 → 3 | 81 | PASS | `fd2ad32d10dfc7f333a92dc82e1953c846ee419d1ae6b4a54076db6eeff8805a` |
| `Platform/Ethernet/arch/epstruct.h` | 0 → 1 | 6 | PASS | `82e486a475d7fe9c985362558e16e213e36662fa016e6de4def50207bd42a10a` |
| `Platform/Ethernet/eth_board.h` | 3 → 3 | 14 | PASS | `a29041bfc4aedbefb2d9848e9312de78d25eafd2c9459e3bab24aa6847c4c6d0` |
| `Platform/Ethernet/eth_board_stm32h747.c` | 7 → 11 | 221 | PASS | `cbc62c98c5c6be9e4e7c837d82245f212263908f6c5b5b970c9758df0282e984` |
| `Platform/Ethernet/eth_dma.c` | 17 → 34 | 1401 | PASS | `b4fc1a7476d37dc914ec12ed61e9b01e7fb1e550ed784c1bbb37ddaec455f34a` |
| `Platform/Ethernet/eth_dma.h` | 32 → 36 | 306 | PASS | `01f591273ddce80761ea4958b898536c2b342a535e33fb7116990e2df67a24c8` |
| `Platform/Ethernet/eth_execution.c` | 0 → 4 | 125 | PASS | `40de6bbf0d44d5eb7f155799268e7549813f9ba78206e6ca6b192f7494d843f4` |
| `Platform/Ethernet/eth_execution.h` | 6 → 6 | 37 | PASS | `cf88ae36c322ece7e85a8d75f3d745096d60611472a54185ae5811b68540323c` |
| `Platform/Ethernet/eth_lwip_assert.c` | 1 → 2 | 43 | PASS | `11e003a7d5d5afa65fab16dadfc9730e82309912814e514653d8fa3024701ee5` |
| `Platform/Ethernet/eth_lwip_time.c` | 1 → 2 | 18 | PASS | `04062cba4afc887217231494ffb774fa07ca003195b35c8ece1065aa77de5916` |
| `Platform/Ethernet/eth_mac.c` | 35 → 70 | 3012 | PASS | `9397c4841bc72a99fbbb6578b055dfc1061f08eb7dfb1cb004c6a485dbf63dd6` |
| `Platform/Ethernet/eth_mac.h` | 39 → 50 | 279 | PASS | `164f9028cfba32d950006abb50ee3b6cc2a4d459e99dbba66ac8fa7870acef0e` |
| `Platform/Ethernet/eth_memory.c` | 7 → 12 | 484 | PASS | `2e6e54aab6658fdab63ab3fdc1fe079a9ad47c683dd229d6127059169a0d2700` |
| `Platform/Ethernet/eth_memory.h` | 2 → 5 | 41 | PASS | `a3cf91738385f311d06b8424ea0e437dab71b62ba8682fb8884fc0fdab4d6b40` |
| `Platform/Ethernet/eth_netif.c` | 4 → 13 | 619 | PASS | `f722bc308213e6b80df66247d3c5088078a59d7ecfc67e1c8e2da25f2ceb23e1` |
| `Platform/Ethernet/eth_netif.h` | 5 → 8 | 166 | PASS | `3dd757856fe555054daf34b18126c226cfe41f32e8a664d8a2478ade248aec4e` |
| `Platform/Ethernet/eth_network.c` | 8 → 34 | 2109 | PASS | `a2313042ebf69c97eb91da30a21a75eacb19ce1868e91fe05ec37a50a10bf905` |
| `Platform/Ethernet/eth_network.h` | 12 → 23 | 270 | PASS | `3079d73d7d8cce88c292ddab6acb70bc38f928aa08ea7d7b4627b18fcc5b44cb` |
| `Platform/Ethernet/eth_phy.c` | 10 → 15 | 398 | PASS | `b635f636801d72e38b644835f6ef3c0b8adef3bd8091e6316c244f216feef461` |
| `Platform/Ethernet/eth_phy.h` | 11 → 14 | 161 | PASS | `f414b13fb392ddc0dba6760a1eece852f0c4e79297f3c61b6c79b4c7e5a8d0a9` |
| `Platform/Ethernet/eth_tcp.c` | 11 → 50 | 3018 | PASS | `684080b577bece5d28bf74d155128e353a6d6d52ef42d91390a46c32dec6d787` |
| `Platform/Ethernet/eth_tcp.h` | 27 → 33 | 327 | PASS | `8331e87fc4e6d7a7b5b4ba48579c326e68ff9d6546a64cda5aef1d93282b3833` |
| `Platform/Ethernet/eth_transport.c` | 1 → 14 | 771 | PASS | `b1b8b1e6c1be45a7ae0d5e47e4674048938de45ba47d741e328f924015f180f9` |
| `Platform/Ethernet/eth_transport.h` | 7 → 14 | 129 | PASS | `b9e90f5e0df75eb560e82ccae75e48c9bbf856a8d0c8d2412a7b7569fcf01c9b` |
| `Platform/Ethernet/eth_types.h` | 13 → 13 | 123 | PASS | `6b3d253514da0759ff8d0a171fc06df2f3dd755c7a69d49377fc08844f80e105` |
| `Platform/Ethernet/eth_udp.c` | 0 → 11 | 623 | PASS | `b127ea30b20356cdb6f829bf512e0ba6e8305d87c1b49ac51e832fd3c11565ab` |
| `Platform/Ethernet/eth_udp.h` | 5 → 9 | 124 | PASS | `1c96cf0248899a3a624d52e033b649a53af88fd3b84973674adefa1188f0532f` |
| `Platform/Ethernet/eth_udp_tx.c` | 4 → 19 | 883 | PASS | `37a7153f5584dd6adc9a9ac4e06fe5d132530dcad82dc09497e8f7b96f31a306` |
| `Platform/Ethernet/eth_udp_tx.h` | 15 → 17 | 91 | PASS | `e18ef2a7524f72b4b0315df6f3bec5f8f14b8cb615371a955c5bc91e280f5695` |
| `Platform/Ethernet/lwipopts.h` | 2 → 9 | 305 | PASS | `efdc8a9bc8fcee0f1c12aea2017f7fd8e123cc55dd0780d5a32024c04819a775` |

本清单对应54个自写生产C/H；原官方库、CM4业务源码、生产Keil工程、Scatter及用户RTE不在修改清单。
