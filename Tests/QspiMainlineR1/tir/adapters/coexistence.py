"""冻结空闲共存测试的迁移及独立 COEX 工程登记；不调用旧执行入口。"""
from __future__ import annotations

import ast
import hashlib
import os
from pathlib import Path
import re
import sys
import time
import xml.etree.ElementTree as ET

from ..evidence import RecordStore, freeze_build_spec, write_new
from ..hashes import IntegrityError, canonical_bytes, raw_sha256, strict_loads, structural_digest
from ..model import CaseResult, CaseSpec, validate_record
from ..planner import bind_build_plan
from ..snapshot import materialize, verify_snapshot


REVISION = '3f02925785c0dfda3fadbd155b01abcf46fd0e32'
ROOT = 'Tests/QspiFlashQ1/Integration/'
FILES = ('coexistence_mock.c', 'coexistence.c', 'run_mock.py')
SCATTER = 'LR_TEST 0x08000000 0x100000 { ER_TEST 0x08000000 { .ANY (+RO) } RW_TEST 0x20000000 0x80000 { .ANY (+RW +ZI) } }\n'


def _git(repo, *args):
    from .qspi_mock import _git as read_git
    return read_git(Path(repo).resolve(), *args)


def _runner_bindings():
    root = Path(__file__).resolve().parents[2]
    return [{'source_path': p.relative_to(root).as_posix(), 'sha256': raw_sha256(p), 'bytes': p.stat().st_size}
            for folder in ('tir', 'fixtures') for p in sorted((root / folder).rglob('*.py'))]


def _literal(node, root):
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name) and node.id == 'ROOT':
        return root
    if isinstance(node, (ast.List, ast.Tuple)):
        return [_literal(value, root) for value in node.elts]
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        left, right = _literal(node.left, root), _literal(node.right, root)
        if isinstance(left, Path) and isinstance(right, str):
            return left / right
    raise IntegrityError('不支持的冻结配置数据表达式，禁止执行旧脚本')


def discover(repo: Path | str) -> dict:
    """原用例 ID、名称、C 字节及断言位置均从冻结 Git 输入核对。"""
    repo = Path(repo).resolve()
    source = {name: _git(repo, 'show', REVISION + ':' + ROOT + name) for name in FILES}
    tree = ast.parse(source['run_mock.py'].decode('utf-8-sig'))
    names_node = next(node.value for node in tree.body if isinstance(node, ast.Assign)
                      and any(isinstance(target, ast.Name) and target.id == 'names' for target in node.targets))
    names = ast.literal_eval(names_node)
    if len(names) != 16 or len(set(names)) != 16:
        raise IntegrityError('冻结共存用例名称不完整或重复')
    inventory = strict_loads(_git(repo, 'show', REVISION + ':Docs/QSPI/TIR_P0_SourceAndCaseInventory.json'))
    evidence = ROOT + 'evidence_mainline_r1/mock01/results.json'
    originals = [row for row in inventory['observations'] if row['evidence'] == evidence
                 and row['original']['optimization'] == 'O0']
    if [(row['original']['case'], row['original']['name']) for row in originals] != list(enumerate(names)):
        raise IntegrityError('共存原始测试选择器与 P0 逐例记录不同')
    fixture = source['coexistence_mock.c'].decode('utf-8-sig')
    line = next(index for index, text in enumerate(fixture.splitlines(), 1) if text.startswith('uint32_t Coexist_TestRun('))
    cases = []
    for native_id, name in enumerate(names):
        specification = CaseSpec(suite_id='QSPI-COEX', case_id=ROOT + f'run_mock.py::{native_id}',
            display_name=name, test_revision=REVISION, test_path=ROOT + 'coexistence_mock.c', source_line=line,
            assertion_sources=({'source_path': ROOT + 'coexistence_mock.c', 'sha256': hashlib.sha256(source['coexistence_mock.c']).hexdigest()},
                               {'source_path': ROOT + 'coexistence.c', 'sha256': hashlib.sha256(source['coexistence.c']).hexdigest()}),
            profile='idle-coexistence-mock', expected_terminal_marker='RETURN_0x01000000_R0_ZERO')
        validate_record('case_spec', specification.to_dict())
        cases.append({**specification.to_dict(), 'native_id': native_id,
                      'original_test_id': specification.case_id})
    return {'schema_version': 1, 'revision': REVISION, 'entry': 'Coexist_TestRun', 'cases': cases,
            'fixture_bindings': [{'source_path': ROOT + name, 'sha256': hashlib.sha256(data).hexdigest(), 'bytes': len(data)}
                                 for name, data in source.items()],
            'legacy_entry_executed': False, 'hardware': 'NOT_RUN'}


