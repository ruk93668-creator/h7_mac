"""Offline H3 PCAP, physical optical video, and genuine STOP evidence gates."""
from __future__ import annotations
import argparse
from decimal import Decimal
import json
import math
from pathlib import Path
import re
import subprocess
import zlib

from PIL import Image
from h3_common import StrictWindow, decode_jpeg, dump, manifest, read_archive, sha_file, utc_now
import optical_clock


def run_recorded(command, output):
    result = subprocess.run([str(value) for value in command], capture_output=True, text=True, encoding='utf-8', errors='replace')
    dump(output, {'command': [str(v) for v in command], 'returncode': result.returncode,
                  'stdout': result.stdout, 'stderr': result.stderr, 'utc': utc_now()})
    if result.returncode:
        raise ValueError(f'external tool failed, see {output}')
    return result.stdout


def pcap_gate(run, capture, output, tshark):
    config = json.loads((run / 'RUN_CONFIG.json').read_text(encoding='utf-8'))
    capture = capture.resolve()
    command = [tshark, '-r', capture, '-Y',
        f"ip.dst == {config['bind']} && ip.proto == 17 && (udp.dstport == {config['port']} || ip.flags.mf == 1 || ip.frag_offset > 0)",
        '-T', 'fields', '-E', 'separator=\t', '-e', 'frame.number', '-e', 'frame.time_epoch',
        '-e', 'ip.src', '-e', 'udp.srcport', '-e', 'udp.payload', '-e', 'ip.flags.mf', '-e', 'ip.frag_offset']
    text = run_recorded(command, output / 'TSHARK_EXECUTION.json')
    packets = []
    fragments = []
    for raw in text.splitlines():
        values = raw.split('\t')
        if len(values) != 7:
            raise ValueError('unexpected tshark field count')
        number, epoch, ip, port, payload, mf, offset = values
        more_fragments = {'True': 1, 'False': 0, '': 0}.get(mf)
        if more_fragments is None:
            more_fragments = int(mf, 0)
        if more_fragments or (int(offset, 0) if offset else 0):
            fragments.append(int(number))
        if payload:
            packets.append((int(number), Decimal(epoch), (ip, int(port)), bytes.fromhex(payload.replace(':', ''))))
    journal = [(row, payload) for row, payload in read_archive(run) if row['phase'] == 'data']
    if not journal:
        raise ValueError('empty data-window journal')
    # Identify the unique exact contiguous datagram sequence, never a faster frame subset.
    matches = []
    for start in range(len(packets) - len(journal) + 1):
        if all(packet[2] == tuple(row['peer']) and packet[3] == payload
               for packet, (row, payload) in zip(packets[start:start + len(journal)], journal)):
            matches.append(start)
    result = {'status': 'FAIL', 'pcap': str(capture), 'pcap_sha256': sha_file(capture),
              'ip_fragment_frames': fragments, 'matching_sequences': len(matches),
              'journal_datagrams': len(journal), 'filtered_pcap_datagrams': len(packets)}
    if len(matches) == 1:
        start = matches[0]
        chosen = packets[start:start + len(journal)]
        audit = StrictWindow(config['frames'], config['peer_ip'])
        for number, epoch, peer, payload in chosen:
            audit.feed(payload, peer, int(epoch * 1_000_000_000))
        detail = audit.finish()
        window_fragments = [n for n in fragments if chosen[0][0] <= n <= chosen[-1][0]]
        prefix_fragments = [n for n in fragments if n < chosen[0][0]]
        result.update({'status': 'PASS' if detail['status'] == 'PASS' and not window_fragments and start == 0 and not prefix_fragments else 'FAIL',
                       'data_window': detail, 'first_pcap_frame': chosen[0][0],
                       'last_pcap_frame': chosen[-1][0], 'window_ip_fragments': window_fragments,
                       'unmatched_prefix_datagrams': start, 'prefix_ip_fragments': prefix_fragments,
                       'outside_window_note': 'capture prefix/suffix retained; not substituted for the fixed journal window'})
    dump(output / 'PCAP_AUDIT.json', result)
    return result


