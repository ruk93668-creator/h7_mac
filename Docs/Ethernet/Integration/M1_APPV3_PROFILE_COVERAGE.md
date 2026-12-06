# ApplicationV3 专项覆盖补查

## 最终执行基线与边界

新软件源冻结于 `728c652715c4037237d2b6f16e3f4838babdf4a8`，独立原样源码克隆：`output/m1_appv3_profiles_source_20261205`。本轮只执行离线ARMCC5/Cortex-M测试，没有烧录或实板操作。

默认生产258次不包含RAW UVC场景75–82及历史BoardProfiles，因此分别执行13组补充命令。最终总计 **294次：292 PASS / 2 FAIL**。其中原样生产RAW UVC16/16 PASS；12个历史私有profile使用一次性测试补丁树，共278次，276 PASS / 2 FAIL。不同树的重复用例不混为独立新增用例，不把私有补丁树PASS描述为正式生产原样源码PASS。

执行目录：`output/ethernet_m1_validation_20261205_02/appv3_profiles/context_r1/`。完整原始结果、命令和日志归档在 `M1_Evidence/AppV3Profiles/ContextR1/`。

## 原失败与必要的定位修正

最初固定 `bf5efb5602d63c9dba554b52724be38e651e0d8b` 的原始prepare在 `service_tasks.c:103` 上下文失配，原FAIL与NOT_VERIFIED快照保留在 `M1_Evidence/AppV3Profiles/`，没有覆盖。

按授权只用原始bytes替换test_only.patch的一行Supervisor定位注释。旧补丁另存 `Tests/ApplicationV3/BoardProfiles/test_only_before_m1.patch`。补丁637行以+/-开头的全部原始字节完全一致，SHA256均为 `df00a948f2926ebe109faa78999e4fbe9ba4a743ed2bd59edb09ddace4e4ba47`。没有改变任何增删逻辑、原CHECK、预期、生产C/H、Registry顺序或任务资源。没有整文件重编码，保留补丁后段历史GBK字节。审计见 `M1_Evidence/BOARD_PROFILE_CONTEXT_ADAPTATION.json`。

新提交prepare原样成功。一次性树按原补丁修改11个C/H目标并加入2个测试头，范围均是原补丁声明的文件；源clone2062项C/H/Python/patch/inc/Scatter哈希前后完全不变，未把临时树回写产品。隔离证据：`TEST_TREE_ISOLATION.json`。成功prepare没有控制台输出，记录使用实际命令退出0与注入检查，不伪造原始日志。

## 13组实际结果

| 分组 | 源码类型 | 实际运行 | PASS | FAIL |
|---|---|---:|---:|---:|
| default | 历史测试专用补丁树 | 146 | 144 | 2 |
| joint | 历史测试专用补丁树 | 12 | 12 | 0 |
| production_raw_uvc | 原样生产源码+硬件夹具 | 16 | 16 | 0 |
| raw_board_profile | 历史测试专用补丁树 | 16 | 16 | 0 |
| record | 历史测试专用补丁树 | 4 | 4 | 0 |
| recovery_storage | 历史测试专用补丁树 | 6 | 6 | 0 |
| recovery_usb | 历史测试专用补丁树 | 20 | 20 | 0 |
| repeat_camera | 历史测试专用补丁树 | 4 | 4 | 0 |
| repeat_storage | 历史测试专用补丁树 | 4 | 4 | 0 |
| repeat_usb | 历史测试专用补丁树 | 22 | 22 | 0 |
| smoke_camera | 历史测试专用补丁树 | 10 | 10 | 0 |
| smoke_storage | 历史测试专用补丁树 | 10 | 10 | 0 |
| smoke_usb | 历史测试专用补丁树 | 24 | 24 | 0 |

每组114条编译链接命令，总1482条，0编译错误、0 Warning；所有实际运行均保留原runner和原断言。现有runner没有完整运行断言次数计数器，该列不虚构。

## 保留的scenario31失败

default profile实际146次，144 PASS / 2 FAIL。O0/O2均失败于 `Tests/ApplicationV3/startup_test.c:4990` 的原断言 `scheduled_entry == AppV3_StorageRun`；前一条四服务创建成功断言已经通过。

旧夹具只记录最后一次xTaskCreateStatic的entry/argument，并假设Storage最后创建。现在真实Registry正确顺序为Camera、USB、Storage、Network。没有为了通过测试而改Registry顺序，也没有改夹具伪造Storage仍最后。该项分类为旧任务观测假设冲突，与生产scenario143旧权限语义冲突分别记账；实际状态仍是FAIL。该分支之后原Storage入口检查没有到达，不能宣称已执行。

## Network任务真实登记/唯一创建/BOOT覆盖映射

| 证据 | 实际覆盖 |
|---|---|
| Registry源码 app_services.c:88–89 | NETWORK映射AppV3_NetworkRun，2048字静态栈、优先级2、原BOOT_READY |
| 原生产scenario5 | 四服务真实创建；再次创建ALREADY_EXISTS且created0；观测栈2048/优先级2；执行捕获的真实入口与argument，最终恰好一个source NETWORK启动ACK |
| 原生产scenario15 | 总任务COUNT，重复创建不增加任务；未准备/未调度时拒绝BOOT，正确准备后放行 |
| 原生产scenario16/17 | 部分任务创建失败或初始化失败不放行BOOT |
| 原生产scenario18 | 四服务含NETWORK的真实Record、独立队列和静态资源上限 |
| M1专项case0 | 软件初始化后MAC/DHCP/HTTP/UDP/Camera业务均不自动启动；未配置START拒绝。该项不单独证明任务创建 |

以上原生产5/15/16/17/18在O0/O2实际10次均PASS，来自原258完整运行。没有字面 `scheduled_entry == AppV3_NetworkRun` 的独立CHECK，结论采用Registry源码、实际入口执行、资源参数及NETWORK ACK的联合证据；不会声称有不存在的断言。完整原行号/实际结果见 `M1_Evidence/NETWORK_TASK_COVERAGE_MAP.json`。

原生产258项的256 PASS / scenario143两FAIL，五类main历史失败，及本次default scenario31两FAIL均继续原样报告。最终13组已经实际尝试，不再把原prepare阻塞误写为当前未运行；也不将292/294包装为全PASS。
