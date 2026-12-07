"""历史只读诊断/H1/H2 软件夹具；历史包装与原样生产 BSP 分 profile。

旧 Runner 不执行，不把合成数据或 PC 解码通过表述为实板通过。
"""
from __future__ import annotations

import argparse
import ast
import copy
from dataclasses import asdict
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import shutil
import sys
import unittest

from ..hashes import IntegrityError,canonical_bytes,raw_sha256,structural_digest
from . import qspi_mock as engine


Profile=engine.Profile
PROFILES={
 "sfdp":Profile("sfdp_test.c","run_sfdp_tests.py","Sfdp_TestRun","sfdp_mock",6,2_000_000),
 "quad30":Profile("quad_id_test.c","run_quad_id_tests.py","QuadId_TestRun","quad_id_mock/30",11,2_000_000,("QSPI_QUAD_ID_DIAGNOSTIC=30000000",)),
 "quad120":Profile("quad_id_test.c","run_quad_id_tests.py","QuadId_TestRun","quad_id_mock/120",11,2_000_000,("QSPI_QUAD_ID_DIAGNOSTIC=120000000",)),
 "h1backup":Profile("h1_test.c","run_h1_tests.py","H1_TestRun","h1/mock/backup",2,25_000_000,("QSPI_H1_BACKUP",)),
 "h1backup120":Profile("h1_test.c","run_h1_tests.py","H1_TestRun","h1/mock/backup120",4,25_000_000,("QSPI_H1_BACKUP120",)),
 "h1write":Profile("h1_test.c","run_h1_tests.py","H1_TestRun","h1/mock/write",13,25_000_000,("QSPI_H1_WRITE",)),
 "h2mock":Profile("h2/h2_mock.c","h2/run_mock.py","H2_TestRun","h2/mock",8,25_000_000,("QSPI_H2_TEST",)),
}
PC_ASSETS=("h1_backup.py","test_h1_backup.py","h2/verify_report.py","h2/test_verify_report.py","h2/evidence/download_scope.json")


def fixture_names(repo,profile):
    paths=engine._git(Path(repo),"ls-tree","-r","--name-only",engine.FIXTURE_REVISION,"Tests/QspiFlashQ1/hardware").decode().splitlines()
    hardware=[p.removeprefix(engine.FIXTURE_ROOT) for p in paths if p.endswith((".h",".inc"))]
    selected=[*engine.FIXTURES,"sfdp_test.c","quad_id_test.c","h1_test.c",*hardware]
    if profile=="h2mock":selected=[*engine.FIXTURES,"h2/h2.h","h2/h2.c","h2/h2_mock.c"]
    return tuple(dict.fromkeys(selected))


def discover(repo,profile):
    spec=PROFILES[profile]
    result=engine.discover(repo,profile,profile_spec=spec,fixture_names=fixture_names(repo,profile))
    result.update(input_profile="unmodified-production-bsp" if profile=="h2mock" else "historical-diagnostic-wrapper",
                  coverage="NOT_RUN",hardware="NOT_RUN")
    return result