def optical_targets(run):
    data = json.loads((run / 'DATA_WINDOW.json').read_text(encoding='utf-8'))
    rows = [json.loads(line) for line in (run / 'optical_reference.jsonl').read_text(encoding='utf-8').splitlines()]
    first, last = data['window_first_datagram_ns'], data['last_completion_ns']
    return [row['sequence'] for row in rows if first < row['draw_request_ns'] <= last]


def optical_gate(run, video, timing_path, source_roi, received_roi, output, ffmpeg, ffprobe):
    config = json.loads((run / 'RUN_CONFIG.json').read_text(encoding='utf-8'))
    timing = json.loads(timing_path.read_text(encoding='utf-8'))
    if timing.get('source_kind') != 'external_camera_recording_of_both_physical_screen_regions':
        raise ValueError('physical optical video provenance declaration required')
    if not timing.get('device') or not timing.get('exposure_readout_evidence'):
        raise ValueError('capture device and exposure/readout evidence description required')
    if type(timing.get('max_exposure_ms')) not in (int, float) or timing['max_exposure_ms'] <= 0:
        raise ValueError('actual external camera exposure bound must be positive; unknown/zero is not evidence')
    video_sha = sha_file(video)
    timing_bound = (timing.get('video_sha256') == video_sha and timing.get('run_id') == config['run_id']
                    and timing.get('optical_session') == config['optical_session'])
    if not timing_bound:
        raise ValueError('external capture timing evidence must bind video SHA, run_id and optical session')
    validate_optical_rois(source_roi, received_roi)
    if video_sha in [sha_file(run / name) for name in ('decoded_mjpeg.avi', 'display_mjpeg.avi')]:
        raise ValueError('software-generated archive cannot prove physical presentation')
    frames_dir = output / 'external_frames'
    frames_dir.mkdir(exist_ok=False)
    probe = run_recorded([ffprobe, '-v', 'error', '-select_streams', 'v:0', '-show_frames',
        '-show_entries', 'frame=best_effort_timestamp_time', '-of', 'json', video], output / 'FFPROBE_EXECUTION.json')
    times = [Decimal(row['best_effort_timestamp_time']) for row in json.loads(probe)['frames']]
    run_recorded([ffmpeg, '-hide_banner', '-nostdin', '-v', 'error', '-i', video, '-map', '0:v:0',
                  '-vsync', '0', frames_dir / 'frame_%08d.png'], output / 'FFMPEG_EXECUTION.json')
    paths = sorted(frames_dir.glob('frame_*.png'))
    if len(times) != len(paths):
        raise ValueError('external frame extraction / PTS count mismatch')
    observations = []
    with (output / 'OPTICAL_OBSERVATIONS.jsonl').open('x', encoding='utf-8') as log:
        for pts, path in zip(times, paths):
            row = {'pts_ms': float(pts * 1000), 'file': path.relative_to(output).as_posix(), 'sha256': sha_file(path)}
            with Image.open(path) as image:
                for side, roi in (('reference', source_roi), ('received', received_roi)):
                    try:
                        row[side] = optical_clock.decode(image, roi)
                    except ValueError as error:
                        row[side] = None
                        row[f'{side}_error'] = str(error)
            log.write(json.dumps(row) + '\n')
            observations.append(row)
    targets = optical_targets(run)
    result = optical_clock.physical_transitions(observations, config['optical_session'], targets, timing)
    review = timing.get('endpoint_review', {})
    reviewed = (review.get('approved') is True and review.get('reviewer') and
                review.get('source_role') == 'physical_reference_panel' and
                review.get('received_role') == 'physical_network_video_panel' and
                review.get('video_sha256') == video_sha)
    record = Path(review.get('record_path', ''))
    if not record.is_absolute():
        record = timing_path.parent / record
    reviewed = reviewed and record.is_file() and sha_file(record) == review.get('record_sha256')
    if not reviewed:
        result['status'] = 'NOT_VERIFIED'
        result['endpoint_review_error'] = 'separate physical reference/network-video endpoints need explicit human review tied to original video SHA'
    result.update({'original_external_video': str(video.resolve()), 'video_sha256': video_sha,
                   'source_roi': source_roi, 'received_roi': received_roi, 'timing_file_sha256': sha_file(timing_path),
                   'endpoint_review_required': 'Human must confirm this is the external camera record of both physical panes and the bounds describe that camera.'})
    dump(output / 'OPTICAL_AUDIT.json', result)
    return result


