"""真实 ST HAL 软件探针迁移；不执行旧 Runner，也不访问实板。"""
from __future__ import annotations

import argparse
import ast
import copy
import hashlib
import importlib.util
import os
import re
from pathlib import Path
import sys
import textwrap
import time

from ..hashes import IntegrityError, canonical_bytes, raw_sha256, strict_loads, structural_digest
from ..snapshot import materialize, verify_snapshot
from .qspi_mock import _git, _runner_bindings, product_input, PRODUCTION_REVISION, FIXTURE_REVISION, FIXTURE_ROOT, SCATTER_TEXT

PROFILES={
    "q11": {"script":"run_hal_link.py","fixture":"hal_link_test.c","entry":"Q1_LinkEntry","probes":["init_timeout"]},
    "q13": {"script":"run_q13_hal.py","fixture":"q13_hal_gate.c","entry":"Q1_LinkEntry","probes":["init_timeout","closed_gate"]},
    "q14": {"script":"run_q14_hal.py","fixture":"q14_hal_recovery.c","entry":"Q1_LinkEntry","probes":["init_timeout","recovery_stuck_controller"]},
    "h2": {"script":"h2/run_hal.py","fixture":"h2/h2_hal_test.c","entry":"H2_HalEntry","probes":["h2_receive"]},
}
FIXTURE_FILES=("hal_link_test.c","q13_hal_gate.c","q14_hal_recovery.c","h2/h2_hal_test.c","h2/h2.c","h2/h2.h","h2/bsp_qspi_h2.c")
HAL_SOURCES=tuple("Drivers/STM32H7xx_HAL_Driver/Src/stm32h7xx_hal_"+name+".c" for name in ("qspi","mdma","gpio"))


def _script(repo,name):
    return _git(repo,"show",FIXTURE_REVISION+":"+FIXTURE_ROOT+name)


def discover(repo: Path | str,profile: str,optimization: str) -> dict:
    if profile not in PROFILES or optimization not in {"O0","O2"}:
        raise IntegrityError("unknown real-HAL profile or implicit optimization")
    repo=Path(repo).resolve();spec=PROFILES[profile]
    files=list(FIXTURE_FILES)+["run_hal_link.py",spec["script"]]
    bindings=[{"path":FIXTURE_ROOT+p,"revision":FIXTURE_REVISION,"sha256":hashlib.sha256(_script(repo,p)).hexdigest()} for p in dict.fromkeys(files)]
    from ..model import CaseSpec,validate_record
    native={"init_timeout":("hal_link_test.c","Q1_HalTimeoutEntry"),"closed_gate":("q13_hal_gate.c","Q13_HalGateEntry"),
            "recovery_stuck_controller":("q14_hal_recovery.c","Q14_HalRecoveryEntry"),"h2_receive":("h2/h2_hal_test.c","H2_HalEntry")}
    cases=[]
    for probe in spec["probes"]:
        source,entry=native[probe];text=_script(repo,source).decode("utf-8")
        match=re.search(r"(?m)^int\s+"+re.escape(entry)+r"\s*\(",text)
        if match is None:raise IntegrityError("original HAL native probe entry cannot be located")
        case=CaseSpec(suite_id="QSPI-REAL-HAL",case_id=spec["script"]+"::"+probe,display_name=probe,test_revision=FIXTURE_REVISION,
            test_path=FIXTURE_ROOT+source,source_line=text[:match.start()].count("\n")+1,profile=profile,
            assertion_sources=[{"source_path":b["path"],"revision":b["revision"],"sha256":b["sha256"]} for b in bindings],
            required_capabilities=["ARMCC5","UNICORN_SYNTHETIC_MMIO","REAL_ST_HAL"],expected_terminal_marker="RETURN_0x01000000_R0_ZERO")
        validate_record("case_spec",case.to_dict())
        cases.append({"native_id":probe,"original_test_id":case.case_id,"display_name":probe,"case_spec":case.to_dict()})
    return {"schema_version":1,"profile":profile,"optimization":optimization,"legacy_optimization":"O2",
        "coverage_relation":"ORIGINAL_CONFIGURATION" if optimization=="O2" else "EXTENDED_COVERAGE_OLD_O0_NOT_RUN",
        "legacy_entry":FIXTURE_ROOT+spec["script"],"legacy_entry_executed":False,"entry":spec["entry"],
        "cases":cases,
        "original_source_bindings":bindings,"hardware":"NOT_RUN"}