def prepare(repo: Path | str, workspace: Path | str, optimization: str, *, runtime=None) -> dict:
    """准备只读原始夹具和明确参数，不编译、不运行测试。"""
    if optimization not in ('O0', 'O2'):
        raise IntegrityError('共存优化等级必须显式声明')
    from ..runtime_inputs import verify_runtime
    if not runtime:raise IntegrityError('共存执行包必须在 Prepare 之前冻结')
    verify_runtime(runtime)
    discovered = discover(repo)
    workspace = Path(workspace).resolve()
    workspace.mkdir(parents=True, exist_ok=False)
    paths = ['CM7', 'Common', 'Board', 'Drivers', 'MDK-ARM', 'Middlewares', 'ThirdParty',
             'Tests/CameraLifecycleC1/run_tests.py', *[ROOT + name for name in FILES]]
    snapshot = materialize(repo, REVISION, workspace / 'product', paths=paths)
    root = snapshot.root
    original_harness = ast.parse((root / 'Tests/CameraLifecycleC1/run_tests.py').read_text(encoding='utf-8-sig'))
    cc = next(_literal(node.value, root) for node in original_harness.body if isinstance(node, ast.Assign)
              and any(isinstance(target, ast.Name) and target.id == 'cc' for target in node.targets))
    if cc.count('-O0') != 1:
        raise IntegrityError('原共存编译配置的优化声明异常')
    # 读取配置数据后以真实参数接口选择优化；不改写或执行原脚本文字。
    flags = [str(value) for value in cc[1:] if value != '-O0']
    include_loop = next(node for node in original_harness.body if isinstance(node, ast.For)
                        and isinstance(node.target, ast.Name) and node.target.id == 'inc')
    for item in _literal(include_loop.iter, root):
        flags.extend(['-I', str(root / item)])
    project = root / 'MDK-ARM/h7_mac.uvprojx'
    target = next(t for t in ET.parse(project).findall('./Targets/Target') if t.findtext('TargetName') == 'h7_mac_CM7')
    for item in target.findtext('.//Cads/VariousControls/IncludePath').split(';'):
        if item:
            path = (project.parent / item.replace('\\', '/')).resolve()
            if not path.is_relative_to(root):
                raise IntegrityError('共存工程 IncludePath 超出产品快照')
            flags.extend(['-I', str(path)])
    flags.extend(['-I', str(root / 'CM7/ApplicationV3/Runtime'), '--preinclude', str(root / 'CM7/BSP/QSPI/bsp_qspi_hal_config.h'),
                  '-I', str(root / 'CM7/ApplicationV3/Core'), '-I', str(root / 'CM7/ApplicationV3/Runtime'), '--split_sections'])
    logical_flags = ['product/' + Path(value).relative_to(root).as_posix()
                     if Path(value).is_absolute() and Path(value).is_relative_to(root) else value for value in flags]
    configuration = {'optimization': optimization, 'logical_flags': logical_flags, 'runtime_id': runtime['runtime_id'],
                     'snapshot': snapshot.input_set_id, 'fixture_bindings': discovered['fixture_bindings'],
                     'entry': discovered['entry'], 'instruction_limit': 3_000_000,
                     'scatter_sha256': hashlib.sha256(SCATTER.encode()).hexdigest(), 'runner_sources': _runner_bindings()}
    result = {**discovered, 'optimization': optimization, 'configuration': configuration,
              'input_set_id': structural_digest('tir.coexistence-inputs', configuration), 'flags': flags,
              'source_path': str(root / ROOT / 'coexistence_mock.c'), 'product_snapshot': snapshot.to_dict(),
              'product_root': str(root), 'scatter_text': SCATTER, 'runtime': runtime}
    write_new(workspace / 'prepared.json', result)
    verify_snapshot(snapshot)
    return result


