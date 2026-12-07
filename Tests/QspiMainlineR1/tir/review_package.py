"""审计子集的原字节分片与还原；不改变 export 选择规则，不冒充完整源封包。"""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import re
import shutil

from .evidence import write_new
from .hashes import IntegrityError, ensure_unique_paths, raw_sha256, resolve_inside, strict_loads

SCOPE = 'RAW_BYTE_PACKAGE_OF_METADATA_REVIEW_SUBSET_NOT_FULL_SOURCE_SEAL'
DEFAULT_CHUNK_BYTES = 32 * 1024 * 1024
MAX_CHUNK_BYTES = 64 * 1024 * 1024


def _sha(value):
    if not isinstance(value, str) or not re.fullmatch('[0-9a-f]{64}', value):
        raise IntegrityError('missing/invalid raw SHA256')
    return value


def _entry(row):
    if not isinstance(row, dict) or type(row.get('bytes')) is not int or row['bytes'] < 0:
        raise IntegrityError('invalid source file size')
    _sha(row.get('sha256'))
    if not isinstance(row.get('path'), str): raise IntegrityError('missing source file path')
    ensure_unique_paths([row['path']])


def _files(root):
    actual = set()
    for path in root.rglob('*'):
        relative = path.relative_to(root).as_posix()
        resolve_inside(root, relative)
        if path.is_file(): actual.add(relative)
    return actual


def _selection(root, expected):
    root = Path(root).resolve(strict=True)
    path = resolve_inside(root, 'review_selection.json')
    if raw_sha256(path) != _sha(expected): raise IntegrityError('source review selection raw SHA256 differs')
    value = strict_loads(path.read_bytes())
    if (value.get('scope') != 'TEXT_REVIEW_SUBSET_NOT_STANDALONE_SEAL' or value.get('metadata_only') is not True):
        raise IntegrityError('only explicitly metadata-only review subsets may be packaged')
    _sha(value.get('full_run_manifest_sha256'))
    files = value.get('included')
    if not isinstance(files, list): raise IntegrityError('source selection file list is absent')
    for row in files: _entry(row)
    ensure_unique_paths([row['path'] for row in files] + ['review_selection.json'])
    actual = _files(root)
    if actual != {row['path'] for row in files} | {'review_selection.json'}:
        raise IntegrityError('source review subset contains missing or undeclared files')
    for row in files:
        path = resolve_inside(root, row['path'])
        if path.stat().st_size != row['bytes'] or raw_sha256(path) != row['sha256']:
            raise IntegrityError('source review file differs from its original export selection')
    return value


def package_review(source, destination, *, source_selection_sha256, chunk_bytes=DEFAULT_CHUNK_BYTES):
    if type(chunk_bytes) is not int or not 0 < chunk_bytes <= MAX_CHUNK_BYTES:
        raise IntegrityError('chunk size must be a positive integer no larger than 64 MiB')
    source, destination = Path(source).resolve(strict=True), Path(destination).resolve(strict=False)
    if destination.is_relative_to(source) or source.is_relative_to(destination):
        raise IntegrityError('review package source and destination must be independent')
    selection = _selection(source, source_selection_sha256)
    reserved = {'package_manifest.json', 'package_manifest.sha256', 'source_review_selection.json'}
    for row in selection['included']:
        if row['path'] in reserved or row['path'].split('/')[0] == 'chunks':
            raise IntegrityError('source review file collides with packaging metadata namespace')
    destination.mkdir(parents=True, exist_ok=False)
    shutil.copyfile(source / 'review_selection.json', destination / 'source_review_selection.json')
    rows = []
    for row in selection['included']:
        path = resolve_inside(source, row['path'])
        if row['bytes'] <= chunk_bytes:
            target = resolve_inside(destination, row['path']); target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
            if target.stat().st_size != row['bytes'] or raw_sha256(target) != row['sha256']:
                raise IntegrityError('direct review file copy changed')
            rows.append({**row, 'storage': 'DIRECT', 'stored_path': row['path']})
        else:
            parts, offset, full = [], 0, hashlib.sha256()
            namespace = hashlib.sha256(row['path'].encode('utf-8')).hexdigest()
            with path.open('rb') as stream:
                while block := stream.read(chunk_bytes):
                    relative = 'chunks/' + namespace + '/' + f'{len(parts):06d}.bin'
                    target = resolve_inside(destination, relative); target.parent.mkdir(parents=True, exist_ok=True)
                    with target.open('xb') as output: output.write(block)
                    digest = hashlib.sha256(block).hexdigest()
                    if raw_sha256(target) != digest: raise IntegrityError('raw review chunk copy changed')
                    parts.append({'index': len(parts), 'offset': offset, 'path': relative, 'bytes': len(block), 'sha256': digest})
                    offset += len(block); full.update(block)
            if offset != row['bytes'] or full.hexdigest() != row['sha256']:
                raise IntegrityError('chunked source bytes changed during packaging')
            rows.append({**row, 'storage': 'CHUNKED', 'original_path_directly_copied': False,
                         'reconstruction': 'CONCATENATE_PARTS_IN_INDEX_ORDER_AS_RAW_BYTES', 'parts': parts})
    if _selection(source, source_selection_sha256) != selection:
        raise IntegrityError('source export selection changed during packaging')
    manifest = {'schema_version': 1, 'scope': SCOPE, 'chunk_bytes': chunk_bytes,
                'source_selection_sha256': source_selection_sha256,
                'source_full_run_manifest_sha256': selection['full_run_manifest_sha256'],
                'source_local_path': str(source), 'source_export_scope': selection['scope'],
                'source_selection_artifact': 'source_review_selection.json', 'files': rows,
                'meaning': 'Only an exact raw-byte package of the existing metadata subset; no full source seal, no test PASS claim',
                'hardware': 'NOT_RUN'}
    write_new(destination / 'package_manifest.json', manifest)
    manifest_sha = raw_sha256(destination / 'package_manifest.json')
    with (destination / 'package_manifest.sha256').open('xb') as output: output.write((manifest_sha + '\n').encode('ascii'))
    return verify_package(destination, expected_manifest_sha256=manifest_sha)