def validate_optical_rois(source, received):
    def bounds(roi):
        if not all(math.isfinite(value) and value >= 0 for value in roi):
            raise ValueError('optical ROI requires finite nonnegative coordinates')
        if len(roi) == 4:
            x, y, width, height = roi
            if width <= 0 or height <= 0:
                raise ValueError('optical ROI has no area')
            return x, y, x + width, y + height
        if len(roi) == 8:
            return min(roi[::2]), min(roi[1::2]), max(roi[::2]), max(roi[1::2])
        raise ValueError('optical ROI must have 4 or 8 values')
    a, b = bounds(source), bounds(received)
    if min(a[2], b[2]) > max(a[0], b[0]) and min(a[3], b[3]) > max(a[1], b[1]):
        raise ValueError('physical reference and received optical ROIs must not overlap')


def parse_raw_stop(sources, base):
    values, errors = {}, []
    for source in sources:
        path = Path(source['path'])
        if not path.is_absolute():
            path = base / path
        if not path.is_file() or sha_file(path) != source['sha256']:
            errors.append('raw STOP source missing/hash mismatch')
            continue
        for text in path.read_text(encoding='utf-8-sig').splitlines():
            match = re.fullmatch(r'H3RAW ([a-z][a-z0-9_]*)=([^\s]+)', text.strip())
            if match:
                key, value = match.groups()
                if key in values and values[key] != value:
                    errors.append(f'conflicting original records for {key}')
                values[key] = value
    return values, errors


