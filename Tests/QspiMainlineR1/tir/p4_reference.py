"""独立旧框架控制运行；只观察，不作为新测试的执行依赖。"""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
import uuid

from .audit import FROZEN, audit
from .evidence import freeze_build_spec, seal, write_new
from .hashes import IntegrityError, raw_sha256, strict_loads, structural_digest
from .runner import Runner
from .runtime_inputs import prepare_runtime,verify_runtime,worker_environment


def _git(root: Path, *arguments: str) -> bytes:
    return subprocess.check_output(['git', '-c', 'safe.directory=' + str(root), *arguments], cwd=root)


def run_reference(repo: Path, reference: Path, output: Path, group: str,
                  optimization: str, dependencies: list[Path], *, timeout_ms: int = 1800000):
    """冻结旧入口及实际嵌套进程，保留旧失败；不声明 P4 等价通过。"""
    repo, reference = repo.resolve(), reference.resolve()
    admission = audit(repo)
    allowed_mode=(optimization=='BOTH') if group=='coex' else optimization in {'O0','O2'}
    if admission['status'] != 'PASS' or group not in {'bsp', 'v3','coex'} or not allowed_mode:
        raise IntegrityError('旧对照准入或模式无效')
    if _git(reference, 'rev-parse', 'HEAD').decode().strip() != FROZEN:
        raise IntegrityError('旧对照树不是冻结 P0 版本')
    if _git(reference, 'status', '--porcelain', '--untracked-files=no'):
        raise IntegrityError('旧对照树存在 tracked 修改，拒绝覆盖或执行')
    # 旧入口本来包含派生行为；原文件逐字节保存，绝不在新框架内改写或导入。
    originals = []
    prefixes=['Tests/QspiFlashQ1/Integration','Tests/UsbUvcDescriptors','Tests/ApplicationV3']
    if group=='coex':prefixes.append('Tests/CameraLifecycleC1')
    for prefix in prefixes:
        for raw in _git(reference, 'ls-files', '-z', prefix).split(b'\0'):
            if raw:
                path = raw.decode('utf-8')
                if Path(path).suffix.lower() in {'.py', '.c', '.h'}:
                    file = reference / path
                    originals.append({'source_path': path, 'sha256': raw_sha256(file), 'bytes': file.stat().st_size})
    input_value = {'revision': FROZEN, 'group': group, 'optimization_requested': optimization,
                   'originals': originals, 'hardware': 'NOT_RUN'}
    input_id = structural_digest('tir.legacy-reference-input', input_value)
    runner = Runner.create(output, plan_digest=input_id,
                           run_id='ref-' + group + '-' + optimization + '-' + uuid.uuid4().hex)
    result = None
    try:
        runtime = prepare_runtime(runner.root,dependencies)
        input_value['runtime_id'] = runtime['runtime_id']
        input_id = structural_digest('tir.legacy-reference-input',input_value)
        write_new(runner.root / 'inputs/admission.json', admission)
        write_new(runner.root / 'inputs/originals.json', input_value)
        helper = Path(__file__).with_name('adapters') / 'keil_capture.py'
        helper_copy = runner.root / 'inputs/observer.py'
        helper_copy.write_bytes(helper.read_bytes())
        bootstrap = runner.root/'inputs/import_observer'
        bootstrap.mkdir()
        (bootstrap/'sitecustomize.py').write_bytes(Path(__file__).with_name('legacy_sitecustomize.py').read_bytes())
        write_new(runner.root / 'inputs/observer.json', {'sha256':raw_sha256(helper_copy),
            'source_path':str(helper), 'role':'TRANSPARENT_HOST_DEBUG_PROCESS_OBSERVER',
            'prior_validation':'P1 real compiler/assembler/linker and UV4 nested capture',
            'control_conditions':'argv, stdout/stderr and process exit values are forwarded unchanged'})
        spec_ref = 'inputs/reference-spec.json'
        digest = freeze_build_spec(runner.root, spec_ref, {'expected_units':[], 'expected_links':[],
            'no_link_reason':'Independent legacy reference; child build records are external raw observations, not a new typed product build',
            'input':input_value})
        attempt = runner.attempts.allocate('legacy-reference/' + group + '/' + optimization,
            input_id, digest, [], [], build_spec_ref=spec_ref, expected_units=[], expected_links={}, expected_link_specs=[])
        # 输出树仅由原入口创建；每次新 run/new attempt，从不覆盖历史输出。
        folder = runner.root / 'attempts' / attempt['attempt_id']
        trace = folder / 'capture'
        imports = folder/'import_audit'
        imports.mkdir()
        control = runner.root / 'legacy_output'
        if group=='coex':
            # 原入口自己执行 O0/O2；不传入假的单等级标签，也不改写任何旧源码。
            command=[sys.executable,str(reference/'Tests/QspiFlashQ1/Integration/run_mock.py'),str(control)]
        else:
            command = [sys.executable, str(reference/'Tests/QspiFlashQ1/Integration/regression.py'),
                       str(control), '--group', group, '--optimization', optimization]
        invoke = [sys.executable, str(helper_copy), '--cwd', str(reference), '--output', str(trace),
                  '--timeout', str(max(1, timeout_ms // 1000)), '--', *command]
        write_new(runner.root/'inputs/invocation.json', {'command':command,
            'observer_command':invoke, 'reference_root':str(reference), 'input_set_id':input_id})
        process = runner.processes.spawn(invoke, reference, attempt_id=attempt['attempt_id'],
            role='INDEPENDENT_LEGACY_REFERENCE', timeout_ms=timeout_ms + 20000,
            environment={**worker_environment(runtime),'PYTHONPATH':os.pathsep.join([str(bootstrap),runtime['pythonpath']]),
                         'PYTHONIOENCODING':'utf-8', 'PYTHONDONTWRITEBYTECODE':'1',
                         'TIR_LEGACY_IMPORT_AUDIT':str(imports),
                         'GIT_CONFIG_COUNT':'1', 'GIT_CONFIG_KEY_0':'safe.directory',
                         'GIT_CONFIG_VALUE_0':str(reference)})
        observed = strict_loads((trace/'process_trace.json').read_bytes()) if (trace/'process_trace.json').is_file() else None
        tools = [row for row in (observed or {}).get('processes', [])
                 if Path(row.get('executable_path','')).name.lower() in {'armcc.exe','armasm.exe','armlink.exe','fromelf.exe'}]
        actual_optimization = []
        for row in tools:
            if Path(row['executable_path']).name.lower() == 'armcc.exe':
                actual_optimization.append({'pid':row['pid'], 'argv':row.get('effective_argv'),
                    'optimization':[a for a in row.get('effective_argv',[]) if a in {'-O0','-O1','-O2','-O3'}],
                    'executable_sha256':row.get('executable_sha256'), 'exit_code':row.get('exit_code')})
        import_rows = [strict_loads(p.read_bytes()) for p in imports.glob('*.json')]
        python_processes = [r for r in (observed or {}).get('processes',[])
                            if Path(r.get('executable_path','')).name.lower() in {'python.exe','python3.exe'}]
        missing = [r.get('capture_id',r['pid']) for r in python_processes if not any(
            x['pid']==r['pid'] and r['started_monotonic_ns']<=x['started_monotonic_ns']<=r.get('ended_monotonic_ns',0)
            for x in import_rows)]
        observer_rows=[r for r in import_rows if r['pid']==process['pid']]
        imports_ok = (not missing and len(import_rows)==len(python_processes)+len(observer_rows)
                      and len(observer_rows)<=1 and all(x['status']=='PASS' for x in import_rows))
        verify_runtime(runtime)
        unchanged = not _git(reference, 'status', '--porcelain', '--untracked-files=no')
        unchanged &= all(raw_sha256(reference/r['source_path']) == r['sha256'] for r in originals)
        capture_ok = bool(observed and observed.get('capture_complete') and unchanged and tools and imports_ok)
        final_attempt = runner.attempts.finish(attempt['attempt_id'])
        result = {'status':'NOT_VERIFIED' if capture_ok else 'BLOCKED',
            'scope':'INDEPENDENT_OLD_CONTROL_NOT_P4_EQUIVALENCE', 'group':group,
            'optimization_requested':optimization, 'old_hal_optimization':'NOT_APPLICABLE_MOCK_API_STUBS' if group=='coex' else 'O2_FIXED_NOT_OUTER_LABEL',
            'process_exit_code':process.get('exit_code'), 'capture_complete':capture_ok,
            'original_sources_unchanged':bool(unchanged), 'tool_processes':len(tools),
            'runtime_id':runtime['runtime_id'],'import_audit_complete':imports_ok,'missing_import_records':missing,
            'import_audit_records':len(import_rows),
            'actual_compile_commands':actual_optimization, 'build_attempt_state':final_attempt['state'],
            'trace_artifact':(trace/'process_trace.json').relative_to(runner.root).as_posix(),
            'legacy_output':control.relative_to(runner.root).as_posix(), 'hardware':'NOT_RUN'}
        write_new(runner.root/'results/reference.json', result)
    finally:
        runner.close()
    try:
        seal(runner.root)
    except Exception as exc:
        result['status'] = 'BLOCKED'
        write_new(runner.root/'results/seal-blocked.json', {'status':'BLOCKED','reason':f'{type(exc).__name__}: {exc}'})
    return runner.root, result
