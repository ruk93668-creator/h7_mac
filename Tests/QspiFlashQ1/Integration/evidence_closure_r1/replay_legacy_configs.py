from pathlib import Path
import subprocess,io,tarfile,os,json,hashlib,re,shutil
ROOT=Path.cwd();OUT=ROOT/'output/MainlineClosureR1/legacy_all';OUT.mkdir(parents=True,exist_ok=False)
variants={'baseline':'ad559e33c7bb9985be1f5d968069dd32b50ab237','candidate':'f814e1b0582e30470afa54a508c8e5121ac88e3e'}
rows=[]
for variant,revision in variants.items():
 tree=OUT/(variant+'_tree');tree.mkdir()
 data=subprocess.check_output(['git','archive',revision],cwd=ROOT)
 with tarfile.open(fileobj=io.BytesIO(data)) as tar:tar.extractall(tree,filter='data')
 for opt in ('O0','O2'):
  for suite in ('SdramRange','DcmiReplaceTarget','UsbUvcDescriptors'):
   script=tree/'Tests'/suite/'run_tests.py';before=script.read_bytes();text=before.decode('utf-8');assert "'-O0'" in text
   code="from pathlib import Path; p=Path("+repr(str(script))+"); s=p.read_text(encoding='utf-8'); s=s.replace(\"'-O0'\", "+repr(repr('-'+opt))+"); exec(compile(s,str(p),'exec'), {'__name__':'__main__','__file__':str(p)})"
   dest=OUT/variant/opt/suite;dest.mkdir(parents=True)
   result=subprocess.run(['python','-c',code],cwd=tree,capture_output=True)
   (dest/'run.log').write_bytes(result.stdout+result.stderr)
   for name in ('results.json','commands.json'):
    src=script.with_name(name)
    if src.exists():shutil.copyfile(src,dest/name)
   assert script.read_bytes()==before
   rows.append({'variant':variant,'revision':revision,'optimization':opt,'suite':suite,'exit':result.returncode,'command':['python','-c',code],'runner_sha256':hashlib.sha256(before).hexdigest()})
   (OUT/'commands.json').write_text(json.dumps(rows,indent=2)+'\n')
   print(variant,opt,suite,result.returncode,flush=True)
comparison=[]
for opt in ('O0','O2'):
 for suite in ('SdramRange','DcmiReplaceTarget','UsbUvcDescriptors'):
  a=json.loads((OUT/'baseline'/opt/suite/'results.json').read_text(encoding='utf-8'));b=json.loads((OUT/'candidate'/opt/suite/'results.json').read_text(encoding='utf-8'))
  if suite=='SdramRange':same=a['cases']==b['cases'] and a['compiled_values']==b['compiled_values']
  elif suite=='DcmiReplaceTarget':same=a['cases']==b['cases'] and a['summary']==b['summary']
  else:
   def norm(s,v):
    t=str(OUT/(v+'_tree'));s=s.replace(t,'<TREE>').replace(t.replace('\\','/'),'<TREE>');s=re.sub(r'UsbUvcDescriptors_[A-Za-z0-9_]+','UsbUvcDescriptors_<TEMP>',s);return re.sub(r'Ran (\d+) tests in [0-9.]+s',r'Ran \1 tests in <DURATION>s',s)
   same=a['summary']==b['summary'] and a['core_cases']==b['core_cases'] and norm(a['output'],'baseline')==norm(b['output'],'candidate')
  comparison.append({'optimization':opt,'suite':suite,'same_observed_results':same})
(OUT/'comparison.json').write_text(json.dumps(comparison,indent=2)+'\n')
assert all(r['same_observed_results'] for r in comparison),comparison
