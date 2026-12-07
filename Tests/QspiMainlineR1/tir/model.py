"""版本化数据模型；状态与覆盖、错误码相互独立。"""
from __future__ import annotations

from dataclasses import dataclass, field, fields, is_dataclass
from enum import Enum
from types import MappingProxyType
import types
from typing import Any, Mapping, get_args, get_origin, get_type_hints, Union
from collections.abc import Mapping as AbstractMapping

from .hashes import IntegrityError, canonical_bytes, validate_relative_path


class Status(str, Enum):
    PASS = "PASS"
    FAIL = "FAIL"
    ERROR = "ERROR"
    NOT_RUN = "NOT_RUN"
    TIMEOUT = "TIMEOUT"
    NOT_APPLICABLE = "NOT_APPLICABLE"
    INVALID = "INVALID"


class AttemptState(str, Enum):
    ALLOCATED = "ALLOCATED"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    BLOCKED = "BLOCKED"
    ABORTED = "ABORTED"
    INVALID = "INVALID"


class UnitKind(str, Enum):
    COMPILE = "COMPILE"
    ASSEMBLE = "ASSEMBLE"
    EXTERNAL_OBJECT = "EXTERNAL_OBJECT"
    EXTERNAL_LIBRARY = "EXTERNAL_LIBRARY"


def _freeze(value: Any) -> Any:
    if isinstance(value, Mapping):
        return MappingProxyType({k: _freeze(v) for k, v in value.items()})
    if isinstance(value, (tuple, list)):
        return tuple(_freeze(v) for v in value)
    return value


def _matches(value: Any, annotation: Any) -> bool:
    if annotation is Any:
        return True
    origin, args = get_origin(annotation), get_args(annotation)
    if origin in (Union, types.UnionType):
        return any(_matches(value, choice) for choice in args)
    if origin is tuple:
        return isinstance(value, (tuple, list)) and all(_matches(item, args[0]) for item in value)
    if origin in (AbstractMapping, dict):
        return isinstance(value, AbstractMapping) and all(_matches(k, args[0]) and _matches(v, args[1]) for k, v in value.items())
    if annotation in (str, int, bool, type(None)):
        return type(value) is annotation
    return isinstance(value, annotation)


