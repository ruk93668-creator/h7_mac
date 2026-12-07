"""原始断言的类型化位置与发布绑定；逻辑源码位置不冒充实际产物路径。"""
import ast
from copy import deepcopy as _clone
import hashlib
import re

from .hashes import IntegrityError,raw_sha256,resolve_inside,validate_relative_path
from .model import CaseSpec,validate_record


def _line(source,anchor,locator):
    text=source.decode("utf-8-sig")
    if locator=="c-entry":
        pattern=r"(?m)^[ \t]*(?:static[ \t]+)?(?:int|void|unsigned|uint32_t)[ \t]+"+re.escape(anchor)+r"\s*\([^;{]*\)\s*\{"
        matches=list(re.finditer(pattern,text))
        if len(matches)!=1:raise IntegrityError("original C dispatch definition missing or ambiguous")
        return text[:matches[0].start()].count("\n")+1
    tree=ast.parse(text)
    if locator=="python-method":
        matches=[node.lineno for node in ast.walk(tree) if isinstance(node,ast.FunctionDef) and node.name==anchor]
    elif locator=="python-check":
        matches=[]
        for node in ast.walk(tree):
            if not isinstance(node,ast.Call) or not isinstance(node.func,ast.Name) or node.func.id!="check" or not node.args:continue
            arg=node.args[0]
            if isinstance(arg,ast.Constant) and arg.value==anchor:matches.append(node.lineno)
            if isinstance(arg,ast.BinOp) and isinstance(arg.op,ast.Mod) and isinstance(arg.left,ast.Constant) and isinstance(arg.left.value,str):
                pattern=re.escape(arg.left.value).replace("%d",r"\d+")
                if re.fullmatch(pattern,anchor):matches.append(node.lineno)
        for loop in ast.walk(tree):
            if not isinstance(loop,ast.For) or not isinstance(loop.target,ast.Tuple):continue
            if not any(isinstance(n,ast.Name) and n.id=="label" for n in loop.target.elts):continue
            try:labels=[row[0] for row in ast.literal_eval(loop.iter)]
            except (ValueError,TypeError):continue
            if anchor in labels:
                matches.extend(n.lineno for n in ast.walk(loop) if isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id=="check")
    else:raise IntegrityError("unknown CaseSpec source locator")
    if len(set(matches))!=1:raise IntegrityError("original Python assertion location missing or ambiguous")
    return matches[0]


def freeze_case(*,suite_id,case_id,display_name,test_revision,test_path,source,assertion_sources,profile,anchor,locator="c-entry",capabilities=(),terminal_marker):
    """Prepare 时由实际原始源码推导行号和 SHA，先于任何 BuildAttempt。"""
    validate_relative_path(test_path);seen=set();bindings=[]
    for raw in assertion_sources:
        row=dict(raw);path=validate_relative_path(row["source_path"])
        if path in seen:raise IntegrityError("duplicate CaseSpec assertion source")
        seen.add(path)
        if "path" in row or "logical_path" in row or not re.fullmatch("[0-9a-f]{64}",row["sha256"]):raise IntegrityError("CaseSpec source needs source_path and raw SHA only")
        bindings.append(row)
    primary=next((r for r in bindings if r["source_path"]==test_path),None)
    if primary is None or hashlib.sha256(source).hexdigest()!=primary["sha256"]:raise IntegrityError("CaseSpec primary source bytes mismatch")
    spec=CaseSpec(suite_id=suite_id,case_id=str(case_id),display_name=display_name,test_revision=test_revision,test_path=test_path,
        source_line=_line(source,anchor,locator),assertion_sources=bindings,profile=profile,required_capabilities=list(capabilities),expected_terminal_marker=terminal_marker).to_dict()
    validate_record("case_spec",spec)
    return spec


def publish_case(spec,bindings,root):
    """独立拷贝 frozen spec；每项声明都必须闭合到已存在的真实原字节。"""
    validate_record("case_spec",spec);result=_clone(spec)
    for source in result["assertion_sources"]:
        actual=bindings.get(source["source_path"])
        if actual is None:raise IntegrityError("CaseSpec assertion artifact was not published")
        if actual["sha256"]!=source["sha256"]:raise IntegrityError("CaseSpec published source SHA differs from frozen declaration")
        path=resolve_inside(root,actual["artifact_ref"])
        if not path.is_file() or raw_sha256(path)!=source["sha256"]:raise IntegrityError("CaseSpec assertion artifact bytes mismatch")
        source.update(artifact_ref=actual["artifact_ref"],bytes=path.stat().st_size)
    validate_record("case_spec",result)
    return result