def prepare(repo,workspace,profile,optimization,*,product_snapshot=None,runtime=None):
    spec=PROFILES[profile]
    result=engine.prepare(repo,workspace,profile,optimization,profile_spec=spec,fixture_names=fixture_names(repo,profile),product_snapshot=product_snapshot,runtime=runtime)
    result["worker_module"]="tir.adapters.qspi_diagnostics"
    config=result["configuration"]
    config["input_profile"]="unmodified-production-bsp" if profile=="h2mock" else "historical-diagnostic-wrapper"
    if profile!="h2mock":
        work=Path(result["fixture_workspace"])
        product=Path(result["product_snapshot"]["root"])
        original=(product/"CM7/BSP/QSPI/bsp_qspi.c").read_bytes()
        legacy=engine._git(Path(repo),"show",engine.FIXTURE_REVISION+":CM7/BSP/bsp_qspi.c")
        start=legacy.index(b"#if defined(QSPI_H1_BACKUP)")
        marker="//首次 HAL Init".encode("utf-8")
        end=legacy.index(marker);first=original.index("//产品固定".encode("utf-8"));last=original.index(marker)
        tail=legacy[legacy.rindex(b"#if defined(QSPI_H1_BACKUP)"):]
        # ARMCC 对未化简的长路径也受 MAX_PATH 限制；只重定位旧测试 include。
        relocations=[]
        def relocate(match):
            old=match.group(0);suffix=match.group(1).decode("utf-8")
            target=(work/suffix).resolve()
            if not target.is_relative_to(work) or not target.is_file():raise IntegrityError("legacy diagnostic include input missing")
            new=b'#include "'+target.as_posix().encode("utf-8")+b'"'
            relocations.append(dict(before=old.decode("utf-8"),after=new.decode("utf-8"),fixture_path=suffix,sha256=raw_sha256(target)))
            return new
        pattern=rb'#include "\.\./\.\./Tests/QspiFlashQ1/([^"\r\n]+)"'
        prologue=re.sub(pattern,relocate,legacy[start:end])
        epilogue=re.sub(pattern,relocate,tail)
        wrapper=original[:first]+prologue+original[last:]+epilogue
        body_start=len(original[:first])+len(prologue);body_end=len(wrapper)-len(epilogue)
        if wrapper[body_start:body_end]!=original[last:]:raise IntegrityError("production BSP function body was altered")
        destination=work.parents[1]/"CM7/BSP/QSPI/bsp_qspi.c";destination.parent.mkdir(parents=True,exist_ok=True)
        with destination.open("xb") as stream:stream.write(wrapper)
        behavior=work/"behavior_test.c";before=behavior.read_bytes()
        old=result["configuration"]["relocation"]["after"].encode("utf-8")
        relative=os.path.relpath(destination,work).replace("\\","/")
        new=('#include "'+relative+'"').encode("utf-8")
        if before.count(old)!=1:raise IntegrityError("diagnostic include relocation seam missing")
        after=before.replace(old,new)
        if after.replace(new,old)!=before:raise IntegrityError("test assertion source changed beyond include relocation")
        with behavior.open("wb") as stream:stream.write(after)
        result["configuration"]["relocation"]["after"]=new.decode("utf-8")
        result["configuration"]["relocation"]["adapted_sha256"]=hashlib.sha256(after).hexdigest()
        for binding in config["adapted_sources"]:
            if binding["path"]==engine.FIXTURE_ROOT+"behavior_test.c":binding.update(sha256=hashlib.sha256(after).hexdigest(),bytes=len(after))
        config["historical_wrapper"]=dict(path="legacy_work/CM7/BSP/QSPI/bsp_qspi.c",sha256=hashlib.sha256(wrapper).hexdigest(),
             original_production_sha256=hashlib.sha256(original).hexdigest(),legacy_bsp_sha256=hashlib.sha256(legacy).hexdigest(),
             production_body_offset=last,wrapper_body_start=body_start,wrapper_body_end=body_end,
             production_body_sha256=hashlib.sha256(original[last:]).hexdigest(),
             include_relocations=relocations,
             transformation="Approved P0 prologue/epilogue only; historical test includes canonically relocated to frozen fixture inputs; product snapshot untouched")
        result["additional_generated_inputs"]=[dict(path=str(destination),sha256=hashlib.sha256(wrapper).hexdigest())]
        if raw_sha256(product/"CM7/BSP/QSPI/bsp_qspi.c")!=config["historical_wrapper"]["original_production_sha256"]:
            raise IntegrityError("product BSP snapshot was modified")
    result["input_set_id"]=structural_digest("tir.qspi-diagnostic-input",config)
    result["coverage"]="NOT_RUN";result["hardware"]="NOT_RUN"
    # 原始 Prepare 记录保留，不覆盖；最终分 profile 输入另存。
    with (Path(workspace)/"diagnostic_prepared.json").open("xb") as stream:stream.write(canonical_bytes(result)+b"\n")
    return result


