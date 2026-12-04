"""Build a uniquely named, isolated controller-fix image; never flash or access a probe."""

from copy import deepcopy
from pathlib import Path
import argparse
import html
import importlib.util
import json
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[5]
ACCEPTANCE = ROOT / "Tests/Ethernet/UdpVideo/Acceptance"
sys.path.insert(0, str(ACCEPTANCE))
from prepare_acceptance import derive_project, ORIGINAL_PROJECT
from audit_project import audit_project, parse_project, TARGET_NAME as LEGACY_TARGET, OUTPUT_NAME as LEGACY_OUTPUT

spec = importlib.util.spec_from_file_location("busy_fix_build_common",
    ROOT / "Tests/Ethernet/UdpVideo/Performance25/build_candidate.py")
common = importlib.util.module_from_spec(spec)
spec.loader.exec_module(common)

BASELINE = "29ae20f4cb521a121610d4be38939b0d7ea7efa7"
TARGET_NAME = "UDP_Acceptance_BUSY_FIX_CM7"
OUTPUT_NAME = "h7_udp_acceptance_busy_fix_cm7"
PROJECT_NAME = "h7_mac_udp_acceptance_busy_fix.uvprojx"
A3_DIRECTORY = "udp_a3_build_final_comment_20261202_200851_644579/artifacts"
PERFORMANCE_DIRECTORY = "udp_25fps_build_20261203_02/artifacts"
FROZEN_ARTIFACTS = {
    A3_DIRECTORY + "/h7_udp_acceptance_cm7.axf": "087feb7ade0af696a256fff9bdff4c5f2a558c32e683cbf24cdab897f661493d",
    A3_DIRECTORY + "/h7_udp_acceptance_cm7.hex": "753bc13340eb3d2310c911471b0dcf009b32d49903ea76270be70737b662f736",
    A3_DIRECTORY + "/h7_udp_acceptance_cm7.map": "1c4720dc7286a98ddd3c05359353de07caa94b3b8d56df5f4139af469525be5c",
    PERFORMANCE_DIRECTORY + "/h7_udp_acceptance_cm7.axf": "f6bc2b33a145cd1e47434260bfc634508176d93f411b353671988faf82285afd",
    PERFORMANCE_DIRECTORY + "/h7_udp_acceptance_cm7.hex": "ec254a6cc9ec51ceca850c1a99f7afd8555333ae234c953e03751c570047c094",
    PERFORMANCE_DIRECTORY + "/h7_udp_acceptance_cm7.map": "e9bb4360e43881c2f710de8bdc33f10898f2f997aeccaef9d93f609cb85ddc94",
}
USER_RTE_SHA256 = "270b61dded9e5eeb243f633224ced83b1c81bc11f38abf5bc68e9d03d072ba8d"
CONTROLLER_FUNCTIONS = (
    "Acceptance_ReadCommand", "Acceptance_AdmitForeground", "Acceptance_DispatchForeground",
    "Acceptance_Command", "Acceptance_AdvancePending", "Acceptance_Cleanup", "Acceptance_Finish",
    "UdpAcceptance_Poll", "UdpAcceptance_ControlStep",
)


def controller_objects(path):
    text = Path(path).read_text(errors="replace")
    names = ("s_acceptance", "g_udp_acceptance_status", "g_udp_acceptance_command", "s_acceptance_command_id")
    rows = {}
    for name in names:
        match = re.search(r"^\s*" + name + r"\s+(0x[\da-f]+)\s+Data\s+(\d+)\s+"
                          r"udp_acceptance_controller\.o\([^\r\n]+", text, re.M | re.I)
        rows[name] = {"address": int(match[1], 16), "bytes": int(match[2]),
                      "map_line": match[0].strip()} if match else None
    return rows


def controller_callgraph(path):
    text = Path(path).read_text(errors="replace")
    functions = {}
    for name in CONTROLLER_FUNCTIONS:
        match = re.search(r'<P><STRONG><a name="[^"]*"></a>' + name + r'</STRONG>[^\n]*', text)
        if match is None:
            functions[name] = {"status": "NOT_LISTED_POSSIBLY_INLINED_OR_REMOVED",
                               "local_stack_bytes": None, "max_depth_text": None, "call_chain": None}
            continue
        end = text.find("<P><STRONG>", match.end())
        section = text[match.start():end if end != -1 else len(text)]
        frame = re.search(r"Stack size (\d+) bytes", section)
        depth = re.search(r"Max Depth = ([^<\r\n]+)", section)
        chain = re.search(r"Call Chain = ([^\r\n]+)", section)
        functions[name] = {
            "status": "PRESENT", "local_stack_bytes": int(frame[1]) if frame else None,
            "max_depth_text": html.unescape(depth[1]).strip() if depth else None,
            "call_chain": html.unescape(re.sub(r"<[^>]*>", "", chain[1])).strip() if chain else None,
        }
    return {"functions": functions, "complete_task_stack_bound": False,
            "limitations": "Unknown/indirect paths remain unknown; absence is not zero stack usage; hardware watermark NOT_RUN"}


