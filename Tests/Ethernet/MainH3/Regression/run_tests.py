"""Exercise the isolated H3 service using production V3 C and FreeRTOS Queue."""
from pathlib import Path
import argparse
import hashlib
import importlib.util
import json
import os
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
V3 = ROOT / "CM7/ApplicationV3"
TEMP = HERE.parent / "Temp"
CASES = (
    "registry_boot_and_static_budget",
    "test_identity_cannot_control_network",
    "real_mailbox_event_supervisor_start_stop",
    "configuration_value_copy",
    "busy_revision_deferred_then_accepted",
    "mailbox_queue_backpressure",
    "terminal_event_backpressure",
    "invalid_configuration_preserves_running",
    "duplicate_and_late_result_identity",
    "timeout_preserves_pending_then_retires",
    "restart_uses_its_configuration",
    "wrong_owner_and_invalid_command",
    "supervisor_timeout_requests_real_stop",
    "mixed_business_is_rejected_before_arm",
    "arm_queue_busy_preserves_revision",
    "fifth_startup_report_queue_retry",
)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--derived-root", type=Path, required=True)
    parser.add_argument("--optimization", choices=("O0", "O2"), action="append")
    parser.add_argument("--case", type=int, action="append", dest="cases")
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    derived = args.derived_root.resolve()
    replacements = {
        V3 / "Core/app_services.c": derived / "app_services.c",
        V3 / "Runtime/queue_pool.c": derived / "queue_pool.c",
    }
    identity = derived / "include/runtime_event.h"
    for path in (*replacements.values(), identity):
        if not path.is_file():
            raise FileNotFoundError(path)
    os.environ["C1_TEST_OUTPUT_ROOT"] = str(output)
    spec = importlib.util.spec_from_file_location("h3_cortex", ROOT / "Tests/CameraLifecycleC1/run_tests.py")
    harness = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(harness)
    harness.EXTRA_REGIONS = [(0xD0000000, 0x800000), (0x24020000, 0x10000)]
    harness.sc.write_text(harness.sc.read_text().replace("RW_TEST 0x20000000",
        "RW_NETWORK_JPEG 0x24020000 UNINIT 0xF000 { *(.network_jpeg) } RW_TEST 0x20000000"))
    legacy = {ROOT / "CM7/Application", ROOT / "CM7/Application/Tasks"}
    harness.cc = [flag for index, flag in enumerate(harness.cc) if flag not in legacy and
        not (flag == "-I" and harness.cc[index + 1] in legacy)]
    harness.cc.extend(("--preinclude", identity))
    sys.path.insert(0, str(ROOT / "Tests/Ethernet"))
    from e4_sources import PORT, TRANSPORT, SERVICE, LWIP, LWIP_DHCP, LWIP_TCP, UDP_VIDEO
    for include in (derived / "include", TEMP, ROOT / 'CM7/Platform/Network/Driver', ROOT / 'CM7/Platform/Network/LwIP', ROOT / 'CM7/Platform/Network/Transport',
                    ROOT / "ThirdParty/lwip/src/include", ROOT / "CM7/Service/Network",
                    V3 / "Core", V3 / "Tasks", V3 / "Runtime",
                    ROOT / "Tests/ApplicationV3/BoardProfiles"):
        harness.cc.extend(("-I", include))
    harness.cc.extend(("-DETH_NETWORK_SERVICE", "-DAPP_V3_VERIFY_PRODUCT=1", "--split_sections",
                       "-DAPP_V3_BOARD_SMOKE=0", "-DAPP_V3_BOARD_STRESS=0"))
    kernel = ROOT / "Middlewares/Third_Party/FreeRTOS/Source"
    original_run = harness.run

    def run(command):
        if kernel / "queue.c" in command:
            command = [*command, "-DxQueueGenericSend=Test_RealQueueSend"]
        if V3 / "Runtime/service_event_loop.c" in command:
            command = [*command, "-DAppV3EventLoop_Subscribe=Test_RealEventSubscribe"]
        return original_run(command)

    harness.run = run
    originals = [V3 / p for p in (
        "Core/app_main.c", "Core/app_tasks.c", "Core/app_services.c", "Core/app_messages.c",
        "Services/Camera/camera_service.c", "Services/Storage/storage_service.c",
        "Services/USB/usb_service.c", "Services/Network/network_service.c",
        "Services/Network/network_frames.c", "Tasks/service_tasks.c")]
    originals.extend(sorted((V3 / "Runtime").glob("*.c")))
    sources = [HERE / "h3_service_test.c", ROOT / "Tests/ApplicationV3/hardware_fixture.c",
        *[replacements.get(path, path) for path in originals],
        *[ROOT / p for p in PORT + TRANSPORT + SERVICE + LWIP + LWIP_DHCP + LWIP_TCP + UDP_VIDEO],
        ROOT / "Tests/ApplicationV3/network_fixture.c",
        ROOT / "Tests/Ethernet/e6_jpeg_fixtures/e6_jpeg_fixtures.c",
        ROOT / "Tests/Ethernet/network_board_acceptance.c",
        TEMP / "h3_test_service.c", TEMP / "h3_control_bridge.c", TEMP / "h3_poll_link.c",
        kernel / "queue.c", kernel / "list.c"]
    inputs = set([*sources, *originals, identity,
        ROOT / "Tests/ApplicationV3/startup_test.c", Path(__file__)])
    for include_root in (ROOT / "Common", ROOT / "CM7", ROOT / "Platform", ROOT / "Board",
                         ROOT / "ThirdParty/lwip", ROOT / "Middlewares", ROOT / "Drivers",
                         ROOT / "Tests/ApplicationV3", TEMP):
        inputs.update(include_root.rglob("*.h"))

    def source_manifest():
        return {str(path.relative_to(ROOT) if path.is_relative_to(ROOT) else path):
                hashlib.sha256(path.read_bytes()).hexdigest() for path in sorted(inputs)}

    before = source_manifest()
    (output / "source_sha256.json").write_text(json.dumps(before, indent=2), encoding="utf-8")
    results = []
    for optimization in args.optimization or ("O0", "O2"):
        harness.cc = ["-" + optimization if flag in ("-O0", "-O2") else flag for flag in harness.cc]
        name = "h3_service_" + optimization
        harness.build(name, sources, "H3Service_TestRun")
        for case in args.cases if args.cases is not None else range(len(CASES)):
            if not 0 <= case < len(CASES):
                raise ValueError(f"unknown case {case}")
            captured = {}

            def observe(cpu, symbols):
                captured.update(cpu=cpu, symbols=symbols)

            row = harness.execute(name, "H3Service_TestRun", case,
                observe=observe, instruction_limit=18_000_000)
            row.pop("trace", None)
            cpu, symbols = captured["cpu"], captured["symbols"]
            row["diagnostics"] = [int.from_bytes(cpu.mem_read(symbols["g_h3_diagnostics"] + i * 4, 4),
                "little") for i in range(24)]
            row["assertions"] = int.from_bytes(cpu.mem_read(symbols["g_h3_assertions"], 4), "little")
            row.update(id=case, name=CASES[case], optimization=optimization)
            results.append(row)
            print(json.dumps(row), flush=True)
            (output / "partial_results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    after = source_manifest()
    stable = after == before
    warnings = [entry for entry in harness.commands
        if "warning" in entry["output"].lower()]
    (output / "source_sha256_after.json").write_text(json.dumps(after, indent=2), encoding="utf-8")
    summary = {"status": "PASS" if stable and not warnings and all(row["pass"] for row in results) else "FAIL",
        "runs": len(results), "passed": sum(row["pass"] for row in results),
        "assertions": sum(row["assertions"] for row in results), "warning_commands": len(warnings),
        "hardware_verified": False, "source_tree_stable": stable,
        "scope": "production V3 C / real FreeRTOS queue / acceptance-derived registry and identity",
        "cases": results}
    (output / "results.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary["status"] != "PASS"


if __name__ == "__main__":
    raise SystemExit(main())
