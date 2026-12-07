"""逐例比较独立旧控制与新 QSPI 记录；缺少证明时不升级为完整等价。"""
from pathlib import Path
import json
import re

from .evidence import verify,write_new
from .hashes import IntegrityError,raw_sha256,canonical_bytes
from .compare import _case_evidence


MOCK_PATHS={'q11':'mock','q12':'q12/mock','q13':'write_mock','q14':'q14/mock','r2':'q14_r2/mock',
            'sfdp':'sfdp_mock','quad30':'quad_id_mock/30','quad120':'quad_id_mock/120',
            'h1backup':'h1/mock/backup','h1backup120':'h1/mock/backup120','h1write':'h1/mock/write','h2mock':'h2/mock'}
HAL_PATHS={'q11':'hal_link','q13':'q13/hal_gate','q14':'q14/hal','h2':'h2/hal'}
FIELDS={'case':'case_id','name':'display_name','assertions':'assertions','failure_line':'failure_line',
        'commands':'commands','hal_init_calls':'hal_init_calls','error':'error','observed':'observed'}


def _load(path):return json.loads(Path(path).read_bytes())
def _same(left,right):return canonical_bytes(left)==canonical_bytes(right)


def _run(root):
    root=Path(root).resolve();integrity=verify(root)
    return root,integrity


def _case(root,row):
    if Path(row['evidence_root']).resolve()!=root:raise IntegrityError('用例指向另一个证据根')
    errors=_case_evidence(row,row['source_binding'])
    if errors:raise IntegrityError('; '.join(errors))
    refs=[r for r in row['raw_artifact_refs'] if r.get('kind')=='CASE_RESULT']
    if len(refs)!=1:raise IntegrityError('原始 CaseResult 引用不唯一')
    canonical=_load(root/refs[0]['artifact_ref'])
    canonical['raw_artifact_refs']=[*canonical['raw_artifact_refs'],refs[0]]
    canonical['evidence_root']=str(root)
    return canonical


def _control(root,optimization):
    root,integrity=_run(root);report=_load(root/'results/reference.json')
    if not all(report.get(k) for k in ('capture_complete','original_sources_unchanged','import_audit_complete')):
        raise IntegrityError('旧控制的进程、源码或实际运行时导入证明不完整')
    if report['group']!='bsp' or report['optimization_requested']!=optimization:
        raise IntegrityError('旧控制不是所声明的 BSP 优化 Cell')
    return dict(root=root,integrity=integrity,report=report,
                tree=root/report['legacy_output']/'tree',trace=_load(root/report['trace_artifact']))


def _optimization(control,fixture,optimization,*,required_define=None,forbidden_define=None):
    found=[]
    for process in control['trace']['processes']:
        if Path(process.get('executable_path','')).name.lower()!='armcc.exe':continue
        argv=process.get('effective_argv',[])
        if not any(Path(str(a)).name==fixture for a in argv):continue
        if required_define and required_define not in argv:continue
        if forbidden_define and forbidden_define in argv:continue
        found.append(process)
    if len(found)!=1:
        return dict(status='NOT_VERIFIED',reason='旧实际编译进程不唯一',matches=len(found))
    row=found[0];actual=[x for x in row['effective_argv'] if re.fullmatch(r'-O[0-3]',str(x))]
    return dict(status='PASS' if actual==['-'+optimization] else 'NEEDS_FIX',
                process_capture_id=row.get('capture_id'),pid=row['pid'],actual=actual,
                executable_sha256=row['executable_sha256'])


def _assertion_sources(control,case):
    adaptation=_load(control['tree']/'legacy_path_adaptation.json')
    files=adaptation['files'];mapping=adaptation['mapping'];rows=[]
    for source in case['case_spec']['assertion_sources']:
        logical=source['source_path'];path=control['tree']/logical
        if not path.is_file():
            rows.append(dict(source=logical,status='NOT_VERIFIED',reason='旧执行树无该源'));continue
        actual=raw_sha256(path);change=files.get(logical)
        expected=source['sha256'];original=control['tree']/logical
        if change:
            same=change['before']==expected and change['after']==actual
        else:same=actual==expected
        # C/头文件只允许冻结 relocation_map 所列字面路径替换。
        mechanical=None
        if Path(logical).suffix in {'.c','.h','.inc'}:
            refs=[r for r in case['raw_artifact_refs'] if r.get('kind')=='ASSERTION_SOURCE' and r.get('logical_path')=='tests/original/'+logical.removeprefix('Tests/QspiFlashQ1/')]
            if len(refs)==1:
                original=Path(case['evidence_root'])/refs[0]['artifact_ref'];text=original.read_bytes().decode('utf-8')
                for before,after in sorted(mapping.items(),key=lambda item:-len(item[0])):text=text.replace(before,after)
                mechanical=text.encode('utf-8')==path.read_bytes();same &= mechanical
        rows.append(dict(source=logical,status='PASS' if same else 'NEEDS_FIX',
                         original_sha256=expected,legacy_working_sha256=actual,mechanical_path_only=mechanical))
    return rows


