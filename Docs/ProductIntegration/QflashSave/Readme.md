# QFLASH 显式配置保存

## 接入与授权

产品输入为 main@3c314bed。用户于本轮明确取消首份实物归档步骤，要求直接接入配置保存并自行实板测试。该事实保留。候选池 [0x00200000,0x00300000) 现在用于配置备份，Config A/B 为 [0x00FFC000,0x00FFD000)、[0x00FFD000,0x00FFE000)。板上历史内容、实际剩余空间与掉电验证仍为 NOT_RUN。QF2 独立分支的只读验收材料继续保留。

## 调用关系

CM4 UI Tools 的 Save config 生成完整九项OLED参数和稳定页面身份，用户再次确认后向CM7发送 SAVE_CONFIG。Control检查所有服务已退休且没有在途或不确定组件，随后 Stage → 显式 Commit → ConfigQflash → QflashBackup_Begin → 专用 BSP 擦除目标 → 正文/提交/整槽验读 → QflashBackup_Finish。不调用ConfigManager_Poll自动保存。

配置专用BSP入口只允许编程固定1MiB池及两个槽，擦除仅允许两个槽。公共Program/Erase接口仍用空策略。日志区没有擦除路径。QF1六页V1记录格式原样复用。扫描遇未知、损坏、错卷、空洞、未决或全满时拒绝新保存。全空池理论128次保存，实际容量待现场确定。相同配置重复保存不写Flash。

早期加载在释放CM4前完成。四个录像参数冻结进Storage初始化快照；网络参数在下次显式启动时读取；九项OLED显示参数在CM4首次收到有效启动快照时应用一次。保留服务期望与真实运行状态的边界，开机不自动开始录像，保存操作要求所有业务先停止。新增ConfigManager_Commit复用原保存实现，既有Poll防抖语义与历史测试保留。

## 验证

O0和O2各10项、18631条断言、1010个故障切点通过，原9项均保留。新增第10项经产品专用NOR端口完成首次空槽提交、无变更免写、静止门禁拒绝、立即再次提交及重建RAM后的读取恢复。离线BSP修改调用使用模型桩，真实供电和芯片擦写留待实板。ARMCC专项编译和本机CM7/CM4完整Rebuild均为0错误0警告。原始日志在Tests/ProductIntegration/QflashSave/evidence。

构建使用用户当前Keil工作树，其项目和选项文件哈希列于BuildBindings.json；这两份本地配置不随本次源码提交。测试原始输入与输出清单记录在各自证据中，证据目录仅保留审核子集。机器代码和工程关联摘要见BuildBindings.json。未增加任务、DMA或动态分配。追加日志静态RAM约4712B；真实任务栈水位待实板观察。

## Keil 测试

1. 打开 output/Main-3b7e4953/MDK-ARM/h7_mac.uvprojx，下载本轮CM7/CM4配套镜像。选择内部Flash算法和Erase Sectors，不添加外部QSPI Loader。
2. 先保持Camera、USB、SD录像和NET关闭。进入System Monitor查看无在途业务，保存门禁以CM7真实Supervisor状态为准。
3. 在UI Tools把Cursor style改成2并确认，返回工具列表选择Save config，短按后再次确认SAVE CONFIG?。
4. 等待CONFIG SAVED。第一次会扫描整个1MiB日志池，事务预算60秒；报错时保留现场，禁止反复重试未知完成。
5. 显示成功后正常断电，再上电，进入UI Tools检查Cursor style仍为2；不需要重新烧录。
6. 再改成3、显式保存、断电重启，确认3。仅修改未保存时重启应恢复上次保存值。
7. 若保存返回-5，先停止全部业务再保存；若其他错误，保留CM7配置诊断及BSP故障快照。原件归档已按用户决定跳过，不能声称拥有首次分配前的PC完整恢复档案。

正常保存后的断电重启与写入中断电故障测试分开验收。本轮先做前者。软件成功和CONFIG SAVED仅证明当前完整事务的返回与验读，实际掉电保持由用户测试记录确认。
