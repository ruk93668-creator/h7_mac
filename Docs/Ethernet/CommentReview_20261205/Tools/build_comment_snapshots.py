"""Build frozen before/after source snapshots; never download or access a board."""
import argparse,datetime,hashlib,json,pathlib,re,subprocess,time,xml.etree.ElementTree as ET
ROOT=pathlib.Path(__file__).resolve().parents[4]
BASE='85353f47c2ded5f393ef2f3c9b7eeb5128d6b6eb'
UV4=pathlib.Path('D:/32/UV4/UV4.exe')
def sha(data):return hashlib.sha256(data).hexdigest()
def git(*a):return subprocess.check_output(['git',*a],cwd=ROOT)
def write(p,v):p.write_text(json.dumps(v,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
def snapshot(out,phase):
 source=out/'source';source.mkdir()
 entries=[]
 for raw in git('ls-tree','-r','-z',BASE).split(b'\0'):
  if not raw:continue
  meta,name=raw.split(b'\t',1);mode,kind,oid=meta.decode().split();name=name.decode('utf-8')
  if name.startswith('Docs/'):continue
  assert kind=='blob';entries.append((name,oid))
 contents={}
 if phase=='before':
  oids=sorted({o for _,o in entries});batch=subprocess.run(['git','cat-file','--batch'],cwd=ROOT,input=('\n'.join(oids)+'\n').encode(),capture_output=True,check=True).stdout
  pos=0
  for oid in oids:
   end=batch.index(b'\n',pos);header=batch[pos:end].decode().split();assert header[:2]==[oid,'blob'];n=int(header[2]);contents[oid]=batch[end+1:end+1+n];pos=end+n+2
  assert pos==len(batch)
 hashes={}
 for name,oid in entries:
  content=contents[oid] if phase=='before' else (ROOT/name).read_bytes()
  p=source/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(content);hashes[name]=sha(content)
 write(out/'SOURCE_MANIFEST.json',{'base':BASE,'phase':phase,'input_identity':'Git BASE blobs' if phase=='before' else 'BASE tracked paths plus exact comment-only working bytes','files':hashes,'excluded':'Docs history/evidence are not build inputs','hardware':'NOT_RUN'})
 return source,hashes

def build(source,phase_out,key,target,jpeg,hashes):
 out=phase_out/key;out.mkdir();tree=ET.fromstring((source/'MDK-ARM/h7_mac.uvprojx').read_bytes());t=next(x for x in tree.findall('Targets/Target') if x.findtext('TargetName')==target)
 targets=tree.find('Targets')
 for other in list(targets):
  if other is not t:targets.remove(other)
 common=t.find('TargetOption/TargetCommonOption');name=common.findtext('OutputName');config_changes=[]
 for flag in tree.iter():
  if re.fullmatch(r'RunUserProg[0-9]+',flag.tag) and flag.text!='0':config_changes.append({'tag':flag.tag,'old':flag.text,'new':'0'});flag.text='0'
 common.find('CreateBatchFile').text='1';common.find('CreateHexFile').text='1'
 for field in ('OutputDirectory','ListingPath'):common.find(field).text=str(out)+'\\'
 if target=='h7_mac_CM7':
  d=t.find('TargetOption/TargetArmAds/Cads/VariousControls/Define');assert 'APP_VIDEO_MJPEG_MODE=1' in d.text;d.text=d.text.replace('APP_VIDEO_MJPEG_MODE=1','APP_VIDEO_MJPEG_MODE='+str(jpeg))
 project=source/'MDK-ARM'/('_comment_compare_'+key+'.uvprojx');ET.ElementTree(tree).write(project,encoding='utf-8',xml_declaration=True)
 command=[str(UV4),'-j0','-r',str(project),'-t',target,'-o',str(out/'build.log')]
 write(out/'COMMAND.json',{'argv':command,'cwd':str(project.parent),'changes_to_generated_copy_only':{'outputs':str(out),'video_mode':jpeg if target=='h7_mac_CM7' else 'unchanged','all_external_hooks_disabled':True,'disabled_hook_fields':config_changes,'CreateBatchFile':1,'CreateHexFile':1,'single_selected_target':True},'original_project_sha256':sha((source/'MDK-ARM/h7_mac.uvprojx').read_bytes()),'generated_project_sha256':sha(project.read_bytes()),'board_access':False})
 rte={p:p.read_bytes() for p in (source/'MDK-ARM/RTE').rglob('RTE_Components.h')}
 startup=subprocess.STARTUPINFO();startup.dwFlags|=subprocess.STARTF_USESHOWWINDOW;startup.wShowWindow=0
 started=time.time();exc=None
 try:completed=subprocess.run(command,cwd=project.parent,startupinfo=startup,creationflags=subprocess.CREATE_NO_WINDOW,timeout=900);code=completed.returncode
 except Exception as error:code=None;exc=repr(error)
 finally:
  for p,data in rte.items():
   if p.read_bytes()!=data:p.write_bytes(data)
 log=(out/'build.log').read_text(errors='replace') if (out/'build.log').is_file() else ''
 diagnostics=re.search(r'(\d+) Error\(s\), (\d+) Warning\(s\)',log)
 size=re.search(r'Program Size: Code=(\d+) RO-data=(\d+) RW-data=(\d+) ZI-data=(\d+)',log)
 artifacts={}
 for ext in ('axf','hex','map'):
  p=out/(name+'.'+ext)
  artifacts[ext]={'path':str(p),'exists':p.is_file(),'fresh':p.is_file() and p.stat().st_mtime>=started-1,'sha256':sha(p.read_bytes()) if p.is_file() else None}
 changed=[n for n,h in hashes.items() if sha((source/n).read_bytes())!=h]
 ok=code==0 and diagnostics is not None and diagnostics.groups()==('0','0') and all(v['fresh'] for v in artifacts.values()) and not changed
 report={'status':'PASS' if ok else 'FAIL','base':BASE,'phase':phase_out.name,'profile':key,'target':target,'native_exit':code,'exception':exc,'errors':int(diagnostics[1]) if diagnostics else None,'warnings':int(diagnostics[2]) if diagnostics else None,'size':dict(zip(('code','ro','rw','zi'),map(int,size.groups()))) if size else None,'artifacts':artifacts,'snapshot_inputs_unchanged':not changed,'changed_inputs':changed,'hardware':'NOT_RUN'}
 write(out/'BUILD_RESULT.json',report);print(json.dumps({k:report[k] for k in ('status','phase','profile','native_exit','errors','warnings','size')},ensure_ascii=False),flush=True)
 return ok

def main():
 a=argparse.ArgumentParser();a.add_argument('--phase',choices=('before','after'),required=True);a.add_argument('--output',type=pathlib.Path,required=True);args=a.parse_args();out=args.output.resolve()
 if out.exists():a.error('Output must not exist; preserve previous evidence')
 out.mkdir(parents=True);source,hashes=snapshot(out,args.phase)
 result=[]
 for key,target,jpeg in [('cm7_jpeg','h7_mac_CM7',1),('cm7_raw','h7_mac_CM7',0),('cm4','h7_mac_CM4',1)]:result.append(build(source,out,key,target,jpeg,hashes))
 write(out/'SUMMARY.json',{'status':'PASS' if all(result) else 'FAIL','base':BASE,'phase':args.phase,'profiles':dict(zip(('cm7_jpeg','cm7_raw','cm4'),result)),'hardware':'NOT_RUN'})
 return 0 if all(result) else 1
if __name__=='__main__':raise SystemExit(main())
