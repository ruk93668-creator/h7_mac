"""ARMCC5 O0/O2 actual Storage service and AVI execution with isolated I/O models."""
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
CONTRACT_COMMIT = 'b6adcafcbaa77006f0e1b232aa3db312530bf4e5'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--deps', type=Path, required=True)
    parser.add_argument('--current-contract', action='store_true')
    args = parser.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    sys.path.insert(0, str(args.deps.resolve()))
    from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_MODE_MCLASS
    from unicorn.arm_const import UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_R0, UC_ARM_REG_PC
    from elftools.elf.elffile import ELFFile

    # Historical replays use their pinned header. Current UI builds use the checked-out contract.
    revision = 'HEAD' if args.current_contract else CONTRACT_COMMIT
    argv = ['git', '-c', 'safe.directory=' + ROOT.as_posix(), 'show',
            revision + ':Common/IPC/Inc/ipc_product.h']
    raw = subprocess.run(argv, cwd=ROOT, capture_output=True, timeout=30)
    if raw.returncode:
        raise RuntimeError(raw.stderr.decode('utf-8', 'replace'))
    overlay = out / 'include'
    overlay.mkdir()
    (overlay / 'ipc_product.h').write_bytes(raw.stdout)
    (out / 'protocol_input.json').write_text(json.dumps({
        'revision': revision, 'source_path': 'Common/IPC/Inc/ipc_product.h',
        'argv': argv, 'exit_code': raw.returncode,
        'bytes': len(raw.stdout), 'sha256': hashlib.sha256(raw.stdout).hexdigest(),
        'adaptation': 'NONE; exact immutable Git bytes in test-only IncludePath overlay'}, indent=2), encoding='utf-8')

    project = ROOT / 'MDK-ARM/h7_mac.uvprojx'
    targets = ET.parse(project).getroot().findall('./Targets/Target')
    m7 = next(t for t in targets if 'CM7' in t.findtext('TargetName'))
    m4 = next(t for t in targets if 'CM4' in t.findtext('TargetName'))
    includes = [overlay]
    m4_includes = [overlay]
    for target in (m7, m4):
        for part in target.findtext('./TargetOption/TargetArmAds/Cads/VariousControls/IncludePath').split(';'):
            path = (project.parent / part.replace('\\', '/')).resolve()
            if path not in includes:
                includes.append(path)
            if target is m4:
                m4_includes.append(path)
    includes += [ROOT / 'CM7/ApplicationV3/Services/Storage', ROOT / 'CM7/ApplicationV3/Tasks',
                 ROOT / 'CM7/ApplicationV3/Runtime', HERE]
    sources = [HERE / 'storage_test.c', ROOT / 'CM7/ApplicationV3/Services/Storage/storage_service.c',
               ROOT / 'CM7/ApplicationV3/Core/video_config.c', ROOT / 'CM7/Service/Storage/mjpeg_avi.c',
               ROOT / 'CM4/Application/UI/product_storage.c']
    bound = [*sources, HERE / 'run_tests.py', project,
             ROOT / 'CM7/ApplicationV3/Services/Storage/storage_service.h',
             ROOT / 'CM4/Application/UI/product_storage.h']
    before = {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in bound}
    commands = []

    def run(command):
        result = subprocess.run([str(x) for x in command], cwd=ROOT, capture_output=True, timeout=120)
        commands.append({'argv': [str(x) for x in command], 'exit_code': result.returncode,
                         'stdout': result.stdout.decode('utf-8', 'replace'),
                         'stderr': result.stderr.decode('utf-8', 'replace')})
        (out / 'commands.json').write_text(json.dumps(commands, ensure_ascii=False, indent=2), encoding='utf-8')
        if result.returncode or b'Warning:' in result.stdout or b'Warning:' in result.stderr:
            raise RuntimeError('Compilation/link failed or warned; see original commands.json')

    rows = []
    for profile in ('JPEG', 'Raw'):
        for mode in ('O0', 'O2'):
            name = f'{profile}_{mode}'
            objects = []
            for index, source in enumerate(sources):
                ui = source == ROOT / 'CM4/Application/UI/product_storage.c'
                flags = ['D:/32/ARM/ARMCC/bin/armcc.exe',
                         '--cpu=Cortex-M4.fp.sp' if ui else '--cpu=Cortex-M7.fp.sp',
                         '--c99', '--split_sections', '-' + mode,
                         '-DCORE_CM4' if ui else '-DCORE_CM7', '-DUSE_HAL_DRIVER', '-DSTM32H747xx']
                if not ui:
                    flags += ['-DAPP_VIDEO_MJPEG_MODE=' + ('1' if profile == 'JPEG' else '0')]
                for path in m4_includes if ui else includes:
                    flags += ['-I', path]
                obj = out / f'{name}_{index}.o'
                run(flags + ['-c', source, '-o', obj])
                objects.append(obj)
            scatter = out / f'{name}.sct'
            scatter.write_text('LR_TEST 0x08000000 0x100000 { ER_TEST 0x08000000 { .ANY (+RO) } '
                               'RW_TEST 0x20000000 0x80000 { .ANY (+RW +ZI) } }\n')
            image = out / f'{name}.axf'
            run(['D:/32/ARM/ARMCC/bin/armlink.exe', *objects, '--entry', 'StorageProduct_Test',
                 '--scatter', scatter, '--map', '--list', out / f'{name}.map', '-o', image])
            with image.open('rb') as stream:
                elf = ELFFile(stream)
                symbols = {s.name: s['st_value'] for s in elf.get_section_by_name('.symtab').iter_symbols()}
                sections = [(s['sh_addr'], s.data()) for s in elf.iter_sections()
                            if s['sh_flags'] & 2 and s['sh_type'] == 'SHT_PROGBITS' and s['sh_size']]
            # Raw cannot record MJPEG; those six write scenarios are explicitly inapplicable, not PASS.
            selected = [case for case in range(37) if profile == 'JPEG' or case not in (13, 14, 15, 16, 17, 20)]
            for case in selected:
                cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
                for address, size in ((0x08000000, 0x100000), (0x20000000, 0x80000),
                                      (0xD0000000, 0x800000), (0x01000000, 0x1000)):
                    cpu.mem_map(address, size)
                for address, data in sections:
                    cpu.mem_write(address, data)
                cpu.reg_write(UC_ARM_REG_SP, 0x2007FFF0)
                cpu.reg_write(UC_ARM_REG_LR, 0x01000001)
                cpu.reg_write(UC_ARM_REG_R0, case)
                error = None
                try:
                    cpu.emu_start(symbols['StorageProduct_Test'] | 1, 0x01000000, count=4000000)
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
    after = {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in bound}
    if before != after:
        raise RuntimeError('Bound sources changed during execution')
    summary = dict(total=len(rows), passed=sum(x['passed'] for x in rows),
                   failed=sum(not x['passed'] for x in rows), assertions=sum(x['assertions'] for x in rows),
                   hardware_status='NOT_RUN', rows=rows, source_sha256=after, source_before_after_equal=True,
                   protocol_revision=revision,
                   inapplicable=[dict(profile='Raw', cases=[13, 14, 15, 16, 17, 20],
                                      reason='MJPEG recording requires JPEG profile; never counted as PASS')])
    (out / 'results.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    print({k: v for k, v in summary.items() if k not in ('rows', 'source_sha256')})
    return int(bool(summary['failed']))


if __name__ == '__main__':
    raise SystemExit(main())
