"""冻结测试计划展开与预期对象/链接输入校验。"""
from __future__ import annotations

from collections import Counter
import re
from typing import Any, Mapping, Sequence

from .hashes import IntegrityError, structural_digest
from .model import Cell, ExpectedLink, ExpectedUnit, to_dict


def attempt_id(run_id: str, cell_id: str, ordinal: int) -> str:
    if not run_id or not cell_id or type(ordinal) is not int or ordinal < 1:
        raise IntegrityError("invalid attempt identity")
    return structural_digest("tir.build-attempt", {"run_id": run_id, "cell_id": cell_id,
                                                   "ordinal": ordinal})


def unit_id(target: str, mode: str, kind: str, source_path: str,
            effective_config_digest: str) -> str:
    return structural_digest("tir.expected-unit", {"target": target, "mode": mode,
        "kind": kind, "source_path": source_path, "effective_config_digest": effective_config_digest})


def expand(plan: Mapping[str, Any]) -> list[Cell]:
    """严格展开 cell，不执行发现、编译、快照或旧 Runner。"""
    allowed = {"schema_version", "plan_id", "cells", "profiles", "dependencies", "capabilities"}
    if set(plan) - allowed or plan.get("schema_version") != 1 or not plan.get("plan_id"):
        raise IntegrityError("invalid plan header/unknown fields")
    if not isinstance(plan.get("cells"), list) or not plan["cells"]:
        raise IntegrityError("plan needs at least one cell")
    cells = [Cell(**row) for row in plan["cells"]]
    by_id = {cell.cell_id: cell for cell in cells}
    if len(by_id) != len(cells):
        raise IntegrityError("duplicate cell ID")
    profiles = set(plan.get("profiles", []))
    if profiles:
        for cell in cells:
            parts = cell.cell_id.split("/")
            if len(parts) != 4 or parts[1] not in profiles:
                raise IntegrityError(f"unknown profile/cell format: {cell.cell_id}")
    dependencies = plan.get("dependencies", {})
    if not isinstance(dependencies, dict) or set(dependencies) - set(by_id):
        raise IntegrityError("dependency references an unknown cell")
    result, visited, active = [], set(), set()

    def visit(identity: str) -> None:
        if identity in active:
            raise IntegrityError("cell dependency cycle")
        if identity in visited:
            return
        if identity not in by_id:
            raise IntegrityError(f"unknown prerequisite: {identity}")
        active.add(identity)
        prerequisites = dependencies.get(identity, [])
        if not isinstance(prerequisites, list) or len(prerequisites) != len(set(prerequisites)):
            raise IntegrityError("duplicate/invalid prerequisite list")
        for prerequisite in sorted(prerequisites):
            visit(prerequisite)
        active.remove(identity)
        visited.add(identity)
        result.append(by_id[identity])

    for identity in sorted(by_id):
        visit(identity)
    return result


def validate_build_plan(units: Sequence[ExpectedUnit | Mapping[str, Any]],
                        links: Sequence[ExpectedLink | Mapping[str, Any]],
                        *, link_required: bool = True,
                        no_link_reason: str | None = None) -> None:
    us = [to_dict(u) for u in units]
    ls = [to_dict(link) for link in links]
    by_unit = {u["unit_id"]: u for u in us}
    by_link = {link["expected_link_id"]: link for link in ls}
    if len(by_unit) != len(us) or len(by_link) != len(ls):
        raise IntegrityError("duplicate expected unit/link")
    if link_required and not ls:
        raise IntegrityError("missing ExpectedLink")
    if not link_required and (not no_link_reason or ls):
        raise IntegrityError("object-only plan must explain no link and contain no link")
    outputs = set()
    for u in us:
        for item in u["expected_outputs"]:
            path = item["logical_path"].casefold()
            if path in outputs:
                raise IntegrityError("expected outputs collide")
            outputs.add(path)
    memberships = Counter()
    for link in ls:
        occurrences = Counter()
        for item in link["ordered_unit_inputs"]:
            identity = item["expected_unit_id"]
            if identity not in by_unit:
                raise IntegrityError("ExpectedLink references missing unit")
            u = by_unit[identity]
            if any(u[k] != link[k] for k in ("cell_id", "input_set_id")):
                raise IntegrityError("ExpectedLink crosses cell/input-set")
            roles = {o["role"] for o in u["expected_outputs"]}
            if item["output_role"] not in roles:
                raise IntegrityError("link references undeclared output role")
            key = (identity, item["output_role"])
            occurrences[key] += 1
            if item["occurrence"] != occurrences[key]:
                raise IntegrityError("link input occurrence sequence is invalid")
            memberships[(identity, link["expected_link_id"], item["output_role"])] += 1
    declared = Counter()
    for u in us:
        for item in u.get("expected_link_memberships", []):
            if item["expected_link_id"] not in by_link or type(item["occurrences"]) is not int or item["occurrences"] < 1:
                raise IntegrityError("invalid expected unit membership")
            declared[(u["unit_id"], item["expected_link_id"], item["input_role"])] += item["occurrences"]
    if memberships != declared:
        raise IntegrityError("ExpectedUnit/ExpectedLink memberships are not closed")