def verify_package(root, *, expected_manifest_sha256):
    root = Path(root).resolve(strict=True)
    expected = _sha(expected_manifest_sha256)
    if (root / 'package_manifest.sha256').read_text(encoding='ascii') != expected + '\n':
        raise IntegrityError('package checksum is not the externally expected raw manifest SHA256')
    manifest_path = resolve_inside(root, 'package_manifest.json')
    if raw_sha256(manifest_path) != expected: raise IntegrityError('package manifest raw SHA256 changed')
    value = strict_loads(manifest_path.read_bytes())
    if value.get('schema_version') != 1 or value.get('scope') != SCOPE:
        raise IntegrityError('unknown review package schema/scope')
    chunk_bytes = value.get('chunk_bytes')
    if type(chunk_bytes) is not int or not 0 < chunk_bytes <= MAX_CHUNK_BYTES:
        raise IntegrityError('invalid package chunk size')
    selection_path = resolve_inside(root, 'source_review_selection.json')
    if raw_sha256(selection_path) != _sha(value.get('source_selection_sha256')):
        raise IntegrityError('original export selection bytes changed')
    selection = strict_loads(selection_path.read_bytes())
    if (selection.get('scope') != value.get('source_export_scope') or selection.get('metadata_only') is not True
            or selection.get('full_run_manifest_sha256') != value.get('source_full_run_manifest_sha256')):
        raise IntegrityError('package source declaration does not match its preserved original selection')
    files = value.get('files')
    if not isinstance(files, list): raise IntegrityError('package file list is missing')
    originals = selection.get('included')
    if not isinstance(originals, list): raise IntegrityError('preserved source file list is missing')
    for row in [*originals, *files]: _entry(row)
    ensure_unique_paths(row['path'] for row in originals); ensure_unique_paths(row['path'] for row in files)
    if [(r['path'], r['bytes'], r['sha256']) for r in originals] != [(r['path'], r['bytes'], r['sha256']) for r in files]:
        raise IntegrityError('packaging dropped, reordered or changed an original selected file')
    stored = ['package_manifest.json', 'package_manifest.sha256', 'source_review_selection.json']
    chunked = 0
    for row in files:
        digest, count = hashlib.sha256(), 0
        if row.get('storage') == 'DIRECT':
            if row['bytes'] > chunk_bytes or row.get('stored_path') != row['path']:
                raise IntegrityError('oversized or remapped direct source file')
            path = resolve_inside(root, row['stored_path']); stored.append(row['stored_path'])
            if path.stat().st_size != row['bytes']: raise IntegrityError('direct file size changed')
            with path.open('rb') as stream:
                while block := stream.read(1024 * 1024): count += len(block); digest.update(block)
        elif row.get('storage') == 'CHUNKED':
            chunked += 1
            parts = row.get('parts')
            if (row['bytes'] <= chunk_bytes or not isinstance(parts, list) or
                    len(parts) != (row['bytes'] + chunk_bytes - 1) // chunk_bytes or
                    row.get('original_path_directly_copied') is not False or
                    row.get('reconstruction') != 'CONCATENATE_PARTS_IN_INDEX_ORDER_AS_RAW_BYTES'):
                raise IntegrityError('invalid raw-byte chunk representation')
            for index, part in enumerate(parts):
                _entry(part)
                size = min(chunk_bytes, row['bytes'] - count)
                if part.get('index') != index or part.get('offset') != count or part['bytes'] != size:
                    raise IntegrityError('missing, reordered or overlapping raw-byte chunk')
                path = resolve_inside(root, part['path']); stored.append(part['path'])
                raw = path.read_bytes()
                if len(raw) != size or hashlib.sha256(raw).hexdigest() != part['sha256']:
                    raise IntegrityError('raw-byte chunk content/hash changed')
                count += len(raw); digest.update(raw)
        else: raise IntegrityError('unknown review file storage method')
        if count != row['bytes'] or digest.hexdigest() != row['sha256']:
            raise IntegrityError('raw-byte concatenation does not reproduce the complete original file')
    ensure_unique_paths(stored)
    actual = _files(root)
    if actual != set(stored): raise IntegrityError('review package has missing or undeclared files')
    for relative in actual: resolve_inside(root, relative)
    return {'status': 'PASS', 'scope': SCOPE, 'manifest_sha256': expected, 'files': len(stored),
            'source_files': len(files), 'chunked_source_files': chunked,
            'raw_reconstruction_hashes_verified': True, 'hardware': 'NOT_RUN'}


