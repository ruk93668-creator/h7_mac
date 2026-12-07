"""绑定 Python 解释器及实际仿真包的原字节；绝不以版本号替代文件证据。"""
from __future__ import annotations

import ctypes
import importlib
import json
import os
from pathlib import Path
import platform
import re
import sys

from .hashes import IntegrityError,canonical_bytes,is_reparse_point,raw_sha256,resolve_inside,strict_loads,structural_digest


_DISTRIBUTIONS={"unicorn":"unicorn","elftools":"pyelftools"}


def _files(root,*,ignore_bytecode=True):
    if is_reparse_point(Path(root)):raise IntegrityError("runtime root is a reparse point")
    root=Path(root).resolve(strict=True);result=[]
    for directory,dirs,names in os.walk(root,followlinks=False):
        dirs[:]=sorted(d for d in dirs if not ignore_bytecode or d!="__pycache__")
        for name in dirs:
            if is_reparse_point(Path(directory)/name):raise IntegrityError("runtime directory is a reparse point")
        for name in sorted(names):
            if ignore_bytecode and name.endswith((".pyc",".pyo")):continue
            path=Path(directory)/name
            if is_reparse_point(path) or not path.is_file():raise IntegrityError("runtime input is not an ordinary file")
            result.append(path)
    return sorted(result,key=lambda p:p.relative_to(root).as_posix().encode("utf-8"))


def _python_dlls():
    if os.name!="nt":return []
    kernel=ctypes.WinDLL("kernel32",use_last_error=True)
    kernel.GetModuleHandleW.argtypes=[ctypes.c_wchar_p];kernel.GetModuleHandleW.restype=ctypes.c_void_p
    kernel.GetModuleFileNameW.argtypes=[ctypes.c_void_p,ctypes.c_wchar_p,ctypes.c_uint32];kernel.GetModuleFileNameW.restype=ctypes.c_uint32
    result=[]
    for name in (f"python{sys.version_info.major}{sys.version_info.minor}.dll","python3.dll"):
        handle=kernel.GetModuleHandleW(name)
        if handle:
            text=ctypes.create_unicode_buffer(32768);length=kernel.GetModuleFileNameW(handle,text,len(text))
            if not length or length==len(text):raise IntegrityError("cannot identify loaded Python DLL")
            path=Path(text.value).resolve(strict=True)
            if path not in result:result.append(path)
    if not result:raise IntegrityError("loaded CPython DLL was not identified")
    return result


def _metadata(directory,distribution):
    matches=[]
    for path in directory.glob("*.dist-info/METADATA"):
        text=path.read_text(encoding="utf-8")
        name=re.search(r"^Name: (.+)$",text,re.M);version=re.search(r"^Version: (.+)$",text,re.M)
        if name and name.group(1).strip().lower().replace("-","_")==distribution.lower().replace("-","_"):
            if not version:raise IntegrityError("runtime distribution has no version metadata")
            matches.append((path.parent,version.group(1).strip()))
    if len(matches)!=1:raise IntegrityError("runtime distribution metadata missing or ambiguous")
    return matches[0]


