"""逐例核对真实旧 V3 控制；旧入口未执行时保留阻塞。"""
import ast
from collections import Counter
import json
from pathlib import Path

from .adapters.v3_product import PROFILES, HISTORY_PROFILES
from .compare import _case_evidence
from .evidence import verify, write_new
from .hashes import IntegrityError, canonical_bytes, raw_sha256


def _read(path):
    return json.loads(Path(path).read_bytes())


def _observations(path):
    rows = {}
    for line in path.read_text(encoding='utf-8', errors='replace').splitlines():
        if not line.startswith(("{'optimization':", '{"optimization":')):
            continue
        row = ast.literal_eval(line)
        native = row.get('id', row.get('case'))
        key = (row['optimization'], str(native))
        if key in rows:
            raise IntegrityError('旧控制日志有重复用例：' + repr(key))
        rows[key] = row
    return rows


def compare_v3(legacy_root, candidate_root, output):
    """仅比较旧 candidate 控制；main/candidate 等价另由严格比较器证明。"""
    legacy_root, candidate_root, output = map(Path, (legacy_root, candidate_root, output))
    legacy_root, candidate_root = legacy_root.resolve(), candidate_root.resolve()
    seals = dict(legacy=verify(legacy_root), candidate=verify(candidate_root))
    reference = _read(legacy_root/'results/reference.json')
    if reference['group'] != 'v3' or not all(reference.get(k) for k in
            ('capture_complete', 'original_sources_unchanged', 'import_audit_complete')):
        raise IntegrityError('独立旧 V3 控制不完整')
    old_output = legacy_root/reference['legacy_output']
    trace = _read(legacy_root/reference['trace_artifact'])
    runs = _read(old_output/'runs.json')
    old_runs = {Path(row['log']).stem: row for row in runs}
    aggregate = _read(candidate_root/'results/p3-product.json')
    mappings, source_cache = [], {}
    for row in aggregate['rows']:
        profile, optimization = row['profile'], row['optimization']
        script, entry, folder, fixture = PROFILES[profile]
        old_run = old_runs.get(folder)
        log = old_output/(folder+'.log')
        observations = _observations(log) if old_run is not None else {}
        source_tree = old_output/('historical_tree' if profile in HISTORY_PROFILES or profile=='usb_trace' else 'tree')
        for case in row['cases']:
            errors = _case_evidence(case, case['source_binding'])
            if errors:
                raise IntegrityError('; '.join(errors))
            source_rows = []
            for source in case['case_spec']['assertion_sources']:
                key = (str(source_tree), source['source_path'], source['sha256'])
                if key not in source_cache:
                    file = source_tree/source['source_path']
                    digest = raw_sha256(file) if file.is_file() else None
                    source_cache[key] = dict(source_path=source['source_path'],
                        expected_sha256=source['sha256'], actual_sha256=digest,
                        status='PASS' if digest==source['sha256'] else 'NOT_VERIFIED')
                source_rows.append(source_cache[key])
            native_id = case['native_case_id']
            old = observations.get((optimization, str(native_id)))
            observed = case['observations']['original_observation']
            old_body = {k:v for k,v in (old or {}).items() if k not in {'optimization','id','case','name'}}
            equal = old is not None and canonical_bytes(old_body)==canonical_bytes(observed)
            # 选择真正写入该旧 profile 输出目录的 ARMCC 进程，不能用外层标签替代实际参数。
            processes = []
            for process in trace['processes']:
                if Path(process.get('executable_path','')).name.lower()!='armcc.exe':
                    continue
                argv = process.get('effective_argv', [])
                if not any(Path(str(a)).name==Path(fixture).name for a in argv):
                    continue
                prefix = str(old_output/folder).replace('\\','/').lower()+'/'
                if not any(str(a).replace('\\','/').lower().startswith(prefix) for a in argv):
                    continue
                actual = [a for a in argv if a in {'-O0','-O1','-O2','-O3'}]
                if actual==['-'+optimization]:
                    processes.append(dict(capture_id=process['capture_id'], argv=argv,
                        executable_sha256=process['executable_sha256'], exit_code=process.get('exit_code')))
            sources_valid = all(s['status']=='PASS' for s in source_rows)
            old_status = ('PASS' if old.get('pass') else 'FAIL') if old else 'NOT_RUN'
            if old is None:
                verdict = 'BLOCKED'
                reason = '旧入口未产生该用例观察；新的成功仅为新增覆盖，不追认旧执行'
            elif not equal or not sources_valid or len(processes)!=1:
                verdict = 'NOT_VERIFIED'
                reason = '需独立审核语义、源字节或实际编译链差异'
            else:
                verdict, reason = 'PASS', '原观察字段、断言源字节和实际优化记录一致'
            refs = [r for r in case['raw_artifact_refs'] if r['kind']=='CASE_RESULT']
            mappings.append(dict(profile=profile, optimization=optimization, native_case_id=native_id,
                case_id=case['case_id'], new_status=case['status'], old_status=old_status,
                mapping_status=verdict, reason=reason, observations_equal=equal,
                old_observation=old, new_original_observation=observed,
                old_process_exit_code=old_run['code'] if old_run else None,
                old_log=dict(artifact_ref=str(log.relative_to(legacy_root)),sha256=raw_sha256(log)) if log.is_file() else None,
                old_compile_processes=processes, assertion_sources=source_rows,
                new_case_result=refs[0], new_attempt_id=case['attempt_id'], hardware='NOT_RUN'))
    states = dict(Counter(m['mapping_status'] for m in mappings))
    result = dict(schema_version=1, phase='P4', status='BLOCKED' if states.get('BLOCKED') else 'NOT_VERIFIED',
        scope='candidate old/new V3 per-case observations; main/candidate proof is separate',
        inputs=dict(legacy_root=str(legacy_root),candidate_root=str(candidate_root),seals=seals),
        rows=len(mappings), mapping_statuses=states, mappings=mappings, hardware='NOT_RUN',
        selected_observation_equivalence=all(m['mapping_status']=='PASS' for m in mappings),
        complete_equivalence=False,
        independent_review_required=['full compile flags and dependency closure',
            'observer and instruction/wall-time budgets', 'old/new adapter semantic differences'])
    write_new(output, result)
    return result