def _io(node):
    return isinstance(node,ast.Expr) and isinstance(node.value,ast.Call) and (
        isinstance(node.value.func,ast.Name) and node.value.func.id=="print" or
        isinstance(node.value.func,ast.Attribute) and node.value.func.attr=="write_text")


def _assert_digest(nodes):
    assertions=[ast.dump(n,include_attributes=False) for node in nodes for n in ast.walk(node) if isinstance(n,ast.Assert)]
    return hashlib.sha256(canonical_bytes(assertions)).hexdigest()


def _helpers(original: Path,output: Path,profile: str) -> dict:
    """提取原仿真语句/断言；只移除终端打印及旧结果路径写入。"""
    base=(original/"run_hal_link.py").read_text(encoding="utf-8-sig");tree=ast.parse(base)
    start=next(i for i,n in enumerate(tree.body) if isinstance(n,ast.Assert))
    statements=[copy.deepcopy(n) for n in tree.body[start:] if not _io(n)]
    val=next(n for n in statements if isinstance(n,ast.FunctionDef) and n.name=="val")
    snippets={"init_timeout":(statements,"row")};parameterization=None
    if profile in {"q13","q14"}:
        script=(original/PROFILES[profile]["script"]).read_text(encoding="utf-8-sig");wrapper=ast.parse(script)
        replacement=next(n for n in ast.walk(wrapper) if isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute)
            and n.func.attr=="replace" and len(n.args)>=2 and isinstance(n.args[0],ast.Constant) and n.args[0].value=="'HAL_QSPI_Abort',")
        before=ast.literal_eval("["+replacement.args[0].value+"]")
        after=ast.literal_eval("["+ast.literal_eval(replacement.args[1])+"]")
        assertion=statements[0]
        listing=next(n for n in ast.walk(assertion) if isinstance(n,ast.List))
        expected=[ast.literal_eval(n) for n in listing.elts]
        index=expected.index(before[0]);expected[index:index+1]=after
        listing.elts=[ast.Constant(v) for v in expected]
        parameterization={"source":PROFILES[profile]["script"],"before_symbols":before,"after_symbols":after,
            "rule":"original literal symbol-list expansion; native/return-value assertions unchanged"}
        snippet=next(ast.literal_eval(n.args[1]) for n in ast.walk(wrapper) if isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute)
            and n.func.attr=="replace" and len(n.args)>=2 and isinstance(n.args[0],ast.Constant) and n.args[0].value=="assert row['pass_']")
        body=[n for n in ast.parse(snippet).body if not _io(n)]
        key=PROFILES[profile]["probes"][1];snippets[key]=([copy.deepcopy(val),*body],"gate" if profile=="q13" else "recovery")
    if profile=="h2":
        wrapper=ast.parse((original/PROFILES[profile]["script"]).read_text(encoding="utf-8-sig"))
        snippet=next(ast.literal_eval(n.value.right) for n in wrapper.body if isinstance(n,ast.Assign)
            and isinstance(n.value,ast.BinOp) and isinstance(n.value.op,ast.Add) and isinstance(n.value.right,ast.Constant))
        snippets={"h2_receive":([n for n in ast.parse(snippet).body if not _io(n)],"row")}
    header=("import struct\nfrom unicorn import Uc,UC_ARCH_ARM,UC_MODE_THUMB,UC_MODE_MCLASS\n"
            "from unicorn.arm_const import UC_ARM_REG_SP,UC_ARM_REG_LR,UC_ARM_REG_PC,UC_ARM_REG_R0\n")
    functions=[];hashes={}
    for name,(body,result_name) in snippets.items():
        rendered="\n".join(ast.unparse(n) for n in body)
        args="symbols,sections,row" if name in {"closed_gate","recovery_stuck_controller"} else "symbols,sections"
        source=f"def run_{name}({args}):\n"+textwrap.indent(rendered,"    ")+f"\n    return {result_name}\n"
        generated=ast.parse(source).body[0]
        if _assert_digest(body)!=_assert_digest(generated.body):raise IntegrityError("HAL probe assertion AST differs")
        hashes[name]=_assert_digest(body);functions.append(source)
    output.parent.mkdir(parents=True,exist_ok=True)
    with output.open("xb") as stream:stream.write((header+"\n\n".join(functions)).encode("utf-8"))
    return {"path":str(output),"sha256":raw_sha256(output),"assert_ast_sha256":hashes,
            "symbol_parameterization":parameterization,"probes":list(snippets),"scope":"Original native emulator/return assertions; no original compiler or top-level Runner execution"}


