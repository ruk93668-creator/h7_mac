"""在开发宿主隔离环境中运行 EXE；不冒充干净 Windows 测试。"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time

import psutil


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--usb-device")
    parser.add_argument("--usb-format", default="")
    args = parser.parse_args()
    exe = args.exe.resolve()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    scratch = output / "isolated_run"
    for name in ("work directory 中文", "temp", "appdata"):
        (scratch / name).mkdir(parents=True)
    root = os.environ.get("SystemRoot", "C:/Windows")
    env = {key: value for key, value in os.environ.items()
           if not key.upper().startswith(("PYTHON", "QT_", "PYSIDE", "SHIBOKEN"))}
    env["SystemRoot"] = root
    env["PATH"] = str(Path(root) / "System32") + os.pathsep + root
    env["TEMP"] = env["TMP"] = str(scratch / "temp")
    env["LOCALAPPDATA"] = str(scratch / "appdata")
    report = output / "PACKAGED_SELF_TEST.json"
    started = time.monotonic()
    command = [str(exe), "--self-test", str(report)]
    if args.usb_device:
        command.extend(["--usb-device", args.usb_device, "--usb-format", args.usb_format])
    process = subprocess.Popen(command,
        cwd=scratch / "work directory 中文", env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    samples, module_paths, names = [], set(), set()
    while process.poll() is None:
        try:
            children = [psutil.Process(process.pid)] + psutil.Process(process.pid).children(recursive=True)
            for child in children:
                names.add(child.name())
                samples.append(child.memory_info().rss)
                try:
                    module_paths.update(item.path for item in child.memory_maps())
                except (psutil.Error, OSError):
                    pass
        except psutil.Error:
            pass
        if time.monotonic() - started > 60:
            for child in psutil.Process(process.pid).children(recursive=True):
                child.kill()
            process.kill()
            raise RuntimeError("EXE 部署烟测超时，保留现场")
        time.sleep(0.1)
    stdout, stderr = process.communicate()
    (output / "STDERR.log").write_bytes(stderr)
    (output / "STDOUT.log").write_bytes(stdout)
    normalized = lambda path: path.lower().replace("\\", "/")
    development = [path for path in sorted(module_paths)
                   if "site-packages" in normalized(path) or "/python311/" in normalized(path)]
    summary = {"exit_code": process.returncode, "elapsed_seconds": round(time.monotonic() - started, 3),
        "exe_sha256": hashlib.sha256(exe.read_bytes()).hexdigest(), "observed_process_names": sorted(names),
        "python_process_spawned": any("python" in name.lower() for name in names),
        "max_sampled_process_rss": max(samples, default=0), "loaded_from_development_tree": development,
        "loaded_paths": sorted(module_paths), "temp_extraction_leftovers": [str(path) for path in (scratch / "temp").iterdir()],
        "scope": "ISOLATED_ENVIRONMENT_ON_DEVELOPMENT_HOST", "clean_windows": "NOT_RUN"}
    success = (process.returncode == 0 and not summary["python_process_spawned"] and not development and
               json.loads(report.read_text(encoding="utf-8"))["status"] == "PASS")
    summary["status"] = "PASS" if success else "FAIL"
    (output / "EXECUTION_AUDIT.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({key: value for key, value in summary.items() if key != "loaded_paths"}, ensure_ascii=False))
    return 0 if success else 1


if __name__ == "__main__":
    raise SystemExit(main())
