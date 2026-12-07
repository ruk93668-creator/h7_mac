"""实际输入与逐例结果的可复核比较清单；不放宽输入兼容条件。"""
from pathlib import Path

from ..hashes import IntegrityError,canonical_bytes,raw_sha256


def bind_inputs(tools,folder,rows,*,assertions,runner_sources,source_root,configuration,extra_assertions=(),linked=None,runtime_ref=None):
    """所有非产品输入必须原字节一致；实际配置差异由比较器明确阻断。"""
    folder=Path(folder);root=tools.root;files=[];used_paths=set();used_logical=set()
    def bind(path,logical,role):
        if logical in used_logical:raise IntegrityError("duplicate comparison input alias")
        bound=tools._bind(path,"comparison_input");ref=bound["artifact_ref"]
        if ref in used_paths:
            alias=folder/"comparison_aliases"/f"{len(files):05d}.bin";alias.parent.mkdir(exist_ok=True)
            with alias.open("xb") as stream:stream.write(Path(path).read_bytes())
            if raw_sha256(alias)!=bound["sha256"]:raise IntegrityError("comparison alias copy changed")
            ref=alias.relative_to(root).as_posix()
        used_paths.add(ref);used_logical.add(logical)
        files.append(dict(path=ref,logical_path=logical,role=role,bytes=bound["bytes"],sha256=bound["sha256"]))
    for i,(path,logical) in enumerate(assertions):bind(path,logical,"TEST" if i==0 else "ASSERTION")
    for path,logical in extra_assertions:bind(path,logical,"ASSERTION")
    for binding in runner_sources:
        source=Path(source_root)/binding["path"]
        if raw_sha256(source)!=binding["sha256"]:raise IntegrityError("comparison Runner source changed")
        bind(source,"adapters/"+binding["path"],"ADAPTER")
    for name,path in tools.tools.items():bind(Path(path),"tools/"+name+".exe","TOOL")
    for library in linked.get("resolved_libraries",[]) if linked else []:
        path=Path(library.get("physical_path",library.get("path","")))
        if path.is_file():bind(path,"tools/libraries/"+library["sha256"]+"/"+path.name,"TOOL")
    if runtime_ref is None:raise IntegrityError("comparison requires bound worker runtime inputs")
    from ..runtime_inputs import comparison_files
    for row in comparison_files(runtime_ref):
        if row["path"] in used_paths or row["logical_path"] in used_logical:raise IntegrityError("duplicate runtime comparison input")
        used_paths.add(row["path"]);used_logical.add(row["logical_path"]);files.append(row)
    config=folder/"comparison_configuration.json"
    with config.open("xb") as stream:stream.write(canonical_bytes(configuration)+b"\n")
    bind(config,"tests/configuration.json","CONFIG")
    manifest=folder/"comparison_inputs.json"
    with manifest.open("xb") as stream:
        stream.write(canonical_bytes(dict(schema_version=1,files=files,cases=[{k:r[k] for k in ("suite_id","profile","case_id","optimization","source_binding")} for r in rows]))+b"\n")
    return dict(root=str(root),manifest=dict(artifact_ref=manifest.relative_to(root).as_posix(),sha256=raw_sha256(manifest)))
