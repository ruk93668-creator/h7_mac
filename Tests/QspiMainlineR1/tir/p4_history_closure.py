"""1020 个旧观察到严格 H2/U2 的逐例绑定；归档和不支持的模式不冒充完整通过。"""
from __future__ import annotations

import ast
from collections import Counter
import hashlib
import json
from pathlib import Path
import subprocess

from .evidence import verify,write_new
from .hashes import IntegrityError,raw_sha256,structural_digest
from .model import validate_record


FROZEN="3f02925785c0dfda3fadbd155b01abcf46fd0e32"
EXPECTED={"history":"0cf5b8bcdeab894ffa613a15187dd05e8abd32c39253e718aa04fd4c6fd6261f","usb":"1764bd4a179471558b92c1986201be63d679a8e2d9e9cc63eea9ec80f897ca3f"}


def _git(repo,*args):return subprocess.check_output(["git","-c","safe.directory="+str(repo),*args],cwd=repo)


def _raw(repo,path):
    data=_git(repo,"show",FROZEN+":"+path)
    return json.loads(data),dict(source_revision=FROZEN,source_path=path,sha256=hashlib.sha256(data).hexdigest(),bytes=len(data))


def _status(row):
    if row.get("status") in {"PASS","FAIL","ERROR","NOT_RUN","TIMEOUT","INVALID"}:return row["status"]
    if row.get("result") in {"PASS","FAIL"}:return row["result"]
    for key in ("passed","pass"):
        if type(row.get(key)) is bool:return "PASS" if row[key] else "FAIL"
    return "UNCLASSIFIED"


def _archive(repo,component,variant,opt,profile):
    side="baseline" if variant=="main" else "candidate"
    if component=="fifo":path=f"Tests/QspiFlashQ1/Integration/evidence_closure_r1/history01/{side}_{opt}/results.json"
    elif component in {"sdram","dcmi"}:
        suite="SdramRange" if component=="sdram" else "DcmiReplaceTarget"
        path=f"Tests/QspiFlashQ1/Integration/evidence_closure_r1/legacy_all/{side}/{opt}/{suite}/results.json"
    else:path=f"Tests/QspiFlashQ1/Integration/evidence_f01/runs/{profile}/{variant}/{opt}/results.json"
    data,binding=_raw(repo,path)
    rows=data if component=="fifo" else data["cases"] if component in {"sdram","dcmi"} else data["descriptor_cases" if component=="descriptor" else "core_cases"]
    return rows,binding,data


def _native_equal(component,old,new):
    if new is None:return None
    if component=="fifo":return old.get("passed")==new.get("original_pass_predicate") and old.get("failure")==new.get("failure") and old.get("error")==new.get("error")
    if component=="sdram":return old.get("pass")==new.get("pass") and old.get("name")==new.get("name")
    if component=="dcmi":return all(old.get(k)==new.get(k) for k in ("name","result","state","access","error"))
    if component=="descriptor":return _status(old)==new.get("status")
    keys=("name","passed","checks","failed_line","actual","expected","error","source_reads","storage_read_safe")
    return all(old.get(k)==new.get(k) for k in keys if k in old)


def _old_row(component,rows,case):
    if component=="descriptor":
        matches=[(i,r) for i,r in enumerate(rows) if r.get("name",r.get("case_id"))==case["case_id"]]
    else:
        ordinal=int(case["native_case_id"])-(1 if component=="fifo" else 0)
        matches=[(ordinal,rows[ordinal])] if 0<=ordinal<len(rows) else []
    if len(matches)!=1:raise IntegrityError("old native case mapping absent/ambiguous")
    index,row=matches[0]
    if component in {"dcmi","sdram"} and row.get("name")!=case["display_name"]:raise IntegrityError("ordinal/native display name mismatch")
    return index,row


def _fresh(root,component,variant,opt,profile,kind):
    if root is None:return None,"NOT_RUN: independent old reference not supplied"
    if kind=="history":
        if component in {"sdram","dcmi"} and opt=="O2":return None,"NOT_RUN: unmodified native old entry supports only fixed O0"
        side="baseline" if variant=="main" else "candidate"
        path=root/"legacy_output"/(side+"_"+opt)/"results.json" if component=="fifo" else root/"legacy_output"/(side+"_"+("SdramRange" if component=="sdram" else "DcmiReplaceTarget")+".json")
    else:path=root/"legacy_output"/(profile+"-"+opt+"-"+variant)/"results.json"
    if not path.is_file():return None,"NOT_RUN: old entry did not create native results (retain compiler/linker raw failure)"
    data=json.loads(path.read_bytes());rows=data if component=="fifo" else data["cases"] if component in {"sdram","dcmi"} else data["descriptor_cases" if component=="descriptor" else "core_cases"]
    return (rows,dict(artifact_ref=path.relative_to(root).as_posix(),sha256=raw_sha256(path)),data),None


