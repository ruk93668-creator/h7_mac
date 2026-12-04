# 修改与交付文件清单

直接父提交为29ae20f。本轮只有8个Tests文件新增或修改，全部生产源码和原Keil工程为零变更。无删除、无迁移、无历史证据改写。

## Tests

- `Tests/Ethernet/UdpVideo/Acceptance/BusyFix/BUILD_DESIGN.md`
- `Tests/Ethernet/UdpVideo/Acceptance/BusyFix/audit_completed_build.py`
- `Tests/Ethernet/UdpVideo/Acceptance/BusyFix/build_busy_fix.py`
- `Tests/Ethernet/UdpVideo/Acceptance/BusyFix/test_build_busy_fix.py`
- `Tests/Ethernet/UdpVideo/Acceptance/acceptance_controller_fixture.c`
- `Tests/Ethernet/UdpVideo/Acceptance/run_tests.py`
- `Tests/Ethernet/UdpVideo/Acceptance/udp_acceptance_controller.c`
- `Tests/Ethernet/UdpVideo/Acceptance/udp_acceptance_controller.h`

## 文档与原始证据

新增本目录的契约、代码复审、构建回归、最终汇总、保护检查、源码Diff及完整SHA清单。Evidence中实际提交195份原样证据及1份索引；每份都核对原路径/副本的SHA256。省略的生成产物、wire、依赖文件及完整callgraph均保留本地原件和索引，不强加被gitignore排除的文件。

本轮完整交付路径共214个，逐文件路径/大小/SHA见DELIVERY_FILE_LIST.json；SHA256SUMS包含除自身之外的清单。文件清单自身不自引用SHA，SHA256SUMS覆盖该清单。完整已提交Diff可由git diff 29ae20f <交付提交SHA>获取，SOURCE_DIFF.patch保存所有Tests差异。

原始主工作区未覆盖，用户RTE的SHA256保持270b61dded9e5eeb243f633224ced83b1c81bc11f38abf5bc68e9d03d072ba8d。旧固件6件及全部4909份非整改文件保护检查通过。