def stop_gate(run, evidence):
    config = json.loads((run / 'RUN_CONFIG.json').read_text(encoding='utf-8'))
    data = json.loads((run / 'DATA_WINDOW.json').read_text(encoding='utf-8'))
    result = {'status': 'NOT_VERIFIED', 'errors': []}
    if evidence is None:
        result['errors'].append('STOP evidence absent')
        return result
    row = json.loads(evidence.read_text(encoding='utf-8'))
    # Actual constants from runtime_event.h/network_service.h/service_events.h:
    # NETWORK=5, CONTROL=2, STOP=17, APP_V3_HW_READY=1. No invented STOPPED event.
    expected = {'active': 0, 'uncertain': 0, 'driver_state': 1, 'udp_pcb': 0,
                'controller_first_fault': 0, 'controller_command_result': 0, 'controller_cleanup_result': 0,
                'controller_timed_out': False, 'supervisor_first_fault': 0,
                'tcp_pcb': 0, 'tcp_seg': 0, 'pbuf': 0, 'heap': 0, 'network_draining': False, 'network_flags': 0,
                'terminal_result': 0, 'terminal_service': 5, 'terminal_requester': 2,
                'terminal_real_hardware': True, 'terminal_hardware_state': 1,
                'terminal_hardware_flags': 0, 'network_requested_operation': 17, 'network_desired_running': False,
                'network_instance_owned': False, 'network_pending_valid': False,
                'camera_terminal_service': 0, 'camera_terminal_requester': 2,
                'camera_terminal_result': 0, 'camera_terminal_real_hardware': True, 'camera_terminal_hardware_state': 1,
                'network_terminal_hardware_state_start': 3, 'camera_terminal_hardware_state_start': 3,
                'network_terminal_real_hardware_start': True, 'camera_terminal_real_hardware_start': True,
                'supervisor_planning': False, 'irq_dma_error_start': 0, 'irq_dma_error_end': 0,
                'irq_mac_error_start': 0, 'irq_mac_error_end': 0}
    for name, value in expected.items():
        if row.get(name) != value or type(row.get(name)) is not type(value):
            result['errors'].append(f'{name} must equal {value!r}')
    for name in ('run_id', 'software_sha', 'firmware_sha256'):
        if row.get(name) != config[name]:
            result['errors'].append(f'{name} mismatch')
    for name in ('controller_revision', 'supervisor_command_id', 'terminal_sequence',
                 'camera_terminal_command_id', 'camera_terminal_sequence',
                 'network_terminal_sequence_start', 'camera_terminal_sequence_start',
                 'network_terminal_command_id_start', 'camera_terminal_command_id_start'):
        if type(row.get(name)) is not int or row[name] <= 0:
            result['errors'].append(f'{name} required')
    if row.get('terminal_command_id') != row.get('supervisor_command_id') or not isinstance(row.get('terminal_command_id'), int):
        result['errors'].append('terminal command_id must match the genuine Supervisor STOP submission')
    for side, end_id, end_sequence in (('network', row.get('terminal_command_id'), row.get('terminal_sequence')),
                                       ('camera', row.get('camera_terminal_command_id'), row.get('camera_terminal_sequence'))):
        start_id, start_sequence = row.get(side + '_terminal_command_id_start'), row.get(side + '_terminal_sequence_start')
        if type(end_sequence) is not int or type(start_sequence) is not int or end_sequence <= start_sequence or end_id == start_id:
            result['errors'].append(f'{side} retirement needs a new real terminal after the ACTIVE start baseline')
    camera_flags = row.get('camera_terminal_hardware_flags')
    if type(camera_flags) is not int or not 0 <= camera_flags <= 0xffff or camera_flags & 0xE != 4:
        result['errors'].append('Camera READY requires MEDIA_STOPPED and no FRAME_HELD or DEVICE_ERROR')
    if not isinstance(row.get('observed_monotonic_ns'), int) or row['observed_monotonic_ns'] < data['last_completion_ns']:
        result['errors'].append('STOP observation must follow the fixed data window on this PC monotonic clock')
    sources = row.get('raw_sources', [])
    if not sources:
        result['errors'].append('raw STOP sources absent')
    raw_values, raw_errors = parse_raw_stop(sources, evidence.parent)
    result['errors'].extend(raw_errors)
    extra_fields = {'controller_revision', 'supervisor_command_id', 'terminal_sequence', 'terminal_command_id', 'evidence_kind',
                    'run_id', 'software_sha', 'firmware_sha256', 'mdio_wait_timeouts_start', 'mdio_wait_timeouts_end', 'mdio_wait_timeouts_delta',
                    'camera_terminal_command_id', 'camera_terminal_sequence', 'camera_terminal_hardware_flags',
                    'network_terminal_sequence_start', 'camera_terminal_sequence_start',
                    'network_terminal_command_id_start', 'camera_terminal_command_id_start'}
    fault_fields = {'stage', 'tick_ms', 'macmdioar', 'macmdiodr', 'hclk_hz', 'mdc_clock_range', 'phy_address', 'phy_register', 'write'}
    extra_fields.update('first_mdio_fault_' + name for name in fault_fields)
    for name in fault_fields:
        value = row.get('first_mdio_fault_' + name)
        if type(value) is not int or not 0 <= value <= 0xffffffff:
            result['errors'].append(f'first MDIO scene {name} must be uint32')
    for name in set(expected).union(extra_fields):
        value = row.get(name)
        raw = raw_values.get(name)
        if raw is None:
            result['errors'].append(f'original H3RAW {name} record absent')
            continue
        try:
            parsed = int(raw, 0) if type(value) in (int, bool) else raw
        except ValueError:
            result['errors'].append(f'original {name} value invalid')
            continue
        if value is None or parsed != value:
            result['errors'].append(f'original {name} differs from derived record')
    counters = [row.get('mdio_wait_timeouts_' + suffix) for suffix in ('start', 'end', 'delta')]
    if any(type(value) is not int or value < 0 for value in counters) or counters[1] - counters[0] != counters[2]:
        result['errors'].append('MDIO start/end/delta invalid')
    elif counters[2] > 0:
        review = row.get('mdio_impact_review', {})
        review_path = Path(review.get('record_path', ''))
        if not review_path.is_absolute():
            review_path = evidence.parent / review_path
        reviewed = (review.get('approved') is True and review.get('reviewer') and
            review.get('conclusion') == 'NO_OBSERVED_TRANSPORT_IMPACT' and
            review.get('root_cause_status') == 'NOT_PROVEN' and review.get('source_sha256s') == [source['sha256'] for source in sources] and
            review_path.is_file() and sha_file(review_path) == review.get('record_sha256'))
        if not reviewed:
            result['errors'].append('MDIO increment requires evidence-backed independent/manual transport-impact review; root cause NOT_PROVEN')
    if counters[1] and not row.get('first_mdio_fault_stage'):
        result['errors'].append('MDIO timeout counter has no retained first-fault scene')
    if counters[1] and not row.get('first_mdio_fault_hclk_hz'):
        result['errors'].append('MDIO timeout scene must retain actual HCLK')
    if row.get('evidence_kind') != 'hardware_keil_console':
        result['errors'].append('synthetic/unclassified raw fixture cannot satisfy the hardware STOP gate')
    review = row.get('raw_public_snapshot_review', {})
    review_path = Path(review.get('record_path', ''))
    if not review_path.is_absolute():
        review_path = evidence.parent / review_path
    approved = (review.get('approved') is True and review.get('reviewer') and
        review.get('decision') == 'PUBLIC_SNAPSHOT_RETIREMENT_PROOF_ACCEPTED' and
        review.get('source_sha256s') == [source['sha256'] for source in sources] and
        review_path.is_file() and sha_file(review_path) == review.get('record_sha256'))
    if not approved:
        result['errors'].append('independent review of actual public start/end snapshots and source retirement/identity contract is pending')
    hardware_fail = any(type(row.get(key)) is int and row[key] != 0 for key in
        ('irq_dma_error_start', 'irq_dma_error_end', 'irq_mac_error_start', 'irq_mac_error_end',
         'controller_first_fault', 'supervisor_first_fault')) or row.get('controller_timed_out') is True
    result.update({'status': 'FAIL' if hardware_fail else ('PASS' if not result['errors'] else 'NOT_VERIFIED'),
                   'parsed_original_fields': raw_values, 'original_values_match': not raw_errors and not any('original ' in error for error in result['errors']),
                   'evidence_sha256': sha_file(evidence), 'record': row,
                   'camera_retirement_basis': 'CameraService_StopMedia requires IsStopped/STOP_COMPLETE and StopCapture requires !CameraFrame_Draining before READY; no invented public numeric Lease counter.',
                   'submission_instant': 'NOT_SEPARATELY_CAPTURED; use retained requested_operation=STOP, newer matching public real terminal and independently reviewed Supervisor identity contract, never invent a pending submission trace.',
                   'review_note': 'Parsed original console values still require review against genuine public Supervisor results.'})
    return result


