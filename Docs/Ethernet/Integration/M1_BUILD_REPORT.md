# M1 正式构建报告

软件源码冻结提交：`8ef538de2d31295d8104bf5e6f3d9f2ef0a9aed6`。生产C/H与ed90b85相同，工程/内存配置与37d2a36相同；后续交付提交只增加文档和证据，不改变这些编译输入。

## 正式双Target工程

在独立干净clone完整Rebuild，保留正式工程的两个Target。选中目标仅替换输出/Listing目录、JPEG或Raw宏、HEX/BAT生成和日志位置；没有用删掉CM4 Target的副本代替集成验证。CM4空AfterMake命令在产品工程已按单字节修正，未改变其他有效配置。

| 正式目标 | Error | Warning | Code | RO-data | RW-data | ZI-data | 冻结输入/产物 |
|---|---:|---:|---:|---:|---:|---:|---|
| cm7_jpeg | 0 | 0 | 217790 | 6214 | 1640 | 233764 | PASS |
| cm7_raw | 0 | 0 | 217790 | 6214 | 1640 | 233764 | PASS |
| cm4 | 0 | 0 | 41578 | 20474 | 1040 | 3712 | PASS |

最终原始结果：`M1_Evidence/RawRuns/ethernet_m1_validation_20261205_02/formal/`。AXF/HEX/MAP原产物保留在 `D:/32/STM32H7/h7_mac_wk/output/ethernet_m1_validation_20261205_02/formal/`，各子目录的result.json含完整SHA。遵守仓库要求，不将新固件/对象文件提交Git。

ARMCC 5.06 update7 build960；实际有效编译单元CM7=135、CM4=50。CM7新增43单元（20自写网络C、23官方lwIP C）；CM4新增网络单元0。没有测试入口、JPEG Fixture、Mock、验收ControlTask或重复编译单元。

## 九个独立目标

| 目标 | Error | Warning | 新鲜产物/地址检查 | AXF SHA-256 |
|---|---:|---:|---|---|
| e35 | 0 | 0 | PASS | 6bebd21729f0fd129cd6571968eeeff6cd96f09d778658e04fac3675086ed541 |
| e4 | 0 | 0 | PASS | 7a42c4b37f571c8283c3ed7c29273eb2a789b36e878c42c25d90a5063d2e1e27 |
| e42 | 0 | 0 | PASS | 479ef65a31829c8f6eb48bf9b07f1420a2ef2d057a9b547f6f6bbce93d9a684a |
| e5 | 0 | 0 | PASS | cf44da89f98a882d4d7c9e70e81c71fba67114a14ee8324ad5e309fcf844dc93 |
| e6 | 0 | 0 | PASS | 13c4e128722ac8dc365645d045227f3342eb65ef97dbcb819f149dc3327b2188 |
| e7 | 0 | 0 | PASS | 8b06d2da128f91c6ef0a948abb58064633892573caee4fa840e2375db7e27961 |
| e7_v1 | 0 | 0 | PASS | 85584ab8cdd9143195a263a1fe77324205ee71fce2b6d31c08580b20c2bd1100 |
| e7_v1_axi | 0 | 0 | PASS | 5d6bde71f1e5b77416ee3d4b03fdcfe14fd6ab6ac4e37656163a19beaa514223 |
| e7_v1_qvga | 0 | 0 | PASS | 4dae08e2509a6dbf43d1f469e82ac042a3d6570046cbf98b7b4fe2d50305dc44 |

逐输入SHA、当前配置和原生结果见INDEPENDENT_BUILD_MANIFEST.json。所有DMA地址断言、CPU窗口余量和E7私有JPEG/I2C链接断言均保留。变体板型以其实际source list与camera_bsp为准；本轮没有确认实物或宣称实板PASS。

## 内存与主线比较

| 目标 | MAP ROM Bytes | RAM(RW+ZI) Bytes | 对main ROM增量 | 对main RAM增量 |
|---|---:|---:|---:|---:|
| CM7 JPEG | 224580 | 235404 | 79948 | 133148 |
| CM7 Raw | 224580 | 235404 | 79948 | 133148 |
| CM4 | 62100 | 4752 | 0 | 0 |

ROM采用MAP压缩装载数据口径，不把Program Size的未压缩RW直接相加。地址/容量/重叠、MPU源码、静态栈/TCB完整检查见M1_MEMORY_AUDIT.md；运行栈水位和寄存器读回NOT_RUN。

## 输入与历史失败

首次01的原生12类目标虽0E/0W，但采集器把新生成BAT/工程纳入源树变化，overall FAIL原样保留。修正后02从新clone重跑，正式3目标与独立9目标均overall PASS。未重写旧result.json。

干净main三个目标原生0E/0W，原采集metadata仍FAIL。只有在新鲜AXF/HEX/MAP现算SHA、生产输入逐字节对851一致、源树差异严格仅两条生成BAT后，独立接受其MAP作资源基线；不将旧metadata FAIL改为PASS。

实际编译器.d依赖在FINAL_INPUTS.json逐文件核验；三个正式目标均未消费RTE_Components.h，用户原RTE未复制入候选。所有原始日志/命令按原字节归档；旧测试合同和基线FAIL由回归报告单独列明。

## 限定格式等价

格式前变体只替换STYLE_NORMALIZATION的17个已记录输入；所有其他冻结输入SHA相同，除输出路径外生成工程配置相同。完整CM7 JPEG重建0E/0W，AXF物理Flash与HEX地址字节在各自镜像内一致、前后镜像也一致：224580字节，差异0，不填充缺失地址或ZI。详STYLE_FLASH_INPUT_BOUND.json。Raw未另建格式前变体；功能、include重排和HTTP文案变化不属于此等价声明。

未下载、复位或操作板卡。
