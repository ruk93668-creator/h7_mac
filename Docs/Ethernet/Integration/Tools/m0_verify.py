"""只读核验 M0 报告；不构建、不应用补丁、不操作硬件，不覆盖原始证据。"""
import argparse
import collections
import datetime
import hashlib
import json
import pathlib
import posixpath
import re
import subprocess
import sys
import xml.etree.ElementTree as ET

MAIN = '851c1115fe097f7fd2e0bdcaa5f7b3f8c03feb71'
CANDIDATE = '78278968afafe881f8bda2584c490206ef9a191a'
EVIDENCE = '85353f47c2ded5f393ef2f3c9b7eeb5128d6b6eb'
BRANCH = 'codex/ethernet-main-integration-m0'
ROOT = pathlib.Path(__file__).resolve().parents[4]
DOCS = ROOT / 'Docs/Ethernet/Integration'
RAW = DOCS / 'Evidence/M0'
ORIGINAL = pathlib.Path('D:/32/STM32H7/h7_mac_wk')
ALLOWED = 'Docs/Ethernet/Integration/'
RTE_SHA = '270b61dded9e5eeb243f633224ced83b1c81bc11f38abf5bc68e9d03d072ba8d'
CATEGORIES = {'PRODUCT_REQUIRED':34, 'PRODUCT_ADAPT':5, 'THIRD_PARTY':191,
              'TEST_ONLY':120, 'EVIDENCE_ONLY':979, 'EXCLUDE':1, 'REVIEW_REQUIRED':18}


def git(*args, cwd=ROOT):
    return subprocess.check_output(['git', '-c', 'safe.directory=' + str(cwd).replace('\\','/'), *args], cwd=cwd)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def load(path):
    return json.loads(path.read_text(encoding='utf-8'))


def paths(data):
    return [p.decode('utf-8') for p in data.split(b'\0') if p]


def diff_status(a,b):
    fields=git('diff','--name-status','--no-renames','-z',a,b).split(b'\0')
    assert fields[-1]==b'' and len(fields[:-1])%2==0
    return [(fields[i].decode('ascii'),fields[i+1].decode('utf-8')) for i in range(0,len(fields)-1,2)]


def tree(ref):
    result={}
    for item in git('ls-tree','-r','-z',ref).split(b'\0'):
        if not item: continue
        meta,name=item.split(b'\t',1);mode,kind,oid=meta.decode('ascii').split()
        assert kind=='blob'
        result[name.decode('utf-8')]={'mode':mode,'git_blob':oid}
    return result


def blob_facts(oids):
    oids=sorted(set(oids))
    raw=subprocess.run(['git','cat-file','--batch'],cwd=ROOT,
        input=('\n'.join(oids)+'\n').encode('ascii'),stdout=subprocess.PIPE,check=True).stdout
    offset=0;result={}
    for oid in oids:
        end=raw.index(b'\n',offset);header=raw[offset:end].decode('ascii').split()
        assert header[0]==oid and header[1]=='blob'
        n=int(header[2]);content=raw[end+1:end+1+n]
        assert len(content)==n and raw[end+1+n:end+2+n]==b'\n'
        result[oid]={'bytes':n,'sha256':sha(content)};offset=end+n+2
    assert offset==len(raw)
    return result


def canonical(node):
    return (node.tag,tuple(sorted(node.attrib.items())),(node.text or '').strip(),tuple(canonical(c) for c in node))


