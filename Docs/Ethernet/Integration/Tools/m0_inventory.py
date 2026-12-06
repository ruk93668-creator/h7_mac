import collections, datetime, hashlib, json, pathlib, subprocess, sys

MAIN = '851c1115fe097f7fd2e0bdcaa5f7b3f8c03feb71'
CANDIDATE = '78278968afafe881f8bda2584c490206ef9a191a'
EVIDENCE = '85353f47c2ded5f393ef2f3c9b7eeb5128d6b6eb'
OLD_REMOTE = '4830c60965f54041bc8adee08f7717c02c9e40ea'
ROOT = pathlib.Path(__file__).resolve().parents[4]
OUT = ROOT / 'Docs/Ethernet/Integration'
RAW = OUT / 'Evidence/M0'
ORIGINAL = pathlib.Path('D:/32/STM32H7/h7_mac_wk')
EXTERNAL = ORIGINAL / 'output/ethernet_m0_audit_20261205'
RTE = 'MDK-ARM/RTE/_h7_mac_CM7/RTE_Components.h'


def git(*args, cwd=ROOT):
    command = ['git', '-c', 'safe.directory=' + str(cwd).replace('\\', '/'), *args]
    return subprocess.check_output(command, cwd=cwd)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def tree(ref):
    result = {}
    for entry in git('ls-tree', '-r', '-z', ref).split(b'\0'):
        if not entry:
            continue
        meta, name = entry.split(b'\t', 1)
        mode, kind, oid = meta.decode('ascii').split()
        assert kind == 'blob', (ref, name, kind)
        result[name.decode('utf-8')] = {'mode': mode, 'git_blob': oid}
    return result


def blobs(oids):
    unique = sorted(set(oids))
    proc = subprocess.run(['git', 'cat-file', '--batch'], input=('\n'.join(unique) + '\n').encode(),
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=ROOT, check=True)
    data, offset, result = proc.stdout, 0, {}
    for oid in unique:
        end = data.index(b'\n', offset)
        header = data[offset:end].decode().split()
        assert header[0] == oid and header[1] == 'blob', header
        size = int(header[2]); start = end + 1
        content = data[start:start + size]
        result[oid] = {'bytes': size, 'sha256': digest(content)}
        offset = start + size + 1
    assert offset == len(data)
    return result


REVIEW = {
    'CM7/ApplicationV3/Core/app_messages.c': '公共消息校验和帧租约协议分派，必须保留全部既有消费者契约。',
    'CM7/ApplicationV3/Core/app_messages.h': '新增Network双向帧通道，须保持旧通道编号、生产者/消费者身份及消息校验契约。',
    'CM7/ApplicationV3/Core/app_services.c': 'Network服务/任务无条件注册，BOOT屏障、静态栈与优先级影响正式启动。',
    'CM7/ApplicationV3/Runtime/queue_pool.c': '公共静态队列预算、Network命令尺寸与终结结果背压。',
    'CM7/ApplicationV3/Runtime/service_mailbox.c': '公共类型化邮箱与终结保留机制，必须保持旧Service行为。',
    'CM7/ApplicationV3/Runtime/service_mailbox.h': '公共邮箱的类型化命令契约和ABI。',
    'CM7/ApplicationV3/Services/Camera/camera_service.c': 'Ethernet消费者租约/令牌、OFFER时间戳及节奏优化改变共享Camera分派公平性。',
    'CM7/ApplicationV3/Services/Network/network_frames.c': '单个JPEG私有缓冲、Camera原租约归还、暂停/恢复与复制/CRC生命周期。',
    'CM7/ApplicationV3/Services/Network/network_frames.h': '统一帧视图、时间戳与JPEG私有视图所有权契约。',
    'CM7/ApplicationV3/Services/Network/network_service.c': '唯一Raw API拥有者、类型化配置快照、自动故障STOP与重启需产品审核。',
    'CM7/ApplicationV3/Services/Network/network_service.h': '公开异步生命周期/类型化配置API；正式Supervisor接入尚未闭合。',
    'CM7/ApplicationV3/Tasks/service_tasks.c': '正式Supervisor当前仅经旧0x101启动DHCP+HTTP，缺少已批准的产品UDP模式配置入口。',
    'CM7/ApplicationV3/Tasks/supervisor.h': '既有生命周期框架中的Network组件依赖与状态扩展。',
    'CM7/Core/Src/main.c': '即使未发送Network START，MPU配置与ETH_NETWORK_SERVICE下DCache路径仍影响原外设。',
    'Common/Inc/runtime_event.h': '尾部增加NETWORK身份和TARGET_COUNT；审核静态数组预算及IPC线协议保持性。',
    'Platform/Ethernet/eth_mac.c': 'MDIO诊断与超时行为；实测新增66次超时根因仍为NOT_PROVEN。',
    'CM7/Service/Ethernet/eth_udp_video.c': '自定义UDP JPEG分片及25FPS有界发送；不是RFC2435 RTP/JPEG。',
    'CM7/Service/Ethernet/eth_udp_video.h': '自定义UDP线协议、工作预算与缓冲所有权需明确产品协议选择。',
}
ADAPT = {
    '.gitignore': '仅审查必要输出忽略条目；不隐藏历史证据或误忽略必要源码。',
    'MDK-ARM/h7_mac.uvprojx': '逐项核对main的Target/Group/File配置，禁止整体覆盖正式工程。',
    'MDK-ARM/h7_mac_CM7_custom.sct': '审核新增AXI/DTCM区域与对象选择器；保留原区域并评估默认禁用时的保留开销。',
    'Platform/Ethernet/eth_memory.c': '共享MPU Region4/5/6与Cache属性必须明确适配main。',
    'Platform/Ethernet/eth_memory.h': '内存窗口校验接口需绑定正式审核的链接与MPU布局。',
}


