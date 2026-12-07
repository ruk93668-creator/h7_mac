"""已封存 V3 双侧全矩阵比较；历史失败保留为失败，不替代旧框架等价审查。"""
from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path
import sys

from .adapters.v3_product import HISTORY_PROFILES, PROFILES, _support
from .compare import compare_cases
from .evidence import verify, write_new
from .hashes import IntegrityError, raw_sha256, strict_loads

MAIN = 'ad559e33c7bb9985be1f5d968069dd32b50ab237'
CANDIDATE = '3f02925785c0dfda3fadbd155b01abcf46fd0e32'


def expected_ids():
    support = _support()
    counts = {'media_lease': 35, 'uvc_reader': 11, 'dispatcher': 2, 'storage_fs': 2, 'usb_trace': 2}
    return {name: tuple(HISTORY_PROFILES[name][5]) if name in HISTORY_PROFILES else
            tuple(support.PRODUCT_IDS) if name == 'product' else
            tuple(support.RAW_IDS) if name == 'raw' else tuple(range(counts[name])) for name in PROFILES}


def validate_matrix(aggregate):
    """要求每个原始选择器均出现，禁止两侧同时漏项后得到空洞的一致结论。"""
    expected = expected_ids()
    rows = aggregate.get('rows', [])
    required = {(profile, mode) for profile in expected for mode in ('O0', 'O2')}
    actual = [(row.get('profile'), row.get('optimization')) for row in rows]
    if len(actual) != len(required) or set(actual) != required:
        raise IntegrityError('V3 matrix is missing or duplicates a required profile/optimization')
    for row in rows:
        ids = [str(case.get('native_case_id')) for case in row.get('cases', [])]
        if ids != [str(value) for value in expected[row['profile']]]:
            raise IntegrityError('V3 original native selector is missing, reordered or duplicated: ' + row['profile'])
    return {(row['profile'], row['optimization']): row for row in rows}


def compare_product(main_root, candidate_root, output):
    """完整输入证明和原始 CaseResult 支持的 main/candidate 比较，不执行测试或修改封包。"""
    roots = {'main': Path(main_root).resolve(), 'candidate': Path(candidate_root).resolve()}
    sources = [Path(__file__), Path(__file__).with_name('compare.py'),
               Path(__file__).parent / 'adapters/v3_product.py',
               Path(__file__).parents[1] / 'fixtures/v3_support.py']
    auditor = [{'source_path': str(path), 'sha256': raw_sha256(path)} for path in sources]
    python_hash = raw_sha256(sys.executable)
    seals = {side: verify(root) for side, root in roots.items()}
    matrices = {}
    for side, root in roots.items():
        plan = strict_loads((root / 'inputs/plan.json').read_bytes())
        if plan.get('variant') != side or plan.get('product_revision') != (MAIN if side == 'main' else CANDIDATE):
            raise IntegrityError('V3 comparison input does not match the frozen main/candidate role')
        matrices[side] = validate_matrix(strict_loads((root / 'results/p3-product.json').read_bytes()))
    comparisons = []
    for key in sorted(matrices['main']):
        left, right = matrices['main'][key], matrices['candidate'][key]
        result = compare_cases(left['cases'], right['cases'], True, input_bindings={
            'left': left['comparison_binding'], 'right': right['comparison_binding']})
        comparisons.append({'profile': key[0], 'optimization': key[1], 'native_cases': len(left['cases']), **result})
    native = {side: dict(Counter(case['status'] for row in matrix.values() for case in row['cases']))
              for side, matrix in matrices.items()}
    verdicts = dict(Counter(row['status'] for row in comparisons))
    incomplete = any(row['coverage_verdict'] != 'COMPLETE' for row in comparisons)
    equivalent = all(row['outcome_equivalence'] for row in comparisons)
    status = 'BLOCKED' if incomplete else 'NEEDS_FIX' if not equivalent else 'NOT_VERIFIED' if native['main'].get('FAIL') else 'PASS'
    report = {'schema_version': 1, 'status': status,
              'scope': 'V3_NEW_ADAPTER_MAIN_CANDIDATE_ONLY; NOT old/new framework equivalence or full P3 admission',
              'roots': {side: str(root) for side, root in roots.items()}, 'seals': seals,
              'expected_profiles': list(PROFILES), 'expected_optimizations': ['O0', 'O2'],
              'cells': len(comparisons), 'native_cases_per_side': sum(row['native_cases'] for row in comparisons),
              'actual_native_statuses': native, 'cell_verdicts': verdicts,
              'outcome_equivalence': equivalent, 'coverage_complete': not incomplete,
              'historical_failures_counted_as_pass': False, 'comparisons': comparisons,
              'auditor_sources': auditor, 'python': {'executable_path': sys.executable, 'sha256': python_hash},
              'hardware': 'NOT_RUN'}
    for side, root in roots.items():
        after = verify(root)
        if after != seals[side]:
            raise IntegrityError('V3 source package changed during comparison')
    for path, binding in zip(sources, auditor):
        if raw_sha256(path) != binding['sha256']:
            raise IntegrityError('comparison implementation changed during evaluation')
    if raw_sha256(sys.executable) != python_hash:
        raise IntegrityError('comparison interpreter changed during evaluation')
    write_new(Path(output), report)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--main', type=Path, required=True)
    parser.add_argument('--candidate', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args(argv)
    result = compare_product(args.main, args.candidate, args.output)
    print({key: result[key] for key in ('status', 'cells', 'native_cases_per_side', 'actual_native_statuses',
                                      'outcome_equivalence', 'coverage_complete')})
    return int(result['status'] not in {'PASS', 'NOT_VERIFIED'})


if __name__ == '__main__':
    raise SystemExit(main())
