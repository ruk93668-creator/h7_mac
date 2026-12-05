"""M1 reproducible software matrix. Never download, reset or access a board."""
import argparse,copy,datetime,hashlib,json,os,pathlib,re,subprocess,sys,time,xml.etree.ElementTree as ET
ROOT=pathlib.Path(__file__).resolve().parents[3]
UV4=pathlib.Path('D:/32/UV4/UV4.exe')
MAIN='851c1115fe097f7fd2e0bdcaa5f7b3f8c03feb71'
DEPS='D:/32/STM32H7/h7_mac_wk/output/TempCleanup/C_Temp_20261202_200500/preserved_temp/h7_q11_04dmg4_u/python_deps'
def sha(p):return hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()
def write(p,x):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(x,ensure_ascii=False,indent=2)+'\n',encoding='utf-8',newline='\n')
def git(*args,cwd=ROOT):return subprocess.check_output(['git',*args],cwd=cwd)
def source_manifest():
 names=sorted({p.decode('utf-8') for p in git('ls-files','--cached','--others','--exclude-standard','-z').split(b'\0') if p})
 return {n:sha(ROOT/n) for n in names if (ROOT/n).is_file() and not n.startswith(('Docs/','output/')) and not (n.startswith('MDK-ARM/_m1_') and n.endswith('.uvprojx'))}
def native_env(out):
 env={k.upper():v for k,v in os.environ.items()};env['PYTHONPATH']=DEPS+os.pathsep+env.get('PYTHONPATH','');env['PYTHONDONTWRITEBYTECODE']='1'
 batch=out/'vs_environment.cmd';batch.write_text('@echo off\ncall "C:\\Program Files\\Microsoft Visual Studio\\2022\\Community\\Common7\\Tools\\VsDevCmd.bat" -arch=x64 -host_arch=x64 >nul\nif errorlevel 1 exit /b 1\nset\n',encoding='ascii',newline='\r\n')
 r=subprocess.run(['cmd','/d','/c',str(batch)],capture_output=True);(out/'vs_setup_stderr.log').write_bytes(r.stderr)
 if r.returncode:raise RuntimeError('Native VS setup failed')
 for line in r.stdout.decode('utf-8',errors='replace').splitlines():
  if '=' in line and not line.startswith('='):
   k,v=line.split('=',1);env[k.upper()]=v
 return env

