"""Resume only interrupted build targets in a fresh copy; preserve all original evidence."""
from pathlib import Path
import hashlib
import json
import re
import shutil
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
BUILD = HERE.parents[1]
FROZEN = BUILD / "source"
SOURCE = HERE / "source"
SHA = "78278968afafe881f8bda2584c490206ef9a191a"

def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def write(path, payload):
    with Path(path).open("x", encoding="utf-8") as output:
        json.dump(payload, output, ensure_ascii=False, indent=2)
        output.write("\n")

def git(*args, cwd=FROZEN):
    return subprocess.check_output(["git", "-c", "safe.directory=" + str(cwd), *args], cwd=cwd)

def main():
    manifest = json.loads((BUILD / "input_manifest.json").read_text(encoding="utf-8"))
    original = json.loads((BUILD / "matrix/build-results.json").read_text(encoding="utf-8"))
    assert manifest["head"] == original["source_commit"] == SHA
    assert git("rev-parse", "HEAD").decode().strip() == SHA
    protected_paths = [BUILD / "matrix/build-results.json", BUILD / "matrix_stdout.log",
                       BUILD / "build_manifest.json", *sorted((BUILD / "artifacts").glob("*")),
                       *sorted((BUILD / "matrix").glob("*.log")),
                       FROZEN / "output/Ethernet/e42_build.log",
                       FROZEN / "MDK-ARM/RTE/_h7_mac_CM7/RTE_Components.h"]
    protected = {str(path): digest(path) for path in protected_paths if path.is_file()}
    subprocess.run(["git", "clone", "--shared", "--no-checkout", str(FROZEN), str(SOURCE)],
                   check=True, capture_output=True)
    git("read-tree", "HEAD", cwd=SOURCE)
    names = git("ls-files", "-z").decode("utf-8").split("\0")
    for name in names:
        if not name or name.startswith("Docs/"):
            continue
        old, new = FROZEN / name, SOURCE / name
        new.resolve().relative_to(SOURCE.resolve())
        new.parent.mkdir(parents=True, exist_ok=True)
        if name in ("MDK-ARM/h7_mac_udp_acceptance.uvprojx",
                    "MDK-ARM/RTE/_h7_mac_CM7/RTE_Components.h"):
            new.write_bytes(git("show", SHA + ":" + name))
        else:
            shutil.copyfile(old, new)
    mismatches = [name for name, sha in manifest["source_sha256"].items()
                  if not (SOURCE / name).is_file() or digest(SOURCE / name) != sha]
    write(HERE / "source_verification.json", {"source_commit": SHA,
          "expected_count": len(manifest["source_sha256"]), "mismatches": mismatches,
          "status": "PASS" if not mismatches else "FAIL", "hardware": "NOT_RUN",
          "note": "Fresh snapshot avoids overwriting interrupted e42 logs; original generated acceptance XML and interrupted RTE are reconstructed ONLY in this new snapshot from exact committed bytes."})
    assert not mismatches
    rows = {}
    commands = []
    cases = [("firmware_" + variant.replace("-", "_"),
              ["Tests/Ethernet/build_firmware.py", "--" + variant], variant.replace("-", "_"))
             for variant in ("e42", "e5", "e6", "e7", "e7-v1", "e7-v1-axi", "e7-v1-qvga")]
    cases += [("production_network", ["Tests/Ethernet/build_production.py", "--output", str(HERE / "production_network")], None),
              ("hardware_acceptance", ["Tests/Ethernet/build_production.py", "--acceptance", "--output", str(HERE / "hardware_acceptance")], None)]
    for number, (key, arguments, variant) in enumerate(cases, 1):
        assert key not in original["results"]
        command = [sys.executable, "-B", *arguments]
        started = time.time()
        with (HERE / (key + ".log")).open("xb") as output:
            result = subprocess.run(command, cwd=SOURCE, stdout=output, stderr=subprocess.STDOUT)
        commands.append({"argv": command, "cwd": str(SOURCE), "exit": result.returncode,
                         "elapsed_seconds": time.time() - started, "hardware": "NOT_RUN"})
        payload_path = SOURCE / "output/Ethernet" / (variant + "_result.json") if variant else HERE / key / "manifest.json"
        payload = json.loads(payload_path.read_text(encoding="utf-8")) if payload_path.is_file() else {}
        ok = result.returncode == 0 and payload.get("errors") == payload.get("warnings") == 0 and payload.get("source_stable") is True
        rows[key] = {"exit": result.returncode, "status": "PASS" if ok else "FAIL",
                     "errors": payload.get("errors"), "warnings": payload.get("warnings"),
                     "size": payload.get("size"), "result_path": str(payload_path),
                     "result_sha256": digest(payload_path) if payload_path.exists() else None}
        write(HERE / ("commands_%02d.json" % number), commands)
        write(HERE / ("resume_results_%02d.json" % number), {"source_commit": SHA, "results": rows})
        print(key, rows[key], flush=True)
    source_after = {name: digest(SOURCE / name) for name in manifest["source_sha256"]}
    preserved = all(Path(name).is_file() and digest(name) == sha for name, sha in protected.items())
    aggregate = {**original["results"], **rows}
    ok = len(aggregate) == 14 and all(row["status"] == "PASS" for row in aggregate.values())
    ok = ok and source_after == manifest["source_sha256"] and preserved
    write(HERE / "aggregate_build_results.json", {
        "status": "PASS" if ok else "FAIL", "source_commit": SHA,
        "original_partial_report": str(BUILD / "matrix/build-results.json"),
        "original_partial_sha256": protected[str(BUILD / "matrix/build-results.json")],
        "inherited_pass_count": len(original["results"]), "resumed_count": len(rows),
        "results": aggregate, "resume_source_stable": source_after == manifest["source_sha256"],
        "old_interrupted_source_now_matches_manifest": False,
        "old_interrupted_rte_sha256": digest(FROZEN / "MDK-ARM/RTE/_h7_mac_CM7/RTE_Components.h"),
        "inherited_passes": "Only completed PASS results are inherited; original source_stable was true at that completed checkpoint, not claimed for the interrupted source afterward.",
        "original_evidence_preserved": preserved, "protected_sha256": protected,
        "hardware": "NOT_RUN", "automatic_flash": False})
    return int(not ok)

if __name__ == "__main__":
    raise SystemExit(main())
