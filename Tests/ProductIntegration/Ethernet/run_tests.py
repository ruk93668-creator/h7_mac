"""ARMCC5 O0/O2 Ethernet产品事实与纯显示模型测试；不访问任何物理设备。"""
from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import re
from pathlib import Path
import struct
import subprocess
import sys
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
NAMES = ('getter_null_unpublished_unchanged', 'initialized_without_instance', 'unknown_link_not_old_netif_flag', 'known_link_down', 'ipv4_before_endpoint', 'http_listener_not_udp_stream', 'first_udp_sample_unknown_rate', 'actual_frame_byte_interval', 'idle_interval_is_known_zero', 'same_tick_no_division', 'short_window_not_rate', 'one_second_window', 'stale_gap_new_baseline', 'counter_wrap', 'tick_wrap', 'cached_recent_window', 'link_loss_resets_rate', 'address_change_resets_rate', 'instance_change_resets_rate', 'current_fault_invalidates_rate', 'historical_fault_not_current', 'recovering_not_session_ready', 'instance_error_counter_wrap', 'foreign_owner_rejected', 'isr_rejected', 'masked_publish_copy_restore', 'stale_getter_unchanged', 'freshness_boundary', 'invalidate_old_status', 'null_publish_unchanged', 'fps_overflow_not_saturated', 'bytes_overflow_not_saturated', 'static_http_profile_intent', 'explicit_udp_profile_intent', 'dhcp_peer_deferred_validation', 'invalid_profiles_unchanged', 'explicit_disable', 'explicit_enable', 'invalid_enabled_unchanged', 'fresh_packed_ipv4_renderer', 'stale_renderer_unknown', 'renderer_integer_limits', 'renderer_invalid_args', 'getter_no_owner_raw_access', 'http_switch_clears_udp_rate', 'endpoint_loss_clears_rate', 'invalid_ipv4_not_cached', 'mdio_unknown_not_link_down')


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--dependencies", required=True, type=Path)
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    sys.path.insert(0, str(args.dependencies.resolve()))
    from unicorn import Uc, UC_ARCH_ARM, UC_MODE_MCLASS, UC_MODE_THUMB
    from unicorn.arm_const import UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_R0, UC_ARM_REG_PC
    from elftools.elf.elffile import ELFFile

    commands = []
    results = []
    watched = [Path(__file__), HERE / "network_product_test.c", ROOT / "CM7/ApplicationV3/Services/Network/network_service.c",
               ROOT / "CM7/ApplicationV3/Services/Network/network_service.h", ROOT / "CM4/Application/UI/product_network.c",
               ROOT / "CM4/Application/UI/product_network.h", ROOT / "Common/IPC/Inc/ipc_product.h", ROOT / "MDK-ARM/h7_mac.uvprojx",
               ROOT / "CM7/ApplicationV3/Services/Network/network_product.c",
               ROOT / "CM7/ApplicationV3/Services/Network/network_product.h"]
    bindings = [{"source_path": str(p.relative_to(ROOT)), "sha256": sha(p), "bytes": p.stat().st_size} for p in watched]
    tools = {name: Path("D:/32/ARM/ARMCC/Bin") / (name + ".exe") for name in ("armcc", "armlink")}
    tool_bindings = {name: {"path": str(p), "sha256": sha(p)} for name, p in tools.items()}
    packages = [p for folder in ("unicorn", "elftools")
                for p in sorted((args.dependencies / folder).rglob("*")) if p.is_file() and "__pycache__" not in p.parts]
    package_hashes = {str(p.resolve()): sha(p) for p in packages}

    def attest_imports():
        modules = []
        for name, module in sorted(sys.modules.items()):
            if name not in ("unicorn", "elftools") and not name.startswith(("unicorn.", "elftools.")):
                continue
            actual = getattr(module, "__file__", None)
            if actual:
                path = Path(actual).resolve()
                if str(path) not in package_hashes or sha(path) != package_hashes[str(path)]:
                    raise RuntimeError("Imported dependency outside bound package: " + name)
                modules.append({"module": name, "file": str(path), "sha256": sha(path)})
        native = Path(importlib.import_module("unicorn.unicorn_py3.unicorn").uclib._name).resolve()
        if str(native) not in package_hashes or sha(native) != package_hashes[str(native)]:
            raise RuntimeError("Loaded Unicorn library outside bound package")
        return {"python": {"file": sys.executable, "sha256": sha(sys.executable)},
                "modules": modules, "native": {"file": str(native), "sha256": sha(native)}}

    runtime_before = attest_imports()
    runtime_after = None

    def run(argv, directory):
        index = len(commands)
        process = subprocess.run([str(v) for v in argv], cwd=ROOT, capture_output=True)
        stdout = directory / (str(index) + ".stdout.bin")
        stderr = directory / (str(index) + ".stderr.bin")
        stdout.write_bytes(process.stdout)
        stderr.write_bytes(process.stderr)
        text = (process.stdout + process.stderr).decode("utf-8", errors="replace")
        errors = len(re.findall(r"\berror\s*:", text, re.IGNORECASE))
        warnings = len(re.findall(r"\bwarning\s*:", text, re.IGNORECASE))
        commands.append({"argv": [str(v) for v in argv], "exit_code": process.returncode,
                         "errors": errors, "warnings": warnings,
                         "stdout": {"path": str(stdout), "sha256": sha(stdout)},
                         "stderr": {"path": str(stderr), "sha256": sha(stderr)}})
        (output / "commands.json").write_text(json.dumps(commands, indent=2) + "\n", encoding="utf-8")
        if process.returncode or errors or warnings:
            raise RuntimeError(text or "Compiler/linker did not produce a clean result")

    document = ET.parse(ROOT / "MDK-ARM/h7_mac.uvprojx")

    def flags(core, optimization):
        target = next(t for t in document.findall("./Targets/Target") if t.findtext("TargetName") == "h7_mac_CM" + str(core))
        command = [tools["armcc"], "--cpu", "Cortex-M7.fp.sp" if core == 7 else "Cortex-M4.fp.sp",
                   "--c99", "--split_sections", "-" + optimization, "-DSTM32H747xx", "-DCORE_CM" + str(core), "-DUSE_HAL_DRIVER"]
        for value in target.findtext(".//Cads/VariousControls/Define").split(","):
            if value and "-D" + value not in command:
                command.append("-D" + value)
        for value in target.findtext(".//Cads/VariousControls/IncludePath").split(";"):
            if value:
                command.extend(["-I", (ROOT / "MDK-ARM" / value.replace("\\", "/")).resolve()])
        for value in ("CM7/ApplicationV3/Runtime", "CM7/ApplicationV3/Tasks", "CM7/ApplicationV3/Services/Network", "CM4/Application/UI"):
            command.extend(["-I", ROOT / value])
        return command

    failure = None
    try:
        for optimization in ("O0", "O2"):
            directory = output / optimization
            directory.mkdir()
            m7 = flags(7, optimization)
            m4 = flags(4, optimization)
            service = ROOT / "CM7/ApplicationV3/Services/Network/network_service.c"
            renderer = ROOT / "CM4/Application/UI/product_network.c"
            run([*m7, "--depend", directory / "service.d", "-c", service, "-o", directory / "service_actual.o"], directory)
            run([*m7, "--depend", directory / "publisher.d", "-c", ROOT / "CM7/ApplicationV3/Services/Network/network_product.c", "-o", directory / "publisher_actual.o"], directory)
            run([*m4, "--depend", directory / "renderer_cm4.d", "-c", renderer, "-o", directory / "renderer_cm4_actual.o"], directory)
            objects = []
            for number, source in enumerate((HERE / "network_product_test.c", renderer)):
                obj = directory / ("test" + str(number) + ".o")
                run([*m7, "--depend", directory / ("test" + str(number) + ".d"), "-c", source, "-o", obj], directory)
                objects.append(obj)
            scatter = directory / "test.sct"
            scatter.write_text("LR_TEST 0x08000000 0x100000 { ER_TEST 0x08000000 { .ANY (+RO) } RW_TEST 0x20000000 0x80000 { .ANY (+RW +ZI) } }\n")
            axf = directory / "network_product.axf"
            run([tools["armlink"], *objects, "--entry", "NetworkProduct_TestRun", "--scatter", scatter, "--map", "--list", directory / "network_product.map", "-o", axf], directory)
            with axf.open("rb") as stream:
                elf = ELFFile(stream)
                symbols = {s.name: int(s["st_value"]) for s in elf.get_section_by_name(".symtab").iter_symbols()}
                sections = [(int(s["sh_addr"]), s.data()) for s in elf.iter_sections()
                            if s["sh_flags"] & 2 and s["sh_type"] == "SHT_PROGBITS" and s["sh_size"]]
            for number, name in enumerate(NAMES):
                emulator = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
                for address, size in ((0x08000000, 0x100000), (0x20000000, 0x80000), (0x01000000, 0x1000)):
                    emulator.mem_map(address, size)
                for address, data in sections:
                    emulator.mem_write(address, data)
                emulator.reg_write(UC_ARM_REG_SP, 0x2007FFF0)
                emulator.reg_write(UC_ARM_REG_LR, 0x01000001)
                emulator.reg_write(UC_ARM_REG_R0, number)
                error = None
                try:
                    emulator.emu_start(symbols["NetworkProduct_TestRun"] | 1, 0x01000000, count=3_000_000)
                except Exception as exc:
                    error = str(exc)
                returned = emulator.reg_read(UC_ARM_REG_R0)
                line = struct.unpack("<I", emulator.mem_read(symbols["g_failure"], 4))[0]
                assertions = struct.unpack("<I", emulator.mem_read(symbols["g_assertions"], 4))[0]
                ended = emulator.reg_read(UC_ARM_REG_PC) == 0x01000000
                passed = not error and returned == 0 and line == 0 and ended
                results.append({"case_id": number, "name": name, "optimization": optimization,
                                "status": "PASS" if passed else "FAIL", "assertions": assertions,
                                "failure_line": line, "return_value": returned, "end_marker": ended, "error": error})
                print(optimization, number, name, results[-1]["status"], assertions, flush=True)
        for p, binding in zip(watched, bindings):
            if sha(p) != binding["sha256"]:
                raise RuntimeError("Source changed during test: " + str(p))
        if any(sha(Path(p)) != value for p, value in package_hashes.items()):
            raise RuntimeError("Dependency package bytes changed during test")
        runtime_after = attest_imports()
    except Exception as exc:
        failure = type(exc).__name__ + ": " + str(exc)
        print(failure, flush=True)
    summary = {"status": "PASS" if failure is None and len(results) == 2 * len(NAMES) and all(r["status"] == "PASS" for r in results) else "NEEDS_FIX",
               "hardware": "NOT_RUN", "sources": bindings, "tools": tool_bindings,
               "dependency_files": package_hashes, "runtime_before": runtime_before,
               "runtime_after": runtime_after, "commands": commands, "cases": results,
               "tests": len(results), "not_run": 2 * len(NAMES) - len(results),
               "passed": sum(r["status"] == "PASS" for r in results),
               "assertions": sum(r["assertions"] for r in results), "error": failure}
    (output / "results.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: summary[key] for key in ("status", "tests", "passed", "assertions", "error")}), flush=True)
    return int(summary["status"] != "PASS")


if __name__ == "__main__":
    raise SystemExit(main())
