import collections,hashlib,json,pathlib,posixpath,subprocess,xml.etree.ElementTree as ET
ROOT=pathlib.Path(__file__).resolve().parents[4]
OUT=ROOT/'Docs/Ethernet/Integration/Evidence/M0'
A='851c1115fe097f7fd2e0bdcaa5f7b3f8c03feb71';B='78278968afafe881f8bda2584c490206ef9a191a'
P='MDK-ARM/h7_mac.uvprojx'
def g(*args):return subprocess.check_output(['git',*args],cwd=ROOT)
def blob(ref,p):return g('show',ref+':'+p)
def leaves(node,prefix=''):
 out={}
 for child in node:
  tag=prefix+'/'+child.tag
  if len(child):out.update(leaves(child,tag))
  else:out[tag]=(child.text or '').strip()
 return out
def canon(n):return (n.tag,tuple(sorted(n.attrib.items())),(n.text or '').strip(),tuple(canon(c) for c in n))
def include(node,fallback):
 v=node.findtext('CommonProperty/IncludeInBuild') if node is not None else None
 return fallback if v in (None,'','2') else v=='1'
def controls(node,path):
 n=node.find(path) if node is not None else None
 return {} if n is None else leaves(n)
def parse(ref):
 root=ET.fromstring(blob(ref,P));result={}
 tracked=set(x.decode('utf-8') for x in g('ls-tree','-r','--name-only','-z',ref).split(b'\0') if x)
 for t in root.findall('Targets/Target'):
  name=t.findtext('TargetName');to=t.find('TargetOption');ta=include(to,True);files=[];groups=[]
  for grp in t.findall('Groups/Group'):
   go=grp.find('GroupOption');ga=include(go,ta);gn=grp.findtext('GroupName')
   groups.append({'group':gn,'active':ga,'options':leaves(go) if go is not None else {}})
   for f in grp.findall('Files/File'):
    fo=f.find('FileOption');fp=f.findtext('FilePath');p=posixpath.normpath('MDK-ARM/'+fp.replace('\\','/'))
    active=include(fo,ga);ft=f.findtext('FileType')
    files.append({'path':p,'group':gn,'file_type':ft,'active':active,'compiled':active and ft in ('1','2'),
        'tracked_at_ref':p in tracked,'options':leaves(fo) if fo is not None else {}})
  comp=[f['path'] for f in files if f['compiled']]
  result[name]={'target_options':leaves(to),'groups':groups,'files':files,'compiled_paths':comp,
    'compiled_count':len(comp),'duplicate_compiled_paths':{p:c for p,c in collections.Counter(comp).items() if c>1},
    'untracked_compiled_paths':[p for p in comp if p not in tracked],
    'test_compiled_paths':[p for p in comp if p.startswith(('Tests/','Docs/'))],
    'serialized_structure':canon(t)}
 return root,result
a,aa=parse(A);b,bb=parse(B);changes={}
for name in sorted(set(aa)|set(bb)):
 x=aa.get(name,{});y=bb.get(name,{})
 lx=x.get('target_options',{});ly=y.get('target_options',{})
 changes[name]={'semantic_target_equal':x.get('serialized_structure')==y.get('serialized_structure'),
  'target_option_changes':[{'xml_path':p,'main':lx.get(p),'candidate':ly.get(p)} for p in sorted(set(lx)|set(ly)) if lx.get(p)!=ly.get(p)],
  'compiled_added':sorted(set(y.get('compiled_paths',[]))-set(x.get('compiled_paths',[]))),
  'compiled_removed':sorted(set(x.get('compiled_paths',[]))-set(y.get('compiled_paths',[])))}
for values in (aa,bb):
 for t in values.values():t.pop('serialized_structure')
result={'main':A,'candidate':B,'path':P,'main_sha256':hashlib.sha256(blob(A,P)).hexdigest(),
 'candidate_sha256':hashlib.sha256(blob(B,P)).hexdigest(),'changes':changes,
 'main_targets':aa,'candidate_targets':bb,
 'RTE_components_semantic_equal':canon(a.find('RTE'))==canon(b.find('RTE')),
 'scope':'Offline XML structure and Target/Group/File IncludeInBuild inheritance. Not a compiler invocation or MAP proof. Define/option values retained at each level for explicit later reconciliation.'}
OUT.mkdir(parents=True,exist_ok=True)
(OUT/'KEIL_SEMANTIC_AUDIT.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
print(json.dumps({'changes':changes,'rte_equal':result['RTE_components_semantic_equal'],
 'counts':{n:{'main':aa.get(n,{}).get('compiled_count'),'candidate':bb.get(n,{}).get('compiled_count'),'duplicates':bb.get(n,{}).get('duplicate_compiled_paths'),'test_paths':bb.get(n,{}).get('test_compiled_paths')} for n in bb}},ensure_ascii=False))
