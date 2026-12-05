"""离线核对正式镜像的Flash装载字节；不构建、下载或修改输入。"""
import argparse
import datetime
import hashlib
import json
import pathlib
import re
import struct
import sys

BASE = '85353f47c2ded5f393ef2f3c9b7eeb5128d6b6eb'
PROFILES = ('cm7_jpeg', 'cm7_raw', 'cm4')
FLASH_START, FLASH_END = 0x08000000, 0x08200000
ROOT = pathlib.Path(__file__).resolve().parents[4]
DEFAULT_TOKEN = ROOT/'Docs/Ethernet/CommentReview_20261205/Evidence/TOKEN_EQUIVALENCE_FINAL.json'


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def load(path):
    return json.loads(path.read_text(encoding='utf-8'))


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


def parse_map(data, profile):
    text = data.decode('utf-8', errors='replace')
    regions = {}
    pattern = re.compile(r'^\s*Execution Region (\S+) \(Exec base: (0x[0-9a-f]+), '
                         r'Load base: (0x[0-9a-f]+), Size: (0x[0-9a-f]+), '
                         r'Max: (0x[0-9a-f]+), (.+)\)\s*$', re.I | re.M)
    for item in pattern.finditer(text):
        name = item[1]
        value = dict(zip(('exec_base', 'load_base', 'size', 'maximum'),
                         (int(item[x], 16) for x in range(2, 6))))
        value['attributes'] = item[6]
        require(name not in regions or regions[name] == value, 'MAP: conflicting execution region ' + name)
        regions[name] = value
    require(bool(regions), 'MAP: no execution regions parsed')
    stacks = {}
    for item in re.finditer(r'^\s*(\S+)\s+(0x[0-9a-f]+)\s+Data\s+(\d+)\s+(\S+)\s*$', text, re.I | re.M):
        name, size = item[1], int(item[3])
        if 'stack' not in name.lower() or size == 0:
            continue
        key = name + '@' + item[4]
        value = {'name': name, 'address': int(item[2], 16), 'bytes': size, 'owner': item[4]}
        require(key not in stacks or stacks[key] == value, 'MAP: conflicting stack symbol ' + key)
        stacks[key] = value
    require(bool(stacks), 'MAP: no allocated stack symbols parsed')
    names = {value['name'] for value in stacks.values()}
    if profile.startswith('cm7_'):
        required = {'s_camera_stack', 's_usb_stack', 's_storage_stack', 's_network_stack',
                    's_control_stack', 's_ipc_stack', 's_idle_stack'}
        require(required <= names, 'MAP: missing formal CM7 task stacks: ' + str(sorted(required - names)))
    require('Stack_Mem' in names, 'MAP: missing startup stack')
    return {'execution_regions': regions, 'allocated_stack_symbols': stacks,
            'task_stack_note': 'MAP Data symbol sizes are bytes, not task runtime high-water marks.'}


def artifact(record, kind, directory):
    item = record['artifacts'][kind]
    require(item['exists'] is True and item['fresh'] is True,
            str(directory) + ': artifact not recorded as fresh: ' + kind)
    path = pathlib.Path(item['path']).resolve()
    require(path.parent == directory.resolve() and path.is_file(), 'Artifact path not in profile directory: ' + str(path))
    data = path.read_bytes()
    require(sha(data) == item['sha256'], 'Artifact changed after build: ' + str(path))
    return path, data


