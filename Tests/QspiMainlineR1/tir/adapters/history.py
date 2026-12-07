"""FIFO/SDRAM/DCMI 原断言迁移的冻结输入、构建计划和独立执行器。

准备本模块不执行旧脚本；真正的编译必须交由统一 ArmToolchain。
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

from ..hashes import IntegrityError,canonical_bytes,raw_sha256,structural_digest
from ..snapshot import materialize,verify_snapshot,InputSnapshot
from .qspi_mock import _runner_bindings


BASE="ad559e33c7bb9985be1f5d968069dd32b50ab237"
INPUT="3f02925785c0dfda3fadbd155b01abcf46fd0e32"
EVIDENCE_REVISION="c2bbe8c4fdaa38b23e7044bc3427bd9d4e50618e"
SDRAM_NATIVE="Tests/QspiFlashQ1/Integration/evidence_closure_r1/legacy_all/baseline/O0/SdramRange/results.json"
VARIANTS={"main":BASE,"candidate":INPUT}
ROOTS=["CM7","Common","Board","Drivers","MDK-ARM","Middlewares","ThirdParty"]
NEGATIVES=[('64KiB window cannot fit stream',b'0x00010000UL'),('zero window rejected',b'0x00000000UL'),
           ('non power-of-two window rejected',b'0x00030000UL'),('window beyond chip rejected',b'0x08000000UL')]
MMAN=b'#define PROT_READ 1\n#define PROT_WRITE 2\n#define MAP_PRIVATE 1\n#define MAP_ANONYMOUS 2\n#define MAP_FIXED_NOREPLACE 4\nvoid *mmap(void *, unsigned, int, int, int, int);\n'
SCATTER='LR_TEST 0x08000000 0x100000 { ER_TEST 0x08000000 { .ANY (+RO) } RW_TEST 0x20000000 0x80000 { .ANY (+RW +ZI) } }\n'
ASSERTION_PATHS={
 "fifo":["Tests/MjpegSdramFifo/fifo_test.c","Tests/CameraMjpegStage03B/jpeg_fixture.inc"],
 "dcmi":["Tests/DcmiReplaceTarget/dcmi_test.c","Tests/DcmiReplaceTarget/run_tests.py"],
 "sdram":["Tests/SdramRange/run_tests.py","Tests/SdramRange/layout_probe.c","Tests/QspiMainlineR1/fixtures/sdram_assertions.py"],
}


def _git(repo,*args):
    repo=Path(repo).resolve();r=subprocess.run(["git","-c","safe.directory="+str(repo),*args],cwd=repo,capture_output=True)
    if r.returncode:raise IntegrityError(r.stderr.decode("utf-8",errors="replace"))
    return r.stdout


def _ast(repo,revision,path):
    raw=_git(repo,"show",revision+":"+path)
    return raw,ast.parse(raw.decode("utf-8").replace("\r\n","\n").replace("\r","\n"))


def _names(tree):
    names=[]
    for node in tree.body:
        if isinstance(node,ast.Assign) and any(isinstance(t,ast.Name) and t.id=="names" for t in node.targets):names=ast.literal_eval(node.value)
        elif isinstance(node,ast.AugAssign) and isinstance(node.target,ast.Name) and node.target.id=="names":names+=ast.literal_eval(node.value)
    return names


def _loop(tree,name):
    return next(n for n in ast.walk(tree) if isinstance(n,ast.For) and isinstance(n.target,ast.Tuple) and any(isinstance(t,ast.Name) and t.id==name for t in n.target.elts))


def discover(repo: Path | str) -> dict:
    """核对原 C、Python 条件和执行循环；重复显示名使用原 ordinal。"""
    dcmi_raw,dcmi_tree=_ast(repo,BASE,"Tests/DcmiReplaceTarget/run_tests.py")
    names=_names(dcmi_tree)
    if len(names)!=133:raise IntegrityError("DCMI original case selector count changed")
    current=ast.parse(Path(__file__).read_text(encoding="utf-8"))
    function=next(n for n in current.body if isinstance(n,ast.FunctionDef) and n.name=="dcmi_worker")
    if ast.dump(_loop(dcmi_tree,"id"),include_attributes=False)!=ast.dump(_loop(function,"id"),include_attributes=False):
        raise IntegrityError("DCMI original hardware observer/predicate changed")
    sdram_raw,sdram_tree=_ast(repo,BASE,"Tests/SdramRange/run_tests.py")
    fixture=Path(__file__).resolve().parents[2]/"fixtures/sdram_assertions.py"
    evaluate=next(n for n in ast.parse(fixture.read_text(encoding="utf-8")).body if isinstance(n,ast.FunctionDef) and n.name=="evaluate")
    start=next(n for n in sdram_tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Tuple) and any(isinstance(v,ast.Name) and v.id=="base" for v in t.elts) for t in n.targets))
    stop=next(n for n in sdram_tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=="header" for t in n.targets))
    selected=[n for n in sdram_tree.body if start.lineno<=n.lineno<stop.lineno]
    if [ast.dump(n,include_attributes=False) for n in selected]!=[ast.dump(n,include_attributes=False) for n in evaluate.body[:len(selected)]]:
        raise IntegrityError("SDRAM layout Python assertions changed")
    native_negative=_loop(sdram_tree,"label")
    original_check=next(n for n in ast.walk(native_negative) if isinstance(n,ast.Expr) and isinstance(n.value,ast.Call) and isinstance(n.value.func,ast.Name) and n.value.func.id=="check")
    adapted_check=next(n for n in ast.walk(evaluate.body[len(selected)]) if isinstance(n,ast.Expr) and isinstance(n.value,ast.Call) and isinstance(n.value.func,ast.Name) and n.value.func.id=="check")
    if ast.dump(original_check,include_attributes=False)!=ast.dump(adapted_check,include_attributes=False):raise IntegrityError("SDRAM negative compile predicate changed")
    fifo_raw=_git(repo,"show",BASE+":Tests/MjpegSdramFifo/fifo_test.c")
    native_sdram=_git(repo,"show",EVIDENCE_REVISION+":"+SDRAM_NATIVE)
    sdram_rows=json.loads(native_sdram)["cases"]
    if len(sdram_rows)!=26 or len({r["name"] for r in sdram_rows})!=26:raise IntegrityError("original SDRAM native case inventory changed")
    return dict(schema_version=1,coverage="NOT_RUN",hardware="NOT_RUN",original_runners_executed=False,
       fifo=dict(source_revision=BASE,source="Tests/MjpegSdramFifo/fifo_test.c",sha256=hashlib.sha256(fifo_raw).hexdigest(),
                 cases=[dict(case_id=i,display_name=f"FIFO-{i:02d}" if i<16 else "PAYLOAD-16") for i in range(1,17)],assertion_count_kind="NOT_RECORDED"),
       dcmi=dict(source_revision=BASE,entry_sha256=hashlib.sha256(dcmi_raw).hexdigest(),
                 cases=[dict(case_id=i,display_name=name) for i,name in enumerate(names)]),
       sdram=dict(source_revision=BASE,entry_sha256=hashlib.sha256(sdram_raw).hexdigest(),fixture_sha256=raw_sha256(fixture),
                  expected_observation_count=26,cases=[dict(case_id=i,display_name=r["name"],original_test_id=r["name"]) for i,r in enumerate(sdram_rows)],
                  native_inventory=dict(revision=EVIDENCE_REVISION,path=SDRAM_NATIVE,sha256=hashlib.sha256(native_sdram).hexdigest()),dynamic_case_ids="native check() append ordinal; names retained"))


def _include_flags(root,paths):
    flags=[]
    for value in paths:flags += ["-I",str(root/value)]
    return flags


def freeze_product(repo,workspace,variant):
    """每个 Run/variant 只物化一份只读产品和原始测试输入。"""
    if variant not in VARIANTS:raise IntegrityError("unknown history variant")
    repo=Path(repo).resolve()
    test_prefixes=["Tests/MjpegSdramFifo","Tests/SdramRange","Tests/DcmiReplaceTarget","Tests/CameraStreamState/stubs","Tests/CameraMjpegStage03B/jpeg_fixture.inc"]
    files=_git(repo,"ls-tree","-r","--name-only",BASE,*test_prefixes).decode().splitlines()
    overlays=[]
    for path in files:
        data=_git(repo,"show",BASE+":"+path)
        overlays.append(dict(target_path=path,source_revision=BASE,source_path=path,before_sha256=None,after_sha256=hashlib.sha256(data).hexdigest(),reason="Frozen original history assertion fixture only"))
    return materialize(repo,VARIANTS[variant],Path(workspace),paths=ROOTS,overlays=overlays)


def prepare(repo: Path | str,workspace: Path | str,variant: str,optimization: str,*,product_snapshot=None) -> dict:
    """冻结产品与原测试字节，产生显式构建单元；不执行任何编译。"""
    if variant not in VARIANTS or optimization not in {"O0","O2"}:raise IntegrityError("known variant and explicit optimization required")
    repo,workspace=Path(repo).resolve(),Path(workspace).resolve();workspace.mkdir(parents=True,exist_ok=False)
    mapping=discover(repo)
    product=product_snapshot or freeze_product(repo,workspace/"product",variant)
    if product.revision!=VARIANTS[variant]:raise IntegrityError("shared history snapshot revision mismatch")
    verify_snapshot(product)
    if raw_sha256(product.root/mapping["fifo"]["source"])!=mapping["fifo"]["sha256"]:raise IntegrityError("FIFO assertions changed")
    project=product.root/"MDK-ARM/h7_mac.uvprojx"
    include_project=_git(repo,"show",BASE+":MDK-ARM/h7_mac.uvprojx")
    target=next(t for t in ET.fromstring(include_project).findall("./Targets/Target") if t.findtext("TargetName")=="h7_mac_CM7")
    project_includes=[];observed_dirs=[]
    for value in target.findtext(".//Cads/VariousControls/IncludePath").split(";"):
        if not value:continue
        path=(project.parent/value.replace("\\","/")).resolve()
        if not path.is_relative_to(product.root):raise IntegrityError("Keil IncludePath outside snapshot")
        project_includes.append(path);observed_dirs.append(dict(path="product/"+path.relative_to(product.root).as_posix(),exists=path.is_dir()))
    project_includes.append(product.root/"CM7/ApplicationV3/Runtime")
    shared=[]
    for path in project_includes:shared += ["-I",str(path)]
    generated=workspace/"generated";generated.mkdir();(generated/"sys").mkdir()
    with (generated/"include_configuration.uvprojx").open("xb") as stream:stream.write(include_project)
    with (generated/"sys/mman.h").open("xb") as stream:stream.write(MMAN)
    fifo_source='#define main UnusedHostMain\n#include "fifo_test.c"\n#undef main\nvoid *mmap(void *address, unsigned size, int protection, int flags, int fd, int offset)\n{ (void)address; (void)size; (void)protection; (void)flags; (void)fd; (void)offset; return 0; }\nunsigned HistoryRun(unsigned id) { if (id < 15U) Run(id+1U); else PayloadCase(); return 0U; }\n'
    with (generated/"fifo_wrapper.c").open("xb") as stream:stream.write(fifo_source.encode("utf-8"))
    fifo_flags=["--cpu","Cortex-M7","--c99","--split_sections","-D__disable_irq=Test_FifoDisableIrq","-I",str(generated),"-I",str(product.root/"Tests/MjpegSdramFifo"),"-I",str(product.root/"Tests/MjpegSdramFifo/stubs"),*shared]
    _,sdram_tree=_ast(repo,BASE,"Tests/SdramRange/run_tests.py")
    sdram_loop=next(n for n in sdram_tree.body if isinstance(n,ast.For) and isinstance(n.target,ast.Name) and n.target.id=="d")
    sdram_paths=ast.literal_eval(sdram_loop.iter)
    sdram_flags=["--cpu","Cortex-M7","--c99",*_include_flags(product.root,sdram_paths),*shared]
    header=(product.root/"CM7/BSP/SDRAM/bsp_sdram.h").read_bytes();negatives=[]
    for ordinal,(label,value) in enumerate(NEGATIVES):
        scratch=generated/f"negative_{ordinal}";scratch.mkdir()
        data=header.replace(b"0x00400000UL",value)
        with (scratch/"bsp_sdram.h").open("xb") as stream:stream.write(data)
        negatives.append(dict(label=label,source=str(product.root/"Tests/SdramRange/layout_probe.c"),flags=["--cpu","Cortex-M7","--c99","-I",str(scratch),*sdram_flags[3:]],
              generated_header_sha256=hashlib.sha256(data).hexdigest(),original_header_sha256=hashlib.sha256(header).hexdigest(),
              transformation="original bytes.replace(0x00400000UL,value); do not repair missing literal",replacement=value.decode("ascii")))
    _,dcmi_tree=_ast(repo,BASE,"Tests/DcmiReplaceTarget/run_tests.py")
    dcmi_loop=next(n for n in dcmi_tree.body if isinstance(n,ast.For) and isinstance(n.target,ast.Name) and n.target.id=="inc")
    dcmi_flags=["--cpu","Cortex-M7","--c99","-DSTM32H747xx","-DCORE_CM7","-DUSE_HAL_DRIVER","--preinclude",str(product.root/"CM7/BSP/Camera/bsp_dcmi_hal_config.h"),*_include_flags(product.root,ast.literal_eval(dcmi_loop.iter))]
    components=dict(
      fifo=dict(sources=[str(generated/"fifo_wrapper.c")],flags=fifo_flags,entry="HistoryRun",scatter_text=SCATTER,cases=mapping["fifo"]["cases"],instruction_limit=100000000),
      sdram=dict(sources=[str(product.root/"Tests/SdramRange/layout_probe.c")],flags=sdram_flags,object_only=True,negative_compiles=negatives,expected_observation_count=26),
      dcmi=dict(sources=[str(product.root/"Tests/DcmiReplaceTarget/dcmi_test.c"),*[str(product.root/f"Drivers/STM32H7xx_HAL_Driver/Src/{name}.c") for name in ("stm32h7xx_hal_dcmi","stm32h7xx_hal_dma","stm32h7xx_hal_dma_ex","stm32h7xx_hal_gpio")]],
                flags=dcmi_flags,entry="Dcmi_TestRun",scatter_path=str(product.root/"Tests/DcmiReplaceTarget/test.sct"),link_flags=["--keep=*(.framework_init)"],cases=mapping["dcmi"]["cases"],instruction_limit=50000000))
    from ..case_specs import freeze_case
    fixture=Path(__file__).resolve().parents[2]/"fixtures/sdram_assertions.py"
    for component,paths in ASSERTION_PATHS.items():
        declarations=[]
        for path in paths:
            actual=fixture if path=="Tests/QspiMainlineR1/fixtures/sdram_assertions.py" else product.root/path
            sha=raw_sha256(actual)
            declarations.append(dict(source_path=path,revision="content-sha256:"+sha if actual==fixture else BASE,sha256=sha))
        primary=paths[0];source=(product.root/primary).read_bytes()
        for case in mapping[component]["cases"]:
            anchor=case["display_name"] if component=="sdram" else "Dcmi_TestRun" if component=="dcmi" else "PayloadCase" if case["case_id"]==16 else "Run"
            case["case_spec"]=freeze_case(suite_id="HISTORY-"+component.upper(),case_id=str(case.get("original_test_id",case["case_id"])),display_name=case["display_name"],test_revision=BASE,test_path=primary,source=source,assertion_sources=declarations,profile="original",anchor=anchor,locator="python-check" if component=="sdram" else "c-entry",capabilities=("ARMCC5","ELF_LAYOUT_OBJECT") if component=="sdram" else ("ARMCC5","UNICORN_SYNTHETIC_MMIO"),terminal_marker="ORIGINAL_HISTORY_CASE_COMPLETED")
    generated_bindings=[dict(path=p.relative_to(generated).as_posix(),sha256=raw_sha256(p),bytes=p.stat().st_size) for p in sorted(generated.rglob("*")) if p.is_file()]
    identity=dict(variant=variant,optimization=optimization,product_snapshot=product.input_set_id,mapping=mapping,generated_sources=generated_bindings,
                  include_configuration=dict(revision=BASE,path="MDK-ARM/h7_mac.uvprojx",sha256=hashlib.sha256(include_project).hexdigest()),
                  runner_sources=_runner_bindings(),project_include_observations=observed_dirs)
    result=dict(variant=variant,optimization=optimization,mapping=mapping,configuration=identity,input_set_id=structural_digest("tir.history-input",identity),
                product_snapshot=product.to_dict(),components=components,generated_root=str(generated),assertion_fixture=str(Path(__file__).resolve().parents[2]/"fixtures/sdram_assertions.py"),coverage="NOT_RUN",hardware="NOT_RUN")
    with (workspace/"prepared.json").open("xb") as stream:stream.write(canonical_bytes(result)+b"\n")
    verify_snapshot(product)
    return result


def build_component(runner,prepared,component,*,dependencies=(),deadline_ms=300000):
    """真实编译、原条件检查及证据归档；失败编译与断言失败分别记录。"""
    from ..toolchain import ArmToolchain
    from ..evidence import RecordStore,freeze_build_spec
    from ..model import CaseResult,ExpectedUnit,validate_record
    from ..planner import bind_build_plan,validate_build_plan
    from ..runtime_inputs import verify_runtime,worker_environment
    runtime=prepared.get("runtime_ref")
    if runtime is None:raise IntegrityError("history runtime inputs are not bound")
    verify_runtime(runtime)
    if component not in prepared["components"]:raise IntegrityError("unknown history component")
    if _runner_bindings()!=prepared["configuration"]["runner_sources"]:raise IntegrityError("history Runner changed after Prepare")
    spec=prepared["components"][component];product=Path(prepared["product_snapshot"]["root"])
    generated=Path(prepared["generated_root"]);fixture=Path(prepared["assertion_fixture"])
    if raw_sha256(fixture)!=prepared["mapping"]["sdram"]["fixture_sha256"]:raise IntegrityError("original SDRAM migrated assertion changed")
    def logical(path):
        path=Path(path).resolve()
        if path.is_relative_to(product):return "product/"+path.relative_to(product).as_posix()
        if path.is_relative_to(generated):return "tests/generated/"+path.relative_to(generated).as_posix()
        raise IntegrityError("history source/config path outside frozen roots")
    def config_identity(flags):
        result=[];path_argument=False
        for value in flags:
            if path_argument:result.append(logical(value));path_argument=False
            else:result.append(value);path_argument=value in {"-I","--preinclude"}
        if path_argument:raise IntegrityError("incomplete history path flag")
        return structural_digest("tir.history-unit-config",dict(flags=result,optimization=prepared["optimization"]))
    cell_id=f"history-{component}/original/{prepared['variant']}/{prepared['optimization']}"
    definitions=[dict(source=Path(path),flags=spec["flags"],purpose="primary") for path in spec["sources"]]
    if component=="sdram":
        definitions += [dict(source=Path(item["source"]),flags=item["flags"],purpose="negative-"+str(i),negative=item) for i,item in enumerate(spec["negative_compiles"])]
    descriptors=[]
    for item in definitions:
        source=item["source"];sha=raw_sha256(source)
        item["unit_id"]=structural_digest("tir.history-unit",dict(cell_id=cell_id,source=logical(source),purpose=item["purpose"],input_set_id=prepared["input_set_id"]))
        descriptors.append(dict(unit_id=item["unit_id"],kind="COMPILE",source=dict(logical_path=f"product/{sha}/{source.name}",sha256=sha),effective_config_digest=config_identity(item["flags"])))
    link_id=structural_digest("tir.history-link",dict(cell_id=cell_id,units=[d["unit_id"] for d in descriptors]))
    build_ref=f"inputs/buildplans/{link_id}.json"
    no_link=component=="sdram"
    if no_link:
        reason="Original SDRAM fixture observes g_layout from a relocatable object and negative compile exit codes; no image/execution claim"
        full_units=[ExpectedUnit(unit_id=d["unit_id"],cell_id=cell_id,input_set_id=prepared["input_set_id"],target="SDRAM-OBJECT",mode=prepared["optimization"],kind="COMPILE",source=d["source"],effective_config_digest=d["effective_config_digest"],project_origin=None,build_spec_ref=build_ref,expected_outputs=[dict(role="object",logical_path=f"artifacts/objects/{d['unit_id']}.o")],required_auxiliary_steps=[],expected_link_memberships=[],provenance_ref=None).to_dict() for d in descriptors]
        full_links=[];validate_build_plan(full_units,full_links,link_required=False,no_link_reason=reason)
    else:
        reason=None
        scatter_sha=hashlib.sha256(spec["scatter_text"].encode()).hexdigest() if "scatter_text" in spec else raw_sha256(Path(spec["scatter_path"]))
        full_units,full_links=bind_build_plan(descriptors,{link_id:[d["unit_id"] for d in descriptors]},cell_id=cell_id,input_set_id=prepared["input_set_id"],target="HISTORY-"+component.upper(),mode=prepared["optimization"],entry=spec["entry"],scatter_digest=scatter_sha,build_spec_ref=build_ref)
    expected={row["expected_link_id"]:row["ordered_unit_inputs"] for row in full_links}
    digest=freeze_build_spec(runner.root,build_ref,dict(expected_units=full_units,expected_links=full_links,configuration=prepared["configuration"],component=component,original_pipeline=spec,no_link_reason=reason))
    attempt=runner.attempts.allocate(cell_id,prepared["input_set_id"],digest,[d["unit_id"] for d in descriptors],[l["expected_link_id"] for l in full_links],build_spec_ref=build_ref,expected_units=full_units,expected_links=expected,expected_link_specs=full_links)
    folder=runner.root/"attempts"/attempt["attempt_id"];end=time.monotonic_ns()+deadline_ms*1_000_000
    class DeadlineManager:
        log=runner.log
        attempts=runner.attempts
        def spawn(self,*args,**kwargs):
            remaining=(end-time.monotonic_ns())//1_000_000
            if remaining<=0:raise TimeoutError("history Cell deadline exhausted before launch")
            kwargs["timeout_ms"]=min(kwargs.get("timeout_ms",remaining),remaining)
            return runner.processes.spawn(*args,**kwargs)
    tools=ArmToolchain(DeadlineManager(),runner.root,dict(cell_id=cell_id,input_set_id=prepared["input_set_id"],attempt_id=attempt["attempt_id"],expected_links={k:[v["expected_unit_id"] for v in row] for k,row in expected.items()}))
    with (folder/"toolchain_identity.json").open("xb") as stream:stream.write(canonical_bytes(tools.identify())+b"\n")
    compiled=[];linked=None;process=None;observations=None;blocked_by=[];stage=None;negative_results=[]
    for i,item in enumerate(definitions):
        record=tools.compile(item["source"],folder/f"unit_{i:03d}.o",item["flags"],prepared["optimization"],item["unit_id"]);compiled.append(record)
        if item["purpose"].startswith("negative-"):
            output=b"".join((runner.root/ref["artifact_ref"]).read_bytes() for ref in record["count_evidence_refs"]).decode(errors="replace")
            negative_results.append([item["negative"]["label"],dict(returncode=record["exit_code"],output=output,process_id=record["process_id"],record_id=record["record_id"])])
            if record["validation_status"]!="VALID":blocked_by.append(record["record_id"]);stage="COMPILE_INVALID";break
        elif record["status"]!="SUCCEEDED" or record["validation_status"]!="VALID":blocked_by=[record["record_id"]];stage="COMPILE";break
    image=folder/"history.axf"
    if not no_link and not blocked_by and len(compiled)==len(definitions):
        if "scatter_text" in spec:
            scatter=folder/"test.sct"
            with scatter.open("xb") as stream:stream.write(spec["scatter_text"].encode())
        else:scatter=Path(spec["scatter_path"])
        linked=tools.link(compiled,image,spec.get("link_flags",[]),link_id,scatter,spec["entry"])
        if linked["status"]!="SUCCEEDED" or linked["validation_status"]!="VALID":blocked_by=[linked["record_id"]];stage="LINK"
    if not blocked_by and len(compiled)==len(definitions):
        copied=folder/"runner_source";source_root=Path(__file__).resolve().parents[2]
        if _runner_bindings()!=prepared["configuration"]["runner_sources"]:raise IntegrityError("history Runner changed before assertions")
        for binding in prepared["configuration"]["runner_sources"]:
            data=(source_root/binding["path"]).read_bytes()
            if hashlib.sha256(data).hexdigest()!=binding["sha256"]:raise IntegrityError("history Runner snapshot changed")
            destination=copied/binding["path"];destination.parent.mkdir(parents=True,exist_ok=True)
            with destination.open("xb") as stream:stream.write(data)
        fixture_copy=copied/"fixtures/sdram_assertions.py";fixture_copy.parent.mkdir(parents=True,exist_ok=True)
        with fixture_copy.open("xb") as stream:stream.write(fixture.read_bytes())
        request=folder/"request.json";output=folder/"observations.json"
        with request.open("xb") as stream:stream.write(canonical_bytes(dict(optimization=prepared["optimization"],negative_results=negative_results,assertion_fixture=str(fixture_copy)))+b"\n")
        remaining=(end-time.monotonic_ns())//1_000_000
        if remaining>0:
            process=runner.processes.spawn([sys.executable,"-m","tir.adapters.history","--component",component,"--image",str(folder/"unit_000.o" if no_link else image),"--request",str(request),"--output",str(output),"--optimization",prepared["optimization"]],copied,attempt_id=attempt["attempt_id"],role="ASSERTIONS",timeout_ms=remaining,environment={**worker_environment(runtime),"PYTHONPATH":os.pathsep.join([str(copied),runtime["pythonpath"]]),"PYTHONIOENCODING":"utf-8"})
            if output.is_file():observations=json.loads(output.read_bytes())
        else:stage="CELL_DEADLINE"
    snap=prepared["product_snapshot"];verify_snapshot(InputSnapshot(Path(snap["root"]),snap["revision"],snap["input_set_id"],tuple(snap["files"])))
    for item in prepared["configuration"]["generated_sources"]:
        if raw_sha256(generated/item["path"])!=item["sha256"]:raise IntegrityError("history generated input changed during run")
    closure=runner.attempts.finish(attempt["attempt_id"]);store=RecordStore(runner.root)
    refs=[dict(**runtime["manifest"],kind="RUNTIME_INPUT_MANIFEST")]
    runtime_valid=not observations or all(observations.get(k,{}).get("status")=="PASS" and observations[k].get("runtime_id")==runtime["runtime_id"] for k in ("runtime_before","runtime_after"))
    if observations:refs.append(dict(artifact_ref=output.relative_to(runner.root).as_posix(),sha256=raw_sha256(output),bytes=output.stat().st_size,kind="OBSERVATIONS"))
    for record in compiled+([linked] if linked else []):
        for ref in record["count_evidence_refs"]:refs.append(dict(artifact_ref=ref.get("artifact_ref",ref.get("path")),sha256=ref["sha256"],bytes=ref["bytes"],kind="PROCESS_LOG"))
    if process:
        for ref in (process["stdout_artifact"],process["stderr_artifact"]):refs.append(dict(artifact_ref=ref["path"],sha256=ref["sha256"],bytes=ref["bytes"],kind="PROCESS_LOG"))
    source_paths=ASSERTION_PATHS[component];logical_sources=[];published_sources={}
    for path in source_paths:
        migrated=path=="Tests/QspiMainlineR1/fixtures/sdram_assertions.py"
        bound=tools._bind(fixture if migrated else product/path,"assertion_source");published_sources[path]=bound
        alias="tests/migrated/sdram_assertions.py" if migrated else "tests/original/"+path.removeprefix("Tests/");logical_sources.append(alias)
        refs.append(dict(artifact_ref=bound["artifact_ref"],sha256=bound["sha256"],bytes=bound["bytes"],kind="ASSERTION_SOURCE",logical_path=alias))
    source_binding=dict(test_source=logical_sources[0],assertion_sources=logical_sources,expected_terminal_marker="ORIGINAL_HISTORY_CASE_COMPLETED")
    cases=prepared["mapping"][component]["cases"];index={r["case_id"]:r for r in observations["cases"]} if observations else {}
    if observations and (len(index)!=len(cases) or len(observations["cases"])!=len(cases) or set(index)!={r["case_id"] for r in cases}):raise IntegrityError("original history IDs missing/duplicated")
    rows=[]
    from ..case_specs import publish_case
    for case in cases:
        value=index.get(case["case_id"]);status=value["status"] if value else "NOT_RUN" if process is None else "ERROR"
        if value and not runtime_valid:status="INVALID"
        if value and (process["termination_reason"]!="EXITED" or not process["tree_reaped"] or process["exit_code"]!=(0 if observations["status"]=="PASS" else 1)):status="INVALID"
        native_id=str(case.get("original_test_id",case["case_id"]))
        core=CaseResult(cell_id=cell_id,case_id=native_id,lifecycle="NOT_RUN" if status=="NOT_RUN" else "INCOMPLETE" if status=="TIMEOUT" else "COMPLETED" if value else "UNKNOWN",status=status,cause_stage=stage or ("INSTRUCTION_BUDGET" if status=="TIMEOUT" else "ASSERTIONS"),assertion_count=value.get("assertion_count") if value else None,assertion_count_kind=value.get("assertion_count_kind","NOT_RECORDED") if value else "NOT_RECORDED",first_failure=None if status=="PASS" else dict(error=value.get("error") if value else None,failure=value.get("failure") if value else None,blocking_stage=stage,execution_termination=value.get("execution_termination") if value else None),exit_observation=dict(process_exit_code=process["exit_code"] if process else None),terminal_marker_seen=status=="PASS",raw_artifact_refs=tuple(refs),compile_record_ids=tuple(r["record_id"] for r in compiled),link_record_ids=(linked["record_id"],) if linked else (),process_ids=(process["process_id"],) if process else ())
        validate_record("result",core.to_dict())
        record=dict(**core.to_dict(),record_type="CaseResult",record_id=structural_digest("tir.history-case",dict(attempt_id=attempt["attempt_id"],case_id=native_id)),suite_id="HISTORY-"+component.upper(),profile="original",optimization=prepared["optimization"],variant=prepared["variant"],attempt_id=attempt["attempt_id"],input_set_id=prepared["input_set_id"],native_case_id=case["case_id"],display_name=case["display_name"],source_revision=BASE,source_binding=source_binding,case_spec=publish_case(case["case_spec"],published_sources,runner.root),terminal_marker=source_binding["expected_terminal_marker"] if status=="PASS" else None,observations=value,blocked_by=blocked_by,runtime_id=runtime["runtime_id"],runtime_validation="VALID" if runtime_valid else "INVALID",hardware="NOT_RUN")
        path=store.put(record);record["raw_artifact_refs"]=[*record["raw_artifact_refs"],dict(artifact_ref=path,sha256=raw_sha256(runner.root/path),kind="CASE_RESULT")];record["evidence_root"]=str(runner.root);rows.append(record)
    from .comparison import bind_inputs
    assertions=[(fixture if path=="Tests/QspiMainlineR1/fixtures/sdram_assertions.py" else product/path,logical_sources[i]) for i,path in enumerate(source_paths)]
    proof_config=dict(component=component,optimization=prepared["optimization"],unit_configurations=[config_identity(d["flags"]) for d in definitions],
                      original_cases=cases,include_configuration=prepared["configuration"]["include_configuration"],entry=spec.get("entry"),scatter_sha256=None if no_link else scatter_sha)
    proof=bind_inputs(tools,folder,rows,assertions=assertions,runner_sources=prepared["configuration"]["runner_sources"],source_root=Path(__file__).resolve().parents[2],configuration=proof_config,
                      extra_assertions=[(generated/item["path"],"tests/generated/"+item["path"]) for item in prepared["configuration"]["generated_sources"]],linked=linked,runtime_ref=runtime)
    verify_runtime(runtime)
    return dict(component=component,variant=prepared["variant"],profile="original",optimization=prepared["optimization"],attempt_id=attempt["attempt_id"],cases=len(rows),passed=sum(r["status"]=="PASS" for r in rows),failures=sum(r["status"]=="FAIL" for r in rows),timeouts=sum(r["status"]=="TIMEOUT" for r in rows),errors=sum(r["status"] in {"ERROR","INVALID"} for r in rows),not_run=sum(r["status"]=="NOT_RUN" for r in rows),results=rows,comparison_binding=proof,runtime_id=runtime["runtime_id"],runtime_binding=runtime,build_attempt_state=closure["state"],expected_negative_compiles=negative_results,no_link_reason=reason,status="PASS" if all(r["status"]=="PASS" for r in rows) else "NEEDS_FIX",hardware="NOT_RUN")


def _image(path):
    from elftools.elf.elffile import ELFFile
    with path.open("rb") as stream:
        e=ELFFile(stream);entry=e.header["e_entry"]
        syms={s.name:s["st_value"] for s in e.get_section_by_name(".symtab").iter_symbols()}
        sections=[(s["sh_addr"],s.data()) for s in e.iter_sections() if s["sh_flags"]&2 and s["sh_type"]=="SHT_PROGBITS" and s["sh_size"]]
    return entry,syms,sections


def fifo_worker(image):
    from unicorn import Uc,UC_ARCH_ARM,UC_MODE_THUMB,UC_MODE_MCLASS,UC_HOOK_CODE
    from unicorn.arm_const import UC_ARM_REG_SP,UC_ARM_REG_LR,UC_ARM_REG_R0,UC_ARM_REG_R2,UC_ARM_REG_PC
    _,syms,sections=_image(image);cases=[]
    assert_symbol='__aeabi_assert' if '__aeabi_assert' in syms else 'abort'
    for case in range(16):
        u=Uc(UC_ARCH_ARM,UC_MODE_THUMB|UC_MODE_MCLASS)
        for addr,size in ((0x08000000,0x100000),(0x20000000,0x80000),(0xD0000000,0x1000000),(0x01000000,0x1000)):u.mem_map(addr,size)
        for addr,data in sections:u.mem_write(addr,data)
        failure={}
        def check(machine,address,size,context):
            if address==(syms[assert_symbol]&~1):
                if assert_symbol=='__aeabi_assert':
                    ptr=machine.reg_read(UC_ARM_REG_R0)
                    failure.update(line=machine.reg_read(UC_ARM_REG_R2),expression=bytes(machine.mem_read(ptr,300)).split(b'\0')[0].decode())
                else:failure.update(line=None,expression='ARMCC optimized standard assert reached abort')
                machine.emu_stop()
        u.hook_add(UC_HOOK_CODE,check,begin=syms[assert_symbol]&~1,end=syms[assert_symbol]&~1)
        u.reg_write(UC_ARM_REG_SP,0x2007fff0);u.reg_write(UC_ARM_REG_LR,0x01000001);u.reg_write(UC_ARM_REG_R0,case)
        error=None
        try:u.emu_start(syms['HistoryRun']|1,0x01000000,count=100000000)
        except Exception as exc:error=str(exc)
        pc=u.reg_read(UC_ARM_REG_PC);marker=pc==0x01000000
        passed=not error and not failure and marker
        exhausted=not error and not failure and not marker
        cases.append(dict(case_id=case+1,status='PASS' if passed else 'ERROR' if error else 'TIMEOUT' if exhausted else 'FAIL',original_pass_predicate=passed,legacy_status='PASS' if passed else 'FAIL',
                          failure=failure,error=error,assertion_count=None,assertion_count_kind='NOT_RECORDED',terminal_marker_seen=marker,
                          execution_termination='INSTRUCTION_BUDGET_EXHAUSTED' if exhausted else 'EXCEPTION' if error else 'ASSERTION_HOOK' if failure else 'RETURN_MARKER',
                          pc=pc,instruction_limit=100000000,instruction_budget_exhausted=exhausted))
    return dict(cases=cases,status='PASS' if all(r['status']=='PASS' for r in cases) else 'NEEDS_FIX',hardware='NOT_RUN')


def sdram_worker(object_file,negative_results,fixture):
    from elftools.elf.elffile import ELFFile
    with object_file.open('rb') as stream:
        e=ELFFile(stream);symbol=e.get_section_by_name('.symtab').get_symbol_by_name('g_layout')[0]
        section=e.get_section(symbol['st_shndx']);offset=symbol['st_value']-section['sh_addr']
        data=struct.unpack('<10I',section.data()[offset:offset+40])
    spec=importlib.util.spec_from_file_location('tir_original_sdram_assertions',fixture)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    result=module.evaluate(data,negative_results)
    for i,row in enumerate(result['cases']):row.update(case_id=i,status='PASS' if row['pass'] else 'FAIL',assertion_count=None,assertion_count_kind='NOT_RECORDED')
    result.update(status='PASS' if all(r['pass'] for r in result['cases']) else 'NEEDS_FIX',hardware='NOT_RUN')
    return result


def dcmi_worker(image):
    from unicorn import Uc,UC_ARCH_ARM,UC_MODE_THUMB,UC_MODE_MCLASS,UC_HOOK_MEM_READ,UC_HOOK_MEM_WRITE
    from unicorn.arm_const import UC_ARM_REG_SP,UC_ARM_REG_LR,UC_ARM_REG_R0,UC_ARM_REG_PC
    entry,symbols,sections=_image(image)
    names=['未初始化拒绝调用', '初始化不自动采集', '参数边界和对齐', 'ISR拒绝启动/停止', '关中断拒绝启动/停止', '空闲Stop', '清理旧事件和硬件挂起', 'Active重复Start拒绝', 'DMA完成尚无Frame', '正常Snapshot完成', '连续两帧和ERR/OVR重启', '同步错先通知再Stop', '溢出先通知再Stop', '错误和Frame同时到达', '真实DMA TE错误', '纯FIFO错误回调', '过滤其他句柄回调', '早到Frame拒绝', 'Start HAL_ERROR', 'Start HAL_BUSY', 'Start HAL_TIMEOUT', 'Abort无回调仍能Stop恢复', 'HAL Stop虚假成功仍核对DMA', 'HAL Stop超时但恢复硬件', 'HAL Stop错误但恢复硬件', 'DMA无法停下时超时并阻止Start', '恢复DMA DeInit失败', '恢复DMA Init失败', '恢复DCMI DeInit失败', '恢复DCMI Init失败', 'ABORT+Lock遗留恢复', 'Stop后迟到回调丢弃', 'NULL Take不消费', '读清期间完成IRQ延后交付', '读清期间新错误不丢失', 'PRIMASK=1保持及中断延后', '未处理硬件错误覆盖FRAME', 'Stop保留已完成事件', '控制接口重入BUSY', '真实异步Abort完成IRQ', '遗留DCMI Lock停止恢复', 'Stop等待Tick回绕', '新Start清除旧完成', '读出错误后Frame仍不变成功', '非法Start不清事件', '重复Stop不产生完成事件', 'Snapshot: Normal Stop', 'Snapshot: DMA stuck', 'Snapshot: DMA DeInit error', 'Snapshot: DMA Init error', 'Snapshot: DCMI DeInit error', 'Snapshot: DCMI Init error', 'Snapshot: HAL Stop timeout', 'Snapshot: HAL Stop IO error', 'Continuous: Normal Stop', 'Continuous: DMA stuck', 'Continuous: DMA DeInit error', 'Continuous: DMA Init error', 'Continuous: DCMI DeInit error', 'Continuous: DCMI Init error', 'Continuous: HAL Stop timeout', 'Continuous: HAL Stop IO error', 'No events', 'TC only', 'FRAME only', 'M0 TC then FRAME', 'FRAME then M0 TC', 'M1 TC then FRAME', 'FRAME then M1 TC', 'M0 invalid CT', 'M1 invalid CT', 'Invalid target', 'DCMI error blocks pairing', 'DMA error blocks pairing', 'Duplicate TC', 'Duplicate FRAME', 'CT switched before pair', '20 alternating pairs', 'Fault gate', 'Snapshot gate', 'Start resets pairing', 'Error does not rearm FRAME', 'M0 success', 'M1 success', 'NULL buffer', 'Unaligned buffer', 'Invalid target', 'No callback grant', 'Wrong mode', 'Not RUNNING', 'Wrong completed target', 'DMA disabled', 'Not DBM', 'Target active', 'Insufficient pre margin', 'NDTR exceeds frame', 'Address overflow', 'Partial overlap', 'Same active buffer', 'HAL ERROR', 'HAL BUSY', 'HAL TIMEOUT', 'Write ignored', 'CT changes during write', 'NDTR reloads', 'Post margin missed', 'DMA stops during write', 'DBM clears during write', 'New DCMI error', 'New DMA error', 'New TC pending', 'Second replacement rejected', 'PRIMASK preserved', 'Normal NDTR decrement', 'Pre DCMI error', 'Pre DMA error', 'Pre TC pending', 'FRAME-M0 callback replacement', 'M1-FRAME callback replacement', 'M0: same old address rejected', 'M0: old range forward overlap rejected', 'M0: old range backward overlap rejected', 'M0: old end adjacency allowed', 'M0: old start adjacency allowed', 'M0: old range overflow fault', 'M0: overlap restores PRIMASK=1', 'M1: same old address rejected', 'M1: old range forward overlap rejected', 'M1: old range backward overlap rejected', 'M1: old end adjacency allowed', 'M1: old start adjacency allowed', 'M1: old range overflow fault', 'M1: overlap restores PRIMASK=1']
    fields=['fail_line', 'checks', 'dma_init', 'dcmi_init', 'dma_deinit', 'nvic_enabled', 'nvic_cleared', 'dma_callback', 'dcmi_callback', 'dma_cr', 'dcmi_cr', 'request', 'ready', 'result', 'event_flags', 'dcmi_error', 'dma_error', 'stop_required', 'primask', 'active', 'start_calls', 'stop_calls']
    rows=[]
    for id,name in enumerate(names):
     u=Uc(UC_ARCH_ARM,UC_MODE_THUMB|UC_MODE_MCLASS)
     for a,n in [(0x08000000,0x100000),(0x20000000,0x40000),(0x01000000,0x1000),(0x40020000,0x10000),(0x48020000,0x1000),(0x58020000,0x10000),(0x5C001000,0x1000),(0xE0000000,0x10000),(0xD0000000,0x10000)]:u.mem_map(a,n)
     for a,d in sections:u.mem_write(a,d)
     access={'sdram':0,'started':False,'model_error':None}
     def word(address):return struct.unpack('<I',u.mem_read(address,4))[0]
     def put(address,value):u.mem_write(address,struct.pack('<I',value&0xFFFFFFFF))
     def memory(uc,kind,address,size,value,data):
      if 0xD0000000<=address<0xD0010000:access['sdram']+=1
      if kind==16 and address==0x48020010:put(address,word(0x48020008)&word(0x4802000C))
      if kind==16 and address==0x40020010 and word(symbols['g_stuck_stream']):put(address,word(address)|1)
      if kind==17:
       if address==0x40020008:put(0x40020000,word(0x40020000)&~value)
       if address==0x48020014:
        put(0x48020008,word(0x48020008)&~value);put(0x48020010,word(0x48020010)&~value)
       if address==0x40020010 and value&1:access['started']=True
    
     u.hook_add(UC_HOOK_MEM_READ|UC_HOOK_MEM_WRITE,memory)
     u.reg_write(UC_ARM_REG_SP,0x2003FFF0);u.reg_write(UC_ARM_REG_LR,0x01000001);u.reg_write(UC_ARM_REG_R0,id)
     error=None
     try:u.emu_start(entry|1,0x01000000,count=50000000,timeout=10000000)
     except Exception as exc:error=str(exc)
     state=dict(zip(fields,struct.unpack('<13Ii8I',u.mem_read(symbols['g_result'],88))))
     passed=error is None and u.reg_read(UC_ARM_REG_PC)==0x01000000 and u.reg_read(UC_ARM_REG_R0)==0 and not state['fail_line'] and not access['sdram']
     rows.append(dict(name=name,result='PASS' if passed else 'FAIL',state=state,access=access,error=error))
     print(id,rows[-1]['result'],name,state,access,error)

    for ordinal,row in enumerate(rows):
        row.update(case_id=ordinal,status='ERROR' if row['error'] else row['result'],assertion_count=row['state']['checks'],assertion_count_kind='EXECUTED_COUNTER')
    return dict(cases=rows,status='PASS' if all(row['result']=='PASS' for row in rows) else 'NEEDS_FIX',hardware='NOT_RUN')


def worker(argv=None):
    from ..runtime_inputs import worker_attest
    runtime_before=worker_attest()
    parser=argparse.ArgumentParser()
    parser.add_argument('--component',choices=('fifo','dcmi','sdram'),required=True);parser.add_argument('--image',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True);parser.add_argument('--request',type=Path,required=True)
    parser.add_argument('--optimization',choices=('O0','O2'),required=True)
    args=parser.parse_args(argv);request=json.loads(args.request.read_bytes())
    if request['optimization']!=args.optimization:raise IntegrityError('worker optimization context mismatch')
    if args.component=='fifo':result=fifo_worker(args.image)
    elif args.component=='dcmi':result=dcmi_worker(args.image)
    else:result=sdram_worker(args.image,request['negative_results'],Path(request['assertion_fixture']))
    result.update(optimization=args.optimization,component=args.component,runtime_before=runtime_before,runtime_after=worker_attest())
    with args.output.open('xb') as stream:stream.write(canonical_bytes(result)+b'\n')
    return int(result['status']!='PASS')


if __name__=='__main__':raise SystemExit(worker())
