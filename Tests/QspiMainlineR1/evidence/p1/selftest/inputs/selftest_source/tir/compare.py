"""逐例及输入证据比较；兼容布尔值不能代替输入证明。"""
from __future__ import annotations
from pathlib import Path
from .hashes import (IntegrityError, ensure_unique_paths, raw_sha256, resolve_inside,
                     strict_loads, validate_logical_path)

STATUSES = {'PASS', 'FAIL', 'ERROR', 'NOT_RUN', 'TIMEOUT', 'NOT_APPLICABLE', 'INVALID'}
KINDS = {'EXECUTED_COUNTER', 'STATIC_SITES', 'NOT_RECORDED'}
ROLES = {'TEST', 'ASSERTION', 'ADAPTER', 'TOOL', 'CONFIG', 'PRODUCT'}
REQUIRED_ROLES = {'TEST', 'ADAPTER', 'TOOL', 'CONFIG'}
OUTCOME_FIELDS = ('status', 'assertion_count', 'assertion_count_kind', 'first_failure',
                  'observations', 'source_binding', 'terminal_marker_seen', 'terminal_marker')


def _key(row):
    key = tuple(row[n] for n in ('suite_id', 'profile', 'case_id', 'optimization'))
    if type(key[2]) not in (str, int) or any(type(v) is not str or not v for v in (key[0], key[1], key[3])):
        raise ValueError('用例身份不能使用布尔/浮点 ID')
    return key


def case_index(rows: list[dict]) -> dict[tuple, dict]:
    result = {}
    for row in rows:
        key = _key(row)
        if key in result or row['status'] not in STATUSES:
            raise ValueError(f'重复 ID 或未知状态: {key}')
        count = row.get('assertion_count')
        if count is not None and (type(count) is not int or count < 0):
            raise ValueError('断言计数必须非负或 null')
        result[key] = row
    return result


def _bindings(spec):
    root = Path(spec['root']).resolve(strict=True)
    reference = spec['manifest']
    path = resolve_inside(root, reference['artifact_ref'])
    if raw_sha256(path) != reference['sha256']:
        raise IntegrityError('输入清单原字节摘要失配')
    manifest = strict_loads(path.read_bytes())
    if manifest.get('schema_version') != 1:
        raise IntegrityError('输入绑定版本未知')
    rows = manifest['files']
    ensure_unique_paths(r['path'] for r in rows)
    ensure_unique_paths(r['logical_path'] for r in rows)
    files = {}
    for row in rows:
        logical = validate_logical_path(row['logical_path'])
        source = resolve_inside(root, row['path'])
        if row['role'] not in ROLES or type(row['bytes']) is not int or row['bytes'] < 0:
            raise IntegrityError('输入角色/长度无效')
        if source.stat().st_size != row['bytes'] or raw_sha256(source) != row['sha256']:
            raise IntegrityError(f'输入原字节变化: {logical}')
        files[logical] = row
    if not REQUIRED_ROLES <= {r['role'] for r in rows}:
        raise IntegrityError('缺少测试/适配器/工具/配置绑定')
    cases = {}
    for row in manifest['cases']:
        identity = _key(row)
        if identity in cases:
            raise IntegrityError('输入清单存在重复 CaseSpec')
        binding = row['source_binding']
        test, assertions = binding['test_source'], binding['assertion_sources']
        if test not in files or files[test]['role'] != 'TEST' or not assertions:
            raise IntegrityError('测试源或断言来源缺失')
        if len(assertions) != len(set(assertions)):
            raise IntegrityError('重复断言来源')
        for source in assertions:
            if source not in files or files[source]['role'] not in {'TEST', 'ASSERTION'}:
                raise IntegrityError('断言引用没有实际文件绑定')
        if not binding.get('expected_terminal_marker'):
            raise IntegrityError('未声明终结标记')
        cases[identity] = binding
    return {'files': files, 'cases': cases}


def _proof(spec, a, b):
    if spec is None:
        return ['缺少实际输入绑定；布尔值不构成证明'], {}, {}
    errors = []
    try:
        left, right = _bindings(spec['left']), _bindings(spec['right'])
        for side, cases in ((left, a), (right, b)):
            if set(side['cases']) != set(cases):
                errors.append('实际结果与冻结 CaseSpec 集合不一致')
        x = {p: (r['role'], r['bytes'], r['sha256']) for p, r in left['files'].items() if r['role'] != 'PRODUCT'}
        y = {p: (r['role'], r['bytes'], r['sha256']) for p, r in right['files'].items() if r['role'] != 'PRODUCT'}
        if x != y:
            errors.append('测试/断言/适配器/工具/配置实际输入不相同')
        return errors, left['cases'], right['cases']
    except (ValueError, KeyError, TypeError, OSError) as error:
        return [f'输入绑定无法验证: {error}'], {}, {}


