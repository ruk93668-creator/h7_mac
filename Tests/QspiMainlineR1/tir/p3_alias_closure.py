"""已封存输入清单的显式 alias 派生视图；原清单缺口及原 BLOCKED 结果保持不变。"""
from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path
import shutil
import sys
import uuid

from .comparison_aliases import normalize_manifest
from .compare import compare_cases
from .evidence import seal, verify, write_new
from .hashes import IntegrityError, raw_sha256, resolve_inside, strict_loads, structural_digest
from .p3_product_compare import MAIN, CANDIDATE, validate_matrix
from .runner import Runner


def execution_fingerprint(root, matrix):
    """绑定原 C 源、真实编译 argv 及原观察；只读，不生成新执行身份。"""
    compiles, cases, observations = [], [], []
    for path in sorted((root / 'records/tools').glob('*.json')):
        record = strict_loads(path.read_bytes())
        if record.get('kind') == 'COMPILE':
            compiles.append({'record_id': record['record_id'], 'raw_record_sha256': raw_sha256(path),
                'translation_unit': record['translation_unit'], 'argv_raw': record['argv_raw'],
                'compiler_sha256': record['compiler_sha256'], 'expected_unit_id': record['expected_unit_id'],
                'dependency_manifest_id': record['dependency_manifest_id'],
                'dependency_files_digest': structural_digest('tir.alias-compile-dependencies', record['dependency_files'])})
    for key in sorted(matrix):
        for case in matrix[key]['cases']:
            refs = [ref for ref in case['raw_artifact_refs'] if ref['kind'] == 'CASE_RESULT']
            if len(refs) != 1 or Path(case['evidence_root']).resolve() != root:
                raise IntegrityError('source CaseResult does not have a unique original record binding')
            if raw_sha256(resolve_inside(root, refs[0]['artifact_ref'])) != refs[0]['sha256']:
                raise IntegrityError('source CaseResult changed before metadata closure')
            identity = {name: case[name] for name in ('suite_id', 'profile', 'case_id', 'optimization')}
            cases.append({**identity, 'record_id': case['record_id'], 'raw_record_sha256': refs[0]['sha256']})
            observations.append({**identity, 'observations': case['observations']})
    return {'compile_records': len(compiles), 'case_records': len(cases),
        'actual_code_argv_configuration_digest': structural_digest('tir.alias-original-code-argv', compiles),
        'original_case_records_digest': structural_digest('tir.alias-original-cases', cases),
        'original_observations_digest': structural_digest('tir.alias-original-observations', observations),
        'meaning': 'Existing sealed execution only; no C test, compiler or emulator is executed by this closure'}