def audit_busy_project(original, candidate):
    """Normalize only the approved names, then reuse the complete existing configuration audit."""
    root = deepcopy(candidate.getroot() if isinstance(candidate, ET.ElementTree) else candidate)
    targets = root.findall("./Targets/Target")
    if len(targets) != 1 or targets[0].findtext("TargetName") != TARGET_NAME:
        raise ValueError("Expected the unique BUSY-fix target")
    target = targets[0]
    output = target.find("./TargetOption/TargetCommonOption/OutputName")
    if output is None or output.text != OUTPUT_NAME:
        raise ValueError("Expected the unique BUSY-fix output basename")
    target.find("TargetName").text = LEGACY_TARGET
    output.text = LEGACY_OUTPUT
    for info in root.findall("./RTE/components/component/targetInfos/targetInfo"):
        if info.get("name") != TARGET_NAME:
            raise ValueError("Unexpected BUSY-fix RTE target association")
        info.set("name", LEGACY_TARGET)
    report = audit_project(original, root)
    return {**report, "target": TARGET_NAME, "output_name": OUTPUT_NAME,
            "normalized_audit_target": LEGACY_TARGET,
            "additional_allowlist": ["TargetName", "RTE component target association", "OutputName"]}


def derive_busy_project(original, artifacts):
    tree = derive_project(original, artifacts)
    root = tree.getroot()
    target = root.find("./Targets/Target")
    target.find("TargetName").text = TARGET_NAME
    target.find("./TargetOption/TargetCommonOption/OutputName").text = OUTPUT_NAME
    for info in root.findall("./RTE/components/component/targetInfos/targetInfo"):
        if info.get("name") != LEGACY_TARGET:
            raise ValueError("Unexpected inherited acceptance RTE target")
        info.set("name", TARGET_NAME)
    audit_busy_project(original, tree)
    return tree


def is_production_input(name):
    suffix = Path(name).suffix.lower()
    return (not name.startswith(("Tests/", "Docs/")) and suffix in (".c", ".h", ".s") or
            name.startswith("MDK-ARM/") and suffix in (".uvprojx", ".uvoptx", ".sct", ".ini"))


def production_inputs():
    """Reject any production or original Keil edit relative to the explicitly authorized baseline."""
    common.git("merge-base", "--is-ancestor", BASELINE, "HEAD")
    dirty = common.git("diff", BASELINE, "--name-only").splitlines()
    untracked = common.git("ls-files", "--others", "--exclude-standard").splitlines()
    forbidden = [name for name in dirty + untracked if is_production_input(name)]
    if forbidden:
        raise ValueError("Production/original project inputs changed: " + repr(forbidden))
    names = common.git("ls-tree", "-r", "--name-only", BASELINE).splitlines()
    return {name: common.sha(ROOT / name) for name in names if is_production_input(name)}


def protection_snapshot(workspace):
    paths = {workspace / "output" / name: expected for name, expected in FROZEN_ARTIFACTS.items()}
    paths[workspace / "MDK-ARM/RTE/_h7_mac_CM7/RTE_Components.h"] = USER_RTE_SHA256
    rows = {}
    for path, expected in paths.items():
        if not path.is_file() or common.sha(path) != expected:
            raise ValueError("Protected artifact missing or SHA-256 mismatch: " + str(path))
        rows[str(path)] = {"bytes": path.stat().st_size, "sha256": expected}
    return rows