def _case_evidence(row, binding):
    errors = []
    kind, count = row.get('assertion_count_kind'), row.get('assertion_count')
    if kind not in KINDS or (kind == 'NOT_RECORDED' and count is not None):
        errors.append('缺少或冲突的断言计数类型')
    if row.get('source_binding') != binding or binding is None:
        errors.append('实际用例未绑定冻结测试/断言来源')
    if row['status'] == 'PASS':
        if not row.get('terminal_marker_seen') or binding is None or row.get('terminal_marker') != binding.get('expected_terminal_marker'):
            errors.append('PASS 缺少已声明的终结标记')
        if row.get('first_failure') is not None:
            errors.append('PASS 与首错记录冲突')
    refs = row.get('raw_artifact_refs')
    if not refs:
        errors.append('缺少原始结果证据引用')
    else:
        result_record_seen = False
        for ref in refs:
            try:
                path = resolve_inside(Path(row['evidence_root']), ref['artifact_ref'])
                if raw_sha256(path) != ref['sha256']:
                    raise IntegrityError('结果证据摘要失配')
                if ref.get('kind') == 'CASE_RESULT':
                    original = strict_loads(path.read_bytes())
                    if _key(original) != _key(row) or any(original.get(field) != row.get(field) for field in OUTCOME_FIELDS):
                        raise IntegrityError('比较值与原始结果记录不一致')
                    result_record_seen = True
            except (ValueError, KeyError, TypeError, OSError) as error:
                errors.append(f'结果证据引用无效: {error}')
        if not result_record_seen:
            errors.append('没有可复核的 CASE_RESULT 原始记录')
    return errors


def compare_cases(left: list[dict], right: list[dict], inputs_compatible: bool,
                  *, input_bindings: dict | None = None) -> dict:
    """旧布尔参数仍接受；完整通过必须取得输入与原始结果证明。"""
    a, b = case_index(left), case_index(right)
    errors, left_cases, right_cases = _proof(input_bindings, a, b)
    if inputs_compatible is not True:
        errors.append('调用者未声明输入兼容')
    compatible = inputs_compatible is True and not errors
    pairs = []
    incomplete = not compatible
    for key in sorted(a.keys() | b.keys(), key=repr):
        x, y = a.get(key), b.get(key)
        equal = bool(x is not None and y is not None and all(x.get(f) == y.get(f) for f in OUTCOME_FIELDS))
        issues = []
        for row, bindings in ((x, left_cases), (y, right_cases)):
            if row is not None:
                issues.extend(_case_evidence(row, bindings.get(key)))
        blocked = x is None or y is None or bool(issues) or any(z['status'] in {'NOT_RUN', 'ERROR', 'TIMEOUT', 'INVALID'} for z in (x, y) if z)
        incomplete |= blocked
        pairs.append({'key': list(key), 'equal': equal, 'left_status': x['status'] if x else None,
                      'right_status': y['status'] if y else None, 'missing': x is None or y is None,
                      'evidence_errors': issues})
    differences = [p for p in pairs if not p['equal']]
    all_pass = bool(pairs) and all(p['left_status'] == p['right_status'] == 'PASS' for p in pairs)
    status = 'BLOCKED' if incomplete else 'NEEDS_FIX' if differences else 'PASS' if all_pass else 'NOT_VERIFIED'
    return {'status': status, 'inputs_compatible_requested': inputs_compatible,
            'inputs_compatible': compatible, 'input_proof_errors': errors, 'pairs': pairs,
            'observed_outcome_equivalence': not differences,
            'outcome_equivalence': not differences and compatible and not incomplete,
            'coverage_verdict': 'INCOMPLETE_COVERAGE' if incomplete or not pairs else 'COMPLETE',
            'result': 'FULL_PASS' if status == 'PASS' else 'INCOMPLETE_COVERAGE' if incomplete else
                      'DIFFERENT' if differences else 'EQUIVALENT_WITH_FAILURES',
            'missing_cases': [p for p in pairs if p['missing']], 'differences': differences}
