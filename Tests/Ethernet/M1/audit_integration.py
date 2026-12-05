"""Audit frozen product scope and effective Keil inputs without accessing hardware."""
import argparse
import hashlib
import json
import pathlib
import subprocess
import xml.etree.ElementTree as ET

ROOT = pathlib.Path(__file__).resolve().parents[3]
MAIN = '851c1115fe097f7fd2e0bdcaa5f7b3f8c03feb71'
CANDIDATE = '78278968afafe881f8bda2584c490206ef9a191a'
M0 = 'e7c4e2904418d652e4972f772b556ae71367b6d4'


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def product(path):
    return not path.startswith(('Docs/', 'Tests/', 'output/')) and path != '.gitignore'


def project_inputs(data):
    tree = ET.fromstring(data)
    result = {}
    for target in tree.findall('Targets/Target'):
        rows = []
        for group in target.findall('Groups/Group'):
            group_build = group.findtext('GroupOption/CommonProperty/IncludeInBuild', '1')
            for source in group.findall('Files/File'):
                file_build = source.findtext('FileOption/CommonProperty/IncludeInBuild', '1')
                name = source.findtext('FilePath').replace('\\', '/')
                path = (ROOT / 'MDK-ARM' / name).resolve()
                relative = path.relative_to(ROOT).as_posix()
                rows.append({'group': group.findtext('GroupName'), 'path': relative,
                    'file_type': source.findtext('FileType'),
                    'enabled': group_build != '0' and file_build != '0',
                    'group_build': group_build, 'file_build': file_build,
                    'file_options': ET.tostring(source.find('FileOption'), encoding='unicode')
                        if source.find('FileOption') is not None else None})
        option = target.find('TargetOption')
        result[target.findtext('TargetName')] = {
            'files': rows, 'enabled': [row['path'] for row in rows if row['enabled']],
            'compiled_units': [row['path'] for row in rows
                if row['enabled'] and row['file_type'] in ('1', '2')],
            'defines': option.findtext('TargetArmAds/Cads/VariousControls/Define'),
            'include_paths': option.findtext('TargetArmAds/Cads/VariousControls/IncludePath'),
            'scatter': option.findtext('TargetArmAds/LDads/ScatterFile'),
            'link_misc': option.findtext('TargetArmAds/LDads/Misc')}
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('output', type=pathlib.Path)
    args = parser.parse_args()
    changed = [p.decode() for p in git('diff', '--name-only', '-z', MAIN, 'HEAD').split(b'\0') if p]
    product_files = [path for path in changed if product(path)]
    original = json.loads((ROOT / 'Docs/Ethernet/Integration/M0_FILE_CLASSIFICATION.json').read_text(encoding='utf-8'))
    classification = {row['path']: row['category'] for row in original['records']}
    rows = []
    for path in product_files:
        data = (ROOT / path).read_bytes()
        rows.append({'path': path, 'sha256': digest(data), 'bytes': len(data),
            'm0_category': classification.get(path, 'M1_NECESSARY_ADAPT'),
            'kind': 'THIRD_PARTY' if path.startswith('ThirdParty/') else 'PRODUCT'})
    current = project_inputs((ROOT / 'MDK-ARM/h7_mac.uvprojx').read_bytes())
    baseline = project_inputs(git('show', MAIN + ':MDK-ARM/h7_mac.uvprojx'))
    checks = {}
    for core, target in current.items():
        enabled = target['enabled']
        old = baseline[core]['enabled']
        target['added_enabled'] = [p for p in enabled if p not in old]
        target['removed_enabled'] = [p for p in old if p not in enabled]
        checks[core] = {'no_duplicates': len(enabled) == len(set(enabled)),
            'no_test_inputs': all(not p.startswith(('Tests/', 'output/')) for p in enabled),
            'all_main_inputs_preserved': set(old) <= set(enabled),
            'no_acceptance_controller': not any('acceptance' in p.lower() for p in enabled)}
    checks['cm4_input_identity'] = current['h7_mac_CM4']['enabled'] == baseline['h7_mac_CM4']['enabled']
    protected = ('CM4/', 'CM7/BSP/', 'CM7/Media/', 'CM7/Device/', 'Drivers/',
        'Common/Src/ipc_', 'Common/Inc/ipc_', 'Board/', 'MDK-ARM/RTE/')
    protected_changes = [p for p in product_files if p.startswith(protected)]
    official_changes = git('diff', '--name-only', CANDIDATE, 'HEAD', '--', 'ThirdParty/').decode().splitlines()
    checks['protected_main_modules_unchanged'] = not protected_changes
    checks['official_lwip_frozen_bytes'] = not official_changes
    checks['allowlist_only'] = all(row['m0_category'] in (
        'PRODUCT_REQUIRED', 'PRODUCT_ADAPT', 'REVIEW_REQUIRED', 'THIRD_PARTY') or
        row['path'] == 'CM7/ApplicationV3/Core/app_services.h' for row in rows)
    raw_calls = []
    for path in git('ls-files', '-z', 'CM7/').split(b'\0'):
        if not path or not path.endswith((b'.c', b'.h')):
            continue
        name = path.decode()
        for number, line in enumerate((ROOT / name).read_text(encoding='utf-8', errors='replace').splitlines(), 1):
            if 'NetworkService_Request' in line:
                raw_calls.append({'path': name, 'line': number, 'text': line.strip()})
    checks['only_supervisor_resource_calls'] = all(row['path'] in (
        'CM7/ApplicationV3/Tasks/service_tasks.c',
        'CM7/ApplicationV3/Services/Network/network_service.c',
        'CM7/ApplicationV3/Services/Network/network_service.h') for row in raw_calls)
    def passing(value):
        return all(value.values()) if isinstance(value, dict) else value
    report = {'status': 'PASS' if all(passing(v) for v in checks.values()) else 'FAIL',
        'main': MAIN, 'm0': M0, 'frozen_candidate': CANDIDATE,
        'source_commit': git('rev-parse', 'HEAD').decode().strip(), 'checks': checks,
        'product_files': rows, 'keil': current, 'baseline_keil': baseline,
        'protected_changes': protected_changes, 'official_changes': official_changes,
        'network_resource_calls': raw_calls, 'hardware': 'NOT_RUN'}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'status': report['status'], 'checks': checks,
        'product_files': len(rows), 'enabled_project_items': {k: len(v['enabled']) for k, v in current.items()},
        'compiled_units': {k: len(v['compiled_units']) for k, v in current.items()}}, ensure_ascii=False))
    return report['status'] != 'PASS'


if __name__ == '__main__':
    raise SystemExit(main())
