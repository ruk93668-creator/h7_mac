"""主线构建与独立共存准备的正式入口；不下载、不操作实板。"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import uuid
import xml.etree.ElementTree as ET

from .adapters.coexistence import register_coex_project, validate_coex_record
from .adapters.keil_build import KeilRebuildAdapter
from .evidence import freeze_build_spec, seal, verify, write_new
from .hashes import IntegrityError, raw_sha256, strict_loads, structural_digest
from .images import compare_images, parse_elf, parse_hex
from .model import validate_record
from .planner import bind_build_plan
from .runner import Runner
from .snapshot import materialize


MAIN = 'ad559e33c7bb9985be1f5d968069dd32b50ab237'
CANDIDATE = '3f02925785c0dfda3fadbd155b01abcf46fd0e32'


def _compact_runner(output, domain, request):
    # 旧 ARMCC 工具仍受 Windows MAX_PATH 限制；标识保持唯一，缩短隔离树。
    return Runner.create(output, plan_digest=structural_digest(domain, request), run_id='B' + uuid.uuid4().hex[:12])


def run_formal_build(repo: Path, revision: str, target: str, mode: str, output: Path) -> tuple[Path, dict]:
    """正式 Target 的完整隔离重建；短运行标识只解决旧工具路径限制。"""
    if mode not in ('JPEG', 'RAW', 'CM4') or revision not in (MAIN, CANDIDATE):
        raise IntegrityError('正式构建配置不在本轮冻结矩阵内')
    if (mode == 'CM4') != (target == 'h7_mac_CM4'):
        raise IntegrityError('正式构建模式与实际 Target 不匹配')
    request = {'revision': revision, 'target': target, 'mode': mode, 'action': 'REBUILD', 'download': False}
    runner = _compact_runner(output, 'tir.p3-formal-build', request)
    try:
        snapshot = materialize(repo, revision, runner.root / 'inputs/product', readonly=False,
            paths=['CM7', 'CM4', 'Common', 'Board', 'Drivers', 'MDK-ARM', 'Middlewares', 'ThirdParty'])
        plan = KeilRebuildAdapter.prepare(snapshot.root, target, mode)
        input_id = structural_digest('tir.p3-formal-input', {'snapshot': snapshot.input_set_id,
                         'project_sha256': plan['project_sha256'], 'target': target, 'mode': mode})
        cell = 'keil/' + target + '/' + mode
        selected = next(t for t in ET.parse(plan['project']).findall('./Targets/Target') if t.findtext('TargetName') == target)
        scatter = (Path(plan['project']).parent / selected.findtext('.//LDads/ScatterFile').replace('\\', '/')).resolve()
        units, links = bind_build_plan(plan['expected_units'], {plan['expected_link_id']: plan['expected_input_units']},
            cell_id=cell, input_set_id=input_id, target=target, mode=mode, entry='linker_default',
            scatter_digest=raw_sha256(scatter), build_spec_ref='inputs/build_spec.json')
        plan['expected_units'], plan['expected_links'] = units, links
        digest = freeze_build_spec(runner.root, 'inputs/build_spec.json', plan)
        attempt = runner.attempts.allocate(cell, input_id, digest, [u['unit_id'] for u in units],
            [plan['expected_link_id']], build_spec_ref='inputs/build_spec.json', expected_units=units,
            expected_links={link['expected_link_id']: link['ordered_unit_inputs'] for link in links}, expected_link_specs=links)
        record = KeilRebuildAdapter(runner.processes, runner.root,
            {'cell_id': cell, 'input_set_id': input_id, 'attempt_id': attempt['attempt_id']}).rebuild(plan)
        validate_record('keil_build_record', record)
        changed = [entry['path'] for entry in snapshot.files if entry['path'] != 'MDK-ARM/h7_mac.uvprojx'
                   and (not (snapshot.root / entry['path']).is_file() or raw_sha256(snapshot.root / entry['path']) != entry['sha256'])]
        valid = record['status'] == 'SUCCEEDED' and record['validation_status'] == 'VALID' and not changed
        closure = runner.attempts.finish(attempt['attempt_id']) if valid else runner.attempts.transition(attempt['attempt_id'], 'INVALID', 'formal build evidence incomplete')
        final = {'status': 'PASS' if valid and closure['state'] == 'SUCCEEDED' else 'BLOCKED',
                 'scope': 'INDEPENDENT_FORMAL_BUILD_NOT_PHASE_ADMISSION', 'revision': revision, 'target': target, 'mode': mode,
                 'hardware': 'NOT_RUN', 'download_authorized': False, 'changed_frozen_inputs': changed,
                 'issues': record['issues'], 'keil_record_id': record['record_id']}
        write_new(runner.root / 'results/keil.json', final)
    except Exception as exc:
        write_new(runner.root / 'results/keil_blocked.json', {'status': 'BLOCKED', 'reason': f'{type(exc).__name__}: {exc}', 'hardware': 'NOT_RUN'})
        raise
    finally:
        runner.close()
    seal(runner.root)
    return runner.root, final


def run_coex_build(repo: Path, output: Path) -> tuple[Path, dict]:
    """登记原始测试任务后构建 COEX，不能把 JPEG 镜像改名为共存证据。"""
    request = {'revision': CANDIDATE, 'target': 'h7_mac_CM7', 'mode': 'COEX', 'download': False}
    runner = _compact_runner(output, 'tir.coex-build', request)
    try:
        snapshot = materialize(repo, CANDIDATE, runner.root / 'inputs/product', readonly=False,
            paths=['CM7', 'CM4', 'Common', 'Board', 'Drivers', 'MDK-ARM', 'Middlewares', 'ThirdParty'])
        registration = register_coex_project(repo, snapshot.root)
        write_new(runner.root / 'inputs/coex_registration.json', registration)
        plan = KeilRebuildAdapter.prepare(snapshot.root, 'h7_mac_CM7', 'COEX')
        input_id = structural_digest('tir.coex-build-input', {'snapshot': snapshot.input_set_id,
                                    'registration': registration, 'project_sha256': plan['project_sha256']})
        cell = 'keil/h7_mac_CM7/COEX'
        document = ET.parse(plan['project'])
        selected = next(t for t in document.findall('./Targets/Target') if t.findtext('TargetName') == 'h7_mac_CM7')
        scatter = (Path(plan['project']).parent / selected.findtext('.//LDads/ScatterFile').replace('\\', '/')).resolve()
        units, links = bind_build_plan(plan['expected_units'], {plan['expected_link_id']: plan['expected_input_units']},
            cell_id=cell, input_set_id=input_id, target='h7_mac_CM7', mode='COEX', entry='linker_default',
            scatter_digest=raw_sha256(scatter), build_spec_ref='inputs/coex_build_spec.json')
        plan['expected_units'], plan['expected_links'] = units, links
        digest = freeze_build_spec(runner.root, 'inputs/coex_build_spec.json', plan)
        attempt = runner.attempts.allocate(cell, input_id, digest, [u['unit_id'] for u in units],
            [plan['expected_link_id']], build_spec_ref='inputs/coex_build_spec.json', expected_units=units,
            expected_links={link['expected_link_id']: link['ordered_unit_inputs'] for link in links}, expected_link_specs=links)
        record = KeilRebuildAdapter(runner.processes, runner.root,
            {'cell_id': cell, 'input_set_id': input_id, 'attempt_id': attempt['attempt_id']}).rebuild(plan)
        validate_record('keil_build_record', record)
        changed = [entry['path'] for entry in snapshot.files if entry['path'] != 'MDK-ARM/h7_mac.uvprojx'
                   and raw_sha256(snapshot.root / entry['path']) != entry['sha256']]
        valid = record['status'] == 'SUCCEEDED' and record['validation_status'] == 'VALID' and not changed
        symbols = validate_coex_record(record, registration, runner.root) if valid else None
        closure = runner.attempts.finish(attempt['attempt_id']) if valid else runner.attempts.transition(attempt['attempt_id'], 'INVALID', 'COEX build evidence incomplete')
        final = {'status': 'PASS' if valid and closure['state'] == 'SUCCEEDED' else 'BLOCKED',
                 'scope': 'INDEPENDENT_COEX_BUILD_NOT_HARDWARE_ACCEPTANCE', 'revision': CANDIDATE,
                 'hardware': 'NOT_RUN', 'download_authorized': False, 'symbols': symbols,
                 'changed_frozen_inputs': changed, 'issues': record['issues'], 'keil_record_id': record['record_id']}
        write_new(runner.root / 'results/coex_build.json', final)
    except Exception as exc:
        write_new(runner.root / 'results/coex_blocked.json', {'status': 'BLOCKED', 'reason': f'{type(exc).__name__}: {exc}', 'hardware': 'NOT_RUN'})
        raise
    finally:
        runner.close()
    seal(runner.root)
    return runner.root, final


def run_coex_mock(repo: Path, output: Path, optimizations=('O0', 'O2'), dependencies=()) -> tuple[Path, dict]:
    from .adapters import coexistence
    from .runtime_inputs import prepare_runtime,verify_runtime
    request = {'scope': 'INDEPENDENT_IDLE_COEX_MOCK', 'revision': CANDIDATE, 'optimizations': list(optimizations)}
    runner = _compact_runner(output, 'tir.coex-mock', request)
    rows = []
    try:
        write_new(runner.root / 'inputs/plan.json', request)
        runtime=prepare_runtime(runner.root,dependencies)
        for opt in optimizations:
            prepared = coexistence.prepare(repo, runner.root / 'inputs' / ('coex-' + opt), opt,runtime=runtime)
            result = coexistence.run_prepared(runner, prepared, dependencies=dependencies)
            rows.append(result)
            write_new(runner.root / 'results' / ('coex-' + opt + '.json'), result)
        final = {'status': 'PASS' if len(rows) == len(optimizations) and all(r['status'] == 'PASS' for r in rows) else 'NEEDS_FIX',
                 'scope': 'COEX_MOCK_ONLY_NOT_FULL_P3', 'rows': rows, 'hardware': 'NOT_RUN'}
        write_new(runner.root / 'results/coex_mock.json', final)
        verify_runtime(runtime)
    finally:
        runner.close()
    seal(runner.root)
    return runner.root, final


def _frozen_runner(destination: Path) -> list[dict]:
    source = Path(__file__).resolve().parents[1]
    destination.mkdir(parents=True, exist_ok=False)
    result = []
    for path in sorted(source.rglob('*')):
        if not path.is_file() or '__pycache__' in path.parts or path.suffix.lower() not in ('.py', '.json', '.c', '.s', '.sct'):
            continue
        if path.relative_to(source).parts[0] == 'evidence':
            continue
        raw = path.read_bytes()
        target = destination / path.relative_to(source)
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open('xb') as stream:
            stream.write(raw)
        result.append({'source_path': path.relative_to(source).as_posix(), 'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()})
    return result


def _record_for_build(root: Path) -> dict:
    records = list((root / 'records/keil').glob('*.json'))
    if len(records) != 1:
        raise IntegrityError('构建没有唯一 KeilBuildRecord')
    return strict_loads(records[0].read_bytes())


def _abi_sizes(axf: Path) -> dict:
    """读取真实 DWARF 类型；缺失调试类型不伪造为已验证。"""
    from elftools.elf.elffile import ELFFile
    names = {'AppMessage_t': 52, 'AppV3ServiceCommand_t': 16, 'IpcApplicationStatus_t': 80}
    sizes = {name: set() for name in names}
    with axf.open('rb') as stream:
        elf = ELFFile(stream)
        if not elf.has_dwarf_info():
            return {name: {'status': 'NOT_VERIFIED', 'observed': []} for name in names}
        dwarf = elf.get_dwarf_info()
        for unit in dwarf.iter_CUs():
            for die in unit.iter_DIEs():
                label = die.attributes.get('DW_AT_name')
                if not label:
                    continue
                name = label.value.decode('utf-8', errors='replace') if isinstance(label.value, bytes) else str(label.value)
                if name not in names:
                    continue
                current, visited = die, set()
                while 'DW_AT_byte_size' not in current.attributes and 'DW_AT_type' in current.attributes:
                    if current.offset in visited:
                        break
                    visited.add(current.offset)
                    current = current.get_DIE_from_attribute('DW_AT_type')
                if 'DW_AT_byte_size' in current.attributes:
                    sizes[name].add(int(current.attributes['DW_AT_byte_size'].value))
    return {name: {'expected': expected, 'observed': sorted(sizes[name]),
                   'status': 'NOT_VERIFIED' if not sizes[name] else 'PASS' if sizes[name] == {expected} else 'NEEDS_FIX'}
            for name, expected in names.items()}


def _image_details(root: Path, target: str) -> tuple[dict, dict]:
    record = _record_for_build(root)
    output = Path(record['isolated_output_root'])
    axf = output / (record['prepared']['output_name'] + '.axf')
    hexfile = output / (record['prepared']['output_name'] + '.hex')
    allowed = [(0x08100000, 0x08200000)] if target.endswith('CM4') else [(0x08000000, 0x08100000)]
    elf = parse_elf(axf, allowed)
    ihex = parse_hex(hexfile, allowed)
    cross = compare_images(elf, ihex)
    details = {'keil_record_id': record['record_id'], 'axf': {'physical_path': str(axf), 'sha256': raw_sha256(axf)},
               'hex': {'physical_path': str(hexfile), 'sha256': raw_sha256(hexfile)}, 'resource_report': record['resource_report'],
               'axf_hex_comparison': cross, 'abi': _abi_sizes(axf), 'load_digest': elf['load_digest'],
               'actual_compile_units': len(record['observed_compile_record_ids']),
               'actual_assembly_units': len(record['assembly_record_refs']), 'errors': record['error_count'], 'warnings': record['warning_count'],
               'manifest_sha256': raw_sha256(root / 'manifest.json'), 'hardware': 'NOT_RUN'}
    if not cross['load_bytes_equal']:
        raise IntegrityError('同一正式构建的 AXF 和 HEX 加载字节不一致')
    return elf, details


def run_matrix(repo: Path, output: Path, *, dependencies=(), include_coex=True) -> tuple[Path, dict]:
    """从不可变执行器副本连续运行六组正式构建及真正独立的 COEX 构建。"""
    request = {'main': MAIN, 'candidate': CANDIDATE, 'coex': include_coex,
               'profiles': ['JPEG', 'RAW', 'CM4'], 'hardware': 'NOT_RUN'}
    runner = _compact_runner(output, 'tir.p3-build-matrix', request)
    rows = []
    try:
        copy = runner.root / 'inputs/runner_source'
        code = _frozen_runner(copy)
        write_new(runner.root / 'inputs/runner_sources.json', {'files': code})
        write_new(runner.root / 'inputs/plan.json', request)
        for variant, revision in (('main', MAIN), ('candidate', CANDIDATE)):
            for mode in ('JPEG', 'RAW', 'CM4'):
                target = 'h7_mac_CM4' if mode == 'CM4' else 'h7_mac_CM7'
                key = variant + '-' + mode
                digest = structural_digest('tir.p3-build-call', {'key': key, 'revision': revision, 'runner_sources': code})
                attempt = runner.attempts.allocate('orchestrate/' + key, digest, digest)
                command = [sys.executable, '-m', 'tir.p3_builds', 'formal-build', '--repo', str(Path(repo).resolve()), '--revision', revision,
                           '--target', target, '--mode', mode, '--output', str(runner.root / 'builds' / key)]
                process = runner.processes.spawn(command, copy, attempt_id=attempt['attempt_id'], role='BUILD_ORCHESTRATOR', timeout_ms=2100000,
                    environment={'PYTHONPATH': os.pathsep.join([str(copy), *[str(Path(p).resolve()) for p in dependencies]]), 'PYTHONIOENCODING': 'utf-8'})
                roots = list((runner.root / 'builds' / key).glob('*/manifest.json'))
                inner = roots[0].parent if len(roots) == 1 else None
                status = 'BLOCKED'
                details = None
                if process['status'] == 'SUCCEEDED' and inner:
                    verify(inner)
                    result = strict_loads((inner / 'results/keil.json').read_bytes())
                    if result['status'] == 'PASS':
                        _, details = _image_details(inner, target)
                        status = 'PASS'
                if status == 'PASS':
                    runner.attempts.finish(attempt['attempt_id'])
                else:
                    runner.attempts.transition(attempt['attempt_id'], 'FAILED', 'formal build/capture did not pass; original evidence retained')
                rows.append({'key': key, 'revision': revision, 'target': target, 'mode': mode, 'status': status,
                             'run_root': str(inner) if inner else None, 'details': details, 'process_id': process['process_id'], 'hardware': 'NOT_RUN'})
                write_new(runner.root / 'results' / (key + '.json'), rows[-1])
        if include_coex:
            key = 'candidate-COEX'
            digest = structural_digest('tir.p3-build-call', {'key': key, 'revision': CANDIDATE, 'runner_sources': code})
            attempt = runner.attempts.allocate('orchestrate/' + key, digest, digest)
            command = [sys.executable, '-m', 'tir.p3_builds', 'coex-build', '--repo', str(Path(repo).resolve()), '--output', str(runner.root / 'builds' / key)]
            process = runner.processes.spawn(command, copy, attempt_id=attempt['attempt_id'], role='BUILD_ORCHESTRATOR', timeout_ms=2100000,
                environment={'PYTHONPATH': os.pathsep.join([str(copy), *[str(Path(p).resolve()) for p in dependencies]]), 'PYTHONIOENCODING': 'utf-8'})
            roots = list((runner.root / 'builds' / key).glob('*/manifest.json'))
            inner = roots[0].parent if len(roots) == 1 else None
            result = strict_loads((inner / 'results/coex_build.json').read_bytes()) if inner else None
            passed = process['status'] == 'SUCCEEDED' and result and result['status'] == 'PASS'
            if passed:
                verify(inner)
                _, details = _image_details(inner, 'h7_mac_CM7')
                runner.attempts.finish(attempt['attempt_id'])
            else:
                details = None
                runner.attempts.transition(attempt['attempt_id'], 'FAILED', 'COEX build or symbol proof failed')
            rows.append({'key': key, 'status': 'PASS' if passed else 'BLOCKED', 'run_root': str(inner) if inner else None,
                         'details': details, 'symbol_proof': result.get('symbols') if result else None, 'hardware': 'NOT_RUN'})
            write_new(runner.root / 'results' / (key + '.json'), rows[-1])
        comparisons = []
        for mode in ('JPEG', 'RAW', 'CM4'):
            a = next(row for row in rows if row['key'] == 'main-' + mode)
            b = next(row for row in rows if row['key'] == 'candidate-' + mode)
            if a['status'] != 'PASS' or b['status'] != 'PASS':
                comparisons.append({'mode': mode, 'status': 'NOT_RUN', 'reason': 'baseline or candidate build blocked'})
                continue
            left, _ = _image_details(Path(a['run_root']), a['target'])
            right, _ = _image_details(Path(b['run_root']), b['target'])
            comparison = compare_images(left, right)
            resources = {}
            for name in ('rom', 'ram', 'zi', 'static_stack'):
                av, bv = a['details']['resource_report'][name], b['details']['resource_report'][name]
                resources[name] = {'main': av, 'candidate': bv, 'delta': bv - av if av is not None and bv is not None else None}
            comparisons.append({'mode': mode, **comparison, 'resources': resources, 'hardware': 'NOT_RUN'})
        for binding in code:
            if raw_sha256(copy / binding['source_path']) != binding['sha256']:
                raise IntegrityError('冻结的 P3 执行器副本在运行中变化')
        final = {'status': 'PASS' if all(row['status'] == 'PASS' for row in rows) and all(row['status'] == 'PASS' for row in comparisons) else 'BLOCKED',
                 'scope': 'INDEPENDENT_P3_BUILD_AND_IMAGE_OBSERVATIONS', 'phase_admission': 'NOT_VERIFIED',
                 'reason': 'Individual non-destructive build checks do not bypass P2/P4 or hardware admission',
                 'rows': rows, 'comparisons': comparisons, 'hardware': 'NOT_RUN', 'download_authorized': False}
        write_new(runner.root / 'results/p3_build_matrix.json', final)
    finally:
        runner.close()
    seal(runner.root)
    return runner.root, final


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('matrix', 'formal-build', 'coex-build', 'coex-mock'))
    parser.add_argument('--repo', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--dependencies', type=Path, action='append', default=[])
    parser.add_argument('--optimization', choices=('O0', 'O2'), action='append')
    parser.add_argument('--revision')
    parser.add_argument('--target')
    parser.add_argument('--mode')
    args = parser.parse_args(argv)
    if args.action == 'matrix':
        root, result = run_matrix(args.repo, args.output, dependencies=args.dependencies)
    elif args.action == 'coex-build':
        root, result = run_coex_build(args.repo, args.output)
    elif args.action == 'formal-build':
        root, result = run_formal_build(args.repo, args.revision, args.target, args.mode, args.output)
    else:
        root, result = run_coex_mock(args.repo, args.output, args.optimization or ['O0', 'O2'], args.dependencies)
    print(json.dumps({'run': str(root), 'status': result['status'], 'hardware': 'NOT_RUN'}, ensure_ascii=False))
    return int(result['status'] != 'PASS')


if __name__ == '__main__':
    raise SystemExit(main())
