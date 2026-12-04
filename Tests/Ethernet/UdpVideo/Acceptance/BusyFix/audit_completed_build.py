"""Read-only post-audit of an existing BUSY-fix build. Never invoke a compiler or overwrite evidence."""

from pathlib import Path
import argparse
import hashlib
import json
import re
import xml.etree.ElementTree as ET

import build_busy_fix as helper


def save(path, value):
    with path.open("x", encoding="utf-8") as output:
        json.dump(value, output, ensure_ascii=False, indent=2)
        output.write("\n")


def dependency_coverage(active, project, artifacts):
    """Require one complete ARMCC single-dependency-per-line .d for each active source."""
    project, artifacts = Path(project).resolve(), Path(artifacts).resolve()
    errors, sources, dependencies, files = [], {}, {}, []

    def key(path):
        return str(path).casefold()

    def resolve(value):
        value = value.strip()
        if value.startswith('"') and value.endswith('"') and value.count('"') == 2:
            value = value[1:-1]
        elif '"' in value:
            raise ValueError("Unbalanced dependency path quotes")
        if not value or any(ord(char) < 32 for char in value):
            raise ValueError("Empty or invalid dependency path")
        return (project.parent / value.replace("\\", "/")).resolve()

    for unit in active:
        source = resolve(unit["file"])
        if key(source) in sources:
            errors.append({"code": "DUPLICATE_ACTIVE_SOURCE", "source": str(source)})
        sources[key(source)] = {"source": str(source), "dependency_files": []}
        if not source.is_file():
            errors.append({"code": "MISSING_ACTIVE_SOURCE", "source": str(source)})
    dependency_files = sorted(artifacts.glob("*.d"))
    if not sources:
        errors.append({"code": "NO_ACTIVE_SOURCES"})
    if not dependency_files:
        errors.append({"code": "NO_DEPENDENCY_FILES"})
    for path in dependency_files:
        record = {"path": str(path), "sha256": None, "target_object": None,
                  "owned_source": None, "dependency_paths": [], "errors": []}
        try:
            raw = path.read_bytes()
            record["sha256"] = hashlib.sha256(raw).hexdigest()
            lines = raw.decode("utf-8-sig").splitlines()
        except (OSError, UnicodeError) as exc:
            record["errors"].append({"code": "UNREADABLE_DEPENDENCY_FILE", "detail": str(exc)})
            lines = []
        targets, resolved = set(), {}
        for number, line in enumerate(lines, 1):
            if not line.strip():
                continue
            match = re.fullmatch(r"(.+?):[ \t]+(.+)", line.strip())
            if match is None:
                record["errors"].append({"code": "UNPARSEABLE_DEPENDENCY_LINE", "line": number, "text": line})
                continue
            try:
                target, dependency = resolve(match[1]), resolve(match[2])
            except (ValueError, OSError) as exc:
                record["errors"].append({"code": "INVALID_DEPENDENCY_PATH", "line": number, "detail": str(exc)})
                continue
            targets.add(str(target))
            if key(target.parent) != key(artifacts) or target.suffix.lower() != ".o" or target.stem.casefold() != path.stem.casefold():
                record["errors"].append({"code": "DEPENDENCY_TARGET_MISMATCH", "line": number, "target": str(target)})
            resolved[key(dependency)] = str(dependency)
            dependencies[key(dependency)] = str(dependency)
            if not dependency.is_file():
                record["errors"].append({"code": "MISSING_DEPENDENCY", "line": number, "path": str(dependency)})
        if not resolved:
            record["errors"].append({"code": "EMPTY_DEPENDENCY_FILE"})
        if len(targets) != 1:
            record["errors"].append({"code": "DEPENDENCY_OBJECT_NOT_UNIQUE", "targets": sorted(targets)})
        owned = sorted(set(resolved) & set(sources))
        if len(owned) != 1:
            record["errors"].append({"code": "DEPENDENCY_SOURCE_NOT_UNIQUE", "sources": [sources[name]["source"] for name in owned]})
        else:
            record["owned_source"] = sources[owned[0]]["source"]
            if not record["errors"]:
                sources[owned[0]]["dependency_files"].append(str(path))
        record["target_object"] = next(iter(targets)) if len(targets) == 1 else None
        record["dependency_paths"] = sorted(resolved.values())
        errors.extend({"dependency_file": str(path), **error} for error in record["errors"])
        files.append(record)
    for source in sources.values():
        if len(source["dependency_files"]) != 1:
            errors.append({"code": "SOURCE_DEPENDENCY_COVERAGE_NOT_UNIQUE", **source})
    return {"status": "FAIL" if errors else "PASS", "errors": errors,
            "active_source_count": len(sources), "dependency_file_count": len(files),
            "source_coverage": sorted(sources.values(), key=lambda row: row["source"]),
            "dependency_files": files, "dependency_paths": sorted(dependencies.values())}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--protected-workspace", type=Path, default=helper.ROOT.parent.parent)
    args = parser.parse_args()
    build, out = args.build.resolve(), args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    source, artifacts = build / "source", build / "artifacts"
    inputs = json.loads((build / "input_manifest.json").read_text(encoding="utf-8"))
    original_protection = json.loads((build / "protection_before.json").read_text(encoding="utf-8"))
    protection = helper.protection_snapshot(args.protected_workspace.resolve())
    old_production = json.loads((build / "production_sha256.json").read_text(encoding="utf-8"))
    production = helper.production_inputs()
    production_unchanged = all(old_production.get(name) == sha for name, sha in production.items())
    save(out / "production_sha256_1630.json", production)
    project = source / "MDK-ARM" / helper.PROJECT_NAME
    project_audit = helper.audit_busy_project(ET.parse(source / helper.ORIGINAL_PROJECT), ET.parse(project))
    save(out / "project_audit.json", project_audit)

    def row(path):
        path = path.resolve()
        digest = helper.common.sha(path) if path.is_file() else None
        try:
            name = path.relative_to(source).as_posix()
        except ValueError:
            return {"path": str(path), "scope": "TOOLCHAIN_EXTERNAL", "post_build_sha256": digest}
        current = helper.ROOT / name
        return {"path": name, "scope": "SNAPSHOT", "snapshot_sha256": digest,
                "current_candidate_sha256": helper.common.sha(current) if current.is_file() else None,
                "matches_current_candidate": current.is_file() and helper.common.sha(current) == digest}

    active = [unit for unit in project_audit["units"] if unit["enabled"] and unit["type"] in ("1", "2", "8")]
    compiled = [row(project.parent / unit["file"]) for unit in active]
    coverage = dependency_coverage(active, project, artifacts)
    dependencies = [row(Path(path)) for path in coverage["dependency_paths"]]
    bad = [item for item in compiled + dependencies
           if item["scope"] == "SNAPSHOT" and not item["matches_current_candidate"]]
    rte_dependencies = [item for item in dependencies if item["path"].endswith("RTE_Components.h")]
    compiled_report = {"status": "PASS" if not bad and len(compiled) == 137 and coverage["status"] == "PASS" else "FAIL",
        "source_head": inputs["head"], "compiled_units": compiled,
        "compiled_unit_count": len(compiled), "dependency_files": coverage["dependency_files"],
        "dependency_paths": sorted(dependencies, key=lambda item: item["path"]),
        "dependency_coverage": coverage,
        "mismatches": bad, "rte_dependencies": rte_dependencies,
        "excluded_from_compilation": ["acceptance_controller_fixture.c", "Acceptance/run_tests.py",
                                      "BusyFix/build_busy_fix.py", "BusyFix/audit_completed_build.py"],
        "hash_observation": "Post-build file hashes linked to compiler .d paths, not temporal sampling of every compiler file read",
        "rte_compiler_time_sampling": "NOT_SAMPLED_DURING_BUILD"}
    save(out / "compiled_inputs.json", compiled_report)

    mapping = artifacts / (helper.OUTPUT_NAME + ".map")
    baseline = args.protected_workspace / "output" / helper.PERFORMANCE_DIRECTORY
    current_map = helper.common.map_report(mapping)
    old_map = helper.common.map_report(baseline / (helper.LEGACY_OUTPUT + ".map"))
    objects = helper.controller_objects(mapping)
    old_objects = helper.controller_objects(baseline / (helper.LEGACY_OUTPUT + ".map"))
    budget = {"objects": objects, "baseline_objects": old_objects,
        "object_delta_bytes": {name: value["bytes"] - old_objects[name]["bytes"]
                               for name, value in objects.items() if value is not None and old_objects[name] is not None},
        "controller_callgraph": helper.controller_callgraph(artifacts / (helper.OUTPUT_NAME + ".htm")),
        "baseline_controller_callgraph": helper.controller_callgraph(baseline / (helper.LEGACY_OUTPUT + ".htm")),
        "allocated_task_stacks_unchanged": {key: value["bytes"] for key, value in current_map["stacks"].items()} ==
                                          {key: value["bytes"] for key, value in old_map["stacks"].items()},
        "hardware_watermark": "NOT_RUN", "complete_task_stack_bound": False}
    save(out / "controller_budget.json", budget)

    log = (artifacts / "build.log").read_text(errors="replace")
    diagnostics = re.findall(r"(\d+) Error\(s\), (\d+) Warning\(s\)", log)
    size = re.search(r"Program Size: Code=(\d+) RO-data=(\d+) RW-data=(\d+) ZI-data=(\d+)", log)
    files = {kind: artifacts / (helper.OUTPUT_NAME + "." + kind) for kind in ("axf", "hex", "map")}
    source_after = {name: helper.common.sha(source / name) if (source / name).is_file() else None
                    for name in inputs["source_sha256"]}
    script_changes = [{"path": name, "snapshot_sha256": sha,
                       "current_candidate_sha256": helper.common.sha(helper.ROOT / name)}
                      for name, sha in inputs["source_sha256"].items()
                      if (helper.ROOT / name).is_file() and helper.common.sha(helper.ROOT / name) != sha]
    log_pass = bool(diagnostics) and all(item == ("0", "0") for item in diagnostics)
    post_pass = log_pass and compiled_report["status"] == "PASS" and protection == original_protection and production_unchanged
    post_pass = post_pass and source_after == inputs["source_sha256"] and budget["allocated_task_stacks_unchanged"]
    post_pass = post_pass and all(current_map[key] for key in ("fixed_layout_valid", "jpeg_exact_61440_at_axi", "single_acceptance_control_creator"))
    report = {"status": "PASS" if post_pass else "FAIL", "scope": "INDEPENDENT_POST_BUILD_AUDIT",
        "source_head": inputs["head"], "target": helper.TARGET_NAME, "output_name": helper.OUTPUT_NAME,
        "original_compile_diagnostics": "PASS" if log_pass else "FAIL",
        "errors": int(diagnostics[-1][0]) if diagnostics else None,
        "warnings": int(diagnostics[-1][1]) if diagnostics else None,
        "original_orchestration": "FAIL_HELPER_POST_AUDIT_DOCS_FIXTURE_MISCLASSIFICATION",
        "original_wrapper_exit": 1, "original_native_uv4_exit": "NOT_RECORDED_BEFORE_HELPER_EXCEPTION",
        "helper_remediation": "Docs evidence fixtures excluded; real production/formal project guards retained; no recompilation",
        "actual_compiled_inputs_match_current": not bad,
        "production_input_count": len(production), "production_unchanged": production_unchanged,
        "prior_artifacts_unchanged": protection == original_protection,
        "captured_snapshot_unchanged": source_after == inputs["source_sha256"],
        "uncompiled_test_and_tool_changes_since_snapshot": script_changes,
        "map": current_map, "controller_budget_file": str(out / "controller_budget.json"),
        "size": dict(zip(("code", "ro", "rw", "zi"), map(int, size.groups()))) if size else None,
        "artifacts": {kind: {"path": str(path), "bytes": path.stat().st_size, "sha256": helper.common.sha(path)}
                      for kind, path in files.items()},
        "build_log_sha256": helper.common.sha(artifacts / "build.log"),
        "rte_compiler_time_sampling": "NOT_SAMPLED_DURING_BUILD", "hardware": "NOT_RUN", "automatic_flash": False}
    save(out / "post_audit_manifest.json", report)
    print(json.dumps({key: report[key] for key in ("status", "errors", "warnings", "production_unchanged", "prior_artifacts_unchanged", "hardware")}))
    return int(not post_pass)


if __name__ == "__main__":
    raise SystemExit(main())
