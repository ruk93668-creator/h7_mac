"""Bind actual compiler dependencies and protected user files to the delivery tree."""
import argparse
import hashlib
import json
import pathlib
import re
import subprocess

ROOT = pathlib.Path(__file__).resolve().parents[3]
ORIGINAL = pathlib.Path('D:/32/STM32H7/h7_mac_wk')
PRODUCT = '37d2a36dafb8ae53d1c79c42c640664f1acd8d3c'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def git(*args, cwd=ROOT):
    return subprocess.check_output(['git', '-c', 'safe.directory=' + cwd.as_posix(), *args], cwd=cwd)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--formal-root', type=pathlib.Path, required=True)
    parser.add_argument('--output', type=pathlib.Path, required=True)
    args = parser.parse_args()
    baseline = json.loads((ROOT / 'Docs/Ethernet/Integration/Evidence/M0/WORKSPACE_PROTECTION_BEFORE.json').read_text(encoding='utf-8'))
    checks = []
    for row in baseline['modified_tracked']:
        path = ORIGINAL / row['path']
        actual = sha(path.read_bytes()) if path.exists() else None
        checks.append({'path': row['path'], 'exists': path.exists(), 'sha256': actual,
            'unchanged': path.exists() == row['exists'] and actual == row['sha256']})
    original_git = {'head': git('rev-parse', 'HEAD', cwd=ORIGINAL).decode().strip(),
        'branch': git('branch', '--show-current', cwd=ORIGINAL).decode().strip(),
        'status_sha256': sha(git('status', '--porcelain=v1', '-z', cwd=ORIGINAL)),
        'diff_sha256': sha(git('diff', 'HEAD', '--binary', '--full-index', cwd=ORIGINAL)),
        'cached_diff_sha256': sha(git('diff', '--cached', '--binary', '--full-index', cwd=ORIGINAL))}
    original_git['head_unchanged'] = original_git['head'] == baseline['original_head']
    original_git['branch_unchanged'] = original_git['branch'] == baseline['original_branch']
    for key in ('status_sha256', 'diff_sha256', 'cached_diff_sha256'):
        original_git[key + '_matches_m0'] = original_git[key] == baseline[key]
    names = [p.decode() for p in git('ls-files', '-z').split(b'\0') if p]
    canonical = {name.casefold(): name for name in names}
    product_changes = git('diff', '--name-only', PRODUCT, 'HEAD', '--', '.', ':!Docs', ':!Tests', ':!.gitignore').decode().splitlines()
    targets = {}
    for key in ('cm7_jpeg', 'cm7_raw', 'cm4'):
        directory = args.formal_root / key
        record = json.loads((directory / 'result.json').read_text(encoding='utf-8'))
        command = json.loads((directory / 'command.json').read_text(encoding='utf-8'))
        if record['status'] != 'PASS' or record['errors'] or record['warnings'] or not record['source_stable']:
            raise ValueError('Formal build has not passed: ' + key)
        workdir = pathlib.Path(command['cwd'])
        clone = workdir.parent
        inputs = {}
        dependency_files = sorted(directory.glob('*.d'))
        for path in dependency_files:
            for line in path.read_text(encoding='utf-8', errors='strict').splitlines():
                match = re.search(r'\.o:\s*(.+)$', line, re.I)
                if match:
                    dependency = (workdir / match.group(1).strip()).resolve()
                    if not dependency.is_file():
                        raise ValueError('Missing actual dependency: ' + str(dependency))
                    inputs[str(dependency)] = sha(dependency.read_bytes())
        if len(dependency_files) < (100 if key.startswith('cm7') else 40) or not inputs:
            raise ValueError('Incomplete compiler dependency graph: ' + key)
        repository, external = [], []
        for path, digest in sorted(inputs.items()):
            file = pathlib.Path(path)
            if clone in file.parents:
                relative = file.relative_to(clone).as_posix()
                actual_name = canonical.get(relative.casefold())
                if actual_name is None:
                    raise ValueError('Untracked compiler input: ' + relative)
                current = sha((ROOT / actual_name).read_bytes())
                if current != digest:
                    raise ValueError('Compiled input differs from delivery: ' + actual_name)
                repository.append({'path': actual_name, 'sha256': digest})
            else:
                external.append({'path': path, 'sha256': digest})
        rte = [path for path in inputs if pathlib.Path(path).name.lower() == 'rte_components.h']
        targets[key] = {'status': 'PASS', 'dependency_files': len(dependency_files),
            'repository_inputs': repository, 'external_toolchain_headers': external,
            'rte_headers_consumed': rte, 'result_json_sha256': sha((directory / 'result.json').read_bytes())}
    protected = all(row['unchanged'] for row in checks) and original_git['head_unchanged'] and original_git['branch_unchanged'] and all(
        original_git[key + '_matches_m0'] for key in ('status_sha256', 'diff_sha256', 'cached_diff_sha256'))
    report = {'status': 'PASS' if protected and not product_changes else 'FAIL',
        'source_commit': git('rev-parse', 'HEAD').decode().strip(), 'product_reference': PRODUCT,
        'product_diff_from_reference': product_changes, 'protected_user_files': checks,
        'original_git': original_git, 'actual_formal_dependencies': targets,
        'hardware': 'NOT_RUN', 'user_rte_copied_into_candidate': False}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open('x', encoding='utf-8') as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2)
        stream.write('\n')
    print(json.dumps({'status': report['status'], 'protected_files': len(checks),
        'original_git': original_git, 'rte_dependencies': {k: len(v['rte_headers_consumed']) for k, v in targets.items()}}))
    return report['status'] != 'PASS'


if __name__ == '__main__':
    raise SystemExit(main())
