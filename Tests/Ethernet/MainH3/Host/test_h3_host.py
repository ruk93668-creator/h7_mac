"""Deterministic offline goldens; no socket binding, GUI, board, or real interface."""
from __future__ import annotations
import argparse
import hashlib
from io import BytesIO
import json
from pathlib import Path
import struct
import subprocess
import traceback
import zlib
from PIL import Image, ImageDraw

from h3_common import DatagramArchive, StrictWindow, dump, manifest, read_archive, sha_file, wire
from h3_audit import final_gate, integrity_gate, pcap_gate, parse_raw_stop, stop_gate, validate_optical_rois
from mjpeg_avi import MjpegAvi
import optical_clock as optical
import generate_keil_snapshot as keil

CASES, ASSERTIONS = [], 0


def case(function):
    CASES.append(function)
    return function


def check(value, message='assertion'):
    global ASSERTIONS
    ASSERTIONS += 1
    if not value:
        raise AssertionError(message)


def raises(function, kind=ValueError):
    try:
        function()
    except kind:
        check(True)
    else:
        check(False, f'{kind.__name__} was not raised')


def jpeg(width=320, height=240):
    image = Image.new('RGB', (width, height), '#3f70a0')
    stream = BytesIO()
    image.save(stream, 'JPEG', quality=80)
    return stream.getvalue()


def packets(ident, data=None):
    data = jpeg() if data is None else data
    crc = zlib.crc32(data)
    rows = []
    for offset in range(0, len(data), wire.MAX_FRAGMENT):
        part = data[offset:offset + wire.MAX_FRAGMENT]
        flags = (wire.FIRST if offset == 0 else 0) | (wire.LAST if offset + len(part) == len(data) else 0)
        rows.append(wire.HEADER.pack(wire.MAGIC, wire.VERSION, flags, ident, offset, len(data), len(part), 0, ident * 40 & 0xffffffff, crc) + part)
    return rows


def feed_frames(window, count=100, interval=39_000_000, ids=None, start=1_000_000_000):
    ids = range(1, count + 1) if ids is None else ids
    for index, ident in enumerate(ids):
        for n, payload in enumerate(packets(ident)):
            window.feed(payload, ('192.168.50.2', 6000), start + index * interval + n * 1000)


@case
def valid_fixed_100(directory):
    window = StrictWindow(100, '192.168.50.2')
    feed_frames(window)
    result = window.finish()
    check(result['status'] == 'PASS')
    check(abs(result['fps'] - 1000 / 39) < 1e-9)
    check(result['frames'] == 100 and result['pending_frames_at_boundary'] == 0)


@case
def minimum_and_incomplete(directory):
    raises(lambda: StrictWindow(99, '192.168.50.2'))
    window = StrictWindow(100, '192.168.50.2')
    feed_frames(window, count=99)
    check(window.finish()['status'] == 'FAIL')


@case
def slow_entire_window_no_fast_selection(directory):
    window = StrictWindow(100, '192.168.50.2')
    feed_frames(window, count=1)
    feed_frames(window, count=99, ids=range(2, 101), start=11_000_000_000)
    result = window.finish()
    check(result['status'] == 'FAIL' and result['fps'] < 25)
    check(result['first_completion_ns'] < 2_000_000_000)


@case
def missing_frame(directory):
    window = StrictWindow(100, '192.168.50.2')
    feed_frames(window, ids=list(range(1, 51)) + list(range(52, 102)))
    check(window.finish()['strict_errors']['missing_frame_ids'] == 1)
    check(window.frozen['status'] == 'FAIL')


@case
def reordered_fragments(directory):
    window = StrictWindow(100, '192.168.50.2')
    parts = packets(1)
    check(len(parts) >= 2)
    for index, payload in enumerate(reversed(parts)):
        window.feed(payload, ('192.168.50.2', 6000), 1_000_000_000 + index * 1000)
    feed_frames(window, ids=range(2, 101), start=1_039_000_000)
    check(window.finish()['status'] == 'FAIL')
    check(window.frozen['strict_errors']['reordered_fragments'] > 0)


@case
def duplicate_fragment(directory):
    window = StrictWindow(100, '192.168.50.2')
    first = packets(1)[0]
    window.feed(first, ('192.168.50.2', 6000), 900_000_000)
    feed_frames(window)
    check(window.finish()['wire_stats']['duplicate_fragments'] == 1)
    check(window.frozen['status'] == 'FAIL')