def classify(path):
    if path == 'Platform/Ethernet/.clang-format':
        return 'EXCLUDE', '不引入第二套风格标准；只以当前main成熟生产代码为准。'
    if path == 'MDK-ARM/h7_mac_udp_acceptance.uvprojx' or path == 'MDK-ARM/.gitignore':
        return 'TEST_ONLY', '验收工程或生成测试工程的忽略规则，禁止作为产品构建输入。'
    if path.startswith('Tests/') and (path.endswith('results.json') or path.endswith('/SHA256SUMS') or path.endswith('/h4_100_frames.json')):
        return 'EVIDENCE_ONLY', '冻结历史结果/哈希清单，属于证据而非可执行测试或产品输入。'
    if path.startswith('Tests/'):
        return 'TEST_ONLY', '保留独立回归、Fixtures与工具，不属于产品固件源码。'
    if path.startswith('Docs/'):
        return 'EVIDENCE_ONLY', '历史设计/报告/原始证据；即使内含C/H或固件也不得作为产品输入。'
    if path.startswith('ThirdParty/lwip/'):
        return 'THIRD_PARTY', '冻结lwIP 2.2.1导入、许可证与来源记录；不改写风格，仅编译明确选择的源码。'
    if path in REVIEW:
        return 'REVIEW_REQUIRED', REVIEW[path]
    if path in ADAPT:
        return 'PRODUCT_ADAPT', ADAPT[path]
    if path.startswith(('Platform/Ethernet/', 'CM7/Service/Ethernet/')) and pathlib.PurePosixPath(path).suffix in ('.c', '.h'):
        return 'PRODUCT_REQUIRED', '产品所需Ethernet平台/通信/服务实现；依赖、拥有者和回归审核后再选择性引入。'
    raise AssertionError('Unclassified path: ' + path)


