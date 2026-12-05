"""Run unchanged relevant host regressions against the comment-only working tree."""
import argparse,hashlib,json,os,pathlib,subprocess,sys,datetime
ROOT=pathlib.Path(__file__).resolve().parents[4]
OUT=pathlib.Path('D:/32/STM32H7/h7_mac_wk/output/network_comments_validation_20261205_01/regression')
DEPS='D:/32/STM32H7/h7_mac_wk/output/TempCleanup/C_Temp_20261202_200500/preserved_temp/h7_q11_04dmg4_u/python_deps'
VS='C:/Program Files/Microsoft Visual Studio/2022/Community/Common7/Tools/VsDevCmd.bat'
def sha(b):return hashlib.sha256(b).hexdigest()
def dump(path,v):path.write_text(json.dumps(v,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
def main():
 global OUT
 parser=argparse.ArgumentParser();parser.add_argument('--output',type=pathlib.Path,default=OUT);parser.add_argument('--section',choices=('all','host','cortex'),default='all');args=parser.parse_args();OUT=args.output.resolve()
 if OUT.exists():raise SystemExit('Preserve existing run; output must be new')
 OUT.mkdir(parents=True)
 # Acquire only the native build environment; never publish its contents.
 batch=OUT/'native_vs_environment.cmd'
 batch.write_bytes(('@echo off\r\ncall \"'+VS.replace('/','\\')+'\" -arch=x64 -host_arch=x64 >nul\r\nif errorlevel 1 exit /b 1\r\nset\r\n').replace('\\\"','\"').encode('utf-8'))
 r=subprocess.run(['cmd','/d','/c',str(batch)],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
 if r.returncode:
  (OUT/'environment_setup_stderr.log').write_bytes(r.stderr);raise RuntimeError('Native Visual Studio environment setup failed')
 env={key.upper():value for key,value in os.environ.items()}
 for line in r.stdout.decode('utf-8',errors='replace').splitlines():
  if '=' in line and not line.startswith('='):
   key,value=line.split('=',1);env[key.upper()]=value
 env['PYTHONPATH']=DEPS+os.pathsep+env.get('PYTHONPATH','');env['PYTHONDONTWRITEBYTECODE']='1'
 tracked=[p.decode('utf-8') for p in subprocess.check_output(['git','ls-files','-z'],cwd=ROOT).split(b'\0') if p]
 source=[n for n in tracked if pathlib.Path(n).suffix.lower() in ('.c','.h','.s','.sct','.uvprojx','.py') and not n.startswith('Docs/')]
 before={n:sha((ROOT/n).read_bytes()) for n in source}
 originals={n:(ROOT/n).read_bytes() for n in tracked if n.startswith('Tests/') and pathlib.Path(n).suffix in ('.json','.md')}
 cases=[('e41',['Tests/Ethernet/run_e4_host.py']),('e42',['Tests/Ethernet/run_e4_host.py','--dhcp']),('e5',['Tests/Ethernet/run_e5_host.py']),('e6',['Tests/Ethernet/run_e6_host.py']),('e7',['Tests/Ethernet/run_e6_host.py','--dynamic']),('e7_qvga',['Tests/Ethernet/run_e6_host.py','--dynamic','--qvga']),('application_v3',['Tests/ApplicationV3/run_tests.py',str(OUT/'v3'),'--production']),('performance25',['Tests/Ethernet/UdpVideo/Performance25/run_tests.py',str(OUT/'performance25')])]
 if args.section=='host':cases=cases[:6]
 elif args.section=='cortex':cases=cases[6:]
 report={'section':args.section,'base':subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT).decode().strip(),'identity':'base plus exact source_sha256 comment-only overlay','source_sha256':before,'cases':{},'hardware':'NOT_RUN','restored_historical_reports':[]}
 try:
  for name,args in cases:
   command=[sys.executable,'-B',*args]
   with (OUT/(name+'.log')).open('xb') as log:r=subprocess.run(command,cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
   row={'status':'PASS' if r.returncode==0 else 'FAIL','native_exit':r.returncode,'command':command}
   if name=='application_v3' and (OUT/'v3/results.json').exists():
    values=json.loads((OUT/'v3/results.json').read_text());row.update(total=len(values),passed=sum(bool(x['pass']) for x in values),failed=sum(not x['pass'] for x in values));row['status']='PASS' if r.returncode==0 and row['total']==258 and row['failed']==0 else 'FAIL'
   if name=='performance25' and (OUT/'performance25/results.json').exists():
    values=json.loads((OUT/'performance25/results.json').read_text());rows=values['cases'];row.update(total=len(rows),passed=sum(bool(x['pass']) for x in rows),assertions=sum(x['assertions'] for x in rows),source_stable=values['source_stable']);row['status']='PASS' if r.returncode==0 and row['total']==20 and row['passed']==20 and row['assertions']==25252 and row['source_stable'] else 'FAIL'
   report['cases'][name]=row;dump(OUT/'SUMMARY.json',report);print(json.dumps({'case':name,**row}),flush=True)
 finally:
  for name,data in originals.items():
   p=ROOT/name
   if not p.is_file() or p.read_bytes()!=data:
    generated=OUT/'generated_historical_outputs'/name;generated.parent.mkdir(parents=True,exist_ok=True)
    if p.exists():generated.write_bytes(p.read_bytes())
    p.write_bytes(data);report['restored_historical_reports'].append(name)
 report['source_stable']=before=={n:sha((ROOT/n).read_bytes()) for n in source}
 report['status']='PASS' if report['source_stable'] and len(report['cases'])==len(cases) and all(x['status']=='PASS' for x in report['cases'].values()) else 'FAIL'
 dump(OUT/'SUMMARY.json',report);return 0 if report['status']=='PASS' else 1
if __name__=='__main__':raise SystemExit(main())
