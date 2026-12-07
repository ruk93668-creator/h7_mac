"""V3 隔离执行环境数据与原始终结条件；不是生产业务实现。"""
from __future__ import annotations

import struct
import time
from pathlib import Path

PRODUCT_IDS = (*range(24), 28, 29, *range(38, 53), *range(63, 75),
               *range(88, 96), 104, *range(105, 172))
RAW_IDS = tuple(range(75, 83))
MISSING_OBSERVERS = {}
SCATTER_C1 = ("LR_TEST 0x08000000 0x100000 { ER_TEST 0x08000000 { .ANY (+RO) } "
              "RW_NETWORK_JPEG 0x24020000 UNINIT 0xF000 { *(.network_jpeg) } "
              "RW_TEST 0x20000000 0x80000 { .ANY (+RW +ZI) } }\n")
STARTUP_SOURCES = (
    "Tests/ApplicationV3/startup_test.c", "Tests/ApplicationV3/hardware_fixture.c",
    "CM7/ApplicationV3/Core/app_main.c", "CM7/ApplicationV3/Core/app_tasks.c",
    "CM7/ApplicationV3/Core/app_services.c", "CM7/ApplicationV3/Core/app_messages.c",
    "CM7/ApplicationV3/Services/Camera/camera_service.c",
    "CM7/ApplicationV3/Services/Storage/storage_service.c",
    "CM7/ApplicationV3/Services/USB/usb_service.c",
    "CM7/ApplicationV3/Services/Network/network_service.c",
    "CM7/ApplicationV3/Services/Network/network_frames.c",
)
STARTUP_TAIL = ("Tests/ApplicationV3/network_fixture.c", "Tests/Ethernet/e6_jpeg_fixtures/e6_jpeg_fixtures.c",
    "Tests/Ethernet/network_board_acceptance.c", "CM7/ApplicationV3/Tasks/service_tasks.c")
NETWORK_GROUPS = ("PORT", "TRANSPORT", "SERVICE", "LWIP", "LWIP_DHCP", "LWIP_TCP", "UDP_VIDEO")


def emulate(axf: Path, request: dict) -> dict:
    """原执行函数和观察器来自冻结 AST；不会重写其业务断言。"""
    import importlib.util
    import sys
    from elftools.elf.elffile import ELFFile
    from unicorn.arm_const import UC_ARM_REG_PC

    def load(path, name):
        spec=importlib.util.spec_from_file_location(name,path)
        module=importlib.util.module_from_spec(spec)
        sys.modules[name]=module
        spec.loader.exec_module(module)
        return module

    with axf.open("rb") as stream:
        elf=ELFFile(stream)
        symbols={s.name:s["st_value"] for s in elf.get_section_by_name(".symtab").iter_symbols()}
        sections=[(s["sh_addr"],s.data()) for s in elf.iter_sections()
                  if s["sh_flags"] & 2 and s["sh_type"]=="SHT_PROGBITS" and s["sh_size"]]
    startup=request["entry"]=="AppV3_TestRun"
    trace=request["profile"]=="usb_trace"
    reader=request["profile"]=="uvc_reader"
    helper=load(request["helpers"]["uvc_execute" if reader else "c1_execute" if startup or trace else "media_execute"],"tir_v3_original_execute")
    original_uc=helper.Uc
    captured={}
    def observe_instance(*args,**kwargs):
        cpu=original_uc(*args,**kwargs)
        if trace:
            cpu.mem_map(0x40000000,0x100000)
            cpu.mem_map(0x58000000,0x100000)
        captured["cpu"]=cpu
        return cpu
    helper.Uc=observe_instance
    if startup:
        helper.images[request["image_name"]]=(symbols,sections)
        observers=load(request["helpers"]["observers"],"tir_v3_original_observers")
        root=Path(request["product_root"])
        sys.path.insert(0,str(root/"Tests/ApplicationV3"))
        class Harness:
            execute=staticmethod(helper.execute)
        harness=Harness()
    elif trace:
        helper.images[request["image_name"]]=(symbols,sections)
        helper.EXTRA_REGIONS=[]
    elif not reader:
        helper.ENTRY=request["entry"]
        helper.OBSERVATIONS=tuple(request["observations"])
    rows=[]
    for case in request["cases"]:
        captured.clear()
        native=case["native_id"];error=None;raw=None;started=time.monotonic_ns()
        try:
            if startup:
                raw=observers.run_case(harness,request["image_name"],native,request["optimization"],axf.parent,root)
            elif trace:
                raw=helper.execute(request["image_name"],request["entry"],native)
            elif reader:
                raw,_=helper.execute(symbols[request["entry"]],sections,native)
            else:
                raw=helper.execute((symbols,sections),native)
        except AssertionError as failure:
            error={"type":"AssertionError","message":str(failure)}
        except Exception as failure:
            error={"type":type(failure).__name__,"message":str(failure)}
        terminal=("cpu" in captured and captured["cpu"].reg_read(UC_ARM_REG_PC)==0x01000000)
        original_pass=bool(raw and raw["pass"])
        if error:
            status="FAIL" if error["type"]=="AssertionError" else "ERROR"
        elif raw.get("error"):
            status="ERROR"
        elif original_pass and terminal:
            status="PASS"
        elif not terminal:
            status="TIMEOUT"
        else:
            status="FAIL"
        count=(raw.get("assertions") if startup else raw.get("g_checks")) if raw else None
        rows.append({**case,"status":status,"original_observation":raw,"observer_exception":error,
            "assertion_count":count,"assertion_count_kind":"EXECUTED_COUNTER" if count is not None else "NOT_RECORDED",
            "first_failure":(error if error else raw.get("failure_line",raw.get("g_failure"))) if raw or error else None,
            "terminal_marker_seen":terminal,"original_pass_predicate":original_pass,
            "elapsed_ns":time.monotonic_ns()-started})
    return {"schema_version":1,"profile":request["profile"],"optimization":request["optimization"],
            "cases":rows,"hardware":"NOT_RUN","status":"PASS" if all(r["status"]=="PASS" for r in rows) else "NEEDS_FIX"}
