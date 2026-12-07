"""原历史/USB 控制运行：旧源码不改写，优化标签以实际子工具命令为准。"""
from __future__ import annotations

import os
from collections import Counter
from pathlib import Path
import subprocess
import sys
import uuid

from .audit import audit,FROZEN
from .evidence import write_new,freeze_build_spec,seal
from .hashes import IntegrityError,raw_sha256,strict_loads,structural_digest
from .runner import Runner
from .runtime_inputs import prepare_runtime,verify_runtime,worker_environment
from .snapshot import materialize


BASE="ad559e33c7bb9985be1f5d968069dd32b50ab237"
VARIANTS={"main":BASE,"candidate":FROZEN}
ROOTS=["CM7","CM4","Common","Board","Drivers","MDK-ARM","Middlewares","ThirdParty"]
TEST_PREFIXES=["Tests/MjpegSdramFifo","Tests/SdramRange","Tests/DcmiReplaceTarget","Tests/UsbUvcDescriptors",
               "Tests/UsbCoreDecoupling","Tests/UsbDeviceStage1","Tests/CameraStreamState/stubs","Tests/CameraMjpegStage03B/jpeg_fixture.inc"]
DRIVERS=["Tests/QspiFlashQ1/Integration/"+p for p in ("run_history.py","build.py","paths.py")]


def _git(repo,*args):
    return subprocess.check_output(["git","-c","safe.directory="+str(repo),*args],cwd=repo)


def _overlays(repo):
    rows=[]
    for path in _git(repo,"ls-tree","-r","--name-only",FROZEN,*TEST_PREFIXES).decode().splitlines():
        if Path(path).suffix.lower() not in {".c",".h",".py",".inc",".sct"}:continue
        data=_git(repo,"show",FROZEN+":"+path)
        import hashlib
        rows.append(dict(target_path=path,source_revision=FROZEN,source_path=path,before_sha256=None,
                         after_sha256=hashlib.sha256(data).hexdigest(),reason="Same unmodified frozen old test code on both product variants"))
    return rows


def _source_rows(snapshot):
    return [dict(path=row["path"],sha256=row["sha256"],bytes=row["bytes"]) for row in snapshot.files]


def _unchanged(snapshot):
    return all((snapshot.root/r["path"]).is_file() and raw_sha256(snapshot.root/r["path"])==r["sha256"] for r in snapshot.files)


def _setup(repo,output,kind,dependencies):
    repo=Path(repo).resolve();admission=audit(repo)
    if admission["status"]!="PASS":raise IntegrityError("frozen reference admission failed")
    plan=dict(scope="P4_UNMODIFIED_OLD_"+kind.upper(),driver_revision=FROZEN,product_revisions=VARIANTS,hardware="NOT_RUN")
    runner=Runner.create(output,plan_digest=structural_digest("tir.p4-history-plan",plan),run_id="r"+kind[0]+"-"+uuid.uuid4().hex[:16])
    write_new(runner.root/"inputs/plan.json",plan);write_new(runner.root/"inputs/admission.json",admission)
    try:return _prepare_control(repo,runner,dependencies)
    except BaseException as exc:
        write_new(runner.root/"results/setup-blocked.json",dict(status="BLOCKED",reason=type(exc).__name__+": "+str(exc)))
        runner.close()
        raise


def _prepare_control(repo,runner,dependencies):
    runtime=prepare_runtime(runner.root,dependencies);overlays=_overlays(repo)
    products={variant:materialize(repo,revision,runner.root/"trees"/("baseline_tree" if variant=="main" else "candidate_tree"),paths=ROOTS,overlays=overlays) for variant,revision in VARIANTS.items()}
    write_new(runner.root/"inputs/source_bindings.json",dict(driver_revision=FROZEN,overlays=overlays,variants={k:dict(product_revision=v.revision,files=_source_rows(v)) for k,v in products.items()}))
    driver=materialize(repo,FROZEN,runner.root/"driver",paths=DRIVERS)
    helper=runner.root/"inputs/observer.py";helper.write_bytes(Path(__file__).with_name("adapters").joinpath("keil_capture.py").read_bytes())
    bootstrap=runner.root/"inputs/import_observer";bootstrap.mkdir()
    (bootstrap/"legacy_import_observer.py").write_bytes(Path(__file__).with_name("legacy_sitecustomize.py").read_bytes())
    (bootstrap/"sitecustomize.py").write_bytes(Path(__file__).with_name("legacy_header_sitecustomize.py").read_bytes())
    observer=dict(helper_sha256=raw_sha256(helper),sitecustomize_sha256=raw_sha256(bootstrap/"sitecustomize.py"),import_observer_sha256=raw_sha256(bootstrap/"legacy_import_observer.py"),behavior="Transparent DEBUG_PROCESS, atexit import and explicit external include superset observation; no command/assertion/output/exit rewriting")
    write_new(runner.root/"inputs/observer.json",observer)
    runtime["observer_id"]=structural_digest("tir.old-observer",observer)
    runtime["control_source_manifest"]=dict(artifact_ref="inputs/source_bindings.json",sha256=raw_sha256(runner.root/"inputs/source_bindings.json"))
    runtime["control_roots"]=[str(s.root) for s in products.values()]+[str(driver.root)]
    return runner,runtime,products,driver,helper,bootstrap


