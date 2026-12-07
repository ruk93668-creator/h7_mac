"""只读盘点冻结 PY32 参考，运行明确离线的原测试；不接触设备。"""
from __future__ import annotations

import argparse
from datetime import datetime,timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import uuid
import xml.etree.ElementTree as ET
import zipfile


REFERENCE_SHA='f11cc4ff6943932421dc12fd5f44ce4de0668564'


def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_new(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('x',encoding='utf-8',newline='\n') as stream:json.dump(value,stream,ensure_ascii=False,sort_keys=True,indent=2);stream.write('\n')


def git(root,*args):
    return subprocess.check_output(['git','-c','safe.directory='+str(root),*args],cwd=root)


def inventory(root):
    rows=[]
    for name in git(root,'ls-files','-z').decode('utf-8').split('\0'):
        if not name:continue
        path=root/name;raw=path.read_bytes();codec='BINARY'
        if b'\0' not in raw:
            for encoding in ('utf-8','gb18030'):
                try:raw.decode(encoding);codec=encoding;break
                except UnicodeDecodeError:pass
        rows.append(dict(path=name,bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest(),lines=len(raw.splitlines()),text_encoding=codec))
    return sorted(rows,key=lambda row:row['path'])


def c_tokens(raw):
    # 仅用作注释副本差异提示；不是编译或语义等价证明。
    pattern=rb'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|/\*[\s\S]*?\*/|//[^\r\n]*|[A-Za-z_][A-Za-z_0-9]*|[0-9]+|[^\s]'
    return [token for token in re.findall(pattern,raw) if not token.startswith((b'/*',b'//'))]


def duplicate_workbench(root,rows):
    result=[]
    for row in rows:
        name=row['path']
        if not name.startswith('comment_workbench/') or not name.endswith(('.c','.h')):continue
        canonical=name.removeprefix('comment_workbench/');original=root/canonical
        result.append(dict(workbench_path=name,canonical_path=canonical,canonical_exists=original.is_file(),workbench_sha256=row['sha256'],
            canonical_sha256=sha(original) if original.is_file() else None,
            exact_bytes_equal=(root/name).read_bytes()==original.read_bytes() if original.is_file() else None,
            non_comment_token_stream_equal=c_tokens((root/name).read_bytes())==c_tokens(original.read_bytes()) if original.is_file() else None,
            binding='READ_ONLY_COMMENT_COPY_NEVER_TARGET_INPUT'))
    return result


def project_records(root):
    records=[]
    for target in ET.parse(root/'MDK-ARM/yxj.uvprojx').findall('./Targets/Target'):
        opt=target.find('TargetOption');mem=opt.find('TargetArmAds/ArmAdsMisc/OnChipMemories');groups=[]
        for group in target.findall('./Groups/Group'):
            groups.append(dict(name=group.findtext('GroupName'),include_in_build=group.findtext('GroupOption/CommonProperty/IncludeInBuild'),
                files=[dict(name=f.findtext('FileName'),path=f.findtext('FilePath'),include_in_build=f.findtext('FileOption/CommonProperty/IncludeInBuild')) for f in group.findall('Files/File')]))
        records.append(dict(target=target.findtext('TargetName'),device=opt.findtext('TargetCommonOption/Device'),
            defines=opt.findtext('TargetArmAds/Cads/VariousControls/Define'),include_paths=opt.findtext('TargetArmAds/Cads/VariousControls/IncludePath'),
            output=opt.findtext('TargetCommonOption/OutputDirectory'),output_name=opt.findtext('TargetCommonOption/OutputName'),
            create_hex=opt.findtext('TargetCommonOption/CreateHexFile'),scatter=opt.findtext('TargetArmAds/LDads/ScatterFile'),
            use_memory_layout=opt.findtext('TargetArmAds/LDads/umfTarg'),
            application_rom=dict(start=mem.findtext('OCR_RVCT4/StartAddress'),size=mem.findtext('OCR_RVCT4/Size')),
            ram=dict(start=mem.findtext('OCR_RVCT9/StartAddress'),size=mem.findtext('OCR_RVCT9/Size')),groups=groups))
    return records


def extract_docs(root,out):
    records=[];ns={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
    for path in sorted((root/'Docs').glob('*.docx')):
        with zipfile.ZipFile(path) as package:raw=package.read('word/document.xml')
        xml=ET.fromstring(raw);text='\n'.join(''.join(item.itertext()) for item in xml.findall('.//w:p',ns))+'\n'
        target=out/'documents'/(path.stem+'.txt');target.parent.mkdir(parents=True,exist_ok=True)
        with target.open('x',encoding='utf-8',newline='\n') as stream:stream.write(text)
        records.append(dict(source=path.relative_to(root).as_posix(),source_sha256=sha(path),document_xml_sha256=hashlib.sha256(raw).hexdigest(),
            extracted_text=target.relative_to(out).as_posix(),text_sha256=sha(target),scope='TEXT_ONLY_NOT_LAYOUT_OR_HARDWARE_PROOF'))
    return records


def run_original(root,out,name,argv,cwd,environment,coverage):
    folder=out/'executions'/name;folder.mkdir(parents=True,exist_ok=False)
    executable=Path(argv[0]);started=datetime.now(timezone.utc).isoformat();wall=time.monotonic()
    item=dict(name=name,argv=argv,cwd=str(cwd),started_utc=started,executable_sha256=sha(executable),coverage=coverage,hardware='NOT_RUN')
    write_new(folder/'before.json',item)
    try:
        completed=subprocess.run(argv,cwd=cwd,env=environment,capture_output=True,timeout=300,
            creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        stdout,stderr=completed.stdout,completed.stderr;item.update(exit_code=completed.returncode,status='PASS' if completed.returncode==0 else 'ERROR_OR_TEST_FAIL')
    except subprocess.TimeoutExpired as exc:
        stdout,stderr=exc.stdout or b'',exc.stderr or b'';item.update(exit_code=None,status='TIMEOUT',limitation='Original nested child lifecycle not proven; never counted as PASS')
    (folder/'stdout.bin').write_bytes(stdout);(folder/'stderr.bin').write_bytes(stderr)
    item.update(ended_utc=datetime.now(timezone.utc).isoformat(),elapsed_seconds=round(time.monotonic()-wall,6),
        stdout=dict(path=(folder/'stdout.bin').relative_to(out).as_posix(),bytes=len(stdout),sha256=sha(folder/'stdout.bin')),
        stderr=dict(path=(folder/'stderr.bin').relative_to(out).as_posix(),bytes=len(stderr),sha256=sha(folder/'stderr.bin')))
    write_new(folder/'after.json',item);return item


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--reference',type=Path,required=True);parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--run-safe-original-tests',action='store_true');args=parser.parse_args(argv)
    root=args.reference.resolve(strict=True);output=args.output.resolve()
    if output.is_relative_to(root):raise RuntimeError('Output must not be inside read-only reference')
    revision=git(root,'rev-parse','HEAD').decode().strip()
    if revision!=REFERENCE_SHA:raise RuntimeError('Wrong reference revision')
    if git(root,'status','--short').strip():raise RuntimeError('Reference tree is not clean')
    out=output/(datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:12]);out.mkdir(parents=True,exist_ok=False)
    before=inventory(root);write_new(out/'source_inventory.before.json',dict(revision=revision,files=before))
    write_new(out/'workbench_copies.json',duplicate_workbench(root,before));write_new(out/'keil_targets.json',project_records(root))
    docs=extract_docs(root,out);executions=[]
    env=dict(os.environ,PYTHONDONTWRITEBYTECODE='1',PYTHONIOENCODING='utf-8',PYTHONUTF8='1')
    if args.run_safe_original_tests:
        executions.append(run_original(root,out,'ota_cli_selftest',[sys.executable,'-B',str(root/'roxy_ota_send.py'),'--self-test'],root,env,
            'Original assert-based synthetic protocol/package self-test; no pyserial imported'))
        env['PYTHONPATH']=str(root/'shangweiji')
        executions.append(run_original(root,out,'upper_python_unittest',[sys.executable,'-B','-m','unittest','discover','-s',str(root/'shangweiji/tests'),'-t',str(root/'shangweiji'),'-v'],root/'shangweiji',env,
            'Original Python unittest methods; MemorySerial/ScriptedTransport/temp ZIP; BLE pure analysis may require PySide6'))
        powershell=shutil.which('powershell.exe')
        if powershell:
            for name,script,coverage in [('host_games','run_tests.ps1','Original host App/Service/OLED tests; OTA/boot implementations explicitly excluded'),
                    ('upper_armcc','check_upper_armcc.ps1','Original Cortex-M0+ App/Service compile-only; no boot link or H747 execution')]:
                target=out/'generated'/name
                executions.append(run_original(root,out,name,[powershell,'-NoProfile','-ExecutionPolicy','Bypass','-File',str(root/'Tools'/script),'-OutputDirectory',str(target)],root,env,coverage))
    after=inventory(root);status=git(root,'status','--short').decode('utf-8');unchanged=before==after and not status.strip()
    write_new(out/'source_inventory.after.json',dict(revision=revision,files=after));write_new(out/'reference_status.json',dict(before_clean=True,after=status,original_tracked_bytes_unchanged=unchanged))
    result=dict(status='AUDIT_COMPLETE' if unchanged else 'NEEDS_FIX',reference_revision=revision,tracked_files=len(before),executions=executions,documents=docs,
        audit_script=dict(path=str(Path(__file__).resolve()),sha256=sha(__file__)),python=dict(path=sys.executable,sha256=sha(sys.executable),version=sys.version),
        original_tracked_bytes_unchanged=unchanged,hardware='NOT_RUN',scope='REFERENCE_FACTS_AND_ORIGINAL_OFFLINE_TESTS_NOT_H747_ACCEPTANCE')
    write_new(out/'summary.json',result)
    write_new(out/'sha256.json',{p.relative_to(out).as_posix():sha(p) for p in sorted(out.rglob('*')) if p.is_file()})
    print(json.dumps(dict(run=str(out),status=result['status'],executions=[dict(name=r['name'],status=r['status'],exit_code=r['exit_code']) for r in executions],hardware='NOT_RUN'),ensure_ascii=False))
    return int(not unchanged)


if __name__=='__main__':raise SystemExit(main())