def _preservation(repo,roots):
    from .adapters import history,usb_descriptors
    h=history.discover(repo);u=usb_descriptors.discover(repo)
    result=dict(fifo=dict(kind="WHOLE_ORIGINAL_C_BYTES",sha256=h["fifo"]["sha256"]),
                sdram=dict(kind="ORIGINAL_LAYOUT_CHECK_AST_AND_NEGATIVE_CHECK_PREDICATE",sha256=h["sdram"]["entry_sha256"],migrated_fixture_sha256=h["sdram"]["fixture_sha256"],equal=True),
                dcmi=dict(kind="ORIGINAL_WHOLE_OBSERVER_LOOP_AST",sha256=h["dcmi"]["entry_sha256"],equal=True),
                descriptor=dict(kind="ORIGINAL_32_METHOD_CLASS_AST",original_ast_sha256=u["descriptor_class_ast_sha256"],migrated_fixture_sha256=u["descriptor_fixture_sha256"],equal=True),
                core=dict(kind="WHOLE_ORIGINAL_C_AND_OBSERVER_LOOP_AST",original_c_sha256=u["core_source_sha256"],original_loop_ast_sha256=u["original_core_loop_ast_sha256"],equal=True))
    # 保证执行此 AST 检查的代码与真实批次冻结副本相同，不拿后来的代码追认旧执行。
    for name,module in (("history",history),("usb",usb_descriptors)):
        candidates=list((roots[name]/"attempts").glob("*/runner_source/tir/adapters/"+Path(module.__file__).name))
        if not candidates or any(raw_sha256(p)!=raw_sha256(module.__file__) for p in candidates):raise IntegrityError("AST validation adapter differs from frozen typed execution source")
        result["fifo" if name=="history" else "descriptor"]["frozen_adapter_sha256"]=raw_sha256(candidates[0])
    # discover 会拒绝原断言/观察循环 AST 改动；逐例另外核对封存源 SHA。
    return result


def _retirement(repo,output):
    manifest=json.loads((repo/"Docs/QSPI/TIR_P0_RetirementManifest.json").read_bytes());entries={}
    def add(path,category,source):
        row=entries.setdefault(path,dict(path=path,categories=[],deletion_authorized=False,would_delete=False,deleted=False,retired=False,decision="KEEP_PENDING_INDEPENDENT_REVIEW",reason="No complete approved old/new equivalence and no deletion authorization"))
        row["categories"].append(category);row.setdefault("inventory_sources",[]).append(source)
        lower=path.lower()
        if any(p in lower for p in ("/h1/","/h2/","hardware","q1_5","q1.5")) or any(p in category.lower() for p in ("hardware","h1-h2","q15a")):
            row.update(decision="KEEP_HARDWARE_OR_CANONICAL_HISTORY",reason="H1/H2 and canonical Q1.5-A historical evidence must remain unchanged")
        elif path.endswith((".c",".h",".inc")) and path.startswith("Tests/"):
            row.update(decision="KEEP_ASSERTION_FIXTURE",reason="Frozen original assertions/data are still inputs to new adapters or independent controls")
        elif category=="local_untracked_output":
            row.update(decision="KEEP_LOCAL_NOT_FRESHLY_BOUND",reason="Historical size index is not a fresh content/ownership/worktree proof; no cleanup qualification")
    for group in manifest["tracked_groups"]:
        for row in group.get("files",[]):add(row["path"],group["id"],dict(trace_commit=group["trace_commit"],sha256=row["sha256"],bytes=row["bytes"]))
        for path in group.get("paths",[]):add(path,group["id"],dict(trace_commit=group["trace_commit"],content_hash_status="PATH_ONLY_P0_PROTECTED_INVENTORY_NOT_CLEANUP_PROOF"))
    for row in manifest["migration_assets"]:add(row["path"],"migration_asset",dict(trace_commit=row["revision"],sha256=row["sha256"]))
    for row in manifest["local_groups"]:add(row["path"],"local_untracked_output",dict(historical_file_count=row["file_count"],content_hash_status=row["content_hash_status"],trace_commits=row["source_trace_commits"]))
    result=dict(schema_version=1,status="NON_DESTRUCTIVE_RECOMMENDATIONS_ONLY",all_deletion_false=True,all_retired_false=True,
                reasons=["Original historical FAIL/ERROR/TIMEOUT and unsupported old O2 remain","Reference-only/archived observations are not FULL_PASS","Independent approval and active ownership checks are still required"],paths=sorted(entries.values(),key=lambda r:r["path"].encode()))
    write_new(output/"P5_HistoryUsb_PathRecommendations.json",result)
    return result