def build_gate(directory, profile):
    path = directory/'BUILD_RESULT.json'; record = load(path)
    require(record['status'] == 'PASS' and record['native_exit'] == 0 and
            record['errors'] == 0 and record['warnings'] == 0 and record['exception'] is None and
            record['snapshot_inputs_unchanged'] is True and record['changed_inputs'] == [],
            str(path) + ': build did not pass strict native/error/warning/input gate')
    require(record['base'] == BASE and record['profile'] == profile and
            record['target'] == ('h7_mac_CM4' if profile == 'cm4' else 'h7_mac_CM7'),
            str(path) + ': unexpected source identity or target')
    size = record['size']
    require(set(size) == {'code', 'ro', 'rw', 'zi'} and all(type(x) is int and x >= 0 for x in size.values()),
            str(path) + ': invalid ROM/RAM program size')
    log_path = directory/'build.log'; log = log_path.read_text(errors='replace')
    diagnostics = re.findall(r'(\d+) Error\(s\), (\d+) Warning\(s\)', log)
    require(bool(diagnostics) and diagnostics[-1] == ('0', '0') and 'aborted' not in log.lower(),
            str(log_path) + ': final log is not an uncancelled 0 Error / 0 Warning build')
    parsed_size = re.findall(r'Program Size: Code=(\d+) RO-data=(\d+) RW-data=(\d+) ZI-data=(\d+)', log)
    require(bool(parsed_size) and dict(zip(('code','ro','rw','zi'), map(int, parsed_size[-1]))) == size,
            str(log_path) + ': program size disagrees with build result')
    values = {kind: artifact(record, kind, directory) for kind in ('axf', 'hex', 'map')}
    summary = {'build_result': str(path), 'build_result_sha256': sha(path.read_bytes()),
               'native_exit': 0, 'errors': 0, 'warnings': 0, 'size': size,
               'build_log_sha256': sha(log_path.read_bytes()),
               'artifacts': {kind: {'path': str(value[0]), 'sha256': sha(value[1]), 'bytes': len(value[1])}
                             for kind, value in values.items()}}
    return summary, values


