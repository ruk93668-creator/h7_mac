"""独立空闲共存夹具的 ARM 执行器，不导入旧 Runner 或访问实板。"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import struct
import time


def emulate(axf: Path, request: dict) -> dict:
    from tir.runtime_inputs import worker_attest
    runtime_before=worker_attest()
    from elftools.elf.elffile import ELFFile
    from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_MODE_MCLASS
    from unicorn.arm_const import UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_R0, UC_ARM_REG_PC

    if [case['native_id'] for case in request['cases']] != list(range(16)):
        raise ValueError('共存原生场景必须完整、唯一且按 0..15 排列')
    with axf.open('rb') as stream:
        image = ELFFile(stream)
        symbols = {symbol.name: int(symbol['st_value']) for symbol in image.get_section_by_name('.symtab').iter_symbols()}
        sections = [(int(s['sh_addr']), s.data()) for s in image.iter_sections()
                    if s['sh_flags'] & 2 and s['sh_type'] == 'SHT_PROGBITS' and s['sh_size']]
    for name in ('Coexist_TestRun', 'g_assertions', 'g_failure'):
        if name not in symbols:
            raise ValueError('共存夹具缺少原入口或诊断符号: ' + name)
    rows = []
    for case in request['cases']:
        started = time.monotonic_ns()
        cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
        # 与冻结 run_mock.py 的内存图、栈、结束标记和指令限额相同。
        for address, size in ((0x08000000, 0x100000), (0x20000000, 0x80000),
                              (0xE000E000, 0x2000), (0x01000000, 0x1000)):
            cpu.mem_map(address, size)
        for address, data in sections:
            cpu.mem_write(address, data)
        cpu.reg_write(UC_ARM_REG_SP, 0x2007fff0)
        cpu.reg_write(UC_ARM_REG_LR, 0x01000001)
        cpu.reg_write(UC_ARM_REG_R0, case['native_id'])
        error = None
        try:
            cpu.emu_start(symbols['Coexist_TestRun'] | 1, 0x01000000, count=3_000_000)
        except Exception as exc:
            error = type(exc).__name__ + ': ' + str(exc)
        word = lambda name: struct.unpack('<I', cpu.mem_read(symbols[name], 4))[0]
        failure = word('g_failure')
        returned = cpu.reg_read(UC_ARM_REG_R0)
        terminal = cpu.reg_read(UC_ARM_REG_PC) == 0x01000000
        original_pass = not error and not failure and returned == 0 and terminal
        status = ('ERROR' if error else 'FAIL' if failure or (terminal and returned != 0)
                  else 'TIMEOUT' if not terminal else 'PASS')
        rows.append({**case, 'status': status, 'assertions': word('g_assertions'),
                     'failure_line': failure, 'error': error, 'return_value': returned,
                     'terminal_marker_seen': terminal, 'original_pass_predicate': original_pass,
                     'elapsed_ns': time.monotonic_ns() - started})
    return {'schema_version': 1, 'optimization': request['optimization'], 'cases': rows,
            'assertions': sum(row['assertions'] for row in rows), 'hardware': 'NOT_RUN',
            'runtime_before':runtime_before,'runtime_after':worker_attest(),
            'status': 'PASS' if all(row['status'] == 'PASS' for row in rows) else 'NEEDS_FIX'}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--axf', type=Path, required=True)
    parser.add_argument('--request', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--optimization', choices=('O0', 'O2'), required=True)
    args = parser.parse_args(argv)
    request = json.loads(args.request.read_bytes())
    if request['optimization'] != args.optimization:
        raise ValueError('共存子进程优化身份不一致')
    result = emulate(args.axf, request)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open('xb') as stream:
        stream.write((json.dumps(result, ensure_ascii=False, indent=2) + '\n').encode('utf-8'))
    return int(result['status'] != 'PASS')


if __name__ == '__main__':
    raise SystemExit(main())