def run_prepared(runner, prepared: dict, *, dependencies=(), deadline_ms=300000) -> dict:
    """由正式 Runner 调用的一次共存 Mock 链路；本函数不会下载固件。"""
    from ..toolchain import ArmToolchain
    from ..runtime_inputs import verify_runtime, worker_environment, comparison_files
    runtime=prepared['runtime'];verify_runtime(runtime)
    if _runner_bindings() != prepared['configuration']['runner_sources']:
        raise IntegrityError('共存 Runner 已在 Prepare 后变化')
    cell = 'coexistence/mock/candidate/' + prepared['optimization']
    uid = structural_digest('tir.coexistence-unit', {'cell': cell, 'configuration': prepared['configuration']})
    lid = structural_digest('tir.coexistence-link', {'cell': cell, 'unit': uid})
    reference = 'inputs/buildplans/' + uid + '.json'
    units, links = bind_build_plan([{'unit_id': uid, 'kind': 'COMPILE',
        'source': {'logical_path': 'tests/original/' + ROOT + 'coexistence_mock.c', 'sha256': raw_sha256(Path(prepared['source_path']))},
        'effective_config_digest': structural_digest('tir.coexistence-flags', prepared['configuration'])}], {lid: [uid]},
        cell_id=cell, input_set_id=prepared['input_set_id'], target='CM7_IDLE_COEX_MOCK', mode=prepared['optimization'],
        entry='Coexist_TestRun', scatter_digest=prepared['configuration']['scatter_sha256'], build_spec_ref=reference)
    digest = freeze_build_spec(runner.root, reference, {'units': units, 'links': links, 'configuration': prepared['configuration']})
    frozen_links = {link['expected_link_id']: link['ordered_unit_inputs'] for link in links}
    attempt = runner.attempts.allocate(cell, prepared['input_set_id'], digest, [uid], [lid],
        build_spec_ref=reference, expected_units=units, expected_links=frozen_links, expected_link_specs=links)
    folder = runner.root / 'attempts' / attempt['attempt_id']
    scatter = folder / 'test.sct'
    scatter.write_bytes(SCATTER.encode())
    deadline = time.monotonic_ns() + deadline_ms * 1_000_000
    class Budget:
        log = runner.log
        attempts = runner.attempts
        def spawn(self, *args, **kwargs):
            remaining = (deadline - time.monotonic_ns()) // 1_000_000
            if remaining <= 0:
                raise TimeoutError('共存 Cell 统一期限耗尽')
            kwargs['timeout_ms'] = min(kwargs.get('timeout_ms', remaining), remaining)
            return runner.processes.spawn(*args, **kwargs)
    tools = ArmToolchain(Budget(), runner.root, {'cell_id': cell, 'input_set_id': prepared['input_set_id'],
                        'attempt_id': attempt['attempt_id'], 'expected_links': frozen_links})
    compiled = tools.compile(prepared['source_path'], folder / 'coexistence.o', prepared['flags'], prepared['optimization'], uid)
    linked = None
    if compiled['status'] == 'SUCCEEDED' and compiled['validation_status'] == 'VALID':
        linked = tools.link([compiled], folder / 'coexistence.axf', [], lid, scatter, 'Coexist_TestRun')
    observed = None
    process = None
    if linked and linked['status'] == 'SUCCEEDED' and linked['validation_status'] == 'VALID':
        source_root = Path(__file__).resolve().parents[2]
        copy = folder / 'runner_source'
        for binding in prepared['configuration']['runner_sources']:
            original = source_root / binding['source_path']
            if raw_sha256(original) != binding['sha256']:
                raise IntegrityError('共存执行器冻结输入变化')
            destination = copy / binding['source_path']
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(original.read_bytes())
        request = folder / 'request.json'
        write_new(request, {'optimization': prepared['optimization'], 'cases': prepared['cases']})
        output = folder / 'observations.json'
        process = Budget().spawn([sys.executable, str(copy / 'fixtures/coexistence_worker.py'), '--axf', str(folder / 'coexistence.axf'),
            '--request', str(request), '--output', str(output), '--optimization', prepared['optimization']], copy,
            attempt_id=attempt['attempt_id'], role='EMULATE', timeout_ms=deadline_ms,
            environment={**worker_environment(runtime),'PYTHONPATH': os.pathsep.join([str(copy),runtime['pythonpath']]), 'PYTHONIOENCODING': 'utf-8'})
        if output.is_file():
            observed = strict_loads(output.read_bytes())
    verify_snapshot(prepared['product_snapshot'])
    verify_runtime(runtime)
    if observed and any(observed.get(key,{}).get('status')!='PASS' or observed[key].get('runtime_id')!=runtime['runtime_id'] for key in ('runtime_before','runtime_after')):
        raise IntegrityError('共存实际仿真模块或 DLL 没有通过声明字节核验')
    if _runner_bindings() != prepared['configuration']['runner_sources']:
        raise IntegrityError('共存 Runner 在运行期间变化')
    closure = runner.attempts.finish(attempt['attempt_id'])
    if observed and ([case['native_id'] for case in observed['cases']] != list(range(16))
                     or observed['optimization'] != prepared['optimization']):
        raise IntegrityError('共存子进程用例或优化身份不完整')
    rows = observed['cases'] if observed else [{**case, 'status': 'NOT_RUN'} for case in prepared['cases']]
    refs = []
    if process:
        for key in ('stdout_path', 'stderr_path'):
            bound = tools._bind(process[key], 'raw_process_stream')
            refs.append({'artifact_ref': bound['artifact_ref'], 'sha256': bound['sha256'], 'bytes': bound['bytes'], 'kind': 'PROCESS_LOG'})
        if observed:
            bound = tools._bind(folder / 'observations.json', 'observations')
            refs.append({'artifact_ref': bound['artifact_ref'], 'sha256': bound['sha256'], 'bytes': bound['bytes'], 'kind': 'OBSERVATIONS'})
    assertion_refs = []
    for name in ('coexistence_mock.c', 'coexistence.c'):
        source = Path(prepared['product_root']) / ROOT / name
        bound = tools._bind(source, 'assertion_source')
        logical = 'tests/original/' + ROOT + name
        assertion_refs.append({'artifact_ref': bound['artifact_ref'], 'sha256': bound['sha256'], 'bytes': bound['bytes'],
                               'kind': 'ASSERTION_SOURCE', 'logical_path': logical})
    source_binding = {'test_source': 'tests/original/' + ROOT + 'coexistence_mock.c',
                      'assertion_sources': [ref['logical_path'] for ref in assertion_refs],
                      'expected_terminal_marker': 'RETURN_0x01000000_R0_ZERO'}
    records = []
    store = RecordStore(runner.root)
    expected_exit = 0 if observed and observed['status'] == 'PASS' else 1
    for row in rows:
        status = row['status']
        if process and (process['exit_code'] != expected_exit or process['termination_reason'] != 'EXITED'
                        or process['validation_status'] != 'VALID' or not process['tree_reaped']):
            status = 'INVALID'
        core = CaseResult(cell_id=cell, case_id=row['original_test_id'], lifecycle='COMPLETED' if observed else 'NOT_RUN',
            status=status, cause_stage='EMULATE' if process else 'LINK' if linked else 'COMPILE',
            assertion_count=row.get('assertions'), assertion_count_kind='EXECUTED_COUNTER' if observed else 'NOT_RECORDED',
            first_failure=None if status == 'PASS' else {'failure_line': row.get('failure_line'), 'error': row.get('error'), 'build_state': closure['state']},
            terminal_marker_seen=row.get('terminal_marker_seen', False), raw_artifact_refs=tuple(refs + assertion_refs),
            exit_observation={'return_value': row.get('return_value'), 'process_exit_code': process['exit_code'] if process else None},
            compile_record_ids=(compiled['record_id'],), link_record_ids=(linked['record_id'],) if linked else (),
            process_ids=(process['process_id'],) if process else ())
        validate_record('result', core.to_dict())
        record = {**core.to_dict(), 'record_type': 'CaseResult', 'record_id': structural_digest('tir.coexistence-case',
            {'attempt': attempt['attempt_id'], 'native_id': row['native_id']}), 'suite_id': 'QSPI-COEX',
            'profile': 'idle-coexistence-mock', 'optimization': prepared['optimization'], 'native_case_id': row['native_id'],
            'attempt_id': attempt['attempt_id'], 'input_set_id': prepared['input_set_id'], 'source_binding': source_binding,
            'terminal_marker': source_binding['expected_terminal_marker'] if status == 'PASS' else None,
            'observations': {key: value for key, value in row.items() if key != 'elapsed_ns'}, 'hardware': 'NOT_RUN'}
        store.put(record)
        records.append(record)
    proof_files = comparison_files(runtime)
    seen = {row['path'] for row in proof_files}
    def proof(path, logical, role):
        bound = tools._bind(path, 'comparison_input')
        reference = bound['artifact_ref']
        if reference in seen:
            alias = folder / 'comparison_aliases' / (str(len(proof_files)) + '.bin')
            alias.parent.mkdir(exist_ok=True)
            alias.write_bytes(Path(path).read_bytes())
            if raw_sha256(alias) != bound['sha256']:
                raise IntegrityError('共存输入别名摘要错误')
            reference = alias.relative_to(runner.root).as_posix()
        seen.add(reference)
        proof_files.append({'path': reference, 'logical_path': logical, 'role': role,
                            'sha256': bound['sha256'], 'bytes': bound['bytes']})
    for name in FILES:
        proof(Path(prepared['product_root']) / ROOT / name, 'tests/original/' + ROOT + name,
              'TEST' if name == 'coexistence_mock.c' else 'ASSERTION')
    for binding in prepared['configuration']['runner_sources']:
        proof(Path(__file__).resolve().parents[2] / binding['source_path'], 'adapters/' + binding['source_path'], 'ADAPTER')
    for name, path in tools.tools.items():
        proof(path, 'tools/' + name + '.exe', 'TOOL')
    for library in linked.get('resolved_libraries', []) if linked else []:
        proof(Path(library['physical_path']), 'tools/libraries/' + library['sha256'] + '/' + Path(library['physical_path']).name, 'TOOL')
    config = folder / 'comparison_configuration.json'
    write_new(config, {'optimization': prepared['optimization'], 'flags': prepared['configuration']['logical_flags'],
                      'scatter_sha256': prepared['configuration']['scatter_sha256'], 'entry': prepared['entry'],
                      'product_revision': REVISION, 'fixture_bindings': prepared['fixture_bindings'], 'runtime_id': runtime['runtime_id']})
    proof(config, 'tests/configuration.json', 'CONFIG')
    manifest = folder / 'comparison_inputs.json'
    write_new(manifest, {'schema_version': 1, 'files': proof_files,
                        'cases': [{key: record[key] for key in ('suite_id', 'profile', 'case_id', 'optimization', 'source_binding')} for record in records]})
    return {'schema_version': 1, 'scope': 'INDEPENDENT_COEX_MOCK_NOT_HARDWARE_ACCEPTANCE',
            'optimization': prepared['optimization'], 'attempt_id': attempt['attempt_id'], 'cases': records,
            'assertions': sum(row.get('assertions', 0) for row in rows), 'build_state': closure['state'],
            'comparison_binding': {'root': str(runner.root), 'manifest': {'artifact_ref': manifest.relative_to(runner.root).as_posix(), 'sha256': raw_sha256(manifest)}},
            'status': 'PASS' if closure['state'] == 'SUCCEEDED' and all(row['status'] == 'PASS' for row in records) else 'NEEDS_FIX',
            'hardware': 'NOT_RUN'}


