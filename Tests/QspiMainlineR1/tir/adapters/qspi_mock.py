"""QSPI 原始 C 断言迁移：冻结输入、显式 O0/O2、独立 ARM 执行器。

不会导入、执行或改写旧 Python Runner。当前实现范围为 Q11/Q12/Q13/Q14/R2。
"""
from __future__ import annotations

import argparse
import copy
from dataclasses import dataclass
import hashlib
import json
import os
import re
from pathlib import Path
import struct
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

from ..hashes import IntegrityError, canonical_bytes, raw_sha256, structural_digest
from ..snapshot import materialize, verify_snapshot


PRODUCTION_REVISION = "3f02925785c0dfda3fadbd155b01abcf46fd0e32"
FIXTURE_REVISION = "3a5c942dfd1420788102b11cc5271b188f319bf2"
FIXTURE_ROOT = "Tests/QspiFlashQ1/"
INVENTORY_PATH = "Docs/QSPI/TIR_P0_SourceAndCaseInventory.json"
FIXTURES = ("behavior_test.c", "read_test.c", "write_test.c", "recovery_test.c")
SCATTER_TEXT = "LR_TEST 0x08000000 0x100000 { ER_TEST 0x08000000 { .ANY (+RO) } RW_TEST 0x20000000 0x100000 { .ANY (+RW +ZI) } }\n"


@dataclass(frozen=True)
class Profile:
    fixture: str
    legacy_entry: str
    arm_entry: str
    evidence_suffix: str
    count: int
    instruction_limit: int
    defines: tuple[str, ...] = ()


PROFILES = {
    "q11": Profile("behavior_test.c", "run_tests.py", "Q1_TestRun", "mock", 51, 2_000_000),
    "q12": Profile("read_test.c", "run_read_tests.py", "Q12_TestRun", "q12/mock", 516, 10_000_000),
    "q13": Profile("write_test.c", "run_write_tests.py", "Write_TestRun", "write_mock", 48, 10_000_000),
    "q14": Profile("recovery_test.c", "run_q14_tests.py", "Q14_TestRun", "q14/mock", 45, 25_000_000),
    "r2": Profile("recovery_test.c", "run_q14_r1_tests.py", "R1_TestRun", "q14_r2/mock", 11, 25_000_000, ("QSPI_Q14_R1_TEST",)),
}


def _git(repo: Path, *args) -> bytes:
    result = subprocess.run(["git", "-c", "safe.directory="+str(repo.resolve()), *args], cwd=repo, capture_output=True)
    if result.returncode:
        raise IntegrityError("frozen Git input cannot be read: " + result.stderr.decode("utf-8", errors="replace"))
    return result.stdout


def _runner_bindings() -> list[dict]:
    root=Path(__file__).resolve().parents[2]
    return [dict(path=p.relative_to(root).as_posix(),sha256=raw_sha256(p),bytes=p.stat().st_size)
            for p in sorted((root/"tir").rglob("*.py"))]