def _capture(runner,runtime,helper,bootstrap,command,cwd,cell,timeout_ms):
    verify_runtime(runtime)
    value=dict(command=list(map(str,command)),cwd=str(cwd),runtime_id=runtime["runtime_id"],control_source_manifest=runtime["control_source_manifest"],observer_id=runtime["observer_id"],control_kind="OLD_NATIVE_ENTRY",hardware="NOT_RUN")
    input_id=structural_digest("tir.old-entry-input",value);ref="inputs/invocations/"+structural_digest("tir.old-cell",cell)+".json"
    digest=freeze_build_spec(runner.root,ref,dict(expected_units=[],expected_links=[],no_link_reason="Independent old reference raw subprocess capture only; no new typed image claim",input=value))
    attempt=runner.attempts.allocate(cell,input_id,digest,[],[],build_spec_ref=ref,expected_units=[],expected_links={},expected_link_specs=[])
    folder=runner.root/"observations"/("n"+str(len(runner.attempts.all())));folder.mkdir(parents=True)
    trace=folder/"trace";imports=folder/"imports";imports.mkdir();headers=folder/"headers";headers.mkdir()
    invoke=[sys.executable,str(helper),"--cwd",str(cwd),"--output",str(trace),"--timeout",str(max(1,timeout_ms//1000)),"--",*map(str,command)]
    process=runner.processes.spawn(invoke,cwd,attempt_id=attempt["attempt_id"],role="INDEPENDENT_OLD_REFERENCE",timeout_ms=timeout_ms+20000,
        environment={**worker_environment(runtime),"PYTHONPATH":os.pathsep.join([str(bootstrap),runtime["pythonpath"]]),"PYTHONIOENCODING":"utf-8","TIR_LEGACY_IMPORT_AUDIT":str(imports),"TIR_LEGACY_HEADER_AUDIT":str(headers),"TIR_LEGACY_CONTROL_ROOTS":__import__("json").dumps(runtime["control_roots"])})
    observed=strict_loads((trace/"process_trace.json").read_bytes()) if (trace/"process_trace.json").is_file() else None
    tool_rows=[r for r in (observed or {}).get("processes",[]) if Path(r.get("executable_path","")).name.lower() in {"armcc.exe","armasm.exe","armlink.exe","fromelf.exe"}]
    python_rows=[r for r in (observed or {}).get("processes",[]) if Path(r.get("executable_path","")).name.lower() in {"python.exe","python3.exe"}]
    imports_rows=[strict_loads(p.read_bytes()) for p in imports.glob("*.json")]
    missing=[r.get("capture_id",r["pid"]) for r in python_rows if not any(x["pid"]==r["pid"] and r["started_monotonic_ns"]<=x["started_monotonic_ns"]<=r.get("ended_monotonic_ns",0) for x in imports_rows)]
    observer_imports=[r for r in imports_rows if r["pid"]==process["pid"]]
    imports_ok=not missing and len(imports_rows)==len(python_rows)+len(observer_imports) and len(observer_imports)<=1 and all(r["status"]=="PASS" for r in imports_rows)
    header_rows=[strict_loads(p.read_bytes()) for p in headers.glob("*.json")]
    normalize=lambda values:tuple(str(v).replace("\\","/") for v in values)
    armcc_rows=[r for r in tool_rows if Path(r["executable_path"]).name.lower()=="armcc.exe"]
    headers_ok=(all(not r["errors"] for r in header_rows)
                and Counter(normalize(r["argv"]) for r in header_rows)==Counter(normalize(r.get("effective_argv",[])) for r in armcc_rows))
    complete=bool(observed and observed.get("capture_complete") and tool_rows and imports_ok and headers_ok)
    verify_runtime(runtime);end=runner.attempts.finish(attempt["attempt_id"])
    result=dict(status="NOT_VERIFIED" if complete else "BLOCKED",scope="OLD_RAW_REFERENCE_NOT_FULL_EQUIVALENCE",cell=cell,attempt_id=attempt["attempt_id"],process_exit_code=process["exit_code"],capture_complete=complete,runtime_id=runtime["runtime_id"],import_audit_complete=imports_ok,missing_import_records=missing,tool_processes=len(tool_rows),
        actual_compile_commands=[dict(pid=r["pid"],argv=r.get("effective_argv"),optimization=[a for a in r.get("effective_argv",[]) if a in {"-O0","-O1","-O2","-O3"}],executable_sha256=r.get("executable_sha256"),exit_code=r.get("exit_code"),prelaunch_inputs=r.get("prelaunch_inputs",[])) for r in tool_rows if Path(r["executable_path"]).name.lower()=="armcc.exe"],
        trace_artifact=(trace/"process_trace.json").relative_to(runner.root).as_posix(),header_audit_records=len(header_rows),external_header_snapshots=sum(len(r["inputs"]) for r in header_rows),header_coverage="EXPLICIT_EXTERNAL_INCLUDE_SUPERSET_NOT_ACTUAL_DEPENDENCIES",build_attempt_state=end["state"],hardware="NOT_RUN")
    write_new(folder/"result.json",result)
    return result


def _finish(runner,runtime,products,driver,rows,kind):
    verify_runtime(runtime);unchanged=all(_unchanged(s) for s in [*products.values(),driver])
    result=dict(status="NOT_VERIFIED" if unchanged and all(r["capture_complete"] for r in rows) else "BLOCKED",scope="OLD_REFERENCE_ONLY_NOT_FULL_PASS",kind=kind,rows=rows,original_sources_unchanged=unchanged,
                unsupported_legacy_optimizations={"SdramRange/O2":"NOT_RUN: original script has fixed -O0 and no optimization API","DcmiReplaceTarget/O2":"NOT_RUN: original script has fixed -O0 and no optimization API"} if kind=="history" else {},
                runtime_binding=runtime,limitations=["Old reference is not a new typed product build","Temporary negative header actual dependency coverage is a superset/unknown unless explicitly captured","Historical archives without tool/package identity are observations only"],hardware="NOT_RUN")
    write_new(runner.root/("results/p4-"+kind+"-reference.json"),result);runner.close()
    try:seal(runner.root)
    except Exception as exc:
        result["status"]="BLOCKED";write_new(runner.root/"results/seal-blocked.json",dict(status="BLOCKED",reason=f"{type(exc).__name__}: {exc}"))
    return runner.root,result


def run_history_reference(repo,output,dependencies=(),*,timeout_ms=1800000):
    runner,runtime,products,driver,helper,bootstrap=_setup(repo,output,"history",dependencies)
    try:
        output_dir=runner.root/"legacy_output"
        command=[sys.executable,str(driver.root/DRIVERS[0]),str(runner.root/"trees"),str(output_dir)]
        row=_capture(runner,runtime,helper,bootstrap,command,driver.root,"old-history/native-two-variants-and-opts",timeout_ms)
        return _finish(runner,runtime,products,driver,[row],"history")
    finally:runner.close()


def run_usb_reference(repo,output,dependencies=(),variants=("main","candidate"),optimizations=("O0","O2"),profiles=("historical","current-layout"),*,timeout_ms=300000):
    if not set(variants)<=set(VARIANTS) or not set(optimizations)<={"O0","O2"} or not set(profiles)<={"historical","current-layout"}:raise IntegrityError("unsupported native old USB matrix")
    runner,runtime,products,driver,helper,bootstrap=_setup(repo,output,"usb",dependencies);rows=[]
    try:
        for profile in profiles:
            for optimization in optimizations:
                for variant in variants:
                    tree=products[variant].root;output_dir=runner.root/"legacy_output"/(profile+"-"+optimization+"-"+variant)
                    command=[sys.executable,str(tree/"Tests/UsbUvcDescriptors/run_tests.py"),"--optimization",optimization,"--dependency-profile",profile,"--output-dir",str(output_dir)]
                    row=_capture(runner,runtime,helper,bootstrap,command,tree,"old-usb/"+profile+"/"+variant+"/"+optimization,timeout_ms)
                    row.update(profile=profile,optimization=optimization,variant=variant,legacy_output=output_dir.relative_to(runner.root).as_posix());rows.append(row)
        return _finish(runner,runtime,products,driver,rows,"usb")
    finally:runner.close()
