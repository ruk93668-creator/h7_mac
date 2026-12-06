"""ARMCC5 H3 software build. No download flags or board APIs are used."""
from pathlib import Path
import argparse
import json
import os
import re
import subprocess
import time
import xml.etree.ElementTree as ET
from prepare import ROOT, BASELINE, TARGET, NAME, prepare, save, sha

UV4 = Path("D:/32/UV4/UV4.exe")


def audit_project(project, manifest):
    tree = ET.parse(project)
    target = tree.find('Targets/Target')
    c = target.find('TargetOption/TargetArmAds/Cads/VariousControls')
    rows = []
    for group in target.findall('Groups/Group'):
        for file in group.findall('Files/File'):
            rows.append({'group': group.findtext('GroupName'), 'file': file.findtext('FileName'),
                         'path': file.findtext('FilePath'),
                         'group_options': ET.tostring(group.find('GroupOption'), encoding='unicode') if group.find('GroupOption') is not None else None,
                         'file_options': ET.tostring(file.find('FileOption'), encoding='unicode') if file.find('FileOption') is not None else None})
    text = Path(project).read_text(encoding='utf-8')
    checks = {
        'one_cm7_target': len(tree.findall('Targets/Target')) == 1 and target.findtext('TargetName') == TARGET,
        'no_old_acceptance_control': not any(v in text for v in ('acceptance_control_tasks', 'ControlTask_Create=', 'network_board_acceptance', 'program_cm4.ini')),
        'original_control_tasks_once': sum(r['file'] == 'service_tasks.c' for r in rows) == 1,
        'one_registry_variant': sum(Path(r['path']).name == 'app_services.c' for r in rows) == 1,
        'one_pool_variant': sum(Path(r['path']).name == 'queue_pool.c' for r in rows) == 1,
        'one_test_service': sum(r['file'] == 'h3_test_service.c' for r in rows) == 1,
        'one_control_bridge': sum(r['file'] == 'h3_control_bridge.c' for r in rows) == 1,
        'preincluded_derived_identity': 'derived/include/runtime_event.h' in (c.findtext('MiscControls') or '').replace('\\','/'),
        'download_on_debug_disabled': target.findtext('TargetOption/Utilities/Flash1/UpdateFlashBeforeDebugging') == '0',
        'external_flash_script_empty': not target.findtext('TargetOption/Utilities/Flash4'),
        'external_program_hooks_disabled': all(n.text in (None,'0') for n in target.iter() if re.fullmatch(r'RunUserProg\d+', n.tag)),
    }
    if not all(checks.values()):
        raise ValueError('Project isolation audit: '+str(checks))
    return {'status':'PASS','checks':checks,'target_compile_controls':ET.tostring(c,encoding='unicode'), 'units':rows}


def build(destination):
    destination = Path(destination).resolve()
    manifest = prepare(destination)
    project = Path(manifest['project'])
    source = destination/'source'
    save(destination/'project_configuration_audit.json', audit_project(project,manifest))
    command = [str(UV4), '-j0', '-r', str(project), '-t', TARGET, '-o', str(destination/'build.log')]
    save(destination/'build_command.json', {'argv':command,'cwd':str(project.parent),'baseline':BASELINE,
                                         'automatic_flash':False,'hardware':'NOT_RUN'})
    original_rte = {p.relative_to(source).as_posix():sha(p) for p in (source/'MDK-ARM/RTE').rglob('RTE_Components.h')}
    startup = subprocess.STARTUPINFO()
    startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startup.wShowWindow = 0
    start = time.time()
    completed = subprocess.run(command,cwd=project.parent,startupinfo=startup,
                               creationflags=subprocess.CREATE_NO_WINDOW,timeout=1200)
    log = destination/'build.log'
    text = log.read_text(errors='replace') if log.exists() else ''
    diagnostics = re.findall(r'(\d+) Error\(s\), (\d+) Warning\(s\)', text)
    sizes = re.findall(r'Program Size: Code=(\d+) RO-data=(\d+) RW-data=(\d+) ZI-data=(\d+)',text)
    artifacts = {}
    for suffix in ('axf','hex','map'):
        path = destination/'artifacts'/(NAME+'.'+suffix)
        artifacts[suffix] = {'path':str(path),'exists':path.exists(),
                             'fresh':path.exists() and path.stat().st_mtime >= start-1,
                             'sha256':sha(path) if path.exists() else None}
    # Compare original bytes both in the product worktree and in the frozen snapshot.
    changed = [name for name,value in manifest['product_sha256'].items()
               if sha(ROOT/name) != value or sha(source/name) != value]
    rte_changes = [name for name,value in original_rte.items() if sha(source/name) != value]
    ok = (completed.returncode == 0 and bool(diagnostics) and diagnostics[-1] == ('0','0')
          and all(v['fresh'] for v in artifacts.values()) and not changed and not rte_changes)
    result = {'status':'PASS' if ok else 'FAIL','native_exit':completed.returncode,
              'diagnostics':diagnostics,'size':dict(zip(('code','ro','rw','zi'),map(int,sizes[-1]))) if sizes else None,
              'artifacts':artifacts,'product_changed':changed,'snapshot_rte_changed':rte_changes,
              'build_log_sha256':sha(log) if log.exists() else None, 'hardware':'NOT_RUN'}
    save(destination/'build_result.json',result)
    print(json.dumps(result,ensure_ascii=False),flush=True)
    return ok


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('destination',type=Path)
    args=parser.parse_args()
    raise SystemExit(0 if build(args.destination) else 1)
