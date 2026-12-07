"""配置纯C软件验证：真实MSVC O0/O2执行及ARMCC5编译，不访问设备。"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import uuid


def digest(path: Path) -> dict:
    data = path.read_bytes()
    return {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def write_json(path: Path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        stream.write("\n")


def execute(argv, cwd: Path, folder: Path, environment=None, timeout=120):
    folder.mkdir(parents=True, exist_ok=False)
    write_json(folder / "command.json", {"argv": [str(x) for x in argv], "cwd": str(cwd), "timeout_seconds": timeout})
    with (folder / "stdout.log").open("xb") as stdout, (folder / "stderr.log").open("xb") as stderr:
        try:
            result = subprocess.run([str(x) for x in argv], cwd=cwd, env=environment,
                                    stdout=stdout, stderr=stderr, timeout=timeout, check=False)
            code = result.returncode
            status = "EXITED"
        except subprocess.TimeoutExpired:
            code = None
            status = "TIMEOUT"
    row = {"exit_code": code, "termination": status,
           "stdout": digest(folder / "stdout.log"), "stderr": digest(folder / "stderr.log")}
    write_json(folder / "result.json", row)
    return row


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[3])
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--vcvars", type=Path, default=Path("C:/Program Files/Microsoft Visual Studio/2022/Community/VC/Auxiliary/Build/vcvars64.bat"))
    parser.add_argument("--armcc", type=Path, default=Path("D:/32/ARM/ARMCC/Bin/armcc.exe"))
    args = parser.parse_args(argv)
    repo = args.repo.resolve(strict=True)
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run = args.output.resolve() / (stamp + "-" + uuid.uuid4().hex[:12])
    run.mkdir(parents=True, exist_ok=False)
    inputs = run / "inputs"
    selected = ["CM7/Service/Configuration/config_model.c", "CM7/Service/Configuration/config_model.h",
                "CM7/Service/Configuration/config_manager.c", "CM7/Service/Configuration/config_manager.h",
                "Tests/ProductIntegration/Configuration/config_test.c",
                "Tests/ProductIntegration/Configuration/run_tests.py"]
    rows = []
    bindings = []
    for name in selected:
        source = repo / name
        target = inputs / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(source.read_bytes())
        bindings.append({"path": name, **digest(source)})
    # 原公共头仅转码注释；保留原字节并核对所有非注释C记号不变。
    original_header = (repo / "Common/Inc/sys_result.h").read_bytes()
    try:
        header_text = original_header.decode("utf-8")
        encoding = "utf-8"
    except UnicodeDecodeError:
        header_text = original_header.decode("gb18030")
        encoding = "gb18030"
    without_comments = re.sub(r"/\*.*?\*/|//[^\r\n]*", "", header_text, flags=re.S)
    without_comments.encode("ascii")
    include = inputs / "host_include"
    include.mkdir()
    (include / "sys_result.original.raw").write_bytes(original_header)
    (include / "sys_result.h").write_bytes(header_text.encode("utf-8"))
    write_json(run / "inputs.json", {"files": bindings, "public_header": {
        "source_path": "Common/Inc/sys_result.h", "original": digest(include / "sys_result.original.raw"),
        "adapted": digest(include / "sys_result.h"), "original_encoding": encoding,
        "adaptation": "Comment encoding only; all non-comment C tokens ASCII and identical"}, "hardware": "NOT_RUN"})
    git = subprocess.run(["git", "-c", "safe.directory=" + str(repo), "rev-parse", "HEAD"],
                         cwd=repo, capture_output=True, text=True, check=False)
    write_json(run / "origin.json", {"head": git.stdout.strip(), "git_exit_code": git.returncode,
                                      "scope": "Explicit worktree byte snapshot; no claim all input is committed"})
    sources = [inputs / name for name in selected if name.endswith(".c")]
    production = inputs / "CM7/Service/Configuration"
    # vcvars输出只在内存中解析，不把完整宿主环境写入证据。
    environment_script = run / "environment.cmd"
    environment_script.write_text('@echo off\ncall "' + str(args.vcvars) + '" >nul\nif errorlevel 1 exit /b 1\nset\n',
                                  encoding="ascii")
    env_process = subprocess.run(["cmd.exe", "/d", "/c", str(environment_script)],
                                 capture_output=True, check=False)
    write_json(run / "environment_result.json", {"exit_code": env_process.returncode,
        "stderr": env_process.stderr.decode("mbcs", errors="replace"),
        "stdout_policy": "Parsed only in memory; complete environment is never archived"})
    environment = dict(os.environ)
    if env_process.returncode == 0:
        for line in env_process.stdout.decode("mbcs", errors="replace").splitlines():
            if "=" in line and not line.startswith("="):
                key, value = line.split("=", 1)
                for old_key in list(environment):
                    if old_key.upper() == key.upper():
                        del environment[old_key]
                environment[key] = value
    cl = shutil.which("cl.exe", path=next((v for k, v in environment.items() if k.upper() == "PATH"), ""))
    write_json(run / "tools.json", {"msvc": {"path": cl, **digest(Path(cl))} if cl else None,
                                    "armcc": {"path": str(args.armcc), **digest(args.armcc)} if args.armcc.is_file() else None,
                                    "python": {"path": sys.executable, **digest(Path(sys.executable))}})
    for optimization, cl_flag in (("O0", "/Od"), ("O2", "/O2")):
        folder = run / optimization
        folder.mkdir()
        result = {"optimization": optimization, "host": "NOT_RUN", "armcc": "NOT_RUN"}
        if cl:
            executable = folder / "config_test.exe"
            command = [cl, "/nologo", "/TC", "/W4", "/WX", "/utf-8", cl_flag,
                       "/I" + str(include), "/I" + str(production),
                       "/Fo" + str(folder) + os.sep, "/Fe" + str(executable), *sources]
            compiled = execute(command, folder, folder / "host_compile", environment)
            output = (folder / "host_compile/stdout.log").read_bytes() + (folder / "host_compile/stderr.log").read_bytes()
            warnings = len(re.findall(rb"\bwarning C\d+", output))
            result["host_compile_exit"] = compiled["exit_code"]
            result["host_warnings"] = warnings
            if compiled["exit_code"] == 0 and warnings == 0 and executable.is_file():
                executed = execute([executable], folder, folder / "host_run", environment)
                raw = (folder / "host_run/stdout.log").read_text(encoding="ascii")
                cases = re.findall(r"^CASE:(\d+):([^:]+):(PASS|FAIL):(\d+)\r?$", raw, re.M)
                terminal = re.search(r"^COMPLETE:cases=(\d+),failed=(\d+),assertions=(\d+),cut_points=(\d+),manager_bytes=(\d+)\r?$", raw, re.M)
                passed = executed["exit_code"] == 0 and terminal is not None and len(cases) == 13
                passed = passed and all(item[2] == "PASS" for item in cases)
                if terminal:
                    passed = passed and int(terminal[1]) == len(cases) and int(terminal[2]) == 0
                    passed = passed and sum(int(item[3]) for item in cases) == int(terminal[3]) and int(terminal[4]) == 4295
                    result.update(cases=[{"id": int(i), "name": name, "status": status, "assertions": int(count)}
                                         for i, name, status, count in cases],
                                  assertions=int(terminal[3]), cut_points=int(terminal[4]), host_manager_bytes=int(terminal[5]))
                result["host"] = "PASS" if passed else "FAIL"
            else:
                result["host"] = "COMPILE_ERROR"
        if args.armcc.is_file():
            arm_rows = []
            for source in sources:
                object_path = folder / (source.stem + ".arm.o")
                command = [args.armcc, "--cpu", "Cortex-M7.fp.sp", "--c99", "-" + optimization,
                           "-I", include, "-I", production, "-c", source, "-o", object_path]
                built = execute(command, folder, folder / (source.stem + "_armcc"))
                output = (folder / (source.stem + "_armcc/stdout.log")).read_bytes() + (folder / (source.stem + "_armcc/stderr.log")).read_bytes()
                warnings = len(re.findall(rb"\bWarning:", output))
                arm_rows.append({"source": source.name, "exit_code": built["exit_code"], "warnings": warnings,
                                 "object": digest(object_path) if object_path.is_file() else None})
            result["armcc_units"] = arm_rows
            result["armcc"] = "PASS" if all(row["exit_code"] == 0 and row["warnings"] == 0 for row in arm_rows) else "COMPILE_ERROR"
            fromelf = args.armcc.with_name("fromelf.exe")
            test_object = folder / "config_test.arm.o"
            if fromelf.is_file() and test_object.is_file():
                inspected = execute([fromelf, "--text", "-s", test_object], folder, folder / "armcc_symbols")
                symbols = (folder / "armcc_symbols/stdout.log").read_text(encoding="ascii", errors="replace")
                size = re.search(r"(?m)^\s*\d+\s+s_manager\s+.*\s+(0x[0-9a-fA-F]+)\s*$", symbols)
                if inspected["exit_code"] == 0 and size:
                    result["armcc_manager_bytes"] = int(size[1], 16)
                else:
                    result["armcc"] = "RESOURCE_ERROR"
        rows.append(result)
    unchanged = all(digest(repo / row["path"]) == {"bytes": row["bytes"], "sha256": row["sha256"]} for row in bindings)
    final = {"status": "PASS" if unchanged and all(row["host"] == "PASS" and row["armcc"] == "PASS" for row in rows) else "NEEDS_FIX",
             "hardware": "NOT_RUN", "source_unchanged": unchanged, "rows": rows,
             "physical_backend": "UNASSIGNED", "scope": "PURE_CONFIG_CODEC_AND_LOGICAL_AB_STORE_ONLY"}
    write_json(run / "results.json", final)
    write_json(run / "sha256.json", {p.relative_to(run).as_posix(): digest(p) for p in sorted(run.rglob("*"))
                                      if p.is_file() and p.name != "sha256.json"})
    print(json.dumps({"run": str(run), **final}, ensure_ascii=False), flush=True)
    return int(final["status"] != "PASS")


if __name__ == "__main__":
    raise SystemExit(main())
