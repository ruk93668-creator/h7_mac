"""执行真实 Python 父子进程，验证原始日志、期限和进程树清理。"""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tir.attempts import AttemptError
from tir.events import read_events
from tir.runner import Runner, Step


class ProcessTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="tir_process_")
        self.runner = Runner.create(self.temp.name, plan_digest="a"*64)
        self.attempt = self.runner.attempts.allocate("c", "i", "s")

    def tearDown(self):
        self.runner.close()
        self.temp.cleanup()

    def spawn(self, source, **kwargs):
        return self.runner.processes.spawn([sys.executable, "-c", source], self.temp.name,
                    attempt_id=self.attempt["attempt_id"], role="EXECUTE", timeout_ms=kwargs.pop("timeout_ms", 5000), **kwargs)

    def test_raw_streams_and_executable_identity(self):
        row = self.spawn("import os;os.write(1,b'\\xff\\x00out');os.write(2,b'\\xfeerr')")
        self.assertEqual(row["status"], "SUCCEEDED", row)
        self.assertEqual(Path(row["stdout_path"]).read_bytes(), b"\xff\x00out")
        self.assertEqual(Path(row["stderr_path"]).read_bytes(), b"\xfeerr")
        self.assertEqual(row["stdout_artifact"]["sha256"], hashlib.sha256(b"\xff\x00out").hexdigest())
        self.assertEqual(row["executable_sha256"], hashlib.sha256(Path(sys.executable).read_bytes()).hexdigest())
        self.assertTrue(row["tree_reaped"])
        events = read_events(self.runner.log.path)
        kinds = [e["kind"] for e in events]
        self.assertLess(kinds.index("attempt_allocated"), kinds.index("process_started"))
        self.assertEqual(kinds[-1], "process_finished")

    def test_nonzero_exit_and_launch_error_are_not_success(self):
        row = self.spawn("import sys;sys.exit(17)")
        self.assertEqual(row["exit_code"], 17)
        self.assertEqual(row["status"], "ERROR")
        missing = self.runner.processes.spawn([str(Path(self.temp.name)/"missing.exe")], self.temp.name,
                   attempt_id=self.attempt["attempt_id"], role="COMPILE", timeout_ms=1000)
        self.assertEqual(missing["termination_reason"], "LAUNCH_ERROR")
        self.assertEqual(missing["status"], "ERROR")

    def test_nested_child_inherits_context(self):
        code = "import subprocess,sys;subprocess.run([sys.executable,'-c',\"import os,json,time;time.sleep(0.1);print(json.dumps({k:os.environ.get(k) for k in ['TIR_ATTEMPT_ID','TIR_CELL_ID','TIR_INPUT_SET_ID']}))\"],check=True)"
        row = self.spawn(code)
        self.assertEqual(row["status"], "SUCCEEDED", row)
        values = json.loads(Path(row["stdout_path"]).read_bytes())
        self.assertEqual(values["TIR_ATTEMPT_ID"], self.attempt["attempt_id"])
        self.assertEqual(values["TIR_CELL_ID"], "c")
        if os.name == "nt":
            # Windows 可能另建 conhost；原始 Job 计数不得被伪造为只有两个程序。
            observed = row["job_processes"]
            python_processes = [p for p in observed if p["image_path"] and Path(p["image_path"]).name.lower() == Path(sys.executable).name.lower()]
            console_helpers = [p for p in observed if p["image_path"] and Path(p["image_path"]).name.lower() == "conhost.exe"]
            self.assertEqual(len(python_processes), 2)
            self.assertEqual(row["job_accounting"]["total_processes"], 2 + len(console_helpers))
            self.assertEqual(row["job_accounting"]["active_processes"], 0)
        self.assertEqual(row["child_command_coverage"], "ROOT_ONLY")

    def test_timeout_kills_nested_tree(self):
        source = "import subprocess,sys,time;subprocess.Popen([sys.executable,'-c','import time;time.sleep(30)']);time.sleep(30)"
        start = time.monotonic()
        row = self.spawn(source, timeout_ms=400)
        self.assertLess(time.monotonic()-start, 8)
        self.assertEqual(row["status"], "TIMEOUT", row)
        self.assertEqual(row["termination_reason"], "TIMEOUT")
        self.assertTrue(row["tree_reaped"])
        if os.name == "nt":
            self.assertEqual(row["job_accounting"]["active_processes"], 0)
            self.assertGreaterEqual(row["job_accounting"]["total_processes"], 2)

    def test_parent_cannot_leave_unowned_child(self):
        row = self.spawn("import subprocess,sys;subprocess.Popen([sys.executable,'-c','import time;time.sleep(30)'])")
        self.assertEqual(row["termination_reason"], "CHILDREN_STILL_RUNNING", row)
        self.assertEqual(row["status"], "ERROR")
        self.assertTrue(row["tree_reaped"])

    def test_foreign_attempt_and_identity_override_rejected_before_launch(self):
        with self.assertRaises(AttemptError):
            self.spawn("pass", cell_id="foreign")
        with self.assertRaises(ValueError):
            self.spawn("pass", environment={"TIR_ATTEMPT_ID": "foreign"})
        self.assertFalse(any(e["kind"] == "process_started" for e in read_events(self.runner.log.path)))

    def test_cell_uses_shared_deadline_and_blocks_later_step(self):
        rows = self.runner.run_steps(self.attempt["attempt_id"], [
            Step("wait", "EXECUTE", lambda c: c.spawn([sys.executable,"-c","import time;time.sleep(30)"], self.temp.name, role="EXECUTE")),
            Step("later", "LINK", lambda c: {"status": "SUCCEEDED"}, ("wait",)),
        ], deadline_ms=250)
        self.assertEqual(rows[0]["status"], "TIMEOUT")
        self.assertEqual(rows[1]["status"], "NOT_RUN")

    def test_explicit_cancel_reaps_tree_and_prevents_next_launch(self):
        timer = threading.Timer(0.25, self.runner.processes.cancel)
        timer.start()
        try:
            row = self.spawn("import time;time.sleep(30)")
        finally:
            timer.join()
        self.assertEqual(row["termination_reason"], "CANCELLED")
        self.assertEqual(row["status"], "ERROR")
        self.assertTrue(row["tree_reaped"])
        with self.assertRaises(RuntimeError):
            self.spawn("pass")

    def test_real_coordinator_crash_releases_lock_but_does_not_resume(self):
        parent = Path(self.temp.name)/"crash_parent"
        module_root = str(Path(__file__).resolve().parents[1])
        source = (f"import sys,os;sys.path.insert(0,{module_root!r});from tir.runner import Runner;"
                  f"r=Runner.create({str(parent)!r},plan_digest='f'*64,run_id='crashed');"
                  "a=r.attempts.allocate('cc','ii','ss');r.attempts.transition(a['attempt_id'],'RUNNING');os._exit(31)")
        row = self.spawn(source)
        self.assertEqual(row["exit_code"], 31)
        with Runner.recover(parent/"crashed") as recovered:
            old = recovered.attempts.all()[0]
            self.assertEqual(old["state"], "ABORTED")
            with self.assertRaises(AttemptError):
                recovered.attempts.require_launch(old["attempt_id"], "cc", "ii")
            new = recovered.attempts.allocate("cc", "ii", "ss")
            self.assertEqual(new["ordinal"], 2)
            self.assertNotEqual(new["attempt_id"], old["attempt_id"])

    def test_parallel_branches_share_one_persisted_attempt(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            rows = list(pool.map(lambda i:self.spawn(f"print({i})"), range(2)))
        self.assertTrue(all(r["status"]=="SUCCEEDED" for r in rows), rows)
        self.assertEqual(len({r["process_id"] for r in rows}),2)
        self.assertEqual({r["attempt_id"] for r in rows},{self.attempt["attempt_id"]})
        transitions = [e for e in read_events(self.runner.log.path) if e["kind"]=="attempt_transition" and e["payload"]["updates"]["state"]=="RUNNING"]
        self.assertEqual(len(transitions),1)


if __name__ == "__main__":
    unittest.main()
