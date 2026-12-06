"""Snapshot current candidate bytes and compile isolated projects; never access a board."""

import argparse
import hashlib
import html
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "Tests/Ethernet/UdpVideo/Acceptance"))
from prepare_acceptance import build_project, ORIGINAL_PROJECT, PROJECT_NAME
from audit_project import TARGET_NAME, OUTPUT_NAME, parse_project

UV4 = Path("D:/32/UV4/UV4.exe")
SOURCE_SUFFIXES = {".c", ".h", ".s", ".sct", ".py", ".uvprojx", ".uvoptx", ".ini"}
EXPECTED_REGIONS = {
    "RW_IRAM1": (0x20000000, 0x1FFC0),
    "RW_ETH_MDIO_FAULT": (0x2001FFC0, 0x40),
    "RW_SDMMC_DMA": (0x24000000, 0x8000),
    "RW_ETHERNET_CPU": (0x24010000, 0x10000),
    "RW_NETWORK_JPEG": (0x24020000, 0xF000),
    "RW_ETHERNET_DMA": (0x24078000, 0x8000),
}


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def git(*args, cwd=ROOT):
    return subprocess.check_output(["git", "-c", "safe.directory=" + Path(cwd).as_posix(), *args],
                                   cwd=cwd).decode("utf-8").strip()


