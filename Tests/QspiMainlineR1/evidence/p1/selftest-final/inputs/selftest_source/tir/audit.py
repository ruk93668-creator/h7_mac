"""冻结 P0、生产输入与原始历史证据的只读核验。"""
import json
from pathlib import Path
import subprocess

from .hashes import raw_sha256


FROZEN = '3f02925785c0dfda3fadbd155b01abcf46fd0e32'


def audit(repo: Path) -> dict:
    repo = repo.resolve()
    command = ['git', '-c', 'safe.directory=' + str(repo)]
    head = subprocess.check_output(command + ['rev-parse', 'HEAD'], cwd=repo).decode().strip()
    ancestor = subprocess.run(command + ['merge-base', '--is-ancestor', FROZEN, head], cwd=repo).returncode == 0
    manifest = json.loads((repo / 'Docs/QSPI/TIR_P0_SHA256.json').read_bytes())
    failures = []
    for file in manifest['files']:
        path = repo / file['path']
        if not path.is_file() or raw_sha256(path) != file['sha256'] or path.stat().st_size != file['bytes']:
            failures.append(file['path'])
    production = json.loads((repo / 'Docs/QSPI/TIR_P0_UnchangedInputs.json').read_bytes())
    for file in production['files']:
        path = repo / file['path']
        if not path.is_file() or raw_sha256(path) != file['sha256']:
            failures.append(file['path'])
    history = []
    for name in ('evidence', 'evidence_mainline_r1', 'evidence_closure_r1', 'evidence_f01'):
        directory = repo / 'Tests/QspiFlashQ1/Integration' / name
        entries = json.loads((directory / 'sha256.json').read_bytes())
        for path, digest in entries.items():
            if not (directory / path).is_file() or raw_sha256(directory / path) != digest:
                failures.append(str(directory / path))
        history.append({'directory': directory.relative_to(repo).as_posix(), 'members': len(entries),
                        'manifest_sha256': raw_sha256(directory / 'sha256.json')})
    changed = subprocess.check_output(command + ['diff', FROZEN, '--name-only'], cwd=repo).decode().splitlines()
    outside = [p for p in changed if not p.startswith(('Tests/QspiMainlineR1/', 'Docs/QSPI/TIR_'))]
    return {'schema_version': 1, 'status': 'PASS' if ancestor and not failures and not outside else 'BLOCKED',
            'head': head, 'frozen': FROZEN, 'contains_frozen': ancestor,
            'p0_manifest_sha256': raw_sha256(repo / 'Docs/QSPI/TIR_P0_SHA256.json'),
            'production_inputs_verified': len(production['files']), 'history': history,
            'failures': failures, 'outside_scope_changes': outside, 'hardware': 'NOT_RUN'}
