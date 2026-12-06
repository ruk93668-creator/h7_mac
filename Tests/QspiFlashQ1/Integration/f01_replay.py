"""F-01: identical USB driver overlays with explicit optimization in every process."""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile

ROOT=Path(__file__).resolve().parents[3]
RUNNERS=('Tests/UsbUvcDescriptors/run_tests.py','Tests/UsbUvcDescriptors/run_string_tests.py')
VARIANTS={'main':'ad559e33c7bb9985be1f5d968069dd32b50ab237',
          'candidate':'f814e1b0582e30470afa54a508c8e5121ac88e3e'}
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('output',type=Path)
args=parser.parse_args()
out=args.output.resolve();out.mkdir(parents=True,exist_ok=False)
sha=lambda b:hashlib.sha256(b).hexdigest()
bindings={p:sha((ROOT/p).read_bytes()) for p in RUNNERS}
observations=[]
for variant,revision in VARIANTS.items():
    tree=out/(variant+'_tree');tree.mkdir()
    archive=subprocess.check_output(['git','archive',revision],cwd=ROOT)
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:tar.extractall(tree,filter='data')
    for p in RUNNERS:shutil.copyfile(ROOT/p,tree/p)
    assert all(sha((tree/p).read_bytes())==h for p,h in bindings.items())
    for profile in ('historical','current-layout'):
        for opt in ('O0','O2'):
            dest=out/'runs'/profile/variant/opt
            command=[sys.executable,str(tree/RUNNERS[0]),'--optimization',opt,
                     '--dependency-profile',profile,'--output-dir',str(dest)]
            result=subprocess.run(command,cwd=tree,capture_output=True)
            (dest/'parent.log').write_bytes(result.stdout+result.stderr)
            record=json.loads((dest/'results.json').read_text())
            commands=json.loads((dest/'commands.json').read_text())
            compile_commands=[c for c in commands if c['phase']=='COMPILE']
            assert compile_commands and all(c['optimization']==['-'+opt] for c in compile_commands)
            assert record['core_command'][record['core_command'].index('--optimization')+1]==opt
            # Child commands also exist when its link fails. Audit them separately.
            child=json.loads((dest/'core/string_commands.json').read_text())
            child_compile=[c for c in child if c['phase']=='COMPILE']
            assert child_compile and all(c['optimization']==['-'+opt] for c in child_compile)
            failures=[]
            for level,journal in [('parent',commands[:-len(child)] if child else commands),('core',child)]:
                for c in journal:
                    if c['returncode']!=0 or (c['phase']=='COMPILE' and 'warning' in c['output'].lower()):
                        failures.append(dict(process=level,stage=c['phase'],returncode=c['returncode'],command=c['argv']))
            observation=dict(variant=variant,revision=revision,optimization=opt,profile=profile,
                             exit=result.returncode,command=command,runner_sha256=bindings,
                             summary=record['summary'],descriptor_cases=record['descriptor_cases'],
                             core_cases=record['core_cases'],failures=failures,
                             compile_commands=len(compile_commands),core_compile_commands=len(child_compile),
                             all_actual_optimizations_match=True)
            (dest/'classification.json').write_text(json.dumps(observation,indent=2)+'\n')
            observations.append(observation)
            (out/'runs.json').write_text(json.dumps(observations,indent=2)+'\n')
            print(profile,variant,opt,record['summary'],flush=True)
    assert all(sha((tree/p).read_bytes())==h for p,h in bindings.items())

comparison=[]
for profile in ('historical','current-layout'):
    for opt in ('O0','O2'):
        a=next(r for r in observations if r['variant']=='main' and r['profile']==profile and r['optimization']==opt)
        b=next(r for r in observations if r['variant']=='candidate' and r['profile']==profile and r['optimization']==opt)
        # Source reads carry emulated addresses/lengths; compare actual observations, not only totals.
        def normalize(value):
            s=json.dumps(value,sort_keys=True)
            for variant in VARIANTS:
                path=str(out/(variant+'_tree'))
                s=s.replace(json.dumps(path)[1:-1],'<TREE>')
            return s
        equal=all(normalize(a[k])==normalize(b[k]) for k in ('summary','descriptor_cases','core_cases'))
        comparison.append(dict(profile=profile,optimization=opt,per_case_equal=equal,
                               same_driver_hashes=a['runner_sha256']==b['runner_sha256']))
(out/'comparison.json').write_text(json.dumps(comparison,indent=2)+'\n')
assert all(r['per_case_equal'] and r['same_driver_hashes'] for r in comparison),comparison
