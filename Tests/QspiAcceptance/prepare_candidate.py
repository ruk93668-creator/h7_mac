"""候选输入适配；不修改旧断言、旧测试引擎或生产源码。"""
from dataclasses import asdict
import hashlib
import os
from pathlib import Path
import sys
import time
import xml.etree.ElementTree as ET

from tir.adapters import qspi_mock as engine, qspi_hal as hal, coexistence as coex
from tir.evidence import RecordStore, freeze_build_spec, write_new
from tir.hashes import IntegrityError, canonical_bytes, raw_sha256, strict_loads, structural_digest
from tir.model import CaseResult, validate_record
from tir.planner import bind_build_plan
from tir.snapshot import materialize, verify_snapshot


def prepare_core(repo, workspace, profile, optimization, product, runtime, *, profile_spec=None, fixture_names=None):
    """显式使用真实候选快照；旧 3f 仅用于 discover 的断言清单。"""
    if optimization not in {"O0", "O2"}:
        raise IntegrityError("必须声明实际 O0/O2")
    verify_snapshot(product)
    workspace.mkdir(parents=True, exist_ok=False)
    spec = profile_spec or engine.PROFILES[profile]
    fixture_names = tuple(dict.fromkeys([*(fixture_names or engine.FIXTURES), "run_tests.py", spec.legacy_entry]))
    discovered = engine.discover(repo, profile, profile_spec=spec, fixture_names=fixture_names)
    original = materialize(repo, engine.FIXTURE_REVISION, workspace / "legacy_original",
                           paths=[engine.FIXTURE_ROOT + name for name in fixture_names])
    work = workspace / "legacy_work" / engine.FIXTURE_ROOT
    work.mkdir(parents=True)
    bindings = []
    relocation = None
    for name in fixture_names:
        before = (original.root / engine.FIXTURE_ROOT / name).read_bytes()
        after = before
        if name == "behavior_test.c":
            old = b'#include "../../CM7/BSP/bsp_qspi.c"'
            relative = os.path.relpath(product.root / "CM7/BSP/QSPI/bsp_qspi.c", work).replace("\\", "/")
            replacement = ('#include "' + relative + '"').encode("utf-8")
            if before.count(old) != 1:
                raise IntegrityError("原 BSP include 不唯一")
            after = before.replace(old, replacement, 1)
            if after.replace(replacement, old, 1) != before:
                raise IntegrityError("夹具修改超出机械路径重定位")
            relocation = {"path": engine.FIXTURE_ROOT + name, "kind": "include_path_only",
                          "before": old.decode(), "after": replacement.decode(),
                          "original_sha256": hashlib.sha256(before).hexdigest(),
                          "adapted_sha256": hashlib.sha256(after).hexdigest()}
        target = work / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(after)
        bindings.append({"path": engine.FIXTURE_ROOT + name,
                         "sha256": hashlib.sha256(after).hexdigest(), "bytes": len(after)})
    project = product.root / "MDK-ARM/h7_mac.uvprojx"
    target = next(t for t in ET.parse(project).findall("./Targets/Target")
                  if t.findtext("TargetName") == "h7_mac_CM7")
    includes = []
    for item in target.findtext(".//Cads/VariousControls/IncludePath").split(";"):
        if not item:
            continue
        path = (project.parent / item.replace("\\", "/")).resolve()
        if not path.is_relative_to(product.root):
            raise IntegrityError("头文件路径超出候选快照")
        includes.append(path)
    includes.append(product.root / "CM7/ApplicationV3/Runtime")
    flags = ["--cpu", "Cortex-M7.fp.sp", "--c99", "-DSTM32H747xx", "-DCORE_CM7", "-DUSE_HAL_DRIVER"]
    logical = list(flags)
    for path in includes:
        flags.extend(["-I", str(path)])
        logical.extend(["-I", "product/" + path.relative_to(product.root).as_posix()])
    preinclude = product.root / "CM7/BSP/QSPI/bsp_qspi_hal_config.h"
    flags.extend(["--preinclude", str(preinclude), *["-D" + value for value in spec.defines]])
    logical.extend(["--preinclude", "product/" + preinclude.relative_to(product.root).as_posix(),
                    *["-D" + value for value in spec.defines]])
    configuration = {"profile": profile, "optimization": optimization, "logical_flags": logical,
                     "runtime_id": runtime["runtime_id"], "product_snapshot": product.input_set_id,
                     "fixture_snapshot": original.input_set_id, "adapted_sources": bindings,
                     "relocation": relocation, "cases": discovered["cases"], "runner_sources": engine._runner_bindings(),
                     "include_directory_observations": [{"path": "product/" + p.relative_to(product.root).as_posix(),
                                                         "exists": p.is_dir()} for p in includes],
                     "entry": spec.arm_entry, "instruction_limit": spec.instruction_limit,
                     "scatter_sha256": hashlib.sha256(engine.SCATTER_TEXT.encode()).hexdigest()}
    if profile_spec is not None:
        configuration["assertion_fixture_files"] = list(fixture_names)
    prepared = {**discovered, "optimization": optimization,
                "input_set_id": structural_digest("qspi.acceptance-core-input", configuration),
                "configuration": configuration, "product_snapshot": product.to_dict(),
                "fixture_snapshot": original.to_dict(), "fixture_workspace": str(work),
                "source_path": str(work / spec.fixture), "flags": flags, "entry": spec.arm_entry,
                "instruction_limit": spec.instruction_limit, "scatter_text": engine.SCATTER_TEXT, "runtime": runtime}
    if profile_spec is not None:
        prepared["profile_spec"] = asdict(spec)
        prepared["profile_spec"]["defines"] = list(spec.defines)
    write_new(workspace / "prepared.json", prepared)
    verify_snapshot(product)
    verify_snapshot(original)
    return prepared


