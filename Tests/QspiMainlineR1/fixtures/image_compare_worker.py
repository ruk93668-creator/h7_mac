"""核对封存构建镜像的完整加载字节、地址布局、ABI 和静态资源。"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re


def compare(root: Path, request: dict) -> dict:
    from tir.hashes import IntegrityError, raw_sha256, resolve_inside
    from tir.images import parse_elf, parse_hex, compare_images
    from tir.toolchain import parse_map
    from tir.p3_builds import _abi_sizes
    from tir.runtime_inputs import worker_attest

    before=worker_attest()
    rows={}
    def artifact(binding):
        path=resolve_inside(root,binding['artifact_ref'])
        if path.stat().st_size!=binding['bytes'] or raw_sha256(path)!=binding['sha256']:
            raise IntegrityError('比较输入与已冻结文件不一致')
        return path
    for item in request['builds']:
        if item['key'] in rows:raise IntegrityError('比较构建标识重复')
        ranges=[(0x08100000,0x08200000)] if item['mode']=='CM4' else [(0x08000000,0x08100000)]
        axf=artifact(item['axf']);hexfile=artifact(item['hex']);mapfile=artifact(item['map'])
        elf=parse_elf(axf,ranges);ihex=parse_hex(hexfile,ranges)
        derived=parse_hex(artifact(item['derived_hex']),ranges)
        cross=compare_images(elf,ihex)
        conversion=compare_images(ihex,derived)
        resources=parse_map(mapfile)
        resources={key:resources[key] for key in ('rom','ram','zi','static_stack')}
        resources['static_stack_evidence']='NOT_PARSED; null is not zero'
        resources['static_stack_bound_complete']=False
        if item.get('callgraph'):
            graph=artifact(item['callgraph']).read_text(encoding='utf-8',errors='replace')
            match=re.search(r'Maximum Stack Usage =\s*(\d+)',graph)
            if match:
                resources['static_stack']=int(match[1])
                resources['static_stack_evidence']='LINKER_CALLGRAPH_MAXIMUM; not dynamic task stack usage'
                summary=re.search(r'Maximum Stack Usage[^<\r\n]*',graph)
                resources['static_stack_summary']=summary[0] if summary else None
                resources['static_stack_bound_complete']=bool(summary and 'Unknown' not in summary[0])
        abi=_abi_sizes(axf)
        if item['mode']=='CM4':
            for name in ('AppMessage_t','AppV3ServiceCommand_t'):
                if abi[name]['status']=='NOT_VERIFIED':abi[name]['status']='NOT_APPLICABLE_M7_APPLICATION'
        rows[item['key']]={'elf':elf,'hex':ihex,'details':{'key':item['key'],'revision':item['revision'],'mode':item['mode'],
            'axf_sha256':raw_sha256(axf),'hex_sha256':raw_sha256(hexfile),'map_sha256':raw_sha256(mapfile),
            'load_digest':elf['load_digest'],'load_byte_count':len(elf['memory']),'entry':elf['entry'],'layout':elf['layout'],
            'axf_hex_comparison':cross,'selected_vs_derived_hex':conversion,'hex_origin':item['hex_generation']['selected_hex_origin'],
            'abi':abi,'resources':resources,'hardware':'NOT_RUN'}}
    expected={variant+'-'+mode for variant in ('main','candidate') for mode in ('JPEG','RAW','CM4')}
    if set(rows)!=expected:raise IntegrityError('六组正式构建比较输入不完整或重复')
    comparisons=[]
    for mode in ('JPEG','RAW','CM4'):
        a,b=rows['main-'+mode],rows['candidate-'+mode]
        elf=compare_images(a['elf'],b['elf']);ihex=compare_images(a['hex'],b['hex'])
        abi_ok=all(x['status'] in ('PASS','NOT_APPLICABLE_M7_APPLICATION') for row in (a,b) for x in row['details']['abi'].values())
        resources={name:{'main':a['details']['resources'][name],'candidate':b['details']['resources'][name],
                   'delta':b['details']['resources'][name]-a['details']['resources'][name]
                   if a['details']['resources'][name] is not None and b['details']['resources'][name] is not None else None}
                   for name in ('rom','ram','zi','static_stack')}
        resources_ok=all(row[side] is not None for row in resources.values() for side in ('main','candidate'))
        valid=(elf['status']=='PASS' and ihex['status']=='PASS' and abi_ok and resources_ok
            and all(row['details']['axf_hex_comparison']['load_bytes_equal'] and row['details']['selected_vs_derived_hex']['status']=='PASS' for row in (a,b)))
        comparisons.append({'mode':mode,'status':'PASS' if valid else 'NEEDS_FIX','elf':elf,'hex':ihex,
            'abi_verified':abi_ok,'resource_values_verified':resources_ok,'resources':resources,
            'static_stack_upper_bound':'VERIFIED_FROM_CALLGRAPH' if all(row['details']['resources']['static_stack_bound_complete'] for row in (a,b)) else 'NOT_VERIFIED; numeric stack comparison covers known part only',
            'hardware':'NOT_RUN','difference_approval':'NONE; any differing load bytes remain unapproved'})
    for item in request['builds']:
        for key in ('axf','hex','derived_hex','map','callgraph'):
            if item.get(key):artifact(item[key])
    return {'schema_version':1,'status':'PASS' if all(row['status']=='PASS' for row in comparisons) else 'NEEDS_FIX',
        'terminal_marker':'TIR_IMAGE_COMPARISON_COMPLETE_V1','runtime_before':before,'runtime_after':worker_attest(),
        'builds':[row['details'] for row in rows.values()],'comparisons':comparisons,
        'scope':'SEALED_SIX_BUILD_OFFLINE_COMPARISON_ONLY','hardware':'NOT_RUN','phase_admission':'NOT_VERIFIED'}


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,required=True);parser.add_argument('--request',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True);args=parser.parse_args(argv)
    result=compare(args.root,json.loads(args.request.read_bytes()))
    with args.output.open('xb') as stream:stream.write((json.dumps(result,ensure_ascii=False,sort_keys=True,separators=(',',':'))+'\n').encode())
    return int(result['status']!='PASS')


if __name__=='__main__':raise SystemExit(main())