def final_gate(run, pcap, optical, stop, output):
    capture = json.loads((run / 'CAPTURE_SUMMARY.json').read_text(encoding='utf-8'))
    data = json.loads((run / 'DATA_WINDOW.json').read_text(encoding='utf-8'))
    gates = {'data': data['status'], 'display_submission': capture['display_status'],
             'pcap': pcap.get('status', 'NOT_VERIFIED'),
             'physical_optical_latency': optical.get('status', 'NOT_VERIFIED'), 'stop': stop['status']}
    if 'FAIL' in gates.values() or capture['errors']:
        status = 'FAIL'
    else:
        status = 'PASS' if all(value == 'PASS' for value in gates.values()) else 'NOT_VERIFIED'
    report = {'status': status, 'run_id': capture['run_id'], 'software_sha': capture['software_sha'],
              'gates': gates, 'capture_summary_sha256': sha_file(run / 'CAPTURE_SUMMARY.json'),
              'data_window_sha256': sha_file(run / 'DATA_WINDOW.json'),
              'pcap': pcap, 'optical': optical, 'stop': stop,
              'note': 'No software-submit age, old hardware run, fastest window or missing STOP can satisfy H3.'}
    dump(output / 'H3_FINAL.json', report)
    return report


def integrity_gate(run):
    """Recheck the immutable capture before accepting any derived report."""
    errors = []
    config = json.loads((run / 'RUN_CONFIG.json').read_text(encoding='utf-8'))
    window = json.loads((run / 'DATA_WINDOW.json').read_text(encoding='utf-8'))
    capture = json.loads((run / 'CAPTURE_SUMMARY.json').read_text(encoding='utf-8'))
    for row in json.loads((run / 'SHA256SUMS.json').read_text(encoding='utf-8')):
        path = (run / row['path']).resolve()
        if not path.is_relative_to(run.resolve()) or not path.is_file() or sha_file(path) != row['sha256'] or path.stat().st_size != row['bytes']:
            errors.append(f"capture manifest mismatch: {row['path']}")
    if any(capture.get(key) != config.get(key) for key in ('run_id', 'software_sha')):
        errors.append('capture identity mismatch')
    replay = StrictWindow(config['frames'], config['peer_ip'])
    replay_jpegs = {}
    for row, payload in read_archive(run):
        if row['phase'] == 'data':
            complete = replay.feed(payload, row['peer'], row['monotonic_ns'])
            if complete is not None:
                frame, unused = complete
                replay_jpegs[frame.info.frame_id] = frame.jpeg
    detail = replay.finish()
    if detail != window:
        errors.append('original data-window report differs from exact raw replay')
    frame_rows = [json.loads(raw) for raw in (run / 'frames.jsonl').read_text(encoding='utf-8').splitlines()]
    data_rows = [row for row in frame_rows if row['phase'] == 'data']
    if [row['frame']['frame_id'] for row in data_rows] != window['frame_ids']:
        errors.append('saved JPEG list differs from the fixed window')
    for row in frame_rows:
        path = (run / row['file']).resolve()
        if not path.is_relative_to(run.resolve()) or not path.is_file():
            errors.append('JPEG path outside capture or absent')
            continue
        jpeg = path.read_bytes()
        if row['phase'] == 'data' and jpeg != replay_jpegs.get(row['frame']['frame_id']):
            errors.append('saved JPEG differs byte-for-byte from original UDP reassembly')
        if sha_file(path) != row['sha256'] or len(jpeg) != row['frame']['length'] or zlib.crc32(jpeg) != row['frame']['crc32']:
            errors.append('saved JPEG SHA/length/CRC mismatch')
        try:
            decode_jpeg(jpeg)
        except (ValueError, OSError):
            errors.append('saved JPEG decode mismatch')
    return {'status': 'FAIL' if errors else 'PASS', 'errors': errors,
            'manifest_sha256': sha_file(run / 'SHA256SUMS.json')}


