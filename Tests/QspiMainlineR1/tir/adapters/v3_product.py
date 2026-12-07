"""V3 产品测试的独立适配器；只复用原 C/数据，不执行旧 Python 入口。"""
from __future__ import annotations

import argparse
import ast
import copy
from functools import lru_cache
import hashlib
import os
import re
import shutil
import subprocess
from pathlib import Path
import sys
import time
import textwrap

from ..hashes import IntegrityError, canonical_bytes, raw_sha256, strict_loads, structural_digest
from ..snapshot import materialize, verify_snapshot

REVISION = "3f02925785c0dfda3fadbd155b01abcf46fd0e32"
PROFILES = {
    "product": ("Tests/ApplicationV3/run_tests.py", "AppV3_TestRun", "product_00", "startup_test.c"),
    "raw": ("Tests/ApplicationV3/run_tests.py", "AppV3_TestRun", "product_01", "startup_test.c"),
    "media_lease": ("Tests/ApplicationV3/MediaLease/run_tests.py", "A1_TestRun", "product_02", "MediaLease/media_lease_test.c"),
    "dispatcher": ("Tests/ApplicationV3/FrameDispatcher/run_tests.py", "A2_TestRun", "product_03", "FrameDispatcher/dispatch_test.c"),
    "storage_fs": ("Tests/ApplicationV3/StorageFs/run_tests.py", "StorageFsTest", "product_05", "StorageFs/storage_fs_test.c"),
    "uvc_reader": ("Tests/ApplicationV3/UvcReader/run_tests.py", "Stage02_TestRun", "product_04", "UvcReader/reader_test.c"),
    "usb_trace": ("Tests/ApplicationV3/run_usb_platform_trace.py", "UsbTrace_TestRun", "usb_trace_historical", "usb_platform_trace_test.c"),
}
HISTORY_PROFILES = {
    "history_startup": (0, 0, 0, False, False, tuple(range(53)) + tuple(range(63,75)) + tuple(range(88,96))),
    "history_raw": (1, 0, 0, False, False, tuple(range(75,83))),
    "history_joint": (2, 0, 0, True, True, tuple(range(98,104))),
    "history_record": (3, 0, 0, True, False, tuple(range(96,98))),
    "camera_smoke": (4, 1, 0, False, False, tuple(range(53,58))),
    "camera_repeat": (5, 1, 1, False, False, tuple(range(58,60))),
    "usb_smoke": (6, 2, 0, False, False, tuple(range(53,58)) + tuple(range(63,70))),
    "usb_repeat": (7, 2, 1, False, False, (58,59,61,62) + tuple(range(63,70))),
    "usb_recovery": (8, 2, 2, False, False, tuple(range(58,61)) + tuple(range(63,70))),
    "storage_smoke": (9, 3, 0, False, False, tuple(range(53,58))),
    "storage_repeat": (10, 3, 1, False, False, tuple(range(58,60))),
    "storage_recovery": (11, 3, 2, False, False, tuple(range(58,61))),
}
for _name, _profile in HISTORY_PROFILES.items():
    PROFILES[_name] = ("Tests/ApplicationV3/run_tests.py", "AppV3_TestRun", f"historical_{_profile[0]:02d}", "startup_test.c")


def _historical_tree(repo: Path, original: Path, workspace: Path) -> tuple[Path,list[dict],dict]:
    """只在隔离副本应用原历史夹具补丁，原冻结产品输入保持不变。"""
    from .qspi_mock import _git
    working=workspace/"historical_work"
    shutil.copytree(original,working)
    for path in working.rglob("*"):
        if path.is_file():path.chmod(0o644)
    patch=original/"Tests/ApplicationV3/BoardProfiles/test_only.patch"
    before=patch.read_bytes();after=before
    delta=_git(repo,"diff","--name-status","-M","62b42d7c0b7df9eadafa00953ee8ce1229da9826",
        "ad559e33c7bb9985be1f5d968069dd32b50ab237","--","CM7","Common").decode("utf-8")
    mapping={}
    for line in delta.splitlines():
        fields=line.split("\t")
        if fields[0].startswith("R"):
            mapping[fields[1]]=fields[2]
    for old,new in sorted(mapping.items(),key=lambda pair:-len(pair[0])):
        after=after.replace(old.encode(),new.encode())
    generated=workspace/"generated";generated.mkdir(exist_ok=True)
    adjusted=generated/"historical_test_only.patch";adjusted.write_bytes(after)
    environment=dict(os.environ,GIT_CEILING_DIRECTORIES=str(workspace))
    invocations=[]
    for check in (True,False):
        command=["git","apply",*(["--check"] if check else []),"--whitespace=nowarn",str(adjusted)]
        result=subprocess.run(command,cwd=working,env=environment,capture_output=True)
        invocations.append({"argv":command,"exit_code":result.returncode,"stdout":result.stdout.decode("utf-8",errors="replace"),"stderr":result.stderr.decode("utf-8",errors="replace")})
        if result.returncode:
            raise IntegrityError("original isolated historical patch cannot be applied: "+invocations[-1]["stderr"])
    for name in ("board_smoke.h","record_board.h"):
        shutil.copyfile(original/"Tests/ApplicationV3/BoardProfiles"/name,working/"CM7/ApplicationV3/Tasks"/name)
    raw_invocations=generated/"historical_overlay_invocations.json"
    raw_invocations.write_bytes(canonical_bytes({"cwd_raw":str(working),"commands":invocations})+b"\n")
    logical_invocations=[{**item,"argv":[*item["argv"][:-1],"generated/historical_test_only.patch"]} for item in invocations]
    audit=generated/"historical_overlay_provenance.json"
    changes=[];files=[]
    for path in working.rglob("*"):
        if not path.is_file():continue
        relative=path.relative_to(working);source=original/relative
        digest=raw_sha256(path)
        files.append({"path":relative.as_posix(),"sha256":digest,"bytes":path.stat().st_size})
        if not source.is_file() or digest!=raw_sha256(source):
            changes.append({"source_path":relative.as_posix(),"before_sha256":raw_sha256(source) if source.is_file() else None,"after_sha256":digest})
    files.sort(key=lambda item:item["path"].encode("utf-8"))
    changes.sort(key=lambda item:item["source_path"].encode("utf-8"))
    audit.write_bytes(canonical_bytes({"schema_version":1,"kind":"ORIGINAL_HISTORICAL_PATCH_PATH_RELOCATION_ONLY",
        "original_patch_sha256":hashlib.sha256(before).hexdigest(),"relocated_patch_sha256":hashlib.sha256(after).hexdigest(),
        "relocations":mapping,"commands_logical":logical_invocations,"changed_files":changes,"production_tree_modified":False})+b"\n")
    for path in working.rglob("*"):
        if path.is_file():path.chmod(0o444)
    generated_inputs=[{"path":str(adjusted),"sha256":raw_sha256(adjusted),"source":"Tests/ApplicationV3/BoardProfiles/test_only.patch","kind":"original_patch_path_relocation_only"},
        {"path":str(audit),"sha256":raw_sha256(audit),"source":"Tests/ApplicationV3/BoardProfiles/prepare.py","kind":"historical_overlay_provenance"}]
    snapshot={"schema_version":1,"root":str(working),"files":files,"generated_inputs":generated_inputs,
        "raw_invocations":{"physical_path":str(raw_invocations),"sha256":raw_sha256(raw_invocations)},
        "input_set_id":structural_digest("tir.v3-historical-overlay",{"files":files,"provenance_sha256":raw_sha256(audit)})}
    return working,generated_inputs,snapshot
