"""真实工具纵向链路：冻结夹具、双优化、实际汇编链接和 ARM 模拟执行。"""
from pathlib import Path
import json

from .evidence import seal, write_new, freeze_build_spec
from .hashes import raw_sha256, structural_digest
from .images import parse_elf, parse_hex, compare_images
from .runner import Runner
from .planner import bind_build_plan
from .toolchain import ArmToolchain
from .snapshot import capture_toolchain
from .model import validate_record


def emulate(axf: Path) -> dict:
    from elftools.elf.elffile import ELFFile
    from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_MODE_MCLASS
    from unicorn.arm_const import UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_R0, UC_ARM_REG_PC
    cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
    for address, size in ((0x08000000, 0x100000), (0x20000000, 0x10000), (0x01000000, 0x1000)):
        cpu.mem_map(address, size)
    with axf.open('rb') as stream:
        elf = ELFFile(stream)
        for section in elf.iter_sections():
            if section['sh_flags'] & 2 and section['sh_type'] == 'SHT_PROGBITS' and section['sh_size']:
                cpu.mem_write(section['sh_addr'], section.data())
        symbols = {s.name: int(s['st_value']) for s in elf.get_section_by_name('.symtab').iter_symbols()}
    cpu.reg_write(UC_ARM_REG_SP, 0x2000fff0)
    cpu.reg_write(UC_ARM_REG_LR, 0x01000001)
    cpu.emu_start(symbols['Test_Entry'] | 1, 0x01000000, count=100000)
    pc, returned = cpu.reg_read(UC_ARM_REG_PC), cpu.reg_read(UC_ARM_REG_R0)
    value = int.from_bytes(cpu.mem_read(symbols['g_vertical_result'], 4), 'little')
    passed = pc == 0x01000000 and returned == 0 and value == 7
    return {'status': 'PASS' if passed else 'NEEDS_FIX', 'terminal_marker_seen': pc == 0x01000000,
            'return_value': returned, 'memory_value': value, 'pc': pc, 'hardware': 'NOT_RUN'}


