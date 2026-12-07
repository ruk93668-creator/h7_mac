"""将冻结 P0 逐例清单绑定到实际封存记录；不修改原测试或旧清单。"""
from collections import Counter
import json
from pathlib import Path

from .compare import _case_evidence
from .evidence import verify, write_new
from .hashes import IntegrityError, raw_sha256


ENTRIES = {
    'q11': 'run_tests.py', 'q12': 'run_read_tests.py',
    'q13': 'run_write_tests.py', 'q14': 'run_q14_tests.py',
    'r2': 'run_q14_r1_tests.py --r2', 'sfdp': 'run_sfdp_tests.py',
    'quad30': 'run_quad_id_tests.py 30', 'quad120': 'run_quad_id_tests.py 120',
    'h1backup': 'run_h1_tests.py backup', 'h1backup120': 'run_h1_tests.py backup120',
    'h1write': 'run_h1_tests.py write', 'h2mock': 'h2/run_mock.py',
}
HAL_ENTRIES = {'q11': 'run_hal_link.py', 'q13': 'run_q13_hal.py',
               'q14': 'run_q14_hal.py', 'h2': 'h2/run_hal.py'}


def _read(path):
    return json.loads(Path(path).read_bytes())


def _sources(case):
    rows = case.get('case_spec', {}).get('assertion_sources')
    if rows is not None:
        return {(r['source_path'], r['sha256']) for r in rows}
    return {(r['logical_path'].removeprefix('tests/original/'), r['sha256'])
            for r in case['raw_artifact_refs'] if r['kind'] == 'ASSERTION_SOURCE'}