PREFIXES = ["CM7", "Common", "Board", "Drivers", "Middlewares", "ThirdParty", "MDK-ARM",
    "Tests/ApplicationV3", "Tests/Ethernet", "Tests/CameraLifecycleC1", "Tests/CameraMjpegStage03B",
    "Tests/CameraStreamState", "Tests/MjpegSdramFifo", "Tests/UsbDeviceStage1",
    "Tests/UvcStreaming", "Tests/UvcEp1Lifecycle", "Tests/UsbCoreDecoupling"]
RECURSIVE_FIXTURE_SOURCES={
    "uvc_reader":("Tests/UvcStreaming/stream_test.c","Tests/UvcEp1Lifecycle/ep1_test.c",
        "Tests/UsbCoreDecoupling/core_test.c","Tests/UsbCoreDecoupling/legacy_test.c","Tests/UsbCoreDecoupling/endpoint_lifecycle_test.c"),
    "usb_trace":("Tests/UsbCoreDecoupling/core_test.c","Tests/UsbCoreDecoupling/legacy_test.c","Tests/UsbCoreDecoupling/endpoint_lifecycle_test.c"),
}


def _support():
    # 只加载本项目正式隔离 fixture，不导入原测试 Runner。
    import importlib.util
    path=Path(__file__).resolve().parents[2]/"fixtures/v3_support.py"
    spec=importlib.util.spec_from_file_location("tir_v3_support",path)
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _value(node, names):
    """只解释数据表达式；禁止 Call/Attribute/Import/函数执行和脚本改写。"""
    if isinstance(node,ast.Constant):return node.value
    if isinstance(node,ast.Name) and node.id in names:return names[node.id]
    if isinstance(node,(ast.List,ast.Tuple)):return [_value(x,names) for x in node.elts]
    if isinstance(node,ast.BinOp):
        left,right=_value(node.left,names),_value(node.right,names)
        if isinstance(node.op,ast.Add):return left+right
        if isinstance(node.op,ast.Div) and isinstance(left,Path) and isinstance(right,str):return left/right
    if isinstance(node,ast.ListComp) and len(node.generators)==1:
        loop=node.generators[0]
        if isinstance(loop.target,ast.Name) and not loop.ifs and not loop.is_async:
            return [_value(node.elt,{**names,loop.target.id:item}) for item in _value(loop.iter,names)]
    raise IntegrityError(f"unsupported frozen data expression: {ast.dump(node,include_attributes=False)}")


def _tree(path):return ast.parse(path.read_text(encoding="utf-8-sig"))


def _assignment(tree,name,names):
    for node in ast.walk(tree):
        if isinstance(node,ast.Assign) and any(isinstance(t,ast.Name) and t.id==name for t in node.targets):
            return _value(node.value,names)
    raise IntegrityError(f"missing frozen data assignment: {name}")


def _loop_values(tree,name,names):
    for node in ast.walk(tree):
        if isinstance(node,ast.For) and isinstance(node.target,ast.Name) and node.target.id==name:
            return _value(node.iter,names)
    raise IntegrityError(f"missing frozen include loop: {name}")


@lru_cache(maxsize=4)
def _fixture_bindings(repo):
    from .qspi_mock import _git
    paths=["Tests/ApplicationV3/startup_test.c","Tests/ApplicationV3/hardware_fixture.c",
           "Tests/ApplicationV3/network_fixture.c", "Tests/ApplicationV3/run_tests.py",
           "Tests/CameraLifecycleC1/run_tests.py","Tests/Ethernet/e4_sources.py",
           "Tests/ApplicationV3/jpeg_crc_trace.py","Tests/Ethernet/UdpVideo/udp_video_receiver.py",
           "Tests/ApplicationV3/UvcReader/reader_test.c","Tests/ApplicationV3/UvcReader/run_tests.py",
           "Tests/CameraMjpegStage03B/run_usb.py","Tests/ApplicationV3/usb_platform_trace_test.c",
           "Tests/ApplicationV3/run_usb_platform_trace.py"]
    return tuple({"path":p,"revision":REVISION,"sha256":hashlib.sha256(_git(repo,"show",REVISION+":"+p)).hexdigest()} for p in paths)


@lru_cache(maxsize=4)
def _approved_inventory(repo):
    from .qspi_mock import _git
    return strict_loads(_git(repo,"show",REVISION+":Docs/QSPI/TIR_P0_SourceAndCaseInventory.json"))


