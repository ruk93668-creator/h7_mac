"""离线审计实际工具记录与批准 schema，不运行编译器或改变旧记录。"""
from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from .hashes import raw_sha256, strict_loads, write_json
from .model import validate_record


SCHEMAS = {
    "COMPILER_INTERNAL": "compiler_internal_record",
    "COMPILE": "compile_record", "CompileRecord": "compile_record",
    "ASSEMBLE": "assembly_record", "AssemblyRecord": "assembly_record",
    "LINK": "link_record", "LinkRecord": "link_record",
    "KEIL_BUILD": "keil_build_record", "KeilBuildRecord": "keil_build_record",
}


def _type(value: Any, kind: str | None) -> bool:
    return kind is None or type(value) is {"object": dict, "array": list, "integer": int,
        "string": str, "boolean": bool, "null": type(None)}[kind]


def _shape_defects(value: Any, schema: dict, location: str = "$") -> list[dict]:
    """列出全部缺字段/类型位置；完整判定仍使用统一 validate_record。"""
    if "anyOf" in schema:
        matches = [s for s in schema["anyOf"] if _type(value, s.get("type"))]
        if not matches:
            return [{"path": location, "cause": "TYPE", "actual": type(value).__name__,
                     "expected": [s.get("type") for s in schema["anyOf"]]}]
        return _shape_defects(value, matches[0], location)
    kind = schema.get("type")
    if not _type(value, kind):
        return [{"path": location, "cause": "TYPE", "actual": type(value).__name__, "expected": kind}]
    result = []
    if isinstance(value, dict):
        for key in sorted(set(schema.get("required", [])) - value.keys()):
            result.append({"path": location + "." + key, "cause": "MISSING"})
        for key, rule in schema.get("properties", {}).items():
            if key in value:
                result.extend(_shape_defects(value[key], rule, location + "." + key))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            result.extend(_shape_defects(child, schema.get("items", {}), f"{location}[{index}]"))
    return result


def audit_records(root: Path | str, output: Path | str | None = None) -> dict:
    """绑定真实记录/schema 字节；PASS 仅表示覆盖到的批准构建记录符合 schema。"""
    root = Path(root).resolve(strict=True)
    directory = root / "records" if (root / "records").is_dir() else root
    schema_root = Path(__file__).resolve().parents[1] / "schemas"
    records, other = [], []
    for path in sorted(directory.rglob("*.json")):
        try:
            record = strict_loads(path.read_bytes())
            kind = record.get("record_type", record.get("kind")) if isinstance(record, dict) else None
            schema_name = SCHEMAS.get(kind)
            if schema_name is None:
                other.append({"path": str(path), "kind": kind,
                              "status": "NOT_RUN", "reason": "Outside approved build-record schema audit scope"})
                continue
            schema_file = schema_root / (schema_name + ".schema.json")
            schema = strict_loads(schema_file.read_bytes())
            errors = _shape_defects(record, schema)
            error = None
            try:
                validate_record(schema_name, record)
            except (ValueError, TypeError, KeyError) as failure:
                error = str(failure)
            records.append({"path": str(path), "sha256": raw_sha256(path),
                "schema": str(schema_file), "schema_sha256": raw_sha256(schema_file),
                "kind": kind, "record_id": record.get("record_id"),
                "status": "PASS" if error is None else "NEEDS_FIX",
                "error": error, "shape_defects": errors})
        except (ValueError, TypeError, KeyError, OSError) as failure:
            records.append({"path": str(path), "sha256": raw_sha256(path),
                            "status": "NEEDS_FIX", "error": str(failure)})
    passed = sum(r["status"] == "PASS" for r in records)
    result = {"schema_version": 1,
        "scope": "OFFLINE_APPROVED_BUILD_RECORD_SCHEMA_ONLY; not a test/build/evidence-integrity or P1 acceptance verdict",
        "root": str(root), "status": "NEEDS_FIX" if passed != len(records) else "PASS" if records else "NOT_VERIFIED",
        "records_checked": len(records), "records_passed": passed, "records": records,
        "outside_scope": other, "hardware": "NOT_RUN"}
    if output is not None:
        path = Path(output)
        path.parent.mkdir(parents=True, exist_ok=True)
        write_json(path, result)
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    result = audit_records(args.root, args.output)
    print(f"{result['status']}: {result['records_passed']}/{result['records_checked']} approved build records; {args.output}")
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
