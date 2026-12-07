"""透明旧入口的临时 include 超集取证；不改命令、返回值或原源码。"""
import hashlib
import json
import os
from pathlib import Path
import sys
import time
import uuid

import legacy_import_observer


def observe(event,args):
    if event!="subprocess.Popen" or not os.environ.get("TIR_LEGACY_HEADER_AUDIT"):return
    row=dict(pid=os.getpid(),monotonic_ns=time.monotonic_ns(),coverage="EXPLICIT_EXTERNAL_INCLUDE_SUPERSET_NOT_ACTUAL_DEPENDENCIES",inputs=[],errors=[])
    try:
        _,argv,cwd,_=args
        if not isinstance(argv,(list,tuple)) or not argv or Path(argv[0]).name.lower()!="armcc.exe":return
        argv=list(map(str,argv));row["argv"]=argv
        roots=[Path(p).resolve() for p in json.loads(os.environ["TIR_LEGACY_CONTROL_ROOTS"])]
        base=Path(cwd or os.getcwd());output=Path(os.environ["TIR_LEGACY_HEADER_AUDIT"]);blobs=output/"blobs";blobs.mkdir(exist_ok=True)
        candidates=[]
        for i,value in enumerate(argv):
            if value in {"-I","--preinclude"} and i+1<len(argv):candidates.append(argv[i+1])
            elif value.startswith("-I") and len(value)>2:candidates.append(value[2:])
        for name in candidates:
            path=(base/name).resolve()
            if any(path.is_relative_to(root) for root in roots):continue
            selected=sorted(p for p in path.rglob("*") if p.is_file() and p.suffix.lower() in {".h",".inc"}) if path.is_dir() else [path] if path.is_file() else []
            for file in selected:
                raw=file.read_bytes();digest=hashlib.sha256(raw).hexdigest();target=blobs/digest
                if target.exists():
                    if target.read_bytes()!=raw:raise ValueError("temporary header content collision")
                else:
                    with target.open("xb") as stream:stream.write(raw)
                row["inputs"].append(dict(original_path=str(file),sha256=digest,bytes=len(raw),snapshot_path=str(target)))
    except BaseException as exc:row["errors"].append(type(exc).__name__+": "+str(exc))
    try:
        output=Path(os.environ["TIR_LEGACY_HEADER_AUDIT"])
        with (output/(uuid.uuid4().hex+".json")).open("xb") as stream:stream.write(json.dumps(row,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode("utf-8")+b"\n")
    except BaseException:pass


sys.addaudithook(observe)
