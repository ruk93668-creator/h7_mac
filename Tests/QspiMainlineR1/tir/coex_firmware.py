"""从封存 COEX/CM4 镜像准备只读验收资料；不下载、不执行门闩。"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import uuid

from .evidence import freeze_build_spec,seal,verify,write_new
from .hashes import IntegrityError,raw_sha256,strict_loads,structural_digest
from .images import parse_hex
from .runner import Runner
from .runtime_inputs import prepare_runtime,verify_runtime
from .toolchain import ArmToolchain


def prepare(coex_root:Path,cm4_root:Path,output:Path):
    request={'scope':'COEX_FIRMWARE_PREPARATION_ONLY','hardware':'NOT_RUN','download_authorized':False}
    runner=Runner.create(output,plan_digest=structural_digest('tir.coex-firmware',request),run_id='A'+uuid.uuid4().hex[:12])
    selected=[]
    try:
        runtime=prepare_runtime(runner.root,[],packages=())
        def copy(source,relative,expected):
            data=Path(source).read_bytes();digest=hashlib.sha256(data).hexdigest()
            if digest!=expected:raise IntegrityError('准备资料的源文件与封存摘要不一致')
            target=runner.root/relative;target.parent.mkdir(parents=True,exist_ok=True)
            with target.open('xb') as stream:stream.write(data)
            if raw_sha256(source)!=digest or raw_sha256(target)!=digest:raise IntegrityError('复制固件资料期间源或副本变化')
            selected.append((Path(source),digest))
            return {'artifact_ref':relative,'logical_path':relative,'sha256':digest,'bytes':len(data)}
        images=[]
        for name,root in (('coex',Path(coex_root).resolve()),('cm4',Path(cm4_root).resolve())):
            checked=verify(root)
            manifest_ref=copy(root/'manifest.json','inputs/'+name+'/source_manifest.json',checked['manifest_sha256'])
            manifest=strict_loads((runner.root/manifest_ref['artifact_ref']).read_bytes());files={row['path']:row['sha256'] for row in manifest['files']}
            paths=list((root/'records/keil').glob('*.json'))
            if len(paths)!=1:raise IntegrityError('固件源没有唯一 Keil 构建记录')
            record_ref=copy(paths[0],'inputs/'+name+'/source_keil_record.json',files[paths[0].relative_to(root).as_posix()])
            record=strict_loads((runner.root/record_ref['artifact_ref']).read_bytes())
            mode='COEX' if name=='coex' else 'CM4'
            if record['mode']!=mode or record['status']!='SUCCEEDED' or record['validation_status']!='VALID' or record['issues'] or record['error_count']!=0 or record['warning_count']!=0:
                raise IntegrityError('不能用未通过的构建准备实板资料')
            assets={}
            for role in ('axf','map','hex'):
                rows=[row for row in record['output_artifacts'] if row.get('role')==role]
                if len(rows)>1 or (role!='hex' and len(rows)!=1):raise IntegrityError('固件产物绑定不唯一')
                if rows:assets[role]=copy(root/rows[0]['artifact_ref'],'inputs/'+name+'/image.'+role,rows[0]['sha256'])
            graph=record['resource_report'].get('callgraph_artifact')
            if graph:assets['callgraph']=copy(root/graph['artifact_ref'],'inputs/'+name+'/callgraph.htm',graph['sha256'])
            images.append({'name':name,'source_root':str(root),'external_keil_identity':record['record_id'],
                'source_manifest':manifest_ref,'source_keil_record':record_ref,**assets})
        source=Path(__file__).resolve();script_ref=copy(source,'inputs/executing_source.py',raw_sha256(source))
        fromelf=Path('D:/32/ARM/ARMCC/Bin/fromelf.exe').resolve()
        configuration={**request,'images':images,'runtime_id':runtime['runtime_id'],'source':script_ref,'fromelf_sha256':raw_sha256(fromelf),'fromelf_mode':'--i32combined'}
        input_id=structural_digest('tir.coex-firmware-inputs',configuration)
        spec='inputs/build_spec.json';digest=freeze_build_spec(runner.root,spec,{'units':[],'links':[],'configuration':configuration})
        attempt=runner.attempts.allocate('coex/firmware-preparation',input_id,digest,[],[],build_spec_ref=spec,
            expected_units=[],expected_links={},expected_link_specs=[])
        tool=ArmToolchain(runner.processes,runner.root,{'cell_id':'coex/firmware-preparation','input_set_id':input_id,'attempt_id':attempt['attempt_id']})
        identity=tool._identity('fromelf')
        coex=images[0];target=runner.root/'artifacts/coex_m7.hex'
        converted=tool.fromelf(runner.root/coex['axf']['artifact_ref'],target,combined=True)
        if converted['status']!='SUCCEEDED' or converted['validation_status']!='VALID':raise IntegrityError('COEX HEX 转换失败')
        coex['hex']={'artifact_ref':target.relative_to(runner.root).as_posix(),'logical_path':'artifacts/coex_m7.hex','sha256':raw_sha256(target),'bytes':target.stat().st_size}
        ranges={}
        for image in images:
            if 'hex' not in image:raise IntegrityError('配对 CM4 构建缺少真实 HEX')
            path=runner.root/image['hex']['artifact_ref'];allowed=[(0x08000000,0x08100000)] if image['name']=='coex' else [(0x08100000,0x08200000)]
            parsed=parse_hex(path,allowed);addresses=sorted(parsed['memory']);segments=[]
            for address in addresses:
                if segments and address==segments[-1]['end_exclusive']:segments[-1]['end_exclusive']+=1
                else:segments.append({'start':address,'end_exclusive':address+1})
            for row in segments:row['bytes']=row['end_exclusive']-row['start']
            sectors=sorted({(address-(0x08000000 if image['name']=='coex' else 0x08100000))//0x20000 for address in addresses})
            ranges[image['name']]={'segments':segments,'load_bytes':len(addresses),'hex_entries':parsed['entries'],
                'internal_bank_sector_indices_if_SWAP_BANK_0':sectors,'scope':'software address audit only; actual option bytes and download remain unverified'}
        maptext=(runner.root/coex['map']['artifact_ref']).read_text(encoding='utf-8',errors='replace')
        symbols={}
        for name in ('g_qspi_coexist_arm','g_qspi_coexist_report'):
            rows=re.findall(r'^\s*'+re.escape(name)+r'\s+0x([0-9a-fA-F]+)\s+Data\s+(\d+)\s+coexistence\.o',maptext,re.M)
            if len(rows)!=1:raise IntegrityError('COEX 数据符号地址或大小不唯一')
            address,size=int(rows[0][0],16),int(rows[0][1]);symbols[name]={'address':address,'bytes':size,'end_inclusive':address+size-1}
        graph=(runner.root/coex['callgraph']['artifact_ref']).read_text(encoding='utf-8',errors='replace') if coex.get('callgraph') else ''
        maximum=re.search(r'Maximum Stack Usage[^<\r\n]*',graph)
        for path,sha in selected:
            if raw_sha256(path)!=sha:raise IntegrityError('被选固件源文件在准备期间变化')
        verify_runtime(runtime);closure=runner.attempts.finish(attempt['attempt_id'])
        report={**request,'status':'PREPARED_NOT_HARDWARE_AUTHORIZED','attempt_state':closure['state'],'images':images,'ranges':ranges,
            'fromelf_record_id':converted['record_id'],'fromelf_process_id':converted['process_id'],'fromelf':identity,'ram_symbols':symbols,
            'latch_value':0x51313541,'latch_default':0,'report_version':1,
            'phases':{'WAIT_READY':0,'WAIT_ARM':1,'INITIALIZE':2,'FAST':3,'QUAD':4,'COMPLETE':5,'FAILED':6},
            'read_offset':0x00FFE000,'read_bytes_per_mode':256,'read_modes':['0x0B','0x6B'],'task_stack_words':768,'task_priority':1,
            'stack_summary':maximum[0] if maximum else None,'complete_stack_bound':'NOT_VERIFIED; linker Unknown and runtime task high-water not measured',
            'cm4_policy':'Normal candidate production CM4. Initial D2 STOP awaits M7 HSEM0 release, then HAL/Framework/App_Run continue; no permanent parking firmware.',
            'write_policy':'Product window remains {0,0}; no H1 write build policy, Program/Erase test entry or firmware download performed.'}
        write_new(runner.root/'results/coex_firmware_admission.json',report)
    finally:runner.close()
    seal(runner.root)
    return runner.root,report


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--coex-root',type=Path,required=True)
    p.add_argument('--cm4-root',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args(argv)
    root,result=prepare(a.coex_root,a.cm4_root,a.output);print(json.dumps({'run':str(root),'status':result['status'],'hardware':'NOT_RUN'}));return 0


if __name__=='__main__':raise SystemExit(main())
