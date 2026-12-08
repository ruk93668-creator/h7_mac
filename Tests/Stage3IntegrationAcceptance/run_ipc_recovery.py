"""Current-config IPC recovery checks; no production or legacy-test edits."""
import argparse, json, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
parser = argparse.ArgumentParser()
parser.add_argument('output', type=Path)
parser.add_argument('--deps', type=Path, required=True)
args = parser.parse_args()
sys.path.insert(0, str(args.deps))
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_MCLASS, UC_MODE_THUMB
from unicorn.arm_const import UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_R0, UC_ARM_REG_PC
from elftools.elf.elffile import ELFFile
args.output.mkdir(parents=True, exist_ok=True)
commands, results = [], []
cc = Path('D:/32/ARM/ARMCC/Bin/armcc.exe')
def run(command):
    command = list(map(str, command))
    p = subprocess.run(command, cwd=ROOT, capture_output=True)
    text = (p.stdout+p.stderr).decode(errors='replace')
    commands.append(dict(command=command, exit=p.returncode, output=text))
    (args.output/'commands.json').write_text(json.dumps(commands, indent=2))
    if p.returncode or 'warning:' in text.lower(): raise RuntimeError(text)
for role in ['CM7', 'CM4']:
    for opt in ['O0','O2']:
        folder = args.output/(role+'_'+opt)
        folder.mkdir(exist_ok=True)
        flags = [cc,'--cpu','Cortex-M7' if role=='CM7' else 'Cortex-M4','--c99','-'+opt,'-DCORE_'+role,'-DIPC_CORE_TEST']
        for inc in ['Tests/IpcV2/stubs','Common/Framework/Inc','Common/IPC/Inc','Common/Inc','Common/Media/Inc','Common/Runtime/Inc',role+'/Platform/IPC',role+'/Platform/Time',role+'/Service/IPC']:
            flags += ['-I',ROOT/inc]
        objects=[]
        for src in ['Tests/Stage3IntegrationAcceptance/ipc_recovery_test.c','Common/IPC/Src/ipc_core.c','Common/IPC/Src/ipc_shared.c','Common/IPC/Src/ipc_runtime.c','Common/IPC/Src/ipc_application.c']:
            obj=folder/(Path(src).stem+'.o');run(flags+['-c',ROOT/src,'-o',obj]);objects.append(obj)
        image=folder/'test.axf'
        run([cc.with_name('armlink.exe'),*objects,'--entry','Stage3_IpcRun','--scatter',ROOT/'Tests/IpcRuntime/test.sct','--no_scanlib','-o',image])
        with image.open('rb') as f:
            elf=ELFFile(f);entry=elf.header['e_entry']
            sections=[(s['sh_addr'],s.data()) for s in elf.iter_sections() if s['sh_flags']&2 and s['sh_type']=='SHT_PROGBITS' and s['sh_size']]
        for case in [0,1]:
            u=Uc(UC_ARCH_ARM,UC_MODE_THUMB|UC_MODE_MCLASS)
            for address,size in [(0x08000000,0x100000),(0x20000000,0x20000),(0x38000000,0x1000),(0x01000000,0x1000)]:u.mem_map(address,size)
            for address,data in sections:u.mem_write(address,data)
            u.reg_write(UC_ARM_REG_SP,0x2001fff0);u.reg_write(UC_ARM_REG_LR,0x01000001);u.reg_write(UC_ARM_REG_R0,case)
            error=None
            try:u.emu_start(entry|1,0x01000000,count=5000000)
            except Exception as exc:error=str(exc)
            line=u.reg_read(UC_ARM_REG_R0)
            passed=not error and line==0 and u.reg_read(UC_ARM_REG_PC)==0x01000000
            row=dict(role=role,optimization=opt,case=case,passed=passed,failure_line=line,error=error)
            results.append(row);print(row,flush=True)
(args.output/'results.json').write_text(json.dumps(results,indent=2))
raise SystemExit(not all(r['passed'] for r in results))