def discover(repo: Path | str, profile: str, *, profile_spec=None, fixture_names=None) -> dict:
    """从已审计逐例资产获得名称/ID，同时核对实际冻结 C 和入口源摘要。"""
    repo = Path(repo).resolve()
    spec = profile_spec or PROFILES[profile]
    fixture_names=tuple(fixture_names or FIXTURES)
    data = _git(repo, "show", PRODUCTION_REVISION+":"+INVENTORY_PATH)
    inventory = json.loads(data)
    evidence = ("Tests/QspiFlashQ1/Integration/evidence_mainline_r1/bsp_O0/results/"
                +spec.evidence_suffix+"/results.json")
    observations = [r for r in inventory["observations"] if r["evidence"] == evidence]
    if len(observations) != spec.count:
        raise IntegrityError("audited original case count does not match profile selector")
    cases = []
    for expected, observation in enumerate(observations):
        original = observation["original"]
        if original["case"] != expected:
            raise IntegrityError("original native test IDs are not contiguous")
        cases.append(dict(case_id=expected, original_test_id=f"{profile}/{expected}", display_name=original["name"]))
    bindings = []
    indexed = {(r["revision"],r["path"]):r for r in inventory["sources"]}
    for name in dict.fromkeys((*fixture_names, spec.legacy_entry)):
        path = FIXTURE_ROOT+name
        blob = _git(repo,"show",FIXTURE_REVISION+":"+path)
        digest = hashlib.sha256(blob).hexdigest()
        if indexed[(FIXTURE_REVISION,path)]["sha256"] != digest:
            raise IntegrityError("fixture/script differs from approved source inventory")
        bindings.append(dict(path=path, revision=FIXTURE_REVISION, sha256=digest, bytes=len(blob)))
    from ..model import CaseSpec,validate_record
    source=_git(repo,'show',FIXTURE_REVISION+':'+FIXTURE_ROOT+spec.fixture).decode('utf-8-sig')
    entry=re.search(r'(?m)^int\s+'+re.escape(spec.arm_entry)+r'\s*\(',source)
    if entry is None:raise IntegrityError('native dispatch entry source line is not verifiable')
    for case in cases:
        case_spec=CaseSpec(suite_id='QSPI-'+profile.upper(),case_id=case['original_test_id'],
            display_name=case['display_name'],test_revision=FIXTURE_REVISION,test_path=FIXTURE_ROOT+spec.fixture,
            source_line=source[:entry.start()].count('\n')+1,profile='core',
            assertion_sources=[dict(source_path=b['path'],revision=b['revision'],sha256=b['sha256']) for b in bindings],
            required_capabilities=['ARMCC5','UNICORN_SYNTHETIC_MMIO'],expected_terminal_marker='RETURN_0x01000000_R0_ZERO')
        validate_record('case_spec',case_spec.to_dict());case['case_spec']=case_spec.to_dict()
    return dict(profile=profile, cases=cases, original_source_bindings=bindings,
                inventory_sha256=hashlib.sha256(data).hexdigest(), source=FIXTURE_ROOT+spec.fixture,
                legacy_entry=FIXTURE_ROOT+spec.legacy_entry, legacy_entry_executed=False)


PRODUCT_PATHS = ["CM7","Common","Board","Drivers","MDK-ARM","Middlewares","ThirdParty"]


def product_input(repo, workspace, shared=None):
    """共享同一批次的只读 Git 基础源；每个 Cell 仍独立配置与执行。"""
    if shared is not None:
        if shared.revision != PRODUCTION_REVISION:
            raise IntegrityError("shared product revision mismatch")
        verify_snapshot(shared)
        return shared
    return materialize(repo, PRODUCTION_REVISION, workspace / "product", paths=PRODUCT_PATHS)