def main():
    RAW.mkdir(parents=True, exist_ok=True); EXTERNAL.mkdir(parents=True, exist_ok=True)
    a, b, e = tree(MAIN), tree(CANDIDATE), tree(EVIDENCE)
    raw = git('diff', '--name-status', '--no-renames', '-z', MAIN, CANDIDATE)
    fields = raw.split(b'\0'); assert fields[-1] == b''; fields.pop()
    assert len(fields) % 2 == 0
    changed = [(fields[i].decode(), fields[i+1].decode('utf-8')) for i in range(0, len(fields), 2)]
    assert len({p for _, p in changed}) == len(changed)
    facts = blobs([t[p]['git_blob'] for _, p in changed for t in (a,b) if p in t])
    records = []
    for status, path in changed:
        category, reason = classify(path)
        item = {'path': path, 'git_status': status, 'category': category, 'reason': reason,
                'main': ({**a[path], **facts[a[path]['git_blob']]} if path in a else None),
                'candidate': ({**b[path], **facts[b[path]['git_blob']]} if path in b else None),
                'production_ch': path.startswith(('CM7/', 'CM4/', 'Common/', 'Platform/', 'Board/', 'Drivers/', 'Middlewares/')) and pathlib.PurePosixPath(path).suffix in ('.c','.h'),
                'automatic_import_authorized': False}
        records.append(item)
    categories = {x: sum(r['category']==x for r in records) for x in ('PRODUCT_REQUIRED','PRODUCT_ADAPT','THIRD_PARTY','TEST_ONLY','EVIDENCE_ONLY','EXCLUDE','REVIEW_REQUIRED')}
    assert sum(categories.values()) == len(records)
    production = [r for r in records if r['production_ch']]
    patch_records = [r for r in records if r['category'] in ('PRODUCT_REQUIRED','PRODUCT_ADAPT','THIRD_PARTY','REVIEW_REQUIRED')]
    patch_paths = [r['path'] for r in patch_records]
    patch = git('diff', '--binary', '--full-index', '--no-renames', MAIN, CANDIDATE, '--', *patch_paths)
    (OUT/'PRODUCTION_DIFF.patch').write_bytes(patch)
    full = git('diff', '--binary', '--full-index', '--no-renames', MAIN, CANDIDATE)
    full_path = EXTERNAL/'MAIN_TO_CANDIDATE_FULL.patch'; full_path.write_bytes(full)
    (RAW/'MAIN_TO_CANDIDATE_NAME_STATUS.z').write_bytes(raw)
    (RAW/'MAIN_TO_CANDIDATE_NUMSTAT.z').write_bytes(git('diff','--numstat','--no-renames','-z',MAIN,CANDIDATE))
    (RAW/'MAIN_TO_CANDIDATE_RENAME_SUMMARY.txt').write_bytes(git('diff','--summary','--find-renames',MAIN,CANDIDATE))
    boundary = git('diff','--name-status','--no-renames','-z',CANDIDATE,EVIDENCE).split(b'\0')
    boundary = [(boundary[i].decode(),boundary[i+1].decode('utf-8')) for i in range(0,len(boundary)-1,2)]
    evidence_changes = [{'status':s,'path':p} for s,p in boundary]
    outside = [r for r in evidence_changes if not r['path'].startswith(('Docs/','Tests/'))]
    write_json(RAW/'CANDIDATE_TO_EVIDENCE.json', {'candidate':CANDIDATE,'evidence':EVIDENCE,'changed_paths':len(boundary),'outside_docs_tests':outside,'records':evidence_changes})
    payload={'schema_version':1,'audit':'M0_RANGE_NOT_IMPORT_AUTHORIZATION','main':MAIN,'candidate':CANDIDATE,'evidence_baseline':EVIDENCE,
      'comparison':'git diff --no-renames -z MAIN CANDIDATE (Git blob bytes, not GitHub API)',
      'changed_paths':len(records),'categories':categories,'statuses':dict(collections.Counter(r['git_status'] for r in records)),
      'production_ch_changed':len(production),'production_patch_paths':len(patch_paths),
      'classification_exhaustive':True,'unknown_paths':0,'records':records}
    write_json(OUT/'M0_FILE_CLASSIFICATION.json',payload)
    write_json(RAW/'DIFF_INDEX.json',{'main':MAIN,'candidate':CANDIDATE,'complete_diff':{'path':str(full_path),'bytes':len(full),'sha256':digest(full),'committed':False,'reason':'Full historical Docs/binary diff retained outside Git; no duplicated raw firmware import.'},
        'production_review_patch':{'path':'Docs/Ethernet/Integration/PRODUCTION_DIFF.patch','paths':len(patch_paths),'bytes':len(patch),'sha256':digest(patch),'applied':False},'no_renames_status':dict(collections.Counter(r['git_status'] for r in records))})
    status = git('status','--porcelain=v1','-z','--untracked-files=normal',cwd=ORIGINAL)
    diff = git('diff','--binary','--full-index','HEAD',cwd=ORIGINAL)
    staged = git('diff','--cached','--binary','--full-index',cwd=ORIGINAL)
    for name, data in [('ORIGINAL_STATUS_BEFORE.z',status),('ORIGINAL_DIFF_BEFORE.patch',diff),('ORIGINAL_CACHED_BEFORE.patch',staged)]:
        snapshot = EXTERNAL/name
        if snapshot.exists():
            assert snapshot.read_bytes() == data, 'Original workspace changed; preserve BEFORE snapshot and investigate: '+name
        else:
            snapshot.write_bytes(data)
    modified = []
    for p in git('diff','--name-only','-z','HEAD',cwd=ORIGINAL).split(b'\0'):
        if not p: continue
        name=p.decode('utf-8'); file=ORIGINAL/name
        modified.append({'path':name,'exists':file.is_file(),'sha256':digest(file.read_bytes()) if file.is_file() else None})
    write_json(RAW/'WORKSPACE_PROTECTION_BEFORE.json', {'original_root':str(ORIGINAL),'original_head':git('rev-parse','HEAD',cwd=ORIGINAL).decode().strip(),
        'original_branch':git('branch','--show-current',cwd=ORIGINAL).decode().strip(),'status_sha256':digest(status),'diff_sha256':digest(diff),'cached_diff_sha256':digest(staged),
        'modified_tracked':modified,'user_rte':{'path':RTE,'sha256':digest((ORIGINAL/RTE).read_bytes())},'raw_snapshot_directory':str(EXTERNAL),
        'untracked_scope':'Git porcelain normal grouping, output/ retained as aggregate; not a claim of recursively hashing all output files.'})
    proof = {'main':MAIN,'candidate':CANDIDATE,'evidence':EVIDENCE,'branch':git('branch','--show-current').decode().strip(),
        'worktree':str(ROOT),'main_is_candidate_ancestor':subprocess.run(['git','merge-base','--is-ancestor',MAIN,CANDIDATE],cwd=ROOT).returncode==0,
        'candidate_tree':git('rev-parse',CANDIDATE+'^{tree}').decode().strip(),'main_tree':git('rev-parse',MAIN+'^{tree}').decode().strip(),
        'existing_remote_integration':OLD_REMOTE,'old_remote_is_main_ancestor':subprocess.run(['git','merge-base','--is-ancestor',OLD_REMOTE,MAIN],cwd=ROOT).returncode==0,
        'evidence_production_unchanged':not outside,'generated_at_utc':datetime.datetime.now(datetime.timezone.utc).isoformat()}
    write_json(RAW/'BASELINE_FACTS.json',proof)
    lines=['# M0 Production File List','',f'比较：`{MAIN}` → `{CANDIDATE}`。','',
        f'变更生产 C/H：**{len(production)}**；第三方 lwIP 文件：**{categories["THIRD_PARTY"]}**（含许可证、头文件及源码）；正式工程/链接与忽略规则单列。',
        '', '本清单是候选审查范围，不是已引入产品的文件树。本分支仅含报告，全部候选生产代码尚未应用。',
        '', '| 文件 | 状态 | 分类 | 候选 SHA-256 | 审核入口 |','|---|---|---|---|---|']
    for r in production:
        area='ARCHITECTURE_REVIEW.md / CODE_STYLE_REVIEW.md / COMMENT_REVIEW.md'
        lines.append(f'| `{r["path"]}` | {r["git_status"]} | {r["category"]} | `{r["candidate"]["sha256"]}` | {area} |')
    lines += ['', '## 正式配置与公共资源', '', '| 文件 | 分类 | 处理 |','|---|---|---|']
    for r in records:
        if r['category'] in ('PRODUCT_ADAPT','REVIEW_REQUIRED') and not r['production_ch']:
            lines.append(f'| `{r["path"]}` | {r["category"]} | {r["reason"]} |')
    lines += ['', '## 第三方与非产品边界','',
        '全部 191 项 lwIP 文件及每个文件的 SHA-256 在 `M0_FILE_CLASSIFICATION.json`，保持源码字节和 COPYING，禁止风格重写。',
        'Tests、Docs 中即使出现 .c/.h、HEX/AXF/MAP，也分别属于测试或证据；验收工程及独立 ControlTask 禁止进入产品构建。',
        'CM4、USB、Storage、Camera BSP、SDMMC、OLED 与 IPC 的未变化源码不在差异清单中；不代表无需回归，其共享上下文影响见架构报告。',
        '', '## 差异文件说明','',
        '`PRODUCTION_DIFF.patch` 包含 PRODUCT_REQUIRED / PRODUCT_ADAPT / REVIEW_REQUIRED / THIRD_PARTY 的完整 Git 审查差异，含第三方及正式配置；**不是可直接应用的集成补丁**。',
        '完整 1,348 路径的 Git 二进制差异保存在外部审计目录，地址、长度和 SHA-256 见 `Evidence/M0/DIFF_INDEX.json`。原始候选历史保留，可用冻结提交重新生成。','']
    (OUT/'PRODUCTION_FILE_LIST.md').write_text('\n'.join(lines),encoding='utf-8')
    print(json.dumps({'categories':categories,'changed_paths':len(records),'production_ch':len(production),'patch_paths':len(patch_paths),'patch_bytes':len(patch),'full_diff_bytes':len(full),'evidence_outside_docs_tests':outside}))

if __name__ == '__main__': main()
