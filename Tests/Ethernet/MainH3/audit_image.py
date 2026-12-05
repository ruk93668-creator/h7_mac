"""Inspect linked H3 ELF/MAP and the complete frozen-input manifest offline."""
from pathlib import Path
import argparse
import json
import re
from elftools.elf.elffile import ELFFile
from prepare import ROOT, NAME, save, sha


def audit(directory):
    directory = Path(directory).resolve()
    manifest = json.loads((directory/'input_manifest.json').read_text('utf-8'))
    source = directory/'source'
    axf = directory/'artifacts'/(NAME+'.axf')
    map_path = axf.with_suffix('.map')
    with axf.open('rb') as handle:
        elf = ELFFile(handle)
        all_symbols = [{'name':symbol.name,'address':int(symbol['st_value']),'bytes':int(symbol['st_size']),
                        'binding':symbol['st_info']['bind'],'type':symbol['st_info']['type']}
                       for symbol in elf.get_section_by_name('.symtab').iter_symbols() if symbol.name]
        by_name = {}
        for symbol in all_symbols:
            by_name.setdefault(symbol['name'], []).append(symbol)
        symbols = {name:rows[0] for name,rows in by_name.items()}
        regions = [{'name':section.name,'address':int(section['sh_addr']),'bytes':int(section['sh_size']),
                    'type':section['sh_type'],'flags':int(section['sh_flags'])}
                   for section in elf.iter_sections() if section['sh_flags'] & 2]
    text = map_path.read_text(errors='replace')
    map_regions = {name:{'address':int(address,16),'bytes':int(size,16),'capacity':int(capacity,16)}
                   for name,address,size,capacity in re.findall(
                       r'Execution Region (\S+) \(Exec base: (0x[0-9a-fA-F]+), Load base: 0x[0-9a-fA-F]+, Size: (0x[0-9a-fA-F]+), Max: (0x[0-9a-fA-F]+)',text)}
    fixed_regions = {'RW_SDMMC_DMA':(0x24000000,0x8000),
                     'RW_ETHERNET_DMA':(0x24078000,0x3100),
                     'RW_ETHERNET_CPU':(0x24010000,0xA8E0),
                     'RW_NETWORK_JPEG':(0x24020000,0xF000),
                     'RW_ETH_MDIO_FAULT':(0x2001FFC0,0x2C),'RW_SHARED':(0x38000000,0x140)}
    required = ('ControlTask_Create','AppV3_ControlRun','AppV3_ServiceRun','AppV3_CreateThread',
                'H3Test_Run','H3Test_Init','H3Control_Poll','g_h3_command','g_h3_status',
                'g_h3_test_service','AppV3Supervisor_StartNetwork','AppV3Supervisor_StopNetwork',
                'NetworkService_RequestConfig','AppV3_NetworkRun','s_h3_test_stack','s_control_stack',
                's_task_controls','s_services','s_slots','s_network_stack','s_jpeg')
    changed = [name for name,value in manifest['product_sha256'].items()
               if sha(ROOT/name) != value or sha(source/name) != value]
    snapshot_tests_stable = all(sha(source/name) == value for name,value in manifest['temporary_sha256'].items())
    dependencies = []
    missing_identity = []
    for path in (directory/'artifacts').glob('*.d'):
        data = path.read_text(errors='replace').replace('\\','/')
        # Assembly has no C identity arrays. Every actual C compilation must see the same preinclude.
        if re.search(r'\.(?:s|S)(?:\s|$)',data):
            continue
        dependencies.append({'path':str(path),'sha256':sha(path)})
        if 'derived/include/runtime_event.h' not in data:
            missing_identity.append(str(path))
    checks = {
        'frozen_product_bytes_unchanged':not changed,
        'snapshot_test_inputs_unchanged':snapshot_tests_stable,
        'all_actual_c_dependencies_use_derived_identity':len(dependencies)>100 and not missing_identity,
        'required_symbols_present':all(name in symbols for name in required),
        'watch_command_value_abi_32_bytes':symbols.get('g_h3_command',{}).get('bytes')==32,
        'no_legacy_acceptance_control':not any(name in symbols for name in ('UdpAcceptance_ControlRun','UdpAcceptanceControlTask_Create','NetworkAcceptance_Run')),
        'control_stack_unchanged_768_words':symbols.get('s_control_stack',{}).get('bytes') == 3072,
        'test_stack_768_words':symbols.get('s_h3_test_stack',{}).get('bytes') == 3072,
        'network_stack_2048_words':symbols.get('s_network_stack',{}).get('bytes') == 8192,
        'seven_static_task_controls':symbols.get('s_task_controls',{}).get('bytes') == 7*76,
        'jpeg_address_and_capacity_unchanged':sum(s['address']==0x24020000 and s['bytes']==61440 for s in by_name.get('s_jpeg',[])) == 1,
        'real_supervisor_wrapper_linked':('i.$Sub$$AppV3Supervisor_Poll' in symbols and
            symbols.get('AppV3Supervisor_Poll',{}).get('type')=='STT_FUNC'),
        'real_supervisor_body_retained':(symbols.get('$Super$$AppV3Supervisor_Poll',{}).get('type')=='STT_FUNC' and
            symbols.get('AppV3Supervisor_Poll',{}).get('address') != symbols.get('$Super$$AppV3Supervisor_Poll',{}).get('address')),
        'dtcm_within_existing_region':(map_regions.get('RW_IRAM1',{}).get('address')==0x20000000 and
            0 < map_regions['RW_IRAM1']['bytes'] <= map_regions['RW_IRAM1']['capacity']==0x1FFC0),
        'fixed_map_regions_unchanged':all(map_regions.get(name,{}).get('address')==address and
            map_regions.get(name,{}).get('bytes')==size for name,(address,size) in fixed_regions.items()),
    }
    # Keep the complete symbol list; reviewers can inspect duplicates and actual linkage.
    save(directory/'elf_symbols.json',all_symbols)
    row = {'status':'PASS' if all(checks.values()) else 'FAIL','checks':checks,
           'baseline':manifest['baseline'],'axf_sha256':sha(axf),'map_sha256':sha(map_path),
           'changed_product_inputs':changed,'symbols':{name:by_name.get(name) for name in required},
           'actual_c_dependencies':dependencies,'dependencies_missing_identity':missing_identity,
           'regions':regions,'map_regions':map_regions,'hardware':'NOT_RUN',
           'mpu_register_readback':'NOT_RUN; H3 scope has no independent MPU hardware test',
           'stack_watermarks':'NOT_RUN; static allocation checked here, runtime use requires H3 evidence',
           'map_region_lines':[line for line in text.splitlines() if 'Execution Region' in line]}
    save(directory/'image_audit.json',row)
    print(json.dumps({'status':row['status'],'checks':checks},ensure_ascii=False))
    return all(checks.values())


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory',type=Path)
    args=parser.parse_args()
    raise SystemExit(0 if audit(args.directory) else 1)
