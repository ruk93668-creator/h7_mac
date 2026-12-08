"""QF1 offline integration: real Manager, adapter, journal, strict NOR and BSP stubs."""
from __future__ import annotations
import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import uuid


def digest(path):
    data = Path(path).read_bytes()
    return dict(bytes=len(data), sha256=hashlib.sha256(data).hexdigest())


def save(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('x', encoding='utf-8', newline='\n') as stream:
        json.dump(value, stream, ensure_ascii=False, sort_keys=True, indent=2)
        stream.write('\n')


def execute(argv, cwd, folder, environment=None, timeout=240):
    folder.mkdir(parents=True, exist_ok=False)
    save(folder / 'command.json', dict(argv=[str(x) for x in argv], cwd=str(cwd), timeout_seconds=timeout))
    with (folder / 'stdout.log').open('xb') as stdout, (folder / 'stderr.log').open('xb') as stderr:
        try:
            result = subprocess.run([str(x) for x in argv], cwd=cwd, env=environment,
                                    stdout=stdout, stderr=stderr, timeout=timeout, check=False)
            code, state = result.returncode, 'EXITED'
        except subprocess.TimeoutExpired:
            code, state = None, 'TIMEOUT'
    record = dict(exit_code=code, termination=state, stdout=digest(folder / 'stdout.log'),
                  stderr=digest(folder / 'stderr.log'))
    save(folder / 'result.json', record)
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', type=Path, default=Path(__file__).resolve().parents[3])
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--vcvars', type=Path,
                        default=Path('C:/Program Files/Microsoft Visual Studio/2022/Community/VC/Auxiliary/Build/vcvars64.bat'))
    parser.add_argument('--armcc', type=Path, default=Path('D:/32/ARM/ARMCC/bin/armcc.exe'))
    args = parser.parse_args()
    repo = args.repo.resolve(strict=True)
    run = args.output.resolve() / (datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + uuid.uuid4().hex[:12])
    run.mkdir(parents=True, exist_ok=False)
    inputs = run / 'inputs'
    names = ['CM7/Platform/Storage/qflash_nor.c', 'CM7/Platform/Storage/qflash_nor.h',
             'CM7/Platform/Storage/qflash_backup.c', 'CM7/Platform/Storage/qflash_backup.h',
             'CM7/Service/Configuration/config_qflash.c', 'CM7/Service/Configuration/config_qflash.h',
             'CM7/Service/Configuration/config_manager.c', 'CM7/Service/Configuration/config_manager.h',
             'CM7/Service/Configuration/config_model.c', 'CM7/Service/Configuration/config_model.h',
             'Common/Inc/qflash_config_layout.h', 'CM7/BSP/QSPI/bsp_qspi_config_store.h', 'CM7/BSP/QSPI/bsp_qspi.h', 'CM7/Platform/Time/platform_time.h',
             'Tests/ProductIntegration/Qflash1/qf1_test.c', 'Tests/ProductIntegration/Qflash1/qf1_nor_model.c',
             'Tests/ProductIntegration/Qflash1/qf1_nor_model.h', 'Tests/ProductIntegration/Qflash1/run_tests.py']
    bindings = []
    for name in names:
        source, copied = repo / name, inputs / name
        copied.parent.mkdir(parents=True, exist_ok=True)
        copied.write_bytes(source.read_bytes())
        bindings.append(dict(path=name, **digest(source)))
    includes = inputs / 'host_include'
    includes.mkdir()
    adaptations = []
    for name in ['Common/Inc/sys_result.h', 'CM7/Platform/Time/platform_time.h']:
        original = (repo / name).read_bytes()
        try:
            decoded, encoding = original.decode('utf-8'), 'utf-8'
        except UnicodeDecodeError:
            decoded, encoding = original.decode('gb18030'), 'gb18030'
        tokens = re.sub(r'/\*.*?\*/|//[^\r\n]*', '', decoded, flags=re.S).encode('ascii')
        basename = Path(name).name
        raw_path, adapted_path = includes / (basename + '.original.raw'), includes / basename
        raw_path.write_bytes(original)
        adapted_path.write_bytes(decoded.encode('utf-8'))
        adapted_tokens = re.sub(r'/\*.*?\*/|//[^\r\n]*', '', adapted_path.read_text(encoding='utf-8'), flags=re.S).encode('ascii')
        if tokens != adapted_tokens:
            raise ValueError('Header token change in encoding seam: ' + name)
        if name not in names:
            bindings.append(dict(path=name, **digest(repo / name)))
        adaptations.append(dict(original=digest(raw_path), adapted=digest(adapted_path),
            non_comment_tokens_sha256=hashlib.sha256(tokens).hexdigest(),
            source_path=name, source_encoding=encoding,
            adaptation='Only legacy comment encoding changed; all non-comment C tokens ASCII/identical'))
    save(run / 'inputs.json', dict(files=bindings, public_headers=adaptations,
        hardware='NOT_RUN'))
    git = subprocess.run(['git', '-c', 'safe.directory=' + repo.as_posix(), 'rev-parse', 'HEAD'],
                         cwd=repo, capture_output=True, text=True, timeout=30)
    save(run / 'origin.json', dict(head=git.stdout.strip(), exit_code=git.returncode,
                                   source='Explicit immutable worktree-byte snapshot; includes not-yet-committed new files'))
    setup = run / 'environment.cmd'
    setup.write_text('@echo off\r\ncall "' + str(args.vcvars) + '" >nul\r\nif errorlevel 1 exit /b %errorlevel%\r\nset\r\n', encoding='ascii')
    result = subprocess.run(['cmd.exe', '/d', '/c', str(setup)], capture_output=True, timeout=60)
    save(run / 'environment_result.json', dict(exit_code=result.returncode,
         stderr=result.stderr.decode('mbcs', 'replace'), stdout_policy='Parsed in memory; never archive complete environment'))
    environment = dict(os.environ)
    if result.returncode == 0:
        for line in result.stdout.decode('mbcs', 'replace').splitlines():
            if '=' in line and not line.startswith('='):
                key, value = line.split('=', 1)
                for old in list(environment):
                    if old.upper() == key.upper():
                        del environment[old]
                environment[key] = value
    search = next((v for k, v in environment.items() if k.upper() == 'PATH'), '')
    cl = shutil.which('cl.exe', path=search)
    save(run / 'tools.json', dict(msvc=dict(path=cl, **digest(cl)) if cl else None,
         armcc=dict(path=str(args.armcc), **digest(args.armcc)) if args.armcc.is_file() else None,
         python=dict(path=sys.executable, **digest(sys.executable))))
    roots = [includes, inputs / 'Common/Inc', inputs / 'CM7/Platform/Storage', inputs / 'CM7/Service/Configuration',
             inputs / 'CM7/BSP/QSPI', inputs / 'CM7/Platform/Time', inputs / 'Tests/ProductIntegration/Qflash1']
    sources = [inputs / name for name in names if name.endswith('.c')]
    rows = []
    for mode, option in [('O0', '/Od'), ('O2', '/O2')]:
        folder = run / mode
        folder.mkdir()
        row = dict(optimization=mode, host='NOT_RUN', armcc='NOT_RUN')
        if cl:
            executable = folder / 'qf1_test.exe'
            command = [cl, '/nologo', '/TC', '/W4', '/WX', '/utf-8', option,
                       '/Fo' + str(folder) + os.sep, '/Fe' + str(executable)]
            command += ['/I' + str(path) for path in roots] + sources
            compiled = execute(command, folder, folder / 'host_compile', environment)
            text = (folder / 'host_compile/stdout.log').read_bytes() + (folder / 'host_compile/stderr.log').read_bytes()
            row['host_warnings'] = len(re.findall(rb'\bwarning C\d+', text))
            row['host_compile_exit'] = compiled['exit_code']
            if compiled['exit_code'] == 0 and row['host_warnings'] == 0:
                ran = execute([executable], folder, folder / 'host_run', environment)
                raw = (folder / 'host_run/stdout.log').read_text(encoding='ascii')
                cases = re.findall(r'^CASE:(\d+):([^:]+):(PASS|FAIL):(\d+)\r?$', raw, re.M)
                terminal = re.search(r'^COMPLETE:cases=(\d+),failed=(\d+),assertions=(\d+),phase_cuts=(\d+),adapter_bytes=(\d+),journal_bytes=(\d+)\r?$', raw, re.M)
                valid = ran['exit_code'] == 0 and len(cases) == 10 and terminal is not None
                if terminal:
                    valid = valid and int(terminal[1]) == len(cases) and int(terminal[2]) == 0
                    valid = valid and all(state == 'PASS' for _, _, state, _ in cases)
                    valid = valid and sum(int(n) for _, _, _, n in cases) == int(terminal[3])
                    row.update(assertions=int(terminal[3]), phase_cuts=int(terminal[4]), adapter_bytes=int(terminal[5]),
                               journal_bytes=int(terminal[6]), cases=[dict(id=int(i), name=n, status=s, assertions=int(a)) for i, n, s, a in cases])
                row['host'] = 'PASS' if valid else 'FAIL'
                stalled = execute([executable, '--bsp-stalled'], folder, folder / 'bsp_stalled', environment)
                row['stalled_tick'] = 'PASS' if stalled['exit_code'] == 0 and b'STALLED_TICK:PASS:init_calls=0' in (folder / 'bsp_stalled/stdout.log').read_bytes() else 'FAIL'
            else:
                row['host'] = 'COMPILE_ERROR'
        if args.armcc.is_file():
            units = []
            for source in sources:
                obj = folder / (source.stem + '.arm.o')
                command = [args.armcc, '--cpu', 'Cortex-M7.fp.sp', '--c99', '-' + mode]
                for include in roots:
                    command += ['-I', include]
                built = execute(command + ['-c', source, '-o', obj], folder, folder / (source.stem + '_armcc'))
                raw = (folder / (source.stem + '_armcc/stdout.log')).read_bytes() + (folder / (source.stem + '_armcc/stderr.log')).read_bytes()
                units.append(dict(source=source.relative_to(inputs).as_posix(), exit_code=built['exit_code'],
                                  warnings=len(re.findall(rb'\bWarning:', raw)), object=digest(obj) if obj.is_file() else None))
            row['armcc_units'] = units
            row['armcc'] = 'PASS' if all(u['exit_code'] == 0 and u['warnings'] == 0 for u in units) else 'COMPILE_ERROR'
        rows.append(row)
    unchanged = all(digest(repo / b['path']) == dict(bytes=b['bytes'], sha256=b['sha256']) for b in bindings)
    final = dict(status='PASS' if unchanged and all(r['host'] == 'PASS' and r['armcc'] == 'PASS' and r.get('stalled_tick') == 'PASS' for r in rows) else 'NEEDS_FIX',
                 hardware='NOT_RUN', source_unchanged=unchanged, rows=rows,
                 scope='REAL_CONFIG_MANAGER_ADAPTER_APPEND_JOURNAL_WITH_STRICT_OFFLINE_NOR_AND_READONLY_BSP_STUB')
    save(run / 'results.json', final)
    save(run / 'sha256.json', {p.relative_to(run).as_posix(): digest(p) for p in sorted(run.rglob('*')) if p.is_file() and p.name != 'sha256.json'})
    print(json.dumps(dict(run=str(run), **final), ensure_ascii=False), flush=True)
    return int(final['status'] != 'PASS')


if __name__ == '__main__':
    raise SystemExit(main())
