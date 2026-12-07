"""运行命名空间和显式 DAG 调度；不在失败后隐式重试。"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import os
from pathlib import Path
import time
from typing import Callable
import uuid

from .attempts import AttemptStore, TERMINAL
from .events import EventLog
from .process import ProcessManager


@dataclass(frozen=True)
class Step:
    step_id: str
    role: str
    action: Callable
    dependencies: tuple[str, ...] = ()


@dataclass(frozen=True)
class ExecutionContext:
    runner: "Runner"
    attempt: dict
    deadline_ns: int

    @property
    def remaining_ms(self) -> int:
        return max(0, (self.deadline_ns - time.monotonic_ns()) // 1_000_000)

    def spawn(self, argv, cwd, *, role, timeout_ms=None, **kwargs):
        remaining = self.remaining_ms
        if not remaining:
            raise TimeoutError("cell deadline exhausted before process launch")
        budget = remaining if timeout_ms is None else min(timeout_ms, remaining)
        return self.runner.processes.spawn(argv, cwd, attempt_id=self.attempt["attempt_id"],
                                           role=role, timeout_ms=budget, **kwargs)


class Runner:
    def __init__(self, run_root: Path | str, run_id: str, *, recovering=False):
        self.root = self.run_root = Path(run_root).resolve()
        self.run_id = run_id
        self.log = EventLog(self.root / "journal/events.jsonl")
        self.attempts = AttemptStore(self.root, run_id, self.log)
        self.processes = ProcessManager(self.root, self.log, self.attempts)
        self._closed = False
        if recovering:
            self.attempts.recover_abandoned()

    @classmethod
    def create(cls, output_root: Path | str, *, plan_digest: str, run_id: str | None = None):
        parent = Path(output_root).resolve()
        parent.mkdir(parents=True, exist_ok=True)
        identifier = run_id or (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
                                + "-" + plan_digest[:12] + "-" + uuid.uuid4().hex)
        if (not identifier or identifier in {".", ".."}
                or any(c in identifier for c in '/\\:\0') or identifier.rstrip('. ') != identifier):
            raise ValueError("run_id must be one safe output directory component")
        root = parent / identifier
        root.mkdir(exist_ok=False)
        for name in ("inputs", "journal", "processes", "attempts", "artifacts", "results", "report"):
            (root / name).mkdir()
        runner = cls(root, identifier)
        runner.log.append("run_created", dict(run_id=identifier, plan_digest=plan_digest))
        return runner

    @classmethod
    def recover(cls, run_root: Path | str):
        """仅收束日志中的未终结 Attempt；不会运行工具或复用旧 Attempt。"""
        root = Path(run_root).resolve()
        if not (root / "journal/events.jsonl").is_file():
            raise ValueError("run journal is missing")
        return cls(root, root.name, recovering=True)

    def run_steps(self, attempt_id: str, steps: list[Step], *, deadline_ms: int) -> list[dict]:
        if deadline_ms <= 0:
            raise ValueError("finite cell deadline is required")
        ids = [s.step_id for s in steps]
        if len(set(ids)) != len(ids):
            raise ValueError("duplicate step identity")
        seen = set()
        for step in steps:
            if not set(step.dependencies) <= seen:
                raise ValueError("steps must be an acyclic topological order")
            seen.add(step.step_id)
        attempt = self.attempts.get(attempt_id)
        self.attempts.require_launch(attempt_id, attempt["cell_id"], attempt["input_set_id"])
        context = ExecutionContext(self, attempt, time.monotonic_ns() + deadline_ms * 1_000_000)
        results = {}
        for step in steps:
            blocked = [d for d in step.dependencies if results[d]["status"] != "SUCCEEDED"]
            if blocked:
                result = dict(step_id=step.step_id, role=step.role, status="NOT_RUN",
                              reason="dependency did not succeed", blocked_by=blocked)
            elif context.remaining_ms == 0:
                result = dict(step_id=step.step_id, role=step.role, status="NOT_RUN",
                              reason="shared cell deadline exhausted", blocked_by=[])
            else:
                self.log.append("step_started", dict(attempt_id=attempt_id, step_id=step.step_id, role=step.role))
                try:
                    detail = step.action(context)
                    if not isinstance(detail, dict) or detail.get("status") not in {"SUCCEEDED", "ERROR", "FAIL", "TIMEOUT", "INVALID", "NOT_RUN"}:
                        raise ValueError("adapter returned an unclassified result")
                    result = {**detail, "step_id": step.step_id, "role": step.role}
                except Exception as exc:
                    result = dict(step_id=step.step_id, role=step.role, status="ERROR",
                                  reason=f"{type(exc).__name__}: {exc}")
            results[step.step_id] = result
            self.log.append("step_finished", dict(attempt_id=attempt_id, result=result))
        # The caller must validate actual unit/link/artifact closure before declaring the Attempt successful.
        return list(results.values())

    def close(self):
        if not self._closed:
            for attempt in self.attempts.all():
                if attempt["state"] not in TERMINAL:
                    self.attempts.transition(attempt["attempt_id"], "ABORTED", "runner closed without verified terminal build state")
            self.log.append("run_closed", dict(run_id=self.run_id))
            self.log.close()
            self._closed = True

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()
