"""Read-only source checks for the U1-C acceptance A0/A1 design.

This tool does not generate a Keil project, compile, create a firmware image,
access a network interface, or access a debug probe.
"""
from pathlib import Path
import argparse
import hashlib
import json
import subprocess
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[4]
BASE = "afc08145ae878d9388d451032448bae3b1a1fe2a"
BRANCH = "codex/ethernet-udp-video-acceptance-a0-a1"
EVIDENCE = (
    ("CM7/ApplicationV3/Tasks/service_tasks.c", "static void AppV3_ControlRun"),
    ("CM7/ApplicationV3/Tasks/service_tasks.c", "SysResult_t ControlTask_Create"),
    ("CM7/ApplicationV3/Tasks/service_tasks.c", "static StackType_t s_control_stack[768U]"),
    ("CM7/ApplicationV3/Tasks/service_tasks.c", "SysResult_t AppV3_CreateThread"),
    ("CM7/ApplicationV3/Tasks/service_tasks.c", "void AppV3_ServiceRun"),
    ("CM7/ApplicationV3/Tasks/service_tasks.c", "App_TasksReleaseBoot()"),
    ("CM7/ApplicationV3/Tasks/service_tasks.c", "NetworkService_Request(id,"),
    ("CM7/ApplicationV3/Core/app_tasks.c", "result = ControlTask_Create()"),
    ("CM7/ApplicationV3/Core/app_services.c", "static const AppV3ServiceRecord_t s_services[]"),
    ("CM7/ApplicationV3/Runtime/service_record.c", "#define RECORD_HOLDERS 4U"),
    ("CM7/ApplicationV3/Runtime/service_events.c", "#define BUSINESS_SUBSCRIPTIONS 3U"),
    ("CM7/ApplicationV3/Runtime/service_events.c", "#define BUSINESS_BATCH 4U"),
    ("CM7/ApplicationV3/Runtime/service_events.c", "SysResult_t AppV3Business_Subscribe"),
    ("CM7/ApplicationV3/Runtime/service_events.c", "SysResult_t AppV3Business_Drain"),
    ("CM7/ApplicationV3/Runtime/service_mailbox.c", "memcpy(command.payload, payload"),
    ("CM7/ApplicationV3/Runtime/service_mailbox.c", "previous = &mailbox->last_command[requester]"),
    ("CM7/ApplicationV3/Services/Network/network_service.c", "SysResult_t NetworkService_RequestConfig"),
    ("CM7/ApplicationV3/Services/Network/network_service.c", "if (!NetworkFrames_Retired())"),
    ("CM7/ApplicationV3/Services/Network/network_service.c", "#define NETWORK_STOP_TIMEOUT_MS 130000U"),
    ("CM7/ApplicationV3/Services/Camera/camera_service.c", "#define CAMERA_HW_TIMEOUT_MS 3000U"),
    ("CM7/ApplicationV3/Services/Camera/camera_service.c", "if (!admission)"),
    ("CM7/ApplicationV3/Services/Network/network_frames.c", "s_frames.state = NETWORK_FRAME_CONSUMED_PENDING"),
)

def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT).decode("utf-8").strip()

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def source_lines(path):
    data = path.read_bytes()
    try:
        return data.decode("utf-8").splitlines()
    except UnicodeDecodeError:
        return data.decode("gb18030").splitlines()

def is_protected(path):
    suffix = Path(path).suffix.lower()
    return (
        not path.startswith("Tests/") and suffix in (".c", ".h")
        or path.startswith("MDK-ARM/") and suffix in (".uvprojx", ".sct", ".ini", ".uvoptx")
    )

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    git("merge-base", "--is-ancestor", BASE, "HEAD")
    assert git("branch", "--show-current") == BRANCH
    baseline_paths = set(git("ls-tree", "-r", "--name-only", BASE).splitlines())
    indexed_paths = set(git("ls-files").splitlines())
    protected = sorted(path for path in baseline_paths | indexed_paths if is_protected(path))
    changed = set(git("diff", BASE, "--name-only").splitlines())
    untracked = set(git("ls-files", "--others", "--exclude-standard").splitlines())
    assert not any(is_protected(path) for path in changed | untracked), "Protected inputs changed"
    manifest = {path: sha(ROOT / path) for path in protected}
    findings = []
    for path, needle in EVIDENCE:
        matches = [
            {"line": i, "text": line.strip()}
            for i, line in enumerate(source_lines(ROOT / path), 1)
            if needle in line
        ]
        assert matches, (path, needle)
        findings.append({"file": path, "needle": needle, "matches": matches})
    project = ET.parse(ROOT / "MDK-ARM/h7_mac.uvprojx")
    cm7 = next(target for target in project.findall(".//Target")
               if target.findtext("TargetName") == "h7_mac_CM7")
    cm7_sources = [node.findtext("FilePath").replace(chr(92), "/")
                   for node in cm7.findall(".//File") if node.findtext("FileType") == "1"]
    original = "../CM7/ApplicationV3/Tasks/service_tasks.c"
    assert cm7_sources.count(original) == 1
    assert cm7.findtext(".//CreateHexFile") == "0"
    assert cm7.findtext(".//Flash4") == "program_cm4.ini"
    proposed_wrapper = "Tests/Ethernet/UdpVideo/Acceptance/acceptance_control_tasks.c"
    included = Path(proposed_wrapper).parent.joinpath(
        "../../../../CM7/ApplicationV3/Tasks/service_tasks.c")
    assert (ROOT / included).resolve() == ROOT / "CM7/ApplicationV3/Tasks/service_tasks.c"
    payload = {
        "scope": "A0_A1_STATIC_SOURCE_AUDIT",
        "baseline": BASE,
        "branch": BRANCH,
        "result": "PASS",
        "proof_level": "SOURCE_DERIVED_FEASIBILITY",
        "compile_link": "NOT_RUN",
        "project_generation": "NOT_RUN",
        "firmware_generation": "NOT_RUN",
        "hardware": "NOT_RUN",
        "production_c_h_count": sum(Path(p).suffix.lower() in (".c", ".h") for p in manifest),
        "protected_file_count": len(manifest),
        "manifest_sha256": hashlib.sha256(json.dumps(
            manifest, sort_keys=True, separators=(",", ":")).encode()).hexdigest(),
        "protected_inputs_sha256": manifest,
        "source_evidence": findings,
        "keil_cm7": {
            "production_translation_units": cm7_sources,
            "original_service_tasks_occurrences": cm7_sources.count(original),
            "existing_hex_output": cm7.findtext(".//CreateHexFile"),
            "existing_flash4": cm7.findtext(".//Flash4"),
        },
        "proposal": {
            "exclude_independent_translation_unit": original,
            "add_test_translation_unit": proposed_wrapper,
            "local_macro": "ControlTask_Create=UdpAcceptance_ProductControlTaskCreate",
            "public_creator": "ControlTask_Create",
            "original_control_stack_bytes": 3072,
            "original_control_priority": 2,
            "new_tasks": 0,
            "new_freertos_queues": 0,
            "business_subscription_slots": 1,
            "strict_single_wire_frame": "BLOCKED_SCOPE_DECISION",
        },
    }
    output = args.output.resolve()
    if output.exists():
        raise FileExistsError(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    assert manifest == {path: sha(ROOT / path) for path in protected}
    print(json.dumps({"status": "PASS", "protected_files": len(manifest),
                      "production_c_h": payload["production_c_h_count"],
                      "output": str(output), "output_sha256": sha(output)}))

if __name__ == "__main__":
    main()