def bind_build_plan(units: Sequence[Mapping[str, Any]], links: Mapping[str, Sequence[str | Mapping[str, Any]]],
                    *, cell_id: str, input_set_id: str, target: str, mode: str,
                    entry: str, scatter_digest: str, build_spec_ref: str) -> tuple[list[dict], list[dict]]:
    """将已冻结的真实输入描述绑定为完整批准模型；不从实际输出倒推计划。"""
    from .hashes import validate_relative_path
    from .model import validate_record

    def digest(value: Any, label: str) -> None:
        if type(value) is not str or re.fullmatch(r"[0-9a-f]{64}", value) is None:
            raise IntegrityError(f"{label} needs an actual SHA256, not an invented/default value")

    if any(type(v) is not str or not v for v in (cell_id, input_set_id, target, mode, entry, build_spec_ref)):
        raise IntegrityError("build-plan context identity is incomplete")
    digest(scatter_digest, "scatter_digest")
    if not isinstance(links, Mapping) or not links:
        raise IntegrityError("linked build binding needs explicit ExpectedLinks; object-only plans use validate_build_plan with their real no-link reason")
    descriptors = [to_dict(u) for u in units]
    by_id = {}
    outputs = {}
    for descriptor in descriptors:
        identity, kind = descriptor.get("unit_id"), descriptor.get("kind")
        if type(identity) is not str or not identity or "/" in identity:
            raise IntegrityError("unit_id must be a stable single safe path component")
        validate_relative_path(identity)
        if identity in by_id:
            raise IntegrityError("duplicate expected unit")
        if kind not in ("COMPILE", "ASSEMBLE", "EXTERNAL_OBJECT", "EXTERNAL_LIBRARY"):
            raise IntegrityError("unknown unit kind")
        source = descriptor.get("source")
        if not isinstance(source, dict) or not source.get("logical_path"):
            raise IntegrityError(f"{identity}: actual source logical path/SHA256 required")
        validate_relative_path(source["logical_path"])
        digest(source.get("sha256"), identity + ".source.sha256")
        digest(descriptor.get("effective_config_digest"), identity + ".effective_config_digest")
        if any(descriptor.get(k, v) != v for k, v in (("cell_id", cell_id), ("input_set_id", input_set_id), ("target", target), ("mode", mode))):
            raise IntegrityError("unit descriptor belongs to a different build context")
        internal = kind in ("COMPILE", "ASSEMBLE")
        expected = ([{"role": "object", "logical_path": f"artifacts/objects/{identity}.o"}] if internal
                    else descriptor.get("expected_outputs"))
        if not expected:
            raise IntegrityError("external inputs need explicit declared output/reference roles")
        if internal and descriptor.get("expected_outputs", expected) != expected:
            raise IntegrityError("internal expected object path differs from stable unit identity")
        if not internal and not descriptor.get("provenance_ref"):
            raise IntegrityError("external input requires complete explicit provenance reference")
        by_id[identity] = descriptor
        outputs[identity] = expected
    memberships = {identity: [] for identity in by_id}
    full_links = []
    for link_id, inputs in links.items():
        if type(link_id) is not str or not link_id or not isinstance(inputs, (list, tuple)):
            raise IntegrityError("link ID and ordered unit input list are required")
        ordered, occurrences = [], Counter()
        for item in inputs:
            identity = item if isinstance(item, str) else item.get("expected_unit_id")
            if identity not in by_id:
                raise IntegrityError(f"ExpectedLink {link_id} references missing unit {identity}")
            role = ("library" if by_id[identity]["kind"] == "EXTERNAL_LIBRARY" else "object") if isinstance(item, str) else item.get("output_role")
            if role not in {o["role"] for o in outputs[identity]}:
                raise IntegrityError("link refers to undeclared output role")
            occurrences[(identity, role)] += 1
            occurrence = occurrences[(identity, role)]
            if isinstance(item, dict) and item.get("occurrence", occurrence) != occurrence:
                raise IntegrityError("declared link input occurrence is inconsistent")
            ordered.append({"expected_unit_id": identity, "output_role": role, "occurrence": occurrence})
        for (identity, role), count in occurrences.items():
            memberships[identity].append({"expected_link_id": link_id, "input_role": role, "occurrences": count})
        linked = ExpectedLink(expected_link_id=link_id, cell_id=cell_id, input_set_id=input_set_id,
            entry=entry, scatter_digest=scatter_digest, ordered_unit_inputs=ordered,
            expected_output_roles=["axf", "map"]).to_dict()
        validate_record("expected_link", linked)
        full_links.append(linked)
    full_units = []
    for identity, descriptor in by_id.items():
        if "expected_link_memberships" in descriptor and descriptor["expected_link_memberships"] != memberships[identity]:
            raise IntegrityError("predeclared unit link memberships disagree with frozen links")
        unit = ExpectedUnit(unit_id=identity, cell_id=cell_id, input_set_id=input_set_id, target=target, mode=mode,
            kind=descriptor["kind"], source=descriptor["source"], effective_config_digest=descriptor["effective_config_digest"],
            project_origin=descriptor.get("project_origin"), build_spec_ref=build_spec_ref,
            expected_outputs=outputs[identity], required_auxiliary_steps=descriptor.get("required_auxiliary_steps", []),
            expected_link_memberships=memberships[identity], provenance_ref=descriptor.get("provenance_ref")).to_dict()
        validate_record("expected_unit", unit)
        full_units.append(unit)
    validate_build_plan(full_units, full_links)
    return full_units, full_links
