"""封存只追加记录与原始字节；验证不重新执行测试。"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from .hashes import IntegrityError, canonical_bytes, ensure_unique_paths, raw_sha256, resolve_inside, strict_loads, structural_digest


def write_new(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('xb') as stream:
        stream.write(canonical_bytes(value) + b'\n')


def freeze_build_spec(root: Path, relative: str, value: dict) -> str:
    """保存可重算的结构摘要域和完整计划，再分配 Attempt。"""
    envelope = {'domain': 'tir.build-spec', 'schema_version': 1, 'value': value}
    write_new(resolve_inside(root, relative), envelope)
    return structural_digest('tir.build-spec', value)


class RecordStore:
    def __init__(self, root: Path):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def put(self, record: dict) -> str:
        identifier = record['record_id']
        if not identifier or any(c not in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-' for c in identifier):
            raise IntegrityError('记录 ID 不是安全文件名')
        path = self.root / 'records' / (identifier + '.json')
        write_new(path, record)
        return path.relative_to(self.root).as_posix()


def validate_records(records: list[dict], root: Path, frozen_attempts: dict | None = None,
                     *, strict_tool_schemas: bool = True, file_cache=None) -> list[str]:
    from .verification_cache import VerificationCache
    owned_cache=file_cache is None
    cache=file_cache or VerificationCache(root)
    if cache.root!=Path(root).resolve():raise IntegrityError('记录缓存属于另一个证据根')
    errors: list[str] = []
    index: dict[str, dict] = {}
    for record in records:
        identifier = record.get('record_id', record.get('process_id'))
        if not identifier or identifier in index:
            errors.append(f'重复/缺少 record_id: {identifier}')
        else:
            index[identifier] = record
        schema = {'COMPILER_INTERNAL': 'compiler_internal_record', 'COMPILE': 'compile_record', 'ASSEMBLE': 'assembly_record', 'LINK': 'link_record',
                  'KEIL_BUILD': 'keil_build_record'}.get(record.get('kind'))
        schema = schema or {'CompileRecord': 'compile_record', 'AssemblyRecord': 'assembly_record',
                            'LinkRecord': 'link_record', 'KeilBuildRecord': 'keil_build_record'}.get(record.get('record_type'))
        if strict_tool_schemas and schema:
            from .model import validate_record
            try:
                validate_record(schema, record)
            except ValueError as exc:
                errors.append(f'{identifier}: {exc}')
        if record.get('record_type') == 'CaseResult':
            from dataclasses import fields
            from .model import CaseResult, validate_record
            payload = record.get('payload', {k: record[k] for k in (f.name for f in fields(CaseResult)) if k in record})
            try:
                validate_record('result', payload)
            except ValueError as exc:
                errors.append(f'{identifier}: {exc}')

    def visit(value, owner):
        if isinstance(value, list):
            for item in value:
                visit(item, owner)
        elif isinstance(value, dict):
            for key, child in value.items():
                if key == 'artifact_ref' and child is not None:
                    try:
                        cache.verify(child,value.get('sha256'),value.get('bytes'))
                    except (ValueError, OSError) as exc:
                        errors.append(str(exc))
                elif ((key.endswith('_record_id') or key == 'dependency_manifest_id') and child is not None and key != 'record_id'):
                    if not isinstance(child, str) or child not in index:
                        errors.append(f'悬空记录: {key}={child}')
                elif (key.endswith('_record_ids') or key in {'process_ids', 'compile_record_refs', 'assembly_record_refs'}) and isinstance(child, list):
                    for identifier in child:
                        if isinstance(identifier, str) and identifier not in index:
                            errors.append(f'悬空记录: {identifier}')
                elif key in {'raw_artifact_refs', 'diagnostics_artifacts', 'build_batch_artifacts', 'build_log_artifacts'} and isinstance(child, list):
                    for item in child:
                        if isinstance(item, str):
                            try:cache.verify(item)
                            except (ValueError,OSError) as exc:errors.append(f'悬空产物: {item}: {exc}')
                elif key.endswith('_artifact') and isinstance(child, str):
                    try:cache.verify(child)
                    except (ValueError,OSError) as exc:errors.append(f'悬空产物: {child}: {exc}')
                if 'path' in value and 'sha256' in value and isinstance(value['path'], str):
                    try:cache.verify(value['path'],value['sha256'],value.get('bytes'))
                    except (ValueError,OSError) as exc:errors.append(f'原始产物失配: {value["path"]}: {exc}')
                visit(child, owner)

    for record in records:
        visit(record, record)
        if record.get('record_type') == 'LinkRecord' or record.get('kind') == 'LINK':
            declared = record.get('expected_inputs', [])
            declared = [[r.get('expected_unit_id'), r.get('output_role'), r.get('occurrence')] if isinstance(r, dict) else r for r in declared]
            actual = record.get('ordered_inputs', [])
            actual_keys = [(r.get('expected_unit_id'), r.get('output_role'), r.get('occurrence')) for r in actual]
            if declared != [list(k) for k in actual_keys]:
                errors.append('ExpectedLink 输入未逐项闭合')
            frozen = (frozen_attempts or {}).get(record.get('attempt_id'), {})
            expected_units = frozen.get('expected_links', {}).get(record.get('expected_link_id'))
            if expected_units and all(isinstance(i, dict) for i in expected_units):
                frozen_keys = [(i.get('expected_unit_id'), i.get('output_role'), i.get('occurrence')) for i in expected_units]
                frozen_matches = frozen_keys == actual_keys
            else:
                frozen_matches = expected_units is not None and list(expected_units) == [i.get('expected_unit_id') for i in actual]
            if not frozen_matches:
                errors.append('链接输入未绑定持久化的 ExpectedLink')
            for item in actual:
                if item.get('producer_kind') == 'EXTERNAL':
                    if not item.get('external_provenance') or not item.get('sha256'):
                        errors.append('外部链接输入缺少来源')
                    continue
                producer = index.get(item.get('producer_record_id'))
                if not producer:
                    continue
                if producer.get('attempt_id') != record.get('attempt_id'):
                    errors.append('跨 Attempt 链接')
                if producer.get('cell_id') != record.get('cell_id') or producer.get('input_set_id') != record.get('input_set_id'):
                    errors.append('跨 Cell/输入链接')
                if producer.get('exit_code') != 0 or producer.get('validation_status') != 'VALID':
                    errors.append('链接引用失败/无效生产者')
                producer_type = producer.get('kind', {'CompileRecord': 'COMPILE', 'AssemblyRecord': 'ASSEMBLE'}.get(producer.get('record_type')))
                if producer_type != item.get('producer_kind'):
                    errors.append('链接生产者类型失配')
                outputs = producer.get('output_artifacts', [])
                if not any(o.get('sha256') == item.get('sha256') and o.get('artifact_ref') == item.get('artifact_ref')
                           and o.get('role') == item.get('output_role') for o in outputs):
                    errors.append('链接对象不是生产者确认的产物')
        if record.get('record_type') == 'CaseResult' and record.get('status') == 'PASS':
            if not record.get('terminal_marker_seen'):
                errors.append('未到终结标记的用例声称 PASS')
    from .compiler_internal import validate_compiler_internal
    errors.extend(validate_compiler_internal(records,index,frozen_attempts))
    if owned_cache:cache.fresh_recheck()
    return errors


def _records(root: Path) -> list[dict]:
    paths = list((root / 'records').rglob('*.json')) + list((root / 'processes').glob('*/record.json'))
    result = [strict_loads(resolve_inside(root, p.relative_to(root).as_posix()).read_bytes()) for p in sorted(paths)]
    return result


def _frozen_attempts(root: Path) -> dict:
    path = resolve_inside(root, 'journal/events.jsonl')
    if not path.exists():
        return {}
    from .events import read_events
    attempts = {e['payload']['attempt_id']: e['payload'] for e in read_events(path) if e['kind'] == 'attempt_allocated'}
    for attempt in attempts.values():
        ref = attempt.get('build_spec_ref')
        if ref:
            spec = strict_loads(resolve_inside(root, ref).read_bytes())
            if (spec.get('domain') != 'tir.build-spec' or spec.get('schema_version') != 1
                    or structural_digest('tir.build-spec', spec['value']) != attempt['build_spec_digest']):
                raise IntegrityError('冻结 BuildSpec 摘要无法重算或已变化')
    return attempts


def _journal_closed(root: Path) -> None:
    path = resolve_inside(root, 'journal/events.jsonl')
    if not path.exists():
        return
    from .events import read_events
    events = read_events(path)
    if not events or events[-1]['kind'] != 'run_closed':
        raise IntegrityError('运行未静止，不能封存')
    started, finished, attempts = set(), set(), {}
    for event in events:
        value = event['payload']
        if event['kind'] == 'process_started':
            started.add(value['process_id'])
        elif event['kind'] == 'process_finished':
            finished.add(value['process_id'])
            if not value.get('tree_reaped'):
                raise IntegrityError('进程树未回收')
        elif event['kind'] == 'attempt_allocated':
            attempts[value['attempt_id']] = value['state']
        elif event['kind'] == 'attempt_transition':
            attempts[value['attempt_id']] = value['updates']['state']
    if started != finished or any(s not in {'SUCCEEDED','FAILED','BLOCKED','ABORTED','INVALID'} for s in attempts.values()):
        raise IntegrityError('存在未终结的进程或 Attempt')


def seal(root: Path, *, required_records: list[str] | None = None) -> dict:
    """本目录必须为已静止的单次输出，重复封存拒绝覆盖。"""
    root = Path(root).resolve()
    if (root / 'manifest.json').exists() or (root / 'manifest.sha256').exists():
        raise IntegrityError('不覆盖已封存的运行')
    _journal_closed(root)
    records = _records(root)
    errors = validate_records(records, root, _frozen_attempts(root))
    identifiers = {r.get('record_id', r.get('process_id')) for r in records}
    if required_records and set(required_records) - identifiers:
        errors.append('缺少必需记录')
    if errors:
        raise IntegrityError('; '.join(errors))
    files = []
    for p in sorted(root.rglob('*'), key=lambda p: p.relative_to(root).as_posix().encode('utf-8')):
        if p.is_symlink():
            raise IntegrityError('封存目录不能包含符号链接')
        if p.is_file():
            rel = p.relative_to(root).as_posix()
            resolve_inside(root, rel)
            files.append({'path': rel, 'bytes': p.stat().st_size, 'sha256': raw_sha256(p)})
    ensure_unique_paths(f['path'] for f in files)
    manifest = {'schema_version': 1, 'files': files, 'required_records': required_records or [],
                'records': sorted(identifiers), 'scope': 'SOFTWARE_EVIDENCE_ONLY', 'hardware': 'NOT_RUN'}
    write_new(root / 'manifest.json', manifest)
    with (root / 'manifest.sha256').open('xb') as stream:
        stream.write((raw_sha256(root / 'manifest.json') + '\n').encode('ascii'))
    return verify(root)


def verify(root: Path) -> dict:
    root = Path(root).resolve()
    manifest_path = root / 'manifest.json'
    expected = (root / 'manifest.sha256').read_text(encoding='ascii').strip()
    if raw_sha256(manifest_path) != expected:
        raise IntegrityError('manifest 自身摘要失配')
    manifest = strict_loads(manifest_path.read_bytes())
    files = manifest['files']
    ensure_unique_paths(f['path'] for f in files)
    if [f['path'] for f in files] != sorted((f['path'] for f in files), key=lambda p: p.encode('utf-8')):
        raise IntegrityError('清单文件未按逻辑路径 UTF-8 字节序排序')
    from .verification_cache import VerificationCache
    cache=VerificationCache(root,files,ignored_paths=('manifest.json','manifest.sha256'))
    cache.verify('manifest.json',expected,manifest_path.stat().st_size)
    checksum=root/'manifest.sha256'
    cache.verify('manifest.sha256',raw_sha256(checksum),checksum.stat().st_size)
    _journal_closed(root)
    records = _records(root)
    if sorted(r.get('record_id', r.get('process_id')) for r in records) != manifest['records']:
        raise IntegrityError('记录清单不一致')
    if set(manifest['required_records']) - {r.get('record_id', r.get('process_id')) for r in records}:
        raise IntegrityError('必需记录缺失')
    errors = validate_records(records, root, _frozen_attempts(root),file_cache=cache)
    if errors:
        cache.close()
        raise IntegrityError('; '.join(errors))
    cache.fresh_recheck()
    return {'status': 'PASS', 'files': len(files), 'records': len(records), 'manifest_sha256': expected,
            'meaning': '封存完整性通过，不代表测试全部通过或硬件验收通过'}


def render_report(root: Path) -> str:
    result = verify(root)
    return '\n'.join(['# 软件证据完整性报告', '', f'状态：{result["status"]}',
                      f'文件：{result["files"]}；记录：{result["records"]}',
                      f'清单 SHA256：{result["manifest_sha256"]}', '', result['meaning'], '实板：NOT_RUN', ''])


def _review_declared_inputs(root: Path, manifest: dict) -> dict:
    """按外部清单和 Prepare 内嵌声明识别快照，物理目录名不参与猜测。"""
    result={};tools={}
    def visit(value,source):
        if isinstance(value,list):
            for child in value:visit(child,source)
        elif isinstance(value,dict):
            if (isinstance(value.get('runtime_id'),str) and isinstance(value.get('packages'),list)
                    and isinstance(value.get('identity'),dict) and isinstance(value.get('files'),list)):
                for item in value['files']:
                    if (isinstance(item,dict) and item.get('kind') in {'PACKAGE','DISTRIBUTION_METADATA','PYTHON_EXECUTABLE','PYTHON_RUNTIME'}
                            and isinstance(item.get('artifact_ref'),str) and isinstance(item.get('sha256'),str)):
                        resolve_inside(root,item['artifact_ref'])
                        tools[item['artifact_ref']]={'artifact_ref':item['artifact_ref'],'kind':item['kind'],
                            'sha256':item['sha256'],'declaration':source}
            if (isinstance(value.get('root'),str) and isinstance(value.get('input_set_id'),str)
                    and isinstance(value.get('files'),list)
                    and all(isinstance(item,dict) and {'path','sha256','bytes'}<=item.keys() for item in value['files'])):
                path=Path(value['root']).resolve()
                if path.is_relative_to(root) and path!=root:
                    relative=path.relative_to(root).as_posix()
                    result.setdefault(relative,{'root_relative':relative,'declarations':[]})['declarations'].append(
                        {'source_path':source,'input_set_id':value['input_set_id']})
            for child in value.values():visit(child,source)
    # 控制树也可声明于 trees/ 或运行根；先解析浅层外部声明，避免把输入树内的旧 JSON 当作元数据。
    candidates=sorted(manifest['files'],key=lambda row:(row['path'].count('/'),row['path'].encode('utf-8')))
    def within_snapshot(relative):
        return any(relative.startswith(directory+'/') for directory in result)
    for entry in candidates:
        relative=entry['path'];name=Path(relative).name
        if name.endswith('.snapshot.json') and not within_snapshot(relative):
            visit(strict_loads(resolve_inside(root,relative).read_bytes()),relative)
    for entry in candidates:
        relative=entry['path'];name=Path(relative).name
        if (not within_snapshot(relative) and not name.endswith('.snapshot.json') and
                (name.endswith('prepared.json') or name=='manifest.json')):
            visit(strict_loads(resolve_inside(root,relative).read_bytes()),relative)
    return {'snapshot_roots':[result[key] for key in sorted(result)],
            'runtime_tool_files':[tools[key] for key in sorted(tools)]}


def export_review(root: Path, destination: Path, *, metadata_only: bool = False) -> dict:
    """导出已核验的文本审计子集；明确排除本机工具和固件，不伪装完整封存包。"""
    integrity = verify(root)
    root, destination = Path(root).resolve(), Path(destination).absolute()
    if destination.is_relative_to(root):
        raise IntegrityError('审计子集不能写入已封存目录')
    destination.mkdir(parents=True, exist_ok=False)
    original = strict_loads((root / 'manifest.json').read_bytes())
    declarations=_review_declared_inputs(root,original) if metadata_only else {'snapshot_roots':[],'runtime_tool_files':[]}
    snapshots=declarations['snapshot_roots'];tool_files={row['artifact_ref']:row for row in declarations['runtime_tool_files']}
    included, excluded = [], []
    for entry in original['files']:
        path = entry['path']; source = resolve_inside(root, path)
        if metadata_only and any(path.startswith(item['root_relative']+'/') for item in snapshots):
            excluded.append(dict(entry,reason='DECLARED_SNAPSHOT_RAW_BYTES_NOT_COMMITTED'));continue
        if metadata_only and path in tool_files:
            excluded.append(dict(entry,reason='DECLARED_RUNTIME_TOOL_BYTES_NOT_COMMITTED'));continue
        raw_stream = path.startswith('processes/') and source.name in ('stdout.bin', 'stderr.bin')
        textual = source.suffix.lower() in {'.json', '.jsonl', '.log', '.txt', '.md', '.py', '.c', '.s', '.sct', '.uvprojx', '.rsp', '.via'}
        # 大型产品快照按冻结 Git 与全量摘要重建，审计包保留实际记录和原始双流。
        # 此模式仍明确是审计子集，不能替代本地完整封存包。
        metadata = (path.startswith(('records/', 'results/', 'processes/')) or
                    source.name in {'events.jsonl', 'journal.jsonl', 'plan.json', 'admission.json'} or
                    source.suffix.lower() in {'.log','.rsp','.via'} or
                    (source.suffix.lower() == '.json' and 'snapshot/' not in path and
                     '/product/' not in path and '/fixture/' not in path))
        if (textual or raw_stream) and (not metadata_only or metadata):
            target = destination / path; target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
            if raw_sha256(target) != entry['sha256']:
                raise IntegrityError('子集复制字节失配')
            included.append(entry)
        else:
            excluded.append(dict(entry, reason='LOCAL_SNAPSHOT_OR_BINARY_NOT_COMMITTED' if metadata_only else
                                 'LOCAL_BINARY_OR_CONTENT_BLOB_NOT_COMMITTED'))
    selection = {'schema_version': 1, 'scope': 'TEXT_REVIEW_SUBSET_NOT_STANDALONE_SEAL',
                 'full_run_manifest_sha256': integrity['manifest_sha256'], 'metadata_only': metadata_only,
                 'excluded_declared_snapshot_roots':snapshots,
                 'excluded_declared_runtime_tool_files':declarations['runtime_tool_files'],
                 'selection_rules':['EXCLUDE_DECLARED_INPUT_SNAPSHOT_BYTES','EXCLUDE_DECLARED_RUNTIME_TOOL_BYTES',
                                    'KEEP_PROCESS_STDOUT_STDERR_RAW_BYTES','KEEP_ACTUAL_LOG_AND_RESPONSE_FILES',
                                    'KEEP_EXTERNAL_MANIFESTS_AND_EXECUTION_METADATA'],
                 'included': included, 'excluded': excluded,
                 'full_run_local_path': str(root), 'hardware': 'NOT_RUN'}
    write_new(destination / 'review_selection.json', selection)
    return {'scope': selection['scope'], 'files': len(included), 'excluded': len(excluded),
            'selection_sha256': raw_sha256(destination / 'review_selection.json')}
