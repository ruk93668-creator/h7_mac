# QSPI Mainline R1 独立测试基础设施

规范输入为 `Docs/QSPI/TIR_P0_Architecture.md`；实现与旧 `Tests/QspiFlashQ1/Integration/` 解耦。所有输出使用独立 run/attempt 命名空间，旧证据不覆盖、不删除。生产工程与 BSP 不由本目录自动修改或初始化。

## 正式入口

在仓库根目录使用 Python 3.11 或兼容环境：

```powershell
# 隔离安装依赖；不要把该目录或编译产物提交。
python -m pip install --target output/QspiMainlineR1Full/deps unicorn==2.1.4 pyelftools==0.33

# 核对冻结规范、生产输入及四套历史证据原字节。
python Tests/QspiMainlineR1/run.py audit --output output/QspiMainlineR1Full/audits/new-audit.json

# 经 Runner、ProcessManager 和 BuildAttempt 执行基础设施自身测试。
python Tests/QspiMainlineR1/run.py selftest --output output/QspiMainlineR1Full/selftests --dependencies output/QspiMainlineR1Full/deps

# 真实 ARMCC/ARMASM/armlink/fromelf + O0/O2 ARM 模拟执行，绝不下载。
$env:PYTHONPATH = "$PWD/output/QspiMainlineR1Full/deps"
python Tests/QspiMainlineR1/run.py vertical --output output/QspiMainlineR1Full/vertical

# 封存后只读核验及报告；不是再次执行原测试。
python Tests/QspiMainlineR1/run.py verify <run目录>
python Tests/QspiMainlineR1/run.py report <run目录>
```

所有显式输出文件都拒绝覆盖。基础设施测试、旧用例迁移、正式构建和历史现场资料是不同证据类别；基础设施自测方法数不是 QSPI 产品用例数。自测没有运行时断言计数器，计数为 null，不编造原始断言统计。

## 模块和信任边界

- `model/planner/hashes/snapshot`：类型、稳定身份、冻结 Git 字节、显式覆盖层和双摘要语义。
- `events/attempts/process/runner`：独占持久化协调器、先分配后启动、Windows Job 对象树回收、原始双流、统一期限和失败隔离。
- `toolchain`：真实工具命令、源码/依赖/库/对象/MAP/Scatter 绑定与逐项链接来源核验。
- `adapters/keil_capture`：Windows 主机调试事件观测工具进程，完全不同于 MCU 调试，不操作板卡。
- `images/compare/evidence`：加载字节比较、逐例输入绑定、失败分类与不可覆盖封存。封存完整性 PASS 不表示测试或硬件全部 PASS。
- `schemas/`：批准记录字段的声明；声明存在不表示每种 Adapter 已通过完整字段审核。
- `fixtures/`：基础设施自测数据；不属于生产业务或已验证板测图案。
- `plans/p2_inventory.json` / `p3_inventory.json`：旧 ID/资产的待执行映射；状态为 NOT_RUN 的条目不是已迁移通过。

通用 ProcessManager 能证明根进程和受控进程树回收，但仅轮询可见子进程无法完整证明短生命周期子命令，记录明确为 ROOT_ONLY / POLLED_INCOMPLETE。Keil 子工具必须使用独立完整观测，不将 UV4 汇总退出码当作每个工具的证据。

## 阶段门禁

按 FullExecutionPlan 的 P1→P2→P3→P4→P5→P6 依赖执行。未通过 P4 不能将旧入口标为已替代；即使 P5 通过也没有物理删除许可。P6 需要明确板卡、固件、授权扇区及备份，且未执行项保持 NOT_RUN。工具链/来源或历史断言出现阻塞时，只继续不依赖它的非破坏性准备，不宣称整个项目 PASS。

## 本次交付及后续复核

完整结果、实际版本、原始失败和停止门槛见 `Docs/QSPI/TIR_FinalMainlineR1_Report.md`。原P0/计划初始状态不追改；实际1511映射、V3/历史逐例、原BLOCKED及派生清单分别索引。大日志包使用正式 `package-review`、`verify-review-package`、`restore-review`，需要期望manifest SHA；还原是原字节拼接，禁止按UTF8重新编码。

191项基础设施方法通过不代表全TIR或硬件验收通过。native根ARMCC参数已审计，但短寿命内部工具只有ROOT_ONLY/POLLED_INCOMPLETE证据；完整Keil捕获仅证明相应正式构建。旧Runner尚未全部等价，不宣称全退役，不删除历史数据。
