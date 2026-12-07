"""独立核对冻结配置与真实原生编译参数；不调用 Adapter 或编译器。"""
from __future__ import annotations

import ntpath
import re
import sys
from pathlib import Path

from .hashes import IntegrityError,canonical_bytes,raw_sha256,resolve_inside,strict_loads,structural_digest


def _path(value):return ntpath.normcase(ntpath.normpath(str(value).replace("/","\\")))


def _unique_source(configuration,prepared,actual):
    bindings,physical=configuration['sources'],prepared['sources']
    if len(bindings)!=len(physical):raise IntegrityError('declared logical/physical source lists differ in length')
    candidates=[(binding,path) for binding,path in zip(bindings,physical) if _path(path)==_path(actual)]
    if len(candidates)!=1:raise IntegrityError('actual compile source does not have one unique frozen source binding')
    return candidates


def _logical(value,roots):
    text=str(value)
    if not ntpath.isabs(text):return text
    for prefix,root in sorted(roots,key=lambda pair:-len(str(pair[1]))):
        normalized=_path(text);base=_path(root)
        if normalized==base or normalized.startswith(base.rstrip("\\")+"\\"):
            return prefix+"/"+ntpath.relpath(text,str(root)).replace("\\","/")
    raise IntegrityError("absolute compiler input is outside declared frozen roots: "+text)


