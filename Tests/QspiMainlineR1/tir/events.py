"""Append-only、逐事件 fsync 的协调器日志。导入不访问文件系统。"""
from __future__ import annotations

import json
import os
from pathlib import Path
import threading
from datetime import datetime, timezone

from .hashes import canonical_bytes, structural_digest


class JournalError(RuntimeError):
    pass


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def read_events(path: Path | str) -> list[dict]:
    """严格读取；断裂的尾记录和摘要链错误不允许静默截断。"""
    path = Path(path)
    if not path.exists():
        return []
    data = path.read_bytes()
    if data and not data.endswith(b"\n"):
        raise JournalError("incomplete journal tail; preserve original bytes")
    result = []
    previous = None
    for ordinal, line in enumerate(data.splitlines(), 1):
        try:
            item = json.loads(line)
            body = {k: v for k, v in item.items() if k != "event_id"}
            if (body["sequence"] != ordinal or body["previous_event_id"] != previous
                    or structural_digest("tir.event", body) != item["event_id"]
                    or canonical_bytes(item) != line):
                raise ValueError("event sequence, encoding or digest mismatch")
        except (ValueError, KeyError, TypeError) as exc:
            raise JournalError(f"invalid journal event {ordinal}: {exc}") from exc
        result.append(item)
        previous = item["event_id"]
    return result


class EventLog:
    """单协调器持有操作系统文件锁；崩溃释放锁而不删除历史日志。"""
    def __init__(self, path: Path | str):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._mutex = threading.RLock()
        self._lock = open(self.path.with_suffix(self.path.suffix + ".lock"), "a+b")
        self._closed = False
        try:
            if self._lock.seek(0, os.SEEK_END) == 0:
                self._lock.write(b"\0")
                self._lock.flush()
            self._lock.seek(0)
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(self._lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self._lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.events = read_events(self.path)
            self._fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        except BaseException:
            self._lock.close()
            raise

    def append(self, kind: str, payload: dict) -> dict:
        with self._mutex:
            if self._closed:
                raise JournalError("journal is closed")
            body = dict(schema_version=1, sequence=len(self.events) + 1,
                        previous_event_id=self.events[-1]["event_id"] if self.events else None,
                        utc=utc_now(), kind=kind, payload=payload)
            item = {**body, "event_id": structural_digest("tir.event", body)}
            encoded = canonical_bytes(item) + b"\n"
            written = 0
            while written < len(encoded):
                size = os.write(self._fd, encoded[written:])
                if not size:
                    raise JournalError("short journal write")
                written += size
            os.fsync(self._fd)
            self.events.append(item)
            return item

    def close(self):
        with self._mutex:
            if self._closed:
                return
            os.close(self._fd)
            self._lock.seek(0)
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(self._lock.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(self._lock.fileno(), fcntl.LOCK_UN)
            self._lock.close()
            self._closed = True

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()