def prepare(repo: Path | str,workspace: Path | str,profile: str,optimization: str,*,product_snapshot=None,runtime=None) -> dict:
    repo,workspace=Path(repo).resolve(),Path(workspace).resolve();discovered=discover(repo,profile,optimization);spec=PROFILES[profile]
    workspace.mkdir(parents=True,exist_ok=False)
    product=product_input(repo,workspace,product_snapshot)
    original=materialize(repo,FIXTURE_REVISION,workspace/"legacy_original",paths=[FIXTURE_ROOT+p for p in dict.fromkeys((*FIXTURE_FILES,"run_hal_link.py",spec["script"]))])
    source_root=workspace/"legacy_work"/FIXTURE_ROOT;source_root.mkdir(parents=True)
    adapted=[];relocation=None
    for name in FIXTURE_FILES:
        data=(original.root/FIXTURE_ROOT/name).read_bytes();before=data
        if name=="h2/bsp_qspi_h2.c":
            token=b'#include "../../../CM7/BSP/bsp_qspi.c"'
            if data.count(token)!=1:raise IntegrityError("original H2 BSP include seam absent/ambiguous")
            relative=os.path.relpath(product.root/"CM7/BSP/QSPI/bsp_qspi.c",source_root/"h2").replace("\\","/")
            after=('#include "'+relative+'"').encode();data=data.replace(token,after)
            if data.replace(after,token)!=before:raise IntegrityError("non-mechanical HAL fixture adaptation")
            relocation={"source":name,"kind":"single_include_path_only","before":token.decode(),"after":after.decode(),
                        "before_sha256":hashlib.sha256(before).hexdigest(),"after_sha256":hashlib.sha256(data).hexdigest()}
        path=source_root/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data)
        adapted.append({"path":name,"sha256":raw_sha256(path)})
    helper=_helpers(original.root/FIXTURE_ROOT,workspace/"helpers/hal_probes.py",profile)
    flags=["--cpu","Cortex-M7.fp.sp","--c99","-DSTM32H747xx","-DCORE_CM7","-DUSE_HAL_DRIVER","--split_sections"]
    for relative in ["CM7/Core/Inc","CM7/BSP/QSPI","Common/Inc","Common/Framework/Inc","Common/IPC/Inc","Common/Media/Inc","Common/Runtime/Inc",
        "CM7/Platform/RTOS","CM7/Platform/Sync","CM7/Platform/Time","Drivers/STM32H7xx_HAL_Driver/Inc","Drivers/CMSIS/Include","Drivers/CMSIS/Device/ST/STM32H7xx/Include"]:
        flags += ["-I",str(product.root/relative)]
    flags += ["--preinclude",str(product.root/"CM7/BSP/QSPI/bsp_qspi_hal_config.h")]
    sources=([source_root/"h2/h2_hal_test.c",source_root/"h2/h2.c",source_root/"h2/bsp_qspi_h2.c"] if profile=="h2" else
             [source_root/spec["fixture"],product.root/"CM7/BSP/QSPI/bsp_qspi.c"])+[product.root/p for p in HAL_SOURCES]
    def logical(value):
        path=Path(str(value))
        for prefix,root in [("product",product.root),("tests/work",source_root)]:
            if path.is_absolute() and path.is_relative_to(root):return prefix+"/"+path.relative_to(root).as_posix()
        return str(value)
    configuration={"profile":profile,"optimization":optimization,"runtime_id":runtime['runtime_id'] if runtime else None,"product_snapshot":product.input_set_id,"fixture_snapshot":original.input_set_id,
        "sources":[{"logical_path":logical(p),"sha256":raw_sha256(p)} for p in sources],"logical_flags":[logical(f) for f in flags],
        "adapted_sources":adapted,"relocation":relocation,"helper":{"sha256":helper["sha256"],"assert_ast_sha256":helper["assert_ast_sha256"],"symbol_parameterization":helper["symbol_parameterization"]},
        "entry":spec["entry"],"cases":discovered["cases"],"scatter_sha256":hashlib.sha256(SCATTER_TEXT.encode()).hexdigest(),"runner_sources":_runner_bindings()}
    result={**discovered,"input_set_id":structural_digest("tir.qspi-hal-input",configuration),"configuration":configuration,
        "product_snapshot":product.to_dict(),"fixture_snapshot":original.to_dict(),"fixture_workspace":str(source_root),"sources":[str(p) for p in sources],
        "flags":flags,"helper":helper,"scatter_text":SCATTER_TEXT,"entry":spec["entry"],"runtime":runtime}
    (workspace/"prepared.json").write_bytes(canonical_bytes(result)+b"\n")
    verify_snapshot(product);verify_snapshot(original)
    return result


