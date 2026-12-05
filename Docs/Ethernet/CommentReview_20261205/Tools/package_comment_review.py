"""Package comment-only review reports; never alter production or historical evidence."""
import hashlib,json,pathlib,shutil,subprocess
ROOT=pathlib.Path(__file__).resolve().parents[4]
DOC=ROOT/'Docs/Ethernet/CommentReview_20261205';E=DOC/'Evidence'
RUN=pathlib.Path('D:/32/STM32H7/h7_mac_wk/output/network_comments_validation_20261205_01')
BASE='85353f47c2ded5f393ef2f3c9b7eeb5128d6b6eb'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def load(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def copy(src,rel):
 dst=E/rel
 if dst.exists():raise RuntimeError('Preserve existing file: '+str(dst))
 dst.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(src,dst);return dst

def main():
 token=load(E/'TOKEN_EQUIVALENCE_DELIVERY.json');flash=load(E/'FLASH_EQUIVALENCE.json')
 assert token['status']=='PASS' and flash['status']=='BIN_EQUIVALENT' and flash['binary_equivalent']
 host=load(RUN/'regression_03/SUMMARY.json');mixed=load(RUN/'regression_02/SUMMARY.json')
 assert host['status']=='PASS' and host['source_stable'] and len(host['cases'])==6
 assert mixed['source_stable'] and mixed['cases']['application_v3']['passed']==258 and mixed['cases']['performance25']['assertions']==25252
 rows=token['files'];assert len(rows)==54
 for r in rows:assert sha(ROOT/r['path'])==r['after_sha256']
 for phase in ('before_02','after_02'):
  copy(RUN/phase/'SOURCE_MANIFEST.json',phase+'/SOURCE_MANIFEST.json')
  copy(RUN/phase/'SUMMARY.json',phase+'/SUMMARY.json')
  for profile in ('cm7_jpeg','cm7_raw','cm4'):
   for name in ('BUILD_RESULT.json','COMMAND.json','build.log'):copy(RUN/phase/profile/name,phase+'/'+profile+'/'+name)
 copy(RUN/'FLASH_PARSER_SELFTESTS_01.json','FLASH_PARSER_SELFTESTS_01.json')
 copy(RUN/'COMMENT_WHITESPACE_CHECK.log','COMMENT_WHITESPACE_CHECK.log')
 copy(RUN/'regression_03/SUMMARY.json','regression_03/SUMMARY.json')
 copy(RUN/'regression_02/SUMMARY.json','regression_02/SUMMARY.json')
 for name in host['cases']:copy(RUN/'regression_03'/(name+'.log'),'regression_03/'+name+'.log')
 for name in ('application_v3','performance25'):copy(RUN/'regression_02'/(name+'.log'),'regression_02/'+name+'.log')
 copy(RUN/'regression_02/v3/results.json','regression_02/v3_results.json')
 copy(RUN/'regression_02/performance25/results.json','regression_02/performance25_results.json')
 # All failed attempts remain available; copied metadata/logs are never relabelled PASS.
 copy(RUN/'regression/SETUP_FAILURE_01.json','Failures/REGRESSION_SETUP_FAILURE_01.json')
 for name in host['cases']:copy(RUN/'regression_02'/(name+'.log'),'Failures/regression_02/'+name+'.log')
 for name in ('BUILD_RESULT.json','COMMAND.json','build.log','PROJECT_NORMALIZATION_DIAGNOSTIC.json'):
  copy(RUN/'before/cm4'/name,'Failures/build_before_01_cm4/'+name)
 copy(RUN/'before/SUMMARY.json','Failures/BUILD_BEFORE_01_SUMMARY.json')
 copy(RUN/'after/ABORTED_HELPER_CONFIGURATION.json','Failures/BUILD_AFTER_01_ABORT.json')
 source_patch=subprocess.check_output(['git','diff','--binary','--full-index',BASE,'--',*[r['path'] for r in rows]],cwd=ROOT)
 with (DOC/'COMMENT_ONLY_DIFF.patch').open('xb') as f:f.write(source_patch)
 attachment=pathlib.Path('C:/Users/29062/.codex/attachments/6c3fc865-b398-427a-9e33-a6cbe02acda2/已粘贴的文本.txt')
 result={'status':'COMMENT_REVIEW_READY','baseline':BASE,'branch':'codex/ethernet-network-comments','source_files':54,
 'template':{'path':str(attachment),'sha256':sha(attachment),'role':'Style reference only; CameraCapture file was not copied or edited'},
 'token':token['summary'],'flash_equivalence':{k:v['status'] for k,v in flash['profiles'].items()},
 'builds':{phase:{key:load(RUN/phase/key/'BUILD_RESULT.json') for key in ('cm7_jpeg','cm7_raw','cm4')} for phase in ('before_02','after_02')},
 'regression':{**host['cases'],**{k:mixed['cases'][k] for k in ('application_v3','performance25')}},
 'old_regression_02_overall_status':mixed.get('status'),'old_failures_retained':True,'functional_tests_changed':False,
 'official_sources_changed':False,'keil_project_changed':False,'hardware':'NOT_RUN','main_merge':'NOT_RUN','M1':'NOT_STARTED',
 'multi_target_cm4':'Original verifier run failed; corrected selected-target builds passed. Original multi-target project direct CM4 execution still requires separate review; no production project correction in this task.',
 'source_sha256':{r['path']:r['after_sha256'] for r in rows},'run_directory':str(RUN),'source_patch_sha256':hashlib.sha256(source_patch).hexdigest()}
 with (E/'FINAL_SUMMARY.json').open('x',encoding='utf-8',newline='\n') as f:json.dump(result,f,ensure_ascii=False,indent=2);f.write('\n')
 intro='''# Network 中文注释整改

状态：**COMMENT_REVIEW_READY**。日期：2026-12-05。基线 `85353f47c2ded5f393ef2f3c9b7eeb5128d6b6eb`，独立分支 `codex/ethernet-network-comments`。生产功能与 `78278968afafe881f8bda2584c490206ef9a191a` 一致；BUSY验收及M0分支保持原样。

## 范围与模板

按照用户提供的 CameraCapture 模板，整理全部54个网络相关自写生产C/H（27C、27H）。重点在函数内部用简短中文说明参数/状态校验、成功提交条件、缓冲所有权、背压、超时、取消、停止和错误收尾。公共API及关键成员只补有用契约，不按注释数量评分，不给每个自明赋值写同义说明。

官方lwIP/HAL/CMSIS/FreeRTOS未修改；CameraCapture参考文件未复制、未改动。共享ApplicationV3、Camera、main及Common文件只涉及网络相关说明。保留原函数名、语句、宏、字符串、布局、所有权算法、8字节复制、DSB、CRC、任务栈、优先级和内存参数。原文件编码及LF/CRLF风格保持。

## 主要内容

- MAC/PHY/DMA：初始化、协商、OWN/ticket、缓存范围、ISR限制、MDIO双重等待上限与首次故障保留。
- TCP/UDP：应用环复制、lwIP副本、PBUF与DMA、接收窗口、对端ACK、TIME_WAIT和PCB退休各阶段。
- HTTP/MJPEG：完整请求头、旧连接代次、背压、动态/静态帧视图及复制完成或中止后的归还。
- UDP Video：有界发送预算、ERR_MEM重试、250ms借用截止、发送接纳不等于PC收到。
- NetworkFrames/Service：原Camera租约、RETURN_ACK_CONSUMED、私有token、三份配置快照、ARP/地址失效、逐资源STOP及恢复。
- 公共运行时：网络通道、Mailbox按值复制、终结预留、共享静态队列与Supervisor的现有DHCP+HTTP入口。

交叉复核修正了几处注释精度：断言可由非法上下文触发且是致命处理；tcp_sndbuf指发送缓冲容量；DHCP的T1/T2可能来自缺省推导；HTTP中止也可归还私有视图；静态帧不具有动态借用token；自动启动仅BUSY重试，其他结果不再发布。均未改代码行为。

## 等价与回归

- 54/54文件有效C记号相同，共41,190个；515条预处理指令、宏相邻/空白语义相同。12项词法正反自测通过。
- 直接__LINE__/configASSERT调用实际行号保持；没有添加#line补偿。arch/cc.h内宏定义位置变化不改变调用处展开。
- 修改前后共六次选定正式Target隔离全量构建：CM7 JPEG、CM7 Raw、CM4，全部0 Error / 0 Warning。
- 三组HEX与AXF/PT_LOAD实际物理Flash装载字节逐地址一致；不填补缺失字节、不忽略padding，不以整个AXF哈希证明等价。ROM/RAM、MAP区域、静态任务栈、入口均一致。
- E4.1、E4.2、E5、E6、E7、E7 QVGA主机回归全部PASS；ApplicationV3生产路径258/258 PASS；Performance25 20/20 PASS、25,252次断言。

详细原始结果：`Evidence/TOKEN_EQUIVALENCE_DELIVERY.json`、`FLASH_EQUIVALENCE.json`、`FINAL_SUMMARY.json`。中间Token记录保留，当前以DELIVERY为准。Source manifest按实际文件SHA绑定构建，提交后再次验证提交中的54文件与该清单一致，不用旧提交PASS替代本轮。

## 验证工具过程及边界

首轮多目标验证副本的CM4执行清单与静态XML不一致，带入网络文件导致34 Error。生成项目文件原字节未被改写，实际触发机制未完全证明；保留失败项目哈希、命令、日志和诊断。修正版采用既有run_production_matrix.py的单一选定Target方式，仅在验证副本移除其他Target，保留该Target的Group/File、宏、include、Scatter。修改前后均使用相同方法，原生产uvprojx未改。

因此本次PASS准确指“选定正式Target的隔离构建”；**不能据此称原多目标uvprojx直接执行CM4已验证通过**。多目标装入/组同步差异属于后续工程适配待查项，本轮不越权修复。

首轮主机环境启动失败，以及第二轮六组主机回归因cl.exe未找到而失败，全部原样保留。验证器改为原生批处理取得VS环境并统一环境键大小写后，第三轮六组主机回归通过；没有改生产代码或测试断言。第二轮总体仍是FAIL，其中独立完成的ApplicationV3/Performance25 PASS按实际用例引用，不将整轮改为PASS。被替代的修改后首轮构建明确记录ABORTED_HELPER_CONFIGURATION，未冒充完成。

生成副本只改变输出目录、Raw选择、批处理/HEX输出及禁用外部Hook，防止构建触发外部程序；完整差异在各COMMAND.json。验证镜像仅为软件对照，不是新的硬件验收固件，也未自动下载。

九个Ethernet独立固件未重建，独立USB/SD/OLED/IPC完整矩阵未在本轮额外执行；本轮没有功能行为变化。硬件测试全部NOT_RUN，旧MDIO+66 NOT_PROVEN、H2收尾、H3–H5和正式产品集成门禁均未关闭。没有进入M1或合并main。

## 在Keil查看

打开本轮独立目录的 `MDK-ARM/h7_mac.uvprojx`，Target选择 `h7_mac_CM7`：

`D:/32/STM32H7/h7_mac_wk/output/network_comments_20261205/MDK-ARM/h7_mac.uvprojx`

Ethernet independent driver、Ethernet lwIP port、Ethernet Service，以及Application V3各分组对应本次代码。仅浏览注释，不需编译或烧录。旧验收工程和M0 Worktree不是此次修改的位置。

文件明细和SHA见 `FILE_REVIEW.md`、`Evidence/TOKEN_EQUIVALENCE_DELIVERY.json`；完整54文件差异为 `COMMENT_ONLY_DIFF.patch`。全部AXF/HEX/MAP与生成器旧版本留在本地新的运行目录，Git仅提交注释及审核所需文本/JSON/日志，不提交构建产物或运行库。

完成后等待用户亲自审查；本次注释通过不替代全部架构/风格审批和最终单独合并授权。
'''
 (DOC/'README.md').write_text(intro,encoding='utf-8',newline='\n')
 lines=['# 逐文件注释整改','',f'基线：`{BASE}`。全部改动仅注释，表中计数只是审查辅助，不作为质量门槛。','', '| 文件 | 注释数（前→后） | 有效记号数 | Token/指令 | 最终SHA-256 |','|---|---:|---:|---|---|']
 for r in rows:lines.append('| `'+r['path']+'` | '+str(sum(r['before_comments'].values()))+' → '+str(sum(r['after_comments'].values()))+' | '+str(r['token_count'])+' | PASS | `'+r['after_sha256']+'` |')
 lines+=['','本清单对应54个自写生产C/H；原官方库、CM4业务源码、生产Keil工程、Scatter及用户RTE不在修改清单。','']
 (DOC/'FILE_REVIEW.md').write_text('\n'.join(lines),encoding='utf-8',newline='\n')
 print(json.dumps({'status':result['status'],'files':54,'flash':result['flash_equivalence'],'host_groups':len(result['regression'])}))
if __name__=='__main__':main()