def derive_and_compare(main_root, candidate_root, output):
    roots = {'main': Path(main_root).resolve(strict=True), 'candidate': Path(candidate_root).resolve(strict=True)}
    seals = {side: verify(root) for side, root in roots.items()}
    request = {'scope': 'EXPLICIT_EQUAL_CONTENT_ALIAS_METADATA_CLOSURE',
               'source_roots': {side: str(root) for side, root in roots.items()},
               'source_seals': seals, 'hardware': 'NOT_RUN', 'product_tests_reexecuted': False}
    runner = Runner.create(Path(output), plan_digest=structural_digest('tir.p3-alias-closure-plan', request),
                           run_id='alias-' + uuid.uuid4().hex[:12])
    sources = [Path(__file__), Path(__file__).with_name('comparison_aliases.py'),
               Path(__file__).with_name('compare.py'), Path(__file__).with_name('p3_product_compare.py')]
    source_hashes = [raw_sha256(path) for path in sources]
    python_hash = raw_sha256(sys.executable)
    matrix, views, ledgers, fingerprints = {}, {}, [], {}
    try:
        write_new(runner.root / 'inputs/request.json', request)
        for path, expected in zip(sources, source_hashes):
            target = runner.root / 'inputs/auditor' / path.name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
            if raw_sha256(target) != expected: raise IntegrityError('closure implementation copy changed')
        for side, root in roots.items():
            original_seal = strict_loads((root / 'manifest.json').read_bytes())
            entries = {row['path']: row for row in original_seal['files']}
            plan = strict_loads((root / 'inputs/plan.json').read_bytes())
            if plan.get('variant') != side or plan.get('product_revision') != (MAIN if side == 'main' else CANDIDATE):
                raise IntegrityError('alias closure input does not match the frozen side/revision')
            matrix[side] = validate_matrix(strict_loads((root / 'results/p3-product.json').read_bytes()))
            fingerprints[side] = execution_fingerprint(root, matrix[side])
            write_new(runner.root / ('inputs/original/' + side + '/source_manifest.json'), original_seal)
            for key, row in matrix[side].items():
                binding = row['comparison_binding']
                if Path(binding['root']).resolve() != root:
                    raise IntegrityError('original cell comparison binding points outside its source run')
                ref = binding['manifest']; entry = entries.get(ref['artifact_ref'])
                original = resolve_inside(root, ref['artifact_ref'])
                if not entry or entry['sha256'] != ref['sha256'] or raw_sha256(original) != ref['sha256']:
                    raise IntegrityError('original comparison input manifest is not bound to the source seal')
                prefix = side + '/' + key[0] + '-' + key[1]
                copied = runner.root / ('inputs/original/' + prefix + '.json')
                copied.parent.mkdir(parents=True, exist_ok=True); shutil.copyfile(original, copied)
                if raw_sha256(copied) != ref['sha256']:
                    raise IntegrityError('original manifest copy changed')
                manifest = strict_loads(original.read_bytes())
                normalized, ledger = normalize_manifest(root, manifest)
                for item in manifest['files']:
                    bound = entries.get(item['path'])
                    if not bound or bound['sha256'] != item['sha256'] or bound['bytes'] != item['bytes']:
                        raise IntegrityError('comparison input source is not bound to the original full seal')
                derived_files = []
                for item in normalized['files']:
                    identity = structural_digest('tir.alias-view-input', {k: item[k] for k in ('logical_path', 'role', 'bytes', 'sha256')})
                    relative = 'inputs/blobs/' + identity + '.bin'
                    target = runner.root / relative
                    source = resolve_inside(root, item['path'])
                    if not target.exists():
                        target.parent.mkdir(parents=True, exist_ok=True); shutil.copyfile(source, target)
                    if target.stat().st_size != item['bytes'] or raw_sha256(target) != item['sha256']:
                        raise IntegrityError('derived comparison view raw input changed')
                    derived_files.append({**item, 'path': relative})
                derived = {**normalized, 'files': derived_files}
                view_path = runner.root / ('inputs/views/' + prefix + '.json')
                write_new(view_path, derived)
                ledger.update(side=side, profile=key[0], optimization=key[1],
                    original_input_manifest={'source_artifact_ref': ref['artifact_ref'], 'sha256': ref['sha256'],
                        'copied_artifact_ref': copied.relative_to(runner.root).as_posix()},
                    derived_input_manifest={'artifact_ref': view_path.relative_to(runner.root).as_posix(),
                        'sha256': raw_sha256(view_path)}, source_full_manifest_sha256=seals[side]['manifest_sha256'])
                write_new(runner.root / ('results/alias_ledgers/' + prefix + '.json'), ledger)
                ledgers.append(ledger)
                views[side, key] = {'root': str(runner.root), 'manifest': ledger['derived_input_manifest']}
        comparisons = []
        for key in sorted(matrix['main']):
            left, right = matrix['main'][key], matrix['candidate'][key]
            result = compare_cases(left['cases'], right['cases'], True,
                input_bindings={'left': views['main', key], 'right': views['candidate', key]})
            comparisons.append({'profile': key[0], 'optimization': key[1], 'native_cases': len(left['cases']), **result})
        native = {side: dict(Counter(case['status'] for row in rows.values() for case in row['cases']))
                  for side, rows in matrix.items()}
        equivalent = all(row['outcome_equivalence'] for row in comparisons)
        complete = all(row['coverage_verdict'] == 'COMPLETE' for row in comparisons)
        result = {**request, 'schema_version': 1, 'status': 'NOT_VERIFIED' if equivalent and complete else 'BLOCKED',
                  'original_manifest_format_status': 'NEEDS_FIX', 'original_comparison_status': 'BLOCKED',
                  'original_case_results_modified': False, 'original_input_manifests_modified': False,
                  'original_execution_fingerprints': fingerprints,
                  'interpretation': 'Only the explicitly derived normalized input/observation view is proved; original invalid manifests remain NEEDS_FIX for review',
                  'cells': len(comparisons), 'native_cases_per_side': sum(row['native_cases'] for row in comparisons),
                  'actual_native_statuses': native, 'outcome_equivalence': equivalent, 'coverage_complete': complete,
                  'cell_verdicts': dict(Counter(row['status'] for row in comparisons)),
                  'collapsed_alias_groups': sum(len(row['groups']) for row in ledgers),
                  'affected_source_cells': sum(bool(row['groups']) for row in ledgers),
                  'historical_failures_counted_as_pass': False, 'comparisons': comparisons,
                  'auditor_sources': [{'source_path': str(path), 'sha256': sha} for path, sha in zip(sources, source_hashes)],
                  'python': {'executable_path': sys.executable, 'sha256': python_hash}}
        for side, root in roots.items():
            if verify(root) != seals[side]: raise IntegrityError('source seal changed during alias closure')
        for path, sha in zip(sources, source_hashes):
            if raw_sha256(path) != sha: raise IntegrityError('alias closure implementation changed')
        if raw_sha256(sys.executable) != python_hash: raise IntegrityError('alias closure interpreter changed')
        write_new(runner.root / 'results/closure.json', result)
    finally:
        runner.close()
    seal_result = seal(runner.root)
    return runner.root, result, seal_result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--main', type=Path, required=True)
    parser.add_argument('--candidate', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args(argv)
    root, result, integrity = derive_and_compare(args.main, args.candidate, args.output)
    print({'run': str(root), 'status': result['status'], 'original_manifest_format_status': result['original_manifest_format_status'],
           'outcome_equivalence': result['outcome_equivalence'], 'coverage_complete': result['coverage_complete'],
           'collapsed_alias_groups': result['collapsed_alias_groups'], 'seal': integrity})
    return int(result['status'] != 'NOT_VERIFIED')


if __name__ == '__main__': raise SystemExit(main())
