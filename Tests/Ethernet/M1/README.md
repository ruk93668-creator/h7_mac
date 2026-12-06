# M1 软件验证入口

所有命令仅编译、模拟和离线读取；不下载、复位或访问开发板。正式工程不包含本目录的文件。

实测环境：Windows、Python 3.11、ARMCC 5.06 update7 build960、uVision `D:/32/UV4/UV4.exe`、ARMCC `D:/32/ARM/ARMCC/Bin`、Visual Studio 2022 Community x64 C工具链、Wireshark tshark。Python依赖版本固定于requirements.txt；使用已安装模块目录，通过`--deps`或`M1_PYTHON_DEPS`指定。本工具不会自动安装依赖。

从冻结软件提交创建独立干净clone，每个section使用不同clone和新输出目录，避免Keil/RTE和旧测试固定输出互相干扰。例如：

```powershell
python -B Tests/Ethernet/M1/run_validation.py --section formal --output D:/M1Runs/formal --deps D:/PythonDeps
python -B Tests/Ethernet/M1/run_validation.py --section independent --output D:/M1Runs/independent --deps D:/PythonDeps
python -B Tests/Ethernet/M1/run_validation.py --section host --output D:/M1Runs/host --deps D:/PythonDeps
python -B Tests/Ethernet/M1/run_validation.py --section mainline --output D:/M1Runs/mainline --deps D:/PythonDeps
```

formal保留原项目的两个Target，生成副本只调整目标输出、JPEG/Raw宏和构建日志，禁用外部执行钩子；不替代原工程。编译命令BAT原字节归档后还原。RTE前后还原，原用户工作区不作为构建依赖。independent调用既有九目标生成器，所有实际生成工程和输入SHA仍保留。

`source_stable`严格表示运行前冻结输入的字节未变化；新生成文件单独列出SHA，不声称工作目录没有新增输出。旧测试会重写的历史JSON/Markdown在保存本次副本后还原。正式产物必须新鲜且0 Error/0 Warning，缺日志/缺目标不能PASS。

host整体返回非零是本候选的真实预期现象：旧scenario143要求非CONTROL启动网络，与M1权限契约冲突，保留两项FAIL；mainline也保留五组main既有FAIL。不能把exit0作为唯一统计，也不能因已知失败而跳过用例。逐项差异与覆盖映射见M1_REGRESSION_REPORT.md。

其他检查：

- `audit_integration.py <fresh.json>`：白名单、实际编译单元、公开入口、第三方/受保护模块原字节。
- `audit_memory.py --self-test`及`--candidate-root ... --main-root ... --output ...`：真实MAP与MPU源码、栈/TCB/静态资源、Git输入核验。
- `style_evidence.py prepare <separate-clone> <fresh.json>`：只重建已记录的17个格式前输入；`compare <before-profile> <after-profile> <fresh.json>`核对完整输入绑定、工程配置及真实AXF/HEX Flash字节。
- `archive_evidence.py <fresh-directory>`：原字节归档日志/JSON/配置，完整清单记录本地二进制SHA；不将固件/对象文件提交Git。

BoardProfiles必须使用单独导出的测试树。`test_only_before_m1.patch`保留旧补丁，活动补丁只更新一个定位注释，637行增删指纹相同。该树含历史测试模拟入口，不等于原样生产验证，也不进入正式固件。

软件通过不能代替实板验收；MDIO根因、MPU寄存器读回、栈水位与并行负载均有独立门禁。