def run_prepared(runner,prepared,**kwargs):
    """共享新的显式 Toolchain/CaseResult 引擎，不调用历史 Python Runner。"""
    result=engine.run_prepared(runner,prepared,**kwargs)
    result["input_profile"]=prepared["configuration"]["input_profile"]
    if prepared["profile"]=="h2mock":
        folder=runner.root/"attempts"/result["attempt_id"]
        result["synthetic_exports"]=[dict(artifact_ref=p.relative_to(runner.root).as_posix(),sha256=raw_sha256(p),bytes=p.stat().st_size,input_kind="SOFTWARE_MOCK_EXPORT") for p in sorted(folder.glob("synthetic_*.bin"))]
    return result


def prepare_pc(repo,workspace,kind,*,h2_exports=None):
    """PC 原测试模块按 Git 原字节冻结；不读取或执行实板。"""
    if kind not in {"h1","h2"}:raise IntegrityError("unknown PC fixture kind")
    workspace=Path(workspace).resolve();workspace.mkdir(parents=True,exist_ok=False)
    root=workspace/"original";root.mkdir();bindings=[]
    for name in PC_ASSETS:
        data=engine._git(Path(repo),"show",engine.FIXTURE_REVISION+":"+engine.FIXTURE_ROOT+name)
        target=root/name;target.parent.mkdir(parents=True,exist_ok=True)
        with target.open("xb") as stream:stream.write(data)
        bindings.append(dict(path=name,sha256=hashlib.sha256(data).hexdigest(),bytes=len(data)))
    text=(root/("test_h1_backup.py" if kind=="h1" else "h2/test_verify_report.py")).read_text(encoding="utf-8")
    tree=ast.parse(text);name="H1BackupTests" if kind=="h1" else "ReportTest"
    original=next(n for n in ast.walk(tree) if isinstance(n,ast.ClassDef) and n.name==name)
    methods=[n.name for n in original.body if isinstance(n,ast.FunctionDef) and n.name.startswith("test_")]
    if len(methods)!=(10 if kind=="h1" else 5):raise IntegrityError("PC original case discovery mismatch")
    from ..model import CaseSpec,validate_record
    source_name="test_h1_backup.py" if kind=="h1" else "h2/test_verify_report.py"
    case_specs=[]
    for node in original.body:
        if not isinstance(node,ast.FunctionDef) or not node.name.startswith('test_'):continue
        item=CaseSpec(suite_id='PC-'+kind.upper(),case_id=node.name,display_name=node.name,
            test_revision=engine.FIXTURE_REVISION,test_path=engine.FIXTURE_ROOT+source_name,source_line=node.lineno,
            assertion_sources=[dict(source_path=engine.FIXTURE_ROOT+b['path'],sha256=b['sha256'],revision=engine.FIXTURE_REVISION) for b in bindings],
            profile='synthetic',required_capabilities=['HOST_PYTHON'],expected_terminal_marker='UNITTEST_METHOD_COMPLETED')
        validate_record('case_spec',item.to_dict());case_specs.append(item.to_dict())
    if kind=="h2":
        current=ast.parse(Path(__file__).read_text(encoding="utf-8"))
        migrated=next(n for n in ast.walk(current) if isinstance(n,ast.ClassDef) and n.name=="ReportTest")
        if ast.dump(original,include_attributes=False)!=ast.dump(migrated,include_attributes=False):raise IntegrityError("H2 original unittest class changed")
    exports=[]
    seeds=workspace/'synthetic_seed'
    for path in h2_exports or []:
        source=Path(path).resolve();seeds.mkdir(exist_ok=True)
        target=seeds/source.name
        with target.open('xb') as stream:stream.write(source.read_bytes())
        if raw_sha256(target)!=raw_sha256(source):raise IntegrityError('H2 seed changed during immutable copy')
        target.chmod(0o444)
        exports.append(dict(path=str(target),original_path=str(source),sha256=raw_sha256(target),bytes=target.stat().st_size))
    needed={"synthetic_report_0.bin","synthetic_report_4.bin","synthetic_before.bin","synthetic_after.bin"}
    complete=kind=="h1" or {Path(r["path"]).name for r in exports}>=needed
    result=dict(kind=kind,original_root=str(root),original_source_bindings=bindings,source_revision=engine.FIXTURE_REVISION,
        original_class_ast_sha256=hashlib.sha256(ast.dump(original,include_attributes=False).encode()).hexdigest(),case_ids=methods,
        case_specs=case_specs,
        runner_sources=engine._runner_bindings(),
        synthetic_exports=exports,input_kind="SOFTWARE_SYNTHETIC_ONLY",coverage="NOT_RUN",hardware="NOT_RUN",
        ready_for_pc_execution=complete,h1_conditional_cases="2 remain NOT_RUN unless reviewed actual AXF inputs explicitly bound; original skip decorators unchanged")
    with (workspace/"pc_prepared.json").open("xb") as stream:stream.write(canonical_bytes(result)+b"\n")
    return result


