"""Controlled-clock tests of the production UDP video path; never access hardware."""

import argparse
from dataclasses import asdict
import hashlib
import importlib.util
from io import BytesIO
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
V3 = ROOT / "CM7/ApplicationV3"
CASES = {
    301: "two attempts per five milliseconds, no same-clock burst or accrued credit",
    302: "maximum 61440-byte frame, 46 datagrams and resource retirement",
    303: "pure owner-checked adaptive wait and paused lease release",
    304: "100 archived 320x240 JPEG replays through event-driven production pipeline",
    305: "Camera READY refusal remains bounded and STOP retires pending requests",
    306: "immediate frame demand, real queue backpressure and no duplicate request",
    307: "250ms private-view timeout remains enforced after faster pacing",
    308: "five millisecond budget and private view release across uint32 clock wrap",
    309: "unsubmitted MAC Busy retry consumes the same two-per-five-ms budget",
    310: "negative OFFER cooldown at 0/9/10ms, uint32 wrap and STOP during cooldown",
}


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--optimization", choices=("both", "O0", "O2"), default="both")
    parser.add_argument("--case", type=int, choices=tuple(CASES))
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    os.environ["C1_TEST_OUTPUT_ROOT"] = str(output)
    harness = load_module("performance25_cortex", ROOT / "Tests/CameraLifecycleC1/run_tests.py")
    harness.EXTRA_REGIONS = [(0xD0000000, 0x800000), (0x24020000, 0x10000)]
    harness.sc.write_text(harness.sc.read_text().replace(
        "RW_TEST 0x20000000",
        "RW_NETWORK_JPEG 0x24020000 UNINIT 0xF000 { *(.network_jpeg) } RW_TEST 0x20000000"))
    legacy = {ROOT / "CM7/Application", ROOT / "CM7/Application/Tasks"}
    harness.cc = [flag for i, flag in enumerate(harness.cc) if flag not in legacy and
                  not (flag == "-I" and harness.cc[i + 1] in legacy)]
    for include in ('CM7/Platform/Network/Driver', 'CM7/Platform/Network/LwIP', 'CM7/Platform/Network/Transport', "ThirdParty/lwip/src/include", 'CM7/Service/Network',
                    "CM7/ApplicationV3/Core", "CM7/ApplicationV3/Tasks", "CM7/ApplicationV3/Runtime",
                    "Tests/ApplicationV3", "Tests/ApplicationV3/BoardProfiles",
                    "Tests/Ethernet/e6_jpeg_fixtures"):
        harness.cc.extend(("-I", ROOT / include))
    harness.cc.extend(("-DETH_NETWORK_SERVICE", "-DAPP_V3_VERIFY_PRODUCT=1",
                       "-DAPP_V3_BOARD_SMOKE=0", "-DAPP_V3_BOARD_STRESS=0", "--split_sections"))
    sys.path.insert(0, str(ROOT / "Tests/Ethernet"))
    from e4_sources import PORT, TRANSPORT, SERVICE, LWIP, LWIP_DHCP, LWIP_TCP, UDP_VIDEO

    # This is an unchanged H2 capture replay in a simulated DMA fixture, not a new board run.
    jpeg_path = ROOT / ("Docs/Ethernet/UDP/Hardware/H2_20261203_01/Evidence/frames/"
                        "frame_00000001_00009339.jpg")
    jpeg = jpeg_path.read_bytes()
    if len(jpeg) != 9610 or sha(jpeg_path) != "8da0edba1210ac8e879442f9aa81ece8011742790e3a88389107b651268a9263":
        raise ValueError("Frozen H2 JPEG differs from its archived identity")
    jpeg_source = output / "replayed_h2_jpeg_fixture.c"
    jpeg_source.write_text(
        '#include "e6_jpeg_fixtures.h"\nstatic const unsigned char image[]={' +
        ",".join(map(str, jpeg)) + '};\nconst EthMjpegFrame_t e6_jpeg_frames[E6_FRAME_COUNT]={' +
        ",".join("{image,sizeof(image),0}" for _ in range(8)) + "};\n", encoding="utf-8")
    kernel = ROOT / "Middlewares/Third_Party/FreeRTOS/Source"
    real_run = harness.run

    def run(command):
        if kernel / "queue.c" in command:
            command = [*command, "-DxQueueGenericSend=Test_RealQueueSend"]
        if V3 / "Runtime/service_event_loop.c" in command:
            command = [*command, "-DAppV3EventLoop_Subscribe=Test_RealEventSubscribe"]
        if ROOT / "Tests/ApplicationV3/network_fixture.c" in command:
            command = [*command, "-Deth_mac_tx_submit=Performance25_BaseTxSubmit"]
        return real_run(command)

    harness.run = run
    sources = [
        HERE / "performance_fixture.c", ROOT / "Tests/ApplicationV3/hardware_fixture.c",
        V3 / "Core/app_main.c", V3 / "Core/app_tasks.c", V3 / "Core/app_services.c",
        V3 / "Core/app_messages.c", V3 / "Services/Camera/camera_service.c",
        V3 / "Services/Storage/storage_service.c", V3 / "Services/USB/usb_service.c",
        V3 / "Services/Network/network_service.c", V3 / "Services/Network/network_frames.c",
        *[ROOT / name for name in PORT + TRANSPORT + SERVICE + LWIP + LWIP_DHCP + LWIP_TCP + UDP_VIDEO],
        ROOT / "Tests/ApplicationV3/network_fixture.c", jpeg_source,
        ROOT / "Tests/Ethernet/network_board_acceptance.c", V3 / "Tasks/service_tasks.c",
        *sorted((V3 / "Runtime").glob("*.c")), kernel / "queue.c", kernel / "list.c",
    ]
    watched = [p for p in sources if p.is_relative_to(ROOT)] + [
        ROOT / "Tests/ApplicationV3/startup_test.c", Path(__file__), jpeg_path]
    before = {p.relative_to(ROOT).as_posix(): sha(p) for p in watched}
    sys.path.insert(0, str(ROOT / "Tests/Ethernet/UdpVideo"))
    from udp_video_receiver import Receiver, parse_datagram
    from PIL import Image
    rows = []
    for optimization in (("O0", "O2") if args.optimization == "both" else (args.optimization,)):
        harness.cc = ["-" + optimization if flag in ("-O0", "-O2") else flag for flag in harness.cc]
        name = "performance25_" + optimization
        harness.build(name, sources, "Performance25_TestRun")
        for scenario, title in CASES.items():
            if args.case is not None and scenario != args.case:
                continue
            observed = {}

            def observe(cpu, symbols):
                from unicorn import UC_HOOK_CODE
                from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1
                observed.update(cpu=cpu, symbols=symbols, datagrams=[])

                def collect(emulator, address, size, context):
                    length = emulator.reg_read(UC_ARM_REG_R1)
                    if not 71 <= length <= 1434:
                        return
                    data = bytes(emulator.mem_read(emulator.reg_read(UC_ARM_REG_R0), length))
                    if data[12:14] != b"\x08\x00" or data[23] != 17 or data[36:38] != (5006).to_bytes(2, "big"):
                        return
                    now = int.from_bytes(emulator.mem_read(symbols["g_hardware"], 4), "little")
                    observed["datagrams"].append((now, data[42:]))

                address = symbols["eth_mac_tx_submit"] & ~1
                cpu.hook_add(UC_HOOK_CODE, collect, begin=address, end=address)

            row = harness.execute(name, "Performance25_TestRun", scenario, observe=observe,
                                  instruction_limit=180_000_000 if scenario == 304 else 30_000_000)
            cpu, symbols = observed["cpu"], observed["symbols"]
            row["assertions"] = int.from_bytes(cpu.mem_read(symbols["g_performance25_assertions"], 4), "little")
            raw = cpu.mem_read(symbols["g_performance25_metrics"], 64)
            metrics = [int.from_bytes(raw[i:i + 4], "little") for i in range(0, 64, 4)]
            row["metrics"] = dict(zip(("start_ms", "elapsed_ms", "first_complete_ms", "last_complete_ms",
                                       "frames_sent", "datagrams_sent", "max_same_ms_advances",
                                       "max_attempts_per_network_advance", "camera_releases", "camera_acquires"), metrics))
            datagrams = observed["datagrams"]
            # Every rolling five millisecond interval must contain at most two attempts.
            pacing = all(i < 2 or ((now - datagrams[i - 2][0]) & 0xFFFFFFFF) >= 5
                         for i, (now, _) in enumerate(datagrams))
            row["wire_pacing_pass"] = pacing
            row["wire_datagrams"] = len(datagrams)
            row["pass"] = row["pass"] and pacing
            if scenario in (302, 304):
                receiver = Receiver()
                completed = []
                for now, data in datagrams:
                    if (frame := receiver.feed(data, ("192.168.50.2", 49153), now / 1000)) is not None:
                        completed.append(frame)
                expected = jpeg if scenario == 304 else b"\xff\xd8" + b"\x55" * (61440 - 4) + b"\xff\xd9"
                exact = all(frame.jpeg == expected for frame in completed)
                decoded = 0
                if scenario == 304:
                    for frame in completed:
                        with Image.open(BytesIO(frame.jpeg)) as image:
                            image.verify()
                        with Image.open(BytesIO(frame.jpeg)) as image:
                            image.load()
                            decoded += int(image.format == "JPEG" and image.size == (320, 240))
                count = 100 if scenario == 304 else 1
                envelope = all(parse_datagram(data).info.length == len(expected) for _, data in datagrams)
                passed = len(completed) == count and exact and envelope and receiver.pending_count == 0
                if scenario == 304:
                    passed = passed and decoded == 100
                row["receiver"] = {"pass": passed, "frames": len(completed), "exact_bytes": exact,
                                   "decoded_320x240": decoded, "pending": receiver.pending_count,
                                   "stats": asdict(receiver.stats)}
                row["pass"] = row["pass"] and passed
                if scenario == 304 and len(completed) == 100:
                    span = metrics[3] - metrics[2]
                    row["controlled_clock_fps"] = 99000 / span if span else None
                    row["pass"] = row["pass"] and span <= 3960
                (output / f"{optimization}_{scenario}_wire.json").write_text(
                    json.dumps([{"ms": now, "datagram_hex": data.hex()} for now, data in datagrams], indent=2),
                    encoding="utf-8")
            row.update(optimization=optimization, id=scenario, title=title)
            rows.append(row)
            print(json.dumps(row), flush=True)
    stable = before == {p.relative_to(ROOT).as_posix(): sha(p) for p in watched}
    report = {"status": "PASS" if stable and all(x["pass"] for x in rows) else "FAIL",
              "source_stable": stable, "source_sha256": before, "cases": rows,
              "hardware": "NOT_RUN", "hardware_25fps": "NOT_PROVEN",
              "time_model": "Actual queue wake events plus returned production task deadlines; mocked devices, no cycle timing"}
    (output / "results.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return int(report["status"] != "PASS")


if __name__ == "__main__":
    raise SystemExit(main())
