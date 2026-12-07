"""真实子进程、原始双流与受控进程树；Windows 使用先挂 Job 再运行。"""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import hashlib
import os
from pathlib import Path
import shutil
import signal
import subprocess
import threading
import time
import uuid

from .attempts import AttemptStore
from .events import EventLog, utc_now
from .hashes import canonical_bytes


def _hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


class _WindowsJob:
    """挂起创建避免子进程在加入 Job 前逸出；禁止 breakaway。"""
    def __init__(self):
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        self.kernel = kernel
        kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        kernel.CreateJobObjectW.restype = wintypes.HANDLE
        kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        kernel.SetInformationJobObject.restype = wintypes.BOOL
        kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        kernel.AssignProcessToJobObject.restype = wintypes.BOOL
        kernel.QueryInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p]
        kernel.QueryInformationJobObject.restype = wintypes.BOOL
        kernel.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
        kernel.TerminateJobObject.restype = wintypes.BOOL
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel.CloseHandle.restype = wintypes.BOOL

        class Basic(ctypes.Structure):
            _fields_ = [("PerProcessUserTimeLimit", ctypes.c_longlong),
                        ("PerJobUserTimeLimit", ctypes.c_longlong),
                        ("LimitFlags", wintypes.DWORD),
                        ("MinimumWorkingSetSize", ctypes.c_size_t),
                        ("MaximumWorkingSetSize", ctypes.c_size_t),
                        ("ActiveProcessLimit", wintypes.DWORD),
                        ("Affinity", ctypes.c_size_t),
                        ("PriorityClass", wintypes.DWORD), ("SchedulingClass", wintypes.DWORD)]
        class Io(ctypes.Structure):
            _fields_ = [(name, ctypes.c_ulonglong) for name in
                        ("ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
                         "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]
        class Extended(ctypes.Structure):
            _fields_ = [("BasicLimitInformation", Basic), ("IoInfo", Io),
                        ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                        ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]
        self.handle = kernel.CreateJobObjectW(None, None)
        if not self.handle:
            raise ctypes.WinError(ctypes.get_last_error())
        info = Extended()
        info.BasicLimitInformation.LimitFlags = 0x2000  # KILL_ON_JOB_CLOSE
        if not kernel.SetInformationJobObject(self.handle, 9, ctypes.byref(info), ctypes.sizeof(info)):
            self.close()
            raise ctypes.WinError(ctypes.get_last_error())

    def attach_resume(self, process):
        if not self.kernel.AssignProcessToJobObject(self.handle, int(process._handle)):
            raise ctypes.WinError(ctypes.get_last_error())
        resume = ctypes.WinDLL("ntdll").NtResumeProcess
        resume.argtypes = [wintypes.HANDLE]
        resume.restype = ctypes.c_long
        status = resume(int(process._handle))
        if status:
            raise OSError(f"NtResumeProcess failed: NTSTATUS {status & 0xffffffff:08x}")

    def accounting(self):
        class Accounting(ctypes.Structure):
            _fields_ = [(name, ctypes.c_longlong) for name in
                        ("TotalUserTime", "TotalKernelTime", "ThisPeriodTotalUserTime", "ThisPeriodTotalKernelTime")] + [
                        (name, wintypes.DWORD) for name in
                        ("TotalPageFaultCount", "TotalProcesses", "ActiveProcesses", "TotalTerminatedProcesses")]
        value = Accounting()
        if not self.kernel.QueryInformationJobObject(self.handle, 1, ctypes.byref(value), ctypes.sizeof(value), None):
            raise ctypes.WinError(ctypes.get_last_error())
        return {"active_processes": value.ActiveProcesses, "total_processes": value.TotalProcesses,
                "terminated_processes": value.TotalTerminatedProcesses}

    def snapshot(self):
        """仅作观测补充；轮询可能漏掉短进程，绝不宣称完整命令覆盖。"""
        size = 65536
        buffer = ctypes.create_string_buffer(size)
        if not self.kernel.QueryInformationJobObject(self.handle, 3, buffer, size, None):
            raise ctypes.WinError(ctypes.get_last_error())
        count = wintypes.DWORD.from_buffer(buffer, 4).value
        pointer_size = ctypes.sizeof(ctypes.c_size_t)
        pids = [ctypes.c_size_t.from_buffer(buffer, 8 + i*pointer_size).value for i in range(count)]
        self.kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        self.kernel.OpenProcess.restype = wintypes.HANDLE
        self.kernel.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
        self.kernel.QueryFullProcessImageNameW.restype = wintypes.BOOL
        rows = []
        for pid in pids:
            image = None
            handle = self.kernel.OpenProcess(0x1000, False, pid)
            if handle:
                try:
                    text = ctypes.create_unicode_buffer(32768)
                    length = wintypes.DWORD(len(text))
                    if self.kernel.QueryFullProcessImageNameW(handle, 0, text, ctypes.byref(length)):
                        image = text.value
                finally:
                    self.kernel.CloseHandle(handle)
            rows.append(dict(pid=pid, image_path=image))
        return rows

    def terminate(self):
        if not self.kernel.TerminateJobObject(self.handle, 0xE0000001):
            raise ctypes.WinError(ctypes.get_last_error())

    def close(self):
        if self.handle:
            self.kernel.CloseHandle(self.handle)
            self.handle = None


class ProcessManager:
    BASE_ENVIRONMENT = {"SYSTEMROOT", "WINDIR", "PATH", "TEMP", "TMP", "COMSPEC",
                        "USERPROFILE", "HOMEDRIVE", "HOMEPATH", "PATHEXT"}
    CONTEXT_KEYS = {"TIR_RUN_ID", "TIR_CELL_ID", "TIR_INPUT_SET_ID", "TIR_ATTEMPT_ID", "TIR_PARENT_PROCESS_ID"}

    def __init__(self, run_root: Path | str, event_log: EventLog, attempt_store: AttemptStore):
        self.root = Path(run_root).resolve()
        self.log = event_log
        self.attempts = attempt_store
        self._cancel = threading.Event()

    def cancel(self):
        """线程安全取消；当前进程树收束后停止，不自动开启后续工具。"""
        self._cancel.set()

    def _artifact(self, path):
        return dict(path=path.relative_to(self.root).as_posix(), sha256=_hash(path), bytes=path.stat().st_size)

    def spawn(self, argv, cwd, *, cell_id=None, input_set_id=None, attempt_id=None,
              role="TOOL", timeout_ms=None, parent_id=None, environment=None,
              timeout_s=None, env=None):
        if not isinstance(argv, (list, tuple)) or not argv:
            raise ValueError("argv must be a nonempty array; shell commands are forbidden")
        argv = [str(value) for value in argv]
        if any("\0" in value for value in argv):
            raise ValueError("NUL in argv")
        if timeout_s is not None:
            if timeout_ms is not None:
                raise ValueError("only one timeout parameter")
            timeout_ms = int(timeout_s * 1000)
        if not isinstance(timeout_ms, int) or isinstance(timeout_ms, bool) or timeout_ms <= 0:
            raise ValueError("finite positive timeout_ms is required")
        if self._cancel.is_set():
            raise RuntimeError("process manager was cancelled")
        call_started = time.monotonic_ns()
        deadline = call_started + timeout_ms * 1_000_000
        if env is not None:
            if environment is not None:
                raise ValueError("only one environment parameter")
            environment = env
        if attempt_id is None:
            if role != "TOOL_IDENTITY":
                raise ValueError("build execution requires a persisted attempt")
            if not cell_id or not input_set_id:
                raise ValueError("identity probe still needs cell and input ownership")
        else:
            attempt = self.attempts.get(attempt_id)
            cell_id, input_set_id = cell_id or attempt["cell_id"], input_set_id or attempt["input_set_id"]
            self.attempts.begin_launch(attempt_id, cell_id, input_set_id)
        environment = dict(environment or {})
        context_names = {str(key).upper() if os.name == "nt" else str(key) for key in environment}
        if self.CONTEXT_KEYS.intersection(context_names):
            raise ValueError("caller cannot replace process identity context")
        child_env = {k: v for k, v in os.environ.items() if k.upper() in self.BASE_ENVIRONMENT}
        child_env.update({str(k): str(v) for k, v in environment.items()})
        process_id = uuid.uuid4().hex
        child_env.update(TIR_RUN_ID=self.attempts.run_id, TIR_CELL_ID=cell_id,
                         TIR_INPUT_SET_ID=input_set_id, TIR_ATTEMPT_ID=attempt_id or "",
                         TIR_PARENT_PROCESS_ID=process_id)
        if parent_id:
            prior = next((e["payload"] for e in self.log.events if e["kind"] == "process_started"
                          and e["payload"]["process_id"] == parent_id), None)
            if prior is None or prior["attempt_id"] != attempt_id:
                raise ValueError("parent process is absent or belongs to another attempt")
        executable = shutil.which(argv[0], path=child_env.get("PATH"))
        if executable is None and Path(argv[0]).is_file():
            executable = str(Path(argv[0]).resolve())
        folder = self.root / "processes" / process_id
        folder.mkdir(parents=True, exist_ok=False)
        record = dict(schema_version=1, process_id=process_id, parent_process_id=parent_id,
                      run_id=self.attempts.run_id, cell_id=cell_id, input_set_id=input_set_id,
                      attempt_id=attempt_id, role=role, argv=argv, cwd=str(Path(cwd).resolve()),
                      allowed_environment=child_env, executable_sha256=_hash(Path(executable)) if executable else None,
                      executable_path=executable, utc_started=utc_now(), monotonic_started=call_started,
                      timeout_ms=timeout_ms, deadline_monotonic_ns=deadline,
                      monotonic_elapsed=0, exit_code=None, termination_reason="LAUNCH_ERROR",
                      pid=None, tree_containment="WINDOWS_JOB" if os.name == "nt" else "POSIX_PROCESS_GROUP",
                      actual_process_started=False,
                      tree_reaped=False, child_command_coverage="ROOT_ONLY", job_accounting=None,
                      job_processes=[], job_process_observation="POLLED_INCOMPLETE",
                      status="ERROR", validation_status="VALID")
        self.log.append("process_started", record.copy())
        if attempt_id:
            self.attempts.attach_process(attempt_id, process_id)
        proc, job = None, None
        outpath, errpath = folder / "stdout.bin", folder / "stderr.bin"
        try:
            with outpath.open("xb") as stdout, errpath.open("xb") as stderr:
                if executable is None:
                    raise FileNotFoundError(argv[0])
                if os.name == "nt":
                    job = _WindowsJob()
                flags = (subprocess.CREATE_NO_WINDOW | 0x4) if os.name == "nt" else 0
                proc = subprocess.Popen(argv, cwd=record["cwd"], env=child_env, stdin=subprocess.DEVNULL,
                                        stdout=stdout, stderr=stderr, shell=False, creationflags=flags,
                                        start_new_session=os.name != "nt")
                record["pid"] = proc.pid
                record["actual_process_started"] = True
                if job:
                    job.attach_resume(proc)
                observed = {}
                while proc.poll() is None:
                    if job:
                        for item in job.snapshot():
                            if item["image_path"] is not None or item["pid"] not in observed:
                                observed[item["pid"]] = item
                    if self._cancel.is_set():
                        record["termination_reason"] = "CANCELLED"
                        break
                    if time.monotonic_ns() >= deadline:
                        record["termination_reason"] = "TIMEOUT"
                        break
                    time.sleep(min(0.01, max(0, (deadline-time.monotonic_ns())/1_000_000_000)))
                else:
                    record["termination_reason"] = "TIMEOUT" if time.monotonic_ns() > deadline else "EXITED"
                if record["termination_reason"] in {"TIMEOUT", "CANCELLED"}:
                    if job:
                        job.terminate()
                    else:
                        os.killpg(proc.pid, signal.SIGKILL)
                proc.wait(timeout=5)
                record["exit_code"] = proc.returncode
                if job:
                    record["job_processes"] = list(observed.values())
                    # 根进程句柄结束与 Job 计账归零可能不同步；仅等待原预算内的短暂收束。
                    drain_deadline = min(deadline, time.monotonic_ns() + 200_000_000)
                    while job.accounting()["active_processes"] and time.monotonic_ns() < drain_deadline:
                        time.sleep(0.005)
                    account = job.accounting()
                    if account["active_processes"]:
                        if record["termination_reason"] == "EXITED":
                            record["termination_reason"] = "CHILDREN_STILL_RUNNING"
                        job.terminate()
                    tree_deadline = time.monotonic() + 5
                    while job.accounting()["active_processes"] and time.monotonic() < tree_deadline:
                        time.sleep(0.01)
                    record["job_accounting"] = job.accounting()
                    record["tree_reaped"] = record["job_accounting"]["active_processes"] == 0
                else:
                    # Reap any descendants still holding the process group after root completion.
                    try:
                        os.killpg(proc.pid, 0)
                    except ProcessLookupError:
                        record["tree_reaped"] = True
                    else:
                        os.killpg(proc.pid, signal.SIGKILL)
                        record["tree_reaped"] = True
                        if record["termination_reason"] == "EXITED":
                            record["termination_reason"] = "CHILDREN_STILL_RUNNING"
                stdout.flush(); stderr.flush()
                os.fsync(stdout.fileno()); os.fsync(stderr.fileno())
        except BaseException as exc:
            record["exception"] = f"{type(exc).__name__}: {exc}"
            record["termination_reason"] = "CANCELLED" if isinstance(exc, KeyboardInterrupt) else "LAUNCH_ERROR"
            if proc and proc.poll() is None:
                if job:
                    job.terminate()
                else:
                    os.killpg(proc.pid, signal.SIGKILL)
                proc.wait(timeout=5)
                record["exit_code"] = proc.returncode
            if job:
                record["job_accounting"] = job.accounting()
                record["tree_reaped"] = not record["job_accounting"]["active_processes"]
        finally:
            if job:
                job.close()
        if proc is None:
            record["tree_reaped"] = True
        record["monotonic_elapsed"] = time.monotonic_ns() - record["monotonic_started"]
        for p in (outpath, errpath):
            if not p.exists():
                p.write_bytes(b"")
        record["stdout_artifact"], record["stderr_artifact"] = self._artifact(outpath), self._artifact(errpath)
        record["stdout_path"], record["stderr_path"] = str(outpath), str(errpath)
        if record["termination_reason"] == "TIMEOUT":
            record["status"] = "TIMEOUT"
        elif record["termination_reason"] == "EXITED" and record["exit_code"] == 0 and record["tree_reaped"]:
            record["status"] = "SUCCEEDED"
        if proc is not None and not record["tree_reaped"]:
            record["validation_status"] = "INVALID"
        record_path = folder / "record.json"
        with record_path.open("xb") as stream:
            stream.write(canonical_bytes(record) + b"\n"); stream.flush(); os.fsync(stream.fileno())
        self.log.append("process_finished", record.copy())
        record["record_artifact"] = self._artifact(record_path)
        return record
