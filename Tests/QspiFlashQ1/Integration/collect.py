"""Collect this integration run into a new evidence tree, preserving Q1.5-A evidence."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile
from build import ROOT

work=Path(sys.argv[1]).resolve()
evidence=ROOT/'Tests/QspiFlashQ1/Integration/evidence_mainline_r1'
evidence.mkdir(exist_ok=False)
def copy(source,destination):
    target=evidence/destination
    target.parent.mkdir(parents=True,exist_ok=True)
    shutil.copyfile(source,target)
def text_tree(source,destination):
    for p in source.rglob('*'):
        if p.is_file() and p.suffix in ('.json','.log','.uvprojx'):
            copy(p,destination/p.relative_to(source))

for name in ('build01','build02','mock01','audit02','bsp_O0','bsp_O2','v3_01','v3_history02','history01'):
    for p in (work/name).glob('*'):
        if p.is_file() and p.suffix in ('.json','.log'):copy(p,Path(name)/p.name)
for name in ('build01','build02'):
    for folder in (work/name).iterdir():
        if folder.is_dir() and not folder.name.endswith('_tree'):
            text_tree(folder,Path(name)/folder.name)
for name in ('bsp_O0','bsp_O2'):
    text_tree(work/name/'tree/output/QspiFlashQ1',Path(name)/'results')
    copy(work/name/'tree/legacy_path_adaptation.json',Path(name)/'legacy_path_adaptation.json')
for name in ('v3_01','v3_history02'):
    for folder in (work/name).iterdir():
        if folder.is_dir() and folder.name not in ('tree','historical_tree'):
            text_tree(folder,Path(name)/folder.name)
    for folder in ('tree','historical_tree'):
        p=work/name/folder/'history_profile_relocation.json'
        if p.exists():copy(p,Path(name)/folder/'history_profile_relocation.json')
for p in (work/'history01').glob('*/results.json'):copy(p,Path('history01')/p.parent.name/p.name)
text_tree(work/'build01/baseline_v3_product',Path('baseline_v3_product'))
text_tree(work/'baseline_history_result',Path('baseline_history_result'))
for p in work.glob('baseline_history*'):
    if p.is_file() and p.suffix in ('.json','.log'):copy(p,Path(p.name))

sources={}
for folder in ('CM7/BSP/QSPI','Tests/QspiFlashQ1/Integration'):
    for p in (ROOT/folder).iterdir():
        if p.is_file():sources[p.relative_to(ROOT).as_posix()]=hashlib.sha256(p.read_bytes()).hexdigest()
sources['MDK-ARM/h7_mac.uvprojx']=hashlib.sha256((ROOT/'MDK-ARM/h7_mac.uvprojx').read_bytes()).hexdigest()
(evidence/'delivered_sources.json').write_text(json.dumps(sources,indent=2)+'\n')
manifest={p.relative_to(evidence).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
          for p in evidence.rglob('*') if p.is_file()}
(evidence/'sha256.json').write_text(json.dumps(manifest,indent=2)+'\n')
package=work/'qspi_mainline_r1_candidate01.zip'
with zipfile.ZipFile(package,'w',compression=zipfile.ZIP_DEFLATED) as z:
    for name in ('isolated_test','candidate_cm4'):
        for p in (work/'build02'/name).iterdir():
            if p.suffix in ('.axf','.hex','.map','.htm'):z.write(p,name+'/'+p.name)
    z.write(work/'build02/image_manifest.json','image_manifest.json')
    z.writestr('DOWNLOAD_NOT_AUTHORIZED.txt','SOFTWARE_REVIEW_READY only. Hardware NOT_RUN. Separate download review is required.\n')
print(json.dumps(dict(text_files=len(manifest),package=str(package),sha256=hashlib.sha256(package.read_bytes()).hexdigest()),indent=2))
