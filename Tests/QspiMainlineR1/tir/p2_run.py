"""P2 核心 QSPI 迁移执行编排；软件模拟，不接触实板。"""
from pathlib import Path

from .adapters import qspi_mock
from .audit import audit
from .evidence import seal, write_new
from .hashes import structural_digest
from .runner import Runner
from .snapshot import materialize, verify_snapshot
from .runtime_inputs import prepare_runtime, verify_runtime


def run_core(repo: Path, output: Path, profiles: list[str], optimizations: list[str], dependencies: list[Path], *, kind='core'):
    if kind == 'hal':
        from .adapters import qspi_hal as adapter
    elif kind == 'diagnostics':
        from .adapters import qspi_diagnostics as adapter
    elif kind == 'core':
        adapter = qspi_mock
    else:
        raise ValueError('未知 P2 适配器')
    admission = audit(repo)
    if admission['status'] != 'PASS':
        raise ValueError('冻结输入/历史证据核对失败，停止 P2')
    plan = {'scope': 'P2_QSPI_SOFTWARE_' + kind.upper(), 'profiles': profiles, 'optimizations': optimizations,
            'product_revision': qspi_mock.PRODUCTION_REVISION, 'fixture_revision': qspi_mock.FIXTURE_REVISION,
            'hardware': 'NOT_RUN'}
    runner = Runner.create(output, plan_digest=structural_digest('tir.p2-core-plan', plan))
    rows = []
    try:
        write_new(runner.root / 'inputs/plan.json', plan)
        write_new(runner.root / 'inputs/admission.json', admission)
        runtime = prepare_runtime(runner.root, dependencies)
        product = materialize(repo,qspi_mock.PRODUCTION_REVISION,runner.root/'inputs/shared_product',
                              paths=qspi_mock.PRODUCT_PATHS)
        for profile in profiles:
            for optimization in optimizations:
                workspace = runner.root / 'inputs' / (profile + '-' + optimization)
                try:
                    prepared = adapter.prepare(repo, workspace, profile, optimization,product_snapshot=product,runtime=runtime)
                    result = adapter.run_prepared(runner, prepared, dependencies=dependencies)
                    rows.append(result)
                except Exception as exc:
                    rows.append({'profile': profile, 'optimization': optimization, 'status': 'BLOCKED',
                                 'reason': f'{type(exc).__name__}: {exc}', 'hardware': 'NOT_RUN'})
                write_new(runner.root / 'results' / (profile + '-' + optimization + '.json'), rows[-1])
                if rows[-1]['status'] == 'BLOCKED':
                    break  # 同一基础设施错误不盲目重跑其他优化，保留现场。
        final = {'status': 'PASS' if len(rows) == len(profiles) * len(optimizations)
                 and all(r['status'] == 'PASS' for r in rows) else 'BLOCKED' if any(r['status'] == 'BLOCKED' for r in rows) else 'NEEDS_FIX',
                 'scope': 'P2_' + kind.upper() + '_ONLY_NOT_FULL_P2', 'rows': rows, 'hardware': 'NOT_RUN'}
        write_new(runner.root / ('results/p2-' + kind + '.json'), final)
        verify_snapshot(product)
        verify_runtime(runtime)
    finally:
        runner.close()
    try:
        seal(runner.root)
    except Exception as exc:
        final['status'] = 'BLOCKED'
        write_new(runner.root / 'results/seal-blocked.json', {'status': 'BLOCKED', 'reason': f'{type(exc).__name__}: {exc}'})
    return runner.root, final
