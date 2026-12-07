"""先持久化分配，再运行工具；历史 Attempt 只允许终结，不允许继续执行。"""
from __future__ import annotations

import copy
import hashlib
from pathlib import Path
import threading

from .events import EventLog, utc_now
from .hashes import structural_digest


TERMINAL = {"SUCCEEDED", "FAILED", "BLOCKED", "ABORTED", "INVALID"}


class AttemptError(ValueError):
    pass


class AttemptStore:
    def __init__(self, run_root: Path | str, run_id: str, event_log: EventLog):
        self.root = Path(run_root).resolve()
        self.run_id = run_id
        self.log = event_log
        self._mutex = threading.RLock()
        self._attempts: dict[str, dict] = {}
        self._owned: set[str] = set()
        self._records: dict[str, dict] = {}
        self._closure_verified: set[str] = set()
        for event in event_log.events:
            if event["kind"] == "attempt_allocated":
                record = copy.deepcopy(event["payload"])
                if record["run_id"] != run_id or record["attempt_id"] in self._attempts:
                    raise AttemptError("attempt ownership or duplicate allocation")
                record["allocation_event_id"] = event["event_id"]
                self._attempts[record["attempt_id"]] = record
            elif event["kind"] == "attempt_transition":
                payload = event["payload"]
                record = self._attempts[payload["attempt_id"]]
                if record["state"] in TERMINAL:
                    raise AttemptError("transition after terminal state")
                record.update(payload["updates"])
                if record["state"] in TERMINAL:
                    record["terminal_event_id"] = event["event_id"]
            elif event["kind"] == "attempt_process":
                payload = event["payload"]
                record = self._attempts[payload["attempt_id"]]
                if payload["process_id"] in record["process_record_ids"]:
                    raise AttemptError("duplicate process identity in journal")
                record["process_record_ids"].append(payload["process_id"])
            elif event["kind"] == "attempt_tool_record":
                payload = event["payload"]
                record = self._attempts[payload["attempt_id"]]
                tool = payload["record"]
                if tool["record_id"] in self._records:
                    raise AttemptError("duplicate tool record in journal")
                self._records[tool["record_id"]] = tool
                record[{"COMPILE":"compile_record_ids", "ASSEMBLE":"assembly_record_ids", "LINK":"link_record_ids"}[tool["kind"]]].append(tool["record_id"])
            elif event["kind"] == "attempt_unit_realizations":
                self._attempts[event["payload"]["attempt_id"]]["unit_realizations"] = event["payload"]["rows"]

    def allocate(self, cell_id: str, input_set_id: str, build_spec_digest: str,
                 expected_unit_ids=(), expected_link_ids=(), *, build_spec_ref=None, expected_units=None,
                 expected_links=None, expected_link_specs=None) -> dict:
        with self._mutex:
            if not cell_id or not input_set_id or not build_spec_digest:
                raise AttemptError("cell, input and build spec are required")
            units, links = list(expected_unit_ids), list(expected_link_ids)
            if len(set(units)) != len(units) or len(set(links)) != len(links):
                raise AttemptError("duplicate ExpectedUnit/ExpectedLink identity")
            definitions = copy.deepcopy(expected_units) if expected_units is not None else [dict(unit_id=u, kind="INTERNAL") for u in units]
            if {d["unit_id"] for d in definitions} != set(units) or len(definitions) != len(units):
                raise AttemptError("ExpectedUnit definitions do not match frozen IDs")
            link_definitions = copy.deepcopy(expected_links) if expected_links is not None else {}
            if link_definitions and set(link_definitions) != set(links):
                raise AttemptError("ExpectedLink definitions do not match frozen IDs")
            for values in link_definitions.values():
                if not isinstance(values, list) or any((v if isinstance(v, str) else v.get("expected_unit_id")) not in units for v in values):
                    raise AttemptError("ExpectedLink references unknown unit")
            full_link_specs = copy.deepcopy(expected_link_specs) if expected_link_specs is not None else []
            if expected_link_specs is not None:
                from .planner import validate_build_plan
                validate_build_plan(definitions, full_link_specs, link_required=bool(links),
                                    no_link_reason="explicit object-only diagnostic plan" if not links else None)
                if {r["expected_link_id"] for r in full_link_specs} != set(links):
                    raise AttemptError("typed ExpectedLink IDs mismatch")
                for r in full_link_specs:
                    if r["cell_id"] != cell_id or r["input_set_id"] != input_set_id or r["ordered_unit_inputs"] != link_definitions[r["expected_link_id"]]:
                        raise AttemptError("typed ExpectedLink context/order mismatch")
            prior = [a for a in self._attempts.values() if a["cell_id"] == cell_id]
            if any(a["state"] not in TERMINAL for a in prior):
                raise AttemptError("previous attempt is not terminal; explicitly recover/abort it")
            if any(a["input_set_id"] != input_set_id or a["build_spec_digest"] != build_spec_digest
                   for a in prior):
                raise AttemptError("changed input/spec requires a new Cell identity")
            ordinal = max((a["ordinal"] for a in prior), default=0) + 1
            if ordinal > 9223372036854775807:
                raise AttemptError("attempt ordinal exhausted")
            identity = dict(run_id=self.run_id, cell_id=cell_id, ordinal=ordinal)
            identifier = structural_digest("tir.build-attempt", identity)
            if identifier in self._attempts:
                raise AttemptError("attempt identity collision")
            record = dict(schema_version=1, attempt_id=identifier, **identity,
                          input_set_id=input_set_id, build_spec_ref=build_spec_ref,
                          build_spec_digest=build_spec_digest, expected_unit_ids=units,
                          expected_units=definitions,
                          expected_link_ids=links, previous_attempt_id=prior[-1]["attempt_id"] if prior else None,
                          expected_links=link_definitions,
                          expected_link_specs=full_link_specs,
                          allocation_event_id=None, build_record_id=None, process_record_ids=[],
                          compile_record_ids=[], assembly_record_ids=[], link_record_ids=[],
                          unit_realizations=[], state="ALLOCATED", started_at=None,
                          finished_at=None, terminal_event_id=None, reason="")
            event = self.log.append("attempt_allocated", copy.deepcopy(record))
            record["allocation_event_id"] = event["event_id"]
            (self.root / "attempts" / identifier).mkdir(parents=True, exist_ok=False)
            self._attempts[identifier] = record
            self._owned.add(identifier)
            return copy.deepcopy(record)

    def get(self, attempt_id: str) -> dict:
        with self._mutex:
            if attempt_id not in self._attempts:
                raise AttemptError("unknown attempt")
            return copy.deepcopy(self._attempts[attempt_id])

    def require_launch(self, attempt_id: str, cell_id: str, input_set_id: str):
        with self._mutex:
            record = self.get(attempt_id)
            if attempt_id not in self._owned:
                raise AttemptError("historical attempt cannot resume tool execution")
            if (record["cell_id"] != cell_id or record["input_set_id"] != input_set_id
                    or record["state"] not in {"ALLOCATED", "RUNNING"}):
                raise AttemptError("attempt state or identity mismatch")
            return record

    def begin_launch(self, attempt_id: str, cell_id: str, input_set_id: str):
        """并行分支共享同一次 RUNNING 转换，避免先检查后修改的竞争。"""
        with self._mutex:
            record = self.require_launch(attempt_id, cell_id, input_set_id)
            if record["state"] == "ALLOCATED":
                self.transition(attempt_id, "RUNNING")
            return self.get(attempt_id)

    def transition(self, attempt_id: str, state: str, reason: str = "", *,
                   closure_verified: bool = False) -> dict:
        with self._mutex:
            record = self.get(attempt_id)
            if record["state"] in TERMINAL or state not in TERMINAL | {"RUNNING"}:
                raise AttemptError("invalid attempt transition")
            if state == "SUCCEEDED" and attempt_id not in self._closure_verified:
                raise AttemptError("success requires finish() verified unit/link closure, not a caller boolean")
            if state == "RUNNING" and (attempt_id not in self._owned or record["state"] != "ALLOCATED"):
                raise AttemptError("only newly allocated attempt can start")
            updates = {"state": state, "reason": reason}
            updates["started_at" if state == "RUNNING" else "finished_at"] = utc_now()
            event = self.log.append("attempt_transition", dict(attempt_id=attempt_id, updates=updates))
            record.update(updates)
            if state in TERMINAL:
                record["terminal_event_id"] = event["event_id"]
            self._attempts[attempt_id] = record
            return copy.deepcopy(record)

    def attach_process(self, attempt_id: str, process_id: str):
        with self._mutex:
            record = self._attempts[attempt_id]
            if process_id in record["process_record_ids"]:
                raise AttemptError("duplicate process identity")
            self.log.append("attempt_process", dict(attempt_id=attempt_id, process_id=process_id))
            record["process_record_ids"].append(process_id)

    def attach_record(self, attempt_id: str, kind: str, record: dict):
        """将发布的工具记录关联实际进程，不能只靠调用者宣称工具成功。"""
        with self._mutex:
            attempt = self.get(attempt_id)
            self.require_launch(attempt_id, attempt["cell_id"], attempt["input_set_id"])
            if kind not in {"COMPILE", "ASSEMBLE", "LINK"} or record.get("kind") != kind:
                raise AttemptError("unexpected tool record kind")
            for key in ("attempt_id", "cell_id", "input_set_id"):
                if record.get(key) != attempt[key]:
                    raise AttemptError("tool record ownership mismatch")
            identity = record.get("record_id")
            if not identity or identity in self._records:
                raise AttemptError("missing or duplicate tool record ID")
            key, expected = ("expected_link_id", attempt["expected_link_ids"]) if kind == "LINK" else ("expected_unit_id", attempt["expected_unit_ids"])
            if record.get(key) not in expected:
                raise AttemptError("tool record absent from frozen plan")
            if any(r.get(key) == record[key] and r["attempt_id"] == attempt_id and r["kind"] == kind for r in self._records.values()):
                raise AttemptError("repeated tool execution needs a new Attempt")
            process_id = record.get("process_id")
            observed = next((e["payload"] for e in self.log.events if e["kind"] == "process_finished" and e["payload"]["process_id"] == process_id), None)
            if observed is None or process_id not in attempt["process_record_ids"]:
                raise AttemptError("tool process has no persisted terminal evidence")
            if (observed["attempt_id"] != attempt_id or observed["role"] != kind
                    or record.get("exit_code") != observed["exit_code"]
                    or record.get("argv_raw", record.get("argv")) != observed["argv"]):
                raise AttemptError("tool record does not match actual invocation")
            if record.get("status") == "SUCCEEDED" and (observed["status"] != "SUCCEEDED" or observed["validation_status"] != "VALID"):
                raise AttemptError("failed process cannot publish successful tool result")
            field = {"COMPILE":"compile_record_ids", "ASSEMBLE":"assembly_record_ids", "LINK":"link_record_ids"}[kind]
            self.log.append("attempt_tool_record", dict(attempt_id=attempt_id, record=copy.deepcopy(record)))
            self._records[identity] = copy.deepcopy(record)
            self._attempts[attempt_id][field].append(identity)

    def set_unit_realizations(self, attempt_id: str, rows: list[dict]):
        with self._mutex:
            attempt = self.get(attempt_id)
            self.require_launch(attempt_id, attempt["cell_id"], attempt["input_set_id"])
            ids = [r["expected_unit_id"] for r in rows]
            if len(set(ids)) != len(ids) or set(ids) != set(attempt["expected_unit_ids"]):
                raise AttemptError("unit realization coverage mismatch")
            for row in rows:
                if row.get("attempt_id", attempt_id) != attempt_id or row.get("state") not in {"SUCCEEDED", "FAILED", "NOT_RUN", "INVALID"}:
                    raise AttemptError("unit realization ownership or state mismatch")
                producer = row.get("producer_record_id")
                if producer:
                    record = self._records.get(producer)
                    if record is None or record.get("attempt_id") != attempt_id or record.get("expected_unit_id") != row["expected_unit_id"]:
                        raise AttemptError("realization producer mismatch")
            self.log.append("attempt_unit_realizations", dict(attempt_id=attempt_id, rows=copy.deepcopy(rows)))
            self._attempts[attempt_id]["unit_realizations"] = copy.deepcopy(rows)

    def _verify_output(self, artifact: dict):
        ref = artifact.get("artifact_ref", artifact.get("path"))
        if not isinstance(ref, str):
            raise AttemptError("output artifact has no path")
        path = (self.root / ref).resolve()
        if not path.is_relative_to(self.root) or not path.is_file():
            raise AttemptError("output artifact is missing or outside run")
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != artifact.get("sha256") or len(data) != artifact.get("bytes", len(data)):
            raise AttemptError("output artifact bytes changed")
        physical = artifact.get("physical_path")
        logical = artifact.get("logical_path")
        original_path = physical or (logical if logical and Path(logical).is_absolute() else None)
        if original_path:
            original = Path(original_path)
            if not original.is_file() or hashlib.sha256(original.read_bytes()).hexdigest() != artifact["sha256"]:
                raise AttemptError("actual output file changed")

    def finish(self, attempt_id: str) -> dict:
        """依据已发布的实际记录验证闭合；失败保留原记录，不以汇总个数替代。"""
        with self._mutex:
            attempt = self.get(attempt_id)
            self.require_launch(attempt_id, attempt["cell_id"], attempt["input_set_id"])
            records = [r for r in self._records.values() if r["attempt_id"] == attempt_id]
            failed_records = [r for r in records if r.get("status") != "SUCCEEDED"]
            rows = []
            try:
                for definition in attempt["expected_units"]:
                    unit = definition["unit_id"]
                    producers = [r for r in records if r["kind"] in {"COMPILE", "ASSEMBLE"} and r.get("expected_unit_id") == unit]
                    external = definition["kind"] in {"EXTERNAL_OBJECT", "EXTERNAL_LIBRARY"}
                    if external:
                        inputs = [i for r in records if r["kind"] == "LINK" for i in r.get("ordered_inputs", []) if i.get("expected_unit_id") == unit]
                        if not inputs and failed_records:
                            rows.append(dict(expected_unit_id=unit, attempt_id=attempt_id, state="NOT_RUN", producer_record_id=None, blocked_by=[r["record_id"] for r in failed_records]))
                            continue
                        if producers or not inputs or any(i.get("producer_kind") != "EXTERNAL" or not i.get("external_provenance") for i in inputs):
                            raise AttemptError("external ExpectedUnit provenance does not close")
                        rows.append(dict(expected_unit_id=unit, attempt_id=attempt_id, state="SUCCEEDED", producer_record_id=None))
                        continue
                    if len(producers) != 1:
                        if not producers and failed_records:
                            rows.append(dict(expected_unit_id=unit, attempt_id=attempt_id, state="NOT_RUN", producer_record_id=None, blocked_by=[r["record_id"] for r in failed_records]))
                            continue
                        raise AttemptError("missing or duplicate internal ExpectedUnit producer")
                    r = producers[0]
                    if definition["kind"] not in {"INTERNAL", r["kind"]}:
                        raise AttemptError("ExpectedUnit producer kind mismatch")
                    if definition.get("source"):
                        actual_source=r.get("translation_unit",r.get("original_source",r.get("source")))
                        if not actual_source or any(actual_source.get(key)!=definition["source"].get(key) for key in ("logical_path","sha256")):
                            raise AttemptError("ExpectedUnit source does not match actual tool input")
                    if r.get("validation_status") != "VALID":
                        raise AttemptError("unit tool evidence is invalid")
                    if r.get("status") != "SUCCEEDED":
                        rows.append(dict(expected_unit_id=unit, attempt_id=attempt_id, state="FAILED", producer_record_id=r["record_id"]))
                        continue
                    if not r.get("output_artifacts"):
                        raise AttemptError("successful unit has no output")
                    for a in r["output_artifacts"]:
                        self._verify_output(a)
                    rows.append(dict(expected_unit_id=unit, attempt_id=attempt_id, state="SUCCEEDED", producer_record_id=r["record_id"]))
                links = [r for r in records if r["kind"] == "LINK"]
                self.set_unit_realizations(attempt_id, rows)
                if failed_records:
                    if any(r.get("validation_status") != "VALID" for r in failed_records):
                        raise AttemptError("failed tool evidence is invalid")
                    for link_id in set(attempt["expected_link_ids"]) - {r["expected_link_id"] for r in links}:
                        self.log.append("attempt_link_not_run", dict(attempt_id=attempt_id, expected_link_id=link_id, blocked_by=[r["record_id"] for r in failed_records]))
                    return self.transition(attempt_id, "FAILED", "actual tool failure; dependent units/links remain NOT_RUN")
                if len(links) != len(attempt["expected_link_ids"]) or {r["expected_link_id"] for r in links} != set(attempt["expected_link_ids"]):
                    raise AttemptError("ExpectedLink result coverage mismatch")
                for link in links:
                    if link.get("status") != "SUCCEEDED" or link.get("validation_status") != "VALID":
                        self.transition(attempt_id, "FAILED", "link failed; original result retained")
                        return self.get(attempt_id)
                    for a in link.get("output_artifacts", []):
                        self._verify_output(a)
                    if not link.get("output_artifacts"):
                        raise AttemptError("successful link has no output")
                    typed_link=next((s for s in attempt.get("expected_link_specs",[]) if s["expected_link_id"]==link["expected_link_id"]),None)
                    if typed_link:
                        if (link.get("entry",{}).get("requested")!=typed_link["entry"]
                                or link.get("scatter",{}).get("sha256")!=typed_link["scatter_digest"]
                                or {a.get("role") for a in link["output_artifacts"]}!=set(typed_link["expected_output_roles"])):
                            raise AttemptError("ExpectedLink entry/scatter/output roles do not close")
                    planned = attempt["expected_links"].get(link["expected_link_id"])
                    if planned is None:
                        raise AttemptError("ExpectedLink ordered input definitions are missing")
                    expected_sequence = [v if isinstance(v, str) else v["expected_unit_id"] for v in planned]
                    if [i.get("expected_unit_id") for i in link.get("ordered_inputs", [])] != expected_sequence:
                        raise AttemptError("ExpectedLink ordered inputs do not close")
                    occurrences = {}
                    for item in link.get("ordered_inputs", []):
                        uid = item.get("expected_unit_id")
                        occurrences[uid] = occurrences.get(uid, 0) + 1
                        position = sum(occurrences.values()) - 1
                        expected_item = planned[position]
                        expected_role = expected_item.get("output_role") if isinstance(expected_item, dict) else ("external" if next(d for d in attempt["expected_units"] if d["unit_id"] == uid)["kind"].startswith("EXTERNAL") else "object")
                        if item.get("output_role") != expected_role or item.get("occurrence") != occurrences[uid]:
                            raise AttemptError("ExpectedLink role or occurrence mismatch")
                        self._verify_output(item)
                        if item.get("producer_kind") == "EXTERNAL":
                            definition = next(d for d in attempt["expected_units"] if d["unit_id"] == uid)
                            if not definition["kind"].startswith("EXTERNAL") or not item.get("external_provenance"):
                                raise AttemptError("unplanned external input")
                            continue
                        producer = self._records.get(item.get("producer_record_id"))
                        if (producer is None or producer["attempt_id"] != attempt_id
                                or producer.get("expected_unit_id") != item.get("expected_unit_id")
                                or not any(a.get("sha256") == item.get("sha256") and a.get("role") == item.get("output_role") for a in producer["output_artifacts"])):
                            raise AttemptError("Link input does not match current Attempt producer")
                self._closure_verified.add(attempt_id)
                return self.transition(attempt_id, "SUCCEEDED", "actual unit/link/artifact closure verified", closure_verified=True)
            except AttemptError as exc:
                self.transition(attempt_id, "INVALID", str(exc))
                return self.get(attempt_id)

    def recover_abandoned(self) -> list[dict]:
        """只终结旧协调器遗留记录，绝不恢复原构建或自动重试。"""
        with self._mutex:
            return [self.transition(a["attempt_id"], "ABORTED", "coordinator ended before terminal evidence")
                    for a in list(self._attempts.values())
                    if a["attempt_id"] not in self._owned and a["state"] not in TERMINAL]

    def all(self) -> list[dict]:
        return [self.get(identifier) for identifier in self._attempts]