def build_closure(repo,history,usb,output,*,legacy_history=None,legacy_usb=None):
    """只读取封存包与冻结 Git；所有报告写入新的独立输出目录。"""
    repo=Path(repo).resolve();output=Path(output).resolve();output.mkdir(parents=True,exist_ok=False)
    roots={"history":Path(history).resolve(),"usb":Path(usb).resolve()};verified={}
    for name,root in roots.items():
        verified[name]=verify(root)
        if verified[name]["manifest_sha256"]!=EXPECTED[name]:raise IntegrityError("wrong typed acceptance batch; earlier runtime-only package is not accepted")
    fresh_roots={"history":Path(legacy_history).resolve() if legacy_history else None,"usb":Path(legacy_usb).resolve() if legacy_usb else None};fresh_info={}
    for name,root in fresh_roots.items():
        if root:
            fresh_info[name]=verify(root)
            fresh_info[name]["summary"]=json.loads((root/("results/p4-"+name+"-reference.json")).read_bytes())
    preservation=_preservation(repo,roots);rows=[];proofs={}
    for name,root in roots.items():
        result=json.loads((root/("results/p3-"+name+".json")).read_bytes())
        for cell in result["rows"]:
            component=cell["component"];variant=cell["variant"];opt=cell["optimization"];profile=cell["profile"]
            archive,binding,archive_all=_archive(repo,component,variant,opt,profile)
            fresh,missing=_fresh(fresh_roots[name],component,variant,opt,profile,name)
            for case in cell["results"]:
                validate_record("case_spec",case["case_spec"]);index,old=_old_row(component,archive,case)
                refs=[]
                for source in case["case_spec"]["assertion_sources"]:
                    key=structural_digest("tir.p4-source-proof",dict(source_path=source["source_path"],sha256=source["sha256"]))
                    if key not in proofs:
                        if source["revision"].startswith("content-sha256:"):
                            actual_fixture=repo/source["source_path"]
                            if not actual_fixture.is_file() or raw_sha256(actual_fixture)!=source["sha256"]:raise IntegrityError("migrated assertion bytes differ from frozen typed source")
                            proofs[key]=dict(source_path=source["source_path"],published_sha256=source["sha256"],kind="MIGRATED_ASSERTIONS_WITH_DECLARED_AST_PROOF",artifact_ref=source["artifact_ref"],new_run=name)
                        else:
                            raw=_git(repo,"show",source["revision"]+":"+source["source_path"]);current=_git(repo,"show",FROZEN+":"+source["source_path"])
                            if hashlib.sha256(raw).hexdigest()!=source["sha256"] or hashlib.sha256(current).hexdigest()!=source["sha256"]:raise IntegrityError("original assertion bytes differ from frozen/current test source")
                            proofs[key]=dict(source_path=source["source_path"],original_revision=source["revision"],frozen_driver_revision=FROZEN,sha256=source["sha256"],whole_bytes_equal=True,artifact_ref=source["artifact_ref"],new_run=name)
                    refs.append(key)
                fresh_row=None;fresh_binding=None;fresh_equal=None
                if fresh:
                    fi,fresh_row=_old_row(component,fresh[0],case);fresh_binding={**fresh[1],"row_index":fi};fresh_equal=_native_equal(component,fresh_row,case.get("observations"))
                old_status=_status(old);new_status=case["status"]
                reason="Unsupported unmodified old O2 entry: new O2 is an extension, not original coverage" if component in {"sdram","dcmi"} and opt=="O2" else "Original failure has no terminal/assertion origin proof; new bounded execution is TIMEOUT" if component=="fifo" and new_status=="TIMEOUT" else "Historical non-execution/compile/link blockage retained" if new_status=="NOT_RUN" else "Matching native observed outcome; full input equivalence still requires independent review"
                row=dict(mapping_id=structural_digest("tir.p4-history-mapping",dict(suite=case["suite_id"],profile=profile,variant=variant,optimization=opt,case_id=case["case_id"])),suite_id=case["suite_id"],profile=profile,variant=variant,optimization=opt,native_case_id=case["native_case_id"],case_id=case["case_id"],display_name=case.get("display_name",case["case_id"]),
                    archived_old=dict(**binding,row_index=index,status=old_status,raw=old,qualification="OBSERVATION_ONLY_NO_COMPLETE_TOOL_PACKAGE_BINDING"),
                    fresh_old=dict(binding=fresh_binding,status=_status(fresh_row) if fresh_row else "NOT_RUN",raw=fresh_row,reason=missing,qualification="TRANSPARENT_CAPTURE_NOT_AUTOMATIC_EQUIVALENCE") if fresh_row else dict(status="NOT_RUN",reason=missing),
                    new=dict(manifest_sha256=verified[name]["manifest_sha256"],attempt_id=case["attempt_id"],status=new_status,lifecycle=case["lifecycle"],cause_stage=case["cause_stage"],case_spec=case["case_spec"],case_record=next(r for r in case["raw_artifact_refs"] if isinstance(r,dict) and r.get("kind")=="CASE_RESULT"),observations=case.get("observations")),
                    source_proof_ids=refs,ast_preservation=preservation[component],archived_status_equal=old_status==new_status,archived_native_shared_fields_equal=_native_equal(component,old,case.get("observations")),fresh_native_shared_fields_equal=fresh_equal,
                    result="NOT_VERIFIED",full_pass=False,explanation=reason)
                rows.append(row)
    if len(rows)!=1020 or len({r["mapping_id"] for r in rows})!=1020:raise IntegrityError("incomplete or duplicate 1020-case mapping")
    summary=dict(status="NOT_VERIFIED",scope="PER_CASE_SOURCE_ASSERTION_AND_OBSERVATION_CLOSURE_NOT_FULL_PASS",cases=len(rows),new_counts=dict(Counter(r["new"]["status"] for r in rows)),archived_status_differences=sum(not r["archived_status_equal"] for r in rows),
        fresh_references=fresh_info,typed_packages=verified,typed_package_roots={k:str(v) for k,v in roots.items()},fresh_reference_roots={k:str(v) if v else None for k,v in fresh_roots.items()},
        declared_adapter_differences=["New toolchain emits dependence/map diagnostics absent from original commands","FIFO original generated wrapper uses absolute include; new wrapper uses bare include with an explicit fixture search directory","FIFO original candidate adds QSPI HAL preinclude from its Keil options; new history uses common frozen-main include configuration","Legacy DCMI/SDRAM O2 is unsupported; archived derived replay is not original native O2 coverage"],
        original_assertions_preserved=True,deletion_authorized=False,hardware="NOT_RUN")
    write_new(output/"P4_HistoryUsb_PerCaseMapping.json",dict(schema_version=1,summary=summary,source_proofs=proofs,rows=rows))
    retirement=_retirement(repo,output)
    lines=["# P4 History / USB 逐例对照","", "本报告只确认绑定、原断言保留及原生观察；没有将缺少工具/包身份的旧归档计入 FULL_PASS。", "", "SDRAM/DCMI 原入口只支持固定 O0。旧归档 O2 派生重放仅作为历史观察；本轮旧 O2 明确 NOT_RUN。FIFO O0 case 5 保留旧 false/FAIL 与新有界 TIMEOUT 的区别。", "", "|Suite|Profile|Side|Opt|Native ID|旧归档|新严格|旧新原生共有字段|结论|", "|---|---|---|---|---|---|---|---|---|"]
    for r in rows:lines.append("|"+"|".join(str(v).replace("|","\\|") for v in (r["suite_id"],r["profile"],r["variant"],r["optimization"],r["case_id"],r["archived_old"]["status"],r["new"]["status"],r["archived_native_shared_fields_equal"],r["result"]))+"|")
    lines += ["", "逐项 raw、源 SHA、AST、fresh 控制记录和异常原因均在 JSON 中，不以总数相同代替逐例证明。", "", f"P5 路径建议共 {len(retirement['paths'])} 项，全部 deleted=false / retired=false；未通过独立等价与所有权审核的对象保持 KEEP。"]
    with (output/"P4_HistoryUsb_Closure.md").open("x",encoding="utf-8") as stream:stream.write("\n".join(lines)+"\n")
    write_new(output/"sha256.json",{p.name:raw_sha256(p) for p in sorted(output.iterdir()) if p.is_file()})
    return summary
