"""主线构建与独立共存准备的正式入口；不下载、不操作实板。"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import time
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


def _raw_build_details(root: Path) -> dict:
    record=_record_for_build(root)
    return {'external_keil_identity':record['record_id'],'manifest_sha256':raw_sha256(root/'manifest.json'),
        'resource_report':{key:record['resource_report'].get(key) for key in ('rom','ram','zi','static_stack','static_stack_evidence')},
        'actual_compile_units':len(record['observed_compile_record_ids']),'actual_assembly_units':len(record['assembly_record_refs']),
        'errors':record['error_count'],'warnings':record['warning_count'],'hardware':'NOT_RUN',
        'image_comparison':'NOT_RUN; separate runtime-bound compare-sealed Run required'}


def run_matrix(repo: Path, output: Path, *, dependencies=(), include_coex=True, prior_matrix_root=None) -> tuple[Path, dict]:
    """从不可变执行器副本连续运行六组正式构建及真正独立的 COEX 构建。"""
    request = {'main': MAIN, 'candidate': CANDIDATE, 'coex': include_coex,'prior_matrix_root':str(prior_matrix_root) if prior_matrix_root else None,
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
                previous=list((Path(prior_matrix_root)/'builds'/key).glob('*/manifest.json')) if prior_matrix_root else []
                if len(previous)>1:raise IntegrityError('历史构建输入不唯一: '+key)
                if previous:
                    inner=previous[0].parent;verify(inner)
                    prior=strict_loads((inner/'results/keil.json').read_bytes())
                    if prior['status']!='PASS' or prior['revision']!=revision or prior['mode']!=mode:
                        raise IntegrityError('历史构建不是指定冻结基线的通过记录: '+key)
                    rows.append({'key':key,'revision':revision,'target':target,'mode':mode,'status':'PASS','run_root':str(inner),
                        'details':_raw_build_details(inner),'execution':'REUSED_VERIFIED_SEALED_BUILD; not a new compilation','hardware':'NOT_RUN'})
                    write_new(runner.root/'results'/(key+'.json'),rows[-1]);continue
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
                        details = _raw_build_details(inner)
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
                details = _raw_build_details(inner)
                runner.attempts.finish(attempt['attempt_id'])
            else:
                details = None
                runner.attempts.transition(attempt['attempt_id'], 'FAILED', 'COEX build or symbol proof failed')
            rows.append({'key': key, 'status': 'PASS' if passed else 'BLOCKED', 'run_root': str(inner) if inner else None,
                         'details': details, 'symbol_proof': result.get('symbols') if result else None, 'hardware': 'NOT_RUN'})
            write_new(runner.root / 'results' / (key + '.json'), rows[-1])
        comparisons = [{'mode':mode,'status':'NOT_RUN','reason':'Separate runtime-bound compare-sealed Run required; formal CreateHexFile configuration unchanged'} for mode in ('JPEG','RAW','CM4')]
        for binding in code:
            if raw_sha256(copy / binding['source_path']) != binding['sha256']:
                raise IntegrityError('冻结的 P3 执行器副本在运行中变化')
        final = {'status': 'PASS' if all(row['status'] == 'PASS' for row in rows) else 'BLOCKED',
                 'scope': 'INDEPENDENT_P3_FORMAL_BUILDS_ONLY', 'phase_admission': 'NOT_VERIFIED',
                 'reason': 'Individual non-destructive build checks do not bypass P2/P4 or hardware admission',
                 'rows': rows, 'comparisons': comparisons, 'hardware': 'NOT_RUN', 'download_authorized': False}
        write_new(runner.root / 'results/p3_build_matrix.json', final)
    finally:
        runner.close()
    seal(runner.root)
    return runner.root, final


def compare_sealed(matrix_root: Path, output: Path, *, dependencies=()) -> tuple[Path, dict]:
    """以声明的解析器包复核六组封存镜像，不追认早期未绑定包的比较。"""
    from .runtime_inputs import prepare_runtime,verify_runtime,worker_environment
    from .evidence import RecordStore
    from .model import CaseResult
    matrix_root=Path(matrix_root).resolve(strict=True)
    request={'scope':'SEALED_SIX_BUILD_OFFLINE_COMPARISON_ONLY','main':MAIN,'candidate':CANDIDATE,'hardware':'NOT_RUN'}
    runner=_compact_runner(output,'tir.p3-sealed-comparison',request)
    try:
        runtime=prepare_runtime(runner.root,dependencies,packages=('elftools',))
        copy=runner.root/'inputs/runner_source';sources=_frozen_runner(copy)
        builds=[];selected_sources=[]
        def copy_input(source,relative,expected_sha256=None):
            source=Path(source);raw=source.read_bytes();target=runner.root/relative
            target.parent.mkdir(parents=True,exist_ok=True)
            with target.open('xb') as stream:stream.write(raw)
            digest=hashlib.sha256(raw).hexdigest()
            if expected_sha256 is not None and digest!=expected_sha256:raise IntegrityError('外部文件不符合已验证清单的摘要')
            if raw_sha256(source)!=digest or raw_sha256(target)!=digest:raise IntegrityError('封存输入复制期间发生变化')
            selected_sources.append((source,digest))
            return {'artifact_ref':relative,'logical_path':relative,'sha256':digest,'bytes':len(raw)}
        if matrix_root.is_file():
            declared=strict_loads(matrix_root.read_bytes())
            if set(declared.get('build_roots',{}))!={variant+'-'+mode for variant in ('main','candidate') for mode in ('JPEG','RAW','CM4')}:
                raise IntegrityError('独立构建入口清单必须恰好指定六组正式镜像')
            indexed={key:{'run_root':value} for key,value in declared['build_roots'].items()}
            copy_input(matrix_root,'inputs/source_build_registry.json')
        else:
            registry=matrix_root/'results/p3_build_matrix.json'
            indexed={row['key']:row for row in strict_loads(registry.read_bytes())['rows']} if registry.is_file() else {}
        for variant,revision in (('main',MAIN),('candidate',CANDIDATE)):
            for mode in ('JPEG','RAW','CM4'):
                key=variant+'-'+mode
                roots=[Path(indexed[key]['run_root'])/'manifest.json'] if key in indexed else list((matrix_root/'builds'/key).glob('*/manifest.json'))
                if len(roots)!=1:raise IntegrityError('封存构建缺少唯一输入: '+key)
                inner=roots[0].parent;verified=verify(inner)
                assets={}
                assets['source_manifest']=copy_input(inner/'manifest.json','inputs/images/'+key+'/source_manifest.json',verified['manifest_sha256'])
                manifest=strict_loads((runner.root/assets['source_manifest']['artifact_ref']).read_bytes())
                manifest_files={row['path']:row['sha256'] for row in manifest['files']}
                record_paths=list((inner/'records/keil').glob('*.json'))
                if len(record_paths)!=1:raise IntegrityError('源构建没有唯一 Keil 记录')
                record_file=record_paths[0];record_sha=manifest_files[record_file.relative_to(inner).as_posix()]
                assets['source_keil_record']=copy_input(record_file,'inputs/images/'+key+'/source_keil_record.json',record_sha)
                record=strict_loads((runner.root/assets['source_keil_record']['artifact_ref']).read_bytes())
                result_path=inner/'results/keil.json'
                result_asset=copy_input(result_path,'inputs/images/'+key+'/source_result.json',manifest_files['results/keil.json'])
                result=strict_loads((runner.root/result_asset['artifact_ref']).read_bytes());assets['source_result']=result_asset
                expected_target='h7_mac_CM4' if mode=='CM4' else 'h7_mac_CM7'
                if (result['status']!='PASS' or result['revision']!=revision or result['mode']!=mode
                    or record['issues'] or record['status']!='SUCCEEDED' or record['validation_status']!='VALID'
                    or record['coverage_status']!='COMPLETE' or record['error_count']!=0 or record['warning_count']!=0
                    or not record['actual_command_capture_complete'] or record['target']!=expected_target or record['mode']!=mode):
                    raise IntegrityError('输入不是通过本轮冻结基线的正式构建: '+key)
                for extension in ('axf','map'):
                    matches=[row for row in record['output_artifacts'] if row.get('role')==extension]
                    if len(matches)!=1:raise IntegrityError('构建输出没有唯一 '+extension+': '+key)
                    bound=matches[0];source=inner/bound['artifact_ref']
                    if raw_sha256(source)!=bound['sha256']:raise IntegrityError('构建产物与 Keil 记录不一致')
                    assets[extension]=copy_input(source,'inputs/images/'+key+'/image.'+extension,bound['sha256'])
                original_hex=[row for row in record['output_artifacts'] if row.get('role')=='hex']
                if len(original_hex)>1:raise IntegrityError('Keil HEX 产物重复: '+key)
                if original_hex:
                    bound=original_hex[0];source=inner/bound['artifact_ref']
                    if raw_sha256(source)!=bound['sha256']:raise IntegrityError('Keil HEX 与实际输出记录不一致')
                    assets['hex']=copy_input(source,'inputs/images/'+key+'/keil.hex',bound['sha256'])
                graph=record['resource_report'].get('callgraph_artifact')
                if graph:
                    source=inner/graph['artifact_ref']
                    if raw_sha256(source)!=graph['sha256']:raise IntegrityError('调用图与 Keil 记录不一致')
                    assets['callgraph']=copy_input(source,'inputs/images/'+key+'/callgraph.htm',graph['sha256'])
                builds.append({'key':key,'mode':mode,'revision':revision,'source_build_root':str(inner),
                    'source_manifest_sha256':verified['manifest_sha256'],'source_keil_identity':record['record_id'],
                    'source_record_namespace':'EXTERNAL_SEALED_BUILD; raw Keil record copied and manifest verified',**assets})
        for source,digest in selected_sources:
            if raw_sha256(source)!=digest:raise IntegrityError('外部选定构建输入在复制后变化')
        fromelf=Path('D:/32/ARM/ARMCC/Bin/fromelf.exe').resolve(strict=True)
        configuration={**request,'runtime_id':runtime['runtime_id'],'runner_sources':sources,'builds':builds,
            'fromelf_sha256':raw_sha256(fromelf),'fromelf_path':str(fromelf),'fromelf_format':'--i32combined','execution_deadline_ms':600000}
        input_id=structural_digest('tir.p3-image-comparison-inputs',configuration)
        spec_ref='inputs/comparison_build_spec.json'
        digest=freeze_build_spec(runner.root,spec_ref,{'units':[],'links':[],'configuration':configuration})
        attempt=runner.attempts.allocate('p3/sealed-image-comparison',input_id,digest,[],[],build_spec_ref=spec_ref,
            expected_units=[],expected_links={},expected_link_specs=[])
        from .toolchain import ArmToolchain
        deadline=time.monotonic_ns()+configuration['execution_deadline_ms']*1_000_000
        class Budget:
            log=runner.log
            attempts=runner.attempts
            def spawn(self,*args,**kwargs):
                remaining=(deadline-time.monotonic_ns())//1_000_000
                if remaining<=0:raise TimeoutError('镜像转换及比较共用的执行期限耗尽')
                kwargs['timeout_ms']=min(kwargs.get('timeout_ms',remaining),remaining)
                return runner.processes.spawn(*args,**kwargs)
        converter=ArmToolchain(Budget(),runner.root,{'cell_id':'p3/sealed-image-comparison','input_set_id':input_id,'attempt_id':attempt['attempt_id']})
        if converter.tools['fromelf']!=fromelf or raw_sha256(fromelf)!=configuration['fromelf_sha256']:
            raise IntegrityError('转换器不符合冻结工具声明')
        identity=converter._identity('fromelf')
        toolchain_id=structural_digest('tir.p3-converter',{'attempt':attempt['attempt_id'],'identity':identity})
        RecordStore(runner.root).put({'schema_version':1,'record_id':toolchain_id,
            'kind':'TOOLCHAIN_SNAPSHOT','tools':{'fromelf':identity},'attempt_id':attempt['attempt_id'],'input_set_id':input_id})
        for item in builds:
            axf=runner.root/item['axf']['artifact_ref'];hexfile=axf.with_suffix('.derived.hex')
            converted=converter.fromelf(axf,hexfile,combined=True)
            if converted['status']!='SUCCEEDED' or converted['validation_status']!='VALID':raise IntegrityError('实际 fromelf 转换失败')
            item['derived_hex']={'artifact_ref':hexfile.relative_to(runner.root).as_posix(),'logical_path':'inputs/images/'+item['key']+'/image.derived.hex',
                'sha256':raw_sha256(hexfile),'bytes':hexfile.stat().st_size}
            original_hex='hex' in item
            if not original_hex:item['hex']=item['derived_hex']
            item['hex_generation']={'method':'DERIVED_FROM_COPIED_SEALED_AXF; formal Keil CreateHexFile unchanged',
                'selected_hex_origin':'ACTUAL_KEIL_HEX' if original_hex else 'EXPLICIT_FROMELF_DERIVATION; Keil HEX disabled',
                'fromelf_record_id':converted['record_id'],'fromelf_process_id':converted['process_id']}
        request_path=runner.root/'inputs/comparison_request.json';write_new(request_path,configuration)
        observed=runner.root/'artifacts/comparison_observations.json'
        process=Budget().spawn([sys.executable,str(copy/'fixtures/image_compare_worker.py'),'--root',str(runner.root),
            '--request',str(request_path),'--output',str(observed)],copy,attempt_id=attempt['attempt_id'],role='IMAGE_COMPARE',timeout_ms=600000,
            environment={**worker_environment(runtime),'PYTHONPATH':os.pathsep.join([str(copy),runtime['pythonpath']]),'PYTHONIOENCODING':'utf-8'})
        verify_runtime(runtime)
        for binding in sources:
            if raw_sha256(copy/binding['source_path'])!=binding['sha256']:
                raise IntegrityError('比较执行器冻结源码在运行中变化')
        final=strict_loads(observed.read_bytes()) if observed.is_file() else {'status':'ERROR','reason':'parser output not produced','hardware':'NOT_RUN'}
        if not observed.is_file() or final.get('terminal_marker')!='TIR_IMAGE_COMPARISON_COMPLETE_V1':
            raise IntegrityError('比较执行器未完成明确结束标记')
        if any(final.get(key,{}).get('status')!='PASS' or final[key].get('runtime_id')!=runtime['runtime_id'] for key in ('runtime_before','runtime_after')):
            raise IntegrityError('比较执行器的实际模块字节未通过核验')
        expected_exit=0 if final['status']=='PASS' else 1
        if process['exit_code']!=expected_exit or process['termination_reason']!='EXITED' or not process['tree_reaped']:
            raise IntegrityError('比较执行器实际进程状态与结果不一致')
        closure=runner.attempts.finish(attempt['attempt_id']) if final['status']=='PASS' else runner.attempts.transition(attempt['attempt_id'],'FAILED','actual image/ABI comparison did not pass')
        refs=[{'artifact_ref':observed.relative_to(runner.root).as_posix(),'sha256':raw_sha256(observed),'bytes':observed.stat().st_size,'kind':'COMPARISON_OBSERVATIONS'}]
        refs.extend([{'artifact_ref':request_path.relative_to(runner.root).as_posix(),'sha256':raw_sha256(request_path),'bytes':request_path.stat().st_size,'kind':'COMPARISON_REQUEST'},
            {'artifact_ref':runtime['manifest']['artifact_ref'],'sha256':runtime['manifest']['sha256'],
             'bytes':(runner.root/runtime['manifest']['artifact_ref']).stat().st_size,'kind':'RUNTIME_MANIFEST'}])
        refs.extend({'artifact_ref':process[key]['path'],'sha256':process[key]['sha256'],'bytes':process[key]['bytes'],'kind':'RAW_PROCESS_STREAM'} for key in ('stdout_artifact','stderr_artifact'))
        assertion_sources=['fixtures/image_compare_worker.py','tir/images.py','tir/p3_builds.py','tir/toolchain.py']
        for source in assertion_sources:
            file=copy/source
            refs.append({'artifact_ref':file.relative_to(runner.root).as_posix(),'sha256':raw_sha256(file),'bytes':file.stat().st_size,'kind':'ASSERTION_SOURCE'})
        store=RecordStore(runner.root)
        for row in final['comparisons']:
            conversions=[item['hex_generation'] for item in builds if item['mode']==row['mode']]
            core=CaseResult(cell_id='p3/sealed-image-comparison',case_id='QSPI-MAINLINE-IMAGE::'+row['mode'],lifecycle='COMPLETED',
                status='PASS' if row['status']=='PASS' else 'FAIL',cause_stage='VERIFY',assertion_count=None,assertion_count_kind='NOT_RECORDED',
                first_failure=None if row['status']=='PASS' else {'comparison':row},terminal_marker_seen=True,raw_artifact_refs=tuple(refs),
                exit_observation={'process_exit_code':process['exit_code']},process_ids=tuple([process['process_id'],*[item['fromelf_process_id'] for item in conversions]]))
            validate_record('result',core.to_dict())
            store.put({**core.to_dict(),'record_type':'CaseResult','record_id':structural_digest('tir.p3-image-case',{'attempt':attempt['attempt_id'],'mode':row['mode']}),
                'attempt_id':attempt['attempt_id'],'input_set_id':input_id,'suite_id':'QSPI-MAINLINE-IMAGE','profile':'SEALED_BUILD_COMPARISON',
                'optimization':'NOT_APPLICABLE','conversion_record_ids':[item['fromelf_record_id'] for item in conversions],
                'toolchain_record_id':toolchain_id,'source_binding':{'test_source':'fixtures/image_compare_worker.py','assertion_sources':assertion_sources,
                    'expected_terminal_marker':'TIR_IMAGE_COMPARISON_COMPLETE_V1'},'hardware':'NOT_RUN'})
        final={**final,'runtime':runtime,'attempt_state':closure['state'],'source_builds':builds,'legacy_comparison_revalidated':False}
        write_new(runner.root/'results/sealed_image_comparison.json',final)
    except Exception as exc:
        write_new(runner.root/'results/comparison_blocked.json',{'status':'BLOCKED','reason':f'{type(exc).__name__}: {exc}','hardware':'NOT_RUN'})
        raise
    finally:runner.close()
    seal(runner.root)
    return runner.root,final


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('matrix', 'formal-build', 'coex-build', 'coex-mock','compare-sealed'))
    parser.add_argument('--repo', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--dependencies', type=Path, action='append', default=[])
    parser.add_argument('--optimization', choices=('O0', 'O2'), action='append')
    parser.add_argument('--revision')
    parser.add_argument('--target')
    parser.add_argument('--mode')
    parser.add_argument('--matrix-root',type=Path)
    parser.add_argument('--prior-matrix-root',type=Path)
    args = parser.parse_args(argv)
    if args.action == 'matrix':
        root, result = run_matrix(args.repo, args.output, dependencies=args.dependencies,prior_matrix_root=args.prior_matrix_root)
    elif args.action == 'coex-build':
        root, result = run_coex_build(args.repo, args.output)
    elif args.action == 'formal-build':
        root, result = run_formal_build(args.repo, args.revision, args.target, args.mode, args.output)
    elif args.action == 'compare-sealed':
        root,result=compare_sealed(args.matrix_root,args.output,dependencies=args.dependencies)
    else:
        root, result = run_coex_mock(args.repo, args.output, args.optimization or ['O0', 'O2'], args.dependencies)
    print(json.dumps({'run': str(root), 'status': result['status'], 'hardware': 'NOT_RUN'}, ensure_ascii=False))
    return int(result['status'] != 'PASS')


if __name__ == '__main__':
    raise SystemExit(main())