def emulate(axf: Path,request: dict) -> dict:
    from elftools.elf.elffile import ELFFile
    from unicorn.arm_const import UC_ARM_REG_PC,UC_ARM_REG_R0
    with axf.open("rb") as stream:
        elf=ELFFile(stream);symbols={s.name:s["st_value"] for s in elf.get_section_by_name(".symtab").iter_symbols()}
        sections=[(s["sh_addr"],s.data()) for s in elf.iter_sections() if s["sh_flags"]&2 and s["sh_type"]=="SHT_PROGBITS" and s["sh_size"]]
    spec=importlib.util.spec_from_file_location("tir_original_hal_probes",request["helper"]["path"])
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    native_uc=module.Uc;captured={}
    def new_cpu(*args,**kwargs):
        cpu=native_uc(*args,**kwargs);captured["cpu"]=cpu;return cpu
    module.Uc=new_cpu;rows=[];prior=None
    for case in request["cases"]:
        name=case["native_id"];raw=None;error=None;captured.clear()
        if name in {"closed_gate","recovery_stuck_controller"} and (prior is None or not prior.get("pass_")):
            rows.append({**case,"status":"NOT_RUN","reason":"original init_timeout precondition failed","terminal_marker_seen":False,"assertion_count":None,"assertion_count_kind":"NOT_RECORDED"});continue
        try:
            function=getattr(module,"run_"+name)
            raw=function(symbols,sections,prior) if name in {"closed_gate","recovery_stuck_controller"} else function(symbols,sections)
        except Exception as failure:
            error={"type":type(failure).__name__,"message":str(failure)}
            trace=failure.__traceback__;wanted="gate" if name=="closed_gate" else "recovery" if name=="recovery_stuck_controller" else "row"
            while trace:
                if trace.tb_frame.f_code.co_name=="run_"+name and wanted in trace.tb_frame.f_locals:
                    raw=trace.tb_frame.f_locals[wanted]
                trace=trace.tb_next
        cpu=captured.get("cpu");terminal=bool(cpu and cpu.reg_read(UC_ARM_REG_PC)==0x01000000)
        passed=bool(raw and raw.get("pass_",raw.get("pass",False)))
        status="FAIL" if error and error["type"]=="AssertionError" else "ERROR" if error else "PASS" if passed and terminal else "TIMEOUT" if not terminal else "FAIL"
        count=raw.get("assertions") if raw else None
        rows.append({**case,"status":status,"original_observation":raw,"error":error,"terminal_marker_seen":terminal,
            "return_value":cpu.reg_read(UC_ARM_REG_R0) if cpu else None,"assertion_count":count,
            "assertion_count_kind":"EXECUTED_COUNTER" if count is not None else "NOT_RECORDED"})
        if name=="init_timeout":prior=raw
    return {"schema_version":1,"profile":request["profile"],"optimization":request["optimization"],"cases":rows,
            "hardware":"NOT_RUN","status":"PASS" if all(r["status"]=="PASS" for r in rows) else "NEEDS_FIX"}


