# QSPI Mainline Integration R1

冻结主线 `ad559e33c7bb9985be1f5d968069dd32b50ab237`；QSPI输入 `4f1ab41fa31ffe0bb219c8c9107f8f67564a94bb`。旧Q1.5-A报告与evidence目录保留原字节，新结果只写evidence_mainline_r1。最终软件状态SOFTWARE_REVIEW_READY，所有实板项目NOT_RUN。

生产BSP位于CM7/BSP/QSPI；公共API和实现逐字节继承输入，写策略仍为空。CM7通过独立bsp_qspi_hal_config.h预包含启用HAL QSPI，禁止修改共享HAL配置。仅正式工程XML新增模块组、CM7 IncludePath和preinclude；CM4没有驱动文件或QSPI宏。Keil会把新组同步给其他Target，因此CM4预置同名空组且IncludeInBuild=0，避免工具默认启用同步内容；目标的其他参数不变。

本目录的任务只在独立测试项目登记，不在正式项目登记。保留最新main既有Camera/USB/Storage/Network/Control/IPC，不插入业务测试逻辑。门闩默认0、等待BusinessReady、一次读取、失败静止、无写/擦/Recover重试。Mock检查门禁与阶段，不证明实际并发时延或硬件栈水位。

## 重现

需要ARMCC5、Keil和Python的unicorn/pyelftools。可用PYTHONPATH指向本机依赖，禁止把运行库提交Git。浅克隆需取得上述输入和历史夹具提交 `3a5c942dfd1420788102b11cc5271b188f319bf2`。

```powershell
python Tests/QspiFlashQ1/Integration/audit.py output/MainlineR1/audit02
python Tests/QspiFlashQ1/Integration/run_mock.py output/MainlineR1/mock01
python Tests/QspiFlashQ1/Integration/build.py output/MainlineR1/build02
python Tests/QspiFlashQ1/Integration/artifacts.py output/MainlineR1/build02
python Tests/QspiFlashQ1/Integration/verify_bindings.py output/MainlineR1/build02
python Tests/QspiFlashQ1/Integration/regression.py output/MainlineR1/bsp_O0 --group bsp --optimization O0
python Tests/QspiFlashQ1/Integration/regression.py output/MainlineR1/bsp_O2 --group bsp --optimization O2
python Tests/QspiFlashQ1/Integration/regression.py output/MainlineR1/v3_01 --group v3
python Tests/QspiFlashQ1/Integration/run_history.py output/MainlineR1/build02 output/MainlineR1/history01
```

输出目录必须不存在。build.py可通过--reuse-baseline复用已经完整Rebuild的三个对照，复用前强制核验项目、全部源/头文件和启用文件集合SHA完全一致，不把复用声称新编译。初次CM4误编译的build01原始FAIL保留，修正后的candidate构建在build02。

paths.py从冻结Git重命名清单更新隔离夹具路径，并从实际CM7工程读取IncludePath。QSPI原历史测试存放在3a5c942而非4f1ab41，运行器明确提取该夹具版本，再使用本轮BSP。仅30MHz/SFDP/H1历史模式在输出树重建旧条件层；生产BSP不重新引入测试include或写权限。H2 PC工具用其历史report_layout配合本次Mock导出，不依赖不存在的旧candidate02本机目录。

V3历史BoardProfiles补丁仍有旧USB路径，paths.py只在隔离副本中修正补丁路径，并保留ThirdParty/lwIP输入。没有修改旧断言或正式业务源码。--historical-only供仅补跑历史层使用。V3若复现main既有FAIL，运行器仍返回失败，报告另做前后对照，不把非零退出抹掉。

完整Rebuild产物有AXF/HEX/MAP/HTM；input_binding.json保存每次项目SHA、TargetOption、源文件/头文件SHA及实际启用文件集合。verify_bindings.py重构声明项目并逐字节检查SHA，确认编译后的输入未变化。artifacts.py检查HEX长度、校验和、EOF、地址与AXF一致，并计算内部Flash扇区；不会下载。

collect.py只收集本轮新文本证据，不覆盖旧evidence；AXF/HEX和离线审阅包保存在output。原始日志的CRLF、错误及失败均保留，不为通过空白检查重写证据。原Q1.5-A数据与本轮结果不能混称同一次执行。

本轮禁止打开原用户工程自动下载、不修改Option Bytes、不触发RAM门闩、不操作W25Q128。实际下载、板上六业务任务共存、供电/时序和数据完整性必须另行授权验收。
