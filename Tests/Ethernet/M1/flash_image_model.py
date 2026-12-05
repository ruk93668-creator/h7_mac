"""Pure offline parser; no repository, hardware or historical CLI side effects."""


import hashlib


import re


import struct


FLASH_START, FLASH_END = 0x08000000, 0x08200000


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def merge_bytes(image, address, data, context):
    require(0 <= address <= 0xffffffff and address + len(data) <= 0x100000000,
            context + ': 32-bit address overflow')
    duplicates = 0
    for index, value in enumerate(data):
        current = address + index
        if current in image:
            require(image[current] == value, context + ': conflicting byte at 0x%08x' % current)
            duplicates += 1
        else:
            image[current] = value
    return duplicates


def parse_hex(data):
    """严格校验每条记录，不把缺失地址当作FF或零。"""
    text = data.decode('ascii')
    image, base, eof, records, duplicates = {}, 0, False, 0, 0
    starts = {}
    for number, line in enumerate(text.splitlines(), 1):
        if not line:
            continue
        where = 'HEX line %d' % number
        require(not eof, where + ': record after EOF')
        require(line.startswith(':') and re.fullmatch(r'[0-9a-fA-F]+', line[1:]) is not None,
                where + ': invalid record text')
        require(len(line[1:]) % 2 == 0, where + ': odd hex digit count')
        row = bytes.fromhex(line[1:])
        require(len(row) >= 5 and len(row) == row[0] + 5, where + ': invalid byte count')
        require(sum(row) % 256 == 0, where + ': checksum mismatch')
        count, address, kind, payload = row[0], int.from_bytes(row[1:3], 'big'), row[3], row[4:-1]
        records += 1
        if kind == 0:
            require(address + count <= 0x10000, where + ': record crosses 64KiB boundary')
            duplicates += merge_bytes(image, base + address, payload, where)
        elif kind == 1:
            require(count == 0 and address == 0, where + ': malformed EOF')
            eof = True
        elif kind in (2, 4):
            require(count == 2 and address == 0, where + ': malformed extended address')
            base = int.from_bytes(payload, 'big') << (4 if kind == 2 else 16)
        elif kind in (3, 5):
            require(count == 4 and address == 0, where + ': malformed start address')
            value = int.from_bytes(payload, 'big') if kind == 5 else (
                int.from_bytes(payload[:2], 'big') << 4) + int.from_bytes(payload[2:], 'big')
            require(kind not in starts or starts[kind] == value, where + ': conflicting start address')
            starts[kind] = value
        else:
            raise ValueError(where + ': unsupported record type %d' % kind)
    require(eof, 'HEX: missing EOF')
    require(bool(image), 'HEX: no data records')
    outside = [address for address in image if not FLASH_START <= address < FLASH_END]
    require(not outside, 'HEX: data outside approved Flash range: ' + str(outside[:8]))
    return image, {'records': records, 'identical_duplicate_bytes': duplicates,
                   'start_addresses': {str(k): '0x%08x' % v for k, v in sorted(starts.items())}}


def parse_elf(data):
    """按p_paddr和p_filesz读取ARM ELF32，p_memsz中的ZI不补写Flash。"""
    require(len(data) >= 52 and data[:7] == b'\x7fELF\x01\x01\x01',
            'ELF: expected little-endian ELF32 v1')
    header = struct.unpack_from('<16sHHIIIIIHHHHHH', data)
    _, file_type, machine, version, entry, phoff, _, _, ehsize, phentsize, phnum, _, _, _ = header
    require(file_type == 2 and machine == 40 and version == 1 and ehsize == 52,
            'ELF: expected ARM executable with standard header')
    require(0 < phnum < 0xffff and phentsize == 32 and phoff >= 52 and
            phoff + phnum * phentsize <= len(data), 'ELF: invalid program header table')
    image, segments, duplicates = {}, [], 0
    for index in range(phnum):
        kind, offset, virtual, physical, size, memory, flags, align = struct.unpack_from(
            '<IIIIIIII', data, phoff + index * phentsize)
        if kind != 1:
            continue
        require(size <= memory and offset <= len(data) and size <= len(data) - offset,
                'ELF: invalid PT_LOAD bounds at segment %d' % index)
        require(physical + size <= 0x100000000, 'ELF: PT_LOAD physical address overflow')
        description = {'index': index, 'offset': offset, 'virtual': '0x%08x' % virtual,
                       'physical': '0x%08x' % physical, 'file_bytes': size, 'memory_bytes': memory,
                       'flags': flags, 'alignment': align, 'zero_fill_not_added_to_flash': memory - size}
        segments.append(description)
        if size == 0:
            continue
        require(FLASH_START <= physical and physical + size <= FLASH_END,
                'ELF: nonempty PT_LOAD outside approved physical Flash range')
        duplicates += merge_bytes(image, physical, data[offset:offset + size], 'ELF segment %d' % index)
    require(bool(image), 'ELF: no physical Flash PT_LOAD bytes')
    return image, {'entry': '0x%08x' % entry, 'segments': segments,
                   'identical_duplicate_bytes': duplicates, 'debug_sections_not_loaded': True}


def image_summary(image):
    addresses = sorted(image)
    digest, ranges = hashlib.sha256(), []
    for address in addresses:
        digest.update(address.to_bytes(4, 'big'))
        digest.update(bytes((image[address],)))
    start = last = addresses[0]
    chunk = bytearray((image[start],))
    for address in addresses[1:]:
        if address != last + 1:
            ranges.append({'start': '0x%08x' % start, 'end_exclusive': '0x%08x' % (last + 1),
                           'bytes': len(chunk), 'data_sha256': sha(chunk)})
            start, chunk = address, bytearray()
        chunk.append(image[address]); last = address
    ranges.append({'start': '0x%08x' % start, 'end_exclusive': '0x%08x' % (last + 1),
                   'bytes': len(chunk), 'data_sha256': sha(chunk)})
    return {'bytes': len(image), 'address_byte_sha256': digest.hexdigest(), 'ranges': ranges}


def compare_images(left, right):
    only_left, only_right, different = [], [], []
    left_count = right_count = changed_count = 0
    for address in sorted(set(left) | set(right)):
        if address not in right:
            left_count += 1
            if len(only_left) < 16: only_left.append('0x%08x' % address)
        elif address not in left:
            right_count += 1
            if len(only_right) < 16: only_right.append('0x%08x' % address)
        elif left[address] != right[address]:
            changed_count += 1
            if len(different) < 16:
                different.append({'address': '0x%08x' % address, 'left': left[address], 'right': right[address]})
    return {'equal': not (left_count or right_count or changed_count),
            'left_only_bytes': left_count, 'right_only_bytes': right_count,
            'different_bytes': changed_count, 'left_only_examples': only_left,
            'right_only_examples': only_right, 'different_examples': different,
            'missing_bytes_filled_or_ignored': False}
