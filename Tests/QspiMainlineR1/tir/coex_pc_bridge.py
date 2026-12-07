"""旧/新 COEX 与 PC 用例逐例桥；不运行旧入口、不补造跳过结果。"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
from pathlib import Path
import re
import uuid

from .evidence import seal,verify,write_new
from .hashes import IntegrityError,raw_sha256,strict_loads,structural_digest
from .runner import Runner


def bridge(old_coex,new_coex,old_pc_roots,new_h1,new_h2,output):
    request={'scope':'COEX32_PC15_CASE_ID_SOURCE_INPUT_OUTCOME_BRIDGE','hardware':'NOT_RUN'}
    runner=Runner.create(output,plan_digest=structural_digest('tir.coex-pc-bridge',request),run_id='P'+uuid.uuid4().hex[:12])
    roots={};bindings=[]
    try:
        def register(label,path):
            path=Path(path).resolve();checked=verify(path)
            manifest_data=(path/'manifest.json').read_bytes()
            if hashlib.sha256(manifest_data).hexdigest()!=checked['manifest_sha256']:raise IntegrityError('桥接源清单在验证后变化')
            manifest=strict_loads(manifest_data)
            roots[label]=(path,{row['path']:row['sha256'] for row in manifest['files']})
            return take(label,'manifest.json',checked['manifest_sha256'])
        def take(label,relative,expected=None):
            root,files=roots[label];source=root/relative;expected=expected or files[relative];data=source.read_bytes()
            digest=hashlib.sha256(data).hexdigest()
            if digest!=expected:raise IntegrityError('桥接输入与封存清单不一致: '+relative)
            target=runner.root/'inputs'/label/relative;target.parent.mkdir(parents=True,exist_ok=True)
            if not target.exists():
                with target.open('xb') as stream:stream.write(data)
            elif target.read_bytes()!=data:raise IntegrityError('桥接输入重复但内容不同')
            if raw_sha256(source)!=digest or raw_sha256(target)!=digest:raise IntegrityError('桥接复制期间字节变化')
            value={'artifact_ref':target.relative_to(runner.root).as_posix(),'sha256':digest,'bytes':len(data)}
            bindings.append((source,digest));return value
        def read(label,relative):
            ref=take(label,relative);return strict_loads((runner.root/ref['artifact_ref']).read_bytes())
        register('old-coex',old_coex);register('new-coex',new_coex)
        old_ref=read('old-coex','results/reference.json')
        if not old_ref['capture_complete'] or not old_ref['original_sources_unchanged'] or not old_ref['import_audit_complete'] or old_ref['process_exit_code']!=0:
            raise IntegrityError('旧 COEX 控制运行不具备完整观察条件')
        old=read('old-coex','legacy_output/results.json');new=read('new-coex','results/coex_mock.json')
        expected={(opt,index) for opt in ('O0','O2') for index in range(16)}
        old_rows={(r['optimization'],r['case']):r for r in old['rows']}
        new_rows={(r['optimization'],r['native_case_id']):r for group in new['rows'] for r in group['cases']}
        if set(old_rows)!=expected or set(new_rows)!=expected or len(old['rows'])!=32 or sum(len(g['cases']) for g in new['rows'])!=32:
            raise IntegrityError('旧/新 COEX 原生用例缺失或重复')
        original=read('old-coex','inputs/originals.json')
        source_index={row['source_path']:row['sha256'] for row in original['originals']}
        source_proofs=[]
        for opt in ('O0','O2'):
            prepared=read('new-coex','inputs/coex-'+opt+'/prepared.json')
            for item in prepared['fixture_bindings']:
                if source_index.get(item['source_path'])!=item['sha256']:raise IntegrityError('COEX 断言、入口或被测测试线程源码不同')
            source_proofs.append({'optimization':opt,'fixture_bindings':prepared['fixture_bindings'],'new_input_set_id':prepared['input_set_id']})
        compile_options=[r['optimization'] for r in old_ref['actual_compile_commands']]
        if compile_options.count(['-O0'])!=1 or compile_options.count(['-O2'])!=1 or len(compile_options)!=2:
            raise IntegrityError('旧 COEX 两次真实 ARMCC 编译优化等级未证明')
        coex=[]
        for key in sorted(expected):
            a,b=old_rows[key],new_rows[key]
            if a['name']!=b['observations']['display_name'] or a['assertions']!=b['assertion_count']:
                raise IntegrityError('COEX 用例名称或原始动态断言数不同')
            equivalent=(a['pass'] and b['status']=='PASS' and a['failure_line']==0 and not a['error'] and b['terminal_marker_seen'])
            coex.append({'optimization':key[0],'native_id':key[1],'original_id':b['case_id'],'name':a['name'],
                'old_status':'PASS' if a['pass'] else 'FAIL','new_status':b['status'],'assertions':a['assertions'],
                'comparison':'MATCH' if equivalent else 'MISMATCH'})
        for kind,path in (('h1',new_h1),('h2',new_h2)):register('new-'+kind,path)
        pc_results={kind:read('new-'+kind,'results/pc.json') for kind in ('h1','h2')}
        prepared={kind:read('new-'+kind,'inputs/pc/pc_prepared.json') for kind in ('h1','h2')}
        for label,path in zip(('old-pc-O0','old-pc-O2'),old_pc_roots):register(label,path)
        pc=[];source_checks=[];seed_checks=[]
        def cls(data,name):
            node=next(x for x in ast.walk(ast.parse(data.decode('utf-8-sig'))) if isinstance(x,ast.ClassDef) and x.name==name)
            return node,hashlib.sha256(ast.dump(node,include_attributes=False).encode()).hexdigest()
        for kind,class_name,log_name,test_name in (('h1','H1BackupTests','core_11.log','test_h1_backup.py'),('h2','ReportTest','core_10.log','h2/test_verify_report.py')):
            new_index={r['case_id']:r for r in pc_results[kind]['results']}
            if set(new_index)!=set(prepared[kind]['case_ids']):raise IntegrityError('新 PC 用例集合不完整')
            source_ref=take('new-'+kind,'inputs/pc/original/'+test_name)
            new_source=(runner.root/source_ref['artifact_ref']).read_bytes();new_class,new_ast=cls(new_source,class_name)
            if new_ast!=prepared[kind]['original_class_ast_sha256']:raise IntegrityError('新 PC 原类 AST 与执行准备记录不符')
            if kind=='h2':
                root=roots['new-h2'][0]
                adapters=list(root.glob('attempts/*/runner_source/tir/adapters/qspi_diagnostics.py'))
                if len(adapters)!=1:raise IntegrityError('H2 实际执行适配器不唯一')
                ref=take('new-h2',adapters[0].relative_to(root).as_posix());_,actual_ast=cls((runner.root/ref['artifact_ref']).read_bytes(),'ReportTest')
                if actual_ast!=new_ast:raise IntegrityError('新 H2 实际迁移类改动断言 AST')
            old_outcomes={}
            for label in ('old-pc-O0','old-pc-O2'):
                old_prefix='legacy_output/tree/Tests/QspiFlashQ1/'
                ref=take(label,old_prefix+test_name);raw=(runner.root/ref['artifact_ref']).read_bytes();old_class,old_ast=cls(raw,class_name)
                if old_ast!=new_ast:raise IntegrityError('旧/新 PC 类或方法 AST 不相同')
                for asset in prepared[kind]['original_source_bindings']:
                    old_asset=take(label,old_prefix+asset['path'])
                    if old_asset['sha256']!=asset['sha256']:raise IntegrityError('PC 解码器或输入布局源码字节不同')
                ref=take(label,'legacy_output/'+log_name);text=(runner.root/ref['artifact_ref']).read_text(errors='strict')
                outcomes={}
                for match in re.finditer(r'^(test_\w+) \(([^\n]+)\) \.\.\. (ok|skipped \'([^\n]*)\')$',text,re.M):
                    if not ('.'+class_name+'.') in match[2]:continue
                    if match[1] in outcomes:raise IntegrityError('旧 PC 日志重复用例')
                    outcomes[match[1]]={'status':'PASS' if match[3]=='ok' else 'NOT_RUN','reason':match[4] or None}
                if set(outcomes)!=set(new_index):raise IntegrityError('旧 PC 原始详细日志无法逐例闭合')
                old_outcomes[label]=outcomes
                source_checks.append({'kind':kind,'old_control':label,'old_class_ast_sha256':old_ast,'new_class_ast_sha256':new_ast,'decoder_and_layout_raw_bytes_equal':True})
                if kind=='h2':
                    for item in prepared[kind]['synthetic_exports']:
                        name=Path(item['path']).name
                        ref=take(label,'legacy_output/tree/output/QspiFlashQ1/h2/mock/'+name)
                        new_root=roots['new-h2'][0];new_file=Path(item['path'])
                        new_ref=take('new-h2',new_file.relative_to(new_root).as_posix())
                        if ref['sha256']!=item['sha256'] or new_ref['sha256']!=item['sha256']:raise IntegrityError('PC H2 原执行输入二进制不同')
                        seed_checks.append({'old_control':label,'seed':name,'sha256':ref['sha256'],'bytes':ref['bytes'],'proof':'CAPTURED_PERSISTED_ORIGINAL_AND_NEW_INPUT_BYTES'})
            for name,row in new_index.items():
                old_values=[{'control':label,**outcomes[name]} for label,outcomes in old_outcomes.items()]
                matched=all(v['status']==row['status'] and (row['status']!='NOT_RUN' or v['reason']==row['first_failure']['reason']) for v in old_values)
                method=next(n for n in new_class.body if isinstance(n,ast.FunctionDef) and n.name==name)
                pc.append({'kind':kind,'original_class':class_name,'original_method':name,'method_ast_sha256':hashlib.sha256(ast.dump(method,include_attributes=False).encode()).hexdigest(),
                    'old_observations':old_values,'new_status':row['status'],'comparison':'SKIP_PRESERVED' if matched and row['status']=='NOT_RUN' else 'MATCH' if matched else 'MISMATCH',
                    'input_proof':'PERSISTED_FOUR_SEEDS_AND_LAYOUT_BYTES' if kind=='h2' else 'DETERMINISTIC_ORIGINAL_CLASS_CONSTANTS_CAPTURE_HELPER_AND_DECODER_BYTES; actual temporary captures were not recorded',
                    'assertion_count':None,'assertion_count_kind':'NOT_RECORDED'})
        # H1 活跃用例的输入仅由同一原类常量/纯字节生成函数形成；目录随机名是输出位置，不伪称旧临时文件实测。
        h1_recipe={'uid_hex':'11321256789abcde','neighbor_bytes':4096,'neighbor_sha256':hashlib.sha256(bytes(range(256))*16).hexdigest(),
            'original_bytes':4096,'original_sha256':hashlib.sha256(b'\xff'*4096).hexdigest(),
            'source_proof':'Old/new full H1BackupTests AST and h1_backup.py bytes identical. Same capture() parameter constants, CAPTURE struct and fixed-seed test_pattern/build_package logic. Active8 methods have no input clock/random/hardware dependency; temporary paths are outputs.',
            'actual_old_temporary_file_capture':'NOT_RECORDED; equivalence is deterministic source proof, not a claimed raw capture'}
        for path,digest in bindings:
            if raw_sha256(path)!=digest:raise IntegrityError('桥接源证据在读取后变化')
        bad=[r for r in coex+pc if r['comparison']=='MISMATCH']
        result={**request,'status':'MISMATCH' if bad else 'BRIDGE_VERIFIED_WITH_2_NOT_RUN','coex':coex,'pc':pc,
            'mapped_original_cases':47,'executed_pairs_matching':sum(r['comparison']=='MATCH' for r in coex+pc),
            'not_run_pairs_preserved':sum(r['comparison']=='SKIP_PRESERVED' for r in pc),'coex_assertions':sum(r['assertions'] for r in coex),
            'pc_assertions':'NOT_RECORDED; unittest method outcomes do not provide primitive assertion counts',
            'source_checks':source_checks,'coex_sources':source_proofs,'h2_seed_checks':seed_checks,'h1_seed_recipe':h1_recipe,
            'limitation':'Independent legacy controls are bounded observations. This bridge is not hardware execution or full formal compiler build equivalence.'}
        write_new(runner.root/'results/coex_pc_bridge.json',result)
    finally:runner.close()
    seal(runner.root);return runner.root,result


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('old-coex','new-coex','old-pc-o0','old-pc-o2','new-h1','new-h2','output'):p.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args(argv);root,result=bridge(a.old_coex,a.new_coex,[a.old_pc_o0,a.old_pc_o2],a.new_h1,a.new_h2,a.output)
    print(json.dumps({'run':str(root),'status':result['status'],'executed_pairs_matching':result['executed_pairs_matching'],'not_run_pairs_preserved':result['not_run_pairs_preserved']}));return int(result['status']=='MISMATCH')


if __name__=='__main__':raise SystemExit(main())