def roi(text):
    values = [float(part) for part in text.split(',')]
    if len(values) not in (4, 8):
        raise argparse.ArgumentTypeError('ROI must have 4 or 8 comma-separated numbers')
    return values


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True, help='new audit directory; never overwrite an old result')
    parser.add_argument('--pcap', type=Path)
    parser.add_argument('--tshark', default='C:/Program Files/Wireshark/tshark.exe')
    parser.add_argument('--external-video', type=Path)
    parser.add_argument('--timing-evidence', type=Path)
    parser.add_argument('--source-roi', type=roi)
    parser.add_argument('--received-roi', type=roi)
    parser.add_argument('--ffmpeg', default='ffmpeg')
    parser.add_argument('--ffprobe', default='ffprobe')
    parser.add_argument('--stop-evidence', type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    pcap, optical = {'status': 'NOT_VERIFIED'}, {'status': 'NOT_VERIFIED'}
    try:
        integrity = integrity_gate(args.run)
        dump(args.output / 'CAPTURE_INTEGRITY.json', integrity)
        if integrity['status'] != 'PASS':
            raise ValueError('original capture integrity verification failed')
        if args.pcap:
            pcap = pcap_gate(args.run, args.pcap, args.output, args.tshark)
        if args.external_video:
            if not all((args.timing_evidence, args.source_roi, args.received_roi)):
                raise ValueError('external optical video needs timing evidence and both fixed ROIs')
            optical = optical_gate(args.run, args.external_video, args.timing_evidence,
                args.source_roi, args.received_roi, args.output, args.ffmpeg, args.ffprobe)
        stop = stop_gate(args.run, args.stop_evidence)
        report = final_gate(args.run, pcap, optical, stop, args.output)
    except Exception as error:
        dump(args.output / 'AUDIT_FAILURE.json', {'status': 'FAIL', 'error': repr(error), 'utc': utc_now()})
        manifest(args.output)
        raise
    manifest(args.output)
    print(json.dumps({'status': report['status'], 'gates': report['gates']}))
    return 0 if report['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
