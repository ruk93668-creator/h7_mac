"""原字节摘要、TIR-CJSON-1 与根内路径约束。"""
from __future__ import annotations

import hashlib
import json
import os
import stat
from pathlib import Path, PurePosixPath
from typing import Any, Iterable


class IntegrityError(ValueError):
    """输入、身份或证据无法证明完整。"""


LOGICAL_ROOTS = frozenset({"product", "tests", "adapters", "tools", "artifacts"})
_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
             *(f"LPT{i}" for i in range(1, 10))}


def bytes_sha256(data: bytes) -> str:
    if not isinstance(data, bytes):
        raise TypeError("raw hash requires bytes")
    return hashlib.sha256(data).hexdigest()


def raw_sha256(path: str | Path) -> str:
    """按原字节分块读取，不处理编码、换行或容器元数据。"""
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _validate_value(value: Any, location: str = "$") -> None:
    if value is None or type(value) is bool:
        return
    if type(value) is int:
        if not -(2 ** 63) <= value < 2 ** 63:
            raise IntegrityError(f"{location}: integer outside signed 64-bit range")
        return
    if type(value) is str:
        if any(0xD800 <= ord(char) <= 0xDFFF for char in value):
            raise IntegrityError(f"{location}: isolated surrogate is forbidden")
        return
    if type(value) is list:
        for index, item in enumerate(value):
            _validate_value(item, f"{location}[{index}]")
        return
    if type(value) is dict:
        for key, item in value.items():
            if type(key) is not str:
                raise IntegrityError(f"{location}: object keys must be strings")
            _validate_value(key, location)
            _validate_value(item, f"{location}.{key}")
        return
    raise IntegrityError(f"{location}: unsupported JSON value {type(value).__name__}")


def canonical_bytes(value: Any) -> bytes:
    """TIR-CJSON-1：键按 scalar 排序，数组保序，无 BOM/空白/末尾 LF。"""
    _validate_value(value)
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def structural_digest(domain: str, value: Any, schema_version: int = 1,
                      *, version: int | None = None) -> str:
    if version is not None:
        if schema_version != 1 and schema_version != version:
            raise IntegrityError("conflicting schema versions")
        schema_version = version
    if not isinstance(domain, str) or not domain or type(schema_version) is not int or schema_version < 1:
        raise IntegrityError("domain and positive schema version are required")
    return bytes_sha256(canonical_bytes({"domain": domain, "schema_version": schema_version,
                                        "value": value}))


def strict_loads(data: bytes | str) -> Any:
    """拒绝重复键、浮点、BOM、非法 UTF-8 和超范围整数。"""
    if isinstance(data, bytes):
        try:
            data = data.decode("utf-8", errors="strict")
        except UnicodeDecodeError as error:
            raise IntegrityError("invalid UTF-8") from error
    if not isinstance(data, str) or data.startswith("\ufeff"):
        raise IntegrityError("JSON must be UTF-8 without BOM")

    def pairs(items: list[tuple[str, Any]]) -> dict[str, Any]:
        result = {}
        for key, value in items:
            if key in result:
                raise IntegrityError(f"duplicate JSON key: {key}")
            result[key] = value
        return result

    def reject_number(value: str) -> Any:
        raise IntegrityError(f"non-integer JSON number forbidden: {value}")

    def integer(value: str) -> int:
        if value == "-0":
            raise IntegrityError("negative zero is forbidden")
        return int(value)

    try:
        result = json.loads(data, object_pairs_hook=pairs, parse_int=integer,
                            parse_float=reject_number, parse_constant=reject_number)
    except (json.JSONDecodeError, UnicodeError) as error:
        raise IntegrityError(f"invalid JSON: {error}") from error
    _validate_value(result)
    return result


def validate_relative_path(value: str) -> str:
    if type(value) is not str or not value:
        raise IntegrityError("path must be a nonempty string")
    _validate_value(value)
    if "\\" in value or value.startswith("/") or ":" in value or "\0" in value:
        raise IntegrityError(f"not a relative POSIX path: {value!r}")
    parts = value.split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise IntegrityError(f"unsafe path segment: {value!r}")
    for part in parts:
        if part.endswith((" ", ".")) or any(ord(c) < 32 or c in '<>"|?*' for c in part):
            raise IntegrityError(f"Windows path alias/invalid character: {value!r}")
        if part.split(".", 1)[0].upper() in _RESERVED:
            raise IntegrityError(f"Windows reserved name: {value!r}")
    return PurePosixPath(value).as_posix()


def validate_logical_path(value: str, allowed_roots: Iterable[str] = LOGICAL_ROOTS) -> str:
    value = validate_relative_path(value)
    if value.split("/", 1)[0] not in set(allowed_roots):
        raise IntegrityError(f"undeclared logical root: {value}")
    return value


def resolve_inside(root: str | Path, relative: str) -> Path:
    """拒绝重解析点绕过根；不创建任何目录。"""
    relative = validate_relative_path(relative)
    root = Path(root).resolve(strict=True)
    candidate = root.joinpath(*relative.split("/"))
    current = root
    for part in relative.split("/"):
        current = current / part
        if is_reparse_point(current):
            raise IntegrityError(f"link/reparse path forbidden: {current}")
    resolved = candidate.resolve(strict=False)
    if not resolved.is_relative_to(root):
        raise IntegrityError(f"path escapes input root: {relative}")
    return candidate


def is_reparse_point(path: str | Path) -> bool:
    """Python 3.11 也明确拒绝 Windows junction，不依赖较新 Path API。"""
    path = Path(path)
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & 0x400)


def ensure_unique_paths(paths: Iterable[str]) -> list[str]:
    result, aliases = [], set()
    for path in paths:
        normalized = validate_relative_path(path)
        alias = normalized.casefold()
        if alias in aliases:
            raise IntegrityError(f"duplicate/platform-alias path: {path}")
        aliases.add(alias)
        result.append(normalized)
    return sorted(result, key=lambda p: p.encode("utf-8"))


def json_bytes(value: Any) -> bytes:
    """人类可读记录保持原字段顺序，与结构摘要编码明确分离。"""
    _validate_value(value)
    return (json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8")


def write_json(path: str | Path, value: Any, *, overwrite: bool = False) -> None:
    target = Path(path)
    with target.open("wb" if overwrite else "xb") as stream:
        stream.write(json_bytes(value))
        stream.flush()
        os.fsync(stream.fileno())


def file_binding(path: str | Path, logical_path: str) -> dict[str, Any]:
    path = Path(path)
    validate_relative_path(logical_path)
    return {"path": logical_path, "bytes": path.stat().st_size, "sha256": raw_sha256(path)}
