# 构建和测试索引

日期：2026-12-08。最终整体状态：`NOT_READY_FOR_FINAL_REVIEW`，原因是外部验收未完成，而非将这些项目跳过后制造 PASS。

## 固定输入

- main 基线 `3b7e49534ece69d8b359f70a479cf1cbf8cbff0f`。
- 原 Receiver SHA256 `bb37eece4dbbee1c6893309c8faaffabd1a20cd1c6e30328a73c1658d7b6ac49`。
- 原测试 SHA256 `282e762235f058ca9692b0466fbb806d1319dbd125a6b93029f3f0d86ba6ecc4`。
- EXE SHA256 `076af6483e81bba336d7491a01c0612c9690692adef9f586e1813648323522ac`，45,707,659 B。
- 精确 Python/工具版本与各 Python 源文件、spec、requirements 哈希：`Evidence/BUILD_MANIFEST.json`。
- 源码与 EXE 最终绑定：`Evidence/SOURCE_BINDING_FINAL.json`。

## 正式命令

```powershell
python -B Tools/CameraHost/tests/run_tests.py --output output/CameraHost/TEST_RESULTS_FINAL.json
python -B Tools/CameraHost/build.py
python -B Tools/CameraHost/tests/run_packaged.py --exe Tools/CameraHost/Release/CameraHost.exe --output output/CameraHost/packaged_delivery_final
python -B Tools/CameraHost/tests/audit_bundle.py --output output/CameraHost/BUNDLE_AUDIT.json
```

`run_tests.py` 使用真实 Qt 与真实 UDP Socket；USB单元注入用例明确使用替身，另保留真实采集证据。`run_packaged.py` 的宿主采样工具依赖 Python/psutil仅为开发QA，受测 EXE 不启动它，也不需要这些外部工具。

## 结果与原始文件

| 检查 | 结果 | 主要证据 |
| --- | --- | --- |
| Application/配置/URL/Manager/GUI/可选依赖 | 13/13 PASS | `Evidence/Runs/TEST_RESULTS_FINAL.json`、`.log` |
| Network Socket/CRC/重排/失联/网页/退出 | 22/22 PASS | 同上，另见 Independent/NetworkTests_Lifecycle_01.log |
| USB 生命周期/身份/诊断 | 16/16 PASS | 同上，真实采集另见 Independent/usb_hardware_probe_generation.json |
| 原 Receiver | 17/17，204 checks PASS | 同上；原文件逐字节相同 |
| 单文件构建 | PASS | `Evidence/PYINSTALLER_FINAL.log`、BUILD_MANIFEST |
| 全部内置 PE 普通/延迟 DLL | PASS，100个 | `Evidence/Independent/BUNDLE_AUDIT_FROZEN.json` |
| 冻结 EXE 部署烟测 | PASS | `Evidence/Runs/packaged_delivery_final/PACKAGED_SELF_TEST.json` |
| 动态进程/DLL/临时目录 | PASS，开发宿主隔离范围 | 同目录 EXECUTION_AUDIT.json；不是干净Windows |
| 4个慢网页客户端退出 | PASS，6→0线程，约515ms | `Evidence/Independent/NetworkLifecycle_ResourceAudit.json` |
| 默认浏览器系统启动 | PASS，页面内容 NOT_RUN | `Evidence/Runs/DEFAULT_BROWSER_DISPATCH.json` |
| 真板 UDP 视频 | NOT_VERIFIED/用户延期 | `Evidence/Independent/NetworkHardware_01.json` |
| 干净Windows/物理拔插/双物理设备切换 | NOT_RUN | FINAL_REPORT 与外部验收步骤 |

打包 warn 文本中的 posix/pwd/grp 等为非 Windows 的条件导入；PIL/tkinter 为原CLI可选旧显示路径且在Host明确不使用。实际使用 Qt JPEG 解码，必需 qjpeg 已在 EXE 实运行验证。未通过安装外部 Python 或手工复制 DLL 掩盖缺失。

## 历史记录

`Evidence/Runs/packaged_final_01`、`packaged_diagnostic_02` 保留早期 FAIL；`usb_environment_controls` 保留环境对照；`packaged_release_03/04` 为前一候选的 PASS，不代替最终 SHA 的运行记录。`Evidence/Independent` 保留原网络测试首次失败、USB各轮、各版包审计。旧日志不改写、不重标 PASS。

SHA256SUMS 覆盖源码、文档和证据，不包含自身。文件清单见 FILE_MANIFEST.json；二进制因仓库策略只在本机 Release 交付，哈希单列。