def audit_unit(spec,prepared,unit,record,process,*,prepared_file):
    """逐项比较完整 flag 顺序，并从同一规范域重算实际配置摘要。"""
    errors=[];missing=[];configuration=spec.get("configuration",{})
    result={"record_id":record.get("record_id"),"expected_unit_id":unit.get("unit_id"),
            "cell_id":record.get("cell_id"),"scope":"NATIVE_EXPLICIT_ARGV_AND_CONFIG_DIGEST_ONLY",
            "compile_status":record.get("status"),"expected_config_digest":unit.get("effective_config_digest")}
    try:
        if configuration!=prepared.get("configuration"):raise IntegrityError("BuildSpec configuration differs from frozen prepared.json")
        for key in ("attempt_id","cell_id","input_set_id"):
            if record.get(key)!=process.get(key):raise IntegrityError("actual process ownership mismatch: "+key)
        if process.get("role")!="COMPILE" or type(process.get("pid")) is not int or process["pid"]<=0:
            raise IntegrityError("no actual compiler process identity was observed")
        if process.get("validation_status")!="VALID" or record.get("validation_status")!="VALID":
            raise IntegrityError("actual compiler process/record validation is incomplete")
        if record.get("expected_unit_id")!=unit.get("unit_id"):raise IntegrityError("CompileRecord is not this ExpectedUnit")
        argv=record.get("argv_raw",record.get("argv"))
        if argv!=record.get("argv") or argv!=process.get("argv"):raise IntegrityError("CompileRecord argv is not actual ProcessRecord argv")
        if record.get("effective_argv",argv)!=argv:raise IntegrityError("native explicit compile unexpectedly uses expanded arguments")
        if (re.fullmatch(r"[0-9a-f]{64}",str(record.get("compiler_sha256"))) is None
                or process.get("executable_sha256")!=record.get("compiler_sha256")):
            raise IntegrityError("actual compiler executable hash mismatch")
        if not isinstance(argv,list) or len(argv)<7 or argv[-4]!="-c" or argv[-2]!="-o" or not argv[-5].startswith("--depend="):
            raise IntegrityError("actual compile does not match the declared explicit native tail")
        optimization=configuration.get("optimization")
        if optimization not in {"O0","O2"} or argv[-6]!="-"+optimization:raise IntegrityError("actual optimization differs from frozen configuration")
        if _path(argv[-5].split("=",1)[1])!=_path(argv[-1]+".d"):raise IntegrityError("dependency output does not belong to this object")
        source=record.get("translation_unit",{})
        if _path(argv[-3])!=_path(source.get("physical_path")):raise IntegrityError("actual -c source is not the recorded translation unit")
        if any(source.get(k)!=unit.get("source",{}).get(k) for k in ("logical_path","sha256")):
            raise IntegrityError("ExpectedUnit source is not actual source")
        for output in record.get("output_artifacts",[]):
            if output.get("role")=="object" and _path(output.get("physical_path"))!=_path(argv[-1]):
                raise IntegrityError("actual -o is not the captured object")
        actual_flags=argv[1:-6];cell=record.get("cell_id","");roots=[]
        product=prepared.get("product_root") or prepared.get("product_snapshot",{}).get("root")
        if product:roots.append(("product",product))
        if prepared.get("fixture_workspace"):roots.append(("tests/work",prepared["fixture_workspace"]))
        if prepared.get("generated_root"):roots.append(("tests/generated",prepared["generated_root"]))
        roots.append(("generated",str(Path(prepared_file).parent/"generated")))
        observed=[_logical(flag,roots) for flag in actual_flags]
        expected_physical=None;domain=None;payload=None;expected_unit=None
        if cell.startswith("qspi/"):
            domain="tir.qspi-unit-config";expected=configuration["logical_flags"]
            payload={"flags":observed,"optimization":optimization}
            expected_unit=structural_digest("tir.qspi-unit",{"cell_id":cell,"source":prepared["source"],"configuration":configuration})
            expected_physical=prepared["flags"]
        elif cell.startswith("qspi-hal/"):
            domain="tir.qspi-hal-compile-config";expected=configuration["logical_flags"]
            payload={"flags":observed,"optimization":optimization};expected_physical=prepared["flags"]
            for binding,physical in _unique_source(configuration,prepared,argv[-3]):
                candidate=structural_digest("tir.qspi-hal-unit",{"cell_id":cell,"source":binding,"config":configuration})
                if candidate==unit["unit_id"]:
                    expected_unit=candidate
                    if _path(physical)!=_path(argv[-3]):raise IntegrityError("HAL unit mapping points at another source")
        elif cell.startswith("v3/"):
            domain="tir.v3-compile-config"
            for binding,physical in _unique_source(configuration,prepared,argv[-3]):
                candidate=structural_digest("tir.v3-unit",{"cell_id":cell,"source":binding,"configuration":configuration})
                if candidate==unit["unit_id"]:
                    expected_unit=candidate
                    if _path(physical)!=_path(argv[-3]):raise IntegrityError("V3 unit mapping points at another source")
                    file_flags=configuration["per_source"].get("product/"+binding["path"],[])
                    expected=configuration["flags"]+file_flags
                    expected_physical=prepared["flags"]+prepared["per_source_flags"].get(physical,[])
                    base_count=len(configuration["flags"])
                    payload={"optimization":optimization,"flags":observed[:base_count],"file_flags":observed[base_count:]}
        elif cell.startswith("history-"):
            domain="tir.history-unit-config";pipeline=spec["original_pipeline"]
            definitions=[(path,pipeline["flags"],"primary") for path in pipeline["sources"]]
            definitions += [(row["source"],row["flags"],"negative-"+str(i)) for i,row in enumerate(pipeline.get("negative_compiles",[]))]
            for physical,flags,purpose in definitions:
                candidate=structural_digest("tir.history-unit",{"cell_id":cell,"source":_logical(physical,roots),"purpose":purpose,"input_set_id":record["input_set_id"]})
                if candidate==unit["unit_id"]:
                    expected_unit=candidate;expected_physical=flags
                    if _path(physical)!=_path(argv[-3]):raise IntegrityError("history unit mapping points at another source")
                    expected=[_logical(flag,roots) for flag in flags];payload={"flags":observed,"optimization":optimization}
        elif cell.startswith("usb-"):
            domain="tir.usb-unit-config";pipeline=spec["original_pipeline"];expected_physical=pipeline["flags"]
            expected=[_logical(flag,roots) for flag in expected_physical];payload={"flags":observed,"optimization":optimization}
            for logical,physical in zip(pipeline["logical_sources"],pipeline["sources"]):
                candidate=structural_digest("tir.usb-unit",{"cell_id":cell,"source":logical,"input_set_id":record["input_set_id"]})
                if candidate==unit["unit_id"]:
                    expected_unit=candidate
                    if _path(physical)!=_path(argv[-3]):raise IntegrityError("USB unit mapping points at another source")
        else:
            missing.append("No independent native adapter/domain mapping for "+cell)
        if domain:
            if expected_unit!=unit["unit_id"] or payload is None or expected_physical is None:
                raise IntegrityError("frozen unit cannot be reproduced from declared source/configuration mapping")
            if observed!=expected:raise IntegrityError("complete ordered actual flags differ from frozen logical flags")
            if [_logical(flag,roots) for flag in expected_physical]!=observed:
                raise IntegrityError("actual flags differ from frozen prepared physical flags")
            recomputed=structural_digest(domain,payload)
            result.update(domain=domain,actual_flags=actual_flags,actual_logical_flags=observed,
                expected_logical_flags=expected,recomputed_config_digest=recomputed,recomputed_unit_id=expected_unit)
            if recomputed!=unit.get("effective_config_digest"):
                raise IntegrityError("effective_config_digest does not equal actual complete configuration")
    except (ValueError,KeyError,TypeError,AttributeError) as error:errors.append(str(error))
    result.update(status="NEEDS_FIX" if errors else "NOT_VERIFIED" if missing else "PASS",errors=errors,unverified=missing)
    return result