def prepare_hal(repo, workspace, profile, optimization, product, runtime):
    """使用原 HAL 探针和原辅助断言；只更新显式候选来源。"""
    verify_snapshot(product)
    discovered = hal.discover(repo, profile, optimization)
    spec = hal.PROFILES[profile]
    workspace.mkdir(parents=True, exist_ok=False)
    original = materialize(repo, engine.FIXTURE_REVISION, workspace / "legacy_original",
                           paths=[engine.FIXTURE_ROOT + p for p in dict.fromkeys(
                               (*hal.FIXTURE_FILES, "run_hal_link.py", spec["script"]))])
    source_root = workspace / "legacy_work" / engine.FIXTURE_ROOT
    source_root.mkdir(parents=True)
    adapted = []
    relocation = None
    for name in hal.FIXTURE_FILES:
        before = (original.root / engine.FIXTURE_ROOT / name).read_bytes()
        data = before
        if name == "h2/bsp_qspi_h2.c":
            token = b'#include "../../../CM7/BSP/bsp_qspi.c"'
            if data.count(token) != 1:
                raise IntegrityError("H2 BSP include 不唯一")
            relative = os.path.relpath(product.root / "CM7/BSP/QSPI/bsp_qspi.c", source_root / "h2").replace("\\", "/")
            replacement = ('#include "' + relative + '"').encode()
            data = data.replace(token, replacement, 1)
            if data.replace(replacement, token, 1) != before:
                raise IntegrityError("H2 修改超出机械 include 重定位")
            relocation = {"source": name, "kind": "single_include_path_only", "before": token.decode(),
                          "after": replacement.decode(), "before_sha256": hashlib.sha256(before).hexdigest(),
                          "after_sha256": hashlib.sha256(data).hexdigest()}
        path = source_root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        adapted.append({"path": name, "sha256": raw_sha256(path)})
    helper = hal._helpers(original.root / engine.FIXTURE_ROOT, workspace / "helpers/hal_probes.py", profile)
    flags = ["--cpu", "Cortex-M7.fp.sp", "--c99", "-DSTM32H747xx", "-DCORE_CM7", "-DUSE_HAL_DRIVER", "--split_sections"]
    for relative in ["CM7/Core/Inc", "CM7/BSP/QSPI", "Common/Inc", "Common/Framework/Inc", "Common/IPC/Inc",
                     "Common/Media/Inc", "Common/Runtime/Inc", "CM7/Platform/RTOS", "CM7/Platform/Sync",
                     "CM7/Platform/Time", "Drivers/STM32H7xx_HAL_Driver/Inc", "Drivers/CMSIS/Include",
                     "Drivers/CMSIS/Device/ST/STM32H7xx/Include"]:
        flags.extend(["-I", str(product.root / relative)])
    flags.extend(["--preinclude", str(product.root / "CM7/BSP/QSPI/bsp_qspi_hal_config.h")])
    sources = ([source_root / "h2/h2_hal_test.c", source_root / "h2/h2.c", source_root / "h2/bsp_qspi_h2.c"]
               if profile == "h2" else [source_root / spec["fixture"], product.root / "CM7/BSP/QSPI/bsp_qspi.c"])
    sources.extend(product.root / p for p in hal.HAL_SOURCES)

    def logical(value):
        path = Path(str(value))
        for prefix, root in [("product", product.root), ("tests/work", source_root)]:
            if path.is_absolute() and path.is_relative_to(root):
                return prefix + "/" + path.relative_to(root).as_posix()
        return str(value)

    config = {"profile": profile, "optimization": optimization, "runtime_id": runtime["runtime_id"],
              "product_snapshot": product.input_set_id, "fixture_snapshot": original.input_set_id,
              "sources": [{"logical_path": logical(p), "sha256": raw_sha256(p)} for p in sources],
              "logical_flags": [logical(f) for f in flags], "adapted_sources": adapted, "relocation": relocation,
              "helper": {"sha256": helper["sha256"], "assert_ast_sha256": helper["assert_ast_sha256"],
                         "symbol_parameterization": helper["symbol_parameterization"]}, "entry": spec["entry"],
              "cases": discovered["cases"], "scatter_sha256": hashlib.sha256(engine.SCATTER_TEXT.encode()).hexdigest(),
              "runner_sources": engine._runner_bindings()}
    prepared = {**discovered, "input_set_id": structural_digest("qspi.acceptance-hal-input", config),
                "configuration": config, "product_snapshot": product.to_dict(), "fixture_snapshot": original.to_dict(),
                "fixture_workspace": str(source_root), "sources": [str(p) for p in sources], "flags": flags,
                "helper": helper, "scatter_text": engine.SCATTER_TEXT, "entry": spec["entry"], "runtime": runtime}
    write_new(workspace / "prepared.json", prepared)
    verify_snapshot(product)
    verify_snapshot(original)
    return prepared