def prepare(repo: Path | str, workspace: Path | str, profile: str, optimization: str, *, profile_spec=None, fixture_names=None, product_snapshot=None, runtime=None) -> dict:
    """只物化 Git 字节和声明的 include 重定位；不编译、不执行。"""
    if optimization not in {"O0","O2"}:
        raise IntegrityError("optimization must be explicit O0 or O2")
    repo, workspace = Path(repo).resolve(), Path(workspace).resolve()
    workspace.mkdir(parents=True,exist_ok=False)
    spec=profile_spec or PROFILES[profile]
    fixture_names=tuple(dict.fromkeys([*(fixture_names or FIXTURES),'run_tests.py',spec.legacy_entry]))
    discovered=discover(repo,profile,profile_spec=spec,fixture_names=fixture_names)
    product=product_input(repo,workspace,product_snapshot)
    original=materialize(repo,FIXTURE_REVISION,workspace/"legacy_original",
                         paths=[FIXTURE_ROOT+name for name in fixture_names])
    work=workspace/"legacy_work"/FIXTURE_ROOT
    work.mkdir(parents=True)
    bindings=[];relocation=None
    for name in fixture_names:
        before=(original.root/FIXTURE_ROOT/name).read_bytes();after=before
        if name=="behavior_test.c":
            old=b'#include "../../CM7/BSP/bsp_qspi.c"'
            relative=os.path.relpath(product.root/"CM7/BSP/QSPI/bsp_qspi.c",work).replace("\\","/")
            new=('#include "'+relative+'"').encode("utf-8")
            if before.count(old)!=1:raise IntegrityError("expected original BSP include seam is absent/ambiguous")
            after=before.replace(old,new)
            if after.replace(new,old)!=before:raise IntegrityError("non-mechanical fixture adaptation")
            relocation=dict(path=FIXTURE_ROOT+name,kind="include_path_only",before=old.decode(),after=new.decode(),
                            original_sha256=hashlib.sha256(before).hexdigest(),adapted_sha256=hashlib.sha256(after).hexdigest())
        target=work/name;target.parent.mkdir(parents=True,exist_ok=True)
        with target.open("xb") as stream:stream.write(after)
        bindings.append(dict(path=FIXTURE_ROOT+name,sha256=hashlib.sha256(after).hexdigest(),bytes=len(after)))
    project=product.root/"MDK-ARM/h7_mac.uvprojx"
    target=next(t for t in ET.parse(project).findall("./Targets/Target") if t.findtext("TargetName")=="h7_mac_CM7")
    includes=[];include_observations=[]
    for item in target.findtext(".//Cads/VariousControls/IncludePath").split(";"):
        if not item:continue
        path=(project.parent/item.replace("\\","/")).resolve()
        if not path.is_relative_to(product.root):raise IntegrityError("project IncludePath outside snapshot")
        includes.append(path)
        include_observations.append(dict(path="product/"+path.relative_to(product.root).as_posix(),exists=path.is_dir()))
    # 历史 R1 明确附加的 Runtime 路径是测试配置，不更改产品项目。
    includes.append(product.root/"CM7/ApplicationV3/Runtime")
    include_observations.append(dict(path="product/CM7/ApplicationV3/Runtime",exists=includes[-1].is_dir()))
    flags=["--cpu","Cortex-M7.fp.sp","--c99","-DSTM32H747xx","-DCORE_CM7","-DUSE_HAL_DRIVER"]
    logical_flags=list(flags)
    for path in includes:
        flags.extend(["-I",str(path)])
        logical_flags.extend(["-I","product/"+path.relative_to(product.root).as_posix()])
    preinclude=product.root/"CM7/BSP/QSPI/bsp_qspi_hal_config.h"
    flags.extend(["--preinclude",str(preinclude)])
    logical_flags.extend(["--preinclude","product/"+preinclude.relative_to(product.root).as_posix()])
    flags.extend("-D"+definition for definition in spec.defines)
    logical_flags.extend("-D"+definition for definition in spec.defines)
    configuration=dict(profile=profile,optimization=optimization,logical_flags=logical_flags,
                       runtime_id=runtime['runtime_id'] if runtime else None,
                       product_snapshot=product.input_set_id,fixture_snapshot=original.input_set_id,
                       adapted_sources=bindings,relocation=relocation,cases=discovered["cases"],
                       runner_sources=_runner_bindings(),
                       include_directory_observations=include_observations,
                       entry=spec.arm_entry,instruction_limit=spec.instruction_limit,scatter_sha256=hashlib.sha256(SCATTER_TEXT.encode()).hexdigest())
    if profile_spec is not None:
        configuration["assertion_fixture_files"]=list(fixture_names)
    input_id=structural_digest("tir.qspi-input",configuration)
    result=dict(**discovered,optimization=optimization,input_set_id=input_id,configuration=configuration,
                product_snapshot=product.to_dict(),fixture_snapshot=original.to_dict(),
                fixture_workspace=str(work),source_path=str(work/spec.fixture),flags=flags,
                entry=spec.arm_entry,instruction_limit=spec.instruction_limit,scatter_text=SCATTER_TEXT)
    result['runtime']=runtime
    if profile_spec is not None:
        from dataclasses import asdict
        result["profile_spec"]=asdict(spec)
        result["profile_spec"]["defines"]=list(spec.defines)
    with (workspace/"prepared.json").open("xb") as stream:stream.write(canonical_bytes(result)+b"\n")
    verify_snapshot(product);verify_snapshot(original)
    return result