def audit_native_configuration(root,output=None):
    """只读取封存中所需文件；不将本专项替代完整 EvidenceSeal 验证。"""
    sources=[Path(__file__),Path(__file__).with_name("hashes.py"),Path(__file__).with_name("events.py")]
    source_bindings=[{"source_path":"tir/"+path.name,"sha256":raw_sha256(path)} for path in sources]
    python_sha=raw_sha256(sys.executable)
    root=Path(root).resolve(strict=True);manifest=root/"manifest.json";checksum=root/"manifest.sha256"
    if not manifest.is_file() or not checksum.is_file():
        report={"schema_version":1,"status":"NOT_VERIFIED","root":str(root),"reason":"sealed manifest is absent","units":[],"hardware":"NOT_RUN"}
    else:
        expected=checksum.read_text(encoding="ascii").strip()
        if raw_sha256(manifest)!=expected:raise IntegrityError("sealed manifest checksum differs")
        entries={row["path"]:row for row in strict_loads(manifest.read_bytes())["files"]};proof=[];cache={}
        def load(relative):
            if relative not in cache:
                entry=entries[relative];path=resolve_inside(root,relative)
                if path.stat().st_size!=entry["bytes"] or raw_sha256(path)!=entry["sha256"]:raise IntegrityError("selected sealed proof file differs: "+relative)
                cache[relative]=strict_loads(path.read_bytes());proof.append(entry)
            return cache[relative]
        from .events import read_events
        journal=resolve_inside(root,"journal/events.jsonl");entry=entries["journal/events.jsonl"]
        if raw_sha256(journal)!=entry["sha256"]:raise IntegrityError("sealed attempt journal differs")
        proof.append(entry)
        attempts={event["payload"]["attempt_id"]:event["payload"] for event in read_events(journal) if event["kind"]=="attempt_allocated"}
        prepared={}
        for relative in entries:
            if relative.startswith("inputs/") and relative.rsplit("/",1)[-1] in {"prepared.json","diagnostic_prepared.json","runtime_prepared.json"}:
                value=load(relative)
                if value.get("input_set_id"):prepared.setdefault(value["input_set_id"],[]).append((relative,value))
        rows=[];keil=[];checked_specs={}
        for relative in entries:
            if not relative.startswith("records/tools/") or not relative.endswith(".json"):continue
            record=load(relative)
            if record.get("kind")!="COMPILE":continue
            if record.get("build_record_id"):
                keil.append({"record_id":record["record_id"],"status":"NOT_VERIFIED",
                    "reason":"Keil XML inheritance is not independently interpreted by this explicit native-flag audit"});continue
            try:
                attempt=attempts[record["attempt_id"]];reference=attempt["build_spec_ref"];envelope=load(reference)
                if reference not in checked_specs:
                    if envelope.get("domain")!="tir.build-spec" or structural_digest("tir.build-spec",envelope["value"])!=attempt["build_spec_digest"]:
                        raise IntegrityError("frozen BuildSpec digest/domain differs")
                    checked_specs[reference]=attempt['build_spec_digest']
                elif checked_specs[reference]!=attempt['build_spec_digest']:
                    raise IntegrityError('one frozen BuildSpec is claimed by conflicting attempt digests')
                spec=envelope["value"];unit=next(unit for unit in spec["expected_units"] if unit["unit_id"]==record["expected_unit_id"])
                options=prepared.get(record["input_set_id"],[])
                if len(options)!=1:raise IntegrityError("prepared.json identity is absent or ambiguous")
                prepared_file,value=options[0]
                process=load("processes/"+record["process_id"]+"/record.json")
                row=audit_unit(spec,value,unit,record,process,prepared_file=root/prepared_file)
                row["proof_refs"]={"compile":relative,"prepared":prepared_file,"build_spec":reference,"process":"processes/"+record["process_id"]+"/record.json"}
                rows.append(row)
            except (ValueError,KeyError,TypeError,StopIteration) as error:
                rows.append({"record_id":record.get("record_id"),"status":"NOT_VERIFIED","reason":str(error)})
        for entry in proof:
            path=resolve_inside(root,entry["path"])
            if raw_sha256(path)!=entry["sha256"]:raise IntegrityError("selected proof changed during audit")
        report={"schema_version":1,"status":"NEEDS_FIX" if any(row["status"]=="NEEDS_FIX" for row in rows)
            else "NOT_VERIFIED" if not rows or any(row["status"]!="PASS" for row in rows) else "PASS",
            "scope":"SELECTED_SEALED_NATIVE_CONFIG_PROOFS_ONLY; not full file-set/CaseResult/build/hardware acceptance",
            "root":str(root),"manifest_sha256":expected,"units":rows,"keil_semantics_not_verified":keil,
            "proof_files":proof,"hardware":"NOT_RUN"}
    for source,binding in zip(sources,source_bindings):
        if raw_sha256(source)!=binding["sha256"]:raise IntegrityError("configuration auditor source changed during execution")
    if raw_sha256(sys.executable)!=python_sha:raise IntegrityError("configuration audit interpreter changed")
    report.update(auditor_sources=source_bindings,python={"executable_path":sys.executable,"sha256":python_sha,"version":sys.version})
    if output:
        path=Path(output);path.parent.mkdir(parents=True,exist_ok=True)
        with path.open("xb") as stream:stream.write(canonical_bytes(report)+b"\n")
    return report


