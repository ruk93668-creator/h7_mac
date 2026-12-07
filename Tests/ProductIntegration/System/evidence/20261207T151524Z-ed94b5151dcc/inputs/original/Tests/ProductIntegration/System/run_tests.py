"""System适配软件验证，正式IncludePath的ARMCC角色编译及Host真实渲染测试。"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import uuid
import xml.etree.ElementTree as ET


def sha(path):
    data = Path(path).read_bytes()
    return {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        stream.write("\n")


def execute(argv, cwd, folder, env=None):
    folder.mkdir(parents=True, exist_ok=False)
    save(folder / "command.json", {"argv": [str(v) for v in argv], "cwd": str(cwd), "timeout_seconds": 60})
    with (folder / "stdout.log").open("xb") as stdout, (folder / "stderr.log").open("xb") as stderr:
        try:
            result = subprocess.run([str(v) for v in argv], cwd=cwd, env=env,
                                    stdout=stdout, stderr=stderr, timeout=60, check=False)
            row = {"exit_code": result.returncode, "termination": "EXITED"}
        except subprocess.TimeoutExpired:
            row = {"exit_code": None, "termination": "TIMEOUT"}
    save(folder / "result.json", {**row, "stdout": sha(folder / "stdout.log"), "stderr": sha(folder / "stderr.log")})
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[3])
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--armcc", type=Path, default=Path("D:/32/ARM/ARMCC/Bin/armcc.exe"))
    parser.add_argument("--vcvars", type=Path, default=Path("C:/Program Files/Microsoft Visual Studio/2022/Community/VC/Auxiliary/Build/vcvars64.bat"))
    args = parser.parse_args()
    repo = args.repo.resolve(strict=True)
    run = args.output.resolve() / (datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:12])
    run.mkdir(parents=True)
    snapshot = run / "inputs/original"
    host = run / "inputs/host"
    selected = {
        "CM7/ApplicationV3/Tasks/product_system.c", "CM7/ApplicationV3/Tasks/product_system.h",
        "CM4/Application/UI/product_system_view.c", "CM4/Application/UI/product_system_view.h",
        "CM4/Application/UI/oled_ui_status.c", "CM4/Application/UI/oled_ui_status.h",
        "Tests/ProductIntegration/System/system_test.c", "Tests/ProductIntegration/System/stubs/app_events.h",
        "Tests/ProductIntegration/System/run_tests.py", "MDK-ARM/h7_mac.uvprojx",
    }
    project = repo / "MDK-ARM/h7_mac.uvprojx"
    targets = {}
    for target in ET.parse(project).findall("./Targets/Target"):
        name = target.findtext("TargetName")
        raw = target.findtext(".//Cads/VariousControls/IncludePath") or ""
        includes = []
        for item in raw.split(";"):
            if not item:
                continue
            path = (project.parent / item.replace("\\", "/")).resolve()
            if not path.is_relative_to(repo):
                raise RuntimeError("正式IncludePath超出所选工作树")
            includes.append(path.relative_to(repo).as_posix())
            if path.is_dir():
                selected.update(p.relative_to(repo).as_posix() for p in path.rglob("*.h"))
        misc = target.findtext(".//Cads/VariousControls/MiscControls") or ""
        misc_args = shlex.split(misc)
        preincludes = []
        for i, item in enumerate(misc_args):
            if item == "--preinclude":
                path = (project.parent / misc_args[i + 1].replace("\\", "/")).resolve()
                if not path.is_relative_to(repo):
                    raise RuntimeError("正式preinclude超出所选工作树")
                relative = path.relative_to(repo).as_posix()
                preincludes.append(relative)
                selected.add(relative)
        targets[name] = {"raw_include_path": raw, "includes": includes,
                         "raw_misc_controls": misc, "preincludes": preincludes,
                         "defines": (target.findtext(".//Cads/VariousControls/Define") or "").split(","),
                         "cpu": target.findtext(".//ArmAdsMisc/AdsCpuType").strip('"')}
    bindings = []
    adapted = []
    for name in sorted(selected):
        source = repo / name
        data = source.read_bytes()
        destination = snapshot / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(data)
        bindings.append({"path": name, **sha(source)})
        destination = host / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        try:
            text = data.decode("utf-8")
            encoding = "utf-8"
        except UnicodeDecodeError:
            text = data.decode("gb18030")
            encoding = "gb18030"
        destination.write_bytes(text.encode("utf-8"))
        if encoding != "utf-8":
            tokens = re.sub(r"/\*.*?\*/|//[^\r\n]*", "", text, flags=re.S)
            adapted.append({"path": name, "source_encoding": encoding, "before": sha(source),
                            "after": sha(destination), "noncomment_ascii": tokens.isascii()})
    git_prefix = ["git", "-c", "safe.directory=" + str(repo)]
    old = subprocess.run(git_prefix + ["show", "b6adcafc:Common/IPC/Inc/ipc_product.h"],
                         cwd=repo, capture_output=True, check=False)
    if old.returncode != 0:
        raise RuntimeError("不能读取已批准的b6adcafc共享契约")
    current_contract = (repo / "Common/IPC/Inc/ipc_product.h").read_bytes()
    common_matches = old.stdout == current_contract
    compatible_contract = common_matches or old.stdout.replace(
        b"IPC_PRODUCT_RESTORE_DEFAULTS,\n    IPC_PRODUCT_SET_RECORDING",
        b"IPC_PRODUCT_RESTORE_DEFAULTS", 1) == current_contract
    contract_folder = run / "inputs/contract"
    contract_folder.mkdir()
    (contract_folder / "current_worktree_ipc_product.h").write_bytes(current_contract)
    (contract_folder / "b6adcafc_ipc_product.h").write_bytes(old.stdout)
    # 编译真实使用批准的契约原字节，独立工作树本身不修改共享头。
    for compiler_root in (snapshot, host):
        (compiler_root / "Common/IPC/Inc/ipc_product.h").write_bytes(old.stdout)
    save(run / "inputs.json", {"files": bindings, "formal_targets": targets, "host_comment_transcodes": adapted,
                              "shared_header_matches_b6adcafc": common_matches,
                              "contract_overlay": {"source_revision": "b6adcafcbaa77006f0e1b232aa3db312530bf4e5",
                                  "path": "Common/IPC/Inc/ipc_product.h",
                                  "worktree": sha(contract_folder / "current_worktree_ipc_product.h"),
                                  "actual_compiled": sha(contract_folder / "b6adcafc_ipc_product.h"),
                                  "only_approved_additive_operation": compatible_contract,
                                  "meaning": "Only IPC_PRODUCT_SET_RECORDING was appended; existing fields and compiler ABI asserts unchanged"},
                              "host_boundary": "Only AppEvents RTOS edge is a test stub; actual IPC types and renderer compile unchanged C tokens"})
    environment_script = run / "environment.cmd"
    environment_script.write_text('@echo off\ncall "' + str(args.vcvars) + '" >nul\nif errorlevel 1 exit /b 1\nset\n', encoding="ascii")
    setup = subprocess.run(["cmd.exe", "/d", "/c", str(environment_script)], capture_output=True, check=False)
    environment = dict(os.environ)
    if setup.returncode == 0:
        for line in setup.stdout.decode("mbcs", errors="replace").splitlines():
            if "=" in line and not line.startswith("="):
                key, value = line.split("=", 1)
                for previous in list(environment):
                    if previous.upper() == key.upper():
                        del environment[previous]
                environment[key] = value
    cl = shutil.which("cl.exe", path=next((v for k, v in environment.items() if k.upper() == "PATH"), ""))
    save(run / "tools.json", {"cl": {"path": cl, **sha(cl)} if cl else None,
                              "armcc": {"path": str(args.armcc), **sha(args.armcc)} if args.armcc.is_file() else None,
                              "environment_exit": setup.returncode,
                              "environment_stderr": setup.stderr.decode("mbcs", errors="replace")})
    m7 = "CM7/ApplicationV3/Tasks/product_system.c"
    m4 = ["CM4/Application/UI/product_system_view.c", "CM4/Application/UI/oled_ui_status.c"]
    harness = "Tests/ProductIntegration/System/system_test.c"
    rows = []
    for optimization, host_flag in (("O0", "/Od"), ("O2", "/O2")):
        folder = run / optimization
        folder.mkdir()
        row = {"optimization": optimization, "host": "NOT_RUN", "armcc": "NOT_RUN"}
        if cl:
            include_paths = ["Tests/ProductIntegration/System/stubs", "CM7/ApplicationV3/Tasks",
                             "CM4/Application/UI", *targets["h7_mac_CM7"]["includes"]]
            executable = folder / "system_test.exe"
            command = [cl, "/nologo", "/TC", "/W4", "/WX", "/utf-8", host_flag,
                       *["/I" + str(host / p) for p in include_paths], "/Fo" + str(folder) + os.sep,
                       "/Fe" + str(executable), *[host / p for p in [m7, *m4, harness]]]
            built = execute(command, folder, folder / "host_compile", environment)
            text = (folder / "host_compile/stdout.log").read_bytes() + (folder / "host_compile/stderr.log").read_bytes()
            warnings = len(re.findall(rb"\bwarning C\d+", text))
            row.update(host_compile_exit=built["exit_code"], host_warnings=warnings)
            if built["exit_code"] == 0 and warnings == 0:
                observed = execute([executable], folder, folder / "host_run", environment)
                text = (folder / "host_run/stdout.log").read_text(encoding="ascii")
                cases = re.findall(r"^CASE:(\d+):([^:]+):(PASS|FAIL):(\d+)\r?$", text, re.M)
                complete = re.search(r"^COMPLETE:cases=5,failed=(\d+),assertions=(\d+)\r?$", text, re.M)
                passed = observed["exit_code"] == 0 and complete is not None and len(cases) == 5
                passed = passed and all(v[2] == "PASS" for v in cases)
                if complete:
                    passed = passed and int(complete[1]) == 0 and sum(int(v[3]) for v in cases) == int(complete[2])
                    row["assertions"] = int(complete[2])
                row["cases"] = [{"id": int(i), "name": n, "status": s, "assertions": int(a)} for i, n, s, a in cases]
                row["host"] = "PASS" if passed else "FAIL"
            else:
                row["host"] = "COMPILE_ERROR"
        if args.armcc.is_file():
            units = []
            for name, files in (("h7_mac_CM7", [m7]), ("h7_mac_CM4", m4)):
                target = targets[name]
                for source in files:
                    identity = name + "-" + Path(source).stem
                    output = folder / (identity + ".o")
                    command = [args.armcc, "--cpu", target["cpu"], "--c99", "-" + optimization,
                               *["-D" + d for d in target["defines"] if d]]
                    for path in target["includes"]:
                        command.extend(["-I", snapshot / path])
                    for path in target["preincludes"]:
                        command.extend(["--preinclude", snapshot / path])
                    command.extend(["-c", snapshot / source, "-o", output])
                    built = execute(command, folder, folder / identity)
                    raw = (folder / identity / "stdout.log").read_bytes() + (folder / identity / "stderr.log").read_bytes()
                    units.append({"target": name, "source": source, "exit_code": built["exit_code"],
                                  "warnings": len(re.findall(rb"\bWarning:", raw)),
                                  "object": sha(output) if output.is_file() else None})
            row["armcc_units"] = units
            row["armcc"] = "PASS" if all(v["exit_code"] == 0 and v["warnings"] == 0 for v in units) else "COMPILE_ERROR"
        rows.append(row)
    unchanged = all(sha(repo / row["path"]) == {"bytes": row["bytes"], "sha256": row["sha256"]} for row in bindings)
    result = {"status": "PASS" if unchanged and compatible_contract and all(r["host"] == "PASS" and r["armcc"] == "PASS" for r in rows) else "NEEDS_FIX",
              "source_unchanged": unchanged, "shared_header_matches_b6adcafc": common_matches,
              "compiled_contract_matches_b6adcafc": True, "only_approved_additive_operation": compatible_contract,
              "rows": rows, "hardware": "NOT_RUN", "scope": "SYSTEM_SAMPLER_ADAPTER_AND_EXISTING_RENDERER_ONLY"}
    save(run / "results.json", result)
    save(run / "sha256.json", {p.relative_to(run).as_posix(): sha(p) for p in sorted(run.rglob("*")) if p.is_file()})
    print(json.dumps({"run": str(run), **result}, ensure_ascii=False), flush=True)
    return int(result["status"] != "PASS")


if __name__ == "__main__":
    raise SystemExit(main())
