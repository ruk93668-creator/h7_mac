"""Actual ARMCC5 O0/O2 Camera service + pure CM4 presenter tests; no hardware."""
from pathlib import Path
import argparse
import hashlib
import json
import struct
import subprocess
import sys
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--deps', type=Path, required=True)
    args = parser.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    sys.path.insert(0, str(args.deps.resolve()))
    from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_MODE_MCLASS
    from unicorn.arm_const import UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_R0, UC_ARM_REG_PC
    from elftools.elf.elffile import ELFFile

    project = ROOT / 'MDK-ARM/h7_mac.uvprojx'
    targets = ET.parse(project).getroot().findall('./Targets/Target')
    m7 = next(target for target in targets if 'CM7' in target.findtext('TargetName'))
    m4 = next(target for target in targets if 'CM4' in target.findtext('TargetName'))
    include_paths = []
    m4_paths = []
    for target in (m7, m4):
        for part in target.findtext('./TargetOption/TargetArmAds/Cads/VariousControls/IncludePath').split(';'):
            path = (project.parent / part.replace('\\', '/')).resolve()
            if path not in include_paths:
                include_paths.append(path)
            if target is m4:
                m4_paths.append(path)
    include_paths += [ROOT / 'CM7/ApplicationV3/Services/Camera',
                      ROOT / 'CM7/ApplicationV3/Tasks', ROOT / 'CM7/ApplicationV3/Runtime', HERE]
    sources = [HERE / 'camera_test.c', ROOT / 'CM7/ApplicationV3/Services/Camera/camera_service.c',
               ROOT / 'CM7/ApplicationV3/Services/Camera/camera_product_status.c',
               ROOT / 'CM7/ApplicationV3/Core/video_config.c', ROOT / 'CM4/Application/UI/product_camera.c']
    bound_files = [*sources, HERE / 'run_tests.py', project,
                   ROOT / 'CM7/ApplicationV3/Services/Camera/camera_service.h',
                   ROOT / 'CM7/ApplicationV3/Services/Camera/camera_product_status.h',
                   ROOT / 'CM4/Application/UI/product_camera.h',
                   ROOT / 'Common/IPC/Inc/ipc_product.h', ROOT / 'Docs/ProductIntegration/IPC_Contract.md']
    before_hashes = {x.relative_to(ROOT).as_posix(): hashlib.sha256(x.read_bytes()).hexdigest() for x in bound_files}
    commands = []

    def run(command):
        result = subprocess.run([str(x) for x in command], cwd=ROOT, capture_output=True, timeout=120)
        commands.append({'argv': [str(x) for x in command], 'exit_code': result.returncode,
                         'stdout': result.stdout.decode('utf-8', 'replace'),
                         'stderr': result.stderr.decode('utf-8', 'replace')})
        (out / 'commands.json').write_text(json.dumps(commands, ensure_ascii=False, indent=2), encoding='utf-8')
        if result.returncode or b'Warning:' in result.stdout or b'Warning:' in result.stderr:
            raise RuntimeError('Compile/link failure or warning: ' + str(command))

    rows = []
    for profile in ('JPEG', 'Raw'):
        for mode in ('O0', 'O2'):
            name = f'{profile}_{mode}'
            objects = []
            common = ['D:/32/ARM/ARMCC/bin/armcc.exe', '--cpu=Cortex-M7.fp.sp', '--c99', '--split_sections',
                      '-' + mode, '-DCORE_CM7', '-DUSE_HAL_DRIVER', '-DSTM32H747xx',
                      '-DAPP_VIDEO_MJPEG_MODE=' + ('1' if profile == 'JPEG' else '0')]
            for path in include_paths:
                common += ['-I', path]
            for index, source in enumerate(sources):
                obj = out / f'{name}_{index}.o'
                compile_flags = common
                if source == ROOT / 'CM4/Application/UI/product_camera.c':
                    compile_flags = ['D:/32/ARM/ARMCC/bin/armcc.exe', '--cpu=Cortex-M4.fp.sp',
                                     '--c99', '--split_sections', '-' + mode, '-DCORE_CM4',
                                     '-DUSE_HAL_DRIVER', '-DSTM32H747xx']
                    for path in m4_paths:
                        compile_flags += ['-I', path]
                run(compile_flags + ['-c', source, '-o', obj])
                objects.append(obj)
            scatter = out / f'{name}.sct'
            scatter.write_text('LR_TEST 0x08000000 0x100000 { ER_TEST 0x08000000 { .ANY (+RO) } '
                               'RW_TEST 0x20000000 0x80000 { .ANY (+RW +ZI) } }\n')
            image = out / f'{name}.axf'
            run(['D:/32/ARM/ARMCC/bin/armlink.exe', *objects, '--entry', 'CameraProduct_Test',
                 '--scatter', scatter, '--map', '--list', out / f'{name}.map', '-o', image])
            with image.open('rb') as stream:
                elf = ELFFile(stream)
                symbols = {sym.name: sym['st_value'] for sym in elf.get_section_by_name('.symtab').iter_symbols()}
                sections = [(s['sh_addr'], s.data()) for s in elf.iter_sections()
                            if s['sh_flags'] & 2 and s['sh_type'] == 'SHT_PROGBITS' and s['sh_size']]
            for case in range(35):
                cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
                for start, size in ((0x08000000, 0x100000), (0x20000000, 0x80000), (0x01000000, 0x1000)):
                    cpu.mem_map(start, size)
                for address, data in sections:
                    cpu.mem_write(address, data)
                cpu.reg_write(UC_ARM_REG_SP, 0x2007FFF0)
                cpu.reg_write(UC_ARM_REG_LR, 0x01000001)
                cpu.reg_write(UC_ARM_REG_R0, case)
                error = None
                try:
                    cpu.emu_start(symbols['CameraProduct_Test'] | 1, 0x01000000, count=3000000)
                except Exception as exc:
                    error = str(exc)
                result = cpu.reg_read(UC_ARM_REG_R0)
                failure = struct.unpack('<I', cpu.mem_read(symbols['g_failure'], 4))[0]
                assertions = struct.unpack('<I', cpu.mem_read(symbols['g_assertions'], 4))[0]
                passed = not error and result == 0 and failure == 0 and cpu.reg_read(UC_ARM_REG_PC) == 0x01000000
                rows.append(dict(profile=profile, optimization=mode, case=case, passed=passed,
                                 return_value=result, failure_line=failure, assertions=assertions, error=error))
                message = f'{name} {case} {"PASS" if passed else "FAIL"} {failure}'
                print(message, flush=True)
                with (out / 'execution.log').open('a', encoding='utf-8') as stream:
                    stream.write(message + '\n')
    after_hashes = {x.relative_to(ROOT).as_posix(): hashlib.sha256(x.read_bytes()).hexdigest() for x in bound_files}
    if before_hashes != after_hashes:
        raise RuntimeError('Bound source inputs changed during execution')
    summary = dict(total=len(rows), passed=sum(x['passed'] for x in rows),
                   failed=sum(not x['passed'] for x in rows), assertions=sum(x['assertions'] for x in rows),
                   hardware_status='NOT_RUN', rows=rows,
                   source_sha256=after_hashes, source_before_after_equal=True)
    (out / 'results.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    print({key: value for key, value in summary.items() if key not in ('rows', 'source_sha256')})
    return int(bool(summary['failed']))


if __name__ == '__main__':
    raise SystemExit(main())
