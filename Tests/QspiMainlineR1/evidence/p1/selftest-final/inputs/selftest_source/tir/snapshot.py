"""从冻结 Git 对象物化输入；工作区文件不参与隐含覆盖。"""
from __future__ import annotations

from dataclasses import dataclass
import importlib.metadata
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
from types import MappingProxyType
from typing import Any, Iterable, Mapping

from .hashes import (IntegrityError, bytes_sha256, ensure_unique_paths, file_binding,
                     is_reparse_point, raw_sha256, resolve_inside, structural_digest,
                     validate_logical_path, validate_relative_path, write_json)


@dataclass(frozen=True)
class InputSnapshot:
    root: Path
    revision: str
    input_set_id: str
    files: tuple[Mapping[str, Any], ...]
    manifest_path: Path | None = None
    git_read_context: Mapping[str, Any] | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "files", tuple(MappingProxyType(dict(row)) for row in self.files))

    def to_dict(self) -> dict[str, Any]:
        return {"schema_version": 1, "root": str(self.root), "revision": self.revision,
                "input_set_id": self.input_set_id, "files": [dict(f) for f in self.files],
                "manifest_path": str(self.manifest_path) if self.manifest_path else None,
                "git_read_context": dict(self.git_read_context) if self.git_read_context else None}


def _git(repo: Path, *arguments: str, data: bytes | None = None) -> bytes:
    # 仅信任调用者明确选择的已解析仓库；不修改宿主配置或放开通配目录。
    result = subprocess.run(["git", "-c", "safe.directory=" + str(repo), *arguments],
                            cwd=repo, input=data, capture_output=True)
    if result.returncode:
        raise IntegrityError(f"git {' '.join(arguments)} failed: {result.stderr.decode('utf-8', errors='replace')}")
    return result.stdout


def _objects(repo: Path, object_ids: list[str]) -> dict[str, bytes]:
    """一轮读取已冻结 blob；不调用执行型测试入口。"""
    response = _git(repo, "cat-file", "--batch", data=("\n".join(object_ids) + "\n").encode("ascii"))
    cursor, output = 0, {}
    for identity in object_ids:
        newline = response.index(b"\n", cursor)
        header = response[cursor:newline].decode("ascii").split()
        if len(header) != 3 or header[0] != identity or header[1] != "blob":
            raise IntegrityError(f"invalid Git blob response: {header}")
        size = int(header[2]); start = newline + 1
        data = response[start:start + size]
        if len(data) != size or response[start + size:start + size + 1] != b"\n":
            raise IntegrityError("truncated Git blob response")
        output[identity] = data
        cursor = start + size + 1
    if cursor != len(response):
        raise IntegrityError("extra Git blob response")
    return output


def _revision(repo: Path, revision: str) -> str:
    if not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise IntegrityError("input revision must be a full lowercase Git SHA")
    resolved = _git(repo, "rev-parse", "--verify", revision + "^{commit}").decode().strip()
    if resolved != revision:
        raise IntegrityError("input revision changed")
    return resolved


def materialize(repo: str | Path, revision: str, destination: str | Path,
                paths: Iterable[str] | None = None,
                overlays: Iterable[Mapping[str, Any]] = (), *,
                readonly: bool = True) -> InputSnapshot:
    """overlay 必须声明来源版本、前后摘要及原因；本函数不进行文本替换。"""
    repo = Path(repo).resolve(strict=True)
    revision = _revision(repo, revision)
    selected = ensure_unique_paths(paths or [])
    tree = _git(repo, "ls-tree", "-rz", revision)
    entries = []
    for raw in tree.split(b"\0"):
        if not raw:
            continue
        header, raw_path = raw.split(b"\t", 1)
        path = raw_path.decode("utf-8", errors="strict")
        validate_relative_path(path)
        if selected and not any(path == prefix or path.startswith(prefix + "/") for prefix in selected):
            continue
        mode, kind, identity = header.decode("ascii").split()
        if kind != "blob" or mode not in ("100644", "100755"):
            raise IntegrityError(f"linked/submodule input is unsupported: {path} ({mode})")
        entries.append((path, mode, identity))
    if not entries or any(not any(p == prefix or p.startswith(prefix + "/") for p, _, _ in entries) for prefix in selected):
        raise IntegrityError("empty or missing input selection")
    ensure_unique_paths(path for path, _, _ in entries)
    blobs = _objects(repo, sorted({identity for _, _, identity in entries}))
    root = Path(destination).absolute()
    root.mkdir(parents=True, exist_ok=False)
    if is_reparse_point(root):
        raise IntegrityError("snapshot destination cannot be a link")
    bindings = {}
    for path, mode, identity in entries:
        target = resolve_inside(root, path)
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as stream:
            stream.write(blobs[identity])
        bindings[path] = {"path": path, "bytes": len(blobs[identity]),
                          "sha256": bytes_sha256(blobs[identity]), "revision": revision,
                          "git_blob": identity, "git_mode": mode}
    overlay_records = []
    for overlay in overlays:
        required = {"target_path", "source_revision", "source_path", "before_sha256", "after_sha256", "reason"}
        if set(overlay) != required or not overlay["reason"]:
            raise IntegrityError("overlay needs exact source/before/after/reason binding")
        target_path = validate_relative_path(overlay["target_path"])
        source_path = validate_relative_path(overlay["source_path"])
        source_revision = _revision(repo, overlay["source_revision"])
        target = resolve_inside(root, target_path)
        before = raw_sha256(target) if target.is_file() else None
        if before != overlay["before_sha256"]:
            raise IntegrityError(f"overlay before hash mismatch: {target_path}")
        data = _git(repo, "show", source_revision + ":" + source_path)
        if bytes_sha256(data) != overlay["after_sha256"]:
            raise IntegrityError(f"overlay after hash mismatch: {target_path}")
        # 新文件同样检查平台别名；不允许通过改大小写覆盖已有身份。
        ensure_unique_paths([*bindings, target_path] if target_path not in bindings else bindings)
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("wb" if target.exists() else "xb") as stream:
            stream.write(data)
        bindings[target_path] = {"path": target_path, "bytes": len(data), "sha256": bytes_sha256(data),
                                 "revision": source_revision, "source_path": source_path,
                                 "git_blob": _git(repo, "rev-parse", source_revision + ":" + source_path).decode().strip(),
                                 "overlay_reason": overlay["reason"]}
        overlay_records.append(dict(overlay))
    records = tuple(bindings[p] for p in sorted(bindings, key=lambda p: p.encode("utf-8")))
    identity = structural_digest("tir.input-snapshot", {"revision": revision, "selection": selected,
        "files": list(records), "overlays": overlay_records})
    manifest_path = root.parent / (root.name + ".snapshot.json")
    snapshot = InputSnapshot(root, revision, identity, records, manifest_path,
        {"prefix_argv": ["git", "-c", "safe.directory=" + str(repo)], "cwd_raw": str(repo),
         "policy": "Explicit selected resolved repository only; no global Git configuration changes"})
    write_json(manifest_path, snapshot.to_dict())
    verify_snapshot(snapshot)
    if readonly:
        for record in records:
            mode = 0o555 if record.get("git_mode") == "100755" else 0o444
            resolve_inside(root, record["path"]).chmod(mode)
    return snapshot


