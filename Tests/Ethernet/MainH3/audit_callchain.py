"""Verify the actual linked H3 Control/Supervisor call chain without a board."""
from pathlib import Path
import argparse
import hashlib
import json
import re
import subprocess

from prepare import NAME

FROMELF = Path("D:/32/ARM/ARMCC/bin/fromelf.exe")
REQUIRED = {
    "control": "i.AppV3_ControlRun",
    "wrapper": "i.$Sub$$AppV3Supervisor_Poll",
    "bridge": "i.H3Control_Poll",
    "original": "i.AppV3Supervisor_Poll",
}
SECTION = re.compile(r"^\s*(i\.\S+)\s*$", re.MULTILINE)
INSTRUCTION = re.compile(r"^\s*0x([0-9a-f]+):", re.IGNORECASE)
CALL = re.compile(r"\b(BL|BLX)\s+([^\s;]+)\s*;\s*0x([0-9a-f]+)", re.IGNORECASE)


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def preserve(path, data):
    """An identical recheck is allowed; a different historical result is preserved."""
    path = Path(path)
    if path.exists():
        if path.read_bytes() != data:
            raise FileExistsError("Preserve the previous audit before changing evidence: " + str(path))
    else:
        with path.open("xb") as output:
            output.write(data)


def inspect_disassembly(text):
    """Require direct BL edges in this image, rather than infer from source/flags."""
    matches = list(SECTION.finditer(text))
    sections = {}
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        sections.setdefault(match[1], []).append(text[match.start():end])

    functions = {}
    for role, section in REQUIRED.items():
        rows = sections.get(section, [])
        if len(rows) != 1:
            functions[role] = {"section": section, "occurrences": len(rows), "start": None,
                               "calls": [], "excerpt": ""}
            continue
        body = rows[0]
        instructions = []
        calls = []
        for line in body.splitlines():
            instruction = INSTRUCTION.match(line)
            if instruction is None:
                continue
            address = int(instruction[1], 16)
            instructions.append(address)
            call = CALL.search(line)
            if call is not None:
                calls.append({"address": address, "operation": call[1].upper(),
                              "symbol": call[2], "target": int(call[3], 16), "line": line.strip()})
        functions[role] = {"section": section, "occurrences": 1,
                           "start": instructions[0] if instructions else None,
                           "instructions": len(instructions), "calls": calls, "excerpt": body}

    def edge(source, target):
        destination = functions[target]["start"]
        return destination is not None and any(
            (call["target"] & ~1) == destination for call in functions[source]["calls"])

    def named(source, target):
        return any(call["symbol"] == target for call in functions[source]["calls"])

    ready = all(functions[role]["occurrences"] == 1 and functions[role]["start"] is not None
                for role in REQUIRED)
    checks = {
        "four_unique_function_sections": ready,
        "original_control_calls_public_poll_wrapper": edge("control", "wrapper"),
        "wrapper_calls_h3_bridge": edge("wrapper", "bridge"),
        "bridge_calls_original_supervisor": edge("bridge", "original"),
        "wrapper_and_original_are_distinct": ready and functions["wrapper"]["start"] != functions["original"]["start"],
        "bridge_does_not_reenter_wrapper": ready and not edge("bridge", "wrapper"),
        "original_supervisor_does_not_call_bridge": ready and not edge("original", "bridge") and not edge("original", "wrapper"),
        "original_control_boot_release_retained": named("control", "App_TasksReleaseBoot"),
        "original_control_business_drain_retained": named("control", "AppV3Business_Drain"),
    }
    return {"status": "PASS" if all(checks.values()) else "FAIL", "checks": checks,
            "functions": functions}


def audit(directory, output=None, fromelf=FROMELF):
    directory = Path(directory).resolve()
    output = directory if output is None else Path(output).resolve()
    output.mkdir(parents=True, exist_ok=True)
    axf = directory / "artifacts" / (NAME + ".axf")
    manifest_path = directory / "input_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    image_hash = digest(axf)
    command = [str(Path(fromelf).resolve()), "--text", "-c", str(axf)]
    completed = subprocess.run(command, capture_output=True, check=False)
    raw_path = output / "CALLCHAIN_FROMELF.txt"
    preserve(raw_path, completed.stdout)
    preserve(output / "CALLCHAIN_FROMELF_STDERR.txt", completed.stderr)
    result = inspect_disassembly(completed.stdout.decode("utf-8", errors="replace"))
    result["checks"]["fromelf_exit_success"] = completed.returncode == 0
    result["checks"]["image_unchanged_during_disassembly"] = digest(axf) == image_hash
    result["status"] = "PASS" if all(result["checks"].values()) else "FAIL"
    excerpts = "\n\n".join(result["functions"][role].pop("excerpt") for role in REQUIRED)
    excerpt_path = output / "CALLCHAIN_EXCERPTS.txt"
    preserve(excerpt_path, excerpts.encode("utf-8"))
    result.update({"baseline": manifest["baseline"], "axf": str(axf), "axf_sha256": image_hash,
                   "input_manifest_sha256": digest(manifest_path), "command": command,
                   "native_exit": completed.returncode, "fromelf_sha256": digest(fromelf),
                   "audit_source_sha256": digest(__file__), "full_disassembly": str(raw_path),
                   "full_disassembly_sha256": digest(raw_path), "excerpts": str(excerpt_path),
                   "excerpts_sha256": digest(excerpt_path), "hardware": "NOT_RUN",
                   "scope": "actual final-image direct BL edges, not regression-image inference"})
    preserve(output / "callchain_audit.json",
             (json.dumps(result, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    print(json.dumps({"status": result["status"], "checks": result["checks"],
                      "axf_sha256": image_hash}, ensure_ascii=False))
    return result["status"] == "PASS"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--fromelf", type=Path, default=FROMELF)
    arguments = parser.parse_args()
    raise SystemExit(0 if audit(arguments.directory, arguments.output, arguments.fromelf) else 1)