def prepare_runtime(run_root,dependencies,*,packages=("unicorn","elftools")):
    """每 Run 复制一次声明包、发行元数据和解释器文件；不导入目标包。"""
    root=Path(run_root).resolve(strict=True);folder=root/"inputs/runtime";manifest_path=folder/"manifest.json"
    dependencies=[Path(d).resolve(strict=True) for d in dependencies]
    if len(set(dependencies))!=len(dependencies):raise IntegrityError("duplicate runtime dependency root")
    if len(set(packages))!=len(packages) or not set(packages)<=set(_DISTRIBUTIONS):raise IntegrityError("unknown or duplicate runtime package")
    if manifest_path.exists():raise IntegrityError("runtime inputs already prepared; reuse the original reference")
    folder.mkdir(parents=True,exist_ok=False);(folder/"packages").mkdir();records=[];trees=[];package_records=[]
    def copy(path,relative,logical,kind):
        source=Path(path).resolve(strict=True)
        if is_reparse_point(source) or not source.is_file():raise IntegrityError("runtime source is not an ordinary file")
        data=source.read_bytes();target=folder/relative;target.parent.mkdir(parents=True,exist_ok=True)
        with target.open("xb") as stream:stream.write(data)
        digest=raw_sha256(target)
        if digest!=raw_sha256(source):raise IntegrityError("runtime source changed while copying")
        target.chmod(0o444)
        records.append(dict(artifact_ref=target.relative_to(root).as_posix(),logical_path=logical,original_path=str(source),sha256=digest,bytes=len(data),kind=kind))
    executable=Path(sys.executable).resolve(strict=True)
    copy(executable,"host/python.exe","tools/python/python.exe","PYTHON_EXECUTABLE")
    dlls=_python_dlls()
    for path in dlls:copy(path,"host/"+path.name,"tools/python/"+path.name.lower(),"PYTHON_RUNTIME")
    for package in packages:
        matches=[d for d in dependencies if (d/package/"__init__.py").is_file()]
        if len(matches)!=1:raise IntegrityError(f"declared {package} package root missing or ambiguous")
        dependency=matches[0];original=dependency/package;files=_files(original)
        metadata,version=_metadata(dependency,_DISTRIBUTIONS[package])
        for source in files:
            rel=source.relative_to(original).as_posix();copy(source,"packages/"+package+"/"+rel,"tools/python-packages/"+package+"/"+rel,"PACKAGE")
        for source in _files(metadata):
            rel=source.relative_to(metadata).as_posix();copy(source,"packages/"+metadata.name+"/"+rel,"tools/python-distributions/"+_DISTRIBUTIONS[package]+"/"+rel,"DISTRIBUTION_METADATA")
        trees.extend([dict(original_root=str(original),files=[p.relative_to(original).as_posix() for p in files]),dict(original_root=str(metadata),files=[p.relative_to(metadata).as_posix() for p in _files(metadata)])])
        package_records.append(dict(import_name=package,distribution=_DISTRIBUTIONS[package],version=version,original_root=str(original),copied_root="inputs/runtime/packages/"+package))
    identity=dict(python_version=platform.python_version(),host=dict(system=platform.system(),machine=platform.machine()),
                  files=[{k:r[k] for k in ("logical_path","sha256","bytes","kind")} for r in records],
                  packages=[{k:p[k] for k in ("import_name","distribution","version")} for p in package_records])
    manifest=dict(schema_version=1,runtime_id=structural_digest("tir.runtime-inputs",identity),identity=identity,files=records,trees=trees,packages=package_records,
                  python_executable_original=str(executable),dependency_roots=[str(d) for d in dependencies],copy_policy="all declared package and dist-info files, excluding unused bytecode caches; no site fallback")
    with manifest_path.open("xb") as stream:stream.write(canonical_bytes(manifest)+b"\n")
    reference=dict(root=str(root),manifest=dict(artifact_ref=manifest_path.relative_to(root).as_posix(),sha256=raw_sha256(manifest_path)),runtime_id=manifest["runtime_id"],pythonpath=str(folder/"packages"),packages=list(packages))
    verify_runtime(reference)
    return reference


def _read(reference):
    root=Path(reference["root"]).resolve(strict=True);path=resolve_inside(root,reference["manifest"]["artifact_ref"])
    if raw_sha256(path)!=reference["manifest"]["sha256"]:raise IntegrityError("runtime manifest bytes changed")
    manifest=strict_loads(path.read_bytes())
    if manifest.get("schema_version")!=1 or manifest["runtime_id"]!=reference["runtime_id"] or structural_digest("tir.runtime-inputs",manifest["identity"])!=manifest["runtime_id"]:raise IntegrityError("runtime manifest identity mismatch")
    if manifest["identity"]["files"]!=[{k:r[k] for k in ("logical_path","sha256","bytes","kind")} for r in manifest["files"]]:raise IntegrityError("runtime file list does not match identity")
    if manifest["identity"]["packages"]!=[{k:p[k] for k in ("import_name","distribution","version")} for p in manifest["packages"]]:raise IntegrityError("runtime package list does not match identity")
    return root,manifest


def verify_runtime(reference,*,check_original=True):
    """执行前后校验声明源及不可变副本；新增文件也不能静默进入导入搜索路径。"""
    root,manifest=_read(reference)
    expected=set()
    for row in manifest["files"]:
        copy=resolve_inside(root,row["artifact_ref"]);expected.add(copy)
        if copy.stat().st_size!=row["bytes"] or raw_sha256(copy)!=row["sha256"]:raise IntegrityError("frozen runtime file changed")
        if check_original:
            source=Path(row["original_path"])
            if not source.is_file() or is_reparse_point(source) or source.stat().st_size!=row["bytes"] or raw_sha256(source)!=row["sha256"]:raise IntegrityError("outside runtime source changed")
    actual=set(_files(root/"inputs/runtime",ignore_bytecode=False))-{resolve_inside(root,reference["manifest"]["artifact_ref"])}
    if actual!=expected:raise IntegrityError("frozen runtime file set changed")
    if check_original:
        for tree in manifest["trees"]:
            source=Path(tree["original_root"])
            if [p.relative_to(source).as_posix() for p in _files(source)]!=tree["files"]:raise IntegrityError("outside runtime package file set changed")
    return dict(status="PASS",runtime_id=manifest["runtime_id"],files=len(expected))


