"""统一运行、验证和报告入口。禁止隐式下载、重试或删除旧证据。"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import subprocess

from .evidence import render_report, seal, verify, write_new
from .hashes import raw_sha256, structural_digest
from .runner import Runner


def source_binding(root: Path) -> list[dict]:
    return [{'path': p.relative_to(root).as_posix(), 'sha256': raw_sha256(p), 'bytes': p.stat().st_size}
            for p in sorted(root.rglob('*')) if p.is_file() and '__pycache__' not in p.parts
            and p.relative_to(root).parts[0] != 'evidence'
            and p.suffix in {'.py', '.json', '.c', '.s', '.sct'}]


def selftest(args) -> int:
    from .runtime_inputs import prepare_runtime,verify_runtime,worker_environment
    source = Path(__file__).resolve().parents[1]
    before = source_binding(source)
    plan_digest = structural_digest('tir.infrastructure.selftest', before)
    runner = Runner.create(args.output, plan_digest=plan_digest)
    try:
        runtime=prepare_runtime(runner.root,args.dependencies)
        repo=args.repo.resolve(strict=True)
        revision=subprocess.check_output(['git','-c','safe.directory='+str(repo),'rev-parse','HEAD'],cwd=repo).decode().strip()
        project=repo/'MDK-ARM/h7_mac.uvprojx'
        write_new(runner.root/'inputs/selftest_repository.json',{'root':str(repo),'revision':revision,
            'project_sha256':raw_sha256(project),'runtime_id':runtime['runtime_id']})
        for entry in before:
            target = runner.root / 'inputs/selftest_source' / entry['path']
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open('xb') as stream:
                stream.write((source / entry['path']).read_bytes())
        write_new(runner.root / 'inputs/selftest_sources.json', {'files': before, 'python': sys.executable,
                                                               'python_sha256': raw_sha256(Path(sys.executable))})
        input_digest=structural_digest('tir.infrastructure-selftest-input',{'sources':before,'runtime_id':runtime['runtime_id'],
            'repository_revision':revision,'project_sha256':raw_sha256(project)})
        attempt = runner.attempts.allocate('infrastructure/selftest', input_digest, plan_digest)
        report = runner.root / 'results/selftest.json'
        paths = [str(source), runtime['pythonpath']]
        process = runner.processes.spawn([sys.executable, '-m', 'tir.test_worker', '--output', str(report),
                                          '--start', str(source / 'tests')], source,
                                         attempt_id=attempt['attempt_id'], role='INFRASTRUCTURE_TEST',
                                         timeout_ms=args.timeout_ms,
                                         environment={**worker_environment(runtime),'PYTHONPATH': os.pathsep.join(paths),
                                            'PYTHONIOENCODING':'utf-8','TIR_TEST_REPO':str(repo),
                                            'GIT_CONFIG_COUNT':'1','GIT_CONFIG_KEY_0':'safe.directory','GIT_CONFIG_VALUE_0':str(repo)})
        verify_runtime(runtime)
        unchanged = source_binding(source) == before
        success = process['status'] == 'SUCCEEDED' and unchanged and report.is_file()
        if report.is_file():
            success &= json.loads(report.read_bytes())['status'] == 'PASS'
        if success:
            success = runner.attempts.finish(attempt['attempt_id'])['state'] == 'SUCCEEDED'
        else:
            runner.attempts.transition(attempt['attempt_id'], 'FAILED',
                                      reason='infrastructure self-test; source immutable=' + str(unchanged))
        write_new(runner.root / 'results/status.json', {'status': 'PASS' if success else 'NEEDS_FIX',
                                                      'source_unchanged': unchanged, 'hardware': 'NOT_RUN'})
    finally:
        runner.close()
    result = seal(runner.root)
    print(json.dumps({'run': str(runner.root), 'selftest': 'PASS' if success else 'NEEDS_FIX', 'integrity': result}, ensure_ascii=False))
    return int(not success)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    test = sub.add_parser('selftest')
    test.add_argument('--output', type=Path, required=True)
    test.add_argument('--repo', type=Path, default=Path(__file__).resolve().parents[3])
    test.add_argument('--dependencies', type=Path, action='append', default=[])
    test.add_argument('--timeout-ms', type=int, default=300000)
    vertical = sub.add_parser('vertical')
    vertical.add_argument('--output', type=Path, required=True)
    keil = sub.add_parser('keil')
    keil.add_argument('--repo', type=Path, default=Path(__file__).resolve().parents[3])
    keil.add_argument('--revision', required=True)
    keil.add_argument('--target', choices=['h7_mac_CM7', 'h7_mac_CM4'], required=True)
    keil.add_argument('--mode', choices=['JPEG', 'RAW', 'CM4', 'COEX'], required=True)
    keil.add_argument('--output', type=Path, required=True)
    p2 = sub.add_parser('p2-core')
    p2.add_argument('--repo', type=Path, default=Path(__file__).resolve().parents[3])
    p2.add_argument('--output', type=Path, required=True)
    p2.add_argument('--profile', choices=['q11', 'q12', 'q13', 'q14', 'r2'], action='append')
    p2.add_argument('--optimization', choices=['O0', 'O2'], action='append')
    p2.add_argument('--dependencies', type=Path, action='append', default=[])
    hal = sub.add_parser('p2-hal')
    hal.add_argument('--repo', type=Path, default=Path(__file__).resolve().parents[3])
    hal.add_argument('--output', type=Path, required=True)
    hal.add_argument('--profile', choices=['q11', 'q13', 'q14', 'h2'], action='append')
    hal.add_argument('--optimization', choices=['O0', 'O2'], action='append')
    hal.add_argument('--dependencies', type=Path, action='append', default=[])
    diag = sub.add_parser('p2-diagnostics')
    diag.add_argument('--repo', type=Path, default=Path(__file__).resolve().parents[3])
    diag.add_argument('--output', type=Path, required=True)
    diag.add_argument('--profile', choices=['sfdp', 'quad30', 'quad120', 'h1backup', 'h1backup120', 'h1write', 'h2mock'], action='append')
    diag.add_argument('--optimization', choices=['O0', 'O2'], action='append')
    diag.add_argument('--dependencies', type=Path, action='append', default=[])
    pc = sub.add_parser('p2-pc')
    pc.add_argument('--repo', type=Path, default=Path(__file__).resolve().parents[3])
    pc.add_argument('--output', type=Path, required=True)
    pc.add_argument('--kind', choices=['h1', 'h2'], required=True)
    pc.add_argument('--dependencies', type=Path, action='append', default=[])
    pc.add_argument('--h2-evidence-root', type=Path)
    pc.add_argument('--mock-optimization', choices=['O0', 'O2'], default='O0')
    supplement=sub.add_parser('p2-h1-supplement')
    supplement.add_argument('--repo',type=Path,default=Path(__file__).resolve().parents[3])
    for name in ('output','build-root','backup120-build'):
        supplement.add_argument('--'+name,type=Path,required=True)
    supplement.add_argument('--dependencies',type=Path,action='append',default=[])
    product = sub.add_parser('p3-product')
    product.add_argument('--repo', type=Path, default=Path(__file__).resolve().parents[3])
    product.add_argument('--output', type=Path, required=True)
    product.add_argument('--profile', action='append', help='Profile 名称由冻结 V3 adapter 注册表校验')
    product.add_argument('--optimization', choices=['O0','O2'], action='append')
    product.add_argument('--dependencies', type=Path, action='append', default=[])
    product.add_argument('--product-revision', default='3f02925785c0dfda3fadbd155b01abcf46fd0e32')
    product.add_argument('--variant', choices=['candidate','main'], default='candidate')
    for name in ('p3-history', 'p3-usb'):
        migration = sub.add_parser(name)
        migration.add_argument('--repo', type=Path, default=Path(__file__).resolve().parents[3])
        migration.add_argument('--output', type=Path, required=True)
        migration.add_argument('--optimization', choices=['O0','O2'], action='append')
        migration.add_argument('--dependencies', type=Path, action='append', default=[])
        migration.add_argument('--variant', choices=['main','candidate'], action='append')
        if name == 'p3-history':
            migration.add_argument('--component', choices=['fifo','sdram','dcmi'], action='append')
        else:
            migration.add_argument('--profile', choices=['historical','current-layout'], action='append')
            migration.add_argument('--component', choices=['descriptor','core'], action='append')
    reference = sub.add_parser('p4-reference')
    reference.add_argument('--repo', type=Path, default=Path(__file__).resolve().parents[3])
    reference.add_argument('--reference-root', type=Path, required=True)
    reference.add_argument('--output', type=Path, required=True)
    reference.add_argument('--group', choices=['bsp','v3','coex'], required=True)
    reference.add_argument('--optimization', choices=['O0','O2','BOTH'], required=True)
    reference.add_argument('--dependencies', type=Path, action='append', default=[])
    for name in ('p4-history-reference','p4-usb-reference'):
        legacy=sub.add_parser(name)
        legacy.add_argument('--repo',type=Path,default=Path(__file__).resolve().parents[3])
        legacy.add_argument('--output',type=Path,required=True)
        legacy.add_argument('--dependencies',type=Path,action='append',default=[])
        if name=='p4-usb-reference':
            legacy.add_argument('--variant',choices=['main','candidate'],action='append')
            legacy.add_argument('--optimization',choices=['O0','O2'],action='append')
            legacy.add_argument('--profile',choices=['historical','current-layout'],action='append')
    bridge=sub.add_parser('p4-p2-bridge')
    for name in ('legacy-o0','legacy-o2','core','hal','diagnostics','output'):
        bridge.add_argument('--'+name,type=Path,required=True)
    completion=sub.add_parser('p2-complete')
    for name in ('inventory','registry','output'):
        completion.add_argument('--'+name,type=Path,required=True)
    v3_bridge=sub.add_parser('p4-v3-bridge')
    for name in ('legacy','candidate','output'):
        v3_bridge.add_argument('--'+name,type=Path,required=True)
    history_closure=sub.add_parser('p4-history-closure')
    history_closure.add_argument('--repo',type=Path,default=Path(__file__).resolve().parents[3])
    for name in ('history','usb','output'):
        history_closure.add_argument('--'+name,type=Path,required=True)
    for name in ('legacy-history','legacy-usb'):
        history_closure.add_argument('--'+name,type=Path)
    product_compare=sub.add_parser('p3-product-compare')
    for name in ('main','candidate','output'):
        product_compare.add_argument('--'+name,type=Path,required=True)
    firmware=sub.add_parser('p3-coex-firmware')
    for name in ('coex-root','cm4-root','output'):
        firmware.add_argument('--'+name,type=Path,required=True)
    coex_bridge=sub.add_parser('p4-coex-pc-bridge')
    for name in ('old-coex','new-coex','old-pc-o0','old-pc-o2','new-h1','new-h2','output'):
        coex_bridge.add_argument('--'+name,type=Path,required=True)
    aliases=sub.add_parser('p3-alias-closure')
    for name in ('main','candidate','output'):
        aliases.add_argument('--'+name,type=Path,required=True)
    package=sub.add_parser('package-review')
    package.add_argument('source',type=Path)
    package.add_argument('--output',type=Path,required=True)
    package.add_argument('--source-selection-sha256',required=True)
    package.add_argument('--chunk-bytes',type=int,default=33554432)
    for name in ('verify-review-package','restore-review'):
        packaged=sub.add_parser(name)
        packaged.add_argument('package',type=Path)
        packaged.add_argument('--expected-manifest-sha256',required=True)
        if name=='restore-review':
            packaged.add_argument('--output',type=Path,required=True)
    builds = sub.add_parser('p3-builds')
    builds.add_argument('action', choices=['matrix','formal-build','coex-build','coex-mock','compare-sealed'])
    builds.add_argument('--repo', type=Path, default=Path(__file__).resolve().parents[3])
    builds.add_argument('--output', type=Path, required=True)
    builds.add_argument('--dependencies', type=Path, action='append', default=[])
    builds.add_argument('--optimization', choices=['O0','O2'], action='append')
    builds.add_argument('--revision')
    builds.add_argument('--target', choices=['h7_mac_CM7','h7_mac_CM4'])
    builds.add_argument('--mode', choices=['JPEG','RAW','CM4'])
    builds.add_argument('--matrix-root', type=Path)
    builds.add_argument('--prior-matrix-root', type=Path)
    audit_parser = sub.add_parser('audit')
    audit_parser.add_argument('--repo', type=Path, default=Path(__file__).resolve().parents[3])
    audit_parser.add_argument('--output', type=Path, required=True)
    record_audit = sub.add_parser('audit-records')
    record_audit.add_argument('run', type=Path)
    record_audit.add_argument('--output', type=Path, required=True)
    config_audit=sub.add_parser('audit-config')
    config_audit.add_argument('run',type=Path)
    config_audit.add_argument('--kind',choices=['native','keil'],required=True)
    config_audit.add_argument('--output',type=Path,required=True)
    export = sub.add_parser('export-review')
    export.add_argument('run', type=Path)
    export.add_argument('--output', type=Path, required=True)
    export.add_argument('--metadata-only', action='store_true')
    for command in ('verify', 'report'):
        p = sub.add_parser(command); p.add_argument('run', type=Path)
    args = parser.parse_args(argv)
    if args.command == 'selftest':
        return selftest(args)
    if args.command == 'vertical':
        from .vertical import run_vertical
        root, result = run_vertical(args.output, Path(__file__).resolve().parents[1] / 'fixtures/vertical')
        print(json.dumps({'run': str(root), **result}, ensure_ascii=False))
        return int(result['status'] != 'PASS')
    if args.command == 'audit':
        from .audit import audit
        result = audit(args.repo)
        write_new(args.output, result)
        print(json.dumps(result, ensure_ascii=False))
        return int(result['status'] != 'PASS')
    if args.command == 'audit-records':
        from .schema_audit import audit_records
        result = audit_records(args.run, args.output)
        print(json.dumps(result, ensure_ascii=False))
        return int(result['status'] != 'PASS')
    if args.command=='audit-config':
        from .native_config_audit import audit_native_configuration,audit_keil_configuration
        verify(args.run)
        result=(audit_native_configuration if args.kind=='native' else audit_keil_configuration)(args.run,args.output)
        print(json.dumps({'status':result['status'],'scope':result['scope'],'units':len(result.get('units',[])),
                          'output':str(args.output)},ensure_ascii=False))
        return int(result['status'] not in {'PASS','NOT_VERIFIED'})
    if args.command == 'keil':
        from .keil_run import run_keil
        root, result = run_keil(args.repo, args.revision, args.target, args.mode, args.output)
        print(json.dumps({'run': str(root), **result}, ensure_ascii=False))
        return int(result['status'] != 'PASS')
    if args.command == 'export-review':
        from .evidence import export_review
        print(json.dumps(export_review(args.run, args.output, metadata_only=args.metadata_only), ensure_ascii=False)); return 0
    if args.command == 'p2-pc':
        from .adapters.qspi_diagnostics import run_pc
        root, result = run_pc(args.repo, args.output, args.kind, args.dependencies,
                              h2_evidence_root=args.h2_evidence_root, mock_optimization=args.mock_optimization)
        print(json.dumps({'run': str(root), **{k:v for k,v in result.items() if k != 'results'}}, ensure_ascii=False))
        return int(result['status'] != 'PASS')
    if args.command=='p2-h1-supplement':
        from .h1_supplement import run_supplement
        root,result=run_supplement(args.repo,args.output,args.build_root,args.backup120_build,args.dependencies)
        print(json.dumps({'run':str(root),'status':result['status'],'hardware':'NOT_RUN'},ensure_ascii=False))
        return int(result['status']!='PASS')
    if args.command == 'p3-product':
        from .p3_product_run import run_product
        from .adapters.v3_product import PROFILES
        root, result = run_product(args.repo, args.output,
            args.profile or list(PROFILES),
            args.optimization or ['O0','O2'], args.dependencies,
            product_revision=args.product_revision, variant=args.variant)
        rows = [{k:(len(v) if k == 'cases' and isinstance(v,list) else v)
                 for k,v in row.items() if k not in {'results','comparison_binding'}} for row in result['rows']]
        print(json.dumps({'run':str(root), **{k:v for k,v in result.items() if k != 'rows'}, 'rows':rows}, ensure_ascii=False))
        return int(result['status'] != 'PASS')
    if args.command in {'p3-history', 'p3-usb'}:
        from .p3_run import run_history, run_usb
        options = dict(variants=args.variant or ['main','candidate'])
        if args.command == 'p3-history':
            root, result = run_history(args.repo, args.output, args.component or ['fifo','sdram','dcmi'],
                args.optimization or ['O0','O2'], args.dependencies, **options)
        else:
            root, result = run_usb(args.repo, args.output, args.profile or ['historical','current-layout'],
                args.optimization or ['O0','O2'], args.dependencies,
                components=args.component or ['descriptor','core'], **options)
        print(json.dumps({'run':str(root), 'status':result['status'], 'scope':result.get('scope'),
                          'summary_artifact':str(root/'results'), 'hardware':'NOT_RUN'}, ensure_ascii=False))
        return int(result['status'] != 'PASS')
    if args.command == 'p4-reference':
        from .p4_reference import run_reference
        root, result = run_reference(args.repo,args.reference_root,args.output,args.group,
                                     args.optimization,args.dependencies)
        print(json.dumps({'run':str(root), **{k:v for k,v in result.items() if k != 'actual_compile_commands'}}, ensure_ascii=False))
        return int(result['status'] == 'BLOCKED')
    if args.command=='p4-p2-bridge':
        from .p4_bridge import compare_p2
        result=compare_p2(args.legacy_o0,args.legacy_o2,args.core,args.hal,args.diagnostics,args.output)
        print(json.dumps({k:result[k] for k in ('status','scope','selected_semantics_status','observed_rows','all_observed_equal')},ensure_ascii=False))
        return int(result['status']=='NEEDS_FIX')
    if args.command=='p2-complete':
        from .p2_completion import complete
        result=complete(args.inventory,args.registry,args.output)
        print(json.dumps({k:result[k] for k in ('status','mapping_count','statuses','recorded_assertion_counter_sum')},ensure_ascii=False))
        return 0
    if args.command=='p4-v3-bridge':
        from .p4_v3_bridge import compare_v3
        result=compare_v3(args.legacy,args.candidate,args.output)
        print(json.dumps({k:result[k] for k in ('status','rows','mapping_statuses','complete_equivalence')},ensure_ascii=False))
        return int(result['status']=='BLOCKED')
    if args.command=='p4-history-closure':
        from .p4_history_closure import build_closure
        result=build_closure(args.repo,args.history,args.usb,args.output,
            legacy_history=args.legacy_history,legacy_usb=args.legacy_usb)
        print(json.dumps(result,ensure_ascii=False))
        return int(result.get('status')=='BLOCKED')
    if args.command=='p3-product-compare':
        from .p3_product_compare import compare_product
        result=compare_product(args.main,args.candidate,args.output)
        print(json.dumps({k:v for k,v in result.items() if k not in {'cells','comparisons'}},ensure_ascii=False))
        return int(result.get('status')=='BLOCKED')
    if args.command=='p3-coex-firmware':
        from .coex_firmware import prepare
        root,result=prepare(args.coex_root,args.cm4_root,args.output)
        print(json.dumps({'run':str(root),'status':result['status'],'hardware':'NOT_RUN'},ensure_ascii=False))
        return 0
    if args.command=='p4-coex-pc-bridge':
        from .coex_pc_bridge import bridge
        root,result=bridge(args.old_coex,args.new_coex,[args.old_pc_o0,args.old_pc_o2],args.new_h1,args.new_h2,args.output)
        print(json.dumps({'run':str(root),'status':result['status'],'executed_pairs_matching':result['executed_pairs_matching'],
            'not_run_pairs_preserved':result['not_run_pairs_preserved']},ensure_ascii=False))
        return int(result['status']=='MISMATCH')
    if args.command=='p3-alias-closure':
        from .p3_alias_closure import derive_and_compare
        root,result,integrity=derive_and_compare(args.main,args.candidate,args.output)
        print(json.dumps({'run':str(root),'status':result['status'],'original_manifest_format_status':result['original_manifest_format_status'],
            'original_comparison_status':result['original_comparison_status'],'integrity':integrity},ensure_ascii=False))
        return int(result['status']=='BLOCKED')
    if args.command in {'package-review','verify-review-package','restore-review'}:
        from .review_package import package_review,verify_package,restore_review
        if args.command=='package-review':
            result=package_review(args.source,args.output,source_selection_sha256=args.source_selection_sha256,chunk_bytes=args.chunk_bytes)
        elif args.command=='verify-review-package':
            result=verify_package(args.package,expected_manifest_sha256=args.expected_manifest_sha256)
        else:
            result=restore_review(args.package,args.output,expected_manifest_sha256=args.expected_manifest_sha256)
        print(json.dumps(result,ensure_ascii=False))
        return int(result['status']!='PASS')
    if args.command in {'p4-history-reference','p4-usb-reference'}:
        from .p4_history_reference import run_history_reference,run_usb_reference
        if args.command=='p4-history-reference':
            root,result=run_history_reference(args.repo,args.output,args.dependencies)
        else:
            root,result=run_usb_reference(args.repo,args.output,args.dependencies,
                variants=args.variant or ['main','candidate'],optimizations=args.optimization or ['O0','O2'],
                profiles=args.profile or ['historical','current-layout'])
        print(json.dumps({'run':str(root),'status':result['status'],'hardware':'NOT_RUN'},ensure_ascii=False))
        return int(result['status']=='BLOCKED')
    if args.command == 'p3-builds':
        from .p3_builds import run_matrix, run_coex_build, run_coex_mock, run_formal_build, compare_sealed
        if args.action == 'matrix':
            root, result = run_matrix(args.repo,args.output,dependencies=args.dependencies,prior_matrix_root=args.prior_matrix_root)
        elif args.action == 'compare-sealed':
            if not args.matrix_root:
                raise ValueError('compare-sealed requires matrix-root')
            root, result = compare_sealed(args.matrix_root,args.output,dependencies=args.dependencies)
        elif args.action == 'coex-build':
            root, result = run_coex_build(args.repo,args.output)
        elif args.action == 'coex-mock':
            root, result = run_coex_mock(args.repo,args.output,args.optimization or ['O0','O2'],args.dependencies)
        else:
            if not all((args.revision,args.target,args.mode)):
                raise ValueError('formal-build requires revision, target and mode')
            root, result = run_formal_build(args.repo,args.revision,args.target,args.mode,args.output)
        print(json.dumps({'run':str(root),'status':result['status'],'hardware':'NOT_RUN'},ensure_ascii=False))
        return int(result['status'] != 'PASS')
    if args.command in {'p2-core', 'p2-hal', 'p2-diagnostics'}:
        from .p2_run import run_core
        kind = args.command.removeprefix('p2-')
        defaults = {'core': ['q11','q12','q13','q14','r2'], 'hal': ['q11','q13','q14','h2'],
                    'diagnostics': ['sfdp','quad30','quad120','h1backup','h1backup120','h1write','h2mock']}
        root, result = run_core(args.repo, args.output, args.profile or defaults[kind],
                                args.optimization or ['O0','O2'], args.dependencies, kind=kind)
        summary = {k: v for k, v in result.items() if k != 'rows'}
        summary['rows'] = [{k: (len(v) if k == 'cases' and isinstance(v,list) else v)
                            for k, v in row.items() if k not in {'results','comparison_binding','runtime_binding','synthetic_exports'}} for row in result.get('rows', [])]
        print(json.dumps({'run': str(root), **summary}, ensure_ascii=False))
        return int(result['status'] != 'PASS')
    if args.command == 'verify':
        print(json.dumps(verify(args.run), ensure_ascii=False, indent=2)); return 0
    if args.command == 'report':
        print(render_report(args.run)); return 0
    raise ValueError(args.command)