def project(ref):
    source=git('show',ref+':MDK-ARM/h7_mac.uvprojx');xml=ET.fromstring(source)
    result={}
    def include(option, fallback):
        v=option.findtext('CommonProperty/IncludeInBuild') if option is not None else None
        return fallback if v in (None,'','2') else v=='1'
    for target in xml.findall('Targets/Target'):
        active=[];defines=[];conflicts=[]
        to=target.find('TargetOption');ta=include(to,True)
        for tag in target.findall('.//Define'):
            if tag.text: defines.append(tag.text.strip())
        for group in target.findall('Groups/Group'):
            ga=include(group.find('GroupOption'),ta)
            for f in group.findall('Files/File'):
                fo=f.find('FileOption');fa=include(fo,ga)
                if not ga and fa: conflicts.append(f.findtext('FilePath'))
                if fa and f.findtext('FileType') in ('1','2'):
                    active.append(posixpath.normpath('MDK-ARM/'+f.findtext('FilePath').replace('\\','/')))
        result[target.findtext('TargetName')]={'active':active,'defines':defines,
            'ambiguous_disabled_group_override':conflicts,'xml':canonical(target)}
    return source,xml,result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=pathlib.Path,default=RAW/'FINAL_VALIDATION.json',
        help='必须为 Evidence/M0 下尚不存在的新 JSON；默认 FINAL_VALIDATION.json')
    args=parser.parse_args()
    output=args.output if args.output.is_absolute() else ROOT/args.output
    output=output.resolve()
    if output.parent!=RAW.resolve() or output.suffix.lower()!='.json' or output.exists():
        parser.error('只允许在 Evidence/M0 新建 JSON，禁止覆盖已有报告')
    report={'schema_version':1,'status':'FAIL','scope':'M0_REPORT_OFFLINE_VALIDATION_ONLY',
        'main':MAIN,'candidate':CANDIDATE,'evidence':EVIDENCE,
        'head_at_verification':git('rev-parse','HEAD').decode().strip(),
        'branch':git('branch','--show-current').decode().strip(),
        'generated_at_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'build':'NOT_RUN','host_functional_regression':'NOT_RUN','hardware':'NOT_RUN',
        'patch_applied':False,'checks':[],'source_hashes':{},'errors':[]}
    def check(name,condition,actual):
        report['checks'].append({'name':name,'status':'PASS' if condition else 'FAIL','actual':actual})
        if not condition: report['errors'].append(name)
    try:
        manifest=load(DOCS/'M0_FILE_CLASSIFICATION.json')
        check('frozen_refs', (manifest['main'],manifest['candidate'],manifest['evidence_baseline'])==(MAIN,CANDIDATE,EVIDENCE),
              {k:manifest[k] for k in ('main','candidate','evidence_baseline')})
        actual=diff_status(MAIN,CANDIDATE);indexed={r['path']:r['git_status'] for r in manifest['records']}
        check('all_git_paths',len(actual)==1348 and indexed==dict((p,s) for s,p in actual) and len(indexed)==len(manifest['records']),
              {'git':len(actual),'manifest':len(indexed),'statuses':dict(collections.Counter(s for s,p in actual))})
        counts=dict(collections.Counter(r['category'] for r in manifest['records']))
        check('categories',counts==CATEGORIES and manifest['categories']==counts,counts)
        trees={name:tree(ref) for name,ref in [('main',MAIN),('candidate',CANDIDATE)]}
        facts=blob_facts([t[p]['git_blob'] for t in trees.values() for p in indexed if p in t])
        mismatches=[]
        for row in manifest['records']:
            for name,t in trees.items():
                expected=None if row['path'] not in t else {**t[row['path']],**facts[t[row['path']]['git_blob']]}
                if row[name]!=expected:mismatches.append([row['path'],name])
        check('all_endpoint_blob_hashes',not mismatches and len(facts)==1275,
              {'unique_blobs':len(facts),'mismatches':mismatches})
        prefixes=('CM7/','CM4/','Common/','Platform/','Board/','Drivers/','Middlewares/')
        prod={p for s,p in actual if p.startswith(prefixes) and pathlib.PurePosixPath(p).suffix in ('.c','.h')}
        flagged={r['path'] for r in manifest['records'] if r['production_ch']}
        check('production_ch_exact',prod==flagged and len(prod)==54,{'actual':len(prod),'manifest':len(flagged)})
        for name in ('ARCHITECTURE_REVIEW.md','CODE_STYLE_REVIEW.md','COMMENT_REVIEW.md','PRODUCTION_FILE_LIST.md'):
            mentioned=set(re.findall(r'`([^`]+\.[ch])`',(DOCS/name).read_text(encoding='utf-8')))
            check('matrix_'+name,prod<=mentioned,{'covered':len(prod&mentioned),'missing':sorted(prod-mentioned)})
        selected=[r['path'] for r in manifest['records'] if r['category'] in ('PRODUCT_REQUIRED','PRODUCT_ADAPT','THIRD_PARTY','REVIEW_REQUIRED')]
        expected_patch=git('diff','--binary','--full-index','--no-renames',MAIN,CANDIDATE,'--',*selected)
        patch=(DOCS/'PRODUCTION_DIFF.patch').read_bytes();di=load(RAW/'DIFF_INDEX.json')
        check('production_patch_exact_bytes',len(selected)==248 and patch==expected_patch and
              sha(patch)==di['production_review_patch']['sha256'] and len(patch)==di['production_review_patch']['bytes'],
              {'paths':len(selected),'bytes':len(patch),'sha256':sha(patch),'applied':False})
        complete=pathlib.Path(di['complete_diff']['path']).read_bytes()
        expected_full=git('diff','--binary','--full-index','--no-renames',MAIN,CANDIDATE)
        check('complete_diff_exact_bytes',complete==expected_full and sha(complete)==di['complete_diff']['sha256'] and
              len(complete)==di['complete_diff']['bytes'],{'bytes':len(complete),'sha256':sha(complete)})
        boundary=diff_status(CANDIDATE,EVIDENCE);saved=load(RAW/'CANDIDATE_TO_EVIDENCE.json')
        outside=[p for s,p in boundary if not p.startswith(('Docs/','Tests/'))]
        check('candidate_to_evidence_docs_tests_only',len(boundary)==545 and not outside and
              saved['records']==[{'status':s,'path':p} for s,p in boundary],{'paths':len(boundary),'outside':outside})
        # Independently parse the frozen XML, not an old build PASS.
        old_src,old_xml,old=project(MAIN);new_src,new_xml,new=project(CANDIDATE)
        saved=load(RAW/'KEIL_SEMANTIC_AUDIT.json');project_summary={}
        for name,want in [('h7_mac_CM4',50),('h7_mac_CM7',135)]:
            active=new[name]['active'];dups={p:n for p,n in collections.Counter(active).items() if n>1}
            forbidden=[p for p in active if p.startswith(('Tests/','Docs/'))]
            missing=[p for p in active if p not in trees['candidate']]
            # Test-only symbol substitution/defines must not become formal product input.
            test_defines=[v for v in new[name]['defines'] if re.search(r'(?i)(TEST|ACCEPTANCE|MOCK|FAKE|AppV3_ControlRun)',v)]
            exact_saved=saved['candidate_targets'][name]['compiled_paths']==active
            condition=(len(active)==want and not dups and not forbidden and not missing and not test_defines
                and not new[name]['ambiguous_disabled_group_override'] and exact_saved)
            summary={'compiled':len(active),'duplicates':dups,'tests_docs':forbidden,'missing_sources':missing,
                'test_defines':test_defines,'saved_paths_equal':exact_saved,'disabled_group_override':new[name]['ambiguous_disabled_group_override']}
            project_summary[name]=summary;check('keil_'+name,condition,summary)
        check('keil_frozen_configuration',old['h7_mac_CM4']['xml']==new['h7_mac_CM4']['xml'] and
              canonical(old_xml.find('RTE'))==canonical(new_xml.find('RTE')) and
              saved['main_sha256']==sha(old_src) and saved['candidate_sha256']==sha(new_src),
              {'cm4_semantic_equal':old['h7_mac_CM4']['xml']==new['h7_mac_CM4']['xml'],
               'rte_equal':canonical(old_xml.find('RTE'))==canonical(new_xml.find('RTE')),
               'main_sha256':sha(old_src),'candidate_sha256':sha(new_src)})
        head_changed=paths(git('diff','--name-only','-z',MAIN,'HEAD'))
        unstaged=paths(git('diff','--name-only','-z','HEAD'))
        staged=paths(git('diff','--cached','--name-only','-z'))
        untracked=paths(git('ls-files','--others','-z'))  # Includes ignored files: none outside Docs allowed.
        bad={k:[p for p in v if not p.startswith(ALLOWED)] for k,v in
             [('head',head_changed),('working_tree',unstaged),('index',staged),('untracked_including_ignored',untracked)]}
        ancestor=subprocess.run(['git','merge-base','--is-ancestor',MAIN,'HEAD'],cwd=ROOT).returncode==0
        check('m0_docs_only_main_based_tree',ancestor and report['branch']==BRANCH and not any(bad.values()),
              {'main_ancestor':ancestor,'branch':report['branch'],'changed_head_paths':len(head_changed),
               'unstaged_paths':len(unstaged),'staged_paths':len(staged),'untracked_paths':len(untracked),'outside_docs':bad})
        before=load(RAW/'WORKSPACE_PROTECTION_BEFORE.json');external=pathlib.Path(before['raw_snapshot_directory'])
        raw_status=git('status','--porcelain=v1','-z','--untracked-files=normal',cwd=ORIGINAL)
        raw_diff=git('diff','--binary','--full-index','HEAD',cwd=ORIGINAL)
        raw_cached=git('diff','--cached','--binary','--full-index',cwd=ORIGINAL)
        protected=[]
        for key,snapshot,data in [('status_sha256','ORIGINAL_STATUS_BEFORE.z',raw_status),
             ('diff_sha256','ORIGINAL_DIFF_BEFORE.patch',raw_diff),('cached_diff_sha256','ORIGINAL_CACHED_BEFORE.patch',raw_cached)]:
            original=(external/snapshot).read_bytes()
            protected.append({'snapshot':snapshot,'sha256':sha(data),'before_sha256':before[key],
                'same':original==data and sha(original)==before[key]})
        changed_files=[]
        for f in before['modified_tracked']:
            p=ORIGINAL/f['path'];exists=p.is_file();digest=sha(p.read_bytes()) if exists else None
            changed_files.append({'path':f['path'],'exists':exists,'sha256':digest,
                'same':exists==f['exists'] and digest==f['sha256']})
        check('original_workspace_preserved',all(v['same'] for v in protected+changed_files) and
              git('rev-parse','HEAD',cwd=ORIGINAL).decode().strip()==before['original_head'] and
              git('branch','--show-current',cwd=ORIGINAL).decode().strip()==before['original_branch'],
              {'raw_snapshots':protected,'modified_tracked':changed_files,
               'untracked_scope':'Original porcelain --untracked-files=normal aggregates output/; not a recursive hash or preservation proof of all output contents.'})
        user_rte=sha((ORIGINAL/before['user_rte']['path']).read_bytes())
        check('user_rte_preserved',user_rte==RTE_SHA==before['user_rte']['sha256'],{'sha256':user_rte})
        for p in sorted((DOCS/'Tools').glob('*.py')):
            report['source_hashes'][str(p.relative_to(ROOT)).replace('\\','/')]=sha(p.read_bytes())
        report['actual_counts']={'changed_paths':len(actual),'unique_endpoint_blobs':len(facts),'production_ch':len(prod),
            'patch_paths':len(selected),'candidate_to_evidence_paths':len(boundary),'categories':counts,'projects':project_summary}
    except Exception as exc:
        report['errors'].append(type(exc).__name__+': '+str(exc))
    report['status']='PASS' if not report['errors'] else 'FAIL'
    # Exclusive creation preserves earlier verdicts and all BEFORE inputs.
    with output.open('x',encoding='utf-8',newline='\n') as f:
        json.dump(report,f,ensure_ascii=False,indent=2);f.write('\n')
    print(json.dumps({'status':report['status'],'scope':report['scope'],'checks':len(report['checks']),
        'errors':report['errors'],'output':str(output),'counts':report.get('actual_counts')},ensure_ascii=False))
    return 0 if report['status']=='PASS' else 1


if __name__=='__main__':
    raise SystemExit(main())
