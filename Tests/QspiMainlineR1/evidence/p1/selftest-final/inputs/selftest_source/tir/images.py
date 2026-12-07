"""离线加载镜像解析与逐字节比较，不提供烧录接口。"""
from __future__ import annotations

from pathlib import Path
from typing import Iterable

from .hashes import raw_sha256, structural_digest


def _put(memory: dict[int, int], start: int, data: bytes) -> None:
    if start < 0 or start + len(data) > 0x100000000:
        raise ValueError('加载地址溢出')
    for offset, value in enumerate(data):
        address = start + offset
        if address in memory:
            raise ValueError(f'加载区间重叠: {address:#x}')
        memory[address] = value


def intervals(memory: dict[int, int]) -> list[dict]:
    result: list[dict] = []
    data = bytearray()
    start = None
    for address in sorted(memory):
        if start is not None and address != start + len(data):
            result.append({'start': start, 'length': len(data), 'bytes_hex': data.hex()})
            data = bytearray(); start = None
        if start is None:
            start = address
        data.append(memory[address])
    if start is not None:
        result.append({'start': start, 'length': len(data), 'bytes_hex': data.hex()})
    return result


def _scope(memory: dict[int, int], ranges: Iterable[tuple[int, int]]) -> None:
    allowed = tuple(ranges)
    if not memory or not allowed:
        raise ValueError('镜像为空或未声明允许的地址域')
    if any(not any(lo <= a < hi for lo, hi in allowed) for a in memory):
        raise ValueError('镜像含地址域之外的加载字节')


def parse_hex(path: Path, ranges: Iterable[tuple[int, int]]) -> dict:
    memory: dict[int, int] = {}
    entries: list[dict] = []
    upper = 0
    eof = False
    for number, line in enumerate(Path(path).read_text(encoding='ascii').splitlines(), 1):
        if not line.strip():
            continue
        if eof or not line.startswith(':') or len(line[1:]) % 2:
            raise ValueError(f'HEX 行/EOF 无效: {number}')
        try:
            raw = bytes.fromhex(line[1:])
        except ValueError as exc:
            raise ValueError(f'HEX 编码无效: {number}') from exc
        if len(raw) < 5 or len(raw) != raw[0] + 5 or sum(raw) & 255:
            raise ValueError(f'HEX 长度/校验和无效: {number}')
        count, address, kind = raw[0], int.from_bytes(raw[1:3], 'big'), raw[3]
        data = raw[4:-1]
        if kind == 0:
            _put(memory, upper + address, data)
        elif kind == 1:
            if count or address:
                raise ValueError('非法 EOF')
            eof = True
        elif kind in (2, 4):
            if count != 2 or address:
                raise ValueError('非法扩展地址')
            upper = int.from_bytes(data, 'big') << (4 if kind == 2 else 16)
        elif kind in (3, 5):
            if count != 4 or address or entries:
                raise ValueError('非法或重复入口记录')
            entries.append({'type': kind, 'value': data.hex()})
        else:
            raise ValueError(f'未知 HEX 类型: {kind}')
    if not eof:
        raise ValueError('缺少 EOF')
    _scope(memory, ranges)
    return {'memory': memory, 'entries': entries, 'raw_sha256': raw_sha256(Path(path)),
            'load_digest': structural_digest('tir.load-image', intervals(memory)), 'format': 'HEX'}


def parse_elf(path: Path, ranges: Iterable[tuple[int, int]]) -> dict:
    from elftools.elf.elffile import ELFFile

    memory: dict[int, int] = {}
    layout: list[dict] = []
    file_size = Path(path).stat().st_size
    with Path(path).open('rb') as stream:
        elf = ELFFile(stream)
        for segment in elf.iter_segments():
            if segment['p_type'] != 'PT_LOAD':
                continue
            if segment['p_filesz'] > segment['p_memsz'] or segment['p_offset'] + segment['p_filesz'] > file_size:
                raise ValueError('ELF 段大小越界')
            if segment['p_vaddr'] + segment['p_memsz'] > 0x100000000:
                raise ValueError('ELF VMA 越界')
            layout.append({key: int(segment[key]) for key in ('p_paddr', 'p_vaddr', 'p_filesz', 'p_memsz', 'p_flags')})
            _put(memory, segment['p_paddr'], segment.data())
        entry = int(elf.header['e_entry'])
    _scope(memory, ranges)
    return {'memory': memory, 'entry': entry, 'layout': layout, 'raw_sha256': raw_sha256(Path(path)),
            'load_digest': structural_digest('tir.load-image', intervals(memory)), 'format': 'ELF'}


def compare_images(left: dict, right: dict) -> dict:
    """保留全部差异区间，摘要和首失配地址不代替逐字节比较。"""
    a, b = left['memory'], right['memory']
    differences: list[dict] = []
    for address in sorted(a.keys() | b.keys()):
        if a.get(address) == b.get(address):
            continue
        missing = 'left' if address not in a else 'right' if address not in b else None
        if (differences and differences[-1]['start'] + differences[-1]['length'] == address
                and differences[-1]['missing'] == missing):
            row = differences[-1]
            row['length'] += 1
        else:
            row = {'start': address, 'length': 1, 'missing': missing, 'left_hex': '', 'right_hex': ''}
            differences.append(row)
        if address in a:
            row['left_hex'] += f'{a[address]:02x}'
        if address in b:
            row['right_hex'] += f'{b[address]:02x}'
    same_format = left['format'] == right['format']
    metadata_equal = (left.get('entries') == right.get('entries') and left.get('entry') == right.get('entry')) if same_format else None
    layout_equal = left.get('layout') == right.get('layout') if same_format else None
    return {'comparison_valid': True, 'raw_file_equal': left['raw_sha256'] == right['raw_sha256'],
            'address_sets_equal': a.keys() == b.keys(), 'load_bytes_equal': not differences,
            'entry_metadata_equal': metadata_equal, 'memory_layout_equal': layout_equal,
            'differences': differences, 'first_mismatch': differences[0]['start'] if differences else None,
            'status': ('NOT_VERIFIED' if not same_format and not differences else
                       'PASS' if not differences and metadata_equal is True and layout_equal is True else 'NEEDS_FIX'),
            'comparison_scope': 'LOAD_BYTES_ONLY' if not same_format else 'LOAD_AND_FORMAT_METADATA',
            'approval_status': 'NOT_REQUESTED', 'download_authorized': False}