def compile_formal(out,core,mode,keep_both=True):
 out.mkdir();original=ROOT/'MDK-ARM/h7_mac.uvprojx';tree=ET.fromstring(original.read_bytes());ts=tree.find('Targets');t=next(n for n in ts if n.findtext('TargetName')==core)
 if not keep_both:
  for other in list(ts):
   if other is not t:ts.remove(other)
 # Preserve both Targets to validate actual product multi-target exclusions.
 changed=[]
 for flag in tree.iter():
  if re.fullmatch(r'RunUserProg[0-9]+',flag.tag) and flag.text!='0':changed.append({'field':flag.tag,'before':flag.text,'after':'0'});flag.text='0'
 c=t.find('TargetOption/TargetCommonOption');name=c.findtext('OutputName')
 for f in ('OutputDirectory','ListingPath'):c.find(f).text=str(out)+'\\'
 c.find('CreateHexFile').text='1';c.find('CreateBatchFile').text='1'
 if core=='h7_mac_CM7':
  d=t.find('TargetOption/TargetArmAds/Cads/VariousControls/Define');assert 'APP_VIDEO_MJPEG_MODE=1' in d.text;d.text=d.text.replace('APP_VIDEO_MJPEG_MODE=1','APP_VIDEO_MJPEG_MODE='+str(mode))
 project=ROOT/'MDK-ARM'/('_m1_'+out.name+'.uvprojx');assert not project.exists();ET.ElementTree(tree).write(project,encoding='utf-8',xml_declaration=True)
 rte={p:p.read_bytes() for p in (ROOT/'MDK-ARM/RTE').rglob('RTE_Components.h')}
 batch=ROOT/'MDK-ARM'/(core+'.BAT');batch_before=batch.read_bytes() if batch.exists() else None
 before=source_manifest();command=[str(UV4),'-j0','-r',str(project),'-t',core,'-o',str(out/'build.log')]
 write(out/'command.json',{'argv':command,'cwd':str(project.parent),'two_original_targets_preserved':keep_both,'selected_target':core,'raw_mode':mode,'disabled_external_hooks':changed,'original_project_sha256':sha(original),'generated_project_sha256':sha(project),'hardware':'NOT_RUN'})
 startup=subprocess.STARTUPINFO();startup.dwFlags|=subprocess.STARTF_USESHOWWINDOW;startup.wShowWindow=0
 start=time.time()
 try:r=subprocess.run(command,cwd=project.parent,startupinfo=startup,creationflags=subprocess.CREATE_NO_WINDOW,timeout=1200)
 finally:
  for p,b in rte.items():
   if p.read_bytes()!=b:p.write_bytes(b)
  if batch.exists():
   (out/'compiler_commands.BAT').write_bytes(batch.read_bytes())
   if batch_before is None:batch.unlink()
   else:batch.write_bytes(batch_before)
 text=(out/'build.log').read_text(errors='replace') if (out/'build.log').exists() else ''
 diag=re.findall(r'(\d+) Error\(s\), (\d+) Warning\(s\)',text);size=re.findall(r'Program Size: Code=(\d+) RO-data=(\d+) RW-data=(\d+) ZI-data=(\d+)',text)
 artifacts={}
 for ext in ('axf','hex','map'):
  p=out/(name+'.'+ext);artifacts[ext]={'path':str(p),'exists':p.exists(),'fresh':p.exists() and p.stat().st_mtime>=start-1,'sha256':sha(p) if p.exists() else None}
 # Generated project is a reviewable build input; keep it outside tracked product tree.
 (out/'generated.uvprojx').write_bytes(project.read_bytes());project.unlink()
 after=source_manifest();stable=all(after.get(n)==h for n,h in before.items())
 generated={n:h for n,h in after.items() if n not in before}
 ok=r.returncode==0 and diag and diag[-1]==('0','0') and all(a['fresh'] for a in artifacts.values()) and stable
 row={'status':'PASS' if ok else 'FAIL','native_exit':r.returncode,'errors':int(diag[-1][0]) if diag else None,'warnings':int(diag[-1][1]) if diag else None,'size':dict(zip(('code','ro','rw','zi'),map(int,size[-1]))) if size else None,'artifacts':artifacts,'source_stable':stable,'source_integrity_definition':'All frozen pre-run input bytes unchanged; new generated files recorded separately','generated_paths':generated,'changed_inputs':[n for n,h in before.items() if after.get(n)!=h],'source_sha256':before,'two_targets_preserved':keep_both,'hardware':'NOT_RUN'}
 write(out/'result.json',row);print(json.dumps({k:row[k] for k in ('status','native_exit','errors','warnings','size','source_stable')}) ,flush=True);return row

