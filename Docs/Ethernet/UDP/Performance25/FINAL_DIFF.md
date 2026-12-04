# 完整Diff与文件范围

代码提交78278968afafe881f8bda2584c490206ef9a191a的直接父提交为12f57ddc0f9cfac440de890ff7a78bde4f2417cf。未创建PR、合并分支或修改main；最终证据提交仅补充文档、原始软件记录及测试README说明。

## 生产文件（六项修改）

~~~text
M	CM7/ApplicationV3/Services/Camera/camera_service.c
M	CM7/ApplicationV3/Services/Network/network_frames.c
M	CM7/ApplicationV3/Services/Network/network_frames.h
M	CM7/ApplicationV3/Services/Network/network_service.c
M	CM7/Service/Ethernet/eth_udp_video.c
M	CM7/Service/Ethernet/eth_udp_video.h
~~~

## 测试文件

~~~text
A	Tests/ApplicationV3/NetworkCameraAdvance/README.md
A	Tests/ApplicationV3/NetworkCameraAdvance/camera_network_advance_test.c
A	Tests/ApplicationV3/NetworkCameraAdvance/run_tests.py
M	Tests/ApplicationV3/startup_test.c
A	Tests/Ethernet/UdpVideo/Performance25/README.md
A	Tests/Ethernet/UdpVideo/Performance25/build_candidate.py
A	Tests/Ethernet/UdpVideo/Performance25/performance_fixture.c
A	Tests/Ethernet/UdpVideo/Performance25/run_tests.py
~~~

没有生产文件新增、迁移或删除。新内部API及调用契约见对应头文件；旧NetworkService控制ABI、Mailbox布局和HTTP/MJPEG公开接口不变。旧场景113只调整错误ACK注入边界，保留并增加断言；测试源码完整差异在代码提交中可独立审查。最后的测试README修改只是说明同一H2样本用于100个事务，并如实注明旧测试触发点调整，不改变任何可执行测试内容。

完整代码补丁为Evidence/Provenance/code_commit_diff.patch，完整生产补丁为Evidence/Provenance/PRODUCTION_DIFF.patch。原始H0/H1/H2文件与旧固件没有Diff。历史FAIL结果不改写；本轮新增原始FAIL、最终PASS、基线EXPECTED_FAIL、构建中断/恢复记录和各自输入哈希。

## 构建和交付边界

原正式Keil工程、Scatter、RTE用户修改、MPU/DMA/Cache、FreeRTOS配置、CM4、USB/Storage生产文件均未修改。新构建脚本仅生成独立输出快照和验收工程，产品工程不依赖Tests。AXF/HEX/MAP/对象和Python依赖运行库保留本地output，不进入Git。原工作区新增未跟踪输出不被整仓提交。

所有报告和归档文件的大小/SHA在RUN_FILE_LIST.json、SHA256SUMS及各Evidence/ARCHIVE_INDEX中核对。归档复制均逐字节核验，Git对象再与实际文件哈希核对。最终HEAD的C/H/Python/工程输入与已验收代码7827896保持一致。