def compare_p2(legacy_o0,legacy_o2,core,hal,diagnostics,output):
    """保留两种实际优化；旧固定 O2 HAL 不冒充原 O0 覆盖。"""
    controls={o:_control(p,o) for o,p in [('O0',legacy_o0),('O2',legacy_o2)]}
    packages={};inputs=[]
    for kind,path in [('core',core),('hal',hal),('diagnostics',diagnostics)]:
        root,integrity=_run(path);value=_load(root/('results/p2-'+kind+'.json'))
        if value['status']!='PASS':raise IntegrityError('新执行包未通过原始专项')
        wanted={'core':{'q11','q12','q13','q14','r2'},'hal':{'q11','q13','q14','h2'},'diagnostics':set(MOCK_PATHS)-{'q11','q12','q13','q14','r2'}}[kind]
        if {(r['profile'],r['optimization']) for r in value['rows']}!={(p,o) for p in wanted for o in ('O0','O2')}:
            raise IntegrityError('接受矩阵缺少或重复 Cell')
        packages[kind]=(root,value);inputs.append(dict(kind=kind,root=str(root),manifest_sha256=integrity['manifest_sha256']))
    comparisons=[];extensions=[]
    for kind,(root,package) in packages.items():
        for cell in package['rows']:
            profile,opt=cell['profile'],cell['optimization'];control=controls[opt]
            if cell['runtime_id']!=control['report']['runtime_id']:raise IntegrityError('新旧 Python/包原字节不相同')
            if kind=='hal':
                if opt=='O0':
                    extensions.extend(dict(profile=profile,case_id=c['case_id'],status=c['status'],relation='EXTENDED_COVERAGE_OLD_O0_NOT_RUN') for c in cell['cases']);continue
                old=_load(control['tree']/'output/QspiFlashQ1'/HAL_PATHS[profile]/'results.json')
                for case in cell['cases']:
                    case=_case(root,case)
                    raw=case['observations']['original_observation'];name=case['native_case_id']
                    prior=old[name] if profile in {'q13','q14'} else old
                    comparisons.append(dict(suite='REAL_HAL',profile=profile,optimization=opt,case_id=case['case_id'],
                        equal=_same(raw,prior),old_observation=prior,new_observation=raw,
                        new_runtime_marker=case['terminal_marker_seen'],status='PASS' if _same(raw,prior) and case['status']=='PASS' else 'NEEDS_FIX'))
                continue
            old=_load(control['tree']/'output/QspiFlashQ1'/MOCK_PATHS[profile]/'results.json')['rows']
            current={c['native_case_id']:c for c in (_case(root,r) for r in cell['results'])}
            if len(current)!=len(old) or set(current)!={c['case'] for c in old}:raise IntegrityError('逐例 ID 缺失或重复')
            first=next(iter(current.values()));fixture=Path(first['case_spec']['test_path']).name
            required={'r2':'-DQSPI_Q14_R1_TEST','quad30':'-DQSPI_QUAD_ID_DIAGNOSTIC=30000000','quad120':'-DQSPI_QUAD_ID_DIAGNOSTIC=120000000',
                      'h1backup':'-DQSPI_H1_BACKUP','h1backup120':'-DQSPI_H1_BACKUP120','h1write':'-DQSPI_H1_WRITE'}.get(profile)
            flags=_optimization(control,fixture,opt,required_define=required,forbidden_define='-DQSPI_Q14_R1_TEST' if profile=='q14' else None)
            compiled=_load(root/'records/tools'/(first['compile_record_ids'][0]+'.json'))
            flags['new_compiler_sha256']=compiled['compiler_sha256']
            if flags.get('executable_sha256')!=compiled['compiler_sha256']:
                flags['status']='NEEDS_FIX';flags['reason']='新旧实际 ARMCC 字节不同或旧命令证明缺失'
            source_proof=_assertion_sources(control,first)
            for prior in old:
                case=current[prior['case']];raw=case['observations'];differences=[]
                for old_key,new_key in FIELDS.items():
                    if old_key in prior and not _same(prior[old_key],raw.get(new_key)):differences.append(dict(field=old_key,old=prior[old_key],new=raw.get(new_key)))
                if not _same(prior['pass'],raw['original_pass_predicate']):differences.append(dict(field='pass',old=prior['pass'],new=raw['original_pass_predicate']))
                complete=(flags['status']=='PASS' and all(r['status']=='PASS' for r in source_proof) and case['terminal_marker_seen'])
                comparisons.append(dict(suite='MOCK',profile=profile,optimization=opt,case_id=case['case_id'],
                    old_native_id=prior['case'],equal=not differences,differences=differences,
                    old_assertions=prior['assertions'],new_assertions=case['assertion_count'],
                    status='PASS' if complete and not differences and case['status']=='PASS' else 'NOT_VERIFIED' if not complete else 'NEEDS_FIX',
                    compiler_optimization=flags,source_proof=source_proof))
    report=dict(schema_version=1,status='NEEDS_FIX' if any(r['status']=='NEEDS_FIX' for r in comparisons) else 'NOT_VERIFIED',
        scope='P2_SELECTED_OLD_CONTROL_AND_NEW_CASE_SEMANTICS; NOT_FULL_P4',inputs=inputs,
        controls=[dict(optimization=o,root=str(c['root']),manifest_sha256=c['integrity']['manifest_sha256']) for o,c in controls.items()],
        cases=comparisons,extensions=extensions,observed_rows=len(comparisons),all_observed_equal=all(c['equal'] for c in comparisons),
        selected_semantics_status='PASS' if comparisons and all(c['status']=='PASS' for c in comparisons) else 'NOT_VERIFIED',
        limitations=['PC15与COEX32另行对照；未纳入此报告。','本桥接不宣称新旧Adapter字节相同。',
                     '完整flags/私有cfgDigest另由native_config_audit重算；本报告只绑定旧实际优化、源与逐例语义。',
                     'HAL原来固定O2；新O0仅扩展覆盖，不伪装原始覆盖。'],hardware='NOT_RUN')
    write_new(Path(output),report)
    return report
