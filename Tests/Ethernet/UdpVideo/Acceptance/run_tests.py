"""ARMCC5/Cortex-M acceptance controller tests using real production services."""

import argparse
from dataclasses import asdict
from io import BytesIO
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
V3 = ROOT / "CM7/ApplicationV3"
SCENARIOS = {
    201: "existing task count, CONTROL identity, static stack and duplicate prevention",
    202: "acceptance BOOT subscription, barrier, Registry publication and idle initialization",
    203: "Camera READY rejects frame requests and ACK_CONSUMED completes before stream start",
    204: "fixed configuration validation and caller mutation after value snapshot",
    205: "real owner and initialization guards",
    206: "actual FreeRTOS queue submission failure retries original command once",
    207: "late accepted terminal retains identity through timeout and blocks new work",
    208: "Network retirement precedes Camera STOP",
    209: "typed RESTART preserves static UDP configuration snapshot",
    210: "business subscription capacity failure and recovery",
    211: "Camera START failure and cleanup preserve first timeout",
    212: "revision replay rejection and STOP latch during pending QUERY",
    213: "production Camera/NetworkFrames/UDP packet path to PC CRC and JPEG decoder",
    214: "ARP wait prevents video and acquisition, then readiness resumes",
    215: "terminal queued before first late drain still preserves elapsed timeout",
    216: "command ID exhaustion reserves the final ID for real Network STOP",
    217: "fully exhausted command ID retains uncertain resource ownership",
    218: "foreign and non-hardware results cannot complete accepted lifecycle command",
    219: "ready QUERY delivered beyond the readiness deadline is rejected",
    220: "late first resubmission cannot enqueue beyond the submission budget",
    221: "failed Network STOP retains ownership until explicit successful retry",
    222: "dispatch abort waits accepted terminal before ordered cleanup",
    223: 'automatic QUERY admits STREAM_START and preserves real pending identity',
    224: 'automatic QUERY queues RESTART by value despite caller mutation',
    225: 'STOP cancels queued foreground while retaining accepted QUERY',
    226: 'full foreground slot BUSY retries identical revision exactly once',
    227: 'invalid operation configuration and revision replay cannot replace queued intent',
    228: 'real Network hardware fault cancels foreground and retires resources',
    229: 'QUERY timeout keeps accepted identity until late terminal and discards foreground',
    230: 'actual four-slot Camera Mailbox backpressure preserves foreground command identity',
    231: 'actual Control result queue backpressure cannot bypass QUERY terminal',
    232: 'foreground command ID exhaustion reserves final ID for real cleanup',
    233: 'QUERY terminal queued before first late drain cannot dispatch foreground',
    234: 'Abort cancels queued foreground before ordered cleanup',
    235: 'STREAMING QUERY RESTART preserves complete configuration and active Camera',
    236: 'foreground queues behind unaccepted QUERY and original Mailbox ID retries',
    237: "STOP preserves dispatched but unsubmitted Mailbox intent until ordered retirement",
}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--optimization", choices=("both", "O0", "O2"), default="both")
    parser.add_argument("--case", type=int, choices=tuple(SCENARIOS))
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    os.environ["C1_TEST_OUTPUT_ROOT"] = str(output)
    harness = load_module("acceptance_cortex", ROOT / "Tests/CameraLifecycleC1/run_tests.py")
    harness.EXTRA_REGIONS = [(0xD0000000, 0x800000), (0x24020000, 0x10000)]
    harness.sc.write_text(harness.sc.read_text().replace(
        "RW_TEST 0x20000000",
        "RW_NETWORK_JPEG 0x24020000 UNINIT 0xF000 { *(.network_jpeg) } RW_TEST 0x20000000"))
    legacy = {ROOT / "CM7/Application", ROOT / "CM7/Application/Tasks"}
    harness.cc = [item for i, item in enumerate(harness.cc) if item not in legacy and
                  not (item == "-I" and harness.cc[i + 1] in legacy)]
    for include in ("Platform/Ethernet", "ThirdParty/lwip/src/include", "CM7/Service/Ethernet",
                    "CM7/ApplicationV3/Core", "CM7/ApplicationV3/Tasks",
                    "CM7/ApplicationV3/Runtime", "Tests/ApplicationV3",
                    "Tests/ApplicationV3/BoardProfiles"):
        harness.cc.extend(("-I", ROOT / include))
    harness.cc.extend(("-DETH_NETWORK_SERVICE", "-DAPP_V3_VERIFY_PRODUCT=1",
                       "-DAPP_V3_BOARD_SMOKE=0", "-DAPP_V3_BOARD_STRESS=0", "--split_sections"))
    sys.path.insert(0, str(ROOT / "Tests/Ethernet"))
    from e4_sources import PORT, TRANSPORT, SERVICE, LWIP, LWIP_DHCP, LWIP_TCP, UDP_VIDEO

    # This derived MAC fixture is test input. Its only changed wire constants are
    # the accepted PC address and video port used by the hardware acceptance.
    network_source = ROOT / "Tests/ApplicationV3/network_fixture.c"
    network_bytes = network_source.read_text(encoding="utf-8")
    network_bytes = network_bytes.replace("0xC0A83201UL", "0xC0A8320AUL")
    network_bytes = network_bytes.replace(r"\xC0\xA8\x32\x01", r"\xC0\xA8\x32\x0A")
    network_bytes = network_bytes.replace("5006U", "5600U")
    network_fixture = output / "acceptance_network_fixture.c"
    network_fixture.write_text(network_bytes, encoding="utf-8")

    # Synthetic software fixture, never presented as captured OV5640 evidence.
    from PIL import Image
    encoded = BytesIO()
    Image.new("RGB", (320, 240), (32, 97, 159)).save(
        encoded, format="JPEG", quality=85, subsampling=2)
    jpeg = encoded.getvalue()
    (output / "synthetic_320x240.jpg").write_bytes(jpeg)
    c_bytes = ",".join(str(value) for value in jpeg)
    jpeg_source = output / "acceptance_jpeg_fixture.c"
    jpeg_source.write_text(
        '#include "e6_jpeg_fixtures.h"\nstatic const unsigned char image[]={' + c_bytes + '};\n'
        'const EthMjpegFrame_t e6_jpeg_frames[E6_FRAME_COUNT]={' +
        ",".join("{image,sizeof(image),0}" for _ in range(8)) + "};\n", encoding="utf-8")
    harness.cc.extend(("-I", ROOT / "Tests/Ethernet/e6_jpeg_fixtures"))

    kernel = ROOT / "Middlewares/Third_Party/FreeRTOS/Source"
    real_run = harness.run

    def run(command):
        if kernel / "queue.c" in command:
            command = [*command, "-DxQueueGenericSend=Test_RealQueueSend"]
        if V3 / "Runtime/service_event_loop.c" in command:
            command = [*command, "-DAppV3EventLoop_Subscribe=Test_RealEventSubscribe"]
        if V3 / "Tasks/service_tasks.c" in command:
            command = [*command, "-DControlTask_Create=UdpAcceptance_ProductControlTaskCreate"]
        if V3 / "Core/app_messages.c" in command:
            command = [*command, "-DApp_MessagesSend=Test_RealAppMessagesSend"]
        return real_run(command)

    harness.run = run
    sources = [
        HERE / "acceptance_controller_fixture.c",
        HERE / "udp_acceptance_controller.c",
        HERE / "acceptance_control_tasks.c",
        ROOT / "Tests/ApplicationV3/hardware_fixture.c",
        V3 / "Core/app_main.c", V3 / "Core/app_tasks.c", V3 / "Core/app_services.c",
        V3 / "Core/app_messages.c",
        V3 / "Services/Camera/camera_service.c",
        V3 / "Services/Storage/storage_service.c",
        V3 / "Services/USB/usb_service.c",
        V3 / "Services/Network/network_service.c",
        V3 / "Services/Network/network_frames.c",
        *[ROOT / name for name in PORT + TRANSPORT + SERVICE + LWIP + LWIP_DHCP + LWIP_TCP + UDP_VIDEO],
        network_fixture, jpeg_source,
        ROOT / "Tests/Ethernet/network_board_acceptance.c",
        V3 / "Tasks/service_tasks.c",
        *sorted((V3 / "Runtime").glob("*.c")),
        kernel / "queue.c", kernel / "list.c",
    ]
    watched = sources + [ROOT / "Tests/ApplicationV3/startup_test.c",
                         HERE / "udp_acceptance_controller.h", HERE / "acceptance_peer.py",
                         HERE / "run_tests.py", HERE / "test_tools.py"]
    before = {str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else path.name: sha(path)
              for path in watched}
    results = []
    peer = load_module("acceptance_peer", HERE / "acceptance_peer.py")
    for optimization in (("O0", "O2") if args.optimization == "both" else (args.optimization,)):
        harness.cc = ["-" + optimization if flag in ("-O0", "-O2") else flag
                      for flag in harness.cc]
        name = "acceptance_" + optimization
        harness.build(name, sources, "Acceptance_TestRun")
        for scenario, title in SCENARIOS.items():
            if args.case is not None and scenario != args.case:
                continue
            captured = {}

            def observe(cpu, symbols):
                captured.update(cpu=cpu, symbols=symbols, packets=[])
                if scenario in (216, 217, 232):
                    from unicorn import UC_HOOK_CODE

                    def seed_exhaustion(emulator, address, size, context):
                        value = 0xFFFFFFFF if scenario == 217 else 0xFFFFFFFE
                        emulator.mem_write(symbols["s_acceptance_command_id"], value.to_bytes(4, "little"))
                    gate = symbols["AcceptanceTest_SeedGate"] & ~1
                    cpu.hook_add(UC_HOOK_CODE, seed_exhaustion, begin=gate, end=gate)
                if scenario == 213:
                    from unicorn import UC_HOOK_CODE
                    from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1

                    def collect(emulator, address, size, context):
                        length = emulator.reg_read(UC_ARM_REG_R1)
                        if 71 <= length <= 1434:
                            frame = bytes(emulator.mem_read(emulator.reg_read(UC_ARM_REG_R0), length))
                            if frame[12:14] == b"\x08\x00" and frame[23] == 17 and (
                                    frame[36:38] == (5600).to_bytes(2, "big")):
                                captured["packets"].append((frame[42:], int.from_bytes(frame[34:36], "big")))
                    target = symbols["eth_mac_tx_submit"] & ~1
                    cpu.hook_add(UC_HOOK_CODE, collect, begin=target, end=target)

            row = harness.execute(name, "Acceptance_TestRun", scenario, observe=observe,
                                  instruction_limit=20_000_000)
            cpu, symbols = captured["cpu"], captured["symbols"]
            row["probe_result"] = int.from_bytes(cpu.mem_read(symbols["g_acceptance_probe_result"], 4), "little", signed=True)
            row["assertions"] = int.from_bytes(cpu.mem_read(symbols["g_acceptance_assertions"], 4), "little")
            data = cpu.mem_read(symbols["g_acceptance_metrics"], 48)
            fields = ("frame_requests", "refused_offers", "ack_consumed", "udp_pcb_used",
                      "heap_used", "pbuf_used", "first_fault_u32", "cleanup_result_u32",
                      "frames_sent", "datagrams_sent", "terminal_count", "state")
            row["metrics"] = {key: int.from_bytes(data[i*4:i*4+4], "little")
                              for i, key in enumerate(fields)}
            if scenario == 201:
                abi = cpu.mem_read(symbols["g_acceptance_abi"], 20)
                fields_abi = ("command_bytes", "status_bytes", "pending_id_offset", "network_offset", "camera_offset")
                row["abi"] = {key: int.from_bytes(abi[i*4:i*4+4], "little")
                              for i, key in enumerate(fields_abi)}
            if scenario == 213 and row["pass"]:
                receiver = peer.Receiver(peer_ip=peer.BOARD_IP)
                complete = []
                for i, (packet, port) in enumerate(reversed(captured["packets"])):
                    frame = receiver.feed(packet, (peer.BOARD_IP, port), i / 1000.0)
                    if frame is not None:
                        complete.append(frame)
                assert len(complete) == 1 and complete[0].jpeg == jpeg
                row["first_frame"] = peer.validate_first_frame(complete[0])
                row["first_frame"]["synthetic_software_fixture"] = True
                row["first_frame"]["datagrams"] = len(captured["packets"])
                row["first_frame"]["receiver"] = asdict(receiver.stats)
            row.update(optimization=optimization, id=scenario, name=title)
            results.append(row)
            print(row, flush=True)
    after = {str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else path.name: sha(path)
             for path in watched}
    assert before == after, "Inputs changed during test run"
    compiler_warnings = sum(command["output"].lower().count("warning:")
                            for command in harness.commands)
    report = {
        "status": "PASS" if all(row["pass"] for row in results) and compiler_warnings == 0 else "FAIL",
        "compiler_warnings": compiler_warnings,
        "compiler_errors": 0,
        "scope": "ARMCC5 Cortex-M simulation with production services, Mailbox, Registry, queues and lwIP",
        "hardware": "NOT_RUN", "real_scheduler": "NOT_RUN",
        "synthetic_jpeg_sha256": sha(output / "synthetic_320x240.jpg"),
        "source_sha256": before, "results": results,
        "derived_mac_fixture": {
            "source": str(network_source.relative_to(ROOT)), "source_sha256": sha(network_source),
            "generated_sha256": sha(network_fixture),
            "changes": ["PC 192.168.50.1 -> 192.168.50.10", "UDP video 5006 -> 5600"],
        },
    }
    (output / "results.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report["status"] != "PASS"


if __name__ == "__main__":
    raise SystemExit(main())
