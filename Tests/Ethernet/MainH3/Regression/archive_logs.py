"""Archive original JSON logs, including failed development runs, without binaries."""
from pathlib import Path
import argparse
import hashlib
import json
import shutil
import zipfile

HERE = Path(__file__).resolve().parent


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("final_run", type=Path)
    parser.add_argument("--pattern", default="h3_regression_20261205_*")
    parser.add_argument("--evidence-dir", type=Path, default=HERE / "Evidence")
    args = parser.parse_args()
    final = args.final_run.resolve()
    evidence = args.evidence_dir.resolve()
    evidence.mkdir(parents=True, exist_ok=False)
    shutil.copyfile(final / "results.json", evidence / "results.json")
    shutil.copyfile(final / "source_sha256.json", evidence / "input_sha256.json")
    inventory = []
    with zipfile.ZipFile(evidence / "original_json_logs.zip", "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for directory in sorted(final.parent.glob(args.pattern)):
            if not directory.is_dir():
                continue
            files = []
            for path in sorted(directory.glob("*.json")):
                name = path.relative_to(final.parent).as_posix()
                # Copy bytes unchanged. Successful reruns never replace failed records.
                archive.write(path, name)
                files.append({"path": name, "bytes": path.stat().st_size, "sha256": sha256(path)})
            result = directory / "results.json"
            summary = json.loads(result.read_text(encoding="utf-8")) if result.exists() else None
            inventory.append({"run": directory.name, "status": summary.get("status") if summary else "INCOMPLETE",
                "runs": summary.get("runs") if summary else None,
                "passed": summary.get("passed") if summary else None,
                "source_tree_stable": summary.get("source_tree_stable") if summary else None,
                "files": files})
    (evidence / "archive_index.json").write_text(json.dumps({"final_run": final.name,
        "hardware_verified": False, "archive_preserves_original_bytes": True,
        "excluded": ["object files", "AXF binaries", "scatter build products"], "runs": inventory},
        indent=2), encoding="utf-8")
    with zipfile.ZipFile(evidence / "original_json_logs.zip") as archive:
        for run in inventory:
            for row in run["files"]:
                assert hashlib.sha256(archive.read(row["path"])).hexdigest() == row["sha256"]
    files = sorted(path for path in evidence.iterdir() if path.is_file())
    (evidence / "SHA256SUMS").write_text("".join(f"{sha256(path)}  {path.name}\n" for path in files), encoding="ascii")
    print(json.dumps({"status": "PASS", "archived_runs": len(inventory),
        "archived_files": sum(len(run["files"]) for run in inventory),
        "all_archive_entries_sha256_verified": True}, indent=2))


if __name__ == "__main__":
    main()