def run_prepared(runner, prepared: dict, *, dependencies=(), deadline_ms=300000) -> dict:
    """由正式 Runner 调用的单 profile 链路；不循环重试或修改生产输入。"""
    from ..toolchain import ArmToolchain
    from ..evidence import RecordStore
    from ..snapshot import InputSnapshot
    from ..model import CaseResult,validate_record
    from ..planner import bind_build_plan
    from ..evidence import freeze_build_spec
    from ..runtime_inputs import verify_runtime, worker_environment, comparison_files
    runtime=prepared.get('runtime')
    if not runtime:raise IntegrityError('runtime package bytes must be frozen before Prepare')
    verify_runtime(runtime)
    spec=Profile(**prepared["profile_spec"]) if "profile_spec" in prepared else PROFILES[prepared["profile"]]
    if _runner_bindings()!=prepared["configuration"]["runner_sources"]:
        raise IntegrityError("new Runner input changed after Prepare")
    for extra in prepared.get("additional_generated_inputs",[]):
        if raw_sha256(Path(extra["path"]))!=extra["sha256"]:raise IntegrityError("diagnostic generated input changed before build")
    cell_id=f"qspi/{prepared['profile']}/candidate/{prepared['optimization']}"
    unit_id=structural_digest("tir.qspi-unit",dict(cell_id=cell_id,source=prepared["source"],configuration=prepared["configuration"]))
    link_id=structural_digest("tir.qspi-link",dict(cell_id=cell_id,unit_id=unit_id,entry=prepared["entry"]))
    source_path=Path(prepared["source_path"]);source_sha=raw_sha256(source_path)
    build_ref=f"inputs/buildplans/{unit_id}.json"
    full_units,full_links=bind_build_plan([dict(unit_id=unit_id,kind="COMPILE",source=dict(logical_path=f"product/{source_sha}/{source_path.name}",sha256=source_sha),
                effective_config_digest=structural_digest("tir.qspi-unit-config",dict(flags=prepared["configuration"]["logical_flags"],optimization=prepared["optimization"])))],
                {link_id:[unit_id]},cell_id=cell_id,input_set_id=prepared["input_set_id"],target="QSPI-Mock",mode=prepared["optimization"],entry=prepared["entry"],
                scatter_digest=hashlib.sha256(prepared["scatter_text"].encode("utf-8")).hexdigest(),build_spec_ref=build_ref)
    frozen_links={r["expected_link_id"]:r["ordered_unit_inputs"] for r in full_links}
    build_digest=freeze_build_spec(runner.root,build_ref,dict(schema_version=1,expected_units=full_units,expected_links=full_links,configuration=prepared["configuration"]))
    attempt=runner.attempts.allocate(cell_id,prepared["input_set_id"],build_digest,
                [unit_id],[link_id],build_spec_ref=build_ref,expected_units=full_units,expected_links=frozen_links,expected_link_specs=full_links)
    folder=runner.root/"attempts"/attempt["attempt_id"]
    scatter=folder/"test.sct"
    with scatter.open("xb") as stream:stream.write(prepared["scatter_text"].encode("utf-8"))
    end=time.monotonic_ns()+deadline_ms*1_000_000
    class DeadlineManager:
        """所有版本识别/编译/链接共享 Cell 期限，不能每条命令重新取满预算。"""
        log=runner.log
        attempts=runner.attempts
        def spawn(self,*args,**kwargs):
            remaining=(end-time.monotonic_ns())//1_000_000
            if remaining<=0:raise TimeoutError("QSPI Cell deadline exhausted before tool launch")
            kwargs["timeout_ms"]=min(kwargs.get("timeout_ms",remaining),remaining)
            return runner.processes.spawn(*args,**kwargs)
    tools=ArmToolchain(DeadlineManager(),runner.root,dict(cell_id=cell_id,input_set_id=prepared["input_set_id"],attempt_id=attempt["attempt_id"],expected_links={link_id:[unit_id]}))
    identity=tools.identify()
    with (folder/"toolchain_identity.json").open("xb") as stream:stream.write(canonical_bytes(identity)+b"\n")
    compiled=tools.compile(prepared["source_path"],folder/"fixture.o",prepared["flags"],prepared["optimization"],unit_id)
    linked=None;process=None;observations=None;blocked_by=compiled["record_id"]
    if compiled["status"]=="SUCCEEDED" and compiled["validation_status"]=="VALID":
        linked=tools.link([compiled],folder/"fixture.axf",[],link_id,scatter,prepared["entry"])
        blocked_by=linked["record_id"]
    if linked and linked["status"]=="SUCCEEDED" and linked["validation_status"]=="VALID":
        if _runner_bindings()!=prepared["configuration"]["runner_sources"]:raise IntegrityError("Runner changed before emulation")
        copied=folder/"runner_source"
        source_root=Path(__file__).resolve().parents[2]
        for binding in prepared["configuration"]["runner_sources"]:
            original=source_root/binding["path"];destination=copied/binding["path"]
            data=original.read_bytes()
            if hashlib.sha256(data).hexdigest()!=binding["sha256"]:raise IntegrityError("Runner copy input changed")
            destination.parent.mkdir(parents=True,exist_ok=True)
            with destination.open("xb") as stream:stream.write(data)
        request=folder/"request.json";output=folder/"observations.json"
        with request.open("xb") as stream:stream.write(canonical_bytes({k:prepared[k] for k in ("profile","optimization","cases")})+b"\n")
        remaining=(end-time.monotonic_ns())//1_000_000
        if remaining>0:
            process=runner.processes.spawn([sys.executable,"-m",prepared.get("worker_module","tir.adapters.qspi_mock"),"--axf",str(folder/"fixture.axf"),
                 "--request",str(request),"--output",str(output),"--optimization",prepared["optimization"]],copied,
                 attempt_id=attempt["attempt_id"],role="EMULATE",timeout_ms=remaining,
                 environment={**worker_environment(runtime),"PYTHONPATH":os.pathsep.join([str(copied),runtime['pythonpath']]),"PYTHONIOENCODING":"utf-8"})
            if output.is_file():observations=json.loads(output.read_bytes())
    if observations and any(observations.get(k,{}).get('status')!='PASS' or
                            observations.get(k,{}).get('runtime_id')!=runtime['runtime_id']
                            for k in ('runtime_before','runtime_after')):
        raise IntegrityError('worker runtime attestation missing or mismatched')
    # 原始输入与新执行器在结束时再次核对；失败不追认新摘要。
    for extra in prepared.get("additional_generated_inputs",[]):
        if raw_sha256(Path(extra["path"]))!=extra["sha256"]:raise IntegrityError("diagnostic generated input changed during run")
    for snap in (prepared["product_snapshot"],prepared["fixture_snapshot"]):
        verify_snapshot(InputSnapshot(Path(snap["root"]),snap["revision"],snap["input_set_id"],tuple(snap["files"])))
    work=Path(prepared["fixture_workspace"])
    for binding in prepared["configuration"]["adapted_sources"]:
        if raw_sha256(work/binding["path"].removeprefix(FIXTURE_ROOT))!=binding["sha256"]:raise IntegrityError("adapted fixture changed during run")
    verify_runtime(runtime)
    closure=runner.attempts.finish(attempt["attempt_id"])
    rows=[];store=RecordStore(runner.root)
    raw_refs=[]
    raw_refs.append(dict(**runtime['manifest'],kind='RUNTIME_INPUT_MANIFEST'))
    if observations:
        observation_path=folder/"observations.json"
        raw_refs.append(dict(artifact_ref=observation_path.relative_to(runner.root).as_posix(),sha256=raw_sha256(observation_path),kind="OBSERVATIONS",bytes=observation_path.stat().st_size))
    for reference in compiled["count_evidence_refs"]+([process["stdout_artifact"],process["stderr_artifact"]] if process else []):
        raw_refs.append(dict(artifact_ref=reference.get("artifact_ref",reference.get("path")),sha256=reference["sha256"],kind="PROCESS_LOG",bytes=reference["bytes"]))
    required=prepared["configuration"].get("assertion_fixture_files")
    if required is None:
        required={"q11":["behavior_test.c"],"q12":["read_test.c","behavior_test.c"],"q13":["write_test.c","behavior_test.c"],
                  "q14":["recovery_test.c","write_test.c","behavior_test.c"],"r2":["recovery_test.c","write_test.c","behavior_test.c"]}[prepared["profile"]]
    required=list(dict.fromkeys([*required,'run_tests.py',spec.legacy_entry]))
    original_root=Path(prepared["fixture_snapshot"]["root"])
    for name in required:
        bound=tools._bind(original_root/FIXTURE_ROOT/name,"assertion_source")
        raw_refs.append(dict(artifact_ref=bound["artifact_ref"],sha256=bound["sha256"],kind="ASSERTION_SOURCE",bytes=bound["bytes"],logical_path="tests/original/"+name))
    source_binding=dict(test_source="tests/original/"+spec.fixture,assertion_sources=["tests/original/"+name for name in required],expected_terminal_marker="RETURN_0x01000000_R0_ZERO")
    observed_rows={r["case_id"]:r for r in observations["cases"]} if observations else {}
    if observations and (set(observed_rows)!=set(range(spec.count)) or len(observations["cases"])!=spec.count):
        raise IntegrityError("worker case coverage mismatch")
    for case in prepared["cases"]:
        observed=observed_rows.get(case["case_id"])
        if observed:
            status=observed["status"]
            expected_exit=0 if all(r["status"]=="PASS" for r in observed_rows.values()) else 1
            if (process["termination_reason"]!="EXITED" or process["exit_code"]!=expected_exit
                    or process["validation_status"]!="VALID" or not process["tree_reaped"]):status="INVALID"
        else:status="NOT_RUN" if process is None else "ERROR"
        stage="EMULATE" if observed or process else "LINK" if linked else "COMPILE"
        first_failure=None if status=="PASS" else dict(failure_line=observed.get("failure_line") if observed else None,error=observed.get("error") if observed else "worker did not publish complete case evidence" if process else "blocked before emulation",blocked_by=[] if observed else [blocked_by])
        core=CaseResult(cell_id=cell_id,case_id=case["original_test_id"],lifecycle="COMPLETED" if observed else "UNKNOWN" if process else "NOT_RUN",
             status=status,cause_stage=stage,assertion_count=observed["assertions"] if observed else None,
             assertion_count_kind="EXECUTED_COUNTER" if observed else "NOT_RECORDED",first_failure=first_failure,
             exit_observation=dict(return_value=observed["return_value"] if observed else None,
                    process_exit_code=process["exit_code"] if process else None,termination_reason=process["termination_reason"] if process else None),
             terminal_marker_seen=observed["terminal_marker_seen"] if observed else False,raw_artifact_refs=tuple(raw_refs),
             compile_record_ids=(compiled["record_id"],),link_record_ids=(linked["record_id"],) if linked else (),
             process_ids=(process["process_id"],) if process else ())
        validate_record("result",core.to_dict())
        case_spec=copy.deepcopy(case['case_spec'])
        for assertion in case_spec['assertion_sources']:
            path=original_root/assertion['source_path']
            if raw_sha256(path)!=assertion['sha256']:raise IntegrityError('original assertion source changed')
            b=tools._bind(path,'assertion_source');assertion.update(artifact_ref=b['artifact_ref'],bytes=b['bytes'])
        validate_record('case_spec',case_spec)
        record=dict(**core.to_dict(),record_type="CaseResult",record_id=structural_digest("tir.qspi-case",dict(attempt_id=attempt["attempt_id"],case_id=case["case_id"])),
                    suite_id="QSPI-"+prepared["profile"].upper(),profile="core",optimization=prepared["optimization"],
                    attempt_id=attempt["attempt_id"],input_set_id=prepared["input_set_id"],runtime_id=runtime['runtime_id'],native_case_id=case["case_id"],display_name=case["display_name"],
                    source_binding=source_binding,terminal_marker=source_binding["expected_terminal_marker"] if status=="PASS" else None,
                    case_spec=case_spec,observations={k:v for k,v in observed.items() if k not in {'elapsed_ns','case_spec'}} if observed else None,
                    original_observation=observed,source_revision=FIXTURE_REVISION,source_path=prepared["source"],hardware="NOT_RUN")
        path=store.put(record)
        record["raw_artifact_refs"]=[*record["raw_artifact_refs"],dict(artifact_ref=path,sha256=raw_sha256(runner.root/path),kind="CASE_RESULT")]
        record["evidence_root"]=str(runner.root)
        rows.append(record)
    result=dict(profile=prepared["profile"],optimization=prepared["optimization"],cell_id=cell_id,attempt_id=attempt["attempt_id"],
                status="PASS" if closure["state"]=="SUCCEEDED" and all(r["status"]=="PASS" for r in rows) else "NEEDS_FIX",
                cases=len(rows),passed=sum(r["status"]=="PASS" for r in rows),assertions=sum(r["assertion_count"] or 0 for r in rows),
                build_attempt_state=closure["state"],runtime_id=runtime['runtime_id'],runtime_binding=runtime,results=rows,hardware="NOT_RUN")
    files=comparison_files(runtime);used={r['path'] for r in files}
    def proof(path,logical,role):
        bound=tools._bind(Path(path),'comparison_input');ref=bound['artifact_ref']
        if ref in used:
            alias=folder/'comparison_aliases'/f'{len(files):04d}.bin';alias.parent.mkdir(exist_ok=True)
            with alias.open('xb') as stream:stream.write(Path(path).read_bytes())
            ref=alias.relative_to(runner.root).as_posix()
            if raw_sha256(alias)!=bound['sha256']:raise IntegrityError('comparison alias changed')
        used.add(ref)
        files.append(dict(path=ref,logical_path=logical,role=role,bytes=bound['bytes'],sha256=bound['sha256']))
    for name in required:proof(original_root/FIXTURE_ROOT/name,'tests/original/'+name,'TEST' if name==spec.fixture else 'ASSERTION')
    for row in prepared['configuration']['adapted_sources']:
        proof(work/row['path'].removeprefix(FIXTURE_ROOT),'adapters/working_fixture/'+row['path'].removeprefix(FIXTURE_ROOT),'ADAPTER')
    source_root=Path(__file__).resolve().parents[2]
    for row in prepared['configuration']['runner_sources']:proof(source_root/row['path'],'adapters/'+row['path'],'ADAPTER')
    for name,path in tools.tools.items():proof(path,'tools/'+name+'.exe','TOOL')
    for lib in linked.get('resolved_libraries',[]) if linked else []:
        path=Path(lib.get('physical_path',lib.get('path','')))
        if path.is_file():proof(path,'tools/libraries/'+lib['sha256']+'/'+path.name,'TOOL')
    cfg=folder/'comparison_configuration.json'
    cfg.write_bytes(canonical_bytes({k:prepared['configuration'][k] for k in ('profile','optimization','logical_flags','entry','instruction_limit','scatter_sha256','runtime_id')})+b'\n')
    proof(cfg,'tests/configuration.json','CONFIG')
    manifest=folder/'comparison_inputs.json'
    manifest.write_bytes(canonical_bytes(dict(schema_version=1,files=files,cases=[{k:r[k] for k in ('suite_id','profile','case_id','optimization','source_binding')} for r in rows]))+b'\n')
    result['comparison_binding']=dict(root=str(runner.root),manifest=dict(artifact_ref=manifest.relative_to(runner.root).as_posix(),sha256=raw_sha256(manifest)))
    return result