def to_dict(value: Any) -> Any:
    if isinstance(value, Enum):
        return value.value
    if is_dataclass(value):
        return {f.name: to_dict(getattr(value, f.name)) for f in fields(value)}
    if isinstance(value, Mapping):
        return {k: to_dict(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [to_dict(v) for v in value]
    return value


@dataclass(frozen=True)
class Record:
    """冻结容器避免模型内部输入被调用者原列表静默修改。"""
    def __post_init__(self) -> None:
        hints = get_type_hints(type(self))
        for f in fields(self):
            if not _matches(getattr(self, f.name), hints[f.name]):
                raise IntegrityError(f"{type(self).__name__}.{f.name}: incorrect value type")
            object.__setattr__(self, f.name, _freeze(getattr(self, f.name)))
        canonical_bytes(to_dict(self))
        self.validate()

    def validate(self) -> None:
        if hasattr(self, "schema_version") and getattr(self, "schema_version") != 1:
            raise IntegrityError("unsupported schema version")

    def to_dict(self) -> dict[str, Any]:
        return to_dict(self)


@dataclass(frozen=True)
class CaseSpec(Record):
    suite_id: str
    case_id: str
    display_name: str
    test_revision: str
    test_path: str
    source_line: int
    assertion_sources: tuple[Mapping[str, Any], ...] = ()
    profile: str = "product"
    required_capabilities: tuple[str, ...] = ()
    expected_terminal_marker: str = "RETURNED"
    schema_version: int = 1

    def validate(self) -> None:
        super().validate()
        validate_relative_path(self.test_path)
        if not self.case_id or not self.suite_id or self.source_line < 1:
            raise IntegrityError("case identity/source line required")


@dataclass(frozen=True)
class Cell(Record):
    cell_id: str
    variant: str
    product_revision: str
    test_revision: str
    overlay_set_id: str
    optimization_requested: str
    compiler_policy_id: str
    case_ids: tuple[str, ...]
    deadline_ms: int
    schema_version: int = 1

    def validate(self) -> None:
        super().validate()
        if not self.cell_id or self.optimization_requested not in ("O0", "O2", "NOT_APPLICABLE"):
            raise IntegrityError("invalid cell/optimization")
        if type(self.deadline_ms) is not int or self.deadline_ms <= 0:
            raise IntegrityError("positive total deadline required")
        if len(self.case_ids) != len(set(self.case_ids)):
            raise IntegrityError("duplicate case ID in cell")


@dataclass(frozen=True)
class Plan(Record):
    plan_id: str
    cells: tuple[Mapping[str, Any], ...]
    profiles: tuple[str, ...] = ()
    dependencies: Mapping[str, Any] = field(default_factory=dict)
    capabilities: Mapping[str, Any] = field(default_factory=dict)
    schema_version: int = 1


@dataclass(frozen=True)
class ToolchainSnapshot(Record):
    tools: Mapping[str, Any]
    python: Mapping[str, Any]
    host: Mapping[str, Any]
    packages: Mapping[str, Any]
    logical_toolchain_digest: str
    schema_version: int = 1


@dataclass(frozen=True)
class ExpectedUnit(Record):
    unit_id: str
    cell_id: str
    input_set_id: str
    target: str
    mode: str
    kind: UnitKind | str
    source: Mapping[str, Any]
    effective_config_digest: str
    project_origin: Mapping[str, Any] | None
    build_spec_ref: str
    expected_outputs: tuple[Mapping[str, Any], ...]
    required_auxiliary_steps: tuple[str, ...] = ()
    expected_link_memberships: tuple[Mapping[str, Any], ...] = ()
    provenance_ref: str | None = None
    schema_version: int = 1

    def validate(self) -> None:
        super().validate()
        UnitKind(self.kind)
        if not self.unit_id or not self.cell_id or not self.input_set_id:
            raise IntegrityError("unit identity is required")
        validate_relative_path(self.source["logical_path"])
        roles = []
        for output in self.expected_outputs:
            validate_relative_path(output["logical_path"])
            roles.append(output["role"])
        if len(roles) != len(set(roles)):
            raise IntegrityError("duplicate expected output role")
        if str(getattr(self.kind, "value", self.kind)).startswith("EXTERNAL") and not self.provenance_ref:
            raise IntegrityError("external unit requires explicit provenance")


@dataclass(frozen=True)
class ExpectedLink(Record):
    expected_link_id: str
    cell_id: str
    input_set_id: str
    entry: str
    scatter_digest: str
    ordered_unit_inputs: tuple[Mapping[str, Any], ...]
    expected_output_roles: tuple[str, ...]
    schema_version: int = 1


@dataclass(frozen=True)
class UnitRealization(Record):
    expected_unit_id: str
    attempt_id: str
    state: str
    producer_record_id: str | None
    output_refs: tuple[str, ...] = ()
    blocked_by: tuple[str, ...] = ()
    reason: str = ""
    schema_version: int = 1

    def validate(self) -> None:
        super().validate()
        if self.state not in ("SUCCEEDED", "FAILED", "NOT_RUN", "INVALID"):
            raise IntegrityError("invalid unit realization state")
        if self.state == "NOT_RUN" and self.producer_record_id is not None:
            raise IntegrityError("NOT_RUN cannot invent a tool record")
        if self.state == "SUCCEEDED" and not self.producer_record_id:
            raise IntegrityError("successful realization needs a producer")


@dataclass(frozen=True)
class BuildAttempt(Record):
    attempt_id: str
    run_id: str
    cell_id: str
    ordinal: int
    input_set_id: str
    build_spec_ref: str
    build_spec_digest: str
    expected_unit_ids: tuple[str, ...]
    expected_link_ids: tuple[str, ...]
    previous_attempt_id: str | None
    allocation_event_id: str
    build_record_id: str | None = None
    process_record_ids: tuple[str, ...] = ()
    compile_record_ids: tuple[str, ...] = ()
    assembly_record_ids: tuple[str, ...] = ()
    link_record_ids: tuple[str, ...] = ()
    unit_realizations: tuple[Mapping[str, Any], ...] = ()
    state: AttemptState | str = AttemptState.ALLOCATED
    started_at: str | None = None
    finished_at: str | None = None
    terminal_event_id: str | None = None
    reason: str = ""
    schema_version: int = 1

    def validate(self) -> None:
        super().validate()
        AttemptState(self.state)
        if type(self.ordinal) is not int or self.ordinal < 1:
            raise IntegrityError("attempt ordinal must be positive")


@dataclass(frozen=True)
class InputManifest(Record):
    input_set_id: str
    product_files: tuple[Mapping[str, Any], ...] = ()
    test_files: tuple[Mapping[str, Any], ...] = ()
    adapter_files: tuple[Mapping[str, Any], ...] = ()
    generated_sources: tuple[Mapping[str, Any], ...] = ()
    project_inputs: tuple[Mapping[str, Any], ...] = ()
    actual_dependency_files: tuple[Mapping[str, Any], ...] = ()
    toolchain: Mapping[str, Any] = field(default_factory=dict)
    environment_allowlist: tuple[str, ...] = ()
    schema_version: int = 1


@dataclass(frozen=True)
class CaseResult(Record):
    cell_id: str
    case_id: str
    lifecycle: str
    status: Status | str
    cause_stage: str | None
    assertion_count: int | None
    assertion_count_kind: str
    first_failure: Mapping[str, Any] | None = None
    exit_observation: Mapping[str, Any] | None = None
    terminal_marker_seen: bool = False
    raw_artifact_refs: tuple[str | Mapping[str, Any], ...] = ()
    process_ids: tuple[str, ...] = ()
    compile_record_ids: tuple[str, ...] = ()
    assembly_record_ids: tuple[str, ...] = ()
    link_record_ids: tuple[str, ...] = ()
    build_record_id: str | None = None
    schema_version: int = 1

    def validate(self) -> None:
        super().validate()
        Status(self.status)
        if self.assertion_count_kind not in ("EXECUTED_COUNTER", "STATIC_SITES", "NOT_RECORDED"):
            raise IntegrityError("invalid assertion count kind")
        if self.assertion_count_kind == "NOT_RECORDED" and self.assertion_count is not None:
            raise IntegrityError("missing assertion counter must remain null")
        if self.assertion_count is not None and (type(self.assertion_count) is not int or self.assertion_count < 0):
            raise IntegrityError("assertion count must be nonnegative")
        if self.status == Status.PASS and not self.terminal_marker_seen:
            raise IntegrityError("PASS requires a terminal marker")
        for ref in self.raw_artifact_refs:
            if isinstance(ref, str):
                validate_relative_path(ref)
                continue
            import re
            allowed = {"artifact_ref", "sha256", "kind", "role", "bytes", "logical_path", "physical_path"}
            if not {"artifact_ref", "sha256"} <= ref.keys() or set(ref) - allowed:
                raise IntegrityError("bound artifact reference needs declared path/hash fields")
            if type(ref["artifact_ref"]) is not str or type(ref["sha256"]) is not str:
                raise IntegrityError("artifact path/hash must be strings")
            validate_relative_path(ref["artifact_ref"])
            if re.fullmatch(r"[0-9a-f]{64}", ref["sha256"]) is None:
                raise IntegrityError("artifact reference requires a non-null lowercase SHA256")
            if "bytes" in ref and (type(ref["bytes"]) is not int or ref["bytes"] < 0):
                raise IntegrityError("artifact length must be a nonnegative integer")
            for key in ("kind", "role", "logical_path", "physical_path"):
                if key in ref and (type(ref[key]) is not str or not ref[key]):
                    raise IntegrityError(f"artifact reference {key} must be a nonempty string")
            if "logical_path" in ref:
                validate_relative_path(ref["logical_path"])


def validate_record(kind: str, value: Mapping[str, Any]) -> None:
    """校验已交付 schema 的受限 JSON Schema 子集；不依赖宿主额外包。"""
    from pathlib import Path
    import re
    from .hashes import strict_loads

    name = kind.removesuffix(".schema.json")
    if not re.fullmatch(r"[a-z_]+", name):
        raise IntegrityError("invalid schema name")
    path = Path(__file__).resolve().parents[1] / "schemas" / (name + ".schema.json")
    schema = strict_loads(path.read_bytes())
    value = to_dict(value)
    canonical_bytes(value)

    def check(data: Any, rule: Mapping[str, Any], at: str) -> None:
        if "$ref" in rule:
            ref = rule["$ref"]
            if not ref.startswith("#/"):
                raise IntegrityError("only local schema refs are allowed")
            current = schema
            for part in ref[2:].split("/"):
                current = current[part.replace("~1", "/").replace("~0", "~")]
            check(data, current, at)
        if "anyOf" in rule:
            errors = []
            for option in rule["anyOf"]:
                try:
                    check(data, option, at)
                    break
                except IntegrityError as error:
                    errors.append(str(error))
            else:
                raise IntegrityError(f"{at}: no schema alternative matched: {errors}")
        kind_ = rule.get("type")
        types = {"object": dict, "array": list, "string": str, "integer": int,
                 "boolean": bool, "null": type(None)}
        if kind_ and type(data) is not types[kind_]:
            raise IntegrityError(f"{at}: expected {kind_}")
        if "const" in rule and (data != rule["const"] or type(data) is not type(rule["const"])):
            raise IntegrityError(f"{at}: constant mismatch")
        if "enum" in rule and data not in rule["enum"]:
            raise IntegrityError(f"{at}: unknown enumeration")
        if isinstance(data, dict):
            missing = set(rule.get("required", [])) - data.keys()
            if missing:
                raise IntegrityError(f"{at}: missing fields {sorted(missing)}")
            properties = rule.get("properties", {})
            for key, item in data.items():
                if key in properties:
                    check(item, properties[key], f"{at}.{key}")
                elif rule.get("additionalProperties") is False:
                    raise IntegrityError(f"{at}: unknown field {key}")
                elif isinstance(rule.get("additionalProperties"), dict):
                    check(item, rule["additionalProperties"], f"{at}.{key}")
        if isinstance(data, list):
            if len(data) < rule.get("minItems", 0):
                raise IntegrityError(f"{at}: too few items")
            if rule.get("uniqueItems") and len({canonical_bytes(item) for item in data}) != len(data):
                raise IntegrityError(f"{at}: duplicate items")
            for index, item in enumerate(data):
                check(item, rule.get("items", {}), f"{at}[{index}]")
        if type(data) is int:
            if data < rule.get("minimum", -(2 ** 63)) or data > rule.get("maximum", 2 ** 63 - 1):
                raise IntegrityError(f"{at}: integer out of range")
        if isinstance(data, str):
            if len(data) < rule.get("minLength", 0):
                raise IntegrityError(f"{at}: empty string")
            if "pattern" in rule and not re.search(rule["pattern"], data):
                raise IntegrityError(f"{at}: string pattern mismatch")

    check(value, schema, "$")
    models = {"plan": Plan, "cell": Cell, "case_spec": CaseSpec,
              "expected_unit": ExpectedUnit, "expected_link": ExpectedLink,
              "unit_realization": UnitRealization, "build_attempt": BuildAttempt,
              "input_manifest": InputManifest, "toolchain_snapshot": ToolchainSnapshot,
              "result": CaseResult}
    if name in models:
        try:
            models[name](**value)
        except (ValueError, TypeError, KeyError) as error:
            raise IntegrityError(f"invalid {name} semantics: {error}") from error
