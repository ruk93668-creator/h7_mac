"""Audit M1 ARMCC MAP/static memory without touching hardware or build inputs.

Run with fresh output paths; previous failure reports are never overwritten.
The source MPU description is not a register readback or hardware PASS.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
MAIN = "851c1115fe097f7fd2e0bdcaa5f7b3f8c03feb71"
EXPECTED_CM7 = {
    "RW_IRAM1": (0x20000000, 0x1FFC0),
    "RW_ETH_MDIO_FAULT": (0x2001FFC0, 0x40),
    "RW_SDMMC_DMA": (0x24000000, 0x8000),
    "RW_ETHERNET_CPU": (0x24010000, 0x10000),
    "RW_NETWORK_JPEG": (0x24020000, 0xF000),
    "RW_ETHERNET_DMA": (0x24078000, 0x8000),
    "RW_SHARED": (0x38000000, 0x1000),
}
EXPECTED_CM4 = {
    "RW_IRAM1": (0x10000000, 0x48000),
    "RW_SHARED": (0x38000000, 0x1000),
}
STACKS = {
    "s_camera_stack": ("app_services.o", 1536, 3),
    "s_usb_stack": ("app_services.o", 2048, 4),
    "s_storage_stack": ("app_services.o", 2048, 1),
    "s_network_stack": ("app_services.o", 2048, 2),
    "s_control_stack": ("service_tasks.o", 768, 2),
    "s_ipc_stack": ("ipc_task.o", 512, 1),
    "s_idle_stack": ("platform_rtos.o", 256, 0),
}
NETWORK_OBJECT = re.compile(
    r"\b(?:network_service|network_frames|eth_(?:phy|dma|memory|mac|board_stm32h747|"
    r"netif|network|udp|udp_tx|tcp|transport|lwip_time|lwip_assert|execution|http|mjpeg|jpeg_copy|udp_video))\.o\b"
)
GENERATED_BATCH = re.compile(r"MDK-ARM/h7_mac_CM[47]\.BAT", re.I)
REGION = re.compile(
    r"Execution Region (\S+) \(Exec base: (0x[0-9a-f]+), Load base: (0x[0-9a-f]+), "
    r"Size: (0x[0-9a-f]+), Max: (0x[0-9a-f]+), ([^\r\n]+)\)", re.I
)
SYMBOL = re.compile(
    r"^\s+(\S+)\s+(0x[0-9a-f]+)\s+(Data|Number|Thumb Code|ARM Code)\s+"
    r"(\d+)\s+(\S+\.o)\(([^)]+)\)\s*$", re.I | re.M
)
LOAD = re.compile(r"Load Region (\S+) \(Base: (0x[0-9a-f]+), Size: (0x[0-9a-f]+), Max: (0x[0-9a-f]+),", re.I)


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def source_text(path: Path) -> str:
    raw = path.read_bytes()
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("gb18030")


def git(*args: str) -> str:
    return subprocess.check_output(["git", *args], cwd=ROOT).decode("utf-8").strip()


def add(checks: list, name: str, valid: bool, actual=None, expected=None) -> None:
    checks.append({"name": name, "status": "PASS" if valid else "FAIL", "actual": actual, "expected": expected})


def parse_map(text: str) -> dict:
    regions = {}
    for name, base, load, size, maximum, flags in REGION.findall(text):
        if name in regions:
            raise ValueError("duplicate execution region: " + name)
        regions[name] = {"base": int(base, 16), "load_base": int(load, 16), "size": int(size, 16),
                         "capacity": int(maximum, 16), "flags": flags}
    symbols = [dict(name=n, address=int(a, 16), kind=k, size=int(s), object=o, section=sect)
               for n, a, k, s, o, sect in SYMBOL.findall(text)]
    totals = {}
    for label, pattern in {
        "ro": r"Total RO\s+Size \(Code \+ RO Data\)\s+(\d+)",
        "ram": r"Total RW\s+Size \(RW Data \+ ZI Data\)\s+(\d+)",
        "rom": r"Total ROM Size \(Code \+ RO Data \+ RW Data\)\s+(\d+)",
    }.items():
        match = re.search(pattern, text)
        if match:
            totals[label] = int(match.group(1))
    grand = re.search(r"^\s*(\d+)\s+\d+\s+(\d+)\s+(\d+)\s+(\d+)\s+\d+\s+Grand Totals\s*$", text, re.M)
    if grand:
        totals.update(zip(("code", "ro_data", "rw_data", "zi_data"), map(int, grand.groups())))
    loads = [dict(name=n, base=int(b, 16), size=int(s, 16), capacity=int(m, 16)) for n,b,s,m in LOAD.findall(text)]
    return {"regions": regions, "symbols": symbols, "totals": totals, "load_regions": loads}


def symbol(parsed: dict, name: str, obj: str) -> dict | None:
    found = [s for s in parsed["symbols"] if s["name"] == name and s["object"].lower() == obj.lower()]
    return found[0] if len(found) == 1 else None


def region_checks(parsed: dict, expected: dict) -> list:
    checks = []
    for name, (base, maximum) in expected.items():
        region = parsed["regions"].get(name)
        add(checks, name + ": present", region is not None)
        if region is None:
            continue
        add(checks, name + ": base", region["base"] == base, region["base"], base)
        add(checks, name + ": capacity", region["capacity"] == maximum, region["capacity"], maximum)
        add(checks, name + ": fits", region["size"] <= maximum, region["size"], maximum)
    reservations = sorted((b, b+n, key) for key,(b,n) in expected.items())
    for left, right in zip(reservations, reservations[1:]):
        add(checks, "reserved regions do not overlap: " + left[2] + "/" + right[2], left[1] <= right[0])
    used = sorted((r["base"], r["base"]+r["size"], n) for n,r in parsed["regions"].items() if r["size"])
    for left, right in zip(used, used[1:]):
        add(checks, "used regions do not overlap: " + left[2] + "/" + right[2], left[1] <= right[0])
    return checks


def fixed_symbol(checks: list, parsed: dict, name: str, obj: str, address: int | None, size: int) -> dict | None:
    item = symbol(parsed, name, obj)
    add(checks, name + "@" + obj + ": unique", item is not None)
    if item is not None:
        add(checks, name + ": size", item["size"] == size, item["size"], size)
        if address is not None:
            add(checks, name + ": address", item["address"] == address, item["address"], address)
    return item


def audit_map(parsed: dict, text: str, cm7: bool) -> tuple[list, dict]:
    checks = region_checks(parsed, EXPECTED_CM7 if cm7 else EXPECTED_CM4)
    budget = {}
    add(checks, "MAP totals complete", all(k in parsed["totals"] for k in ("code","ro_data","rw_data","zi_data","rom","ram")))
    total=parsed["totals"]
    if all(k in total for k in ("code","ro_data","rw_data","zi_data","rom","ram","ro")):
        add(checks,"MAP RAM accounting",total["ram"]==total["rw_data"]+total["zi_data"])
        add(checks,"MAP RO accounting",total["ro"]==total["code"]+total["ro_data"])
        add(checks,"compressed ROM accounting",total["rom"]<=total["ro"]+total["rw_data"])
    add(checks, "one Flash load region", len(parsed["load_regions"]) == 1)
    if len(parsed["load_regions"]) == 1:
        load = parsed["load_regions"][0]
        expected_flash = 0x08000000 if cm7 else 0x08100000
        add(checks, "Flash bank", load["base"] == expected_flash, load["base"], expected_flash)
        add(checks, "Flash capacity", load["capacity"] == 0x100000, load["capacity"], 0x100000)
        add(checks, "Flash load fits", load["size"] <= load["capacity"], load["size"], load["capacity"])
    if not cm7:
        forbidden = sorted(set(NETWORK_OBJECT.findall(text)))
        add(checks, "CM4 excludes all network objects", not forbidden, forbidden, [])
        add(checks, "CM4 excludes network regions", not (set(EXPECTED_CM7)-set(EXPECTED_CM4)) & set(parsed["regions"]))
        return checks, budget
    fixed_symbol(checks, parsed, "s_jpeg", "network_frames.o", 0x24020000, 61440)
    fixed_symbol(checks, parsed, "g_eth_dma_memory", "eth_memory.o", 0x24078000, 12544)
    fixed_symbol(checks, parsed, "g_sdmmc_dma_buffer", "bsp_sdmmc_memory.o", 0x24000000, 32768)
    fixed_symbol(checks, parsed, "s_mdio_first", "eth_mac.o", 0x2001FFC0, 44)
    for region in ("RW_NETWORK_JPEG", "RW_ETHERNET_DMA", "RW_SDMMC_DMA", "RW_ETH_MDIO_FAULT"):
        row = parsed["regions"].get(region)
        add(checks, region + ": UNINIT", row is not None and "UNINIT" in row["flags"])
    stack_rows = []
    for name,(obj,words,priority) in STACKS.items():
        item = fixed_symbol(checks, parsed, name, obj, None, words*4)
        if item:
            stack_rows.append(dict(name=name, object=obj, words=words, bytes=item["size"], address=item["address"], priority=priority))
            add(checks, name + ": aligned(8)", item["address"] % 8 == 0)
    budget["stacks"] = stack_rows
    budget["total_stack_bytes"] = sum(r["bytes"] for r in stack_rows)
    tcb = fixed_symbol(checks, parsed, "s_ipc_tcb", "ipc_task.o", None, 76)
    fixed_symbol(checks, parsed, "s_idle_tcb", "platform_rtos.o", None, 76)
    controls = fixed_symbol(checks, parsed, "s_task_controls", "service_tasks.o", None, 6*76)
    if controls and tcb:
        budget["static_tcb_bytes"] = controls["size"]+2*tcb["size"]
        budget["static_task_type_bytes"] = tcb["size"]
        budget["application_tcb_slots"] = 6
        budget["application_created_tasks"] = 6
        budget["total_created_tasks_with_idle"] = 7
        budget["unused_reserved_tcb_slots"] = 1  # IPC has a dedicated existing TCB outside the common array.
        budget["total_static_tcb_slots"] = 8
        budget["common_created_tasks"] = 5
        budget["dedicated_ipc_tasks"] = 1
        budget["kernel_idle_tasks"] = 1
    for name,obj in (("s_slots","queue_pool.o"),("s_messages","queue_pool.o"),("s_signals","queue_pool.o"),
                     ("s_supervisor","service_tasks.o"),("s_network","network_service.o"),("g_network_status","network_service.o")):
        row = symbol(parsed,name,obj)
        add(checks, name + "@" + obj + ": budget symbol", row is not None)
        if row:
            budget[name+"@"+obj] = row
    return checks, budget


def stripped_function(text: str, name: str) -> str:
    text = re.sub(r"/\*.*?\*/|//[^\n]*", "", text, flags=re.S)
    match = re.search(r"\b"+re.escape(name)+r"\([^;{}]*\)\s*\{", text)
    if not match:
        raise ValueError("missing function: "+name)
    start=match.end()-1; depth=1; end=start+1
    while depth and end<len(text):
        depth += (text[end]=="{")-(text[end]=="}");end+=1
    if depth:
        raise ValueError("unclosed function: "+name)
    return re.sub(r"\s+","",text[start:end])


def audit_sources() -> dict:
    checks=[]
    names=("MDK-ARM/h7_mac.uvprojx","MDK-ARM/h7_mac_CM7_custom.sct","MDK-ARM/h7_mac_CM4_custom.sct",
           "CM7/Core/Src/main.c","CM7/Platform/Network/Driver/eth_memory.c","CM7/Platform/Network/Driver/eth_dma.h",
           "CM7/ApplicationV3/Core/app_services.c","CM7/ApplicationV3/Tasks/service_tasks.c",
           "CM7/ApplicationV3/Services/Network/network_frames.c","CM7/BSP/SDMMC/bsp_sdmmc_memory.c",
           "CM7/Platform/RTOS/FreeRTOSConfig.h","Common/Runtime/Inc/runtime_event.h")
    hashes={n:sha(ROOT/n) for n in names}
    for relative,expected in (("MDK-ARM/h7_mac_CM7_custom.sct",EXPECTED_CM7),("MDK-ARM/h7_mac_CM4_custom.sct",EXPECTED_CM4)):
        declared={name:(int(base,16),int(capacity,16)) for name,base,capacity in re.findall(
            r"^\s*(RW_\w+)\s+(0x[0-9a-fA-F]+)\s+(?:UNINIT\s+)?(0x[0-9a-fA-F]+)\s*$",source_text(ROOT/relative),re.M)}
        add(checks,relative+": exact reserved windows",declared==expected,declared,expected)
        spans=sorted((base,base+size,name) for name,(base,size) in declared.items())
        add(checks,relative+": reserved windows do not overlap",all(a[1]<=b[0] for a,b in zip(spans,spans[1:])))
    main=source_text(ROOT/"CM7/Core/Src/main.c")
    original=subprocess.check_output(["git","show",MAIN+":CM7/Core/Src/main.c"],cwd=ROOT).decode("gb18030")
    add(checks,"SDRAM Region2 function unchanged from main",stripped_function(main,"MPU_ConfigSdram")==stripped_function(original,"MPU_ConfigSdram"))
    mem=source_text(ROOT/"CM7/Platform/Network/Driver/eth_memory.c")
    config=stripped_function(mem,"eth_memory_configure")
    state={"SubRegionDisable":"0U"}; actual_regions=[]
    assignments=re.compile(r"region\.(\w+)=([^;]+);|HAL_MPU_ConfigRegion\(&region\);")
    for match in assignments.finditer(config):
        if match.group(1):state[match.group(1)]=match.group(2)
        else:actual_regions.append(state.copy())
    add(checks,"exactly three product Ethernet MPU regions",len(actual_regions)==3,len(actual_regions),3)
    for index,actual in enumerate(actual_regions):
        expected={"Enable":"MPU_REGION_ENABLE","Number":"MPU_REGION_NUMBER"+str(index+4),
            "BaseAddress":("ETH_DMA_BASE","0x24010000U","0x24020000U")[index] if index<3 else "INVALID",
            "Size":"MPU_REGION_SIZE_32KB" if index==0 else "MPU_REGION_SIZE_64KB",
            "AccessPermission":"MPU_REGION_FULL_ACCESS","DisableExec":"MPU_INSTRUCTION_ACCESS_DISABLE",
            "TypeExtField":"MPU_TEX_LEVEL1","IsShareable":"MPU_ACCESS_SHAREABLE" if index==0 else "MPU_ACCESS_NOT_SHAREABLE",
            "IsCacheable":"MPU_ACCESS_NOT_CACHEABLE" if index==0 else "MPU_ACCESS_CACHEABLE",
            "IsBufferable":"MPU_ACCESS_NOT_BUFFERABLE" if index==0 else "MPU_ACCESS_BUFFERABLE","SubRegionDisable":"0U"}
        add(checks,"Region"+str(index+4)+" exact inherited source attributes",actual==expected,actual,expected)
    services=source_text(ROOT/"CM7/ApplicationV3/Core/app_services.c")
    for role,stack,priority in (("CAMERA","s_camera_stack",3),("USB","s_usb_stack",4),("STORAGE","s_storage_stack",1),("NETWORK","s_network_stack",2)):
        pattern=r'RUNTIME_TARGET_'+role+r'\s*,\s*"[^\"]+"\s*,\s*\w+\s*,\s*'+stack+r'\s*,\s*STACK_WORDS\('+stack+r'\)\s*,\s*(\d+)U'
        match=re.search(pattern,services,re.S)
        add(checks,role+" task priority",match is not None and int(match.group(1))==priority,int(match.group(1)) if match else None,priority)
    tasks=source_text(ROOT/"CM7/ApplicationV3/Tasks/service_tasks.c")
    match=re.search(r'RUNTIME_TARGET_CONTROL,\s*"Control",.*?sizeof\(s_control_stack\[0\]\),\s*(\d+)U',tasks,re.S)
    add(checks,"CONTROL task priority",match is not None and int(match.group(1))==2,int(match.group(1)) if match else None,2)
    ipc=source_text(ROOT/"CM7/ApplicationV3/Tasks/ipc_task.c")
    match=re.search(r"#define\s+IPC_TASK_PRIORITY\s+(\d+)U",ipc)
    add(checks,"IPC task priority",match is not None and int(match.group(1))==1,int(match.group(1)) if match else None,1)
    add(checks,"DCache enabled after Framework setup",main.index("SCB_EnableDCache();")>main.index("Framework_InitRuntime();"))
    add(checks,"DCache remains a compile-time product setting","#ifdef ETH_NETWORK_SERVICE" in main and "SCB_EnableDCache();" in main)
    rtos=source_text(ROOT/"CM7/Platform/RTOS/FreeRTOSConfig.h")
    for macro,value in (("configSUPPORT_STATIC_ALLOCATION",1),("configSUPPORT_DYNAMIC_ALLOCATION",0),("configUSE_TIMERS",0)):
        add(checks,macro,re.search(r"#define\s+"+macro+r"\s+"+str(value)+r"\b",rtos) is not None)
    return {"status":"PASS" if all(c["status"]=="PASS" for c in checks) else "FAIL","checks":checks,"sha256":hashes,
            "mpu_hardware_readback":"NOT_RUN","parallel_hardware":"NOT_RUN",
            "default_off_static_effects":["NetworkTask/stack/TCB and queues remain allocated","MPU Region4/5/6 configured before business START",
              "DCache enabled after Framework setup even without Network START","AXI/MDIO scatter reservations remain allocated"],
            "mpu_source_contract":[
                {"region":2,"base":0xD0000000,"capacity":0x800000,"cacheable":False,"shareable":True,"execute":False},
                {"region":3,"base":0x24000000,"capacity":0x8000,"cacheable":False,"shareable":True,"execute":False},
                {"region":4,"base":0x24078000,"capacity":0x8000,"cacheable":False,"shareable":True,"execute":False},
                {"region":5,"base":0x24010000,"capacity":0x10000,"cacheable":True,"shareable":False,"execute":False,"tex":1,"bufferable":True},
                {"region":6,"base":0x24020000,"capacity":0x10000,"cacheable":True,"shareable":False,"execute":False,"tex":1,"bufferable":True}]}


def production_manifest_check(manifest: dict, reference: str) -> dict:
    names=sorted(n for n in manifest if n.startswith(("CM7/","CM4/","Common/","Platform/","Board/","Drivers/","Middlewares/","ThirdParty/","MDK-ARM/")) and not GENERATED_BATCH.fullmatch(n))
    requests="".join(reference+":"+name+"\n" for name in names).encode("utf-8")
    output=subprocess.check_output(["git","cat-file","--batch"],input=requests,cwd=ROOT)
    offset=0; changed=[]
    for name in names:
        end=output.index(b"\n",offset);header=output[offset:end];offset=end+1
        if header.endswith(b" missing"):
            changed.append({"path":name,"reason":"missing from frozen Git reference"});continue
        _,kind,size=header.rsplit(b" ",2);length=int(size)
        data=output[offset:offset+length];offset+=length+1
        actual=hashlib.sha256(data).hexdigest()
        if kind!=b"blob" or actual!=manifest[name]:changed.append({"path":name,"build_sha256":manifest[name],"git_sha256":actual})
    return {"status":"PASS" if names and not changed else "FAIL","reference_commit":reference,"files_checked":len(names),"mismatches":changed}


def source_delta_proof(before: dict, command: dict) -> dict:
    clone=Path(command["cwd"]).parent
    names=subprocess.check_output(["git","ls-files","--cached","--others","--exclude-standard","-z"],cwd=clone).split(b"\0")
    after={}
    for raw in names:
        if not raw:continue
        name=raw.decode("utf-8")
        path=clone/name
        if path.is_file() and not name.startswith(("Docs/","output/")) and not (name.startswith("MDK-ARM/_m1_") and name.endswith(".uvprojx")):
            after[name]=sha(path)
    changes=[]
    for name in sorted(set(before)|set(after)):
        if before.get(name)!=after.get(name):
            generated=GENERATED_BATCH.fullmatch(name) is not None
            changes.append({"path":name,"before_sha256":before.get(name),"after_sha256":after.get(name),"allowed_generated_batch_output":generated})
    return {"clone":str(clone),"before_files":len(before),"after_files":len(after),"changes":changes,
            "only_generated_batch_outputs":bool(changes) and all(c["allowed_generated_batch_output"] for c in changes),
            "production_changes_excluding_generated_batch": [c for c in changes if not c["allowed_generated_batch_output"]]}


def audit_target(folder: Path, cm7: bool, candidate: bool) -> dict:
    result_file=folder/"result.json"
    if not result_file.exists():
        return {"status":"NOT_RUN","path":str(folder),"reason":"result.json not yet generated"}
    build=json.loads(result_file.read_text(encoding="utf-8-sig"))
    artifact=build.get("artifacts",{}).get("map",{})
    path=Path(artifact.get("path",str(folder/("h7_mac_CM7.map" if cm7 else "h7_mac_CM4.map"))))
    if not path.is_file():
        return {"status":"NOT_RUN","path":str(path),"reason":"MAP missing","build_status":build.get("status")}
    text=path.read_text(encoding="utf-8",errors="replace");parsed=parse_map(text)
    if candidate:
        checks,budget=audit_map(parsed,text,cm7)
    else:
        # main has no network reserved regions; its existing linker still must fit and not overlap.
        expected=EXPECTED_CM4 if not cm7 else {"RW_IRAM1":(0x20000000,0x20000),"RW_SDMMC_DMA":(0x24000000,0x8000),"RW_SHARED":(0x38000000,0x1000)}
        checks=region_checks(parsed,expected);budget={}
        if cm7:
            for name,(obj,words,priority) in STACKS.items():
                if name!="s_network_stack":
                    fixed_symbol(checks,parsed,name,obj,None,words*4)
            fixed_symbol(checks,parsed,"s_task_controls","service_tasks.o",None,5*76)
            add(checks,"main has no Network stack",symbol(parsed,"s_network_stack","app_services.o") is None)
    command_file=folder/"command.json"; project_file=folder/"generated.uvprojx"
    add(checks,"build command preserved",command_file.is_file())
    add(checks,"generated Keil input preserved",project_file.is_file())
    configuration={}; command={}
    if command_file.is_file() and project_file.is_file():
        command=json.loads(command_file.read_text(encoding="utf-8-sig"))
        add(checks,"generated project SHA-256",command.get("generated_project_sha256")==sha(project_file),sha(project_file),command.get("generated_project_sha256"))
        expected_target="h7_mac_CM7" if cm7 else "h7_mac_CM4"
        add(checks,"selected target",command.get("selected_target")==expected_target,command.get("selected_target"),expected_target)
        tree=ET.parse(project_file).getroot();targets=tree.findall("./Targets/Target")
        add(checks,"both formal targets preserved",{t.findtext("TargetName") for t in targets}=={"h7_mac_CM7","h7_mac_CM4"})
        chosen=next((t for t in targets if t.findtext("TargetName")==expected_target),None)
        if chosen is not None:
            defines=chosen.findtext("./TargetOption/TargetArmAds/Cads/VariousControls/Define") or ""
            configuration={"target":expected_target,"defines":defines,"generated_project_sha256":sha(project_file)}
            add(checks,"network compile flag matches source baseline",("ETH_NETWORK_SERVICE" in defines)==(cm7 and candidate))
            if cm7:
                mode=0 if folder.name=="cm7_raw" else 1
                add(checks,"JPEG/Raw selection",("APP_VIDEO_MJPEG_MODE="+str(mode)) in defines,defines,mode)
                add(checks,"recorded JPEG/Raw selection",command.get("raw_mode")==mode,command.get("raw_mode"),mode)
        else:add(checks,"selected target exists",False)
        active_hooks=[f.tag+"="+str(f.text) for f in tree.iter() if re.fullmatch(r"RunUserProg[0-9]+",f.tag) and f.text not in (None,"0")]
        add(checks,"no external build/download hooks",not active_hooks,active_hooks,[])
    provenance=production_manifest_check(build.get("source_sha256",{}),git("rev-parse","HEAD") if candidate else MAIN)
    add(checks,"compiled production input manifest matches Git",provenance["status"]=="PASS",provenance)
    artifact_proof={}
    for extension in ("axf","hex","map"):
        recorded=build.get("artifacts",{}).get(extension,{})
        artifact_path=Path(recorded.get("path",str(folder/("missing."+extension))))
        actual_sha=sha(artifact_path) if artifact_path.is_file() else None
        valid=recorded.get("exists") is True and recorded.get("fresh") is True and actual_sha is not None and actual_sha==recorded.get("sha256")
        add(checks,extension+": fresh artifact with verified SHA-256",valid,actual_sha,recorded.get("sha256"))
        artifact_proof[extension]={"path":str(artifact_path),"exists":artifact_path.is_file(),"fresh_recorded":recorded.get("fresh"),"sha256":actual_sha,"status":"PASS" if valid else "FAIL"}
    add(checks,"native compiler errors",build.get("errors")==0,build.get("errors"),0)
    add(checks,"native compiler warnings",build.get("warnings")==0,build.get("warnings"),0)
    for name,key in (("code","code"),("ro","ro_data"),("rw","rw_data"),("zi","zi_data")):
        expected=build.get("size",{}).get(name)
        add(checks,"build/MAP "+name,parsed["totals"].get(key)==expected,parsed["totals"].get(key),expected)
    delta=source_delta_proof(build.get("source_sha256",{}),command) if command else {}
    native_ok=build.get("native_exit")==0 and build.get("errors")==0 and build.get("warnings")==0
    baseline_exception=(not candidate and build.get("status")=="FAIL" and build.get("source_stable") is False and
                        native_ok and delta.get("only_generated_batch_outputs") is True and provenance["status"]=="PASS")
    memory_status="PASS" if all(c["status"]=="PASS" for c in checks) else "FAIL"
    accepted_build_evidence=(build.get("status")=="PASS" and native_ok and build.get("source_stable") is True) or baseline_exception
    return {"status":"PASS" if memory_status=="PASS" and accepted_build_evidence else "FAIL",
            "memory_status":memory_status,"build_status":build.get("status"),"source_stable":build.get("source_stable"),"production_input_proof":provenance,
            "native_exit":build.get("native_exit"),"errors":build.get("errors"),"warnings":build.get("warnings"),
            "artifact_proof":artifact_proof,"source_delta_proof":delta,"baseline_metadata_exception":baseline_exception,
            "baseline_metadata_note":"Original build FAIL is retained; independent MAP comparison accepts native 0/0 + fresh hashed artifacts + frozen Git production inputs only when source delta contains generated BAT outputs exclusively." if baseline_exception else None,
            "map":str(path),"map_sha256":sha(path),"build_result":str(result_file),"build_result_sha256":sha(result_file),
            "checks":checks,"configuration":configuration,"regions":parsed["regions"],"totals":parsed["totals"],"load_regions":parsed["load_regions"],
            "static_budget":budget,"symbols":parsed["symbols"]}


def brief_target(row: dict) -> dict:
    return {k:v for k,v in row.items() if k!="symbols"}


def compare(candidate: dict, baseline: dict, cm7: bool) -> dict:
    if not candidate.get("totals") or not baseline.get("totals"):
        return {"status":"NOT_RUN","reason":"candidate or main MAP unavailable"}
    delta={k:candidate["totals"][k]-baseline["totals"][k] for k in candidate["totals"] if k in baseline["totals"]}
    named=[]
    keys=(("s_task_controls","service_tasks.o"),("s_supervisor","service_tasks.o"),
          ("s_slots","queue_pool.o"),("s_messages","queue_pool.o"),("s_signals","queue_pool.o"))
    if cm7:
        for n,o in keys:
            a=symbol(candidate,n,o);b=symbol(baseline,n,o)
            if a and b:named.append({"name":n,"object":o,"candidate_bytes":a["size"],"main_bytes":b["size"],"delta":a["size"]-b["size"]})
    return {"status":"PASS","delta":delta,"static_object_delta":named,
            "note":"ROM uses MAP compressed load-data accounting; RAM is RW+ZI, not reserved MPU capacity. A measured stack high-water mark is NOT_RUN."}


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open("x",encoding="utf-8",newline="\n") as stream:
        json.dump(payload,stream,ensure_ascii=False,indent=2);stream.write("\n")


def write_markdown(path: Path, report: dict, json_path: Path) -> None:
    lines=["# M1 内存与静态资源审计", "", "## 范围与状态", "",
        "本报告由 `Tests/Ethernet/M1/audit_memory.py` 从实际正式 ARMCC5 MAP、生成工程、构建JSON和冻结Git输入生成。未操作开发板。",
        "", f"- 内存审计：**{report['status']}**。", f"- 源码核验参考：`{report['source_commit']}`。",
        f"- main基线：`{report['main_commit']}`。", f"- 原始逐项证据：`{json_path.as_posix()}`。",
        "- MPU/DCache寄存器读回、并行外设、运行期任务栈水位：**NOT_RUN**。", "",
        "候选正式构建必须整体PASS。main历史构建的元记录FAIL原样保留；仅在原生exit0、0 Error/0 Warning、AXF/HEX/MAP均新鲜且现算SHA匹配、所有生产输入逐字节匹配851c111、源码清单差异仅含生成BAT时，独立接受其MAP作为增量比较基线。这不把原build FAIL改为PASS。", "",
        "## 正式构建及取证分层", "", "| 基线/目标 | 原生退出 | Error/Warning | 原build元状态 | 内存检查 | 生产输入Git校验 | BAT元例外 |", "|---|---:|---:|---|---|---|---|"]
    for label,key in (("候选","targets"),("main","main_targets")):
        for name,row in report[key].items():
            lines.append(f"| {label}/{name} | {row.get('native_exit','—')} | {row.get('errors','—')}/{row.get('warnings','—')} | {row.get('build_status',row['status'])} | {row.get('memory_status',row['status'])} | {row.get('production_input_proof',{}).get('status','NOT_RUN')} | {row.get('baseline_metadata_exception',False)} |")
    lines.extend(["", "所有构建与产物字段保留在JSON，未修改原始result.json。基线BAT变化的逐路径前后SHA：", "", "| main目标 | 变化路径 | before SHA-256 | after SHA-256 |", "|---|---|---|---|"])
    for name,row in report["main_targets"].items():
        for change in row.get("source_delta_proof",{}).get("changes",[]):
            lines.append(f"| {name} | `{change['path']}` | `{change['before_sha256']}` | `{change['after_sha256']}` |")
    lines.extend(["", "## 实际地址、容量及剩余空间", "", "区间为左闭右开。MPU窗口与链接已用容量分别列出；未START网络不会撤销这些静态保留。", "", "| 候选目标/Region | 起始 | 已用Bytes | 上限Bytes | 剩余Bytes |", "|---|---:|---:|---:|---:|"])
    for name,row in report["targets"].items():
        for region,r in row.get("regions",{}).items():
            if region.startswith("RW_"):
                lines.append(f"| {name}/{region} | `0x{r['base']:08X}` | {r['size']} | {r['capacity']} | {r['capacity']-r['size']} |")
    lines.extend(["", "`s_jpeg`唯一归属`network_frames.o(.network_jpeg)`：`0x24020000`、61440B，容量指完整JPEG。Region6覆盖64KiB，Scatter仅分配60KiB；余4KiB不是本轮可任意复用空间。",
        "", "`g_eth_dma_memory`：`0x24078000`、12544B。计算为两组4×32B描述符加两组4×1536B数据区；专用DMA窗口32KiB。DMA、lwIP CPU和私有JPEG区互不重叠。",
        "", "DTCM普通区止于`0x2001FFC0`，顶端64B保留首MDIO故障；实际记录44B，UNINIT。SDMMC保留原32KiB专用AXI IDMA缓冲，IPC保留原4KiB共享窗口。",
        "", "## MPU、DCache及外设边界", "", "| Region | 起始 | 容量Bytes | 属性 |", "|---|---:|---:|---|"])
    for region in report["source_audit"]["mpu_source_contract"]:
        attrs=("可缓存/不共享" if region["cacheable"] else "不可缓存/共享")+"/禁止执行"
        lines.append(f"| {region['region']} | `0x{region['base']:08X}` | {region['capacity']} | {attrs} |")
    lines.extend(["", "Region2仍为原8MiB SDRAM，函数有效内容与main一致。Camera JPEG FIFO为512KiB，另有两个8KiB丢弃块，位于既有SDRAM窗口内；这些固定物理缓冲不作为新数组计入MAP RW/ZI。未扩大SDRAM或修改原FIFO所有权算法。",
        "", "正式CM7定义ETH_NETWORK_SERVICE，因此即使未START，MPU4/5/6仍会配置，Framework完成SDMMC内存准备后仍开启DCache。此为明确静态副作用，不以业务开关为0推导零影响。SDMMC HAL IDMA只使用其不可缓存专用缓冲；USB为PIO且内部DMA禁用；Camera DMA仍使用不可缓存SDRAM；Ethernet DMA不直接读私有JPEG或PBUF。",
        "", "`eth_memory_valid()`运行时只证明Region4专用DMA地址/属性及覆盖检查；本轮源代码属性核验不冒充全部MPU/DCache实板读回。", "", "## ROM/RAM及增量", "", "| 目标 | 候选RO | main RO | 候选ROM | main ROM | ROM增量 | 候选RW+ZI | main RW+ZI | RAM增量 |", "|---|---:|---:|---:|---:|---:|---:|---:|---:|"])
    for name,comparison in report["comparison"].items():
        a=report["targets"][name].get("totals",{});b=report["main_targets"][name].get("totals",{});d=comparison.get("delta",{})
        lines.append(f"| {name} | {a.get('ro','—')} | {b.get('ro','—')} | {a.get('rom','—')} | {b.get('rom','—')} | {d.get('rom','—')} | {a.get('ram','—')} | {b.get('ram','—')} | {d.get('ram','—')} |")
    lines.extend(["", "ROM使用MAP的压缩后`Total ROM Size`，RAM使用`RW Data + ZI Data`。不能用Program Size的未压缩RW直接相加替代ROM，也不能把MPU预留上限相加当作已用RAM。具体Code/RO/RW/ZI及Flash load跨度在JSON保留。", "", "## 静态任务、TCB与队列", "", "以下来自候选CM7 JPEG真实符号，Raw使用同一预算并独立校验。", "", "| 任务栈 | Words | Bytes | 优先级 | 实际地址 |", "|---|---:|---:|---:|---:|"])
    budget=report["targets"].get("cm7_jpeg",{}).get("static_budget",{})
    for row in budget.get("stacks",[]):
        lines.append(f"| {row['name']} | {row['words']} | {row['bytes']} | {row['priority']} | `0x{row['address']:08X}` |")
    lines.extend(["", f"全部静态栈：{budget.get('total_stack_bytes','NOT_RUN')}B。新增Network栈8192B；原Camera/USB/Storage/Control/IPC/Idle尺寸与优先级均保持，未创建FreeRTOS Timer Task或动态内核堆。",
        "", f"真实ARMCC `StaticTask_t`：{budget.get('static_task_type_bytes','NOT_RUN')}B。公共TCB数组6槽加原IPC专用TCB和Idle TCB，合计{budget.get('static_tcb_bytes','NOT_RUN')}B、8个静态槽；实际创建7个任务含Idle。公共数组的IPC槽沿用原设计未使用，不能把8个分配槽误报为8个活动任务。",
        "", "静态对象增量（与同配置main MAP逐对象比较）：", "", "| 目标/对象 | main Bytes | 候选Bytes | 增量 |", "|---|---:|---:|---:|"])
    for name,row in report["comparison"].items():
        for item in row.get("static_object_delta",[]):
            lines.append(f"| {name}/{item['name']}@{item['object']} | {item['main_bytes']} | {item['candidate_bytes']} | {item['delta']} |")
    lines.extend(["", "队列池增加的固定槽与有效载荷不能按动态可用内存计算；发送背压仍返回BUSY/NO_RESOURCE。静态栈容量校验不等于运行期栈余量验证，硬件高水位与30分钟负载仍NOT_RUN。", "", "## 产物原始SHA-256", "", "| 基线/目标 | 产物 | SHA-256 |", "|---|---|---|"])
    for label,key in (("候选","targets"),("main","main_targets")):
        for name,row in report[key].items():
            for ext,artifact in row.get("artifact_proof",{}).items():
                lines.append(f"| {label}/{name} | {ext} | `{artifact['sha256']}` |")
    lines.extend(["", "## 重跑与未验证事项", "", "解析器正反向自测：`python -B Tests/Ethernet/M1/audit_memory.py --self-test`，37次断言。",
        "", "复跑须指定新的JSON输出路径以保留旧失败记录：", "", "```powershell",
        "python -B Tests/Ethernet/M1/audit_memory.py `",
        f"  --candidate-root \"{report['candidate_root']}\" `",
        f"  --main-root \"{report['main_root']}\" `",
        '  --output "Docs/Ethernet/Integration/M1_Evidence/MEMORY_AUDIT_RECHECK_01.json"', "```", "",
        "初次构建因UV4生成BAT进入源码清单而整体FAIL的JSON、原始MAP及初步审计记录均保留。候选最终结果使用新的清洁构建，未覆盖失败记录。",
        "", "MDIO新增66次超时根因仍NOT_PROVEN；25.673FPS只是100帧短测。本报告不改变H2最终STOP证据核对及H3/H4/H5、正式产品并行实板未完成状态，不批准合并、烧录或开启新的硬件阶段。", ""])
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open("x",encoding="utf-8",newline="\n") as stream:stream.write("\n".join(lines))


def self_test() -> int:
    count=0
    def check(valid):
        nonlocal count
        count+=1
        if not valid:raise AssertionError("parser assertion "+str(count))
    sample="""Execution Region RW_IRAM1 (Exec base: 0x20000000, Load base: 0x08010000, Size: 0x00000010, Max: 0x0001ffc0, ABSOLUTE)
    item 0x20000000 Data 16 item.o(.bss)
    s_jpeg 0x24020000 Data 61440 network_frames.o(.network_jpeg)
    s_jpeg 0x20010000 Data 56 bsp_dcmi.o(.bss)
    function 0x08000101 Thumb Code 42 item.o(i.function)
    1000 100 200 30 400 100 Grand Totals
    Total RO  Size (Code + RO Data) 1200 (1.17kB)
    Total RW  Size (RW Data + ZI Data) 430 (0.42kB)
    Total ROM Size (Code + RO Data + RW Data) 1220 (1.19kB)
    Load Region LR_IROM1 (Base: 0x08000000, Size: 0x1000, Max: 0x00100000, ABSOLUTE)
