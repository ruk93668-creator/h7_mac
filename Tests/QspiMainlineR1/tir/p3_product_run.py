"""V3 原始断言的隔离执行；历史失败保留，不代表实板验收。"""
from pathlib import Path
import uuid

from .adapters import v3_product
from .audit import audit
from .evidence import seal, write_new
from .hashes import structural_digest
from .runner import Runner
from .runtime_inputs import prepare_runtime,verify_runtime


def run_product(repo: Path, output: Path, profiles: list[str], optimizations: list[str],
                dependencies: list[Path], *, product_revision: str = v3_product.REVISION,
                variant: str = "candidate", deadline_ms: int = 900000):
    if not profiles or len(set(profiles)) != len(profiles) or set(profiles) - set(v3_product.PROFILES):
        raise ValueError("V3 profile 必须明确且不重复")
    if not optimizations or len(set(optimizations)) != len(optimizations) or set(optimizations) - {"O0", "O2"}:
        raise ValueError("V3 优化模式必须明确且不重复")
    admission = audit(repo)
    if admission["status"] != "PASS":
        raise ValueError("冻结输入/历史证据审核失败，停止 V3 执行")
    plan = {"scope": "P3_V3_PRODUCT_SOFTWARE", "profiles": profiles, "optimizations": optimizations,
            "product_revision": product_revision, "fixture_revision": v3_product.REVISION,
            "variant": variant, "hardware": "NOT_RUN", "deadline_ms": deadline_ms}
    runner = Runner.create(output, plan_digest=structural_digest("tir.p3-v3-plan", plan),run_id="v3-"+uuid.uuid4().hex[:16])
    rows = []
    try:
        write_new(runner.root / "inputs/plan.json", plan)
        write_new(runner.root / "inputs/admission.json", admission)
        runtime=prepare_runtime(runner.root,dependencies)
        blocked = False
        shared_product_snapshot = None
        shared_historical_snapshot = None
        for profile in profiles:
            for optimization in optimizations:
                try:
                    prepared = v3_product.prepare(repo, runner.root / "inputs" / (profile + "-" + optimization),
                        profile, optimization, product_revision=product_revision, variant=variant,
                        shared_product_snapshot=shared_product_snapshot,shared_historical_snapshot=shared_historical_snapshot,
                        runtime_inputs=runtime)
                    shared_product_snapshot = prepared["product_snapshot"]
                    if prepared.get("historical_snapshot"):
                        shared_historical_snapshot = prepared["historical_snapshot"]
                    result = v3_product.run_prepared(runner, prepared, dependencies=dependencies, deadline_ms=deadline_ms)
                except Exception as exc:
                    result = {"profile": profile, "optimization": optimization, "status": "BLOCKED",
                              "reason": f"{type(exc).__name__}: {exc}", "hardware": "NOT_RUN"}
                rows.append(result)
                write_new(runner.root / "results" / (profile + "-" + optimization + ".json"), result)
                if result["status"] == "BLOCKED":
                    blocked = True
                    break
            if blocked:
                break
        final = {"status": "BLOCKED" if blocked else "PASS" if len(rows) == len(profiles) * len(optimizations)
                 and all(row["status"] == "PASS" for row in rows) else "NEEDS_FIX",
                 "scope": "P3_V3_PRODUCT_SUBSET_NOT_FULL_P3", "rows": rows, "hardware": "NOT_RUN"}
        write_new(runner.root / "results/p3-product.json", final)
        verify_runtime(runtime)
    finally:
        runner.close()
    try:
        seal(runner.root)
    except Exception as exc:
        final["status"] = "BLOCKED"
        write_new(runner.root / "results/seal-blocked.json", {"status": "BLOCKED", "reason": f"{type(exc).__name__}: {exc}"})
    return runner.root, final
