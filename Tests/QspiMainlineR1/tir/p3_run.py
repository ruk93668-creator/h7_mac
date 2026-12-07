"""P3 独立历史/USB 编排；不调用旧 Runner，不把原有失败改判通过。"""
from pathlib import Path
import uuid

from .audit import audit
from .compare import compare_cases
from .evidence import seal,write_new
from .hashes import IntegrityError,structural_digest
from .runner import Runner
from .runtime_inputs import prepare_runtime,verify_runtime


def _run(repo,output,*,kind,components,profiles,optimizations,dependencies,variants):
    if kind=="history":from .adapters import history as adapter
    elif kind=="usb":from .adapters import usb_descriptors as adapter
    else:raise IntegrityError("unknown P3 adapter")
    if not components or not optimizations or not variants or not profiles:raise IntegrityError("nonempty explicit P3 matrix required")
    if len(set(components))!=len(components) or len(set(profiles))!=len(profiles) or len(set(optimizations))!=len(optimizations) or len(set(variants))!=len(variants):raise IntegrityError("duplicate P3 Cell request")
    admission=audit(repo)
    if admission["status"]!="PASS":raise IntegrityError("frozen product/history admission failed")
    plan=dict(scope="P3_"+kind.upper()+"_SOFTWARE_ONLY",components=list(components),profiles=list(profiles),optimizations=list(optimizations),variants=list(variants),product_revisions=adapter.VARIANTS,hardware="NOT_RUN")
    # 短且不可覆盖的命名空间给 ARMCC 留足 Windows 路径长度。
    runner=Runner.create(output,plan_digest=structural_digest("tir.p3-plan",plan),run_id="p3"+kind[0]+"-"+uuid.uuid4().hex[:16]);rows=[];comparisons=[];final=None
    try:
        write_new(runner.root/"inputs/plan.json",plan);write_new(runner.root/"inputs/admission.json",admission)
        runtime=prepare_runtime(runner.root,dependencies)
        products={variant:adapter.freeze_product(repo,runner.root/"inputs"/("shared-"+variant),variant) for variant in variants}
        # 同一只读产品快照由同组组件共享；不得让输出写回快照。
        for profile in profiles:
            for optimization in optimizations:
                for variant in variants:
                    workspace=runner.root/"inputs"/(profile+"-"+optimization+"-"+variant)
                    try:
                        prepared=adapter.prepare(repo,workspace,variant,optimization,product_snapshot=products[variant]) if kind=="history" else adapter.prepare(repo,workspace,variant,profile,optimization,product_snapshot=products[variant])
                        prepared["runtime_ref"]=runtime;prepared["configuration"]["runtime_id"]=runtime["runtime_id"]
                        prepared["input_set_id"]=structural_digest("tir.p3-runtime-input",prepared["configuration"])
                        write_new(workspace/"runtime_prepared.json",prepared)
                    except Exception as exc:
                        for component in components:
                            row=dict(component=component,profile=profile,variant=variant,optimization=optimization,status="BLOCKED",reason=f"{type(exc).__name__}: {exc}",cause_stage="PREPARE",hardware="NOT_RUN")
                            rows.append(row);write_new(runner.root/f"results/{profile}-{optimization}-{variant}-{component}.json",row)
                        continue
                    for component in components:
                        try:
                            verify_runtime(runtime)
                            row=adapter.build_component(runner,prepared,component,dependencies=dependencies)
                            verify_runtime(runtime)
                        except Exception as exc:row=dict(component=component,profile=profile,variant=variant,optimization=optimization,status="BLOCKED",reason=f"{type(exc).__name__}: {exc}",cause_stage="ADAPTER",hardware="NOT_RUN")
                        rows.append(row);write_new(runner.root/f"results/{profile}-{optimization}-{variant}-{component}.json",row)
        for profile in profiles:
            for component in components:
                for optimization in optimizations:
                    selected={r["variant"]:r for r in rows if r["component"]==component and r["profile"]==profile and r["optimization"]==optimization}
                    if "main" in selected and "candidate" in selected and all("comparison_binding" in selected[v] for v in ("main","candidate")):
                        left,right=selected["main"],selected["candidate"]
                        comparison=compare_cases(left["results"],right["results"],True,input_bindings=dict(left=left["comparison_binding"],right=right["comparison_binding"]))
                    else:comparison=dict(status="BLOCKED",result="INCOMPLETE_COVERAGE",reason="complete same-profile main/candidate inputs/results unavailable")
                    comparisons.append(dict(component=component,profile=profile,optimization=optimization,comparison=comparison))
        expected=len(components)*len(profiles)*len(optimizations)*len(variants)
        blocked=len(rows)!=expected or any(r["status"]=="BLOCKED" for r in rows)
        success=not blocked and comparisons and all(c["comparison"]["status"]=="PASS" for c in comparisons)
        final=dict(status="BLOCKED" if blocked else "PASS" if success else "NEEDS_FIX",scope="P3_"+kind.upper()+"_ONLY_NOT_FULL_P3",execution_status="COMPLETED" if not blocked else "INCOMPLETE",expected_cells=expected,rows=rows,comparisons=comparisons,hardware="NOT_RUN",historical_failures="Original FAIL/ERROR and NOT_RUN retained; equal outcomes alone never constitute FULL_PASS")
        write_new(runner.root/("results/p3-"+kind+".json"),final)
    finally:runner.close()
    try:seal(runner.root)
    except Exception as exc:
        final["status"]="BLOCKED";write_new(runner.root/"results/seal-blocked.json",dict(status="BLOCKED",reason=f"{type(exc).__name__}: {exc}"))
    return runner.root,final


def run_history(repo:Path,output:Path,components,optimizations,dependencies=(),variants=("main","candidate")):
    if not set(components)<={"fifo","sdram","dcmi"}:raise IntegrityError("unknown history component")
    return _run(repo,output,kind="history",components=components,profiles=("original",),optimizations=optimizations,dependencies=dependencies,variants=variants)


def run_usb(repo:Path,output:Path,profiles,optimizations,dependencies=(),variants=("main","candidate"),components=("descriptor","core")):
    if not set(components)<={"descriptor","core"}:raise IntegrityError("unknown USB component")
    return _run(repo,output,kind="usb",components=components,profiles=profiles,optimizations=optimizations,dependencies=dependencies,variants=variants)