def audit_keil_configuration(root,output=None):
    """证明 XML 归属和实际进程链；完整 Keil 继承语义明确不在已证明范围。"""
    import xml.etree.ElementTree as ET
    sources=[Path(__file__),Path(__file__).with_name("hashes.py"),Path(__file__).with_name("events.py")]
    source_bindings=[{"source_path":"tir/"+path.name,"sha256":raw_sha256(path)} for path in sources]
    python_sha=raw_sha256(sys.executable)
    root=Path(root).resolve(strict=True)
    manifest=resolve_inside(root,"manifest.json");expected=(root/"manifest.sha256").read_text(encoding="ascii").strip()
    if raw_sha256(manifest)!=expected:raise IntegrityError("sealed Keil manifest differs")
    entries={row["path"]:row for row in strict_loads(manifest.read_bytes())["files"]};proof={};cached={}
    def raw(relative):
        if relative not in cached:
            row=entries[relative];path=resolve_inside(root,relative)
            if path.stat().st_size!=row["bytes"] or raw_sha256(path)!=row["sha256"]:raise IntegrityError("selected Keil proof differs: "+relative)
            cached[relative]=path.read_bytes();proof[relative]=row
        return cached[relative]
    def load(relative):return strict_loads(raw(relative))
    def bound(binding):
        data=raw(binding["artifact_ref"]);entry=entries[binding["artifact_ref"]]
        if entry["sha256"]!=binding["sha256"] or entry["bytes"]!=binding.get("bytes",entry["bytes"]):
            raise IntegrityError("Keil bound artifact differs from sealed manifest")
        return data
    from .events import read_events
    raw("journal/events.jsonl")
    attempts={event["payload"]["attempt_id"]:event["payload"] for event in read_events(root/"journal/events.jsonl") if event["kind"]=="attempt_allocated"}
    builds=[]
    for relative in entries:
        if not relative.startswith("records/keil/") or not relative.endswith(".json"):continue
        build=load(relative);errors=[];unit_rows=[]
        try:
            attempt=attempts[build["attempt_id"]];envelope=load(attempt["build_spec_ref"]);frozen=envelope["value"]
            if structural_digest("tir.build-spec",frozen)!=attempt["build_spec_digest"]:raise IntegrityError("Keil frozen BuildSpec differs")
            plan=frozen.get("prepared",frozen)
            if plan!=build["prepared"]:raise IntegrityError("Keil record prepared plan differs from frozen BuildSpec")
            project=build["project"];project_bytes=bound(project)
            if raw_sha256(resolve_inside(root,project["artifact_ref"]))!=project["sha256"] or project["sha256"]!=plan["project_sha256"]:
                raise IntegrityError("actual project bytes differ from frozen plan")
            document=ET.fromstring(project_bytes)
            target=next(t for t in document.findall("./Targets/Target") if t.findtext("TargetName")==build["target"])
            target_xml=ET.tostring(target.find("./TargetOption")).decode()
            if target_xml!=plan["target_options_xml"]:raise IntegrityError("TargetOption XML is not the frozen target")
            if structural_digest("tir.keil-target-options",target_xml)!=project["target_options_digest"]:
                raise IntegrityError("target-options digest annotation differs from actual XML")
            trace=strict_loads(bound(build["actual_process_trace"]))
            uv4=[row for row in trace.get("processes",[]) if ntpath.basename(str(row.get("executable_path",row.get("argv",[""])[0]))).lower()=="uv4.exe"]
            command=build["invocation"]["argv_raw"]
            if len(uv4)!=1 or uv4[0].get("argv")!=command:raise IntegrityError("actual UV4 root command is absent/ambiguous or differs")
            if "-t" not in command or command[command.index("-t")+1]!=build["target"]:raise IntegrityError("actual UV4 target differs")
            project_args=[command[i+1] for i,arg in enumerate(command[:-1]) if arg in {"-b","-r"}]
            if len(project_args)!=1 or _path(project_args[0])!=_path(plan["project"]):raise IntegrityError("actual UV4 project differs")
            groups={group.findtext("GroupName"):group for group in target.findall("./Groups/Group")}
            units={unit["unit_id"]:unit for unit in plan["expected_units"]}
            for identifier in [*build["observed_compile_record_ids"],*build["assembly_record_refs"]]:
                record=load("records/tools/"+identifier+".json");unit=units[record["expected_unit_id"]];origin=unit["project_origin"]
                group=groups[origin["group"]]
                file=next(f for f in group.findall("./Files/File") if f.findtext("FilePath")==origin["file_entry"])
                payload={"target":target_xml,"group":ET.tostring(group.find("GroupOption")).decode() if group.find("GroupOption") is not None else None,
                    "file":ET.tostring(file.find("FileOption")).decode() if file.find("FileOption") is not None else None}
                digest=structural_digest("tir.keil-effective-config",payload)
                row_errors=[]
                if digest!=unit["effective_config_digest"] or digest!=record.get("effective_config_digest"):
                    row_errors.append("raw Target/Group/File XML digest differs")
                process=load("processes/"+record["process_id"]+"/record.json")
                if any(process.get(key)!=record.get(key) for key in ("attempt_id","cell_id","input_set_id")) or process.get("argv")!=record.get("argv_raw",record.get("argv")):
                    row_errors.append("actual compiler/assembler process binding differs")
                if process.get("executable_sha256")!=record.get("executable",{}).get("sha256"):
                    row_errors.append("actual compiler/assembler executable differs")
                ancestor=process;visited=set();uv4_found=False
                while ancestor and ancestor.get("process_id") not in visited:
                    visited.add(ancestor.get("process_id"))
                    if ancestor.get("argv")==command and ancestor.get("executable_sha256")==build["uv4"]["sha256"]:
                        uv4_found=True;break
                    identity=ancestor.get("parent_process_id")
                    if not identity:break
                    ancestor=load("processes/"+identity+"/record.json")
                if not uv4_found:row_errors.append("compiler/assembler is not descended from captured frozen-target UV4")
                for response in record.get("response_files",[]):bound(response)
                unit_rows.append({"expected_unit_id":unit["unit_id"],"record_id":identifier,"xml_digest":digest,
                    "xml_and_actual_process_binding":"PASS" if not row_errors else "NEEDS_FIX","errors":row_errors,
                    "raw_argv":record["argv_raw"],"observed_effective_argv":record["effective_argv"],
                    "independent_keil_option_inheritance":"NOT_VERIFIED"})
            for batch in build.get("build_batch_artifacts",[]):bound(batch)
        except (ValueError,KeyError,TypeError,StopIteration,IndexError) as error:errors.append(str(error))
        builds.append({"build_record_id":build.get("record_id"),"target":build.get("target"),"mode":build.get("mode"),
            "status":"NEEDS_FIX" if errors or any(row["errors"] for row in unit_rows) else "NOT_VERIFIED",
            "provenance_binding":"PASS" if not errors and all(not row["errors"] for row in unit_rows) else "NEEDS_FIX",
            "errors":errors,"units":unit_rows,"unverified_fields":["full Target/Group/File compiler-option inheritance and implicit defaults",
                "independent regeneration of every compiler flag from XML","independent semantic interpretation of generated batch/response expansion"],
            "interpretation":"XML digest and observed OS argv provenance are distinct from independent Keil semantic evaluation"})
    for relative,row in proof.items():
        if raw_sha256(resolve_inside(root,relative))!=row["sha256"]:raise IntegrityError("selected Keil proof changed during audit")
    report={"schema_version":1,"status":"NEEDS_FIX" if any(build["status"]=="NEEDS_FIX" for build in builds) else "NOT_VERIFIED",
        "scope":"KEIL_XML_OWNERSHIP_AND_CAPTURED_ARGV_PROVENANCE_ONLY; NOT independent complete option inheritance",
        "root":str(root),"manifest_sha256":expected,"builds":builds,"proof_files":list(proof.values()),"hardware":"NOT_RUN",
        "auditor_sources":source_bindings,"python":{"executable_path":sys.executable,"sha256":python_sha,"version":sys.version}}
    for source,binding in zip(sources,source_bindings):
        if raw_sha256(source)!=binding["sha256"]:raise IntegrityError("Keil configuration auditor source changed during execution")
    if raw_sha256(sys.executable)!=python_sha:raise IntegrityError("Keil audit interpreter changed")
    if output:
        path=Path(output);path.parent.mkdir(parents=True,exist_ok=True)
        with path.open("xb") as stream:stream.write(canonical_bytes(report)+b"\n")
    return report