class PCResult(unittest.TextTestResult):
    def __init__(self,*args,**kwargs):super().__init__(*args,**kwargs);self.outcomes={}
    def _name(self,test):return getattr(getattr(test,"test_case",test),"_testMethodName",test.id().rsplit(".",1)[1])
    def addSuccess(self,test):super().addSuccess(test);self.outcomes[self._name(test)]=dict(status="PASS")
    def addFailure(self,test,error):super().addFailure(test,error);self.outcomes[self._name(test)]=dict(status="FAIL",error=self._exc_info_to_string(error,test))
    def addError(self,test,error):super().addError(test,error);self.outcomes[self._name(test)]=dict(status="ERROR",error=self._exc_info_to_string(error,test))
    def addSkip(self,test,reason):super().addSkip(test,reason);self.outcomes[self._name(test)]=dict(status="NOT_RUN",reason=reason)
    def addSubTest(self,test,subtest,error):
        super().addSubTest(test,subtest,error)
        if error:
            status="FAIL" if issubclass(error[0],test.failureException) else "ERROR"
            self.outcomes.setdefault(self._name(test),dict(status=status,error=self._exc_info_to_string(error,subtest)))


def pc_worker(prepared,output):
    from ..runtime_inputs import worker_attest
    runtime_before=worker_attest()
    root=Path(prepared["original_root"])
    for binding in prepared["original_source_bindings"]:
        if raw_sha256(root/binding["path"])!=binding["sha256"]:raise IntegrityError("PC frozen source changed")
    sys.dont_write_bytecode=True
    sys.path[:0]=[str(root/"h2"),str(root)]
    if prepared["kind"]=="h1":
        spec=importlib.util.spec_from_file_location("tir_original_h1_tests",root/"test_h1_backup.py")
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        suite=unittest.defaultTestLoader.loadTestsFromTestCase(module.H1BackupTests)
    else:
        if not prepared["ready_for_pc_execution"]:raise IntegrityError("H2 new mock exports missing; no historical hardware fallback")
        scratch=Path(output).parent/"synthetic_pc_input";scratch.mkdir(exist_ok=False)
        for item in prepared["synthetic_exports"]:
            if raw_sha256(Path(item["path"]))!=item["sha256"]:raise IntegrityError("H2 synthetic export changed")
            shutil.copyfile(item["path"],scratch/Path(item["path"]).name)
        layout=json.loads((root/"h2/evidence/download_scope.json").read_bytes())["images"][0]["report_layout"]
        suite=h2_pc_suite(layout,scratch)
    text=io.StringIO();result=unittest.TextTestRunner(stream=text,verbosity=2,resultclass=PCResult).run(suite)
    rows=[dict(case_id=name,**result.outcomes.get(name,dict(status="NOT_RUN",reason="no recorded method execution")),assertion_count=None,assertion_count_kind="NOT_RECORDED") for name in prepared["case_ids"]]
    record=dict(cases=rows,raw_output=text.getvalue(),status="PASS" if result.wasSuccessful() and not result.skipped else "NEEDS_FIX",hardware="NOT_RUN",input_kind="SOFTWARE_SYNTHETIC_ONLY",runtime_before=runtime_before,runtime_after=worker_attest())
    with Path(output).open("xb") as stream:stream.write(canonical_bytes(record)+b"\n")
    return record