def verify_sources(before, after, token_path):
    token = load(token_path)
    require(token['status'] == 'PASS' and token['baseline'] == BASE and not token['errors'],
            'Token report is not a PASS for the frozen baseline')
    rows = token['files']; expected = {row['path']: row for row in rows}
    require(len(rows) == len(expected) == 54, 'Token report must enumerate exactly 54 source files')
    for row in rows:
        require(row['tokens_equal'] is True and row['preprocessing_directives_equal'] is True and
                row['diagnostic_invocation_lines_equal'] is True,
                'Token/directive/diagnostic identity failed: ' + row['path'])
    result, manifests = {}, {}
    for label, directory in (('before', before), ('after', after)):
        path = directory/'SOURCE_MANIFEST.json'; manifest = load(path)
        require(manifest['base'] == BASE and manifest['phase'] == label,
                str(path) + ': wrong baseline or phase')
        files = manifest['files']; mismatches = []
        source = (directory/'source').resolve()
        for name, wanted in files.items():
            current = (source/name).resolve()
            require(current.is_relative_to(source), 'Source manifest path escapes snapshot: ' + name)
            if not current.is_file() or sha(current.read_bytes()) != wanted:
                mismatches.append(name)
        require(not mismatches, str(path) + ': snapshot input changes: ' + str(mismatches[:16]))
        for name, row in expected.items():
            require(files.get(name) == row[label+'_sha256'], str(path) + ': 54-file source mismatch: ' + name)
        manifests[label] = files
        result[label] = {'path': str(path), 'sha256': sha(path.read_bytes()),
                         'all_manifest_files_verified': len(files),
                         'source_54_sha256': {name: files[name] for name in sorted(expected)}}
    require(set(manifests['before']) == set(manifests['after']), 'Snapshot source path sets changed')
    changed = [name for name in manifests['before'] if manifests['before'][name] != manifests['after'][name]]
    require(set(changed) <= set(expected), 'Non-allowlisted snapshot inputs differ: ' + str(sorted(set(changed)-set(expected))))
    return {'token_report': str(token_path), 'token_report_sha256': sha(token_path.read_bytes()),
            'source_changes_within_54': changed, 'manifests': result}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--before', type=pathlib.Path, required=True)
    parser.add_argument('--after', type=pathlib.Path, required=True)
    parser.add_argument('--token-report', type=pathlib.Path, default=DEFAULT_TOKEN)
    parser.add_argument('--output', type=pathlib.Path, required=True, help='新建JSON，不覆盖已有结果')
    args = parser.parse_args()
    output = args.output.resolve()
    if output.exists(): parser.error('Output exists; preserve previous evidence')
    output.parent.mkdir(parents=True, exist_ok=True)
    report = {'status': 'NOT_COMPARABLE', 'scope': 'FORMAL_FLASH_LOAD_BYTE_EQUIVALENCE',
              'baseline': BASE, 'generated_at_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
              'tool_sha256': sha(pathlib.Path(__file__).read_bytes()), 'elf_parser': 'Strict stdlib ELF32 ARM PT_LOAD',
              'flash_range': {'start': '0x08000000', 'end_exclusive': '0x08200000'},
              'before': str(args.before.resolve()), 'after': str(args.after.resolve()), 'profiles': {},
              'binary_equivalent': False, 'hardware': 'NOT_RUN', 'errors': []}
    gates, inputs = {}, {}
    # 所有六次正式构建都通过前，不解析任何镜像或制造局部二进制PASS。
    for phase, directory in (('before', args.before.resolve()), ('after', args.after.resolve())):
        gates[phase], inputs[phase] = {}, {}
        for profile in PROFILES:
            try:
                gates[phase][profile], inputs[phase][profile] = build_gate(directory/profile, profile)
            except Exception as error:
                report['errors'].append({'stage': 'build_gate', 'phase': phase, 'profile': profile,
                                         'error': type(error).__name__ + ': ' + str(error)})
    report['build_gates'] = gates
    if not report['errors']:
        try:
            report['source_identity'] = verify_sources(args.before.resolve(), args.after.resolve(), args.token_report.resolve())
        except Exception as error:
            report['errors'].append({'stage': 'source_identity', 'error': type(error).__name__ + ': ' + str(error)})
    if not report['errors']:
        for profile in PROFILES:
            row = {'status': 'FAIL', 'errors': []}; report['profiles'][profile] = row
            images = {}
            try:
                for phase in ('before', 'after'):
                    data = inputs[phase][profile]
                    hex_image, hex_meta = parse_hex(data['hex'][1])
                    elf_image, elf_meta = parse_elf(data['axf'][1])
                    maps = parse_map(data['map'][1], profile)
                    cross = compare_images(hex_image, elf_image)
                    row[phase] = {'hex': {**image_summary(hex_image), **hex_meta},
                                  'elf': {**image_summary(elf_image), **elf_meta},
                                  'hex_elf_crosscheck': cross, 'map': maps}
                    require(cross['equal'], phase + ': HEX/PT_LOAD differ; padding and actual bytes are not ignored')
                    images[phase] = hex_image
                row['flash_comparison'] = compare_images(images['before'], images['after'])
                row['program_size_equal'] = gates['before'][profile]['size'] == gates['after'][profile]['size']
                row['execution_regions_equal'] = row['before']['map']['execution_regions'] == row['after']['map']['execution_regions']
                row['static_stacks_equal'] = row['before']['map']['allocated_stack_symbols'] == row['after']['map']['allocated_stack_symbols']
                row['elf_entry_equal'] = row['before']['elf']['entry'] == row['after']['elf']['entry']
                row['hex_start_addresses_equal'] = row['before']['hex']['start_addresses'] == row['after']['hex']['start_addresses']
                require(row['flash_comparison']['equal'] and all(row[k] for k in
                    ('program_size_equal', 'execution_regions_equal', 'static_stacks_equal', 'elf_entry_equal', 'hex_start_addresses_equal')),
                    'Flash bytes or load entry/resource layout changed')
                row['status'] = 'BIN_EQUIVALENT'
            except Exception as error:
                row['errors'].append(type(error).__name__ + ': ' + str(error))
                report['errors'].append({'stage': 'compare', 'profile': profile, 'errors': row['errors']})
        report['binary_equivalent'] = len(report['profiles']) == 3 and all(
            row['status'] == 'BIN_EQUIVALENT' for row in report['profiles'].values()) and not report['errors']
        report['status'] = 'BIN_EQUIVALENT' if report['binary_equivalent'] else 'FAIL'
    report['interpretation'] = ('All Flash code/constants/initial-data physical address bytes match in both formats; '
        'debug-only ELF differences are not a runtime difference. This is not hardware acceptance.' if report['binary_equivalent'] else
        'No binary-equivalence claim; inspect gates and differences. No padding/absent bytes are silently filled or ignored.')
    with output.open('x', encoding='utf-8', newline='\n') as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2); stream.write('\n')
    print(json.dumps({'status': report['status'], 'binary_equivalent': report['binary_equivalent'],
                      'profiles': {name: row['status'] for name, row in report['profiles'].items()},
                      'errors': report['errors'], 'output': str(output)}, ensure_ascii=False))
    return 0 if report['binary_equivalent'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
