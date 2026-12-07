"""原 H1 条件用例的独立离线补测；仅解析已存在的 AXF，不执行固件。"""
from __future__ import annotations

import argparse
import copy
from collections import Counter
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import unittest

from .adapters import qspi_diagnostics as pc
from .adapters import qspi_mock as engine
from .audit import audit
from .evidence import RecordStore,freeze_build_spec,seal,write_new
from .hashes import IntegrityError,raw_sha256,structural_digest,validate_relative_path
from .model import CaseResult,validate_record
from .runner import Runner
from .runtime_inputs import prepare_runtime,verify_runtime,worker_environment,worker_attest


PROFILES={
    'backup':('077bb855a9c80e1e2d9598fc14b3ce5f825fcaf6194677301530c7918e251b0c','6013e26abb17aff2dbf6154dd11c449e5e038da7662acab6ed777e92a919fe27'),
    'write':('ef52713a8dbb03b6940bb6b4c791b82d5767094993220e4ea17ead2158078486','0488b62c0aa7bed5615df65bfeb09cb964ecc26d274920c3b67336d84ca3b90a'),
    'backup120':('c204670d30441570ca5e3d9cb180ec531e28c8a43688d483c4628578799cd357','b76ce3c694d587bfcd974e4a5657e4fc6b4528075959b0ae98e20c0f567c365d'),
}


def _copy(source,target,expected,ledger,role):
    source=Path(source).resolve();target=Path(target)
    raw=source.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=expected:raise IntegrityError('historical input SHA differs: '+str(source))
    target.parent.mkdir(parents=True,exist_ok=True)
    with target.open('xb') as stream:stream.write(raw)
    if raw_sha256(source)!=expected or raw_sha256(target)!=expected:raise IntegrityError('historical source changed during copy')
    ledger.append(dict(original_path=str(source),copied_path=str(target.resolve()),sha256=expected,bytes=len(raw),role=role))


def _archives(runner,build_root,backup120_build):
    sources={'backup':Path(build_root)/'backup/build.json','write':Path(build_root)/'write/build.json','backup120':Path(backup120_build)}
    ledger=[];folders={}
    for profile,source in sources.items():
        source=source.resolve();manifest_sha,axf_sha=PROFILES[profile]
        folder=runner.root/'inputs/historical_axf'/profile;folders[profile]=folder
        _copy(source,folder/'build.json',manifest_sha,ledger,'HISTORICAL_BUILD_MANIFEST')
        manifest=json.loads((folder/'build.json').read_bytes())
        if manifest['profile']!=profile or manifest['axf_sha256']!=axf_sha:raise IntegrityError('reviewed profile identity differs')
        axf=validate_relative_path(manifest['axf'].replace('\\','/'))
        _copy(source.parent/axf,folder/axf,axf_sha,ledger,'HISTORICAL_AXF')
        for name,digest in manifest['sources'].items():
            name=validate_relative_path(name.replace('\\','/'))
            _copy(source.parent/name,folder/name,digest,ledger,'HISTORICAL_SOURCE_METADATA')
        _copy(source.parent/'h7_mac_CM7.log',folder/'h7_mac_CM7.log',manifest['log_sha256'],ledger,'HISTORICAL_BUILD_LOG')
        _copy(source.parent/'MDK-ARM/h7_mac.uvprojx',folder/'MDK-ARM/h7_mac.uvprojx',manifest['project_sha256'],ledger,'HISTORICAL_PROJECT_METADATA')
    return ledger,folders


def _check_inputs(ledger):
    for row in ledger:
        for key in ('original_path','copied_path'):
            path=Path(row[key])
            if path.stat().st_size!=row['bytes'] or raw_sha256(path)!=row['sha256']:raise IntegrityError('historical input changed: '+str(path))


