"""Run the M1 Supervisor against production C and real FreeRTOS queues on Cortex-M7."""
from pathlib import Path
import argparse
import hashlib
import importlib.util
import json
import os
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
V3 = ROOT / "CM7/ApplicationV3"
CASES = (
    "default_disabled", "config_abi_and_value_copy", "static_http_actual_ready", "dhcp_http_ready_gate",
    "udp_video_mode_and_copy", "desired_active_restart", "invalid_restart_preserves_active",
    "stop_during_start", "mailbox_command_backpressure", "terminal_result_backpressure",
    "resource_owner_gate", "readiness_timeout_real_rollback", "raw_camera_rejection",
    "repeated_lifecycle_retirement", "recovery_snapshot_and_stop", "late_duplicate_result_identity",
    "joint_usb_storage_network", "mailbox_reservations_and_value_copy",
    "automatic_recovery_uses_active_snapshot", "exhausted_recovery_actual_rollback",
    "camera_start_failure_rollback", "late_camera_start_ack_after_timeout",
    "ready_query_delivered_after_deadline", "start_ack_delivered_after_deadline",
    "explicit_recover_means_stop", "restart_ack_delivered_after_deadline",
)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--optimization", choices=("O0", "O2"), action="append")
    parser.add_argument("--case", type=int, action="append", dest="cases")
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    os.environ["C1_TEST_OUTPUT_ROOT"] = str(output)
    spec = importlib.util.spec_from_file_location("m1_cortex", ROOT / "Tests/CameraLifecycleC1/run_tests.py")
    harness = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(harness)
    harness.EXTRA_REGIONS = [(0xD0000000, 0x800000), (0x24020000, 0x10000)]
    harness.sc.write_text(harness.sc.read_text().replace("RW_TEST 0x20000000",
        "RW_NETWORK_JPEG 0x24020000 UNINIT 0xF000 { *(.network_jpeg) } RW_TEST 0x20000000"))
    legacy = {ROOT / "CM7/Application", ROOT / "CM7/Application/Tasks"}
    harness.cc = [flag for index, flag in enumerate(harness.cc) if flag not in legacy and
        not (flag == "-I" and harness.cc[index + 1] in legacy)]
    sys.path.insert(0, str(ROOT / "Tests/Ethernet"))
    from e4_sources import PORT, TRANSPORT, SERVICE, LWIP, LWIP_DHCP, LWIP_TCP, UDP_VIDEO
    for include in (ROOT / 'CM7/Platform/Network/Driver', ROOT / 'CM7/Platform/Network/LwIP', ROOT / 'CM7/Platform/Network/Transport', ROOT / "ThirdParty/lwip/src/include",
                    ROOT / "CM7/Service/Network", V3 / "Core", V3 / "Tasks", V3 / "Runtime",
                    HERE.parent / "BoardProfiles"):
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
    sources = [HERE / "network_supervisor_test.c", HERE.parent / "hardware_fixture.c",
        *[V3 / p for p in ("Core/app_main.c", "Core/app_tasks.c", "Core/app_services.c",
            "Core/app_messages.c", "Services/Camera/camera_service.c", "Services/Storage/storage_service.c",
            "Services/USB/usb_service.c", "Services/Network/network_service.c",
            "Services/Network/network_frames.c", "Tasks/service_tasks.c")],
        *[ROOT / p for p in PORT + TRANSPORT + SERVICE + LWIP + LWIP_DHCP + LWIP_TCP + UDP_VIDEO],
        HERE.parent / "network_fixture.c", ROOT / "Tests/Ethernet/e6_jpeg_fixtures/e6_jpeg_fixtures.c",
        ROOT / "Tests/Ethernet/network_board_acceptance.c", *sorted((V3 / "Runtime").glob("*.c")),
        kernel / "queue.c", kernel / "list.c"]
    inputs = set([*sources, HERE.parent / "startup_test.c", Path(__file__)])
    for include_root in (ROOT / "Common", ROOT / "CM7", ROOT / "Platform", ROOT / "Board",
                         ROOT / "ThirdParty/lwip", ROOT / "Middlewares", ROOT / "Drivers",
                         ROOT / "Tests/ApplicationV3"):
        inputs.update(include_root.rglob("*.h"))
    def source_manifest():
        return {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in sorted(inputs)}
    manifest = source_manifest()
    (output / "source_sha256.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    results = []
    for optimization in args.optimization or ("O0", "O2"):
        harness.cc = ["-" + optimization if flag in ("-O0", "-O2") else flag for flag in harness.cc]
        name = "m1_network_supervisor_" + optimization
        harness.build(name, sources, "M1NetworkSupervisor_TestRun")
        for case in args.cases if args.cases is not None else range(len(CASES)):
            captured = {}
            def observe(cpu, symbols):
                captured.update(cpu=cpu, symbols=symbols)
            row = harness.execute(name, "M1NetworkSupervisor_TestRun", case,
                observe=observe, instruction_limit=12_000_000)
            row.pop("trace", None)
            cpu, symbols = captured["cpu"], captured["symbols"]
            row["abi_sizes"] = [int.from_bytes(cpu.mem_read(symbols["g_m1_abi_sizes"] + i * 4, 4), "little") for i in range(4)]
            row["diagnostics"] = [int.from_bytes(cpu.mem_read(symbols["g_m1_diagnostics"] + i * 4, 4), "little") for i in range(20)]
            row["assertions"] = int.from_bytes(cpu.mem_read(symbols["g_m1_assertions"], 4), "little")
            row.update(id=case, name=CASES[case], optimization=optimization)
            results.append(row)
            print(row, flush=True)
            (output / "partial_results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    after = source_manifest()
    stable = after == manifest
    (output / "source_sha256_after.json").write_text(json.dumps(after, indent=2), encoding="utf-8")
    summary = {"status": "PASS" if stable and all(row["pass"] for row in results) else "FAIL",
               "runs": len(results), "passed": sum(row["pass"] for row in results),
               "assertions": sum(row["assertions"] for row in results),
               "hardware_verified": False, "source_tree_stable": stable, "cases": results}
    (output / "results.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary["status"] != "PASS"

if __name__ == "__main__":
    raise SystemExit(main())