def run_pc(repo,output,kind,dependencies=(),*,h2_evidence_root=None,mock_optimization="O0",timeout_ms=120000):
    """供正式 run.py 入口调用的 PC 链路；没有编译或镜像成功声明。"""
    from ..audit import audit
    from ..runner import Runner
    from ..evidence import verify,seal,write_new,freeze_build_spec,RecordStore
    from ..model import CaseResult,validate_record
    from ..runtime_inputs import prepare_runtime,verify_runtime,worker_environment,comparison_files
    admission=audit(Path(repo))
    if admission["status"]!="PASS":raise IntegrityError("frozen product/history admission failed")
    exports=[];source_run=None
    if kind=="h2" and h2_evidence_root is not None:
        source_run=Path(h2_evidence_root).resolve();verify(source_run)
        previous=json.loads((source_run/"results/p2-diagnostics.json").read_bytes())
        candidates=[r for r in previous["rows"] if r.get("profile")=="h2mock" and r.get("optimization")==mock_optimization and r.get("status")=="PASS"]
        if len(candidates)!=1:raise IntegrityError("select one successful new H2 mock Cell, never combine Attempts")
        for item in candidates[0]["synthetic_exports"]:
            path=(source_run/item["artifact_ref"]).resolve()
            if not path.is_relative_to(source_run) or raw_sha256(path)!=item["sha256"]:raise IntegrityError("new H2 synthetic binding mismatch")
            exports.append(path)
        if len({p.parent for p in exports})!=1:raise IntegrityError("cross-Attempt H2 exports rejected")
    plan=dict(scope="P2_PC_SYNTHETIC_ONLY",kind=kind,source_revision=engine.FIXTURE_REVISION,mock_optimization=mock_optimization if kind=="h2" else None,
              source_run=str(source_run) if source_run else None,hardware="NOT_RUN")
    runner=Runner.create(output,plan_digest=structural_digest("tir.pc-plan",plan));final=None
    try:
        write_new(runner.root/"inputs/plan.json",plan);write_new(runner.root/"inputs/admission.json",admission)
        # 两个条件 AXF 测试仍禁用；PC 软件用例只依赖标准库。
        runtime=prepare_runtime(runner.root,dependencies,packages=())
        prepared=prepare_pc(repo,runner.root/"inputs/pc",kind,h2_exports=exports)
        code=prepared["runner_sources"]
        input_id=structural_digest("tir.pc-input",dict(sources=prepared["original_source_bindings"],class_ast=prepared["original_class_ast_sha256"],runner_sources=code,
                      exports=[dict(name=Path(r["path"]).name,sha256=r["sha256"],bytes=r["bytes"]) for r in prepared["synthetic_exports"]],runtime_id=runtime["runtime_id"]))
        cell_id=f"pc-{kind}/synthetic/host/NOT_APPLICABLE";ref=f"inputs/pc-{kind}-build-spec.json"
        digest=freeze_build_spec(runner.root,ref,dict(expected_units=[],expected_links=[],no_link_reason="Host Python unittest only; no compiler or product image",input=prepared,runtime=runtime))
        attempt=runner.attempts.allocate(cell_id,input_id,digest,[],[],build_spec_ref=ref,expected_units=[],expected_links={},expected_link_specs=[])
        folder=runner.root/"attempts"/attempt["attempt_id"];result_path=folder/"pc_observations.json";process=None;observations=None
        if prepared["ready_for_pc_execution"]:
            source_root=Path(__file__).resolve().parents[2];copied=folder/"runner_source"
            if engine._runner_bindings()!=code:raise IntegrityError("PC Runner changed before execution")
            for binding in code:
                data=(source_root/binding["path"]).read_bytes()
                if hashlib.sha256(data).hexdigest()!=binding["sha256"]:raise IntegrityError("PC runner source changed")
                target=copied/binding["path"];target.parent.mkdir(parents=True,exist_ok=True)
                with target.open("xb") as stream:stream.write(data)
            process=runner.processes.spawn([sys.executable,"-m","tir.adapters.qspi_diagnostics","--pc","--request",str(runner.root/"inputs/pc/pc_prepared.json"),"--output",str(result_path)],copied,
                        attempt_id=attempt["attempt_id"],role="PC_TEST",timeout_ms=timeout_ms,
                        environment={**worker_environment(runtime),"PYTHONPATH":os.pathsep.join([str(copied),runtime["pythonpath"]]),"PYTHONIOENCODING":"utf-8"})
            if result_path.is_file():observations=json.loads(result_path.read_bytes())
            runner.attempts.finish(attempt["attempt_id"])
        else:runner.attempts.transition(attempt["attempt_id"],"BLOCKED","new H2 synthetic exports not supplied")
        verify_runtime(runtime)
        refs=[dict(**runtime["manifest"],kind="RUNTIME_INPUT_MANIFEST")]
        runtime_valid=not observations or all(observations.get(k,{}).get("status")=="PASS" and observations[k].get("runtime_id")==runtime["runtime_id"] for k in ("runtime_before","runtime_after"))
        if observations:refs.append(dict(artifact_ref=result_path.relative_to(runner.root).as_posix(),sha256=raw_sha256(result_path),bytes=result_path.stat().st_size,kind="OBSERVATIONS"))
        if process:
            for r in (process["stdout_artifact"],process["stderr_artifact"]):refs.append(dict(artifact_ref=r["path"],sha256=r["sha256"],bytes=r["bytes"],kind="PROCESS_LOG"))
        root=Path(prepared["original_root"])
        for binding in prepared["original_source_bindings"]:
            if raw_sha256(root/binding["path"])!=binding["sha256"]:raise IntegrityError("original PC test/decoder source changed")
            refs.append(dict(artifact_ref=(root/binding["path"]).relative_to(runner.root).as_posix(),sha256=binding["sha256"],bytes=binding["bytes"],kind="ASSERTION_SOURCE",logical_path="tests/original/"+binding["path"]))
        for item in prepared['synthetic_exports']:
            path=Path(item['path'])
            if raw_sha256(path)!=item['sha256']:raise IntegrityError('immutable PC synthetic seed changed during test')
            refs.append(dict(artifact_ref=path.relative_to(runner.root).as_posix(),sha256=item['sha256'],bytes=item['bytes'],kind='SYNTHETIC_INPUT'))
        source_name="test_h1_backup.py" if kind=="h1" else "h2/test_verify_report.py"
        source_binding=dict(test_source="tests/original/"+source_name,assertion_sources=["tests/original/"+b["path"] for b in prepared["original_source_bindings"]],expected_terminal_marker="UNITTEST_METHOD_COMPLETED")
        index={r["case_id"]:r for r in observations["cases"]} if observations else {}
        if observations and (set(index)!=set(prepared["case_ids"]) or len(observations["cases"])!=len(index)):raise IntegrityError("PC original IDs missing or duplicated")
        store=RecordStore(runner.root);rows=[]
        specifications={r['case_id']:r for r in prepared['case_specs']}
        for case in prepared["case_ids"]:
            value=index.get(case);status=value["status"] if value else "NOT_RUN" if process is None else "ERROR"
            if value and not runtime_valid:status="INVALID"
            if value and (process["termination_reason"]!="EXITED" or process["exit_code"]!=(0 if observations["status"]=="PASS" else 1)):status="INVALID"
            core=CaseResult(cell_id=cell_id,case_id=case,lifecycle="NOT_RUN" if status=="NOT_RUN" else "COMPLETED" if value else "UNKNOWN",status=status,cause_stage="PC_UNITTEST",
                    assertion_count=None,assertion_count_kind="NOT_RECORDED",first_failure=None if status=="PASS" else dict(reason=value.get("reason",value.get("error")) if value else "No new synthetic input/evidence"),
                    exit_observation=dict(process_exit_code=process["exit_code"] if process else None),terminal_marker_seen=status=="PASS",raw_artifact_refs=tuple(refs),process_ids=(process["process_id"],) if process else ())
            validate_record("result",core.to_dict())
            specification=copy.deepcopy(specifications[case])
            for binding in specification['assertion_sources']:
                source=root/binding['source_path'].removeprefix(engine.FIXTURE_ROOT)
                if raw_sha256(source)!=binding['sha256']:raise IntegrityError('PC assertion source changed before publication')
                binding.update(artifact_ref=source.relative_to(runner.root).as_posix(),bytes=source.stat().st_size)
            validate_record('case_spec',specification)
            record=dict(**core.to_dict(),record_type="CaseResult",record_id=structural_digest("tir.pc-case",dict(attempt_id=attempt["attempt_id"],case_id=case)),suite_id="PC-"+kind.upper(),profile="synthetic",optimization="NOT_APPLICABLE",
                      case_spec=specification,
                      attempt_id=attempt["attempt_id"],input_set_id=input_id,source_binding=source_binding,terminal_marker=source_binding["expected_terminal_marker"] if status=="PASS" else None,observations=value,runtime_id=runtime["runtime_id"],runtime_validation="VALID" if runtime_valid else "INVALID",hardware="NOT_RUN")
            path=store.put(record);record["raw_artifact_refs"]=[*record["raw_artifact_refs"],dict(artifact_ref=path,sha256=raw_sha256(runner.root/path),kind="CASE_RESULT")];record["evidence_root"]=str(runner.root);rows.append(record)
        final=dict(status="PASS" if all(r["status"]=="PASS" for r in rows) else "NOT_VERIFIED" if all(r["status"] in {"PASS","NOT_RUN"} for r in rows) else "NEEDS_FIX",scope="P2_PC_ONLY_NOT_FULL_P2",kind=kind,
                   cases=len(rows),passed=sum(r["status"]=="PASS" for r in rows),not_run=sum(r["status"]=="NOT_RUN" for r in rows),results=rows,runtime_id=runtime["runtime_id"],runtime_binding=runtime,hardware="NOT_RUN")
        files=comparison_files(runtime)
        def bind(path,logical,role):
            path=Path(path).resolve()
            if not path.is_relative_to(runner.root):
                target=folder/'comparison_source'/f'{len(files):04d}.bin';target.parent.mkdir(exist_ok=True)
                with target.open('xb') as stream:stream.write(path.read_bytes())
                if raw_sha256(target)!=raw_sha256(path):raise IntegrityError('PC comparison source copy changed')
                path=target
            files.append(dict(path=path.relative_to(runner.root).as_posix(),logical_path=logical,role=role,sha256=raw_sha256(path),bytes=path.stat().st_size))
        for item in prepared['original_source_bindings']:
            bind(root/item['path'],'tests/original/'+item['path'],'TEST' if item['path']==source_name else 'ASSERTION')
        source_root=Path(__file__).resolve().parents[2]
        for item in code:
            if raw_sha256(source_root/item['path'])!=item['sha256']:raise IntegrityError('PC runner source changed during execution')
            bind(source_root/item['path'],'adapters/'+item['path'],'ADAPTER')
        for item in prepared['synthetic_exports']:bind(item['path'],'tests/synthetic/'+Path(item['path']).name,'CONFIG')
        config=folder/'comparison_configuration.json'
        config.write_bytes(canonical_bytes(dict(kind=kind,optimization='NOT_APPLICABLE',class_ast_sha256=prepared['original_class_ast_sha256'],runtime_id=runtime['runtime_id']))+b'\n')
        bind(config,'tests/configuration.json','CONFIG')
        proof=folder/'comparison_inputs.json'
        proof.write_bytes(canonical_bytes(dict(schema_version=1,files=files,cases=[{k:r[k] for k in ('suite_id','profile','case_id','optimization','source_binding')} for r in rows]))+b'\n')
        final['comparison_binding']=dict(root=str(runner.root),manifest=dict(artifact_ref=proof.relative_to(runner.root).as_posix(),sha256=raw_sha256(proof)))
        write_new(runner.root/"results/pc.json",final)
    finally:runner.close()
    seal(runner.root)
    return runner.root,final