def register_coex_project(repo: Path | str, tree: Path | str, *, revision=REVISION) -> dict:
    """仅给隔离 CM7 工程登记原始共存测试任务，不修改正式业务源码。"""
    if revision != REVISION:
        raise IntegrityError('COEX 测试入口只使用已审核冻结版本')
    tree = Path(tree).resolve()
    if (tree / '.git').exists():
        raise IntegrityError('拒绝修改正式 Git 工作树中的 Keil 工程')
    project = tree / 'MDK-ARM/h7_mac.uvprojx'
    before = project.read_bytes()
    document = ET.fromstring(before)
    target = next(t for t in document.findall('./Targets/Target') if t.findtext('TargetName') == 'h7_mac_CM7')
    source = tree / ROOT / 'coexistence.c'
    data = _git(repo, 'show', revision + ':' + ROOT + 'coexistence.c')
    if source.exists() and source.read_bytes() != data:
        raise IntegrityError('已有独立共存源文件不是冻结字节')
    source.parent.mkdir(parents=True, exist_ok=True)
    if not source.exists():
        source.write_bytes(data)
    groups = target.find('Groups')
    if any(f.findtext('FileName') == 'coexistence.c' for f in groups.findall('./Group/Files/File')):
        raise IntegrityError('独立共存源文件已重复登记')
    group = ET.SubElement(groups, 'Group')
    ET.SubElement(group, 'GroupName').text = 'Independent QSPI idle coexistence'
    files = ET.SubElement(group, 'Files')
    file = ET.SubElement(files, 'File')
    ET.SubElement(file, 'FileName').text = 'coexistence.c'
    ET.SubElement(file, 'FileType').text = '1'
    ET.SubElement(file, 'FilePath').text = '..\\Tests\\QspiFlashQ1\\Integration\\coexistence.c'
    project.write_bytes(ET.tostring(document, encoding='utf-8', xml_declaration=True))
    return {'kind': 'INDEPENDENT_COEX_TEST_REGISTRATION', 'revision': revision, 'source_path': ROOT + 'coexistence.c',
            'source_sha256': hashlib.sha256(data).hexdigest(), 'before_project_sha256': hashlib.sha256(before).hexdigest(),
            'after_project_sha256': raw_sha256(project), 'required_symbols': ['Coexist_Prepare', 'Coexist_Task',
                'g_qspi_coexist_arm', 'g_qspi_coexist_report', 'BSP_QSPI_Read', 'BSP_QSPI_Init', 'Reset_Handler'],
            'hardware': 'NOT_RUN', 'download_authorized': False}