@case
def late_completed_fragment(directory):
    window = StrictWindow(100, '192.168.50.2')
    feed_frames(window, count=99)
    window.feed(packets(1)[0], ('192.168.50.2', 6000), 4_850_000_000)
    feed_frames(window, count=1, ids=[100], start=4_900_000_000)
    check(window.finish()['wire_stats']['retired_fragments'] == 1)
    check(window.frozen['status'] == 'FAIL')


@case
def invalid_and_foreign(directory):
    window = StrictWindow(100, '192.168.50.2')
    window.feed(b'broken', ('192.168.50.2', 6000), 1)
    window.feed(packets(999)[0], ('192.168.50.3', 6000), 2)
    feed_frames(window)
    result = window.finish()
    check(result['wire_stats']['invalid_datagrams'] == 1)
    check(result['wire_stats']['foreign_datagrams'] == 1)
    check(result['status'] == 'FAIL')


@case
def crc_damage(directory):
    window = StrictWindow(100, '192.168.50.2')
    for index, part in enumerate(packets(0)):
        changed = bytearray(part)
        changed[-1] ^= 1
        window.feed(bytes(changed), ('192.168.50.2', 6000), index * 1000)
    feed_frames(window)
    check(window.finish()['wire_stats']['crc_errors'] == 1)
    check(window.frozen['status'] == 'FAIL')


@case
def jpeg_dimension_and_decode(directory):
    for image in (jpeg(160, 120), b'not JPEG'):
        window = StrictWindow(100, '192.168.50.2')
        for index, part in enumerate(packets(1, image)):
            window.feed(part, ('192.168.50.2', 6000), index * 1000)
        check(window.errors['decode_errors'] == 1)


@case
def timeout_and_pending(directory):
    window = StrictWindow(100, '192.168.50.2')
    window.feed(packets(1)[0], ('192.168.50.2', 6000), 1)
    window.expire(600_000_001)
    check(window.receiver.stats.timed_out_frames == 1)
    window = StrictWindow(100, '192.168.50.2')
    window.feed(packets(1)[0], ('192.168.50.2', 6000), 1)
    check(window.finish()['pending_frames_at_boundary'] == 1)


@case
def uint32_wrap(directory):
    window = StrictWindow(100, '192.168.50.2')
    ids = [((0xfffffff0 + i) & 0xffffffff) for i in range(100)]
    feed_frames(window, ids=ids)
    check(window.finish()['status'] == 'PASS')


@case
def corrupted_clock_never_produces_fps(directory):
    for value in (-1, .5, float('nan'), True):
        window = StrictWindow(100, '192.168.50.2')
        raises(lambda: window.feed(packets(1)[0], ('192.168.50.2', 6000), value))
    window = StrictWindow(100, '192.168.50.2')
    window.feed(packets(1)[0], ('192.168.50.2', 6000), 100)
    raises(lambda: window.feed(packets(1)[1], ('192.168.50.2', 6000), 99))
    raises(lambda: window.expire(99))


@case
def archive_exact_bytes_and_corruption(directory):
    archive_dir = directory / 'archive'
    archive_dir.mkdir()
    archive = DatagramArchive(archive_dir)
    expected = [b'hello', packets(1)[0]]
    for n, value in enumerate(expected):
        archive.append(value, ('192.168.50.2', 6000), n, 'data' if n == 0 else 'closure')
    archive.close()
    check([data for row, data in read_archive(archive_dir)] == expected)
    check([row['phase'] for row, data in read_archive(archive_dir)] == ['data', 'closure'])
    with (archive_dir / 'datagrams.bin').open('ab') as target:
        target.write(b'x')
    raises(lambda: list(read_archive(archive_dir)))


@case
def avi_real_decoder(directory):
    path = directory / 'golden.avi'
    writer = MjpegAvi(path, 320, 240)
    for unused in range(3):
        writer.append(jpeg())
    writer.close()
    writer.close()
    raises(lambda: writer.append(jpeg()))
    command = ['ffprobe', '-v', 'error', '-count_frames', '-show_entries', 'stream=width,height,nb_read_frames,codec_name', '-of', 'json', str(path)]
    result = subprocess.run(command, capture_output=True, text=True)
    dump(directory / 'FFPROBE_GOLDEN.json', {'command': command, 'returncode': result.returncode, 'stdout': result.stdout, 'stderr': result.stderr})
    check(result.returncode == 0)
    stream = json.loads(result.stdout)['streams'][0]
    check(stream['codec_name'] == 'mjpeg' and stream['width'] == 320 and stream['height'] == 240 and stream['nb_read_frames'] == '3')