def _legacy_helpers(root: Path, generated: Path) -> tuple[dict,list[dict]]:
    """只提取独立执行函数/观察分支；不导入或执行旧 Runner 模块。"""
    generated.mkdir(parents=True,exist_ok=True)
    common=("import struct\nfrom unicorn import Uc,UC_ARCH_ARM,UC_MODE_THUMB,UC_MODE_MCLASS\n"
            "from unicorn.arm_const import UC_ARM_REG_SP,UC_ARM_REG_LR,UC_ARM_REG_R0,UC_ARM_REG_PC\n")
    paths={};bindings=[]
    for name,relative,header in [
        ("c1_execute","Tests/CameraLifecycleC1/run_tests.py",common+"images={}\nEXTRA_REGIONS=[(0xD0000000,0x800000),(0x24020000,0x10000)]\n"),
        ("media_execute","Tests/ApplicationV3/MediaLease/run_tests.py",common+"ENTRY=None\nOBSERVATIONS=()\n")]:
        source=(root/relative).read_text(encoding="utf-8-sig");tree=ast.parse(source)
        original=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=="execute")
        fragment="".join(source.splitlines(keepends=True)[original.lineno-1:original.end_lineno])
        data=(header+"\n"+fragment+"\n").encode("utf-8")
        rebuilt=next(n for n in ast.parse(data).body if isinstance(n,ast.FunctionDef) and n.name=="execute")
        if ast.dump(original,include_attributes=False)!=ast.dump(rebuilt,include_attributes=False):
            raise IntegrityError("original execution function AST was modified")
        path=generated/(name+".py");path.write_bytes(data);paths[name]=str(path)
        bindings.append({"path":str(path),"sha256":raw_sha256(path),"source":relative,"source_sha256":raw_sha256(root/relative),
            "original_ast_sha256":hashlib.sha256(ast.dump(original,include_attributes=False).encode()).hexdigest(),"kind":"original_function_ast_unchanged"})
    relative="Tests/ApplicationV3/run_tests.py";source=(root/relative).read_text(encoding="utf-8-sig");tree=ast.parse(source)
    loop=next(n for n in ast.walk(tree) if isinstance(n,ast.For) and isinstance(n.target,ast.Name) and n.target.id=="scenario")
    chain=next(n for n in loop.body if isinstance(n,ast.If))
    tail=next(n for n in loop.body if isinstance(n,ast.If) and n is not chain)
    segments=[textwrap.dedent("".join(source.splitlines(keepends=True)[node.lineno-1:node.end_lineno])) for node in (chain,tail)]
    wrapper="import sys\nfrom pathlib import Path\n\ndef run_case(harness,name,scenario,optimization,output,ROOT):\n"+"\n".join(textwrap.indent(s,"    ") for s in segments)+"\n    return row\n"
    function=next(n for n in ast.parse(wrapper).body if isinstance(n,ast.FunctionDef))
    for before,after in zip((chain,tail),function.body[:2]):
        if ast.dump(before,include_attributes=False)!=ast.dump(after,include_attributes=False):
            raise IntegrityError("original observer/trace AST was modified")
    path=generated/"v3_observers.py";path.write_bytes(wrapper.encode("utf-8"));paths["observers"]=str(path)
    bindings.append({"path":str(path),"sha256":raw_sha256(path),"source":relative,"source_sha256":raw_sha256(root/relative),
        "original_ast_sha256":hashlib.sha256("".join(ast.dump(n,include_attributes=False) for n in (chain,tail)).encode()).hexdigest(),
        "kind":"original_observer_and_trace_ast_unchanged"})
    #UVC 原入口把运行预算从三百万改为一千二百万，本处声明同一预算，不改优化或断言。
    relative="Tests/CameraMjpegStage03B/run_usb.py";source=(root/relative).read_text(encoding="utf-8-sig");tree=ast.parse(source)
    loop=next(n for n in tree.body if isinstance(n,ast.For) and isinstance(n.target,ast.Name) and n.target.id=="case")
    nodes=[]
    for node in loop.body:
        if isinstance(node,ast.Expr) and isinstance(node.value,ast.Call) and isinstance(node.value.func,ast.Name) and node.value.func.id=="print":continue
        nodes.append(node)
    class Budget(ast.NodeTransformer):
        def visit_keyword(self,node):
            if node.arg=="count" and isinstance(node.value,ast.Constant) and node.value.value==3000000:
                node.value=ast.Constant(value=12000000)
            return node
    original_ast=hashlib.sha256(ast.dump(ast.Module(body=nodes,type_ignores=[]),include_attributes=False).encode()).hexdigest()
    body=Budget().visit(ast.Module(body=nodes,type_ignores=[]));ast.fix_missing_locations(body)
    wrapper=common+"\ndef execute(entry,sections,case):\n    rows=[]\n"+textwrap.indent(ast.unparse(body),"    ")+"\n    return rows[-1],u\n"
    path=generated/"uvc_execute.py";path.write_bytes(wrapper.encode("utf-8"));paths["uvc_execute"]=str(path)
    bindings.append({"path":str(path),"sha256":raw_sha256(path),"source":relative,"source_sha256":raw_sha256(root/relative),
        "original_ast_sha256":original_ast,"effective_ast_sha256":hashlib.sha256(ast.dump(body,include_attributes=False).encode()).hexdigest(),
        "kind":"original_uvc_body_with_declared_12000000_instruction_budget","original_budget":3000000,"effective_budget":12000000,
        "budget_authority":"Tests/ApplicationV3/UvcReader/run_tests.py"})
    return paths,bindings