def run_vertical(output: Path, fixture: Path) -> tuple[Path, dict]:
    source_files = [{'path': p.name, 'sha256': raw_sha256(p)} for p in sorted(fixture.iterdir()) if p.is_file()]
    cells = []
    source_hashes = {r['path']: r['sha256'] for r in source_files}
    for opt in ('O0', 'O2'):
        cell = 'vertical/' + opt
        units = []
        for name, kind in (('sample.c', 'COMPILE'), ('sample.s', 'ASSEMBLE')):
            flags = ['--cpu', 'Cortex-M7.fp.sp', '--c99'] if kind == 'COMPILE' else ['--cpu', 'Cortex-M7', '--thumb']
            configuration = {'flags': flags, 'kind': kind,
                             'optimization': opt if kind == 'COMPILE' else 'NOT_APPLICABLE'}
            unit = structural_digest('tir.expected-unit', {'target': 'vertical', 'mode': opt,
                                     'kind': kind, 'source': 'tests/vertical/' + name, 'configuration': configuration})
            units.append({'unit_id': unit, 'kind': kind, 'source': {'logical_path': 'tests/vertical/' + name,
                          'sha256': source_hashes[name]}, 'effective_config_digest': structural_digest('tir.unit-config', configuration)})
        link_id = structural_digest('tir.expected-link', {'cell': cell, 'units': [u['unit_id'] for u in units],
                                                        'scatter_sha256': source_hashes['test.sct']})
        cells.append({'optimization': opt, 'cell_id': cell, 'units': units,
                      'link_id': link_id, 'links': {link_id: [u['unit_id'] for u in units]}})
    plan = {'scope': 'INFRASTRUCTURE_VERTICAL', 'inputs': source_files, 'cells': cells}
    digest = structural_digest('tir.vertical-plan', plan)
    runner = Runner.create(output, plan_digest=digest)
    results = []
    try:
        write_new(runner.root / 'inputs/plan.json', plan)
        frozen = runner.root / 'inputs/fixture'; frozen.mkdir()
        for info in source_files:
            with (frozen / info['path']).open('xb') as stream:
                stream.write((fixture / info['path']).read_bytes())
        for specification in cells:
            opt, cell = specification['optimization'], specification['cell_id']
            units, links = specification['units'], specification['links']
            c_id, s_id = [u['unit_id'] for u in units]
            link_id = specification['link_id']
            build_spec_ref = f'inputs/expected-{opt}.json'
            full_units, full_links = bind_build_plan(units, links, cell_id=cell, input_set_id=digest,
                target='vertical', mode=opt, entry='Test_Entry', scatter_digest=source_hashes['test.sct'],
                build_spec_ref=build_spec_ref)
            full_spec = {'units': full_units, 'links': full_links, 'configuration': specification}
            build_spec_digest = freeze_build_spec(runner.root, build_spec_ref, full_spec)
            attempt = runner.attempts.allocate(cell, digest, build_spec_digest,
                                               [c_id, s_id], [link_id], expected_units=full_units,
                                               expected_links={r['expected_link_id']: r['ordered_unit_inputs'] for r in full_links},
                                               expected_link_specs=full_links,
                                               build_spec_ref=build_spec_ref)
            context = {'cell_id': cell, 'input_set_id': digest, 'attempt_id': attempt['attempt_id'],
                       'expected_links': links}
            tool = ArmToolchain(runner.processes, runner.root, context)
            directory = runner.root / 'attempts' / attempt['attempt_id']; directory.mkdir(exist_ok=True)
            identity = tool.identify()
            write_new(directory / 'tools.json', identity)
            versions = {}
            for name, details in identity.items():
                evidence = json.loads((runner.root / details['version_artifact']['artifact_ref']).read_bytes())
                raw = b''.join((runner.root / evidence[stream]['path']).read_bytes() for stream in ('stdout', 'stderr'))
                versions[name] = (raw, evidence['process_id'])
            toolchain_snapshot = capture_toolchain(tool.tools, versions=versions)
            validate_record('toolchain_snapshot', toolchain_snapshot)
            write_new(directory / 'toolchain_snapshot.json', toolchain_snapshot)
            c = tool.compile(frozen / 'sample.c', directory / 'sample.o', ['--cpu', 'Cortex-M7.fp.sp', '--c99'], opt, c_id)
            s = tool.assemble(frozen / 'sample.s', directory / 'asm.o', ['--cpu', 'Cortex-M7', '--thumb'], s_id)
            if any(r['status'] != 'SUCCEEDED' for r in (c, s)):
                runner.attempts.transition(attempt['attempt_id'], 'FAILED', 'compile/assembly failed')
                results.append({'optimization': opt, 'status': 'NEEDS_FIX'}); continue
            link = tool.link([c, s], directory / 'sample.axf', [], link_id, frozen / 'test.sct', 'Test_Entry')
            if link['status'] != 'SUCCEEDED':
                runner.attempts.transition(attempt['attempt_id'], 'FAILED', 'link failed')
                results.append({'optimization': opt, 'status': 'NEEDS_FIX'}); continue
            converted = tool.fromelf(directory / 'sample.axf', directory / 'sample.hex')
            if converted['status'] != 'SUCCEEDED':
                runner.attempts.transition(attempt['attempt_id'], 'FAILED', 'conversion failed')
                results.append({'optimization': opt, 'status': 'NEEDS_FIX'}); continue
            elf = parse_elf(directory / 'sample.axf', [(0x08000000, 0x08100000)])
            ihex = parse_hex(directory / 'sample.hex', [(0x08000000, 0x08100000)])
            comparison = compare_images(elf, ihex)
            execution = emulate(directory / 'sample.axf')
            for info in source_files:
                if raw_sha256(frozen / info['path']) != info['sha256']:
                    raise ValueError('Frozen input changed')
            closed = runner.attempts.finish(attempt['attempt_id'])
            good = comparison['load_bytes_equal'] and execution['status'] == 'PASS' and closed['state'] == 'SUCCEEDED'
            results.append({'optimization': opt, 'status': 'PASS' if good else 'NEEDS_FIX',
                            'attempt_id': attempt['attempt_id'], 'execution': execution,
                            'axf_hex_comparison': comparison, 'build_state': closed['state']})
        final = {'status': 'PASS' if len(results) == 2 and all(r['status'] == 'PASS' for r in results) else 'NEEDS_FIX',
                 'scope': 'INFRASTRUCTURE_VERTICAL_NOT_PRODUCT_ACCEPTANCE', 'status_scope': 'EXECUTION_ONLY_SEAL_VERIFICATION_REQUIRED',
                 'results': results, 'hardware': 'NOT_RUN'}
        write_new(runner.root / 'results/vertical.json', final)
    except Exception as exc:
        write_new(runner.root / 'results/blocked.json', {'status': 'BLOCKED', 'stage': 'VERTICAL',
                                                       'reason': f'{type(exc).__name__}: {exc}', 'hardware': 'NOT_RUN'})
        raise
    finally:
        runner.close()
    try:
        seal(runner.root)
    except Exception as exc:
        write_new(runner.root / 'results/seal_blocked.json', {'status': 'BLOCKED', 'stage': 'SEAL',
                                                            'reason': f'{type(exc).__name__}: {exc}', 'hardware': 'NOT_RUN'})
        raise
    return runner.root, final
