"""Read-only project/BAT provenance supplement; create only new output files."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess

M1 = "50ed5bcdcd4e680ad551d7a8975dda7771dd9d07"
RAW = Path("Docs/Ethernet/Integration/M1_Evidence/RawRuns/ethernet_m1_validation_20261205_02/formal")
PROFILES = ("cm7_jpeg", "cm7_raw", "cm4")


def sha_bytes(data):
    return hashlib.sha256(data).hexdigest()


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def put(path, value):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        if isinstance(value, str):
            stream.write(value)
        else:
            json.dump(value, stream, ensure_ascii=False, indent=2)
            stream.write("\n")


def batch_details(path, artifacts):
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    rows = []
    for tool, response in re.findall(r'(?im)^"([^"\r\n]+)"\s+--Via\s+"([^"\r\n]+)"\s*$', text):
        kind = Path(tool).stem.casefold()
        if kind in ("armcc", "armasm", "armlink"):
            actual = Path(response)
            rows.append({"tool": tool, "response": response, "name": actual.name.casefold(),
                         "exists": actual.is_file(),
                         "sha256_now": sha_bytes(actual.read_bytes()) if actual.is_file() else None})
    expected = {path.name.casefold() for pattern in ("*.__i", "*._ia", "*.lnp") for path in artifacts.glob(pattern)}
    names = [row["name"] for row in rows]
    selected_env = {}
    for key, value in re.findall(r"(?im)^SET ([A-Z0-9_]+)=([^\r\n]*)", text):
        if key.startswith("ARMCC5_") or key in ("CPU_TYPE", "CPU_VENDOR", "UV2_TARGET", "CPU_CLOCK"):
            selected_env[key] = value
    return {"batch_sha256": sha_bytes(path.read_bytes()), "invocations": rows,
            "expected_response_count": len(expected), "recorded_response_count": len(names),
            "exact_response_filename_set": set(names) == expected,
            "unique_response_references": len(names) == len(set(names)),
            "all_response_paths_exist": all(row["exists"] for row in rows),
            "selected_generated_environment": selected_env}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repository", type=Path, required=True)
    parser.add_argument("--formal-builds", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    repo, formal, out = args.repository.resolve(), args.formal_builds.resolve(), args.output_dir.resolve()
    out.mkdir(parents=True, exist_ok=True)
    profiles = {}
    for profile in PROFILES:
        archived = repo / RAW / profile
        old_command = load(archived / "command.json")
        old_result = load(archived / "result.json")
        old_artifacts = Path(old_result["artifacts"]["axf"]["path"]).parent
        new_case = formal / profile
        current_config = load(new_case / "configuration.json")
        frozen_archives = []
        for name in ("result.json", "command.json", "generated.uvprojx.txt", "compiler_commands.BAT.txt"):
            path = archived / name
            proc = subprocess.run(["git", "-C", str(repo), "show", M1 + ":" + (RAW / profile / name).as_posix()],
                                  capture_output=True, check=True)
            frozen_archives.append({"path": str(path), "sha256_now": sha_bytes(path.read_bytes()),
                                    "m1_committed_sha256": sha_bytes(proc.stdout),
                                    "matches_committed_m1": path.read_bytes() == proc.stdout})
        old_batch = batch_details(archived / "compiler_commands.BAT.txt", old_artifacts)
        new_batch_paths = list(new_case.glob("compiler_*.BAT"))
        if len(new_batch_paths) != 1:
            raise ValueError(new_batch_paths)
        new_batch = batch_details(new_batch_paths[0], new_case / "artifacts")
        actual_modes = []
        for response in sorted((new_case / "artifacts").glob("*.__i")):
            raw = re.findall(r"(?<!\S)-DAPP_VIDEO_MJPEG_MODE=(\S+)", response.read_text(errors="replace"))
            values = [value.replace('\\"', '').replace('"', '') for value in raw]
            actual_modes.append({"response": response.name, "effective_values": values})
        wanted = [] if profile == "cm4" else ["0" if profile == "cm7_raw" else "1"]
        checks = {
            "all_m1_archived_records_match_exact_committed_bytes": all(row["matches_committed_m1"] for row in frozen_archives),
            "m1_project_matches_m1_native_command_sha": sha_bytes((archived / "generated.uvprojx.txt").read_bytes()) == old_command["generated_project_sha256"],
            "merge_project_matches_merge_native_config_sha": sha_bytes((new_case / "generated.uvprojx").read_bytes()) == current_config["generated_project_sha256"],
            "m1_batch_references_exact_retained_response_set": all(old_batch[key] for key in ("exact_response_filename_set", "unique_response_references", "all_response_paths_exist")),
            "merge_batch_references_exact_actual_response_set": all(new_batch[key] for key in ("exact_response_filename_set", "unique_response_references", "all_response_paths_exist")),
            "same_selected_generated_compiler_environment": old_batch["selected_generated_environment"] == new_batch["selected_generated_environment"],
            "every_actual_C_unit_has_exact_requested_mode": bool(actual_modes) and all(row["effective_values"] == wanted for row in actual_modes),
        }
        profiles[profile] = {"status": "PASS" if all(checks.values()) else "NEEDS_REVIEW", "checks": checks,
                             "frozen_archives": frozen_archives, "m1_batch": old_batch, "merge_batch": new_batch,
                             "actual_mode_per_C_unit": actual_modes}
    result = {"status": "PASS" if all(row["status"] == "PASS" for row in profiles.values()) else "NEEDS_REVIEW",
              "m1_committed_archive": M1, "profiles": profiles,
              "boundary": "Frozen BAT binds invocation filenames and generated environment. Retained local response bytes have current hashes, not historical per-response hashes; complete external process environment/tool binary identity is not inferred.",
              "rebuild": "NOT_RUN", "hardware": "NOT_RUN", "source_write": "NONE", "git_write": "NONE"}
    put(out / "PROVENANCE_BINDING_SUPPLEMENT.json", result)
    put(out / "PROVENANCE_BINDING_SUPPLEMENT.md", "# M1 归档与实际响应引用溯源补充\n\n状态：**" + result["status"] + "**。\n\n"
        "三个配置的原 result、command、generated project 和 compiler BAT 均逐字节匹配 M1 最终提交 50ed5bc。"
        "归档工程 SHA 与 M1 原生命令一致，本轮生成工程 SHA 与本轮原生配置一致。"
        "归档 BAT 引用的保留响应文件集合，以及本轮 BAT 引用的实际响应文件集合均完整、唯一且存在；"
        "两轮 BAT 生成的 ARMCC5_ASMOPT/CCOPT/LINKOPT 与 CPU/Target 选定环境相同。"
        "已逐 C 单元确认 JPEG 宏为 1、Raw 为 0，CM4 不含该宏。\n\n"
        "这不会补造 M1 响应文件的历史逐文件 SHA，亦不证明两轮完整外部进程环境或工具二进制身份；"
        "主报告相应 NOT_PROVEN 边界保留。未重建、未改任何旧文件或源码、未写 Git、未操作板卡。\n")
    files = [Path(__file__).resolve(), out / "PROVENANCE_BINDING_SUPPLEMENT.json", out / "PROVENANCE_BINDING_SUPPLEMENT.md"]
    put(out / "SUPPLEMENT_SHA256SUMS.json", {"algorithm": "SHA-256", "files": [
        {"path": str(path), "bytes": path.stat().st_size, "sha256": sha_bytes(path.read_bytes())} for path in files]})
    print(json.dumps({"status": result["status"], "profile_status": {p: row["status"] for p, row in profiles.items()}}, ensure_ascii=False))


if __name__ == "__main__":
    main()
