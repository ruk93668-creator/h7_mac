"""对已提交的主线候选执行独立 QSPI 软件回归；不访问设备。"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import uuid
import xml.etree.ElementTree as ET


INFRASTRUCTURE_REVISION = "745e73cbcf93aeb4e68d0bd4180228e9a5a05006"
INVENTORY_REVISION = "3f02925785c0dfda3fadbd155b01abcf46fd0e32"
PRODUCTION_FILES = (
    "CM7/BSP/QSPI/bsp_qspi.c",
    "CM7/BSP/QSPI/bsp_qspi.h",
    "CM7/BSP/QSPI/bsp_qspi_hal_config.h",
    "MDK-ARM/h7_mac.uvprojx",
)
PRODUCT_PATHS = ("CM7", "Common", "Board", "Drivers", "MDK-ARM", "Middlewares", "ThirdParty")


def git(repo: Path, *arguments: str) -> bytes:
    process = subprocess.run(
        ["git", "-c", "safe.directory=" + str(repo), *arguments],
        cwd=repo, capture_output=True, check=False,
    )
    if process.returncode:
        raise RuntimeError(process.stderr.decode("utf-8", errors="replace"))
    return process.stdout


def binding(path: Path) -> dict:
    data = path.read_bytes()
    return {"path": str(path), "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def freeze_infrastructure(repo: Path, destination: Path) -> tuple[Path, list[dict]]:
    """从指定 Git 提交读取引擎；不使用旧工作树的未提交 Python 文件。"""
    selected = git(repo, "ls-tree", "-r", "--name-only", INFRASTRUCTURE_REVISION,
                   "Tests/QspiMainlineR1/tir", "Tests/QspiMainlineR1/fixtures",
                   "Tests/QspiMainlineR1/schemas", "Tests/QspiMainlineR1/plans").decode().splitlines()
    selected = [name for name in selected if name.endswith((".py", ".json"))]
    if not selected:
        raise RuntimeError("冻结测试引擎为空")
    files = []
    for name in selected:
        data = git(repo, "show", INFRASTRUCTURE_REVISION + ":" + name)
        path = destination / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as stream:
            stream.write(data)
        path.chmod(0o444)
        files.append({"path": name, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(),
                      "source_revision": INFRASTRUCTURE_REVISION,
                      "git_blob": git(repo, "rev-parse", INFRASTRUCTURE_REVISION + ":" + name).decode().strip()})
    return destination / "Tests/QspiMainlineR1", files


def check_candidate(repo: Path, revision: str, *, diagnostics: bool) -> list[dict]:
    if not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise RuntimeError("候选版本必须是完整 Git SHA")
    if git(repo, "rev-parse", revision + "^{commit}").decode().strip() != revision:
        raise RuntimeError("候选提交身份异常")
    paths = list(PRODUCTION_FILES)
    if diagnostics:
        paths.extend(git(repo, "ls-tree", "-r", "--name-only", revision,
                         "Tests/QspiAcceptance/diagnostic_overlay").decode().splitlines())
        if len(paths) != 8:
            raise RuntimeError("诊断覆盖层必须包含三个原始片段及 extraction.json")
    rows = []
    for name in paths:
        expected = git(repo, "show", revision + ":" + name)
        actual = (repo / name).read_bytes()
        if actual != expected:
            raise RuntimeError("候选工作文件未与指定提交一致：" + name)
        rows.append({"path": name, "revision": revision, "bytes": len(actual),
                     "sha256": hashlib.sha256(actual).hexdigest()})
    return rows


def record_prepared(prepared, candidate, script_binding, write_new, structural_digest, workspace):
    config = prepared["configuration"]
    config["acceptance_candidate"] = {
        "revision": candidate.revision,
        "input_set_id": candidate.input_set_id,
        "selection": "Explicit candidate InputSnapshot; legacy revision is inventory/assertion provenance only",
        "driver": script_binding,
    }
    prepared["input_set_id"] = structural_digest("qspi.acceptance-input", config)
    prepared["candidate_revision"] = candidate.revision
    write_new(Path(workspace) / "candidate_prepared.json", prepared)
    return prepared


def prepare_coexistence(repo, workspace, optimization, product, runtime, coex, helpers):
    """只改输入准备；原 COEX 十六项选择器及执行器保持不变。"""
    write_new, structural_digest, raw_sha256, verify_snapshot = helpers
    from tir.runtime_inputs import verify_runtime

    verify_runtime(runtime)
    verify_snapshot(product)
    discovered = coex.discover(repo)
    workspace.mkdir(parents=True, exist_ok=False)
    root = product.root
    import ast

    harness = ast.parse((root / "Tests/CameraLifecycleC1/run_tests.py").read_text(encoding="utf-8-sig"))
    cc = next(coex._literal(node.value, root) for node in harness.body if isinstance(node, ast.Assign)
              and any(isinstance(target, ast.Name) and target.id == "cc" for target in node.targets))
    if cc.count("-O0") != 1:
        raise RuntimeError("原 COEX 编译器配置不是唯一 O0 声明")
    flags = [str(value) for value in cc[1:] if value != "-O0"]
    include_loop = next(node for node in harness.body if isinstance(node, ast.For)
                        and isinstance(node.target, ast.Name) and node.target.id == "inc")
    for item in coex._literal(include_loop.iter, root):
        flags.extend(["-I", str(root / item)])
    project = root / "MDK-ARM/h7_mac.uvprojx"
    target = next(t for t in ET.parse(project).findall("./Targets/Target")
                  if t.findtext("TargetName") == "h7_mac_CM7")
    for item in target.findtext(".//Cads/VariousControls/IncludePath").split(";"):
        if item:
            path = (project.parent / item.replace("\\", "/")).resolve()
            if not path.is_relative_to(root):
                raise RuntimeError("COEX 头文件路径超出候选快照")
            flags.extend(["-I", str(path)])
    flags.extend(["-I", str(root / "CM7/ApplicationV3/Runtime"), "--preinclude",
                  str(root / "CM7/BSP/QSPI/bsp_qspi_hal_config.h"),
                  "-I", str(root / "CM7/ApplicationV3/Core"),
                  "-I", str(root / "CM7/ApplicationV3/Runtime"), "--split_sections"])
    logical_flags = ["product/" + Path(value).relative_to(root).as_posix()
                     if Path(value).is_absolute() and Path(value).is_relative_to(root)
                     else value for value in flags]
    configuration = {"optimization": optimization, "logical_flags": logical_flags,
                     "runtime_id": runtime["runtime_id"], "snapshot": product.input_set_id,
                     "fixture_bindings": discovered["fixture_bindings"], "entry": discovered["entry"],
                     "instruction_limit": 3_000_000,
                     "scatter_sha256": hashlib.sha256(coex.SCATTER.encode()).hexdigest(),
                     "runner_sources": coex._runner_bindings()}
    result = {**discovered, "optimization": optimization, "configuration": configuration,
              "input_set_id": structural_digest("qspi.acceptance-coex-input", configuration),
              "flags": flags, "source_path": str(root / coex.ROOT / "coexistence_mock.c"),
              "product_snapshot": product.to_dict(), "product_root": str(root),
              "scatter_text": coex.SCATTER, "runtime": runtime}
    write_new(workspace / "prepared.json", result)
    return result


def prepare_diagnostic(repo, workspace, profile, optimization, product, runtime, fragments, engine, diag, helpers):
    """在隔离翻译单元恢复原字节专项；产品文件和原断言均不修改。"""
    write_new, structural_digest, raw_sha256, verify_snapshot = helpers
    spec = diag.PROFILES[profile]
    from prepare_candidate import prepare_core
    prepared = prepare_core(repo, workspace, profile, optimization, product, runtime,
                            profile_spec=spec, fixture_names=diag.fixture_names(repo, profile))
    prepared["worker_module"] = "tir.adapters.qspi_diagnostics"
    work = Path(prepared["fixture_workspace"])
    original = (product.root / "CM7/BSP/QSPI/bsp_qspi.c").read_bytes()
    legacy = git(repo, "show", engine.FIXTURE_REVISION + ":CM7/BSP/bsp_qspi.c")
    start = legacy.index(b"#if defined(QSPI_H1_BACKUP)")
    end = legacy.index("//首次 HAL Init".encode("utf-8"))
    old_prologue = legacy[start:end]
    relocations = []

    def relocate(match):
        target = (work / match.group(1).decode("utf-8")).resolve()
        if not target.is_relative_to(work) or not target.is_file():
            raise RuntimeError("历史诊断头文件缺失")
        replacement = b'#include "' + target.as_posix().encode("utf-8") + b'"'
        relocations.append({"before": match.group(0).decode(), "after": replacement.decode(),
                            "sha256": raw_sha256(target), "fixture_path": match.group(1).decode()})
        return replacement

    prologue = re.sub(rb'#include "\.\./\.\./Tests/QspiFlashQ1/([^"\r\n]+)"', relocate, old_prologue)
    macros = list(re.finditer(rb"(?m)^#define[ \t]+QSPI_TARGET_HZ[^\r\n]*\r?\n", original))
    if len(macros) != 1:
        raise RuntimeError("候选目标频率宏不是唯一声明")
    macro = macros[0]
    wrapper = original[:macro.start()] + prologue + original[macro.end():]
    manifest_path = fragments.root / "Tests/QspiAcceptance/diagnostic_overlay/extraction.json"
    extraction = json.loads(manifest_path.read_bytes())
    if extraction["source_revision"] != INFRASTRUCTURE_REVISION:
        raise RuntimeError("诊断片段来源提交不匹配")
    archived = git(repo, "show", INFRASTRUCTURE_REVISION + ":CM7/BSP/QSPI/bsp_qspi.c")
    data_by_name = {}
    for item in extraction["fragments"]:
        path = manifest_path.parent / item["file"]
        data = path.read_bytes()
        offset = item["source_byte_offset"]
        if (hashlib.sha256(archived).hexdigest() != item["source_sha256"]
                or hashlib.sha256(data).hexdigest() != item["sha256"]
                or len(data) != item["bytes"] or archived[offset:offset + len(data)] != data):
            raise RuntimeError("专项片段不等于冻结来源原字节：" + item["file"])
        data_by_name[item["file"]] = data
    required = {"quad_id_command.inc", "sfdp_function.inc", "quad_id_function.inc"}
    if set(data_by_name) != required:
        raise RuntimeError("专项片段集合不完整")
    if b"QSPI_SFDP_DIAGNOSTIC" in original or b"QSPI_QUAD_ID_DIAGNOSTIC" in original:
        raise RuntimeError("产品源码仍包含测试专项宏")
    seam = b"    command.DataMode = data_mode;"
    if wrapper.count(seam) != 1:
        raise RuntimeError("Quad 测试覆盖层插入位置不唯一")
    command = data_by_name["quad_id_command.inc"]
    wrapper = wrapper.replace(seam, seam + b"\n" + command, 1)
    tail = b"\n" + data_by_name["sfdp_function.inc"] + b"\n" + data_by_name["quad_id_function.inc"]
    wrapper += tail
    reversed_wrapper = wrapper[:-len(tail)].replace(seam + b"\n" + command, seam, 1)
    reversed_wrapper = reversed_wrapper.replace(prologue, macro.group(0), 1)
    if reversed_wrapper != original:
        raise RuntimeError("声明的诊断覆盖层不可逆")
    destination = work.parents[1] / "CM7/BSP/QSPI/bsp_qspi.c"
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("xb") as stream:
        stream.write(wrapper)
    behavior = work / "behavior_test.c"
    before = behavior.read_bytes()
    old = prepared["configuration"]["relocation"]["after"].encode()
    replacement = ('#include "' + os.path.relpath(destination, work).replace("\\", "/") + '"').encode()
    if before.count(old) != 1:
        raise RuntimeError("原断言夹具的 BSP include 不唯一")
    after = before.replace(old, replacement, 1)
    if after.replace(replacement, old, 1) != before:
        raise RuntimeError("夹具修改超出声明 include 重定位")
    behavior.write_bytes(after)
    config = prepared["configuration"]
    config["relocation"].update(after=replacement.decode(), adapted_sha256=hashlib.sha256(after).hexdigest())
    for row in config["adapted_sources"]:
        if row["path"] == engine.FIXTURE_ROOT + "behavior_test.c":
            row.update(sha256=hashlib.sha256(after).hexdigest(), bytes=len(after))
    config["input_profile"] = "TEST_ONLY_REVERSIBLE_DIAGNOSTIC_OVERLAY"
    config["diagnostic_overlay"] = {
        "candidate_original_sha256": hashlib.sha256(original).hexdigest(),
        "wrapper_sha256": hashlib.sha256(wrapper).hexdigest(),
        "fragments_snapshot": fragments.input_set_id,
        "legacy_prologue_revision": engine.FIXTURE_REVISION,
        "legacy_prologue_sha256": hashlib.sha256(old_prologue).hexdigest(),
        "include_relocations": relocations,
        "extraction": extraction,
        "reverse_to_candidate_bytes": True,
        "meaning": "Historical test logic only; never part of product BSP/public API",
    }
    prepared["additional_generated_inputs"] = [{"path": str(destination), "sha256": raw_sha256(destination)}]
    verify_snapshot(product)
    verify_snapshot(fragments)
    return prepared


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--revision", help="本轮已提交候选完整 SHA；默认当前 HEAD")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--infrastructure-root", type=Path, required=True)
    parser.add_argument("--dependencies", type=Path, action="append", required=True)
    parser.add_argument("--suite", choices=("core", "hal", "coex", "diagnostics"), action="append")
    parser.add_argument("--optimization", choices=("O0", "O2"), action="append")
    args = parser.parse_args(argv)
    sys.dont_write_bytecode = True
    repo = args.repo.resolve(strict=True)
    infrastructure = args.infrastructure_root.resolve(strict=True)
    revision = args.revision or git(repo, "rev-parse", "HEAD").decode().strip()
    suites = args.suite or ["core", "hal", "coex"]
    optimizations = args.optimization or ["O0", "O2"]
    if len(set(suites)) != len(suites) or len(set(optimizations)) != len(optimizations):
        raise RuntimeError("不允许重复 suite 或优化配置")
    candidate_files = check_candidate(repo, revision, diagnostics="diagnostics" in suites)
    # 先冻结基础设施；导入复制后的成熟执行器，不导入旧工作树中的可变实现。
    run_id = "Q" + uuid.uuid4().hex[:12]
    staging = args.output.resolve() / (run_id + "-infrastructure")
    package, infrastructure_files = freeze_infrastructure(infrastructure, staging)
    sys.path.insert(0, str(package))
    from tir.adapters import qspi_mock as engine, qspi_hal as hal, coexistence as coex, qspi_diagnostics as diag
    from tir.evidence import seal, verify, write_new
    from tir.hashes import raw_sha256, structural_digest
    from tir.runner import Runner
    from tir.snapshot import materialize, verify_snapshot
    from tir.runtime_inputs import prepare_runtime, verify_runtime

    script = Path(__file__).resolve()
    helper_script = script.with_name("prepare_candidate.py")
    script_binding = {"files": [binding(script), binding(helper_script)]}
    plan = {"schema_version": 1, "scope": "CANDIDATE_QSPI_BSP_SOFTWARE_ACCEPTANCE",
            "candidate_revision": revision, "candidate_files": candidate_files,
            "inventory_revision": INVENTORY_REVISION, "fixture_revision": engine.FIXTURE_REVISION,
            "infrastructure_revision": INFRASTRUCTURE_REVISION, "suites": suites,
            "optimizations": optimizations, "driver": script_binding,
            "source_selection": "Explicit candidate snapshot via new Prepare functions; no runtime engine patching",
            "hardware": "NOT_RUN", "overall_tir_acceptance": "BLOCKED_UNCHANGED"}
    runner = Runner.create(args.output, run_id=run_id, plan_digest=structural_digest("qspi.acceptance-plan", plan))
    rows = []
    final = {"status": "BLOCKED", "hardware": "NOT_RUN"}
    try:
        write_new(runner.root / "inputs/plan.json", plan)
        saved_script = runner.root / "inputs/acceptance_runner/run_bsp.py"
        saved_script.parent.mkdir(parents=True)
        saved_script.write_bytes(script.read_bytes())
        saved_script.with_name("prepare_candidate.py").write_bytes(helper_script.read_bytes())
        write_new(runner.root / "inputs/infrastructure.json", {
            "revision": INFRASTRUCTURE_REVISION, "root": str(package), "files": infrastructure_files})
        # 引擎原始字节同时进入封包；实际工作副本必须在运行前后保持同一 SHA。
        for item in infrastructure_files:
            destination = runner.root / "inputs/infrastructure" / item["path"]
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes((staging / item["path"]).read_bytes())
        runtime = prepare_runtime(runner.root, args.dependencies)
        overlays = []
        if "coex" in suites:
            for name in ["Tests/CameraLifecycleC1/run_tests.py", *[coex.ROOT + item for item in coex.FILES]]:
                data = git(repo, "show", INVENTORY_REVISION + ":" + name)
                overlays.append({"target_path": name, "source_revision": INVENTORY_REVISION,
                                 "source_path": name, "before_sha256": None,
                                 "after_sha256": hashlib.sha256(data).hexdigest(),
                                 "reason": "Frozen original COEX assertions/configuration; product inputs from candidate"})
        product = materialize(repo, revision, runner.root / "inputs/product", paths=PRODUCT_PATHS, overlays=overlays)
        fragments = materialize(repo, revision, runner.root / "inputs/diagnostic_fragments",
                                paths=["Tests/QspiAcceptance/diagnostic_overlay"]) if "diagnostics" in suites else None
        helpers = (write_new, structural_digest, raw_sha256, verify_snapshot)
        for suite in suites:
            profiles = {"core": ("q11", "q12", "q13", "q14", "r2"),
                        "hal": ("q11", "q13", "q14", "h2"),
                        "coex": ("idle",), "diagnostics": ("sfdp", "quad30", "quad120")}[suite]
            for profile in profiles:
                for optimization in optimizations:
                    workspace = runner.root / "inputs/cells" / (suite + "-" + profile + "-" + optimization)
                    if suite == "coex":
                        prepared = prepare_coexistence(repo, workspace, optimization, product, runtime, coex, helpers)
                    elif suite == "diagnostics":
                        prepared = prepare_diagnostic(repo, workspace, profile, optimization, product, runtime,
                                                      fragments, engine, diag, helpers)
                    else:
                        from prepare_candidate import prepare_core, prepare_hal
                        prepare_function = prepare_core if suite == "core" else prepare_hal
                        prepared = prepare_function(repo, workspace, profile, optimization, product, runtime)
                    prepared = record_prepared(prepared, product, script_binding, write_new, structural_digest, workspace)
                    if suite == "coex":
                        from prepare_candidate import run_coex_prepared
                        result = run_coex_prepared(runner, prepared, dependencies=args.dependencies)
                    else:
                        adapter = engine if suite == "core" else hal if suite == "hal" else diag
                        result = adapter.run_prepared(runner, prepared, dependencies=args.dependencies)
                    result.update(suite=suite, candidate_revision=revision)
                    write_new(runner.root / "results" / (suite + "-" + profile + "-" + optimization + ".json"), result)
                    count = result.get("cases", [])
                    summary = {"suite": suite, "profile": profile, "optimization": optimization,
                               "status": result["status"], "cases": len(count) if isinstance(count, list) else count,
                               "assertions": result.get("assertions"), "attempt_id": result.get("attempt_id")}
                    rows.append(summary)
                    print(json.dumps(summary, ensure_ascii=False), flush=True)
        verify_snapshot(product)
        if fragments:
            verify_snapshot(fragments)
        verify_runtime(runtime)
        if {"files": [binding(script), binding(helper_script)]} != script_binding:
            raise RuntimeError("验收入口在运行中发生变化")
        for item in infrastructure_files:
            path = staging / item["path"]
            if raw_sha256(path) != item["sha256"]:
                raise RuntimeError("冻结引擎在执行中发生变化")
        check_candidate(repo, revision, diagnostics="diagnostics" in suites)
        final = {**plan, "status": "PASS" if rows and all(row["status"] == "PASS" for row in rows) else "NEEDS_FIX",
                 "rows": rows, "case_total": sum(row["cases"] for row in rows),
                 "recorded_assertions": sum(row["assertions"] or 0 for row in rows)}
    except Exception as exc:
        final = {**plan, "status": "BLOCKED", "reason": f"{type(exc).__name__}: {exc}", "rows": rows}
    finally:
        write_new(runner.root / "results/acceptance.json", final)
        runner.close()
    try:
        sealed = seal(runner.root)
        checked = verify(runner.root)
        print(json.dumps({"run": str(runner.root), "status": final["status"],
                          "manifest_sha256": sealed.get("manifest_sha256"), "verification": checked,
                          "hardware": "NOT_RUN"}, ensure_ascii=False), flush=True)
    except Exception as exc:
        print(json.dumps({"run": str(runner.root), "status": "BLOCKED", "seal_error": str(exc)}, ensure_ascii=False))
        return 1
    return int(final["status"] != "PASS")


if __name__ == "__main__":
    raise SystemExit(main())