def h2_pc_suite(layout, root):
    from verify_report import h1_reference, read_export, verify
    from h1_backup import to_ihex
    data=(root/'synthetic_report_0.bin').read_bytes()
    before=(root/'synthetic_before.bin').read_bytes()
    after=(root/'synthetic_after.bin').read_bytes()
    class ReportTest(unittest.TestCase):
        def test_success_export(self):
            result = verify(data, layout, before, after, [before[:4096], before[4096:]])
            self.assertEqual(result['status'], 'PASS')
            self.assertTrue(all(s['before_after_match'] and s['h1_reference_match'] for s in result['sectors']))

        def test_recover_timeout_evidence(self):
            result = verify((root / 'synthetic_report_4.bin').read_bytes(), layout)
            self.assertEqual(result['status'], 'FAIL')
            self.assertEqual(result['header']['recover'], -8)
            self.assertEqual(result['stages']['RECOVER']['fault']['latched'], 1)

        def test_another_image_or_corrupted_report_rejected(self):
            with self.assertRaises(ValueError):
                verify(data, [0, *layout[1:]], before, after)
            with self.assertRaises(ValueError):
                verify(bytes(1)+data[1:], layout, before, after)

        def test_corrupt_sector_and_wrong_h1_reference_rejected(self):
            wrong = bytes([after[0] ^ 1]) + after[1:]
            with self.assertRaises(ValueError):
                verify(data, layout, before, wrong)
            with self.assertRaises(ValueError):
                verify(data, layout, before, after, [wrong[:4096], wrong[4096:]])

        def test_exact_ihex_export_and_h1_archive_hash(self):
            location = {'address': 0x2000FFF0, 'size': len(data)}
            path = root / 'synthetic_report.hex'
            path.write_text(to_ihex(location['address'], data), encoding='ascii')
            self.assertEqual(read_export(path, location), data)
            with self.assertRaises(ValueError):
                read_export(path, {'address': location['address'] + 1, 'size': location['size']})
            directory = root / 'synthetic_h1'
            directory.mkdir(exist_ok=True)
            (directory / 'backup.json').write_text(json.dumps({
                'neighbor': {'address': '0xFFE000', 'bytes': 4096, 'sha256': 'tampered'},
            }), encoding='utf-8')
            (directory / 'neighbor.bin').write_bytes(before[:4096])
            with self.assertRaises(ValueError):
                h1_reference(directory)

    return unittest.defaultTestLoader.loadTestsFromTestCase(ReportTest)


def worker(argv=None):
    parser=argparse.ArgumentParser()
    parser.add_argument("--axf",type=Path);parser.add_argument("--request",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True);parser.add_argument("--optimization",choices=("O0","O2"))
    parser.add_argument("--pc",action="store_true")
    args=parser.parse_args(argv);request=json.loads(args.request.read_bytes())
    if args.pc:result=pc_worker(request,args.output)
    else:
        from ..runtime_inputs import worker_attest
        runtime_before=worker_attest()
        if request["optimization"]!=args.optimization or args.axf is None:raise IntegrityError("diagnostic optimization/image mismatch")
        result=engine.emulate(args.axf,request,profile_spec=PROFILES[request["profile"]],export_dir=args.output.parent)
        result.update(runtime_before=runtime_before,runtime_after=worker_attest())
        with args.output.open("xb") as stream:stream.write(canonical_bytes(result)+b"\n")
    return int(result["status"]!="PASS")


if __name__=="__main__":raise SystemExit(worker())
