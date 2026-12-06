"""Run bounded Network JPEG handoff against real CameraCapture and JPEG FIFO."""

import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
spec = importlib.util.spec_from_file_location("media_harness", HERE.parent / "MediaLease/run_tests.py")
media = importlib.util.module_from_spec(spec)
spec.loader.exec_module(media)
media.ENTRY = "CameraNetworkAdvance_TestRun"
CASES = (
    "Network JPEG OFFER and physical-return ACK complete in one call each",
    "OFFER backpressure, stable identity and unpublished STOP withdrawal",
    "RETURN_ACK backpressure does not repeat physical release",
    "Physical release failure preserves lease and forbids successful ACK",
    "USB JPEG retains original two-round handoff",
    "Storage JPEG retains original two-round handoff",
    "Ethernet Raw retains original two-round handoff",
    "No frame remains REQUESTED without reply until actual FIFO publication",
    "Shared USB, Ethernet and Storage round preserves rotation and bounded dispatch",
    "Negative Network reply retains separate progress round without physical loan",
)


def build(out, optimization, journal):
    options = ["--cpu", "Cortex-M7", "--c99", "--split_sections", "-" + optimization]
    for include in (
        'Common/Framework/Inc', 'Common/IPC/Inc', 'Common/Inc', 'Common/Media/Inc', 'Common/Runtime/Inc', 'CM7/Media/Camera', 'CM7/BSP/Camera', 'CM7/BSP/SDMMC', 'CM7/BSP/SDRAM', 'CM7/BSP/USB', 'CM7/Platform/IPC', 'CM7/Platform/RTOS', 'CM7/Platform/Storage', 'CM7/Platform/Sync', 'CM7/Platform/Time', 'CM7/Platform/USB', 'CM7/Device/Camera', 'CM7/Device/Core', "CM7/Framework",
        "CM7/ApplicationV3/Core", "CM7/ApplicationV3/Runtime", "CM7/ApplicationV3/Tasks", 'CM7/Media/JPEG', 'CM7/Service/IPC', 'CM7/Service/Storage', 'CM7/Service/USB', "CM7/Core/Inc", "Board/Inc", "Middlewares/Third_Party/FreeRTOS/Source/include",
        "Middlewares/Third_Party/FreeRTOS/Source/portable/RVDS/ARM_CM7/r0p1",
    ):
        options.extend(("-I", ROOT / include))
    objects = []
    sources = (HERE / "camera_network_advance_test.c", ROOT / "CM7/Media/Camera/camera_mjpeg_fifo.c")
    for index, source in enumerate(sources):
        stub = "CameraStreamState" if index == 0 else "MjpegSdramFifo"
        seam = [] if index == 0 else ["-D__disable_irq=Test_FifoDisableIrq"]
        obj = out / (source.stem + "-" + optimization + ".o")
        media.run([media.ARMCC / "armcc.exe", *options, *seam, "-I", ROOT / "Tests" / stub / "stubs",
                   "-c", source, "-o", obj], out, journal)
        objects.append(obj)
    image = out / (optimization + ".axf")
    media.run([media.ARMCC / "armlink.exe", *objects, "--entry", media.ENTRY, "--scatter",
               ROOT / "Tests/CameraStreamState/test.sct", "--map", "--list", out / (optimization + ".map"),
               "-o", image], out, journal)
    with image.open("rb") as binary:
        elf = media.ELFFile(binary)
        symbols = {symbol.name: symbol["st_value"]
                   for symbol in elf.get_section_by_name(".symtab").iter_symbols()}
        sections = [(section["sh_addr"], section.data()) for section in elf.iter_sections()
                    if section["sh_flags"] & 2 and section["sh_type"] == "SHT_PROGBITS"]
    return symbols, sections


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    out = parser.parse_args().output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    journal, results = [], []
    for optimization in ("O0", "O2"):
        image = build(out, optimization, journal)
        for scenario, name in enumerate(CASES):
            row = {"optimization": optimization, "id": scenario, "name": name,
                   **media.execute(image, scenario)}
            results.append(row)
            print(row, flush=True)
    sources = ("CM7/ApplicationV3/Services/Camera/camera_service.c",
               "CM7/Media/Camera/camera_capture.c", "CM7/Media/Camera/camera_mjpeg_fifo.c")
    payload = {"status": "PASS" if all(row["pass"] for row in results) else "FAIL",
               "cases": results, "assertions": sum(row["g_checks"] for row in results),
               "hardware": "NOT_RUN", "source_sha256": {
                   name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in sources}}
    (out / "results.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return any(not row["pass"] for row in results)


if __name__ == "__main__":
    sys.exit(main())