def run_prepared(runner,prepared: dict,*,dependencies=(),deadline_ms=300000) -> dict:
    """真实编译/链接与合成寄存器执行；调用者必须先完成阶段准入。"""
    from ..toolchain import ArmToolchain
    from ..planner import bind_build_plan
    from ..model import CaseResult,validate_record
    from ..evidence import RecordStore,freeze_build_spec
    from ..runtime_inputs import verify_runtime,worker_environment,comparison_files
    runtime=prepared.get('runtime')
    if not runtime:raise IntegrityError('runtime package bytes must be frozen before HAL Prepare')
    verify_runtime(runtime)
    configuration=prepared["configuration"];profile=prepared["profile"]
    if _runner_bindings()!=configuration["runner_sources"]:raise IntegrityError("real-HAL Runner changed after prepare")
    cell=f"qspi-hal/{profile}/candidate/{prepared['optimization']}"
    units=[structural_digest("tir.qspi-hal-unit",{"cell_id":cell,"source":s,"config":configuration}) for s in configuration["sources"]]
    link_id=structural_digest("tir.qspi-hal-link",{"cell_id":cell,"units":units,"entry":prepared["entry"]})
    build_ref=f"inputs/buildplans/{link_id}.json"
    unit_config=structural_digest("tir.qspi-hal-compile-config",{"optimization":prepared["optimization"],"flags":configuration["logical_flags"]})
    descriptors=[]
    for unit,source,binding in zip(units,prepared["sources"],configuration["sources"]):
        digest=raw_sha256(source)
        if digest!=binding["sha256"]:raise IntegrityError("real-HAL source changed before plan freeze")
        descriptors.append({"unit_id":unit,"kind":"COMPILE","source":{"logical_path":f"product/{digest}/{Path(source).name}","sha256":digest},"effective_config_digest":unit_config})
    definitions,links=bind_build_plan(descriptors,
        {link_id:units},cell_id=cell,input_set_id=prepared["input_set_id"],target="CM7_HOST_REAL_HAL",mode="COEX",entry=prepared["entry"],
        scatter_digest=configuration["scatter_sha256"],build_spec_ref=build_ref)
    build_digest=freeze_build_spec(runner.root,build_ref,{"schema_version":1,"expected_units":definitions,"expected_links":links,"configuration":configuration})
    attempt=runner.attempts.allocate(cell,prepared["input_set_id"],build_digest,units,[link_id],build_spec_ref=build_ref,
        expected_units=definitions,expected_links={link_id:links[0]["ordered_unit_inputs"]},expected_link_specs=links)
    folder=runner.root/"attempts"/attempt["attempt_id"];scatter=folder/"test.sct"
    with scatter.open("xb") as stream:stream.write(prepared["scatter_text"].encode("ascii"))
    deadline=time.monotonic_ns()+deadline_ms*1_000_000
    class Budget:
        log=runner.log;attempts=runner.attempts
        def spawn(self,*args,**kwargs):
            remaining=(deadline-time.monotonic_ns())//1_000_000
            if remaining<=0:raise TimeoutError("real-HAL total transaction deadline exhausted")
            kwargs["timeout_ms"]=min(kwargs.get("timeout_ms",remaining),remaining)
            return runner.processes.spawn(*args,**kwargs)
    tools=ArmToolchain(Budget(),runner.root,{"cell_id":cell,"input_set_id":prepared["input_set_id"],"attempt_id":attempt["attempt_id"],"expected_links":{link_id:units}})
    records=[]
    for index,(source,unit) in enumerate(zip(prepared["sources"],units)):
        record=tools.compile(source,folder/f"unit_{index:03d}.o",prepared["flags"],prepared["optimization"],unit)
        records.append(record)
        if record["status"]!="SUCCEEDED" or record["validation_status"]!="VALID":break
    linked=None;process=None;observations=None
    if len(records)==len(units) and all(r["status"]=="SUCCEEDED" for r in records):
        keep=[] if profile=="h2" else ["--keep=unit_000.o(i.Q1_HalTimeoutEntry)"]
        if profile=="q13":keep.append("--keep=unit_000.o(i.Q13_HalGateEntry)")
        if profile=="q14":keep.append("--keep=unit_000.o(i.Q14_HalRecoveryEntry)")
        linked=tools.link(records,folder/"real_hal.axf",keep,link_id,scatter,prepared["entry"])
    if linked and linked["status"]=="SUCCEEDED" and linked["validation_status"]=="VALID":
        copied=folder/"runner_source";source_root=Path(__file__).resolve().parents[2]
        for binding in configuration["runner_sources"]:
            path=source_root/binding["path"]
            if raw_sha256(path)!=binding["sha256"]:raise IntegrityError("real-HAL Runner changed before emulation")
            target=copied/binding["path"];target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(path.read_bytes())
        if raw_sha256(prepared["helper"]["path"])!=prepared["helper"]["sha256"]:raise IntegrityError("real-HAL observer helper changed")
        request=folder/"request.json";request.write_bytes(canonical_bytes({k:prepared[k] for k in ("profile","optimization","cases","helper")})+b"\n")
        output=folder/"observations.json"
        process=Budget().spawn([sys.executable,"-m","tir.adapters.qspi_hal","--axf",str(folder/"real_hal.axf"),"--request",str(request),"--output",str(output),"--optimization",prepared["optimization"]],copied,
            attempt_id=attempt["attempt_id"],role="EMULATE",timeout_ms=deadline_ms,
            environment={**worker_environment(runtime),"PYTHONPATH":os.pathsep.join([str(copied),runtime['pythonpath']]),"PYTHONIOENCODING":"utf-8"})
        if output.exists():observations=strict_loads(output.read_bytes())
    if observations and any(observations.get(k,{}).get('status')!='PASS' or
                            observations.get(k,{}).get('runtime_id')!=runtime['runtime_id']
                            for k in ('runtime_before','runtime_after')):
        raise IntegrityError('real-HAL worker runtime attestation missing or mismatched')
    verify_snapshot(prepared["product_snapshot"]);verify_snapshot(prepared["fixture_snapshot"])
    if _runner_bindings()!=configuration["runner_sources"]:raise IntegrityError("real-HAL Runner changed during transaction")
    if raw_sha256(prepared["helper"]["path"])!=prepared["helper"]["sha256"]:raise IntegrityError("real-HAL helper changed during transaction")
    for source in configuration["adapted_sources"]:
        if raw_sha256(Path(prepared["fixture_workspace"])/source["path"])!=source["sha256"]:raise IntegrityError("real-HAL fixture changed during transaction")
    verify_runtime(runtime)
    closure=runner.attempts.finish(attempt["attempt_id"])
    rows=observations["cases"] if observations else [{**c,"status":"NOT_RUN","reason":"compile/link/worker precondition failed"} for c in prepared["cases"]]
    if observations and ([r["native_id"] for r in rows]!=[c["native_id"] for c in prepared["cases"]] or observations["profile"]!=profile or observations["optimization"]!=prepared["optimization"]):
        raise IntegrityError("real-HAL probe identity or coverage mismatch")
    if process and (process["termination_reason"]!="EXITED" or not process["tree_reaped"] or process["validation_status"]!="VALID"
                    or process["exit_code"]!=(0 if observations and observations["status"]=="PASS" else 1)):
        rows=[{**row,"status":"INVALID","reason":"worker process not validated"} for row in rows]
    raw_refs=[]
    raw_refs.append(dict(**runtime['manifest'],kind='RUNTIME_INPUT_MANIFEST'))
    if observations:
        path=folder/"observations.json";raw_refs.append({"artifact_ref":path.relative_to(runner.root).as_posix(),"sha256":raw_sha256(path),"kind":"OBSERVATIONS"})
    for reference in ([process["stdout_artifact"],process["stderr_artifact"]] if process else []):
        raw_refs.append({"artifact_ref":reference["path"],"sha256":reference["sha256"],"kind":"PROCESS_LOG","bytes":reference["bytes"]})
    assertions=list(dict.fromkeys([PROFILES[profile]["fixture"],"hal_link_test.c","run_hal_link.py",PROFILES[profile]["script"]]+(["h2/h2.c","h2/h2.h"] if profile=="h2" else [])))
    for name in assertions:
        bound=tools._bind(Path(prepared["fixture_snapshot"]["root"])/FIXTURE_ROOT/name,"assertion_source")
        raw_refs.append({"artifact_ref":bound["artifact_ref"],"sha256":bound["sha256"],"kind":"ASSERTION_SOURCE","bytes":bound["bytes"],"logical_path":"tests/original/"+name})
    case_specs={}
    for case in prepared["cases"]:
        spec=copy.deepcopy(case["case_spec"])
        bound_sources=[]
        for original in spec["assertion_sources"]:
            source_path=original["source_path"]
            source=Path(prepared["fixture_snapshot"]["root"])/source_path
            if raw_sha256(source)!=original["sha256"]:
                raise IntegrityError("original HAL assertion source changed before publication")
            bound=tools._bind(source,"assertion_source")
            bound_sources.append({"source_path":source_path,"revision":original["revision"],
                "artifact_ref":bound["artifact_ref"],"sha256":bound["sha256"],"bytes":bound["bytes"]})
        spec["assertion_sources"]=bound_sources
        validate_record("case_spec",spec)
        case_specs[case["native_id"]]=spec
    store=RecordStore(runner.root);results=[]
    for row in rows:
        status=row["status"]
        case_spec=case_specs[row["native_id"]]
        source_binding={"test_source":"tests/original/"+case_spec["test_path"].removeprefix(FIXTURE_ROOT),
            "assertion_sources":["tests/original/"+name for name in assertions],"expected_terminal_marker":case_spec["expected_terminal_marker"]}
        core=CaseResult(cell_id=cell,case_id=row["original_test_id"],lifecycle="COMPLETED" if observations else "NOT_RUN",status=status,
            cause_stage="EMULATE" if process else "LINK" if linked else "COMPILE",assertion_count=row.get("assertion_count"),
            assertion_count_kind=row.get("assertion_count_kind","NOT_RECORDED"),terminal_marker_seen=row.get("terminal_marker_seen",False),
            first_failure=None if status=="PASS" else {"error":row.get("error"),"reason":row.get("reason"),"original_observation":row.get("original_observation")},
            raw_artifact_refs=raw_refs,compile_record_ids=[r["record_id"] for r in records],link_record_ids=[linked["record_id"]] if linked else [],process_ids=[process["process_id"]] if process else [])
        validate_record("result",core.to_dict())
        record={**core.to_dict(),"record_type":"CaseResult","record_id":structural_digest("tir.qspi-hal-case",{"attempt_id":attempt["attempt_id"],"native_id":row["native_id"]}),
            "suite_id":"QSPI-REAL-HAL","profile":profile,"optimization":prepared["optimization"],"attempt_id":attempt["attempt_id"],"input_set_id":prepared["input_set_id"],"runtime_id":runtime['runtime_id'],
            "native_case_id":row["native_id"],"source_binding":source_binding,"terminal_marker":source_binding["expected_terminal_marker"] if status=="PASS" else None,
            "case_spec":case_spec,"observations":row,"coverage_relation":prepared["coverage_relation"],"hardware":"NOT_RUN"}
        path=store.put(record);record["raw_artifact_refs"] += [{"artifact_ref":path,"sha256":raw_sha256(runner.root/path),"kind":"CASE_RESULT"}]
        record["evidence_root"]=str(runner.root);results.append(record)
    result={"schema_version":1,"profile":profile,"optimization":prepared["optimization"],"cases":results,"attempt_id":attempt["attempt_id"],
        "coverage_relation":prepared["coverage_relation"],"build_attempt_state":closure["state"],"runtime_id":runtime['runtime_id'],"runtime_binding":runtime,
        "status":"PASS" if closure["state"]=="SUCCEEDED" and all(r["status"]=="PASS" for r in results) else "NEEDS_FIX","hardware":"NOT_RUN"}
    proof_files=comparison_files(runtime);used={r['path'] for r in proof_files}
    def proof(path,logical,role):
        bound=tools._bind(path,"comparison_input");reference=bound["artifact_ref"]
        if reference in used:
            alias=folder/"comparison_aliases"/f"{len(proof_files):04d}.bin";alias.parent.mkdir(exist_ok=True)
            with alias.open("xb") as stream:stream.write(Path(path).read_bytes())
            if raw_sha256(alias)!=bound["sha256"]:raise IntegrityError("real-HAL comparison alias changed")
            reference=alias.relative_to(runner.root).as_posix()
        used.add(reference)
        proof_files.append({"path":reference,"logical_path":logical,"role":role,"bytes":bound["bytes"],"sha256":bound["sha256"]})
    test_sources={spec["test_path"].removeprefix(FIXTURE_ROOT) for spec in case_specs.values()}
    for name in assertions:
        proof(Path(prepared["fixture_snapshot"]["root"])/FIXTURE_ROOT/name,"tests/original/"+name,"TEST" if name in test_sources else "ASSERTION")
    for adapted in configuration["adapted_sources"]:
        proof(Path(prepared["fixture_workspace"])/adapted["path"],"adapters/working_fixture/"+adapted["path"],"ADAPTER")
    proof(Path(prepared["helper"]["path"]),"tests/generated/hal_probes.py","ASSERTION")
    for binding in configuration["runner_sources"]:
        proof(Path(__file__).resolve().parents[2]/binding["path"],"adapters/"+binding["path"],"ADAPTER")
    for name,path in tools.tools.items():proof(Path(path),"tools/"+name+".exe","TOOL")
    for library in linked.get("resolved_libraries",[]) if linked else []:
        path=Path(library.get("physical_path",library.get("path","")))
        if path.is_file():proof(path,"tools/libraries/"+library["sha256"]+"/"+path.name,"TOOL")
    config=folder/"comparison_configuration.json"
    config.write_bytes(canonical_bytes({k:configuration[k] for k in ("profile","optimization","logical_flags","entry","scatter_sha256","runtime_id")})+b"\n")
    proof(config,"tests/configuration.json","CONFIG")
    manifest=folder/"comparison_inputs.json"
    manifest.write_bytes(canonical_bytes({"schema_version":1,"files":proof_files,
        "cases":[{k:r[k] for k in ("suite_id","profile","case_id","optimization","source_binding")} for r in results]})+b"\n")
    result["comparison_binding"]={"root":str(runner.root),"manifest":{"artifact_ref":manifest.relative_to(runner.root).as_posix(),"sha256":raw_sha256(manifest)}}
    (folder/"case_results.json").write_bytes(canonical_bytes(result)+b"\n")
    return result


def main(argv=None):
    parser=argparse.ArgumentParser(description="Real HAL model executor; no hardware access")
    parser.add_argument("--axf",type=Path,required=True);parser.add_argument("--request",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True);parser.add_argument("--optimization",choices=("O0","O2"),required=True)
    args=parser.parse_args(argv);request=strict_loads(args.request.read_bytes())
    if request["optimization"]!=args.optimization:raise IntegrityError("real-HAL optimization metadata mismatch")
    if raw_sha256(request["helper"]["path"])!=request["helper"]["sha256"]:raise IntegrityError("real-HAL worker helper changed")
    from ..runtime_inputs import worker_attest
    before=worker_attest();result=emulate(args.axf,request)
    result['runtime_before']=before
    result['runtime_after']=worker_attest()
    with args.output.open("xb") as stream:stream.write(canonical_bytes(result)+b"\n")
    return 0 if result["status"]=="PASS" else 1


if __name__=="__main__":
    raise SystemExit(main())