def restore_review(package, destination, *, expected_manifest_sha256):
    integrity = verify_package(package, expected_manifest_sha256=expected_manifest_sha256)
    package, destination = Path(package).resolve(strict=True), Path(destination).resolve(strict=False)
    if destination.is_relative_to(package) or package.is_relative_to(destination):
        raise IntegrityError('restored subset must be outside the package')
    destination.mkdir(parents=True, exist_ok=False)
    manifest = strict_loads((package / 'package_manifest.json').read_bytes())
    shutil.copyfile(package / 'source_review_selection.json', destination / 'review_selection.json')
    for row in manifest['files']:
        target = resolve_inside(destination, row['path']); target.parent.mkdir(parents=True, exist_ok=True)
        with target.open('xb') as stream:
            refs = [row['stored_path']] if row['storage'] == 'DIRECT' else [part['path'] for part in row['parts']]
            for relative in refs:
                with resolve_inside(package, relative).open('rb') as source: shutil.copyfileobj(source, stream)
        if target.stat().st_size != row['bytes'] or raw_sha256(target) != row['sha256']:
            raise IntegrityError('restored original file failed its complete raw hash')
    _selection(destination, manifest['source_selection_sha256'])
    if verify_package(package, expected_manifest_sha256=expected_manifest_sha256) != integrity:
        raise IntegrityError('source package changed during restore')
    return {'status': 'PASS', 'scope': 'RESTORED_EXACT_METADATA_SUBSET_NOT_FULL_SOURCE_SEAL',
            'files': len(manifest['files']) + 1, 'package_manifest_sha256': integrity['manifest_sha256'],
            'source_selection_sha256': manifest['source_selection_sha256'], 'hardware': 'NOT_RUN'}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    package = sub.add_parser('package-review'); package.add_argument('source', type=Path)
    package.add_argument('--output', type=Path, required=True)
    package.add_argument('--source-selection-sha256', required=True)
    package.add_argument('--chunk-bytes', type=int, default=DEFAULT_CHUNK_BYTES)
    for name in ('verify-review-package', 'restore-review'):
        command = sub.add_parser(name); command.add_argument('package', type=Path)
        command.add_argument('--manifest-sha256', required=True)
        if name == 'restore-review': command.add_argument('--output', type=Path, required=True)
    args = parser.parse_args(argv)
    if args.command == 'package-review':
        result = package_review(args.source, args.output, source_selection_sha256=args.source_selection_sha256,
                                chunk_bytes=args.chunk_bytes)
    elif args.command == 'restore-review':
        result = restore_review(args.package, args.output, expected_manifest_sha256=args.manifest_sha256)
    else: result = verify_package(args.package, expected_manifest_sha256=args.manifest_sha256)
    print(result); return 0


if __name__ == '__main__': raise SystemExit(main())
