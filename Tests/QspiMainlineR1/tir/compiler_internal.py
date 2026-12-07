"""核对编译器内部工具的真实来源图，不把它们重复登记为工程单元。"""
from collections import Counter
import ntpath


def _path(value, cwd=""):
    value=str(value or "").strip('"')
    return ntpath.normcase(ntpath.normpath(value if ntpath.isabs(value) else ntpath.join(cwd,value)))


def _artifact(value):
    return (value.get("artifact_ref"),value.get("sha256"),value.get("bytes"))


def validate_compiler_internal(records, index, frozen_attempts):
    """语法之外必须证明父编译、子进程、临时字节及最终对象全部闭合。"""
    errors=[]
    helpers=[r for r in records if r.get("kind")=="COMPILER_INTERNAL"]
    by_parent={}
    def fail(record,message):errors.append(str(record.get("record_id"))+": "+message)
    def same(record,other):
        return all(record.get(key)==other.get(key) for key in ("attempt_id","cell_id","input_set_id"))
    for helper in helpers:
        from .model import validate_record
        try:validate_record("compiler_internal_record",helper)
        except ValueError as error:
            fail(helper,"内部工具结构无效: "+str(error));continue
        parent=index.get(helper.get("parent_compile_record_id"))
        process=index.get(helper.get("process_id"))
        parent_process=index.get(helper.get("parent_compile_process_id"))
        if not parent or parent.get("kind")!="COMPILE":
            fail(helper,"内部工具缺少所属 CompileRecord");continue
        by_parent.setdefault(parent["record_id"],[]).append(helper)
        if not same(helper,parent):fail(helper,"内部工具跨 Attempt/Cell/输入关联父编译")
        if any(key in helper for key in ("expected_unit_id","expected_link_id")):
            fail(helper,"内部工具不能冒充额外 ExpectedUnit/ExpectedLink")
        unit=helper.get("owner_expected_unit_id")
        if unit!=parent.get("expected_unit_id"):fail(helper,"内部工具 ExpectedUnit 所有权失配")
        frozen=(frozen_attempts or {}).get(helper.get("attempt_id"),{})
        definition=next((u for u in frozen.get("expected_units",[]) if u.get("unit_id")==unit),None)
        if not definition or definition.get("kind") not in {"COMPILE","INTERNAL"}:
            fail(helper,"内部工具未绑定冻结的所属编译单元")
        if helper.get("parent_compile_process_id")!=parent.get("process_id"):
            fail(helper,"内部工具父编译进程失配")
        if not process or process.get("role")!="COMPILER_INTERNAL" or not same(helper,process):
            fail(helper,"内部工具缺少同事务真实子进程");continue
        if not parent_process or parent_process.get("role")!="COMPILE" or not same(helper,parent_process):
            fail(helper,"内部工具缺少同事务真实父编译进程");continue
        ancestor=process;visited=set()
        while ancestor and ancestor.get("process_id") not in visited and ancestor.get("process_id")!=parent_process.get("process_id"):
            visited.add(ancestor.get("process_id"));ancestor=index.get(ancestor.get("parent_process_id"))
        if not ancestor or ancestor.get("process_id")!=parent_process.get("process_id"):
            fail(helper,"实际子进程祖先链没有所属编译器")
        if (process.get("argv")!=helper.get("argv") or _path(process.get("cwd"))!=_path(helper.get("cwd_raw"))
                or process.get("executable_sha256")!=helper.get("executable",{}).get("sha256")
                or process.get("exit_code")!=helper.get("exit_code")
                or process.get("termination_reason")!=helper.get("termination_reason")):
            fail(helper,"内部工具与真实命令/工具字节/退出记录失配")
        if helper.get("status")=="SUCCEEDED" and (helper.get("exit_code")!=0 or helper.get("validation_status")!="VALID"
                or process.get("status")!="SUCCEEDED" or process.get("validation_status")!="VALID"
                or not helper.get("output_artifacts")):
            fail(helper,"内部工具成功状态缺少有效进程或输出")
        expected_streams=[process.get("stdout_artifact",{}),process.get("stderr_artifact",{})]
        if any(not isinstance(stream,dict) for stream in expected_streams):
            fail(helper,"内部工具真实标准流结构缺失");expected_streams=[{},{}]
        if Counter(_artifact(a) for a in helper.get("diagnostics_artifacts",[]))!=Counter(_artifact(a) for a in expected_streams):
            fail(helper,"内部工具诊断未逐项绑定真实标准流")
        effective=helper.get("effective_argv",[])
        if effective!=helper.get("argv"):
            fail(helper,"内部工具展开参数尚未绑定响应文件展开证明")
        clocks=[parent_process.get("monotonic_started"),parent_process.get("monotonic_elapsed"),
                process.get("monotonic_started"),process.get("monotonic_elapsed")]
        if (any(type(value) is not int or value<0 for value in clocks)
                or clocks[2]<clocks[0] or clocks[2]+clocks[3]>clocks[0]+clocks[1]):
            fail(helper,"内部工具时间不在所属编译进程范围内")
        if (helper.get("operation")=="PARTIAL_LINK")!=("--partial" in effective):
            fail(helper,"内部操作类型与真实参数不一致")
        executable=ntpath.basename(str(helper.get("executable",{}).get("physical_path","")).replace("/","\\")).lower()
        if executable!=("armlink.exe" if helper.get("operation")=="PARTIAL_LINK" else "armasm.exe"):
            fail(helper,"内部操作使用了错误工具")
        inputs=helper.get("ordered_inputs",[])
        declared=[_path(i.get("observed_path"),helper.get("cwd_raw","")) for i in inputs]
        positions=[];skip=False
        for token in effective[1:]:
            if skip:skip=False;continue
            if token in {"-o","--output","--list","--cpu","--fpu","--apcs","--pd"}:skip=True;continue
            if token.startswith("-"):continue
            normalized=_path(token,helper.get("cwd_raw",""))
            if normalized in declared or ntpath.isabs(token) or any(c in token for c in ("/","\\")) or ntpath.splitext(token)[1].lower() in {".o",".obj",".s",".a",".lib"}:
                positions.append(normalized)
        if positions!=declared:fail(helper,"内部工具有遗漏或重排的实际输入")
        requested_outputs=[]
        for i,token in enumerate(effective):
            if token in {"-o","--output","--list"} and i+1<len(effective):requested_outputs.append(_path(effective[i+1],helper.get("cwd_raw","")))
            elif token.startswith(("--output=","--list=")):requested_outputs.append(_path(token.split("=",1)[1],helper.get("cwd_raw","")))
        for output in helper.get("output_artifacts",[]):
            if output.get("producer_process_id")!=helper.get("process_id"):
                fail(helper,"内部输出未绑定实际生产进程")
            if _path(output.get("observed_path")) not in requested_outputs:
                fail(helper,"内部输出没有对应的实际命令参数")
    for parent_id,owned in by_parent.items():
        parent=index[parent_id];declared=parent.get("compiler_internal_record_ids",[])
        if (not isinstance(declared,list) or any(not isinstance(identity,str) for identity in declared)
                or len(set(declared))!=len(declared) or set(declared)!={r["record_id"] for r in owned}):
            fail(parent,"父编译内部记录清单不完整或重复");continue
        ordered=[index[identity] for identity in declared]
        if parent.get("compiler_internal_process_ids")!=[r.get("process_id") for r in ordered]:
            fail(parent,"父编译内部进程顺序不闭合")
        previous=[];started=[]
        for helper in ordered:
            process=index.get(helper.get("process_id"),{});started.append(process.get("monotonic_started"))
            for item in helper.get("ordered_inputs",[]):
                if item.get("provenance")=="PRIOR_COMPILER_INTERNAL_OUTPUT":
                    producer=next((r for r in previous if r.get("record_id")==item.get("producer_record_id")),None)
                    if not producer or not any(_artifact(o)==_artifact(item) and _path(o.get("observed_path"))==_path(item.get("observed_path")) for o in producer.get("output_artifacts",[])):
                        fail(helper,"内部输入没有同编译先行生产者原字节")
                elif item.get("provenance")=="OBSERVED_GENERATED_INPUT_DURING_PARENT_COMPILATION":
                    if item.get("generated_by_compile_process_id")!=parent.get("process_id") or "producer_record_id" in item:
                        fail(helper,"父编译生成输入来源失配")
                else:fail(helper,"内部输入缺少已声明来源")
            previous.append(helper)
        if any(type(value) is not int for value in started) or started!=sorted(started):
            fail(parent,"内部工具顺序没有真实进程时间证据")
        if parent.get("status")=="SUCCEEDED":
            completed=parent.get("completed_object_observation",{})
            outputs=[o for o in parent.get("output_artifacts",[]) if o.get("role")=="object"]
            if not completed or not outputs or not any(_artifact(completed)==_artifact(o) for o in outputs):
                fail(parent,"父编译完成对象没有独立原字节观察")
            partials=[r for r in ordered if r.get("operation")=="PARTIAL_LINK"]
            if partials:
                matched=[o for r in partials for o in r.get("output_artifacts",[]) if _path(o.get("observed_path"))==_path(completed.get("observed_path"))]
                if not matched or _artifact(matched[-1])!=_artifact(completed):
                    fail(parent,"最后内部部分链接与完成对象不一致")
    for parent in records:
        if parent.get("kind")=="COMPILE" and parent.get("compiler_internal_record_ids") and parent.get("record_id") not in by_parent:
            fail(parent,"父编译声明的内部工具记录缺失")
    return errors
