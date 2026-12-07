"""只合并已复核的同逻辑身份物理副本；保留每个来源，不接受角色或内容冲突。"""
from __future__ import annotations

import copy
from pathlib import Path

from .hashes import (IntegrityError, canonical_bytes, ensure_unique_paths, raw_sha256,
                     resolve_inside, structural_digest, validate_logical_path)


def normalize_manifest(root, manifest):
    root = Path(root).resolve(strict=True)
    if manifest.get('schema_version') != 1 or not isinstance(manifest.get('cases'), list):
        raise IntegrityError('comparison input manifest schema/cases is invalid')
    before_cases = canonical_bytes(manifest['cases'])
    rows = manifest.get('files')
    if not isinstance(rows, list):
        raise IntegrityError('comparison input file list is absent')
    ensure_unique_paths(row['path'] for row in rows)
    retained, groups, checked = [], {}, []
    for row in rows:
        logical = validate_logical_path(row['logical_path'])
        if row['role'] not in {'PRODUCT', 'TEST', 'ASSERTION', 'ADAPTER', 'TOOL', 'CONFIG'}:
            raise IntegrityError('comparison input role is invalid')
        if type(row['bytes']) is not int or row['bytes'] < 0:
            raise IntegrityError('comparison input length is invalid')
        path = resolve_inside(root, row['path'])
        if path.stat().st_size != row['bytes'] or raw_sha256(path) != row['sha256']:
            raise IntegrityError('comparison input alias raw bytes do not match its declaration')
        checked.append((path, row['bytes'], row['sha256']))
        identity = (row['role'], row['bytes'], row['sha256'])
        if logical in groups:
            group = groups[logical]
            first = group['retained']
            if (first['role'], first['bytes'], first['sha256']) != identity:
                raise IntegrityError('logical comparison input aliases conflict in role, length or content')
            group['physical_aliases'].append(copy.deepcopy(row))
        else:
            retained.append(copy.deepcopy(row))
            groups[logical] = {'logical_path': logical, 'retained': copy.deepcopy(row), 'physical_aliases': []}
    ensure_unique_paths(row['logical_path'] for row in retained)
    normalized = copy.deepcopy(manifest)
    normalized['files'] = retained
    if canonical_bytes(normalized['cases']) != before_cases:
        raise IntegrityError('alias normalization changed the original CaseSpec collection')
    for path, size, sha in checked:
        if path.stat().st_size != size or raw_sha256(path) != sha:
            raise IntegrityError('comparison input alias changed during normalization')
    ledger = {'schema_version': 1, 'operation': 'VERIFIED_EQUAL_CONTENT_PHYSICAL_ALIAS_COLLAPSE',
              'source_root': str(root), 'input_files': len(rows), 'output_files': len(retained),
              'original_manifest_structure_digest': structural_digest('tir.comparison-original-manifest', manifest),
              'normalized_manifest_structure_digest': structural_digest('tir.comparison-normalized-manifest', normalized),
              'cases_structure_digest': structural_digest('tir.comparison-cases', manifest['cases']),
              'case_collection_unchanged': True,
              'groups': [groups[key] for key in groups if groups[key]['physical_aliases']],
              'meaning': 'Publication metadata only; does not retroactively validate an invalid original manifest',
              'hardware': 'NOT_RUN'}
    return normalized, ledger