def emulate(axf: Path, request: dict, *, profile_spec=None, export_dir=None) -> dict:
    """逐项保留原始映射、寄存器、预算及 Q12 MMIO 防护断言环境。"""
    from elftools.elf.elffile import ELFFile
    from unicorn import Uc,UC_ARCH_ARM,UC_MODE_THUMB,UC_MODE_MCLASS,UC_HOOK_MEM_READ,UC_HOOK_MEM_WRITE
    from unicorn.arm_const import UC_ARM_REG_SP,UC_ARM_REG_LR,UC_ARM_REG_R0,UC_ARM_REG_PC
    spec=profile_spec or PROFILES[request["profile"]]
    with axf.open("rb") as stream:
        elf=ELFFile(stream)
        syms={symbol.name:symbol["st_value"] for symbol in elf.get_section_by_name(".symtab").iter_symbols()}
        sections=[(s["sh_addr"],s.data()) for s in elf.iter_sections() if s["sh_flags"]&2 and s["sh_type"]=="SHT_PROGBITS" and s["sh_size"]]
    rows=[]
    for case in request["cases"]:
        started=time.monotonic_ns()
        cpu=Uc(UC_ARCH_ARM,UC_MODE_THUMB|UC_MODE_MCLASS)
        for address,size in [(0x08000000,0x100000),(0x20000000,0x100000),(0x40000000,0x40000),
                             (0x52000000,0x10000),(0x58000000,0x40000),(0xE000E000,0x2000),(0x01000000,0x1000)]:
            cpu.mem_map(address,size)
        for address,data in sections:cpu.mem_write(address,data)
        cpu.reg_write(UC_ARM_REG_SP,0x200ffff0);cpu.reg_write(UC_ARM_REG_LR,0x01000001)
        cpu.reg_write(UC_ARM_REG_R0,case["case_id"])
        def value(symbol):return struct.unpack("<I",cpu.mem_read(syms[symbol],4))[0]
        if request["profile"]=="q12":
            def invalid_mmio(machine,kind,address,size,val,user):
                if address>=0x40000000 and value("g_guard_invalid"):
                    machine.mem_write(syms["g_invalid_mmio"],struct.pack("<I",value("g_invalid_mmio")+1))
            cpu.hook_add(UC_HOOK_MEM_READ|UC_HOOK_MEM_WRITE,invalid_mmio,begin=0x40000000,end=0xffffffff)
        error=None
        try:cpu.emu_start(syms[spec.arm_entry]|1,0x01000000,count=spec.instruction_limit)
        except Exception as exc:error=f"{type(exc).__name__}: {exc}"
        row=dict(**case,assertions=value("g_assertions"),failure_line=value("g_failure"),commands=value("g_commands"),
                 hal_init_calls=value("g_init_calls"),error=error,return_value=cpu.reg_read(UC_ARM_REG_R0),
                 terminal_marker_seen=cpu.reg_read(UC_ARM_REG_PC)==0x01000000,elapsed_ns=time.monotonic_ns()-started)
        if request["profile"]=="r2":
            row["observed"]={k:value("g_r1_"+k) for k in ("ready","latched","wrens","modifications","mutation_possible","completed","first_result")}
            row["observed"]["first_result"]=struct.unpack("<i",struct.pack("<I",row["observed"]["first_result"]))[0]
        row["status"]=("ERROR" if error else "FAIL" if row["failure_line"] or (row["terminal_marker_seen"] and row["return_value"]!=0)
                       else "TIMEOUT" if not row["terminal_marker_seen"] else "PASS")
        # 原 harness 的通过条件独立保留，便于 P4 核对而非只比较总数。
        row["original_pass_predicate"]=(not error and row["failure_line"]==0 and row["terminal_marker_seen"] and row["return_value"]==0)
        if export_dir is not None and request["profile"]=="h2mock" and row["original_pass_predicate"] and case["case_id"] in (0,4):
            output=Path(export_dir);address=syms["g_qspi_h2_report"]
            size=struct.unpack("<I",cpu.mem_read(address+8,4))[0]
            if not 32<=size<=0x100000 or not 0x20000000<=address<=0x20100000-size:
                raise IntegrityError("synthetic H2 report size/address outside modeled SRAM")
            with (output/f"synthetic_report_{case['case_id']}.bin").open("xb") as stream:stream.write(bytes(cpu.mem_read(address,size)))
            if case["case_id"]==0:
                for name in ("before","after"):
                    with (output/f"synthetic_{name}.bin").open("xb") as stream:stream.write(bytes(cpu.mem_read(syms["g_qspi_h2_"+name],8192)))
        rows.append(row)
    return dict(schema_version=1,profile=request["profile"],optimization=request["optimization"],hardware="NOT_RUN",
                cases=rows,assertions=sum(r["assertions"] for r in rows),passed=sum(r["status"]=="PASS" for r in rows),
                status="PASS" if all(r["status"]=="PASS" for r in rows) else "NEEDS_FIX")


def worker(argv=None) -> int:
    parser=argparse.ArgumentParser(description="QSPI isolated ARM emulator; never a hardware probe")
    parser.add_argument("--axf",type=Path,required=True);parser.add_argument("--request",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True);parser.add_argument("--optimization",choices=("O0","O2"),required=True)
    args=parser.parse_args(argv)
    request=json.loads(args.request.read_bytes())
    if request["optimization"]!=args.optimization:raise IntegrityError("worker optimization metadata mismatch")
    from ..runtime_inputs import worker_attest
    before=worker_attest();result=emulate(args.axf,request)
    result['runtime_before']=before
    result['runtime_after']=worker_attest()
    args.output.parent.mkdir(parents=True,exist_ok=True)
    with args.output.open("xb") as stream:stream.write(canonical_bytes(result)+b"\n")
    return int(result["status"]!="PASS")


if __name__=="__main__":
    raise SystemExit(worker())