@case
def optical_lossy_and_wrap(directory):
    for sequence in (0, 1, 2, 31, 32, 255, 65535, 0x7fffffff, 0xffffffff):
        check(optical.ungray(optical.gray(sequence)) == sequence)
        for quality in (20, 50, 90):
            stream = BytesIO()
            optical.render(0x12345678, sequence).save(stream, 'JPEG', quality=quality)
            with Image.open(BytesIO(stream.getvalue())) as image:
                decoded = optical.decode(image)
            check(decoded['session'] == 0x12345678 and decoded['sequences'] == [sequence])


@case
def optical_roi_and_invalid_identity(directory):
    image = optical.render(9, 27)
    check(optical.decode(image, (16, 16, 303, 16, 303, 207, 16, 207))['sequences'] == [27])
    raises(lambda: optical.decode(image, (-1, 0, 20, 20)))
    raises(lambda: optical.decode(Image.new('RGB', (320, 240), 'gray')))
    broken = image.copy()
    ImageDraw.Draw(broken).rectangle((32, 32, 47, 47), fill='white')
    raises(lambda: optical.decode(broken))
    broken = image.copy()
    ImageDraw.Draw(broken).rectangle((16, 16, 31, 31), fill='white')
    raises(lambda: optical.decode(broken))


def observations():
    rows = []
    for t in range(0, 10_501, 10):
        source = min(20, t // 500)
        received = max([0] + [n for n in range(1, 21) if n * 500 + n * 10 <= t])
        rows.append({'pts_ms': t, 'reference': {'session': 7, 'sequences': [source]},
                     'received': {'session': 7, 'sequences': [received]}})
    return rows


TIMING = {'external_capture_verified': True, 'max_exposure_ms': 2,
          'max_rolling_readout_ms': 3, 'description': 'OFFLINE SYNTHETIC GOLDEN ONLY'}


@case
def physical_p50_p95_max_golden(directory):
    result = optical.physical_transitions(observations(), 7, list(range(1, 21)), TIMING)
    check(result['status'] == 'PASS')
    check(result['estimates']['p50_ms'] == 100)
    check(result['estimates']['p95_ms'] == 190)
    check(result['estimates']['max_ms'] == 200)
    check(result['lower_bounds']['p50_ms'] == 85)
    check(result['upper_bounds']['max_ms'] == 215)
    result['evidence_kind'] = 'OFFLINE_SIMULATION_NOT_HARDWARE_PASS'
    dump(directory / 'OPTICAL_QUANTILE_GOLDEN.json', result)


@case
def optical_missing_bounds_never_pass(directory):
    check(optical.physical_transitions(observations(), 7, list(range(1, 21)), {})['status'] == 'NOT_VERIFIED')
    raises(lambda: optical.physical_transitions(observations(), 7, [1], {**TIMING, 'max_exposure_ms': float('nan')}))
    raises(lambda: optical.physical_transitions(observations(), 7, [1], {**TIMING, 'max_exposure_ms': True}))
    raises(lambda: optical.physical_transitions([{'pts_ms': 2}, {'pts_ms': 1}], 7, [1], TIMING))


@case
def optical_ambiguous_censored_missing(directory):
    rows = observations()
    rows[50]['reference']['sequences'] = [1, 2]
    result = optical.physical_transitions(rows, 7, list(range(1, 21)), TIMING)
    check(result['status'] == 'NOT_VERIFIED')
    check(any(row['reason'] == 'ambiguous_or_obscured_transition_endpoint' for row in result['rejected']))
    check(optical.physical_transitions(observations(), 7, [0], TIMING, minimum_samples=1)['status'] == 'NOT_VERIFIED')
    check(optical.physical_transitions(observations(), 7, [99], TIMING, minimum_samples=1)['status'] == 'NOT_VERIFIED')


@case
def optical_no_valid_preceding_endpoint(directory):
    rows = observations()
    rows[49]['reference'] = None
    result = optical.physical_transitions(rows, 7, list(range(1, 21)), TIMING)
    check(result['status'] == 'NOT_VERIFIED')


def fixture_run(directory):
    run = directory / 'run'
    run.mkdir()
    dump(run / 'RUN_CONFIG.json', {'run_id': 'OFFLINE_GOLDEN', 'software_sha': '1' * 40,
        'firmware_sha256': 'f' * 64,
        'bind': '192.168.50.10', 'peer_ip': '192.168.50.2', 'port': 5600, 'frames': 100})
    window = StrictWindow(100, '192.168.50.2')
    feed_frames(window)
    dump(run / 'DATA_WINDOW.json', window.finish())
    dump(run / 'CAPTURE_SUMMARY.json', {'run_id': 'OFFLINE_GOLDEN', 'software_sha': '1' * 40,
        'display_status': 'PASS', 'errors': []})
    return run


@case
def stop_absent_and_invented_terminal_rejected(directory):
    run = fixture_run(directory)
    check(stop_gate(run, None)['status'] == 'NOT_VERIFIED')
    fake = directory / 'fake_stop.json'
    dump(fake, {'run_id': 'OFFLINE_GOLDEN', 'software_sha': '1' * 40, 'terminal_event': 'STOPPED'})
    check(stop_gate(run, fake)['status'] == 'NOT_VERIFIED')


@case
def final_gate_never_uses_software_age(directory):
    run = fixture_run(directory)
    output = directory / 'final'
    output.mkdir()
    result = final_gate(run, {'status': 'PASS'}, {'software_age_ms': 1}, {'status': 'PASS'}, output)
    check(result['status'] == 'NOT_VERIFIED')
    check(result['gates']['physical_optical_latency'] == 'NOT_VERIFIED')


@case
def stop_complete_identity_and_raw_hash(directory):
    run = fixture_run(directory)
    source = directory / 'SUPERVISOR_RAW_SIMULATION.txt'
    record = {'run_id': 'OFFLINE_GOLDEN', 'software_sha': '1' * 40, 'firmware_sha256': 'f' * 64,
        'controller_revision': 7, 'supervisor_command_id': 601, 'terminal_command_id': 601, 'terminal_sequence': 81,
        'network_requested_operation': 17, 'network_desired_running': False,
        'active': 0, 'uncertain': 0, 'driver_state': 1, 'udp_pcb': 0,
        'controller_first_fault': 0, 'controller_command_result': 0, 'controller_cleanup_result': 0,
        'controller_timed_out': False, 'supervisor_first_fault': 0,
        'tcp_pcb': 0, 'tcp_seg': 0, 'pbuf': 0, 'heap': 0, 'network_draining': False, 'network_flags': 0,
        'terminal_result': 0, 'terminal_service': 5, 'terminal_requester': 2,
        'terminal_real_hardware': True, 'terminal_hardware_state': 1,
        'terminal_hardware_flags': 0,
        'network_instance_owned': False, 'network_pending_valid': False,
        'camera_terminal_service': 0, 'camera_terminal_requester': 2,
        'camera_terminal_result': 0, 'camera_terminal_real_hardware': True, 'camera_terminal_hardware_state': 1,
        'network_terminal_hardware_state_start': 3, 'camera_terminal_hardware_state_start': 3,
        'network_terminal_real_hardware_start': True, 'camera_terminal_real_hardware_start': True,
        'camera_terminal_command_id': 602, 'camera_terminal_sequence': 91, 'camera_terminal_hardware_flags': 5,
        'network_terminal_sequence_start': 80, 'camera_terminal_sequence_start': 90,
        'network_terminal_command_id_start': 599, 'camera_terminal_command_id_start': 598,
        'supervisor_planning': False, 'observed_monotonic_ns': 5_000_000_000,
        'irq_dma_error_start': 0, 'irq_dma_error_end': 0, 'irq_mac_error_start': 0, 'irq_mac_error_end': 0,
        'mdio_wait_timeouts_start': 0, 'mdio_wait_timeouts_end': 0, 'mdio_wait_timeouts_delta': 0,
        'evidence_kind': 'synthetic_offline_fixture'}
    for name in ('stage', 'tick_ms', 'macmdioar', 'macmdiodr', 'hclk_hz', 'mdc_clock_range', 'phy_address', 'phy_register', 'write'):
        record['first_mdio_fault_' + name] = 0
    source.write_text(''.join(f'H3RAW {key}={int(value) if type(value) is bool else value}\n' for key, value in record.items()), encoding='utf-8')
    record['raw_sources'] = [{'path': str(source.resolve()), 'sha256': sha_file(source)}]
    path = directory / 'STOP_SYNTHETIC.json'
    dump(path, record)
    parsed = stop_gate(run, path)
    check(parsed['original_values_match'] is True)
    check(parsed['status'] == 'NOT_VERIFIED', 'synthetic fixture must never satisfy hardware STOP')
    wrong = {**record, 'terminal_real_hardware': False}
    path = directory / 'STOP_NOT_HARDWARE.json'
    dump(path, wrong)
    check(stop_gate(run, path)['status'] == 'NOT_VERIFIED')
    wrong = {**record, 'software_sha': '2' * 40}
    path = directory / 'STOP_WRONG_RUN.json'
    dump(path, wrong)
    check(stop_gate(run, path)['status'] == 'NOT_VERIFIED')
    source.write_text('changed', encoding='utf-8')
    check(stop_gate(run, directory / 'STOP_SYNTHETIC.json')['status'] == 'NOT_VERIFIED')


@case
def arbitrary_raw_text_and_conflicts_rejected(directory):
    source = directory / 'arbitrary.txt'
    source.write_text('arbitrary text, not a real raw snapshot', encoding='utf-8')
    values, errors = parse_raw_stop([{'path': str(source), 'sha256': sha_file(source)}], directory)
    check(values == {} and errors == [])
    source.write_text('H3RAW terminal_command_id=1\nH3RAW terminal_command_id=2\n', encoding='utf-8')
    values, errors = parse_raw_stop([{'path': str(source), 'sha256': sha_file(source)}], directory)
    check(bool(errors))


@case
def hardware_fault_and_mdio_review_gates(directory):
    stop_complete_identity_and_raw_hash(directory)
    path = directory / 'STOP_SYNTHETIC.json'
    original = json.loads(path.read_text(encoding='utf-8'))
    source = Path(original['raw_sources'][0]['path'])
    for change, filename, expected, reason in (
        ({'irq_dma_error_end': 1}, 'DMA_FAULT.json', 'FAIL', 'irq_dma_error_end'),
        ({'irq_mac_error_start': 1}, 'MAC_FAULT.json', 'FAIL', 'irq_mac_error_start'),
        ({'mdio_wait_timeouts_end': 1, 'mdio_wait_timeouts_delta': 1,
          'first_mdio_fault_stage': 2, 'first_mdio_fault_hclk_hz': 240000000},
         'MDIO_INCREMENT.json', 'NOT_VERIFIED', 'MDIO increment requires'),
        ({'camera_terminal_hardware_flags': 7}, 'CAMERA_HELD.json', 'NOT_VERIFIED', 'Camera READY'),
        ({'terminal_sequence': original['network_terminal_sequence_start']},
         'OLD_TERMINAL.json', 'NOT_VERIFIED', 'network retirement needs')):
        record = {**original, **change}
        source.write_text(''.join(f'H3RAW {key}={int(value) if type(value) is bool else value}\n'
            for key, value in record.items() if key != 'raw_sources'), encoding='utf-8')
        record['raw_sources'] = [{'path': str(source), 'sha256': sha_file(source)}]
        case_path = directory / filename
        dump(case_path, record)
        result = stop_gate(directory / 'run', case_path)
        check(result['status'] == expected)
        check(any(reason in error for error in result['errors']))


@case
def optical_distinct_endpoints_required(directory):
    validate_optical_rois([16, 16, 288, 192], [352, 16, 288, 192])
    check(True)
    raises(lambda: validate_optical_rois([16, 16, 288, 192], [16, 16, 288, 192]))
    raises(lambda: validate_optical_rois([16, 16, 288, 192], [100, 16, 288, 192]))
    raises(lambda: validate_optical_rois([float('nan'), 16, 288, 192], [352, 16, 288, 192]))


@case
def generated_keil_files_read_only_public_sources(directory):
    init_text, init_map = keil.generate('init', 'OFFLINE_GOLDEN', '1' * 40, 'f' * 64)
    start_text, start_map = keil.generate('start', 'OFFLINE_GOLDEN', '1' * 40, 'f' * 64)
    check('mdio_wait_timeouts_start' in init_map and 'mdio_wait_timeouts_start' not in start_map)
    check(start_map['camera_terminal_sequence_start'] == 'g_h3_status.supervisor.camera.sequence')
    log = directory / 'INIT_CONSOLE_SYNTHETIC.txt'
    log.write_text('H3RAW run_id=OFFLINE_GOLDEN\nH3RAW software_sha=' + '1' * 40 +
        '\nH3RAW firmware_sha256=' + 'f' * 64 + '\nH3RAW evidence_kind=hardware_keil_console\nH3RAW mdio_wait_timeouts_start=67\n', encoding='utf-8')
    end_text, end_map = keil.generate('end', 'OFFLINE_GOLDEN', '1' * 40, 'f' * 64, log)
    check(end_map['mdio_wait_timeouts_delta'] == '(g_network_status.driver.mdio_wait_timeouts - 67U)')
    check(end_map['network_requested_operation'] == 'g_h3_status.supervisor.network_config.requested_operation')
    check('camera_outstanding_leases' not in end_map)
    for phase, text in (('init', init_text), ('start', start_text), ('end', end_text)):
        (directory / (phase + '.ini')).write_text(text, encoding='ascii')
        check(all(row.startswith('printf(') and len(row) < 240 for row in text.splitlines()))
        check('snapshot_' + phase + '_tick_begin' in text and 'snapshot_' + phase + '_tick_end' in text)
    raises(lambda: keil.generate('end', 'OFFLINE_GOLDEN', '1' * 40, 'f' * 64))
    raises(lambda: keil.generate('init', 'bad";RST', '1' * 40, 'f' * 64))


@case
def immutable_capture_integrity_and_saved_jpeg(directory):
    run = fixture_run(directory)
    (run / 'frames').mkdir()
    archive = DatagramArchive(run)
    rows = []
    for n in range(100):
        data = jpeg()
        for index, payload in enumerate(packets(n + 1, data)):
            archive.append(payload, ('192.168.50.2', 6000), 1_000_000_000 + n * 39_000_000 + index * 1000, 'data')
        path = run / 'frames' / f'{n + 1}.jpg'
        path.write_bytes(data)
        rows.append({'phase': 'data', 'file': f'frames/{n + 1}.jpg', 'sha256': sha_file(path),
                     'frame': {'frame_id': n + 1, 'length': len(data), 'crc32': zlib.crc32(data)}})
    archive.close()
    with (run / 'frames.jsonl').open('x', encoding='utf-8') as target:
        target.write(''.join(json.dumps(row) + '\n' for row in rows))
    manifest(run)
    check(integrity_gate(run)['status'] == 'PASS')
    (run / 'frames' / '1.jpg').write_bytes(jpeg(160, 120))
    result = integrity_gate(run)
    check(result['status'] == 'FAIL')
    check('saved JPEG differs byte-for-byte from original UDP reassembly' in result['errors'])


@case
def image_observations_and_golden_physical_delay(directory):
    # Synthetic two-pane images exercise the decoder before the timing model.
    # A successful software oracle does not assert external hardware provenance.
    rows = []
    for index in range(61):
        pts = index * 100
        source_seq = min(10, index // 5)
        receive_seq = min(10, max(0, (index - 1) // 5))
        image = Image.new('RGB', (656, 240), 'white')
        image.paste(optical.render(19, source_seq), (0, 0))
        image.paste(optical.render(19, receive_seq), (336, 0))
        stream = BytesIO()
        image.save(stream, 'JPEG', quality=40)
        with Image.open(BytesIO(stream.getvalue())) as decoded:
            rows.append({'pts_ms': pts, 'reference': optical.decode(decoded, (16, 16, 288, 192)),
                         'received': optical.decode(decoded, (352, 16, 288, 192))})
    result = optical.physical_transitions(rows, 19, list(range(1, 11)), {**TIMING, 'max_exposure_ms': 0, 'max_rolling_readout_ms': 0})
    check(result['status'] == 'PASS')
    check(result['estimates']['p50_ms'] == 100 and result['estimates']['p95_ms'] == 100 and result['estimates']['max_ms'] == 100)
    check(result['lower_bounds']['p50_ms'] == 0 and result['upper_bounds']['max_ms'] == 200)


def write_pcap(path, packets_with_ns):
    with path.open('xb') as output:
        output.write(struct.pack('<IHHIIII', 0xa1b23c4d, 2, 4, 0, 0, 65535, 1))
        for payload, ns in packets_with_ns:
            udp = struct.pack('!HHHH', 6000, 5600, 8 + len(payload), 0) + payload
            ip = struct.pack('!BBHHHBBH4s4s', 0x45, 0, 20 + len(udp), 1, 0, 64, 17, 0,
                bytes((192, 168, 50, 2)), bytes((192, 168, 50, 10)))
            data = b'\x01' * 12 + b'\x08\x00' + ip + udp
            seconds, nanos = divmod(ns, 1_000_000_000)
            output.write(struct.pack('<IIII', seconds, nanos, len(data), len(data)) + data)


@case
def pcap_exact_original_window_and_prefix_loss(directory):
    run = fixture_run(directory)
    archive = DatagramArchive(run)
    rows = []
    for n in range(100):
        for index, payload in enumerate(packets(n + 1)):
            ns = 1_000_000_000 + n * 39_000_000 + index * 1000
            archive.append(payload, ('192.168.50.2', 6000), ns, 'data')
            rows.append((payload, ns))
    archive.close()
    tshark = 'C:/Program Files/Wireshark/tshark.exe'
    check(Path(tshark).is_file(), 'tshark required for full offline PCAP gate')
    capture = directory / 'exact.pcap'
    write_pcap(capture, rows)
    output = directory / 'exact_audit'
    output.mkdir()
    result = pcap_gate(run, capture, output, tshark)
    check(result['status'] == 'PASS')
    check(result['journal_datagrams'] == len(rows))
    capture = directory / 'prefix_loss.pcap'
    write_pcap(capture, [(packets(0)[0], 900_000_000)] + rows)
    output = directory / 'prefix_audit'
    output.mkdir()
    check(pcap_gate(run, capture, output, tshark)['status'] == 'FAIL')


@case
def controller_faults_cannot_hide_behind_clean_retirement(directory):
    stop_complete_identity_and_raw_hash(directory)
    original = json.loads((directory / 'STOP_SYNTHETIC.json').read_text(encoding='utf-8'))
    source = Path(original['raw_sources'][0]['path'])
    for key, value, expected in (
        ('controller_first_fault', -8, 'FAIL'),
        ('controller_command_result', -5, 'NOT_VERIFIED'),
        ('controller_cleanup_result', -5, 'NOT_VERIFIED'),
        ('controller_timed_out', True, 'FAIL'),
        ('supervisor_first_fault', -8, 'FAIL')):
        record = {**original, key: value}
        source.write_text(''.join(f'H3RAW {name}={int(item) if type(item) is bool else item}\n'
            for name, item in record.items() if name != 'raw_sources'), encoding='utf-8')
        record['raw_sources'] = [{'path': str(source), 'sha256': sha_file(source)}]
        path = directory / (key + '.json')
        dump(path, record)
        result = stop_gate(directory / 'run', path)
        check(result['status'] == expected)
        check(any(key in error for error in result['errors']))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    input_sha256 = {path.name: sha_file(path) for path in sorted(Path(__file__).resolve().parent.glob('*.py'))}
    input_sha256['dependency/udp_video_receiver.py'] = sha_file(wire.__file__)
    results = []
    for function in CASES:
        directory = args.output / function.__name__
        directory.mkdir()
        before = ASSERTIONS
        try:
            function(directory)
            status, error = 'PASS', None
        except Exception:
            status, error = 'FAIL', traceback.format_exc()
        results.append({'case': function.__name__, 'status': status, 'assertions': ASSERTIONS - before, 'error': error})
    result = {'status': 'PASS' if all(row['status'] == 'PASS' for row in results) else 'FAIL',
              'evidence_kind': 'OFFLINE_SOFTWARE_ONLY_NO_BOARD_OR_SOCKET', 'tests': len(results),
              'assertions': ASSERTIONS, 'results': results, 'input_sha256': input_sha256}
    fingerprint = json.dumps([(row['case'], row['assertions']) for row in results], separators=(',', ':'))
    result['case_assertion_fingerprint_sha256'] = hashlib.sha256(fingerprint.encode()).hexdigest()
    result['fixed_regression_gate'] = {'tests': 32, 'assertions': 162,
        'case_assertion_fingerprint_sha256': '5f9c42dad01d75dbf0c0cfdac66ab89552a3b3bf4663bc22f1e165190dbc6e70',
        'passed': len(results) == 32 and ASSERTIONS == 162 and
            result['case_assertion_fingerprint_sha256'] == '5f9c42dad01d75dbf0c0cfdac66ab89552a3b3bf4663bc22f1e165190dbc6e70'}
    if not result['fixed_regression_gate']['passed']:
        result['status'] = 'FAIL'
    dump(args.output / 'HOST_OFFLINE_TESTS.json', result)
    manifest(args.output)
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
