"""Copy original offline JSON/text logs without replacing their source files."""
from __future__ import annotations
import argparse
from pathlib import Path
import shutil

from h3_common import dump, sha_file, utc_now
import h3_common


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runs-root', type=Path, required=True)
    parser.add_argument('--prefix', default='main_h3_host_offline_20261205_')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    base = args.runs_root.resolve()
    args.output.mkdir(parents=True, exist_ok=False)
    rows, omitted = [], []
    for run in sorted(base.glob(args.prefix + '*')):
        if not run.is_dir() or not run.resolve().is_relative_to(base):
            continue
        for path in sorted(run.rglob('*')):
            if not path.is_file():
                continue
            relative = Path(run.name) / path.relative_to(run)
            item = {'original_path': str(path.resolve()), 'path': relative.as_posix(),
                    'bytes': path.stat().st_size, 'sha256': sha_file(path)}
            if path.suffix.lower() not in ('.json', '.jsonl', '.log', '.txt', '.ini'):
                omitted.append(item)
                continue
            target = args.output / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            with path.open('rb') as source, target.open('xb') as output:
                shutil.copyfileobj(source, output)
            if sha_file(target) != item['sha256']:
                raise ValueError('archive copy hash mismatch')
            rows.append(item)
    host = Path(__file__).resolve().parent
    sources = [{'path': path.name, 'sha256': sha_file(path), 'bytes': path.stat().st_size}
               for path in sorted(host.iterdir()) if path.is_file() and (path.suffix == '.py' or path.name == 'README.md')]
    dump(args.output / 'SOURCE_SHA256.json', sources)
    dump(args.output / 'ARCHIVE_INDEX.json', {'utc': utc_now(), 'evidence_kind': 'OFFLINE_SOFTWARE_ONLY_NO_BOARD_OR_SOCKET',
        'copied_original_files': rows, 'omitted_generated_binary_fixtures': omitted,
        'unchanged_receiver_dependency_sha256': sha_file(h3_common.wire.__file__),
        'note': 'Original source runs preserved in place. Omitted synthetic AVI/JPEG/PCAP stay at original paths; no hardware evidence is represented by these fixtures.'})
    manifest = [{'path': path.relative_to(args.output).as_posix(), 'sha256': sha_file(path), 'bytes': path.stat().st_size}
                for path in sorted(args.output.rglob('*')) if path.is_file()]
    dump(args.output / 'SHA256SUMS.json', manifest)
    print(f'ARCHIVE_PASS originals={len(rows)} binary_fixtures_left_in_place={len(omitted)}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
