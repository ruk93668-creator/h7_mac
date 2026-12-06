"""Resolve frozen-main module paths and bind the complete software build input."""
import hashlib
import json
from pathlib import Path
import subprocess
import xml.etree.ElementTree as ET


def cm7_target(project):
    return next(t for t in ET.parse(project).findall('./Targets/Target')
                if t.findtext('TargetName') == 'h7_mac_CM7')


def include_options(root):
    target = cm7_target(root/'MDK-ARM/h7_mac.uvprojx')
    includes = target.findtext('.//Cads/VariousControls/IncludePath').split(';')
    options = []
    for item in includes:
        if item:
            options += ['-I', str((root/'MDK-ARM'/item.replace('\\','/')).resolve())]
    options += ['-I',str(root/'CM7/ApplicationV3/Runtime')]
    config = root/'CM7/BSP/QSPI/bsp_qspi_hal_config.h'
    if config.exists():
        options += ['--preinclude',str(config)]
    return options


def bind_inputs(root, project, target_name):
    sha = lambda b: hashlib.sha256(b).hexdigest()
    files = {}
    for name in ('CM7','CM4','Board','Common','Drivers','Middlewares','ThirdParty','RTE'):
        for p in (root/name).rglob('*'):
            if p.is_file() and p.suffix.lower() in ('.c','.h','.s','.inc','.sct'):
                files[p.relative_to(root).as_posix()] = sha(p.read_bytes())
    for p in (root/'MDK-ARM').rglob('*'):
        if p.is_file() and (p.suffix.lower()=='.sct' or 'RTE' in p.parts):
            files[p.relative_to(root).as_posix()] = sha(p.read_bytes())
    target = next(t for t in ET.parse(project).findall('./Targets/Target')
                  if t.findtext('TargetName')==target_name)
    enabled=[]
    for group in target.findall('./Groups/Group'):
        if group.findtext('./GroupOption/CommonProperty/IncludeInBuild')=='0':
            continue
        for file in group.findall('./Files/File'):
            if file.findtext('./FileOption/CommonProperty/IncludeInBuild')=='0':
                continue
            relative=file.findtext('FilePath')
            path=(project.parent/relative.replace('\\','/')).resolve()
            if not path.is_file():
                raise FileNotFoundError(path)
            enabled.append(dict(path=relative,sha256=sha(path.read_bytes()),type=file.findtext('FileType')))
            if path.is_relative_to(root):
                files[path.relative_to(root).as_posix()]=sha(path.read_bytes())
    return dict(project_sha256=sha(project.read_bytes()),target=target_name,
                target_options_xml_sha256=sha(ET.tostring(target.find('TargetOption'))),
                target_options_xml=ET.tostring(target.find('TargetOption'),encoding='unicode'),
                enabled_files=enabled,source_and_header_sha256=files,
                includes=target.findtext('.//Cads/VariousControls/IncludePath'),
                compiler_controls=target.findtext('.//Cads/VariousControls/MiscControls'))


def relocation_map(legacy_root):
    mapping={'CM7/BSP/bsp_qspi.c':'CM7/BSP/QSPI/bsp_qspi.c',
             'CM7/BSP/bsp_qspi.h':'CM7/BSP/QSPI/bsp_qspi.h'}
    # Mainline's rename inventory is the authority for module relocation.
    diff=subprocess.check_output(['git','diff','--name-status','-M',
        '62b42d7c0b7df9eadafa00953ee8ce1229da9826',
        'ad559e33c7bb9985be1f5d968069dd32b50ab237','--','CM7','Common'],cwd=legacy_root).decode()
    for line in diff.splitlines():
        fields=line.split('\t')
        if fields[0].startswith('R'):mapping[fields[1]]=fields[2]
    return mapping


def adapt_history_profile(tree, legacy_root):
    p=tree/'Tests/ApplicationV3/BoardProfiles/test_only.patch'
    before=p.read_bytes()
    after=before
    for old,new in sorted(relocation_map(legacy_root).items(),key=lambda item:-len(item[0])):
        after=after.replace(old.encode(),new.encode())
    p.write_bytes(after)
    (tree/'history_profile_relocation.json').write_text(json.dumps(dict(
        before=hashlib.sha256(before).hexdigest(),after=hashlib.sha256(after).hexdigest(),
        scope='path literals only; assertions unchanged'),indent=2)+'\n')


def adapt_legacy_tests(tree, optimize, legacy_root):
    """Only rewrite path literals and compiler includes in a disposable test tree."""
    mapping=relocation_map(legacy_root)
    changed={}
    root=tree/'Tests/QspiFlashQ1'
    for p in root.rglob('*'):
        if not p.is_file() or p.suffix not in ('.py','.c','.h','.inc'):
            continue
        before=p.read_bytes()
        s=before.decode('utf-8')
        for old,new in sorted(mapping.items(),key=lambda item:-len(item[0])):
            s=s.replace(old,new)
        if p.name in ('run_tests.py','run_hal_link.py'):
            s=s.replace("'CM7/BSP',", "'CM7/BSP/QSPI',")
            anchor='for inc in '
            i=s.index(anchor)
            options=include_options(tree)
            s=s[:i]+'cc += '+repr(options)+'\n'+s[i:]
            if p.name=='run_tests.py':s=s.replace("'-O0',",repr('-'+optimize)+',')
        after=s.encode('utf-8')
        if before!=after:
            p.write_bytes(after)
            changed[p.relative_to(tree).as_posix()]=dict(before=hashlib.sha256(before).hexdigest(),
                after=hashlib.sha256(after).hexdigest())
    (tree/'legacy_path_adaptation.json').write_text(json.dumps(dict(optimization=optimize,mapping=mapping,files=changed),indent=2)+'\n')