# 原 COEX 执行函数来源：745e73cb；仅参数来源与模块命名空间适配。
# 原函数 UTF-8 SHA256：8ffadeee7b3753c02378a9bb0c4c1b6d3469b58e660947591f92b529a1f56763
def run_coex_prepared(runner, prepared: dict, *, dependencies=(), deadline_ms=300000) -> dict:
    """由正式 Runner 调用的一次共存 Mock 链路；本函数不会下载固件。"""
    from tir.toolchain import ArmToolchain
    from tir.runtime_inputs import verify_runtime, worker_environment, comparison_files
    runtime=prepared['runtime'];verify_runtime(runtime)
    if coex._runner_bindings() != prepared['configuration']['runner_sources']:
        raise IntegrityError('共存 Runner 已在 Prepare 后变化')
    cell = 'coexistence/mock/candidate/' + prepared['optimization']
    uid = structural_digest('tir.coexistence-unit', {'cell': cell, 'configuration': prepared['configuration']})
    lid = structural_digest('tir.coexistence-link', {'cell': cell, 'unit': uid})
    reference = 'inputs/buildplans/' + uid + '.json'
    units, links = bind_build_plan([{'unit_id': uid, 'kind': 'COMPILE',
        'source': {'logical_path': 'tests/original/' + coex.ROOT + 'coexistence_mock.c', 'sha256': raw_sha256(Path(prepared['source_path']))},
        'effective_config_digest': structural_digest('tir.coexistence-flags', prepared['configuration'])}], {lid: [uid]},
        cell_id=cell, input_set_id=prepared['input_set_id'], target='CM7_IDLE_COEX_MOCK', mode=prepared['optimization'],
        entry='Coexist_TestRun', scatter_digest=prepared['configuration']['scatter_sha256'], build_spec_ref=reference)
    digest = freeze_build_spec(runner.root, reference, {'units': units, 'links': links, 'configuration': prepared['configuration']})
    frozen_links = {link['expected_link_id']: link['ordered_unit_inputs'] for link in links}
    attempt = runner.attempts.allocate(cell, prepared['input_set_id'], digest, [uid], [lid],
        build_spec_ref=reference, expected_units=units, expected_links=frozen_links, expected_link_specs=links)
    folder = runner.root / 'attempts' / attempt['attempt_id']
    scatter = folder / 'test.sct'
    scatter.write_bytes(coex.SCATTER.encode())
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
        source_root = Path(coex.__file__).resolve().parents[2]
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
    if coex._runner_bindings() != prepared['configuration']['runner_sources']:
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
        source = Path(prepared['product_root']) / coex.ROOT / name
        bound = tools._bind(source, 'assertion_source')
        logical = 'tests/original/' + coex.ROOT + name
        assertion_refs.append({'artifact_ref': bound['artifact_ref'], 'sha256': bound['sha256'], 'bytes': bound['bytes'],
                               'kind': 'ASSERTION_SOURCE', 'logical_path': logical})
    source_binding = {'test_source': 'tests/original/' + coex.ROOT + 'coexistence_mock.c',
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
    for name in coex.FILES:
        proof(Path(prepared['product_root']) / coex.ROOT / name, 'tests/original/' + coex.ROOT + name,
              'TEST' if name == 'coexistence_mock.c' else 'ASSERTION')
    for binding in prepared['configuration']['runner_sources']:
        proof(Path(coex.__file__).resolve().parents[2] / binding['source_path'], 'adapters/' + binding['source_path'], 'ADAPTER')
    for name, path in tools.tools.items():
        proof(path, 'tools/' + name + '.exe', 'TOOL')
    for library in linked.get('resolved_libraries', []) if linked else []:
        proof(Path(library['physical_path']), 'tools/libraries/' + library['sha256'] + '/' + Path(library['physical_path']).name, 'TOOL')
    config = folder / 'comparison_configuration.json'
    write_new(config, {'optimization': prepared['optimization'], 'flags': prepared['configuration']['logical_flags'],
                      'scatter_sha256': prepared['configuration']['scatter_sha256'], 'entry': prepared['entry'],
                      'product_revision': prepared['candidate_revision'], 'fixture_bindings': prepared['fixture_bindings'], 'runtime_id': runtime['runtime_id']})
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