def complete(inventory, registry, output):
    """每个映射必须唯一命中规范 CaseResult 与原始断言字节。"""
    inventory, registry, output = map(Path, (inventory, registry, output))
    plan, packages = _read(inventory), _read(registry)
    index, inputs, observed = {}, [], []

    def add(kind, entry, opt, native_id, root, case, result_path):
        # 部分构建适配器在包层保存根目录；只补传输定位，不改规范结果字段。
        case = dict(case, evidence_root=case.get('evidence_root', str(root)))
        if not any(r['kind']=='CASE_RESULT' for r in case['raw_artifact_refs']):
            # 早期共存汇总未附自引用；只能定位其真实已封存 record_id 文件。
            reference = Path('records')/(case['record_id']+'.json')
            original = root/reference
            stored = _read(original)
            if stored != {k:v for k,v in case.items() if k!='evidence_root'}:
                raise IntegrityError('未带自引用的汇总与原 CaseResult 不同')
            case['raw_artifact_refs'] = [*case['raw_artifact_refs'], dict(kind='CASE_RESULT',
                artifact_ref=reference.as_posix(), sha256=raw_sha256(original),bytes=original.stat().st_size)]
        key = (entry, opt, str(native_id))
        if key in index:
            raise IntegrityError('重复执行上下文：' + repr(key))
        if Path(case.get('evidence_root', root)).resolve() != root:
            raise IntegrityError('用例证据根不一致')
        errors = _case_evidence(case, case['source_binding'])
        if errors:
            raise IntegrityError('; '.join(errors))
        refs = [r for r in case['raw_artifact_refs'] if r['kind'] == 'CASE_RESULT']
        if len(refs) != 1:
            raise IntegrityError('规范 CaseResult 引用必须唯一')
        canonical = _read(root / refs[0]['artifact_ref'])
        for field in ('case_id', 'status', 'attempt_id', 'assertion_count'):
            if canonical[field] != case[field]:
                raise IntegrityError('汇总结果与规范记录不符：' + field)
        value = dict(package=kind, root=str(root), result_artifact=result_path,
                     case=canonical, case_result=refs[0], source_pairs=_sources(case))
        index[key] = value
        observed.append(value)

    for kind, package in packages.items():
        root = Path(package['root']).resolve()
        if raw_sha256(root/'manifest.json') != package['manifest_sha256']:
            raise IntegrityError('封存摘要不是冻结输入：' + kind)
        inputs.append(dict(kind=kind, root=str(root), integrity=None))
        result_path = package['result']
        result = _read(root / result_path)
        if kind in {'core', 'hal', 'diagnostics'}:
            for row in result['rows']:
                for case in row.get('results', row.get('cases', [])):
                    native_id = case['native_case_id']
                    if kind == 'hal':
                        entry = HAL_ENTRIES[row['profile']]
                        if row['profile'] in {'q11', 'h2'}:
                            native_id = 0
                    else:
                        entry = ENTRIES[row['profile']]
                    add(kind, 'Tests/QspiFlashQ1/' + entry, row['optimization'],
                        native_id, root, case, result_path)
        elif kind in {'pc_h1', 'pc_h2'}:
            entry = ('Tests/QspiFlashQ1/test_h1_backup.py' if kind == 'pc_h1'
                     else 'Tests/QspiFlashQ1/h2/test_verify_report.py')
            for case in result['results']:
                add(kind, entry, 'NOT_APPLICABLE', entry + '::' + case['case_id'],
                    root, case, result_path)
        elif kind == 'coexistence':
            for row in result['rows']:
                for case in row['cases']:
                    add(kind, 'Tests/QspiFlashQ1/Integration/run_mock.py',
                        row['optimization'], case['native_case_id'], root, case, result_path)
        else:
            raise IntegrityError('未支持的证据包：' + kind)

    mappings, used = [], set()
    for original in plan['cases']:
        key = (original['entry'], original['optimization_requested'], str(original['original_test_id']))
        if key not in index:
            raise IntegrityError('未映射原用例：' + repr(key))
        value = index[key]
        pair = (original['test_source'], original['source_sha256'])
        if pair not in value['source_pairs']:
            raise IntegrityError('原始测试源字节未绑定：' + repr(key))
        used.add(key)
        case = value['case']
        mappings.append(dict(mapping_id=original['mapping_id'], original=original,
            mapping_status='MAPPED', execution_status=case['status'],
            package=value['package'], evidence_root=value['root'],
            aggregate_artifact=value['result_artifact'], case_id=case['case_id'],
            case_result=value['case_result'], attempt_id=case['attempt_id'],
            source_sha256=original['source_sha256'], assertion_count=case['assertion_count'],
            assertion_count_kind=case['assertion_count_kind'], hardware='NOT_RUN'))
    if set(index) != used:
        raise IntegrityError('实际用例不在冻结清单：' + repr(set(index) - used))
    # 先拒绝定位/映射缺口；发布前再独立核验全部原封包，不以静态预检代替封存。
    for item in inputs:
        item['integrity'] = verify(Path(item['root']))
        if item['integrity']['manifest_sha256'] != packages[item['kind']]['manifest_sha256']:
            raise IntegrityError('最终封存摘要不是冻结输入：' + item['kind'])
    statuses = dict(Counter(row['execution_status'] for row in mappings))
    recorded = sum(row['assertion_count'] or 0 for row in mappings)
    result = dict(schema_version=1, phase='P2',
        status='NOT_VERIFIED' if statuses.get('NOT_RUN', 0) else 'PASS', mapping_status='PASS',
        scope='1511 frozen execution contexts; skips remain NOT_RUN; not hardware acceptance',
        inventory=dict(path=str(inventory), sha256=raw_sha256(inventory)),
        registry=dict(path=str(registry), sha256=raw_sha256(registry)),
        mapping_count=len(mappings), statuses=statuses, recorded_assertion_counter_sum=recorded,
        total_assertion_count='NOT_RECORDED_FOR_ALL_CASES', inputs=inputs, mappings=mappings,
        original_plan_preserved=True, hardware='NOT_RUN')
    write_new(output, result)
    return result