def discover(repo: Path | str,profile: str,optimization: str) -> dict:
    if profile not in PROFILES or optimization not in {"O0","O2"}:
        raise IntegrityError("unknown V3 profile or implicit optimization")
    from .qspi_mock import _git
    repo=Path(repo).resolve();script,entry,folder,fixture=PROFILES[profile]
    inventory=_approved_inventory(repo)
    evidence="Tests/QspiFlashQ1/Integration/evidence_mainline_r1/"+("v3_history02/" if profile in HISTORY_PROFILES or profile=="usb_trace" else "v3_01/")+folder+"/results.json"
    if profile=="uvc_reader":evidence=evidence.removesuffix("/results.json")+"/"+optimization+"/reader_results.json"
    originals=[r for r in inventory["observations"] if r["evidence"]==evidence and (profile=="uvc_reader" or r["original"].get("optimization")==optimization)]
    support=_support()
    expected=(list(HISTORY_PROFILES[profile][5]) if profile in HISTORY_PROFILES else list(support.PRODUCT_IDS) if profile=="product" else list(support.RAW_IDS) if profile=="raw" else list(range(35 if profile=="media_lease" else 11 if profile=="uvc_reader" else 2)))
    ids=[r["original"].get("id",r["original"].get("case")) for r in originals]
    if ids!=expected:raise IntegrityError("original scenario selector does not match approved observation IDs")
    cases=[{"native_id":native,"original_test_id":f"{script}::{native}","display_name":r["original"].get("name",f"{profile}/{native}"),
            "historical_status":r["status"],"historical_evidence":r["evidence"],"historical_evidence_sha256":r["evidence_sha256"]} for native,r in zip(ids,originals)]
    from ..model import CaseSpec,validate_record
    bindings=[dict(binding) for binding in _fixture_bindings(repo)]
    assertion_paths=["Tests/ApplicationV3/"+fixture,script]
    assertion_paths += list(RECURSIVE_FIXTURE_SOURCES.get(profile,()))
    if profile in {"media_lease","dispatcher"}:assertion_paths.append("Tests/ApplicationV3/MediaLease/media_lease_test.c")
    if profile in HISTORY_PROFILES or profile=="usb_trace":
        assertion_paths += ["Tests/ApplicationV3/BoardProfiles/"+name for name in ("test_only.patch","board_smoke.h","record_board.h","prepare.py")]
    for path in assertion_paths:
        if not any(item["path"]==path for item in bindings):
            bindings.append({"path":path,"revision":REVISION,"sha256":hashlib.sha256(_git(repo,"show",REVISION+":"+path)).hexdigest()})
    fixture_bytes=_git(repo,"show",REVISION+":Tests/ApplicationV3/"+fixture)
    match=re.search(rb"(?m)^.*\b"+re.escape(entry.encode("ascii"))+rb"\s*\(",fixture_bytes)
    source_line=fixture_bytes[:match.start()].count(b"\n")+1 if match else 1
    for case in cases:
        spec=CaseSpec(suite_id="V3-"+profile.upper(),case_id=case["original_test_id"],display_name=case["display_name"],
            test_revision=REVISION,test_path="Tests/ApplicationV3/"+fixture,source_line=source_line,
            assertion_sources=bindings,profile=profile,required_capabilities=["ARMCC5","UNICORN_SOFTWARE_MODEL"],
            expected_terminal_marker="RETURN_0x01000000_R0_ZERO")
        validate_record("case_spec",spec.to_dict());case["case_spec"]=spec.to_dict()
    return {"schema_version":1,"profile":profile,"optimization":optimization,"entry":entry,"cases":cases,
            "legacy_entry":script,"legacy_entry_executed":False,"fixture":"Tests/ApplicationV3/"+fixture,
            "required_original_fixture_bindings":bindings,"execution_status":"NOT_RUN",
            "missing_observers":{},"observer_status":"ORIGINAL_AST_PRESERVED_NOT_EXECUTED","hardware":"NOT_RUN"}