def build(destination, workspace):
    destination, workspace = destination.resolve(), workspace.resolve()
    if destination.is_relative_to(ROOT.resolve()) or destination.exists():
        raise ValueError("Use a fresh output directory outside the candidate repository")
    for directory in (A3_DIRECTORY, PERFORMANCE_DIRECTORY):
        if destination.is_relative_to((workspace / "output" / directory).parent.resolve()):
            raise ValueError("Refuse an output directory within an old build")
    production = production_inputs()
    protection = protection_snapshot(workspace)
    destination.mkdir(parents=True)
    common.write_json(destination / "protection_before.json", protection)
    common.write_json(destination / "production_sha256.json", production)
    source, inputs = common.snapshot(destination)
    artifacts = destination / "artifacts"
    artifacts.mkdir()
    project = source / "MDK-ARM" / PROJECT_NAME
    if project.exists():
        raise FileExistsError(project)
    original = ET.parse(source / ORIGINAL_PROJECT)
    tree = derive_busy_project(original, artifacts)
    ET.indent(tree, space="  ")
    tree.write(project, encoding="utf-8", xml_declaration=True)
    common.write_json(destination / "project_audit.json", audit_busy_project(original, tree))
    common.write_json(destination / "effective_project.json", parse_project(project))
    before = {name: common.sha(source / name) for name in inputs["source_sha256"]}
    rte = {path: path.read_bytes() for path in (source / "MDK-ARM/RTE").rglob("RTE_Components.h")}
    command = [str(common.UV4), "-j0", "-r", str(project), "-t", TARGET_NAME,
               "-o", str(artifacts / "build.log")]
    common.write_json(destination / "build_command.json", {"argv": command, "cwd": str(project.parent),
                      "hardware": "NOT_RUN", "automatic_flash": False})
    startup = subprocess.STARTUPINFO()
    startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startup.wShowWindow = 0
    started = time.time()
    try:
        result = subprocess.run(command, cwd=project.parent, startupinfo=startup,
                                creationflags=subprocess.CREATE_NO_WINDOW, timeout=900)
        common.write_json(destination / "native_build_exit.json", {"argv": command,
                          "exit": result.returncode, "hardware": "NOT_RUN", "automatic_flash": False})
    finally:
        # Only this newly created source snapshot can be changed by uVision.
        for path, content in rte.items():
            if path.read_bytes() != content:
                path.write_bytes(content)
        common.write_json(destination / "protection_after.json", protection_snapshot(workspace))
    log = (artifacts / "build.log").read_text(errors="replace")
    diagnostics = re.search(r"(\d+) Error\(s\), (\d+) Warning\(s\)", log)
    size = re.search(r"Program Size: Code=(\d+) RO-data=(\d+) RW-data=(\d+) ZI-data=(\d+)", log)
    files = {kind: artifacts / (OUTPUT_NAME + "." + kind) for kind in ("axf", "hex", "map")}
    fresh = all(path.is_file() and path.stat().st_mtime >= started - 1 for path in files.values())
    layout = common.map_report(files["map"]) if files["map"].is_file() else {}
    baseline = workspace / "output" / PERFORMANCE_DIRECTORY
    old_map = common.map_report(baseline / (LEGACY_OUTPUT + ".map"))
    controller_ram = controller_objects(files["map"])
    old_controller_ram = controller_objects(baseline / (LEGACY_OUTPUT + ".map"))
    ram_delta = {name: row["bytes"] - old_controller_ram[name]["bytes"]
                 for name, row in controller_ram.items() if row is not None and old_controller_ram[name] is not None}
    stacks_equal = {key: row["bytes"] for key, row in layout.get("stacks", {}).items()} == {
        key: row["bytes"] for key, row in old_map["stacks"].items()}
    source_stable = before == {name: common.sha(source / name) for name in before}
    production_stable = production == production_inputs()
    protection_after = protection_snapshot(workspace)
    common.write_json(destination / "protection_after.json", protection_after)
    report = {"baseline": BASELINE, "source_head": inputs["head"], "target": TARGET_NAME,
              "output_name": OUTPUT_NAME, "generated_project": str(project),
              "generated_project_sha256": common.sha(project), "source_stable": source_stable,
              "production_unchanged": production_stable, "prior_artifacts_unchanged": protection == protection_after,
              "exit": result.returncode, "errors": int(diagnostics[1]) if diagnostics else None,
              "warnings": int(diagnostics[2]) if diagnostics else None, "artifacts_fresh": fresh,
              "size": dict(zip(("code", "ro", "rw", "zi"), map(int, size.groups()))) if size else None,
              "map": layout, "baseline_map": old_map, "allocated_stack_sizes_unchanged": stacks_equal,
              "controller_objects": controller_ram, "baseline_controller_objects": old_controller_ram,
              "controller_object_delta_bytes": ram_delta,
              "controller_callgraph": controller_callgraph(artifacts / (OUTPUT_NAME + ".htm")),
              "baseline_controller_callgraph": controller_callgraph(baseline / (LEGACY_OUTPUT + ".htm")),
              "callgraph": common.callgraph_report(artifacts / (OUTPUT_NAME + ".htm")),
              "hardware_stack_watermark": "NOT_RUN", "hardware": "NOT_RUN", "automatic_flash": False,
              "artifacts": {kind: {"path": str(path), "bytes": path.stat().st_size, "sha256": common.sha(path)}
                            for kind, path in files.items() if path.is_file()}}
    report["status"] = "PASS" if result.returncode == 0 and diagnostics and diagnostics.groups() == ("0", "0") and fresh and source_stable and production_stable and protection == protection_after and stacks_equal and all(
        layout.get(key) for key in ("fixed_layout_valid", "jpeg_exact_61440_at_axi", "single_acceptance_control_creator")) else "FAIL"
    common.write_json(destination / "build_manifest.json", report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--protected-workspace", type=Path, default=ROOT.parent.parent)
    args = parser.parse_args()
    report = build(args.output, args.protected_workspace)
    print(json.dumps({key: report[key] for key in ("status", "target", "output_name", "errors", "warnings", "hardware")}))
    return int(report["status"] != "PASS")


if __name__ == "__main__":
    raise SystemExit(main())
