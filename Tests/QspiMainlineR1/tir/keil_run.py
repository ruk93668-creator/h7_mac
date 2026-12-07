"""正式工程的隔离构建编排；仅生成软件证据，不下载固件。"""
from pathlib import Path

from .adapters.keil_build import KeilRebuildAdapter
from .evidence import seal, write_new, freeze_build_spec
from .hashes import raw_sha256, structural_digest
from .model import validate_record
from .runner import Runner
from .planner import bind_build_plan
from .snapshot import materialize


def run_keil(repo: Path, revision: str, target: str, mode: str, output: Path) -> tuple[Path, dict]:
    if mode == 'COEX':
        raise ValueError('COEX 必须登记并核验独立测试入口，不能将普通 JPEG 构建重命名为共存验收')
    request = {'revision': revision, 'target': target, 'mode': mode, 'action': 'REBUILD', 'download': False}
    runner = Runner.create(output, plan_digest=structural_digest('tir.keil-request', request))
    final = {'status': 'BLOCKED', 'hardware': 'NOT_RUN', 'download_authorized': False}
    try:
        snapshot = materialize(repo, revision, runner.root / 'inputs/product', readonly=False,
                               paths=['CM7', 'CM4', 'Common', 'Board', 'Drivers', 'MDK-ARM', 'Middlewares', 'ThirdParty'])
        plan = KeilRebuildAdapter.prepare(snapshot.root, target, mode)
        input_set = structural_digest('tir.keil-inputs', {'snapshot': snapshot.input_set_id,
                                    'project_sha256': plan['project_sha256'], 'target': target, 'mode': mode})
        cell = 'keil/' + target + '/' + mode
        # prepare 提供工程选择事实；执行前补齐 Cell/输入归属并验证完整模型。
        # Scatter 来源由实际 Target 冻结配置确定，链接器不得另选未声明的脚本。
        import xml.etree.ElementTree as ET
        document = ET.parse(plan['project'])
        selected = next(t for t in document.findall('./Targets/Target') if t.findtext('TargetName') == target)
        scatter_value = selected.findtext('.//LDads/ScatterFile')
        scatter = (Path(plan['project']).parent / scatter_value.replace('\\', '/')).resolve()
        full_units, full_links = bind_build_plan(plan['expected_units'], {plan['expected_link_id']: plan['expected_input_units']},
              cell_id=cell, input_set_id=input_set, target=target, mode=mode,
              entry='linker_default', scatter_digest=raw_sha256(scatter), build_spec_ref='inputs/build_spec.json')
        plan['expected_units'] = full_units
        plan['expected_links'] = full_links
        digest = freeze_build_spec(runner.root, 'inputs/build_spec.json', plan)
        attempt = runner.attempts.allocate(cell, input_set, digest,
                    [u['unit_id'] for u in plan['expected_units']], [plan['expected_link_id']],
                    expected_units=plan['expected_units'], expected_links={r['expected_link_id']: r['ordered_unit_inputs'] for r in full_links},
                    expected_link_specs=full_links,
                    build_spec_ref='inputs/build_spec.json')
        adapter = KeilRebuildAdapter(runner.processes, runner.root,
                    {'cell_id': cell, 'input_set_id': input_set, 'attempt_id': attempt['attempt_id']})
        record = adapter.rebuild(plan)
        validate_record('keil_build_record', record)
        changed = []
        for binding in snapshot.files:
            if binding['path'] == 'MDK-ARM/h7_mac.uvprojx':
                continue  # 已登记的模式和观测配置覆盖层由 Adapter 单独核验。
            p = snapshot.root / binding['path']
            if not p.is_file() or raw_sha256(p) != binding['sha256']:
                changed.append(binding['path'])
        valid = record['validation_status'] == 'VALID' and record['status'] == 'SUCCEEDED' and not changed
        if valid:
            closure = runner.attempts.finish(attempt['attempt_id'])
            valid = closure['state'] == 'SUCCEEDED'
        else:
            runner.attempts.transition(attempt['attempt_id'], 'INVALID', 'Keil input/build evidence incomplete')
        final = {'status': 'PASS' if valid else 'BLOCKED', 'hardware': 'NOT_RUN', 'download_authorized': False,
                 'revision': revision, 'target': target, 'mode': mode, 'keil_record_id': record['record_id'],
                 'build_status': record['status'], 'changed_frozen_inputs': changed, 'issues': record.get('issues', [])}
        write_new(runner.root / 'results/keil.json', final)
    except Exception as exc:
        final = {'status': 'BLOCKED', 'stage': 'KEIL', 'reason': f'{type(exc).__name__}: {exc}', 'hardware': 'NOT_RUN'}
        write_new(runner.root / 'results/keil_blocked.json', final)
        raise
    finally:
        runner.close()
    seal(runner.root)
    return runner.root, final