def prepare(repo: Path | str,workspace: Path | str,profile: str,optimization: str,*,product_revision: str=REVISION,variant: str="candidate",shared_product_snapshot: dict | None=None,shared_historical_snapshot: dict | None=None,runtime_inputs: dict | None=None) -> dict:
    """物化冻结输入并生成明确配置；本函数不编译或运行产品测试。"""
    repo,workspace=Path(repo).resolve(),Path(workspace).resolve()
    discovered=discover(repo,profile,optimization)
    workspace.mkdir(parents=True,exist_ok=False)
    if shared_product_snapshot is None:
        product=materialize(repo,product_revision,workspace/"product",paths=PREFIXES)
    else:
        from ..snapshot import InputSnapshot
        shared=shared_product_snapshot
        if shared["revision"]!=product_revision:
            raise IntegrityError("shared V3 snapshot revision differs from requested frozen input")
        product=InputSnapshot(Path(shared["root"]),shared["revision"],shared["input_set_id"],tuple(shared["files"]),
            Path(shared["manifest_path"]) if shared.get("manifest_path") else None,shared.get("git_read_context"))
        verify_snapshot(product)
    root=product.root;support=_support();script,entry,folder,fixture=PROFILES[profile]
    sources=[];flags=[];per_source={};generated=[]
    historical_snapshot=None
    if profile in HISTORY_PROFILES or profile=="usb_trace":
        if shared_historical_snapshot is None:
            root,generated,historical_snapshot=_historical_tree(repo,root,workspace)
        else:
            historical_snapshot=shared_historical_snapshot
            verify_snapshot(historical_snapshot)
            root=Path(historical_snapshot["root"])
            generated=list(historical_snapshot["generated_inputs"])
    names={"ROOT":root,"HERE":root/Path(script).parent,"V3":root/"CM7/ApplicationV3"}
    tree=_tree(root/script)
    startup=profile in {"product","raw"} or profile in HISTORY_PROFILES
    if startup:
        c1=_tree(root/"Tests/CameraLifecycleC1/run_tests.py")
        flags=[str(x) for x in _assignment(c1,"cc",names)[1:] if str(x)!="-O0"]
        includes=[root/x for x in _loop_values(c1,"inc",names) if x not in {"CM7/Application","CM7/Application/Tasks"}]
        includes.extend(root/x for x in ["CM7/Platform/Network/Driver","CM7/Platform/Network/LwIP","CM7/Platform/Network/Transport",
            "ThirdParty/lwip/src/include","CM7/Service/Network","CM7/ApplicationV3/Core","CM7/ApplicationV3/Tasks","CM7/ApplicationV3/Runtime"])
        if profile not in HISTORY_PROFILES:includes.append(root/"Tests/ApplicationV3/BoardProfiles")
        flags += ["-DETH_NETWORK_SERVICE","--split_sections"]
        history=HISTORY_PROFILES.get(profile)
        smoke,stress=(history[1],history[2]) if history else (0,0)
        flags += [f"-DAPP_V3_BOARD_SMOKE={smoke}",f"-DAPP_V3_BOARD_STRESS={stress}"]
        if history is None:flags.append("-DAPP_V3_VERIFY_PRODUCT=1")
        if profile in {"raw","history_raw"}:flags.append("-DAPP_V3_RAW_UVC_TEST=1")
        if history and history[3]:flags += ["-DAPP_V3_RECORD_BOARD_TEST=1","-DAPP_VIDEO_MJPEG_MODE=1","-DAPP_STORAGE_PARTITION=1"]
        if history and history[4]:flags.append("-DAPP_V3_JOINT_BOARD_TEST=1")
        constants={}
        for node in _tree(root/"Tests/Ethernet/e4_sources.py").body:
            if isinstance(node,ast.Assign) and len(node.targets)==1 and isinstance(node.targets[0],ast.Name):
                constants[node.targets[0].id]=_value(node.value,constants)
        sources=[root/p for p in support.STARTUP_SOURCES]
        sources += [root/p for group in support.NETWORK_GROUPS for p in constants[group]]
        sources += [root/p for p in support.STARTUP_TAIL]
        sources += sorted((root/"CM7/ApplicationV3/Runtime").glob("*.c"))
        kernel=root/"Middlewares/Third_Party/FreeRTOS/Source"
        sources += [kernel/"queue.c",kernel/"list.c"]
        per_source[str(kernel/"queue.c")]=["-DxQueueGenericSend=Test_RealQueueSend"]
        per_source[str(root/"CM7/ApplicationV3/Runtime/service_event_loop.c")]=["-DAppV3EventLoop_Subscribe=Test_RealEventSubscribe"]
        scatter=support.SCATTER_C1
    elif profile=="uvc_reader":
        usb=_tree(root/"Tests/CameraMjpegStage03B/run_usb.py")
        flags=[str(v) for v in _assignment(usb,"cc",names)[1:] if str(v)!="-O0"]
        flags += ["-DAPP_V3_RAW_UVC_TEST=1"]
        includes=[root/p for p in _loop_values(usb,"inc",names)]+[root/"CM7/ApplicationV3/Core"]
        sources=[root/p for p in ["Tests/ApplicationV3/UvcReader/reader_test.c","CM7/ApplicationV3/Core/video_config.c",
            "CM7/Platform/Sync/platform_sync.c","CM7/Service/USB/usb_uvc_desc.c","CM7/Service/USB/usb_uvc_payload.c"]]
        sources+=sorted((root/"Middlewares/ST/STM32_USB_Device_Library/Core/Src").glob("*.c"))
        pcd=root/"Drivers/STM32H7xx_HAL_Driver/Src/stm32h7xx_hal_pcd.c"
        exports=re.findall(r"(?m)^(?:__weak\s+)?[\w *]+\b(HAL_PCD_\w+)\([^;{}]*\)\s*\{",pcd.read_text())
        per_source[str(pcd)]=["-D"+name+"=Stream_"+name for name in sorted(set(exports)) if not name.endswith("Callback") and name not in ["HAL_PCD_MspInit","HAL_PCD_MspDeInit"]]
        sources += [pcd,root/"Drivers/STM32H7xx_HAL_Driver/Src/stm32h7xx_ll_usb.c"]
        scatter=(root/"Tests/UsbDeviceStage1/test.sct").read_text(encoding="ascii")
    elif profile=="usb_trace":
        c1=_tree(root/"Tests/CameraLifecycleC1/run_tests.py")
        flags=[str(v) for v in _assignment(c1,"cc",names)[1:] if str(v)!="-O0"]+["-DAPP_V3_BOARD_SMOKE=2","-DAPP_V3_BOARD_STRESS=1"]
        includes=[root/p for p in _loop_values(c1,"inc",names)]
        sources=[root/"Tests/ApplicationV3/usb_platform_trace_test.c",root/"CM7/Platform/Sync/platform_sync.c"]
        sources+=sorted((root/"Middlewares/ST/STM32_USB_Device_Library/Core/Src").glob("*.c"))
        scatter=(root/"Tests/UsbDeviceStage1/test.sct").read_text(encoding="ascii")
    else:
        flags=["--cpu","Cortex-M7","--c99","--split_sections"]
        includes=(_loop_values(tree,"include",names) if profile=="media_lease" else [root/p for p in _assignment(tree,"includes",names)])
        if profile in {"media_lease","dispatcher"}:
            sources=[root/("Tests/ApplicationV3/"+fixture),root/"CM7/Media/Camera/camera_mjpeg_fifo.c"]
            per_source[str(sources[0])]=["-I",str(root/"Tests/CameraStreamState/stubs")]
            per_source[str(sources[1])]=["-D__disable_irq=Test_FifoDisableIrq","-I",str(root/"Tests/MjpegSdramFifo/stubs")]
        else:
            sources=[root/p for p in ["Tests/ApplicationV3/StorageFs/storage_fs_test.c","CM7/Platform/Storage/storage_fs.c",
                "CM7/Platform/Storage/diskio.c","CM7/Service/Storage/mjpeg_avi.c","Middlewares/Third_Party/FatFs/ff.c"]]
            call=next(n for n in ast.walk(tree) if isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and n.func.attr=="write_text")
            stub=_value(call.args[0],{}).encode("ascii");path=workspace/"generated/stm32h7xx.h";path.parent.mkdir();path.write_bytes(stub)
            generated.append({"path":str(path),"sha256":raw_sha256(path),"source":script,"kind":"original_literal_stub"})
            flags += ["-D__disable_irq=Test_DisableIrq","-I",str(path.parent)]
        scatter=(root/"Tests/CameraStreamState/test.sct").read_text(encoding="ascii")
    for path in includes:flags.extend(["-I",str(path)])
    helpers,helper_bindings=_legacy_helpers(root,workspace/"generated")
    generated.extend(helper_bindings)
    if len(set(sources))!=len(sources) or any(not p.is_file() or not p.is_relative_to(root) for p in sources):
        raise IntegrityError("source list duplicate, missing or outside snapshot")
    source_bindings=[{"path":p.relative_to(root).as_posix(),"sha256":raw_sha256(p)} for p in sources]
    for binding in discovered["required_original_fixture_bindings"]:
        if raw_sha256(root/binding["path"])!=binding["sha256"]:raise IntegrityError("original V3 fixture differs from frozen Git bytes")
    runner_root=Path(__file__).resolve().parents[2]
    runner_sources=[{"path":p.relative_to(runner_root).as_posix(),"sha256":raw_sha256(p)} for folder in ("tir","fixtures") for p in sorted((runner_root/folder).rglob("*.py"))]
    def logical(value):
        text=str(value);path=Path(text)
        if path.is_absolute() and path.is_relative_to(root):return "product/"+path.relative_to(root).as_posix()
        if path.is_absolute() and path.is_relative_to(workspace/"generated"):return "generated/"+path.relative_to(workspace/"generated").as_posix()
        return text
    link_flags=["--no_scanlib"] if profile=="uvc_reader" else ["--keep=*(.framework_init)"] if profile=="usb_trace" else []
    configuration={"profile":profile,"optimization":optimization,"snapshot":product.input_set_id,
        "runtime_id":runtime_inputs["runtime_id"] if runtime_inputs else None,
        "historical_snapshot_id":historical_snapshot["input_set_id"] if historical_snapshot else None,"link_flags":link_flags,
        "sources":source_bindings,"flags":[logical(s) for s in flags],"per_source":{logical(k):[logical(s) for s in v] for k,v in per_source.items()},
        "generated":[{**g,"path":"generated/"+Path(g["path"]).name} for g in generated],"entry":entry,"cases":discovered["cases"],
        "scatter_sha256":hashlib.sha256(scatter.encode("ascii")).hexdigest(),"runner_sources":runner_sources}
    result={**discovered,"variant":variant,"product_revision":product_revision,"runtime_inputs":runtime_inputs,"input_set_id":structural_digest("tir.v3-product-input",configuration),"configuration":configuration,
            "product_snapshot":product.to_dict(),"historical_snapshot":historical_snapshot,"sources":[str(p) for p in sources],"flags":flags,"per_source_flags":per_source,
            "scatter_text":scatter,"generated_inputs":generated,"entry":entry,"link_flags":link_flags,
            "helpers":helpers,"product_root":str(root),"image_name":"app_v3_"+optimization if startup else optimization,
            "observations":["g_failure","g_checks"] if profile=="storage_fs" else ["g_failure","g_checks","g_stream_size","g_capture_size","g_lease_size"] if not startup else []}
    (workspace/"prepared.json").write_bytes(canonical_bytes(result)+b"\n")
    verify_snapshot(product)
    return result


