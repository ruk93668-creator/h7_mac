"""原NetworkSupervisor断言的少量真实Service/lwIP软件路径，不改原夹具。"""
from pathlib import Path
import argparse
import hashlib
import importlib
import importlib.util
import json
import os
import re
import struct
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[3]
V3 = ROOT / "CM7/ApplicationV3"
LEGACY = ROOT / "Tests/ApplicationV3/NetworkSupervisor/network_supervisor_test.c"
CASES = (0, 3, 4, 5, 14, 18, 19, 24)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--dependencies", required=True, type=Path)
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    os.environ["C1_TEST_OUTPUT_ROOT"] = str(output)
    sys.path.insert(0, str(args.dependencies.resolve()))
    sys.path.insert(0, str(ROOT / "Tests/Ethernet"))
    from e4_sources import PORT, TRANSPORT, SERVICE, LWIP, LWIP_DHCP, LWIP_TCP, UDP_VIDEO
    spec = importlib.util.spec_from_file_location("ethernet_service_cortex", ROOT / "Tests/CameraLifecycleC1/run_tests.py")
    harness = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(harness)
    packages = {str(p.resolve()): sha(p) for folder in ("unicorn", "elftools")
                for p in (args.dependencies / folder).rglob("*")
                if p.is_file() and "__pycache__" not in p.parts}

    def attest():
        modules = []
        for name, module in sorted(sys.modules.items()):
            if name not in ("unicorn", "elftools") and not name.startswith(("unicorn.", "elftools.")):
                continue
            actual = getattr(module, "__file__", None)
            if actual:
                path = str(Path(actual).resolve())
                if path not in packages or sha(path) != packages[path]:
                    raise RuntimeError("Imported dependency outside bound package: " + name)
                modules.append({"module": name, "file": path, "sha256": sha(path)})
        native = str(Path(importlib.import_module("unicorn.unicorn_py3.unicorn").uclib._name).resolve())
        if native not in packages or sha(native) != packages[native]:
            raise RuntimeError("Unbound Unicorn native library")
        return {"python": {"file": sys.executable, "sha256": sha(sys.executable)}, "modules": modules,
                "native": {"file": native, "sha256": sha(native)}}

    runtime_before = attest()
    harness.EXTRA_REGIONS = [(0xD0000000, 0x800000), (0x24020000, 0x10000)]
    harness.sc.write_text(harness.sc.read_text().replace("RW_TEST 0x20000000",
        "RW_NETWORK_JPEG 0x24020000 UNINIT 0xF000 { *(.network_jpeg) } RW_TEST 0x20000000"))
    excludes = {ROOT / "CM7/Application", ROOT / "CM7/Application/Tasks"}
    flags = [v for i, v in enumerate(harness.cc) if v not in excludes and
             not (v == "-I" and harness.cc[i + 1] in excludes) and v not in ("-O0", "-O2")]
    for folder in ("CM7/Platform/Network/Driver", "CM7/Platform/Network/LwIP", "CM7/Platform/Network/Transport",
                   "ThirdParty/lwip/src/include", "CM7/Service/Network", "CM7/ApplicationV3/Core",
                   "CM7/ApplicationV3/Tasks", "CM7/ApplicationV3/Runtime", "Tests/ApplicationV3/BoardProfiles"):
        flags.extend(["-I", ROOT / folder])
    flags.extend(["-DETH_NETWORK_SERVICE", "-DAPP_V3_VERIFY_PRODUCT=1", "--split_sections",
                  "-DAPP_V3_BOARD_SMOKE=0", "-DAPP_V3_BOARD_STRESS=0"])
    kernel = ROOT / "Middlewares/Third_Party/FreeRTOS/Source"
    commands = []
    tools = {name: sha(Path("D:/32/ARM/ARMCC/Bin") / (name + ".exe")) for name in ("armcc", "armlink")}

    def run(command):
        if kernel / "queue.c" in command:
            command = [*command, "-DxQueueGenericSend=Test_RealQueueSend"]
        if V3 / "Runtime/service_event_loop.c" in command:
            command = [*command, "-DAppV3EventLoop_Subscribe=Test_RealEventSubscribe"]
        if Path(command[0]).name.lower() == "armlink.exe":
            command = [*command, "--keep=NetworkService_ReadProductStatus"]
        process = subprocess.run(list(map(str, command)), cwd=ROOT, capture_output=True)
        stdout = output / (str(len(commands)) + ".stdout.log")
        stderr = output / (str(len(commands)) + ".stderr.log")
        stdout.write_bytes(process.stdout)
        stderr.write_bytes(process.stderr)
        text = (process.stdout + process.stderr).decode("utf-8", errors="replace")
        errors = len(re.findall(r"\berror\s*:", text, re.I))
        warnings = len(re.findall(r"\bwarning\s*:", text, re.I))
        commands.append({"argv": list(map(str, command)), "exit_code": process.returncode,
                         "errors": errors, "warnings": warnings,
                         "stdout": {"path": str(stdout), "sha256": sha(stdout)},
                         "stderr": {"path": str(stderr), "sha256": sha(stderr)}})
        (output / "commands.json").write_text(json.dumps(commands, indent=2) + "\n", encoding="utf-8")
        if process.returncode or errors or warnings:
            raise RuntimeError(text or "Compiler/linker was not clean")
        return text

    harness.run = run
    sources = [LEGACY, ROOT / "Tests/ApplicationV3/hardware_fixture.c",
        *[V3 / p for p in ("Core/app_main.c", "Core/app_tasks.c", "Core/app_services.c", "Core/app_messages.c",
            "Services/Camera/camera_service.c", "Services/Storage/storage_service.c", "Services/USB/usb_service.c",
            "Services/Network/network_service.c", "Services/Network/network_product.c",
            "Services/Network/network_frames.c", "Tasks/service_tasks.c")],
        *[ROOT / p for p in PORT + TRANSPORT + SERVICE + LWIP + LWIP_DHCP + LWIP_TCP + UDP_VIDEO],
        ROOT / "Tests/ApplicationV3/network_fixture.c", ROOT / "Tests/Ethernet/e6_jpeg_fixtures/e6_jpeg_fixtures.c",
        ROOT / "Tests/Ethernet/network_board_acceptance.c", *sorted((V3 / "Runtime").glob("*.c")),
        kernel / "queue.c", kernel / "list.c"]
    watched = set(sources + [LEGACY.parent / "run_tests.py", LEGACY.parent.parent / "startup_test.c", Path(__file__)])
    inputs = {str(p.relative_to(ROOT)): sha(p) for p in sorted(watched)}
    (output / "source_manifest.json").write_text(json.dumps(inputs, indent=2) + "\n", encoding="utf-8")
    results = []
    error = None
    runtime_after = None
    try:
        for optimization in ("O0", "O2"):
            harness.cc = [*flags, "-" + optimization]
            name = "network_service_product_" + optimization
            harness.build(name, sources, "M1NetworkSupervisor_TestRun")
            for case in CASES:
                actual = []
                row = harness.execute(name, "M1NetworkSupervisor_TestRun", case,
                                      observe=lambda emulator, symbols: actual.append((emulator, symbols)),
                                      instruction_limit=12_000_000)
                emulator, symbols = actual[0]
                row["assertions"] = struct.unpack("<I", emulator.mem_read(symbols["g_m1_assertions"], 4))[0]
                row.pop("trace", None)
                row.update(optimization=optimization, case_id=case,
                           source="Tests/ApplicationV3/NetworkSupervisor/network_supervisor_test.c")
                results.append(row)
                print(optimization, case, row["pass"], row["failure_line"], flush=True)
                (output / "partial_results.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
        if any(sha(path) != digest for path, digest in packages.items()):
            raise RuntimeError("Dependency bytes changed during test")
        if any(sha(Path("D:/32/ARM/ARMCC/Bin") / (name + ".exe")) != digest for name, digest in tools.items()):
            raise RuntimeError("Tool bytes changed during test")
        runtime_after = attest()
    except Exception as exc:
        error = type(exc).__name__ + ": " + str(exc)
        print(error, flush=True)
    unchanged = all(sha(ROOT / name) == digest for name, digest in inputs.items())
    result = {"status": "PASS" if error is None and unchanged and len(results) == 16 and all(x["pass"] for x in results) else "NEEDS_FIX",
              "scope": "UNCHANGED_SELECTED_LEGACY_SERVICE_PATHS_WITH_NEW_PUBLISHER", "hardware": "NOT_RUN",
              "tests": len(results), "passed": sum(x["pass"] for x in results), "not_run": 16 - len(results),
              "assertions": sum(x["assertions"] for x in results), "commands": commands, "tools": tools,
              "dependency_files": packages, "runtime_before": runtime_before, "runtime_after": runtime_after,
              "cases": results, "source_files_unchanged": unchanged, "source_sha256": inputs, "error": error,
              "test_boundary": "Original lifecycle/mailbox/lwIP assertions; MMIO/PHY/clock remain fixture inputs"}
    (output / "results.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: result[k] for k in ("status", "tests", "passed", "error")}), flush=True)
    return int(result["status"] != "PASS")


if __name__ == "__main__":
    raise SystemExit(main())