"""
    p=parse_map(sample)
    for k,v in (("base",0x20000000),("size",16),("capacity",0x1ffc0)):check(p["regions"]["RW_IRAM1"][k]==v)
    for k,v in (("code",1000),("ro_data",200),("rw_data",30),("zi_data",400),("ro",1200),("ram",430),("rom",1220)):check(p["totals"][k]==v)
    check(symbol(p,"s_jpeg","network_frames.o")["size"]==61440)
    check(symbol(p,"s_jpeg","bsp_dcmi.o")["size"]==56)
    check(symbol(p,"s_jpeg","missing.o") is None)
    check(len(p["symbols"])==4)
    check(p["load_regions"][0]["base"]==0x08000000)
    check(all(c["status"]=="PASS" for c in region_checks(p,{"RW_IRAM1":(0x20000000,0x1ffc0)})))
    check(any(c["status"]=="FAIL" for c in region_checks(p,{"RW_IRAM1":(0x20000004,0x1ffc0)})))
    check(any(c["status"]=="FAIL" for c in region_checks(p,{"RW_IRAM1":(0x20000000,8)})))
    check(any(c["status"]=="FAIL" for c in region_checks(p,{"missing":(0,10)})))
    check(any(c["status"]=="FAIL" for c in region_checks(p,{"RW_IRAM1":(0x20000000,0x1ffc0),"other":(0x20000004,10)})))
    for size in (61439,61441):
        checks=[];fixed_symbol(checks,p,"s_jpeg","network_frames.o",0x24020000,size)
        check(any(c["status"]=="FAIL" for c in checks))
    for obj in ("network_service.o","eth_udp_video.o","eth_mac.o","eth_board_stm32h747.o"):
        check(NETWORK_OBJECT.search(obj) is not None)
    for obj in ("bsp_dcmi.o","bsp_sdmmc_memory.o","usb_device.o"):
        check(NETWORK_OBJECT.search(obj) is None)
    for name in ("MDK-ARM/h7_mac_CM7.BAT","MDK-ARM/h7_mac_CM4.bat"):
        check(GENERATED_BATCH.fullmatch(name) is not None)
    for name in ("MDK-ARM/custom.BAT","CM7/h7_mac_CM7.BAT","CM7/Core/Src/main.c"):
        check(GENERATED_BATCH.fullmatch(name) is None)
    check(stripped_function("void f(void){ /*x*/ a(); //y\n}","f")=="{a();}")
    check(stripped_function("void f(void); void f(void) { if(a) {b();} }","f")=="{if(a){b();}}")
    try:parse_map(sample+sample);check(False)
    except ValueError:check(True)
    print(json.dumps({"status":"PASS","assertions":count,"hardware":"NOT_RUN"}))
    return 0


def main() -> int:
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate-root",type=Path,help="Directory containing cm7_jpeg/cm7_raw/cm4 build folders")
    parser.add_argument("--main-root",type=Path,help="Matching clean frozen-main build folders")
    parser.add_argument("--output",type=Path,help="Fresh JSON evidence path; never overwrite a previous run")
    parser.add_argument("--self-test",action="store_true")
    parser.add_argument("--markdown",type=Path,help="Optional fresh Markdown report path")
    args=parser.parse_args()
    if args.self_test:return self_test()
    if args.candidate_root is None or args.main_root is None or args.output is None:parser.error("--candidate-root, --main-root and --output are required")
    report={"schema":1,"tool":"Tests/Ethernet/M1/audit_memory.py","tool_sha256":sha(Path(__file__)),
            "source_commit":git("rev-parse","HEAD"),"main_commit":MAIN,"hardware":"NOT_RUN","source_audit":audit_sources(),
            "acceptance_scope":"Memory audit only. Candidate build must be overall PASS. Frozen-main metadata FAIL may be retained only for generated BAT-only source delta, with native exit0/0E0W and fresh AXF/HEX/MAP hashes plus byte-exact Git production input proof.",
            "candidate_root":str(args.candidate_root.resolve()),"main_root":str(args.main_root.resolve()),"targets":{},"main_targets":{},"comparison":{}}
    statuses=[report["source_audit"]["status"]]
    for key in ("cm7_jpeg","cm7_raw","cm4"):
        a=audit_target(args.candidate_root/key,key!="cm4",True)
        b=audit_target(args.main_root/key,key!="cm4",False)
        report["comparison"][key]=compare(a,b,key!="cm4")
        report["targets"][key]=brief_target(a);report["main_targets"][key]=brief_target(b)
        statuses.extend((a["status"],b["status"],report["comparison"][key]["status"]))
    report["status"]="FAIL" if "FAIL" in statuses else ("NOT_RUN" if "NOT_RUN" in statuses else "PASS")
    write_json(args.output,report)
    if args.markdown is not None:write_markdown(args.markdown,report,args.output)
    print(json.dumps({"status":report["status"],"output":str(args.output),"hardware":"NOT_RUN"}))
    return 0 if report["status"]=="PASS" else 1


if __name__=="__main__":
    raise SystemExit(main())