def capture_files(root: str | Path, logical_prefix: str = "product") -> dict[str, Any]:
    root = Path(root).resolve(strict=True)
    validate_logical_path(logical_prefix)
    files = []
    for directory, dirs, names in os.walk(root, followlinks=False):
        for name in dirs:
            current = Path(directory) / name
            if is_reparse_point(current):
                raise IntegrityError(f"linked input directory: {current}")
        for name in names:
            path = Path(directory) / name
            relative = path.relative_to(root).as_posix()
            path = resolve_inside(root, relative)
            logical = f"{logical_prefix}/{relative}"
            validate_logical_path(logical)
            files.append(file_binding(path, logical))
    ensure_unique_paths(f["path"] for f in files)
    files.sort(key=lambda f: f["path"].encode("utf-8"))
    return {"schema_version": 1, "files": files,
            "logical_input_digest": structural_digest("tir.input-files", files)}


def verify_snapshot(snapshot: InputSnapshot | Mapping[str, Any]) -> dict[str, Any]:
    if isinstance(snapshot, InputSnapshot):
        root, records = snapshot.root, snapshot.files
    else:
        root, records = Path(snapshot["root"]), snapshot["files"]
    ensure_unique_paths(record["path"] for record in records)
    expected = {record["path"]: record for record in records}
    actual = set()
    for directory, dirs, names in os.walk(root, followlinks=False):
        for name in dirs:
            current = Path(directory) / name
            if is_reparse_point(current):
                raise IntegrityError("snapshot has linked directory")
        for name in names:
            path = Path(directory) / name
            relative = path.relative_to(root).as_posix()
            resolve_inside(root, relative)
            actual.add(relative)
    if actual != set(expected):
        raise IntegrityError(f"snapshot file set changed: missing={set(expected)-actual}, extra={actual-set(expected)}")
    for relative, record in expected.items():
        path = resolve_inside(root, relative)
        if path.stat().st_size != record["bytes"] or raw_sha256(path) != record["sha256"]:
            raise IntegrityError(f"snapshot content changed: {relative}")
    return {"status": "PASS", "files_verified": len(expected)}


def identify_tool(path: str | Path, *, version_output: bytes | None = None,
                  version_process_ref: str | None = None) -> dict[str, Any]:
    """仅捕获工具文件身份；版本探测须由统一进程管理器显式执行。"""
    path = Path(path).resolve(strict=True)
    if not path.is_file():
        raise IntegrityError("tool must be a file")
    if (version_output is None) != (version_process_ref is None):
        raise IntegrityError("version bytes and actual process reference must be paired")
    return {"schema_version": 1, "path_raw": str(path), "bytes": path.stat().st_size,
            "sha256": raw_sha256(path), "version_output_sha256": bytes_sha256(version_output) if version_output is not None else None,
            "version_process_ref": version_process_ref,
            "version_status": "RECORDED" if version_output is not None else "NOT_RUN"}


def capture_toolchain(tools: Mapping[str, str | Path], *,
                      versions: Mapping[str, tuple[bytes, str]] | None = None,
                      python_packages: Iterable[str] = ("unicorn", "pyelftools")) -> dict[str, Any]:
    versions = versions or {}
    records = {}
    for name, path in sorted(tools.items()):
        output, process = versions.get(name, (None, None))
        records[name] = identify_tool(path, version_output=output, version_process_ref=process)
    packages = {}
    for package in python_packages:
        try:
            packages[package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            packages[package] = None
    result = {"schema_version": 1, "tools": records, "python": {"executable_raw": sys.executable,
        "executable_sha256": raw_sha256(sys.executable), "version": platform.python_version()},
        "host": {"system": platform.system(), "machine": platform.machine()}, "packages": packages}
    # 物理安装路径只留取证；语义身份由版本/实际工具内容定义。
    logical = {name: {k: v for k, v in record.items() if k not in ("path_raw", "version_process_ref")}
               for name, record in records.items()}
    result["logical_toolchain_digest"] = structural_digest("tir.toolchain", {"tools": logical,
        "python": {k: v for k, v in result["python"].items() if k != "executable_raw"},
        "host": result["host"], "packages": packages})
    return result