def worker(request,output):
    """环境变量在原模块导入之前建立，原 skipUnless 与全部断言保持不变。"""
    prepared=json.loads(Path(request).read_bytes());before=worker_attest();root=Path(prepared['original_root'])
    for row in prepared['original_source_bindings']:
        if raw_sha256(root/row['path'])!=row['sha256']:raise IntegrityError('original H1 source changed')
    _check_inputs(prepared['historical_inputs'])
    os.environ['H1_BUILD_ROOT']=prepared['build_root']
    os.environ['H1_BACKUP120_BUILD']=prepared['backup120_build']
    sys.path.insert(0,str(root));sys.dont_write_bytecode=True
    spec=importlib.util.spec_from_file_location('tir_original_h1_supplement_tests',root/'test_h1_backup.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    active=[False];reads=[];allowed={str(Path(r['copied_path']).resolve()):r for r in prepared['historical_inputs']}
    def observe(event,args):
        if event!='open' or not active[0] or not args or not isinstance(args[0],(str,bytes,os.PathLike)):return
        path=str(Path(os.fsdecode(args[0])).resolve())
        if path in allowed:
            reads.append(dict(path=path,mode=args[1] if len(args)>1 else None,sha256=allowed[path]['sha256'],role=allowed[path]['role']))
    sys.addaudithook(observe)
    suite=unittest.defaultTestLoader.loadTestsFromTestCase(module.H1BackupTests)
    text=io.StringIO();active[0]=True
    try:result=unittest.TextTestRunner(stream=text,verbosity=2,resultclass=pc.PCResult).run(suite)
    finally:active[0]=False
    _check_inputs(prepared['historical_inputs']);after=worker_attest()
    rows=[dict(case_id=name,**result.outcomes.get(name,dict(status='NOT_RUN',reason='method did not execute')),assertion_count=None,assertion_count_kind='NOT_RECORDED') for name in prepared['case_ids']]
    required={str(Path(r['copied_path']).resolve()) for r in prepared['historical_inputs'] if r['role'] in {'HISTORICAL_BUILD_MANIFEST','HISTORICAL_AXF'}}
    observed={r['path'] for r in reads}
    all_read=required<=observed
    record=dict(status='PASS' if result.wasSuccessful() and not result.skipped and all_read else 'NEEDS_FIX',cases=rows,raw_output=text.getvalue(),
        historical_reads=reads,required_archives_read=all_read,runtime_before=before,runtime_after=after,
        input_kind='HISTORICAL_AXF_AND_SYNTHETIC_CAPTURE_OFFLINE_ONLY',hardware='NOT_RUN')
    write_new(Path(output),record)
    return record


def run_supplement(repo,output,build_root,backup120_build,dependencies=(),timeout_ms=120000):
    """独立新 Run；不修改先前 8 PASS / 2 NOT_RUN，也不声称重新构建历史镜像。"""
    admission=audit(Path(repo))
    if admission['status']!='PASS':raise IntegrityError('frozen source admission failed')
    plan=dict(scope='H1_ORIGINAL_CONDITIONAL_TEST_SUPPLEMENT',source_revision=engine.FIXTURE_REVISION,profiles=PROFILES,
        build_root=str(Path(build_root).resolve()),backup120_build=str(Path(backup120_build).resolve()),hardware='NOT_RUN')
    runner=Runner.create(output,plan_digest=structural_digest('tir.h1-supplement-plan',plan));final=None
    try:
        write_new(runner.root/'inputs/plan.json',plan);write_new(runner.root/'inputs/admission.json',admission)
        runtime=prepare_runtime(runner.root,dependencies,packages=('elftools',))
        prepared=pc.prepare_pc(repo,runner.root/'inputs/pc','h1')
        ledger,folders=_archives(runner,build_root,backup120_build)
        prepared.update(historical_inputs=ledger,build_root=str(folders['backup'].parent),backup120_build=str(folders['backup120']/'build.json'),
            runtime_id=runtime['runtime_id'],input_kind='HISTORICAL_AXF_AND_SYNTHETIC_CAPTURE_OFFLINE_ONLY')
        for item in prepared['case_specs']:item['profile']='reviewed-historical-axf';validate_record('case_spec',item)
        request=runner.root/'inputs/supplement_prepared.json';write_new(request,prepared)
        code=prepared['runner_sources'];input_id=structural_digest('tir.h1-supplement-input',dict(sources=prepared['original_source_bindings'],
            historical_inputs=ledger,runtime_id=runtime['runtime_id'],runner_sources=code))
        cell='pc-h1/reviewed-historical-axf/host/NOT_APPLICABLE';ref='inputs/build-spec.json'
        digest=freeze_build_spec(runner.root,ref,dict(expected_units=[],expected_links=[],no_link_reason='Host offline original unittest parses existing AXF only; no compilation or firmware execution',input=prepared,runtime=runtime))
        attempt=runner.attempts.allocate(cell,input_id,digest,[],[],build_spec_ref=ref,expected_units=[],expected_links={},expected_link_specs=[])
        folder=runner.root/'attempts'/attempt['attempt_id'];source_root=Path(__file__).resolve().parents[1];copied=folder/'runner_source'
        if engine._runner_bindings()!=code:raise IntegrityError('supplement runner changed before execution')
        for row in code:
            raw=(source_root/row['path']).read_bytes()
            if hashlib.sha256(raw).hexdigest()!=row['sha256']:raise IntegrityError('runner binding changed')
            target=copied/row['path'];target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(raw)
        result_path=folder/'observations.json'
        process=runner.processes.spawn([sys.executable,'-m','tir.h1_supplement','--request',str(request),'--output',str(result_path)],copied,
            attempt_id=attempt['attempt_id'],role='PC_TEST',timeout_ms=timeout_ms,
            environment={**worker_environment(runtime),'PYTHONPATH':os.pathsep.join([str(copied),runtime['pythonpath']]),'PYTHONIOENCODING':'utf-8'})
        runner.attempts.finish(attempt['attempt_id']);verify_runtime(runtime);_check_inputs(ledger)
        if engine._runner_bindings()!=code:raise IntegrityError('supplement runner changed during execution')
        observations=json.loads(result_path.read_bytes()) if result_path.is_file() else None
        runtime_valid=bool(observations and all(observations.get(k,{}).get('status')=='PASS' and observations[k].get('runtime_id')==runtime['runtime_id'] for k in ('runtime_before','runtime_after')))
        valid=runtime_valid and process['termination_reason']=='EXITED' and process['exit_code']==(0 if observations['status']=='PASS' else 1)
        refs=[dict(**runtime['manifest'],kind='RUNTIME_INPUT_MANIFEST')]
        for row in ledger:refs.append(dict(artifact_ref=Path(row['copied_path']).relative_to(runner.root).as_posix(),sha256=row['sha256'],bytes=row['bytes'],kind=row['role']))
        original=Path(prepared['original_root'])
        for row in prepared['original_source_bindings']:
            refs.append(dict(artifact_ref=(original/row['path']).relative_to(runner.root).as_posix(),sha256=row['sha256'],bytes=row['bytes'],kind='ASSERTION_SOURCE'))
        for row in (process['stdout_artifact'],process['stderr_artifact']):refs.append(dict(artifact_ref=row['path'],sha256=row['sha256'],bytes=row['bytes'],kind='PROCESS_LOG'))
        if observations:refs.append(dict(artifact_ref=result_path.relative_to(runner.root).as_posix(),sha256=raw_sha256(result_path),bytes=result_path.stat().st_size,kind='OBSERVATIONS'))
        values={r['case_id']:r for r in observations['cases']} if observations else {}
        if observations and (set(values)!=set(prepared['case_ids']) or len(observations['cases'])!=len(values)):raise IntegrityError('supplement case identity mismatch')
        store=RecordStore(runner.root);rows=[]
        for spec in prepared['case_specs']:
            spec=copy.deepcopy(spec);name=spec['case_id'];value=values.get(name);status=value['status'] if value else 'ERROR'
            if not valid:status='INVALID'
            for row in spec['assertion_sources']:
                path=original/row['source_path'].removeprefix(engine.FIXTURE_ROOT)
                if raw_sha256(path)!=row['sha256']:raise IntegrityError('original assertion source changed')
                row.update(artifact_ref=path.relative_to(runner.root).as_posix(),bytes=path.stat().st_size)
            validate_record('case_spec',spec)
            core=CaseResult(cell_id=cell,case_id=name,status=status,lifecycle='NOT_RUN' if status=='NOT_RUN' else 'COMPLETED' if value else 'UNKNOWN',cause_stage='OFFLINE_AXF_UNITTEST',
                assertion_count=None,assertion_count_kind='NOT_RECORDED',first_failure=None if status=='PASS' else dict(reason=value.get('reason',value.get('error')) if value else 'no observation'),
                terminal_marker_seen=status=='PASS',exit_observation=dict(process_exit_code=process['exit_code']),raw_artifact_refs=tuple(refs),process_ids=(process['process_id'],))
            validate_record('result',core.to_dict())
            record=dict(**core.to_dict(),record_type='CaseResult',record_id=structural_digest('tir.h1-supplement-case',dict(attempt_id=attempt['attempt_id'],case_id=name)),
                suite_id='PC-H1',profile='reviewed-historical-axf',optimization='NOT_APPLICABLE',attempt_id=attempt['attempt_id'],input_set_id=input_id,case_spec=spec,
                source_binding=dict(test_source='tests/original/test_h1_backup.py',assertion_sources=['tests/original/'+r['path'] for r in prepared['original_source_bindings']],expected_terminal_marker='UNITTEST_METHOD_COMPLETED'),
                terminal_marker='UNITTEST_METHOD_COMPLETED' if status=='PASS' else None,observations=value,runtime_id=runtime['runtime_id'],hardware='NOT_RUN')
            path=store.put(record);record['raw_artifact_refs']=[*record['raw_artifact_refs'],dict(artifact_ref=path,sha256=raw_sha256(runner.root/path),kind='CASE_RESULT')];rows.append(record)
        final=dict(status='PASS' if all(r['status']=='PASS' for r in rows) and observations.get('required_archives_read') else 'NEEDS_FIX',
            scope='SUPPLEMENTAL_ORIGINAL_H1_OFFLINE_AXF_VALIDATION_NOT_HARDWARE',cases=len(rows),counts=dict(Counter(r['status'] for r in rows)),results=rows,
            old_primary_status='8 PASS / 2 NOT_RUN unchanged',additional_logical_case_ids=['test_actual_axf_symbols_and_sram_only_roundtrip','test_import_120mhz_with_actual_axf'],
            other_eight_methods='supplemental regression; do not double-count unique logical coverage',historical_inputs=ledger,runtime_binding=runtime,hardware='NOT_RUN')
        write_new(runner.root/'results/h1_supplement.json',final)
    finally:runner.close()
    seal(runner.root)
    return runner.root,final


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--request',type=Path,required=True);parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();sys.exit(int(worker(args.request,args.output)['status']!='PASS'))