def main():
 global DEPS
 p=argparse.ArgumentParser();p.add_argument('--section',choices=('formal','independent','host','mainline'),required=True);p.add_argument('--output',type=pathlib.Path,required=True);p.add_argument('--case');p.add_argument('--deps',type=pathlib.Path,default=pathlib.Path(os.environ.get('M1_PYTHON_DEPS',DEPS)));args=p.parse_args();DEPS=str(args.deps.resolve());out=args.output.resolve();out.mkdir(parents=True,exist_ok=False)
 before=source_manifest();report={'source_commit':git('rev-parse','HEAD').decode().strip(),'source_sha256':before,'section':args.section,'results':{},'hardware':'NOT_RUN'};env=native_env(out)
 # Preserve tracked historical reports that old runners regenerate.
 reports={n:(ROOT/n).read_bytes() for n in before if n.startswith('Tests/') and pathlib.Path(n).suffix in ('.json','.md')}
 def run(key,cmd):
  log=out/(key+'.log')
  with log.open('xb') as f:r=subprocess.run([str(x) for x in cmd],cwd=ROOT,env=env,stdout=f,stderr=subprocess.STDOUT)
  row={'status':'PASS' if r.returncode==0 else 'FAIL','native_exit':r.returncode,'command':[str(x) for x in cmd],'log':str(log),'log_sha256':sha(log)}
  report['results'][key]=row;write(out/'results.json',report);print(key,row['status'],r.returncode,flush=True)
 try:
  if args.section=='formal':
   for key,core,mode in (('cm7_jpeg','h7_mac_CM7',1),('cm7_raw','h7_mac_CM7',0),('cm4','h7_mac_CM4',1)):
    if not args.case or args.case==key:report['results'][key]=compile_formal(out/key,core,mode,True);write(out/'results.json',report)
  elif args.section=='independent':
   for flag in ('--e35','--e4','--e42','--e5','--e6','--e7','--e7-v1','--e7-v1-axi','--e7-v1-qvga'):
    key=flag[2:].replace('-','_')
    if not args.case or args.case==key:run(key,[sys.executable,'-B','Tests/Ethernet/build_firmware.py',flag])
  elif args.section=='host':
   cases={'e41':['Tests/Ethernet/run_e4_host.py'],'e42':['Tests/Ethernet/run_e4_host.py','--dhcp'],'e5':['Tests/Ethernet/run_e5_host.py'],'e6':['Tests/Ethernet/run_e6_host.py'],'e7':['Tests/Ethernet/run_e6_host.py','--dynamic'],'e7_qvga':['Tests/Ethernet/run_e6_host.py','--dynamic','--qvga'],'phy_dma_mac':['cmd','/d','/c','Tests\\Ethernet\\run_host.cmd'],'application_v3':['Tests/ApplicationV3/run_tests.py',out/'v3','--production'],'m1_supervisor':['Tests/ApplicationV3/NetworkSupervisor/run_tests.py',out/'supervisor'],'performance25':['Tests/Ethernet/UdpVideo/Performance25/run_tests.py',out/'performance25'],'udp_receiver':['Tests/Ethernet/UdpVideo/test_udp_video_receiver.py'],'e6_peer':['Tests/Ethernet/test_e6_peer.py'],'rtp_u0':['Tests/Ethernet/RtpJpegAudit/test_protocol.py'],'rtp_r1':['Tests/Ethernet/RtpJpegAudit/R1/run_r1.py'],'rtp_r11':['Tests/Ethernet/RtpJpegAudit/R1_1/run_r11.py','--tshark','C:/Program Files/Wireshark/tshark.exe']}
   for key,cmd in cases.items():
    if not args.case or args.case==key:run(key,cmd if key=='phy_dma_mac' else [sys.executable,'-B',*cmd])
  else:
   cases={key:[sys.executable,'-B','Tests/ApplicationV3/'+folder+'/run_tests.py',out/key] for key,folder in [('media_lease','MediaLease'),('dispatcher','FrameDispatcher'),('network_camera','NetworkCameraAdvance'),('storage_fs','StorageFs'),('uvc_reader','UvcReader')]}
   cases.update({'oled':[sys.executable,'-B','Tests/OledAsyncAcceptance/run_tests.py','--deps',DEPS],
    'oled_ui':[sys.executable,'-B','Tests/OledMonitor/run_tests.py','--ui2'],
    'ipc_v2':[sys.executable,'-B','Tests/IpcV2/run_tests.py'],
    'ipc_runtime':[sys.executable,'-B','Tests/IpcRuntime/run_tests.py'],
    'ipc_status_legacy':[sys.executable,'-B','Tests/IpcStatus/run_tests.py'],
    'uvc_lifecycle':[sys.executable,'-B','Tests/UvcLifecycle/run_tests.py'],
    'uvc_streaming':[sys.executable,'-B','Tests/UvcStreaming/run_tests.py'],
    'sdram_range':[sys.executable,'-B','Tests/SdramRange/run_tests.py']})
   for key,cmd in cases.items():
    if not args.case or args.case==key:run(key,cmd)
 finally:
  generated=[]
  for name,data in reports.items():
   target=ROOT/name
   if not target.exists() or target.read_bytes()!=data:
    if target.exists():p=out/'generated_historical_reports'/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(target.read_bytes())
    target.write_bytes(data);generated.append(name)
  report['historical_reports_restored']=generated
 after=source_manifest();report['source_stable']=all(after.get(n)==h for n,h in before.items())
 report['source_integrity_definition']='All frozen pre-run input bytes unchanged; new generated files recorded separately'
 report['changed_inputs']=[n for n,h in before.items() if after.get(n)!=h]
 report['generated_paths']={n:h for n,h in after.items() if n not in before}
 report['status']='PASS' if report['results'] and report['source_stable'] and all(r['status']=='PASS' for r in report['results'].values()) else 'FAIL'
 write(out/'results.json',report);return 0 if report['status']=='PASS' else 1
if __name__=='__main__':raise SystemExit(main())
