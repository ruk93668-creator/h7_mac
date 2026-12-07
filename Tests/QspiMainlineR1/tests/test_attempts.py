"""真实文件日志、身份隔离和崩溃收束验证，不访问实板。"""
from pathlib import Path
import hashlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tir.attempts import AttemptError, AttemptStore
from tir.events import EventLog, JournalError, read_events
from tir.hashes import structural_digest
from tir.runner import Runner, Step


class AttemptTests(unittest.TestCase):
    def test_allocation_precedes_launch_and_retry_is_new_identity(self):
        with tempfile.TemporaryDirectory(prefix="tir_attempt_") as directory:
            with Runner.create(directory, plan_digest="f"*64, run_id="run") as runner:
                a = runner.attempts.allocate("c", "input", "spec", ["unit"], ["link"])
                events = read_events(runner.log.path)
                self.assertEqual(events[-1]["kind"], "attempt_allocated")
                self.assertEqual(a["attempt_id"], structural_digest("tir.build-attempt", dict(run_id="run", cell_id="c", ordinal=1)))
                with self.assertRaises(AttemptError):
                    runner.attempts.allocate("c", "input", "spec")
                runner.attempts.transition(a["attempt_id"], "FAILED", "compile failed")
                b = runner.attempts.allocate("c", "input", "spec", ["unit"], ["link"])
                self.assertNotEqual(a["attempt_id"], b["attempt_id"])
                self.assertEqual(b["ordinal"], 2)
                self.assertEqual(b["previous_attempt_id"], a["attempt_id"])
                self.assertEqual(runner.attempts.get(a["attempt_id"])["state"], "FAILED")
                with self.assertRaises(AttemptError):
                    runner.attempts.require_launch(a["attempt_id"], "c", "input")

    def test_changed_input_or_cross_cell_rejected(self):
        with tempfile.TemporaryDirectory(prefix="tir_attempt_") as directory:
            with Runner.create(directory, plan_digest="f"*64) as runner:
                a = runner.attempts.allocate("c", "i", "s")
                with self.assertRaises(AttemptError):
                    runner.attempts.require_launch(a["attempt_id"], "other", "i")
                with self.assertRaises(AttemptError):
                    runner.attempts.require_launch(a["attempt_id"], "c", "changed")
                with self.assertRaises(AttemptError):
                    runner.attempts.transition(a["attempt_id"], "SUCCEEDED")
                with self.assertRaises(AttemptError):
                    runner.attempts.transition(a["attempt_id"], "SUCCEEDED", closure_verified=True)
                runner.attempts.transition(a["attempt_id"], "FAILED")
                with self.assertRaises(AttemptError):
                    runner.attempts.allocate("c", "changed", "s")

    def test_recovery_aborts_and_never_resumes_old_attempt(self):
        with tempfile.TemporaryDirectory(prefix="tir_attempt_") as directory:
            runner = Runner.create(directory, plan_digest="f"*64, run_id="recover")
            a = runner.attempts.allocate("c", "i", "s")
            runner.attempts.transition(a["attempt_id"], "RUNNING")
            runner.log.close()  # 模拟协调器已退出；不执行旧工具。
            with Runner.recover(runner.root) as recovered:
                self.assertEqual(recovered.attempts.get(a["attempt_id"])["state"], "ABORTED")
                with self.assertRaises(AttemptError):
                    recovered.attempts.require_launch(a["attempt_id"], "c", "i")
                b = recovered.attempts.allocate("c", "i", "s")
                self.assertEqual(b["ordinal"], 2)
                self.assertNotEqual(a["attempt_id"], b["attempt_id"])

    def test_log_hash_chain_and_partial_tail_are_not_repaired(self):
        with tempfile.TemporaryDirectory(prefix="tir_attempt_") as directory:
            path = Path(directory)/"events.jsonl"
            with EventLog(path) as log:
                log.append("one", {"value": 1})
                log.append("two", {"value": 2})
            data = path.read_bytes()
            self.assertEqual(len(read_events(path)), 2)
            path.write_bytes(data[:-1])
            with self.assertRaises(JournalError):
                EventLog(path)
            self.assertEqual(path.read_bytes(), data[:-1])
            path.write_bytes(data.replace(b'"value":1', b'"value":9'))
            with self.assertRaises(JournalError):
                read_events(path)

    def test_exclusive_coordinator_and_existing_run_not_overwritten(self):
        with tempfile.TemporaryDirectory(prefix="tir_attempt_") as directory:
            with Runner.create(directory, plan_digest="f"*64, run_id="same") as runner:
                with self.assertRaises(OSError):
                    EventLog(runner.log.path)
                with self.assertRaises(FileExistsError):
                    Runner.create(directory, plan_digest="f"*64, run_id="same")

    def test_dag_failure_blocks_link_without_false_success(self):
        with tempfile.TemporaryDirectory(prefix="tir_attempt_") as directory:
            with Runner.create(directory, plan_digest="f"*64) as runner:
                a = runner.attempts.allocate("c", "i", "s", ["u"], ["l"])
                called = []
                rows = runner.run_steps(a["attempt_id"], [
                    Step("compile", "COMPILE", lambda c: {"status": "ERROR", "reason": "compiler failed"}),
                    Step("link", "LINK", lambda c: called.append(True), ("compile",)),
                ], deadline_ms=1000)
                self.assertEqual(rows[0]["status"], "ERROR")
                self.assertEqual(rows[1]["status"], "NOT_RUN")
                self.assertEqual(called, [])
                self.assertNotEqual(runner.attempts.get(a["attempt_id"])["state"], "SUCCEEDED")

    def test_real_process_records_close_then_object_tamper_is_rejected(self):
        def exercise(directory, tamper):
            with Runner.create(directory, plan_digest="f"*64) as runner:
                attempt = runner.attempts.allocate("c", "i", "s", ["u"], ["l"], expected_links={"l":["u"]})
                def tool(kind, unit, output):
                    process = runner.processes.spawn([sys.executable,"-c",f"from pathlib import Path;Path({str(output)!r}).write_bytes(b'payload')"], runner.root,
                              attempt_id=attempt["attempt_id"], role=kind, timeout_ms=5000)
                    artifact = dict(role="object" if kind=="COMPILE" else "axf", artifact_ref=output.relative_to(runner.root).as_posix(), logical_path=str(output), bytes=7, sha256=hashlib.sha256(b"payload").hexdigest())
                    record = dict(record_id=kind, kind=kind, attempt_id=attempt["attempt_id"], cell_id="c", input_set_id="i", process_id=process["process_id"], argv_raw=process["argv"], exit_code=process["exit_code"], status=process["status"], validation_status="VALID",output_artifacts=[artifact])
                    record["expected_unit_id" if kind=="COMPILE" else "expected_link_id"] = unit
                    return record
                obj=runner.root/"artifacts/u.o";image=runner.root/"artifacts/app.axf"
                compile_record=tool("COMPILE","u",obj)
                runner.attempts.attach_record(attempt["attempt_id"],"COMPILE",compile_record)
                link_record=tool("LINK","l",image)
                link_record["ordered_inputs"]=[dict(expected_unit_id="u",output_role="object",occurrence=1,producer_kind="COMPILE",producer_record_id="COMPILE",artifact_ref="artifacts/u.o",logical_path=str(obj),sha256=compile_record["output_artifacts"][0]["sha256"])]
                runner.attempts.attach_record(attempt["attempt_id"],"LINK",link_record)
                if tamper:obj.write_bytes(b"tampered")
                done=runner.attempts.finish(attempt["attempt_id"])
                self.assertEqual(done["state"],"INVALID" if tamper else "SUCCEEDED")
                if not tamper:self.assertEqual(done["unit_realizations"][0]["producer_record_id"],"COMPILE")
        with tempfile.TemporaryDirectory(prefix="tir_closure_") as directory:
            exercise(directory,False)
            exercise(directory,True)

    def test_missing_expected_unit_never_finishes_success(self):
        with tempfile.TemporaryDirectory(prefix="tir_attempt_") as directory:
            with Runner.create(directory,plan_digest="f"*64) as runner:
                a=runner.attempts.allocate("c","i","s",["missing"],[])
                result=runner.attempts.finish(a["attempt_id"])
                self.assertEqual(result["state"],"INVALID")
                self.assertIn("missing",result["reason"])


if __name__ == "__main__":
    unittest.main()
