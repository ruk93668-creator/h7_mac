"""Copy raw text evidence byte-for-byte; inventory local binary artifacts by hash."""
import argparse
import hashlib
import json
import os
import pathlib
import subprocess

ROOT = pathlib.Path(__file__).resolve().parents[3]
BASE_OUTPUT = pathlib.Path('D:/32/STM32H7/h7_mac_wk/output')


def sha(path):
    value = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            value.update(block)
    return value.hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('destination', type=pathlib.Path)
    args = parser.parse_args()
    destination = args.destination.resolve()
    destination.mkdir(parents=True, exist_ok=False)
    runs = [BASE_OUTPUT / ('ethernet_m1_validation_20261205_' + n) for n in ('01', '02')]
    history = sorted((ROOT / 'output').glob('M1*'))
    rows = []
    excluded = []
    for source in [*runs, *history]:
        if not source.exists():
            raise ValueError('Missing run path: ' + str(source))
        if source.is_file():
            files = [source]
        else:
            files = []
            for directory, folders, names in os.walk(source):
                for name in list(folders):
                    if name in ('.git', 'board_profile_tree', '__pycache__', 'python_deps'):
                        excluded.append(str(pathlib.Path(directory) / name))
                        folders.remove(name)
                files.extend(pathlib.Path(directory) / name for name in names)
            files.sort()
        for path in files:
            relative = path.name if source.is_file() else path.relative_to(source).as_posix()
            row = {'run': source.name, 'path': relative, 'original': str(path.resolve()),
                'bytes': path.stat().st_size, 'sha256': sha(path)}
            # Logs retain their original bytes; .txt permits evidence to be versioned
            # without overriding the repository's binary/build-output exclusions.
            if path.suffix.lower() in ('.json', '.log', '.txt', '.md', '.uvprojx', '.bat'):
                archive_name = relative + '.txt' if path.suffix.lower() in ('.log', '.bat', '.uvprojx') else relative
                archived = destination / source.name / archive_name
                archived.parent.mkdir(parents=True, exist_ok=True)
                with archived.open('xb') as stream:
                    stream.write(path.read_bytes())
                if sha(archived) != row['sha256']:
                    raise ValueError('Evidence copy mismatch: ' + str(path))
                row['archive'] = archived.relative_to(ROOT).as_posix()
                row['original_bytes_preserved'] = True
            else:
                row['archive'] = None
                row['retention'] = 'LOCAL_BUILD_ARTIFACT_HASH_ONLY'
            rows.append(row)
    payload = {'schema': 1, 'source_commit': subprocess.check_output(
        ['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
        'files': rows, 'local_files': len(rows),
        'archived_raw_text_files': sum(r['archive'] is not None for r in rows),
        'excluded_source_or_dependency_directories': excluded,
        'source_export_note': 'BoardProfiles exported source trees are reproduced by the frozen Git commit plus test-only patch; their original input manifests and isolation proof are archived separately',
        'firmware_uploaded': False, 'hardware': 'NOT_RUN'}
    (destination / 'FILE_LIST.json').write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({k: payload[k] for k in ('local_files', 'archived_raw_text_files', 'firmware_uploaded')}))


if __name__ == '__main__':
    main()