def write_json(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def snapshot(destination):
    """Clone history, then copy actual indexed/untracked bytes; record the dirty overlay explicitly."""
    names = sorted(set(git("ls-files", "--cached", "--others", "--exclude-standard", "-z").split("\0")))
    # Raw evidence archives remain in the original repository; they are not build inputs.
    names = [name for name in names if name and not name.startswith("Docs/")]
    expected = {}
    for name in names:
        path = ROOT / name
        if path.is_file() and path.suffix.lower() in SOURCE_SUFFIXES:
            expected[name] = sha(path)
    source = destination / "source"
    subprocess.run(["git", "clone", "--shared", "--no-checkout", str(ROOT), str(source)], check=True,
                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    git("read-tree", "HEAD", cwd=source)
    source_base = source.resolve()
    for name in names:
        original, target = ROOT / name, source / name
        target.resolve().relative_to(source_base)
        if original.is_file():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(original, target)
        elif not original.exists() and target.is_file():
            target.unlink()
    if any(sha(ROOT / name) != digest or sha(source / name) != digest for name, digest in expected.items()):
        raise RuntimeError("Source inputs changed during snapshot; retain this run and retry separately")
    manifest = {
        "head": git("rev-parse", "HEAD"), "branch": git("branch", "--show-current"),
        "status_porcelain": git("status", "--porcelain=v1"),
        "working_diff": git("diff", "HEAD", "--stat"),
        "source_sha256": expected,
        "source_identity": "HEAD plus exact source_sha256 working-tree overlay; not HEAD alone",
        "snapshot_excluded": "Docs/ raw historical archives; original files unchanged and not build dependencies",
    }
    write_json(destination / "input_manifest.json", manifest)
    return source, manifest


def map_report(path):
    text = Path(path).read_text(errors="replace")
    regions = {}
    for name, base, size, maximum in re.findall(
        r"Execution Region (\S+) \(Exec base: (0x[\da-f]+).*?Size: (0x[\da-f]+), Max: (0x[\da-f]+)",
        text, flags=re.I,
    ):
        regions[name] = {"base": int(base, 16), "size": int(size, 16), "max": int(maximum, 16)}
    stacks = {name: {"address": int(address, 16), "bytes": int(size)}
              for name, address, size in re.findall(
                  r"^\s*(s_\w*stack|s_task_controls)\s+(0x[\da-f]+)\s+Data\s+(\d+)\s+", text, re.M | re.I)}
    creators = re.findall(r"^\s*ControlTask_Create\s+(0x[\da-f]+)\s+Thumb Code\s+\d+\s+([^\s]+)",
                          text, re.M | re.I)
    jpeg = re.findall(r"^\s*s_jpeg\s+0x24020000\s+Data\s+61440\s+network_frames\.o\(\.network_jpeg\)",
                      text, re.M | re.I)
    layout = all(name in regions and regions[name]["base"] == base and
                 regions[name]["max"] == maximum and regions[name]["size"] <= maximum
                 for name, (base, maximum) in EXPECTED_REGIONS.items())
    return {"regions": regions, "stacks": stacks, "control_creators": creators,
            "jpeg_exact_61440_at_axi": len(jpeg) == 1,
            "fixed_layout_valid": layout,
            "single_acceptance_control_creator": len(creators) == 1 and
            creators[0][1].startswith("acceptance_control_tasks.o(")}


def callgraph_report(path):
    text = Path(path).read_text(errors="replace")
    functions = {}
    for name in ("AppV3_NetworkAdvance", "NetworkService_Observe", "CameraFrame_AdvanceSlot",
                 "eth_udp_video_poll", "NetworkFrames_RequestNext"):
        match = re.search(r'<P><STRONG><a name="[^"]*"></a>' + re.escape(name) + r'</STRONG>[^\n]*', text)
        if match is None:
            functions[name] = None
            continue
        end = text.find("<P><STRONG>", match.end())
        section = text[match.start():end if end != -1 else len(text)]
        frame = re.search(r"Stack size (\d+) bytes", section)
        depth = re.search(r"Max Depth = ([^<\r\n]+)", section)
        chain = re.search(r"Call Chain = ([^\r\n]+)", section)
        functions[name] = {
            "local_stack_bytes": int(frame[1]) if frame else None,
            "max_depth_text": html.unescape(depth[1]).strip() if depth else None,
            "call_chain": html.unescape(re.sub(r"<[^>]*>", "", chain[1])).strip() if chain else None,
        }
    maximum = re.search(r"Maximum Stack Usage =\s*(\d+) bytes", text)
    return {"functions": functions,
            "reported_maximum_bytes": int(maximum[1]) if maximum else None,
            "complete_task_stack_bound": False,
            "limitations": "Linker callgraph contains Unknown/function-pointer paths; hardware stack watermark NOT_RUN"}


def build_acceptance(source, destination, inputs, baseline):
    artifacts = destination / "artifacts"
    artifacts.mkdir()
    project = source / "MDK-ARM" / PROJECT_NAME
    # The frozen template is replaced only in this fresh generated source snapshot.
    if project.exists():
        project.unlink()
    audit = build_project(source / ORIGINAL_PROJECT, project, artifacts)
    write_json(destination / "project_audit.json", audit)
    write_json(destination / "project_effective_configuration.json", parse_project(project))
    rte = {path: path.read_bytes() for path in (source / "MDK-ARM/RTE").rglob("RTE_Components.h")}
    before = {name: sha(source / name) for name in inputs["source_sha256"]
              if name != "MDK-ARM/" + PROJECT_NAME}
    startup = subprocess.STARTUPINFO()
    startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startup.wShowWindow = 0
    command = [str(UV4), "-j0", "-r", str(project), "-t", TARGET_NAME, "-o", str(artifacts / "build.log")]
    write_json(destination / "build_command.json", {"argv": command, "cwd": str(project.parent),
                                                  "automatic_flash": False, "hardware": "NOT_RUN"})
    started = time.time()
    try:
        completed = subprocess.run(command, cwd=project.parent, startupinfo=startup,
                                   creationflags=subprocess.CREATE_NO_WINDOW, timeout=900)
    finally:
        for path, content in rte.items():
            if path.read_bytes() != content:
                path.write_bytes(content)
    log = (artifacts / "build.log").read_text(errors="replace")
    diagnostics = re.search(r"(\d+) Error\(s\), (\d+) Warning\(s\)", log)
    size = re.search(r"Program Size: Code=(\d+) RO-data=(\d+) RW-data=(\d+) ZI-data=(\d+)", log)
    files = {kind: artifacts / (OUTPUT_NAME + "." + kind) for kind in ("axf", "hex", "map")}
    fresh = all(path.is_file() and path.stat().st_mtime >= started - 1 for path in files.values())
    layout = map_report(files["map"]) if files["map"].is_file() else {}
    previous = map_report(baseline / (OUTPUT_NAME + ".map"))
    callgraph = callgraph_report(artifacts / (OUTPUT_NAME + ".htm"))
    old_callgraph = callgraph_report(baseline / (OUTPUT_NAME + ".htm"))
    original_log = (baseline / "build.log").read_text(errors="replace")
    old_size = re.search(r"Program Size: Code=(\d+) RO-data=(\d+) RW-data=(\d+) ZI-data=(\d+)", original_log)
    unchanged = before == {name: sha(source / name) for name in before}
    result = {
        "head": inputs["head"], "source_manifest": str(destination / "input_manifest.json"),
        "exit": completed.returncode,
        "errors": int(diagnostics[1]) if diagnostics else None,
        "warnings": int(diagnostics[2]) if diagnostics else None,
        "source_stable": unchanged, "fresh_artifacts": fresh,
        "generated_project_sha256": sha(project), "map": layout,
        "baseline_map": previous,
        "callgraph": callgraph, "baseline_callgraph": old_callgraph,
        "stack_sizes_unchanged": {key: row["bytes"] for key, row in layout.get("stacks", {}).items()} ==
                                 {key: row["bytes"] for key, row in previous["stacks"].items()},
        "size": dict(zip(("code", "ro", "rw", "zi"), map(int, size.groups()))) if size else None,
        "baseline_size": dict(zip(("code", "ro", "rw", "zi"), map(int, old_size.groups()))) if old_size else None,
        "artifacts": {kind: {"path": str(path), "bytes": path.stat().st_size, "sha256": sha(path)}
                      for kind, path in files.items() if path.is_file()},
        "hardware": "NOT_RUN", "fps25_hardware": "NOT_RUN", "automatic_flash": False,
        "controller_busy_fix": "OUT_OF_SCOPE; original controller retained byte-for-byte",
    }
    if result["size"] is not None and result["baseline_size"] is not None:
        result["size_delta_bytes"] = {key: result["size"][key] - result["baseline_size"][key]
                                      for key in result["size"]}
        result["flash_code_ro_delta_bytes"] = sum(result["size_delta_bytes"][key] for key in ("code", "ro"))
        result["ram_rw_zi_delta_bytes"] = sum(result["size_delta_bytes"][key] for key in ("rw", "zi"))
    result["status"] = "PASS" if completed.returncode == 0 and diagnostics and diagnostics.groups() == ("0", "0") and fresh and unchanged and all(
        layout.get(key) for key in ("fixed_layout_valid", "jpeg_exact_61440_at_axi", "single_acceptance_control_creator")) and result["stack_sizes_unchanged"] else "FAIL"
    write_json(destination / "build_manifest.json", result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--baseline-build", type=Path, default=ROOT.parent /
                        "udp_a3_build_final_comment_20261202_200851_644579/artifacts")
    parser.add_argument("--matrix", action="store_true", help="Also compile formal CM7 JPEG/Raw, CM4 and nine independent targets")
    parser.add_argument("--deps", type=Path)
    args = parser.parse_args()
    destination = args.output.resolve()
    destination.mkdir(parents=True, exist_ok=False)
    source, inputs = snapshot(destination)
    report = build_acceptance(source, destination, inputs, args.baseline_build.resolve())
    if args.matrix:
        command = [sys.executable, "-B", "Tests/Ethernet/run_production_matrix.py", "--section", "build",
                   "--output", str(destination / "matrix")]
        if args.deps:
            command.extend(("--deps", str(args.deps.resolve())))
        with (destination / "matrix_stdout.log").open("wb") as output:
            completed = subprocess.run(command, cwd=source, stdout=output, stderr=subprocess.STDOUT)
        report["matrix_exit"] = completed.returncode
        report["matrix_results"] = str(destination / "matrix/build-results.json")
        if completed.returncode:
            report["status"] = "FAIL"
        write_json(destination / "build_manifest.json", report)
    print(json.dumps({key: report.get(key) for key in ("status", "errors", "warnings", "source_stable", "matrix_exit", "hardware")}))
    return int(report["status"] != "PASS")


if __name__ == "__main__":
    raise SystemExit(main())
