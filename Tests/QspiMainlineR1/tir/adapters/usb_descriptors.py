"""F-01 USB 断言迁移；两类依赖配置、两种优化均显式传递。

只调用新的记录化 Toolchain，不执行旧入口，也不改写旧脚本文字。
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import time
import unittest

from ..hashes import IntegrityError, canonical_bytes, raw_sha256, structural_digest
from ..snapshot import materialize, verify_snapshot, InputSnapshot
from .qspi_mock import _runner_bindings


TEST_REVISION="c2bbe8c4fdaa38b23e7044bc3427bd9d4e50618e"
VARIANTS={"main":"ad559e33c7bb9985be1f5d968069dd32b50ab237",
          "candidate":"3f02925785c0dfda3fadbd155b01abcf46fd0e32"}
HISTORICAL_CANDIDATE="f814e1b0582e30470afa54a508c8e5121ac88e3e"
PARENT="Tests/UsbUvcDescriptors/run_tests.py"
CHILD="Tests/UsbUvcDescriptors/run_string_tests.py"
CORE_SOURCE="Tests/UsbUvcDescriptors/string_control_test.c"
ROOTS=["CM7","Common","Board","Drivers","MDK-ARM","Middlewares","ThirdParty"]
CONFIG_SOURCE='#include "video_config.h"\n#include "usb_uvc_desc.h"\nint P0Test_Configure(void){const VideoConfig_t *v=VideoConfig_GetDefault();VideoStreamConfig_t c;c.camera=v->camera;c.fps=v->output_fps;return USB_UVC_ConfigureFSDescriptor(&c);}\n'
DESCRIPTOR_SCATTER='LR_TEST 0x08000000 0x100000 {\n ER_TEST 0x08000000 { .ANY (+RO) }\n RW_TEST 0x20000000 0x40000 { .ANY (+RW +ZI) }\n}\n'
DESCRIPTOR_INCLUDES=['CM7/Media/JPEG','CM7/Service/IPC','CM7/Service/Storage','CM7/Service/USB','CM7/Platform/IPC','CM7/Platform/RTOS','CM7/Platform/Storage','CM7/Platform/Sync','CM7/Platform/Time','CM7/Platform/USB','CM7/Application','Common/Framework/Inc','Common/IPC/Inc','Common/Inc','Common/Media/Inc','Common/Runtime/Inc','Drivers/CMSIS/Include','Drivers/CMSIS/Device/ST/STM32H7xx/Include','Middlewares/ST/STM32_USB_Device_Library/Core/Inc']
CORE_INCLUDES=['CM7/Core/Inc','CM7/BSP/Camera','CM7/BSP/SDMMC','CM7/BSP/SDRAM','CM7/BSP/USB','CM7/Platform/IPC','CM7/Platform/RTOS','CM7/Platform/Storage','CM7/Platform/Sync','CM7/Platform/Time','CM7/Platform/USB','CM7/Media/JPEG','CM7/Service/IPC','CM7/Service/Storage','CM7/Service/USB','CM7/Framework','Common/Framework/Inc','Common/IPC/Inc','Common/Inc','Common/Media/Inc','Common/Runtime/Inc','Drivers/STM32H7xx_HAL_Driver/Inc','Drivers/CMSIS/Include','Drivers/CMSIS/Device/ST/STM32H7xx/Include','Middlewares/ST/STM32_USB_Device_Library/Core/Inc']
CORE_ASSERTIONS=[CORE_SOURCE,"Tests/UsbCoreDecoupling/core_test.c","Tests/UsbCoreDecoupling/legacy_test.c","Tests/UsbCoreDecoupling/endpoint_lifecycle_test.c"]
MIGRATED_ASSERTIONS="Tests/QspiMainlineR1/fixtures/usb_assertions.py"


def _git(repo,*args):
    repo=Path(repo).resolve()
    result=subprocess.run(["git","-c","safe.directory="+str(repo),*args],cwd=repo,capture_output=True)
    if result.returncode:raise IntegrityError(result.stderr.decode("utf-8",errors="replace"))
    return result.stdout


def _class(text):
    return next(n for n in ast.parse(text).body if isinstance(n,ast.ClassDef) and n.name=="DescriptorTests")


def _ast_hash(node):return hashlib.sha256(ast.dump(node,include_attributes=False).encode("utf-8")).hexdigest()


def _core_library_order(repo,variant,profile,optimization):
    path=f"Tests/QspiFlashQ1/Integration/evidence_f01/runs/{profile}/{variant}/{optimization}/core/string_commands.json"
    raw=_git(repo,"show",TEST_REVISION+":"+path)
    commands=json.loads(raw);sources=[];prefix="Middlewares/ST/STM32_USB_Device_Library/Core/Src/"
    for command in commands:
        args=command["argv"]
        if "-c" not in args:continue
        source=args[args.index("-c")+1].replace("\\","/")
        if prefix in source:sources.append(prefix+source.split(prefix,1)[1])
    if not sources or len(set(sources))!=len(sources):raise IntegrityError("original Core source ordering unavailable")
    return sources,dict(path=path,sha256=hashlib.sha256(raw).hexdigest())


def discover(repo: Path | str) -> dict:
    """逐方法 AST 证明与原 C 字节绑定；不导入原 Runner。"""
    raw=_git(repo,"show",TEST_REVISION+":"+PARENT)
    original=_class(raw.decode("utf-8"))
    fixture=Path(__file__).resolve().parents[2]/"fixtures/usb_assertions.py"
    migrated=_class(fixture.read_text(encoding="utf-8"))
    if ast.dump(original,include_attributes=False)!=ast.dump(migrated,include_attributes=False):
        raise IntegrityError("original descriptor class/helper assertions changed")
    methods=[n for n in original.body if isinstance(n,ast.FunctionDef) and n.name.startswith("test_")]
    if len(methods)!=32:raise IntegrityError("expected exactly 32 original descriptor methods")
    child_raw=_git(repo,"show",TEST_REVISION+":"+CHILD)
    child=ast.parse(child_raw.decode("utf-8"))
    module_function=next(n for n in ast.parse(raw.decode("utf-8")).body if isinstance(n,ast.FunctionDef) and n.name=="compile_module")
    parent_include_loop=next(n for n in ast.walk(module_function) if isinstance(n,ast.For) and isinstance(n.target,ast.Name) and n.target.id=="include")
    child_include_loop=next(n for n in child.body if isinstance(n,ast.For) and isinstance(n.target,ast.Name) and n.target.id=="inc")
    if ast.literal_eval(parent_include_loop.iter)!=DESCRIPTOR_INCLUDES or ast.literal_eval(child_include_loop.iter)!=CORE_INCLUDES:
        raise IntegrityError("original include search order changed")
    writes={n.func.value.id:ast.literal_eval(n.args[0]) for n in ast.walk(module_function) if isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and n.func.attr=="write_text" and isinstance(n.func.value,ast.Name) and n.func.value.id in {"helper","scatter"}}
    if writes!={"helper":CONFIG_SOURCE,"scatter":DESCRIPTOR_SCATTER}:raise IntegrityError("original generated helper/scatter content changed")
    native_loop=next(n for n in child.body if isinstance(n,ast.For) and isinstance(n.target,ast.Tuple) and any(isinstance(t,ast.Name) and t.id=="case_id" for t in n.target.elts))
    current_tree=ast.parse(Path(__file__).read_text(encoding="utf-8"))
    current_function=next(n for n in current_tree.body if isinstance(n,ast.FunctionDef) and n.name=="core_worker")
    migrated_loop=next(n for n in ast.walk(current_function) if isinstance(n,ast.For) and isinstance(n.target,ast.Tuple) and any(isinstance(t,ast.Name) and t.id=="case_id" for t in n.target.elts))
    if ast.dump(native_loop,include_attributes=False)!=ast.dump(migrated_loop,include_attributes=False):raise IntegrityError("original Core execution/assertion predicate changed")
    names=ast.literal_eval(next(n.value for n in child.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=="NAMES" for t in n.targets)))
    if len(names)!=8:raise IntegrityError("expected 8 original Core native scenarios")
    core=_git(repo,"show",TEST_REVISION+":"+CORE_SOURCE)
    return dict(schema_version=1,test_revision=TEST_REVISION,parent_sha256=hashlib.sha256(raw).hexdigest(),
        child_sha256=hashlib.sha256(child_raw).hexdigest(),descriptor_class_ast_sha256=_ast_hash(original),
        descriptor_fixture_sha256=raw_sha256(fixture),core_source_sha256=hashlib.sha256(core).hexdigest(),
        original_core_loop_ast_sha256=_ast_hash(native_loop),
        descriptor_cases=[dict(case_id=n.name,source_path=PARENT,source_line=n.lineno,method_ast_sha256=_ast_hash(n)) for n in methods],
        core_cases=[dict(case_id=i,display_name=name,source_path=CORE_SOURCE) for i,name in enumerate(names)],
        old_runners_executed=False)


def freeze_product(repo,workspace,variant):
    """原 USB C 夹具与只读产品每 variant 共享，不复制优化级别无关输入。"""
    if variant not in VARIANTS:raise IntegrityError("unknown USB variant")
    repo=Path(repo).resolve()
    fixture_paths=_git(repo,"ls-tree","-r","--name-only",TEST_REVISION,"Tests/UsbCoreDecoupling","Tests/UsbDeviceStage1").decode().splitlines()+[CORE_SOURCE]
    overlays=[]
    for path in fixture_paths:
        data=_git(repo,"show",TEST_REVISION+":"+path)
        overlays.append(dict(target_path=path,source_revision=TEST_REVISION,source_path=path,before_sha256=None,
                             after_sha256=hashlib.sha256(data).hexdigest(),reason="Identical frozen USB assertion fixture, never production overlay"))
    return materialize(repo,VARIANTS[variant],Path(workspace),paths=ROOTS,overlays=overlays)


def prepare(repo: Path | str,workspace: Path | str,variant: str,profile: str,optimization: str,*,product_snapshot=None) -> dict:
    if variant not in VARIANTS or profile not in {"historical","current-layout"} or optimization not in {"O0","O2"}:
        raise IntegrityError("explicit known variant/profile/O0-O2 required")
    repo,workspace=Path(repo).resolve(),Path(workspace).resolve();workspace.mkdir(parents=True,exist_ok=False)
    mapping=discover(repo)
    originals=workspace/"original_sources";originals.mkdir()
    for source in (PARENT,CHILD,CORE_SOURCE):
        with (originals/Path(source).name).open("xb") as stream:stream.write(_git(repo,"show",TEST_REVISION+":"+source))
    if variant=="candidate":
        diff=_git(repo,"diff","--name-only",HISTORICAL_CANDIDATE,VARIANTS[variant],"--",*ROOTS)
        if diff.strip():raise IntegrityError("candidate production differs from frozen F-01 product; independent review required")
    product=product_snapshot or freeze_product(repo,workspace/"product",variant)
    if product.revision!=VARIANTS[variant]:raise IntegrityError("shared USB snapshot revision mismatch")
    verify_snapshot(product)
    config=workspace/"config.c"
    with config.open("xb") as stream:stream.write(CONFIG_SOURCE.encode("utf-8"))
    if raw_sha256(product.root/CORE_SOURCE)!=mapping["core_source_sha256"]:raise IntegrityError("Core C fixture changed")
    core_sources=[CORE_SOURCE,"CM7/Service/USB/usb_uvc_desc.c","CM7/Service/USB/usb_uvc_payload.c"]
    library_order,order_proof=_core_library_order(repo,variant,profile,optimization)
    actual_library={p.relative_to(product.root).as_posix() for p in (product.root/"Middlewares/ST/STM32_USB_Device_Library/Core/Src").glob("*.c")}
    if set(library_order)!=actual_library:raise IntegrityError("original USB Core source set changed")
    core_sources += library_order
    if profile=="current-layout":core_sources.append("CM7/Platform/Sync/platform_sync.c")
    video="CM7/ApplicationV3/Core/video_config.c" if profile=="current-layout" else "CM7/Application/video_config.c"
    descriptor_sources=[str(config),str(product.root/video),str(product.root/"CM7/Service/USB/usb_uvc_desc.c")]
    descriptor_includes=DESCRIPTOR_INCLUDES+(["CM7/ApplicationV3/Core"] if profile=="current-layout" else [])
    descriptor_flags=["--cpu","Cortex-M7","--c99","-DSTM32H747xx","-DCORE_CM7"]
    core_flags=descriptor_flags+["-DUSE_HAL_DRIVER","--preinclude",str(product.root/"CM7/BSP/USB/bsp_usb_hal_config.h")]
    for inc in descriptor_includes:descriptor_flags += ["-I",str(product.root/inc)]
    for inc in CORE_INCLUDES:core_flags += ["-I",str(product.root/inc)]
    components={
      "descriptor":dict(sources=descriptor_sources,logical_sources=["tests/generated/config.c","product/"+video,"product/CM7/Service/USB/usb_uvc_desc.c"],
             flags=descriptor_flags,entry="USB_UVC_GetFSConfigDescriptor",scatter_text=DESCRIPTOR_SCATTER,
             link_order=[2,0,1],link_flags=["--keep=P0Test_Configure","--keep=USB_UVC_GetDeviceDescriptor","--keep=USB_UVC_GetLangIDStrDescriptor","--keep=USB_UVC_GetInterfaceStrDescriptor"],
             cases=mapping["descriptor_cases"]),
      "core":dict(sources=[str(product.root/p) for p in core_sources],logical_sources=["product/"+p for p in core_sources],
             flags=core_flags,entry="UvcString_TestRun",scatter_path=str(product.root/"Tests/UsbDeviceStage1/test.sct"),
             link_order=list(range(len(core_sources))),link_flags=["--keep=*(.framework_init)","--no_scanlib"],cases=mapping["core_cases"]),
    }
    fixture=Path(__file__).resolve().parents[2]/"fixtures/usb_assertions.py"
    from ..case_specs import freeze_case
    for component,spec in components.items():
        paths=[PARENT,MIGRATED_ASSERTIONS] if component=="descriptor" else CORE_ASSERTIONS
        declarations=[]
        for path in paths:
            source=fixture if path==MIGRATED_ASSERTIONS else originals/"run_tests.py" if path==PARENT else product.root/path
            sha=raw_sha256(source)
            declarations.append(dict(source_path=path,revision="content-sha256:"+sha if path==MIGRATED_ASSERTIONS else TEST_REVISION,sha256=sha))
        source=(originals/"run_tests.py").read_bytes() if component=="descriptor" else (product.root/CORE_SOURCE).read_bytes()
        for case in spec["cases"]:
            case["case_spec"]=freeze_case(suite_id="USB-"+component.upper(),case_id=str(case["case_id"]),display_name=case.get("display_name",str(case["case_id"])),test_revision=TEST_REVISION,test_path=PARENT if component=="descriptor" else CORE_SOURCE,source=source,assertion_sources=declarations,profile=profile,anchor=case["case_id"] if component=="descriptor" else "UvcString_TestRun",locator="python-method" if component=="descriptor" else "c-entry",capabilities=("ARMCC5","UNICORN_SYNTHETIC_MMIO","PYTHON_UNITTEST") if component=="descriptor" else ("ARMCC5","UNICORN_SYNTHETIC_MMIO"),terminal_marker="ORIGINAL_USB_CASE_COMPLETED")
    config_identity=dict(variant=variant,profile=profile,optimization=optimization,product_snapshot=product.input_set_id,
          test_mapping=mapping,generated_config_sha256=raw_sha256(config),runner_sources=_runner_bindings(),
          assertion_fixture_sha256=raw_sha256(fixture),core_sources=core_sources,descriptor_includes=descriptor_includes,
          original_core_order_evidence=order_proof,
          core_includes=CORE_INCLUDES,descriptor_link_order=[2,0,1],core_link_order=list(range(len(core_sources))))
    result=dict(variant=variant,profile=profile,optimization=optimization,mapping=mapping,configuration=config_identity,
          input_set_id=structural_digest("tir.usb-input",config_identity),product_snapshot=product.to_dict(),components=components,
          original_fixture=str(fixture),original_source_root=str(originals),generated_config_path=str(config))
    with (workspace/"prepared.json").open("xb") as stream:stream.write(canonical_bytes(result)+b"\n")
    verify_snapshot(product)
    return result


def build_component(runner,prepared: dict,component: str,*,dependencies=(),deadline_ms=300000) -> dict:
    """独立 Cell 的真实构建及断言 worker；historical 失败不阻断另一组件。"""
    from ..toolchain import ArmToolchain
    from ..evidence import RecordStore,freeze_build_spec
    from ..model import CaseResult,ExpectedUnit,validate_record
    from ..planner import bind_build_plan,validate_build_plan
    from ..runtime_inputs import verify_runtime,worker_environment
    runtime=prepared.get("runtime_ref")
    if runtime is None:raise IntegrityError("USB runtime inputs are not bound")
    verify_runtime(runtime)
    if component not in prepared["components"]:raise IntegrityError("unknown USB component")
    if _runner_bindings()!=prepared["configuration"]["runner_sources"]:raise IntegrityError("Runner source changed after Prepare")
    fixture=Path(prepared["original_fixture"])
    if raw_sha256(fixture)!=prepared["configuration"]["assertion_fixture_sha256"]:raise IntegrityError("descriptor assertion fixture changed")
    spec=prepared["components"][component]
    cell_id=f"usb-{component}/{prepared['profile']}/{prepared['variant']}/{prepared['optimization']}"
    units=[structural_digest("tir.usb-unit",dict(cell_id=cell_id,source=logical,input_set_id=prepared["input_set_id"])) for logical in spec["logical_sources"]]
    link_id=structural_digest("tir.usb-link",dict(cell_id=cell_id,ordered_units=[units[i] for i in spec["link_order"]]))
    expected_links={link_id:[units[i] for i in spec["link_order"]]}
    missing=[dict(logical_path=logical,exists=False,original_entry=PARENT) for logical,path in zip(spec["logical_sources"],spec["sources"]) if not Path(path).is_file()]
    diagnostic_only=component=="descriptor" and prepared["profile"]=="historical" and [m["logical_path"] for m in missing]==["product/CM7/Application/video_config.c"]
    if missing and not diagnostic_only:raise IntegrityError("unexpected missing USB input; do not fabricate ExpectedUnit SHA")
    build_ref=f"inputs/buildplans/{link_id}.json"
    product_root=Path(prepared["product_snapshot"]["root"])
    logical_flags=[];path_argument=False
    for value in spec["flags"]:
        if path_argument:
            path=Path(value).resolve()
            if not path.is_relative_to(product_root):raise IntegrityError("test include/preinclude outside product snapshot")
            logical_flags.append("product/"+path.relative_to(product_root).as_posix());path_argument=False
        else:
            logical_flags.append(value);path_argument=value in {"-I","--preinclude"}
    config_digest=structural_digest("tir.usb-unit-config",dict(flags=logical_flags,optimization=prepared["optimization"]))
    descriptors=[]
    source_sequence=spec["sources"][:1] if diagnostic_only else spec["sources"]
    for unit_id,path in zip(units,source_sequence):
        source=Path(path);digest=raw_sha256(source)
        descriptors.append(dict(unit_id=unit_id,kind="COMPILE",source=dict(logical_path=f"product/{digest}/{source.name}",sha256=digest),effective_config_digest=config_digest))
    if diagnostic_only:
        reason="Historical first-command diagnostic only: real video_config.h/.c missing; remaining original pipeline NOT_RUN, no image claim"
        full_units=[ExpectedUnit(unit_id=d["unit_id"],cell_id=cell_id,input_set_id=prepared["input_set_id"],target="USB-descriptor-diagnostic",mode=prepared["optimization"],kind="COMPILE",source=d["source"],effective_config_digest=d["effective_config_digest"],project_origin=None,build_spec_ref=build_ref,
                   expected_outputs=[dict(role="object",logical_path=f"artifacts/objects/{d['unit_id']}.o")],required_auxiliary_steps=[],expected_link_memberships=[],provenance_ref=None).to_dict() for d in descriptors]
        for unit in full_units:validate_record("expected_unit",unit)
        full_links=[];validate_build_plan(full_units,full_links,link_required=False,no_link_reason=reason)
        expected_links={};units=[d["unit_id"] for d in descriptors]
    else:
        reason=None
        scatter_hash=hashlib.sha256(spec["scatter_text"].encode("utf-8")).hexdigest() if "scatter_text" in spec else raw_sha256(Path(spec["scatter_path"]))
        full_units,full_links=bind_build_plan(descriptors,expected_links,cell_id=cell_id,input_set_id=prepared["input_set_id"],target="USB-"+component,mode=prepared["optimization"],entry=spec["entry"],scatter_digest=scatter_hash,build_spec_ref=build_ref)
    frozen_links={r["expected_link_id"]:r["ordered_unit_inputs"] for r in full_links}
    build_digest=freeze_build_spec(runner.root,build_ref,dict(expected_units=full_units,expected_links=full_links,configuration=prepared["configuration"],component=component,missing_inputs=missing,
                         no_link_reason=reason,original_pipeline=spec))
    attempt=runner.attempts.allocate(cell_id,prepared["input_set_id"],build_digest,units,[r["expected_link_id"] for r in full_links],
                build_spec_ref=build_ref,expected_units=full_units,expected_links=frozen_links,expected_link_specs=full_links)
    folder=runner.root/"attempts"/attempt["attempt_id"]
    if "scatter_text" in spec:
        scatter=folder/"test.sct"
        with scatter.open("xb") as stream:stream.write(spec["scatter_text"].encode("utf-8"))
    else:scatter=Path(spec["scatter_path"])
    end=time.monotonic_ns()+deadline_ms*1_000_000
    class DeadlineManager:
        log=runner.log
        attempts=runner.attempts
        def spawn(self,*args,**kwargs):
            remaining=(end-time.monotonic_ns())//1_000_000
            if remaining<=0:raise TimeoutError("USB Cell deadline exhausted before tool launch")
            kwargs["timeout_ms"]=min(kwargs.get("timeout_ms",remaining),remaining)
            return runner.processes.spawn(*args,**kwargs)
    tools=ArmToolchain(DeadlineManager(),runner.root,dict(cell_id=cell_id,input_set_id=prepared["input_set_id"],attempt_id=attempt["attempt_id"],expected_links=expected_links))
    identities=tools.identify()
    with (folder/"toolchain_identity.json").open("xb") as stream:stream.write(canonical_bytes(identities)+b"\n")
    compiled=[];linked=None;process=None;observations=None;blocked_by=[];blocked_stage=None
    for i,(source,unit_id) in enumerate(zip(source_sequence,units)):
        record=tools.compile(source,folder/f"unit_{i:03d}.o",spec["flags"],prepared["optimization"],unit_id)
        compiled.append(record)
        if record["status"]!="SUCCEEDED" or record["validation_status"]!="VALID":
            blocked_by=[record["record_id"]];blocked_stage="COMPILE";break
    if not diagnostic_only and len(compiled)==len(units) and not blocked_by:
        linked=tools.link([compiled[i] for i in spec["link_order"]],folder/"usb.axf",spec["link_flags"],link_id,scatter,spec["entry"])
        if linked["status"]!="SUCCEEDED" or linked["validation_status"]!="VALID":
            blocked_by=[linked["record_id"]];blocked_stage="LINK"
    if linked and not blocked_by:
        copied=folder/"runner_source";source_root=Path(__file__).resolve().parents[2]
        if _runner_bindings()!=prepared["configuration"]["runner_sources"]:raise IntegrityError("Runner changed before USB assertions")
        for binding in prepared["configuration"]["runner_sources"]:
            data=(source_root/binding["path"]).read_bytes()
            if hashlib.sha256(data).hexdigest()!=binding["sha256"]:raise IntegrityError("Runner snapshot bytes changed")
            destination=copied/binding["path"];destination.parent.mkdir(parents=True,exist_ok=True)
            with destination.open("xb") as stream:stream.write(data)
        fixture_copy=copied/"fixtures/usb_assertions.py";fixture_copy.parent.mkdir(parents=True,exist_ok=True)
        fixture_data=fixture.read_bytes()
        if hashlib.sha256(fixture_data).hexdigest()!=prepared["configuration"]["assertion_fixture_sha256"]:raise IntegrityError("assertion fixture changed")
        with fixture_copy.open("xb") as stream:stream.write(fixture_data)
        output=folder/"observations.json"
        remaining=(end-time.monotonic_ns())//1_000_000
        if remaining>0:
            process=runner.processes.spawn([sys.executable,"-m","tir.adapters.usb_descriptors","--component",component,"--image",str(folder/"usb.axf"),
                 "--product",prepared["product_snapshot"]["root"],"--fixture",str(fixture_copy),"--output",str(output),"--optimization",prepared["optimization"]],copied,
                 attempt_id=attempt["attempt_id"],role="ASSERTIONS",timeout_ms=remaining,
                 environment={**worker_environment(runtime),"PYTHONPATH":os.pathsep.join([str(copied),runtime["pythonpath"]]),"PYTHONIOENCODING":"utf-8"})
            if output.is_file():observations=json.loads(output.read_bytes())
        else:blocked_stage="CELL_DEADLINE"
    if diagnostic_only and not blocked_by:blocked_stage="DECLARED_MISSING_INPUT"
    snap=prepared["product_snapshot"]
    verify_snapshot(InputSnapshot(Path(snap["root"]),snap["revision"],snap["input_set_id"],tuple(snap["files"])))
    if raw_sha256(Path(prepared["generated_config_path"]))!=prepared["configuration"]["generated_config_sha256"]:raise IntegrityError("generated config input changed")
    closure=runner.attempts.finish(attempt["attempt_id"])
    rows=[];store=RecordStore(runner.root);raw_refs=[dict(**runtime["manifest"],kind="RUNTIME_INPUT_MANIFEST")]
    runtime_valid=not observations or all(observations.get(k,{}).get("status")=="PASS" and observations[k].get("runtime_id")==runtime["runtime_id"] for k in ("runtime_before","runtime_after"))
    if observations:
        path=folder/"observations.json"
        raw_refs.append(dict(artifact_ref=path.relative_to(runner.root).as_posix(),sha256=raw_sha256(path),bytes=path.stat().st_size,kind="OBSERVATIONS"))
    for record in compiled+([linked] if linked else []):
        for ref in record["count_evidence_refs"]:
            raw_refs.append(dict(artifact_ref=ref.get("artifact_ref",ref.get("path")),sha256=ref["sha256"],bytes=ref["bytes"],kind="PROCESS_LOG"))
    if process:
        for ref in (process["stdout_artifact"],process["stderr_artifact"]):raw_refs.append(dict(artifact_ref=ref["path"],sha256=ref["sha256"],bytes=ref["bytes"],kind="PROCESS_LOG"))
    original_root=Path(prepared["original_source_root"])
    source_paths=[(original_root/"run_tests.py","tests/original/UsbUvcDescriptors/run_tests.py"),(fixture,"tests/migrated/usb_assertions.py")] if component=="descriptor" else [(product_root/path,"tests/original/"+path.removeprefix("Tests/")) for path in CORE_ASSERTIONS]
    declared_paths=[PARENT,MIGRATED_ASSERTIONS] if component=="descriptor" else CORE_ASSERTIONS
    published_sources={}
    for source_path,(path,logical) in zip(declared_paths,source_paths):
        bound=tools._bind(path,"assertion_source")
        published_sources[source_path]=bound
        raw_refs.append(dict(artifact_ref=bound["artifact_ref"],sha256=bound["sha256"],bytes=bound["bytes"],kind="ASSERTION_SOURCE",logical_path=logical))
    source_binding=dict(test_source=source_paths[0][1],assertion_sources=[p[1] for p in source_paths],expected_terminal_marker="ORIGINAL_USB_CASE_COMPLETED")
    observed={r["case_id"]:r for r in observations["cases"]} if observations else {}
    expected_ids=[r["case_id"] for r in spec["cases"]]
    if observations and (set(observed)!=set(expected_ids) or len(observations["cases"])!=len(expected_ids)):
        raise IntegrityError("USB native case IDs missing/duplicated")
    from ..case_specs import publish_case
    for case in spec["cases"]:
        value=observed.get(case["case_id"])
        status=value["status"] if value else "NOT_RUN" if process is None else "ERROR"
        if value and not runtime_valid:status="INVALID"
        if value:
            expected_exit=0 if observations["status"]=="PASS" else 1
            if process["exit_code"]!=expected_exit or process["termination_reason"]!="EXITED" or not process["tree_reaped"]:status="INVALID"
        first_failure=None if status=="PASS" else dict(native_status=status,failed_line=value.get("failed_line") if value else None,error=value.get("error") if value else None,blocking_stage=blocked_stage)
        core=CaseResult(cell_id=cell_id,case_id=str(case["case_id"]),lifecycle="NOT_RUN" if status=="NOT_RUN" else "COMPLETED" if value else "UNKNOWN",status=status,
             cause_stage=blocked_stage or "ASSERTIONS",assertion_count=value.get("assertion_count") if value else None,
             assertion_count_kind=value.get("assertion_count_kind","NOT_RECORDED") if value else "NOT_RECORDED",
             first_failure=first_failure,exit_observation=dict(process_exit_code=process["exit_code"] if process else None,
                       termination_reason=process["termination_reason"] if process else None,native_predicate_pass=value.get("passed",status=="PASS") if value else None),
             terminal_marker_seen=bool(value and status=="PASS"),raw_artifact_refs=tuple(raw_refs),
             compile_record_ids=tuple(r["record_id"] for r in compiled),link_record_ids=(linked["record_id"],) if linked else (),process_ids=(process["process_id"],) if process else ())
        validate_record("result",core.to_dict())
        result=dict(**core.to_dict(),record_type="CaseResult",record_id=structural_digest("tir.usb-case",dict(attempt_id=attempt["attempt_id"],case_id=case["case_id"])),
             suite_id="USB-"+component.upper(),profile=prepared["profile"],optimization=prepared["optimization"],
             attempt_id=attempt["attempt_id"],input_set_id=prepared["input_set_id"],native_case_id=case["case_id"],source_revision=TEST_REVISION,
             source_path=case["source_path"],original_case_mapping={k:v for k,v in case.items() if k!="case_spec"},original_observation=value,observations=value,source_binding=source_binding,case_spec=publish_case(case["case_spec"],published_sources,runner.root),blocked_by=blocked_by,runtime_id=runtime["runtime_id"],runtime_validation="VALID" if runtime_valid else "INVALID",
             terminal_marker=source_binding["expected_terminal_marker"] if status=="PASS" else None,hardware="NOT_RUN")
        path=store.put(result)
        result["raw_artifact_refs"]=[*result["raw_artifact_refs"],dict(artifact_ref=path,sha256=raw_sha256(runner.root/path),kind="CASE_RESULT")]
        result["evidence_root"]=str(runner.root);rows.append(result)
    from .comparison import bind_inputs
    proof=bind_inputs(tools,folder,rows,assertions=source_paths,runner_sources=prepared["configuration"]["runner_sources"],source_root=Path(__file__).resolve().parents[2],
                      configuration=dict(component=component,profile=prepared["profile"],optimization=prepared["optimization"],flags=logical_flags,entry=spec["entry"],scatter_sha256=hashlib.sha256(spec["scatter_text"].encode()).hexdigest() if "scatter_text" in spec else raw_sha256(Path(spec["scatter_path"])),original_cases=spec["cases"],link_order=spec["link_order"],link_flags=spec["link_flags"],missing_inputs=missing),
                      extra_assertions=[(Path(prepared["generated_config_path"]),"tests/generated/config.c")],linked=linked,runtime_ref=runtime)
    verify_runtime(runtime)
    return dict(component=component,variant=prepared["variant"],profile=prepared["profile"],optimization=prepared["optimization"],attempt_id=attempt["attempt_id"],
             cases=len(rows),passed=sum(r["status"]=="PASS" for r in rows),failures=sum(r["status"]=="FAIL" for r in rows),not_run=sum(r["status"]=="NOT_RUN" for r in rows),
             build_attempt_state=closure["state"],results=rows,comparison_binding=proof,runtime_id=runtime["runtime_id"],runtime_binding=runtime,diagnostic_object_only=diagnostic_only,missing_inputs=missing,
             status="PASS" if all(r["status"]=="PASS" for r in rows) and closure["state"]=="SUCCEEDED" else "NEEDS_FIX",hardware="NOT_RUN")


class ObservedResult(unittest.TextTestResult):
    def __init__(self,*args,**kwargs):super().__init__(*args,**kwargs);self.outcomes={}
    def addSuccess(self,test):super().addSuccess(test);self.outcomes[test.id().rsplit(".",1)[1]]="PASS"
    def addFailure(self,test,error):super().addFailure(test,error);self.outcomes[test.id().rsplit(".",1)[1]]="FAIL"
    def addError(self,test,error):super().addError(test,error);self.outcomes[test.id().rsplit(".",1)[1]]="ERROR"
    def addSkip(self,test,reason):super().addSkip(test,reason);self.outcomes[test.id().rsplit(".",1)[1]]="NOT_RUN"
    def addSubTest(self,test,subtest,error):
        super().addSubTest(test,subtest,error)
        if error:
            name=test.id().rsplit(".",1)[1]
            status="FAIL" if issubclass(error[0],test.failureException) else "ERROR"
            if self.outcomes.get(name)!="ERROR":self.outcomes[name]=status


def descriptor_worker(image: Path,product: Path,fixture: Path) -> dict:
    module_spec=importlib.util.spec_from_file_location("tir_usb_original_assertions",fixture)
    module=importlib.util.module_from_spec(module_spec);module_spec.loader.exec_module(module)
    module.configure(product,image)
    output=io.StringIO()
    names=unittest.defaultTestLoader.getTestCaseNames(module.DescriptorTests)
    suite=unittest.defaultTestLoader.loadTestsFromTestCase(module.DescriptorTests)
    result=unittest.TextTestRunner(stream=output,verbosity=2,resultclass=ObservedResult).run(suite)
    cases=[dict(case_id=name,status=result.outcomes.get(name,"NOT_RUN"),assertion_count=None,assertion_count_kind="NOT_RECORDED") for name in names]
    return dict(cases=cases,raw_unittest_output=output.getvalue(),setup_or_framework_errors=len(result.errors),
                status="PASS" if result.wasSuccessful() else "NEEDS_FIX",hardware="NOT_RUN")


def _load_image(image):
    from elftools.elf.elffile import ELFFile
    with image.open("rb") as stream:
        elf=ELFFile(stream);entry=elf.header["e_entry"]
        symbols={s.name:s["st_value"] for s in elf.get_section_by_name(".symtab").iter_symbols()}
        sections=[(s["sh_addr"],s.data()) for s in elf.iter_sections() if s["sh_flags"]&2 and s["sh_type"]=="SHT_PROGBITS" and s["sh_size"]]
    return entry,symbols,sections


def core_worker(image: Path) -> dict:
    from unicorn import Uc,UC_ARCH_ARM,UC_MODE_THUMB,UC_MODE_MCLASS,UC_HOOK_MEM_READ
    from unicorn.arm_const import UC_ARM_REG_SP,UC_ARM_REG_LR,UC_ARM_REG_R0,UC_ARM_REG_PC
    entry,symbols,sections=_load_image(image)
    NAMES=['正式UVC注册及回调绑定', 'Core语言描述符', 'Core功能名称24字节', '主机请求255仍只返回24', '短请求只返回8字节', '不支持索引按Core规则STALL', 'PIO对齐尾部及读取边界', '交错重复请求与静态地址']
    observations=[]
    for case_id, name in enumerate(NAMES):
        uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
        for address, size in [(0x08000000,0x100000),(0x20000000,0x40000),(0x01000000,0x1000),(0x58020000,0x10000),(0xE000E000,0x2000),(0x40080000,0x40000)]:
            uc.mem_map(address,size)
        for address,data in sections: uc.mem_write(address,data)
        uc.reg_write(UC_ARM_REG_SP,0x2003FFF0);uc.reg_write(UC_ARM_REG_LR,0x01000001);uc.reg_write(UC_ARM_REG_R0,case_id)
        reads = []
        def check_read(cpu, access, address, size, value, data):
            watching = struct.unpack('<I',cpu.mem_read(symbols['g_string_watch'],4))[0]
            if not watching: return
            source = struct.unpack('<I',cpu.mem_read(symbols['g_string_source'],4))[0]
            storage = struct.unpack('<I',cpu.mem_read(symbols['g_string_storage_size'],4))[0]
            if source <= address < source + storage + 4:
                reads.append((address-source,size))
        uc.hook_add(UC_HOOK_MEM_READ,check_read)
        error = None
        try:uc.emu_start(entry|1,0x01000000,count=10000000,timeout=10000000)
        except Exception as exc:error=str(exc)
        values = struct.unpack('<6I',uc.mem_read(symbols['g_result'],24))
        safe = all(offset+size<=24 for offset,size in reads)
        if case_id in [2,3,4,6]:safe = safe and bool(reads)
        passed = not error and uc.reg_read(UC_ARM_REG_PC)==0x01000000 and uc.reg_read(UC_ARM_REG_R0)==0 and values[0]==0 and safe
        row=dict(id=case_id,name=name,passed=passed,checks=values[1],failed_line=values[0],actual=values[2],expected=values[3],error=error,source_reads=reads,storage_read_safe=safe)
        observations.append(row);print(name,passed,'line',values[0],values[2:4],error)

    for row in observations:
        row['case_id']=row['id']
        row['status']='ERROR' if row['error'] else 'PASS' if row['passed'] else 'FAIL'
        row['assertion_count']=row['checks']
        row['assertion_count_kind']='EXECUTED_COUNTER'
        row['source_reads']=[list(item) for item in row['source_reads']]
    return dict(cases=observations,status='PASS' if all(row['passed'] for row in observations) else 'NEEDS_FIX',hardware='NOT_RUN')


def worker(argv=None):
    from ..runtime_inputs import worker_attest
    runtime_before=worker_attest()
    parser=argparse.ArgumentParser()
    parser.add_argument("--component",choices=("descriptor","core"),required=True)
    parser.add_argument("--image",type=Path,required=True);parser.add_argument("--product",type=Path,required=True)
    parser.add_argument("--fixture",type=Path,required=True);parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--optimization",choices=("O0","O2"),required=True)
    args=parser.parse_args(argv)
    if args.component=="descriptor":result=descriptor_worker(args.image,args.product,args.fixture)
    else:result=core_worker(args.image)
    result.update(optimization=args.optimization,component=args.component,runtime_before=runtime_before,runtime_after=worker_attest())
    with args.output.open("xb") as stream:stream.write(canonical_bytes(result)+b"\n")
    return int(result["status"]!="PASS")


if __name__=="__main__":raise SystemExit(worker())