def worker_environment(reference):
    """供 ProcessManager 显式传入；PYTHONPATH 由调用者加上冻结 Runner 根。"""
    verify_runtime(reference)
    return dict(PYTHONDONTWRITEBYTECODE="1",PYTHONNOUSERSITE="1",TIR_RUNTIME_ROOT=reference["root"],
                TIR_RUNTIME_MANIFEST=reference["manifest"]["artifact_ref"],TIR_RUNTIME_MANIFEST_SHA256=reference["manifest"]["sha256"],TIR_RUNTIME_ID=reference["runtime_id"])


def reference_from_environment():
    keys=("TIR_RUNTIME_ROOT","TIR_RUNTIME_MANIFEST","TIR_RUNTIME_MANIFEST_SHA256","TIR_RUNTIME_ID")
    if any(not os.environ.get(k) for k in keys):raise IntegrityError("worker runtime binding is not declared")
    return dict(root=os.environ[keys[0]],manifest=dict(artifact_ref=os.environ[keys[1]],sha256=os.environ[keys[2]]),runtime_id=os.environ[keys[3]])


def worker_attest(reference=None):
    """实际模块路径/版本与已加载 Unicorn DLL 必须来自声明副本。"""
    reference=reference or reference_from_environment();verify_runtime(reference,check_original=False)
    root,manifest=_read(reference);rows={str(resolve_inside(root,r["artifact_ref"])):r for r in manifest["files"]}
    interpreter=Path(sys.executable).resolve()
    executable=next(r for r in manifest["files"] if r["kind"]=="PYTHON_EXECUTABLE")
    if str(interpreter)!=manifest["python_executable_original"] or raw_sha256(interpreter)!=executable["sha256"]:raise IntegrityError("worker interpreter is not the declared executable")
    modules=[];libraries=[];python_libraries=[]
    declared_dlls={str(Path(r["original_path"]).resolve()):r for r in manifest["files"] if r["kind"]=="PYTHON_RUNTIME"}
    for path in _python_dlls():
        row=declared_dlls.get(str(path))
        if row is None or raw_sha256(path)!=row["sha256"]:raise IntegrityError("worker loaded an undeclared Python DLL")
        python_libraries.append(dict(file=str(path),logical_path=row["logical_path"],sha256=row["sha256"]))
    for package in manifest["packages"]:
        name=package["import_name"];base=resolve_inside(root,package["copied_root"]);module=importlib.import_module(name)
        version=str(getattr(module,"__version__",""))
        if version!=package["version"]:raise IntegrityError("actual imported package version differs from bound distribution")
        for module_name,value in sorted(sys.modules.items()):
            if module_name!=name and not module_name.startswith(name+"."):continue
            path=getattr(value,"__file__",None)
            if not path:continue
            path=Path(path).resolve()
            if not path.is_relative_to(base) or str(path) not in rows:raise IntegrityError("actual module resolved outside its declared package root")
            row=rows[str(path)]
            if raw_sha256(path)!=row["sha256"]:raise IntegrityError("actual imported module bytes differ")
            modules.append(dict(module=module_name,file=str(path),logical_path=row["logical_path"],sha256=row["sha256"],version=version))
        if name=="unicorn":
            native=importlib.import_module("unicorn.unicorn_py3.unicorn").uclib
            path=Path(native._name).resolve(strict=True)
            if not path.is_relative_to(base) or str(path) not in rows or raw_sha256(path)!=rows[str(path)]["sha256"]:raise IntegrityError("Unicorn DLL loaded outside declared package")
            libraries.append(dict(file=str(path),logical_path=rows[str(path)]["logical_path"],sha256=rows[str(path)]["sha256"]))
    verify_runtime(reference,check_original=False)
    return dict(status="PASS",runtime_id=manifest["runtime_id"],python_executable=str(interpreter),python_sha256=executable["sha256"],python_libraries=python_libraries,modules=modules,libraries=libraries)


def comparison_files(reference):
    """稳定逻辑路径 + 封存的原字节；直接加入比较清单的 TOOL 角色。"""
    verify_runtime(reference)
    _,manifest=_read(reference)
    return [dict(path=r["artifact_ref"],logical_path=r["logical_path"],role="TOOL",bytes=r["bytes"],sha256=r["sha256"]) for r in manifest["files"]]