def _bound_case_specs(prepared,tools):
    """发布前复核原始断言字节，只把实际捕获产物引用写入 CaseSpec。"""
    from ..model import validate_record
    result={}
    for case in prepared["cases"]:
        spec=copy.deepcopy(case["case_spec"]);sources=[]
        for original in spec["assertion_sources"]:
            path=Path(prepared["product_snapshot"]["root"])/original["path"]
            if raw_sha256(path)!=original["sha256"]:raise IntegrityError("original V3 CaseSpec source changed")
            bound=tools._bind(path,"assertion_source")
            sources.append({"source_path":original["path"],"revision":original["revision"],
                "artifact_ref":bound["artifact_ref"],"sha256":bound["sha256"],"bytes":bound["bytes"]})
        spec["assertion_sources"]=sources;validate_record("case_spec",spec);result[case["native_id"]]=spec
    return result


def run_prepared(runner,prepared: dict,*,dependencies=(),deadline_ms=600000) -> dict:
    """未来由通过门禁的正式 Runner 调用；无自动重试、下载或故障注入。"""
    from ..toolchain import ArmToolchain
    from ..planner import bind_build_plan
    from ..model import CaseResult,validate_record
    from ..evidence import RecordStore,freeze_build_spec
    from ..runtime_inputs import verify_runtime,worker_environment,comparison_files
    runtime=prepared.get("runtime_inputs")
    if not runtime:raise IntegrityError("V3 execution requires frozen runtime package inputs")
    verify_runtime(runtime)
    configuration=prepared["configuration"]
    cell=f"v3/{prepared['profile']}/{prepared['variant']}/{prepared['optimization']}"
    units=[structural_digest("tir.v3-unit",{"cell_id":cell,"source":binding,"configuration":configuration}) for binding in configuration["sources"]]
    link_id=structural_digest("tir.v3-link",{"cell_id":cell,"units":units,"entry":prepared["entry"]})
    build_ref=f"inputs/buildplans/{link_id}.json"
    descriptors=[]
    for unit,source,physical in zip(units,configuration["sources"],prepared["sources"]):
        digest=raw_sha256(physical)
        if digest!=source["sha256"]:raise IntegrityError("V3 source changed before plan freeze")
        descriptors.append({"unit_id":unit,"kind":"COMPILE","source":{"logical_path":f"product/{digest}/{Path(physical).name}","sha256":digest},
            "effective_config_digest":structural_digest("tir.v3-compile-config",{"optimization":prepared["optimization"],"flags":configuration["flags"],
                "file_flags":configuration["per_source"].get("product/"+source["path"],[])})})
    full_units,full_links=bind_build_plan(descriptors,{link_id:units},cell_id=cell,input_set_id=prepared["input_set_id"],target="CM7_HOST_TEST",
        mode="COEX",entry=prepared["entry"],scatter_digest=configuration["scatter_sha256"],build_spec_ref=build_ref)
    build_digest=freeze_build_spec(runner.root,build_ref,{"schema_version":1,"expected_units":full_units,"expected_links":full_links,"configuration":configuration})
    attempt=runner.attempts.allocate(cell,prepared["input_set_id"],build_digest,units,[link_id],build_spec_ref=build_ref,
        expected_units=full_units,expected_links={link_id:full_links[0]["ordered_unit_inputs"]},expected_link_specs=full_links)
    folder=runner.root/"attempts"/attempt["attempt_id"];scatter=folder/"test.sct"
    #按冻结字节输出，避免 Windows 换行转换使实际 Scatter 与计划摘要不一致。
    scatter.write_bytes(prepared["scatter_text"].encode("ascii"))
    deadline=time.monotonic_ns()+deadline_ms*1_000_000
    class Budget:
        log=runner.log;attempts=runner.attempts
        def spawn(self,*args,**kwargs):
            remaining=(deadline-time.monotonic_ns())//1_000_000
            if remaining<=0:raise TimeoutError("V3 total transaction budget exhausted")
            kwargs["timeout_ms"]=min(kwargs.get("timeout_ms",remaining),remaining)
            return runner.processes.spawn(*args,**kwargs)
    tools=ArmToolchain(Budget(),runner.root,{"cell_id":cell,"input_set_id":prepared["input_set_id"],"attempt_id":attempt["attempt_id"],"expected_links":{link_id:units}})
    compiled=[]
    for index,(source,unit) in enumerate(zip(prepared["sources"],units)):
        record=tools.compile(source,folder/f"unit_{index:03d}.o",prepared["flags"]+prepared["per_source_flags"].get(source,[]),prepared["optimization"],unit)
        compiled.append(record)
        if record["status"]!="SUCCEEDED" or record["validation_status"]!="VALID":break
    linked=None;observations=None;process=None
    if len(compiled)==len(units) and all(r["status"]=="SUCCEEDED" for r in compiled):
        linked=tools.link(compiled,folder/(prepared["image_name"]+".axf"),prepared.get("link_flags",[]),link_id,scatter,prepared["entry"])
    if linked and linked["status"]=="SUCCEEDED" and linked["validation_status"]=="VALID":
        source_root=Path(__file__).resolve().parents[2];runner_copy=folder/"runner_source"
        for binding in configuration["runner_sources"]:
            source=source_root/binding["path"]
            if raw_sha256(source)!=binding["sha256"]:raise IntegrityError("V3 runner input changed")
            dest=runner_copy/binding["path"];dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(source.read_bytes())
        request=folder/"request.json";request.write_bytes(canonical_bytes({k:prepared[k] for k in ("profile","optimization","entry","cases","observations","helpers","product_root","image_name")})+b"\n")
        output=folder/"observations.json"
        process=Budget().spawn([sys.executable,"-m","tir.adapters.v3_product","--axf",str(folder/(prepared["image_name"]+".axf")),"--request",str(request),"--output",str(output),"--optimization",prepared["optimization"]],runner_copy,
            attempt_id=attempt["attempt_id"],role="EMULATE",timeout_ms=deadline_ms,
            environment={**worker_environment(runtime),"PYTHONPATH":os.pathsep.join([str(runner_copy),runtime["pythonpath"]]),"PYTHONIOENCODING":"utf-8"})
        if output.exists():observations=strict_loads(output.read_bytes())
    verify_snapshot(prepared["product_snapshot"])
    verify_runtime(runtime)
    if prepared.get("historical_snapshot"):verify_snapshot(prepared["historical_snapshot"])
    for generated in prepared["generated_inputs"]:
        if raw_sha256(generated["path"])!=generated["sha256"]:raise IntegrityError("V3 generated stub changed")
    for binding in configuration["runner_sources"]:
        if raw_sha256(Path(__file__).resolve().parents[2]/binding["path"])!=binding["sha256"]:
            raise IntegrityError("V3 Runner changed during execution")
    closure=runner.attempts.finish(attempt["attempt_id"])
    rows=observations["cases"] if observations else [{**c,"status":"NOT_RUN","reason":"compile/link/emulation precondition failed"} for c in prepared["cases"]]
    if observations:
        expected=[c["native_id"] for c in prepared["cases"]]
        if observations["profile"]!=prepared["profile"] or observations["optimization"]!=prepared["optimization"] or [c["native_id"] for c in rows]!=expected:
            raise IntegrityError("V3 observer result identity/coverage mismatch")
        if any(observations.get(key,{}).get("status")!="PASS" or observations.get(key,{}).get("runtime_id")!=runtime["runtime_id"]
               for key in ("runtime_before","runtime_after")):
            raise IntegrityError("V3 worker runtime load attestation is incomplete")
    if process and (process["termination_reason"]!="EXITED" or not process["tree_reaped"] or process["validation_status"]!="VALID"
                    or process["exit_code"]!=(0 if observations and observations["status"]=="PASS" else 1)):
        rows=[{**c,"status":"INVALID","reason":"emulator process evidence invalid"} for c in rows]
    raw_refs=[]
    raw_refs.append({"artifact_ref":runtime["manifest"]["artifact_ref"],"sha256":runtime["manifest"]["sha256"],"kind":"RUNTIME_INPUT_MANIFEST"})
    if process:
        for role in ("stdout_artifact","stderr_artifact"):
            artifact=process[role];reference=artifact if isinstance(artifact,str) else artifact.get("path",artifact.get("artifact_ref"))
            if not reference:raise IntegrityError("V3 emulator raw stream path missing")
            path=Path(reference);path=path if path.is_absolute() else runner.root/path
            bound=tools._bind(path,"raw_process_stream")
            raw_refs.append({"artifact_ref":bound["artifact_ref"],"sha256":bound["sha256"],"kind":"RAW_LOG","bytes":bound["bytes"]})
    if observations:
        bound=tools._bind(folder/"observations.json","original_observations")
        raw_refs.append({"artifact_ref":bound["artifact_ref"],"sha256":bound["sha256"],"kind":"OBSERVATIONS","bytes":bound["bytes"]})
    if prepared.get("historical_snapshot"):
        original=prepared["historical_snapshot"]["raw_invocations"]
        if raw_sha256(original["physical_path"])!=original["sha256"]:raise IntegrityError("historical preparation command record changed")
        bound=tools._bind(Path(original["physical_path"]),"historical_preparation_commands")
        raw_refs.append({"artifact_ref":bound["artifact_ref"],"sha256":bound["sha256"],"kind":"PREPARATION_COMMANDS","bytes":bound["bytes"]})
    assertion_paths=[prepared["fixture"],prepared["legacy_entry"],
        *[binding["path"] for binding in prepared["required_original_fixture_bindings"]]]
    assertion_paths=list(dict.fromkeys(assertion_paths))
    source_binding={"test_source":"tests/original/"+prepared["fixture"],"assertion_sources":["tests/original/"+p for p in assertion_paths],
                    "expected_terminal_marker":"RETURN_0x01000000_R0_ZERO"}
    for path in assertion_paths:
        bound=tools._bind(Path(prepared["product_root"])/path,"assertion_source")
        raw_refs.append({"artifact_ref":bound["artifact_ref"],"sha256":bound["sha256"],"kind":"ASSERTION_SOURCE","bytes":bound["bytes"],"logical_path":"tests/original/"+path})
    case_specs=_bound_case_specs(prepared,tools)
    records=[];store=RecordStore(runner.root)
    for observed in rows:
        status=observed["status"];count=observed.get("assertion_count")
        core=CaseResult(cell_id=cell,case_id=observed["original_test_id"],lifecycle="COMPLETED" if observations else "NOT_RUN",status=status,
            cause_stage="EMULATE" if process else "LINK" if linked else "COMPILE",assertion_count=count,
            assertion_count_kind=observed.get("assertion_count_kind","NOT_RECORDED"),
            first_failure=None if status=="PASS" else {"original_failure":observed.get("first_failure"),"reason":observed.get("reason"),"observer_exception":observed.get("observer_exception")},
            terminal_marker_seen=observed.get("terminal_marker_seen",False),raw_artifact_refs=raw_refs,
            compile_record_ids=[r["record_id"] for r in compiled],link_record_ids=[linked["record_id"]] if linked else [],process_ids=[process["process_id"]] if process else [])
        validate_record("result",core.to_dict())
        record={**core.to_dict(),"record_id":structural_digest("tir.v3-case",{"attempt_id":attempt["attempt_id"],"native_id":observed["native_id"]}),
            "record_type":"CaseResult","suite_id":"V3-"+prepared["profile"].upper(),"profile":prepared["profile"],"optimization":prepared["optimization"],
            "attempt_id":attempt["attempt_id"],"input_set_id":prepared["input_set_id"],"native_case_id":observed["native_id"],
            "source_binding":source_binding,"terminal_marker":source_binding["expected_terminal_marker"] if status=="PASS" else None,
            "case_spec":case_specs[observed["native_id"]],"runtime_id":runtime["runtime_id"],
            "observations":{k:v for k,v in observed.items() if k not in {"elapsed_ns","case_spec"}},"hardware":"NOT_RUN"}
        path=store.put(record);record["raw_artifact_refs"] += [{"artifact_ref":path,"sha256":raw_sha256(runner.root/path),"kind":"CASE_RESULT"}]
        record["evidence_root"]=str(runner.root);records.append(record)
    result={"schema_version":1,"profile":prepared["profile"],"optimization":prepared["optimization"],"cell_id":cell,"attempt_id":attempt["attempt_id"],
            "cases":records,"status":"NEEDS_FIX" if closure["state"]!="SUCCEEDED" or any(c["status"] in {"FAIL","ERROR","TIMEOUT","INVALID"} for c in rows)
            else "NOT_VERIFIED" if any(c["status"]=="NOT_RUN" for c in rows) else "PASS","hardware":"NOT_RUN"}
    proof_files=[];proof_paths=set()
    def proof(path,logical,role):
        bound=tools._bind(path,"comparison_input")
        reference=bound["artifact_ref"]
        if reference in proof_paths:
            alias=folder/"comparison_aliases"/f"{len(proof_files):04d}.bin";alias.parent.mkdir(exist_ok=True)
            with alias.open("xb") as stream:stream.write(Path(path).read_bytes())
            if raw_sha256(alias)!=bound["sha256"]:raise IntegrityError("comparison alias content changed")
            reference=alias.relative_to(runner.root).as_posix()
        proof_paths.add(reference)
        proof_files.append({"path":reference,"logical_path":logical,"role":role,"bytes":bound["bytes"],"sha256":bound["sha256"]})
    for path in assertion_paths:
        proof(Path(prepared["product_root"])/path,"tests/original/"+path,"TEST" if path==prepared["fixture"] else "ASSERTION")
    for path in configuration["runner_sources"]:
        proof(Path(__file__).resolve().parents[2]/path["path"],"adapters/"+path["path"],"ADAPTER")
    for name,path in tools.tools.items():
        proof(Path(path),"tools/"+name+".exe","TOOL")
    proof_files.extend(comparison_files(runtime))
    for library in linked.get("resolved_libraries",[]) if linked else []:
        path=Path(library.get("physical_path",library.get("path","")))
        if path.is_file():proof(path,"tools/libraries/"+library["sha256"]+"/"+path.name,"TOOL")
    compare_config=folder/"comparison_configuration.json"
    compare_config.write_bytes(canonical_bytes({k:configuration[k] for k in ("profile","optimization","flags","per_source","entry","scatter_sha256","link_flags","runtime_id")})+b"\n")
    proof(compare_config,"tests/configuration.json","CONFIG")
    for generated in prepared["generated_inputs"]:
        proof(Path(generated["path"]),"tests/generated/"+Path(generated["path"]).name,"ASSERTION")
    from ..comparison_aliases import normalize_manifest
    comparison_input={"schema_version":1,"files":proof_files,
        "cases":[{k:r[k] for k in ("suite_id","profile","case_id","optimization","source_binding")} for r in records]}
    comparison_input,alias_ledger=normalize_manifest(runner.root,comparison_input)
    ledger_path=folder/"comparison_alias_ledger.json"
    ledger_path.write_bytes(canonical_bytes(alias_ledger)+b"\n")
    manifest=folder/"comparison_inputs.json"
    manifest.write_bytes(canonical_bytes(comparison_input)+b"\n")
    result["comparison_alias_ledger"]={"artifact_ref":ledger_path.relative_to(runner.root).as_posix(),"sha256":raw_sha256(ledger_path)}
    result["comparison_binding"]={"root":str(runner.root),"manifest":{"artifact_ref":manifest.relative_to(runner.root).as_posix(),"sha256":raw_sha256(manifest)}}
    (folder/"case_results.json").write_bytes(canonical_bytes(result)+b"\n")
    return result


def main(argv=None):
    parser=argparse.ArgumentParser(description="Isolated V3 ARM emulator; no board access")
    parser.add_argument("--axf",type=Path,required=True);parser.add_argument("--request",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True);parser.add_argument("--optimization",choices=("O0","O2"),required=True)
    args=parser.parse_args(argv);request=strict_loads(args.request.read_bytes())
    if request["optimization"]!=args.optimization:raise IntegrityError("V3 worker optimization metadata mismatch")
    from ..runtime_inputs import worker_attest
    before=worker_attest()
    result=_support().emulate(args.axf,request)
    result["runtime_before"]=before
    result["runtime_after"]=worker_attest()
    with args.output.open("xb") as stream:stream.write(canonical_bytes(result)+b"\n")
    return 0 if result["status"]=="PASS" else 1


if __name__=="__main__":
    raise SystemExit(main())