def validate_coex_record(record: dict, registration: dict, run_root: Path) -> dict:
    """要求真实共存对象进入链接并保留任务、门闩和启动入口符号。"""
    root = Path(run_root)
    links = [strict_loads(path.read_bytes()) for path in (root / 'records/tools').glob('*.json')]
    links = [link for link in links if link.get('kind') == 'LINK' and link['record_id'] in record['link_record_ids']]
    if len(links) != 1:
        raise IntegrityError('共存镜像缺少唯一真实 LinkRecord')
    expected = [unit for unit in record['expected_units'] if unit['source']['logical_path'].endswith('/coexistence.c')]
    if len(expected) != 1 or expected[0]['source']['sha256'] != registration['source_sha256']:
        raise IntegrityError('共存对象未绑定原始测试入口')
    if not any(item['expected_unit_id'] == expected[0]['unit_id'] for item in links[0]['ordered_inputs']):
        raise IntegrityError('共存对象没有进入实际链接器输入')
    symbols = record['resource_report']['symbols']
    missing = [name for name in registration['required_symbols'] if name not in symbols]
    if missing:
        raise IntegrityError('共存镜像入口、任务或门闩符号缺失: ' + ','.join(missing))
    return {'status': 'PASS', 'scope': 'INDEPENDENT_COEX_BUILD_SYMBOL_BINDING_ONLY',
            'symbols': {name: symbols[name] for name in registration['required_symbols']},
            'source_sha256': registration['source_sha256'], 'hardware': 'NOT_RUN'}
