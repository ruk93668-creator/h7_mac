"""H3 PC viewer/recorder. This program never sends a board command."""
from __future__ import annotations
import argparse
from dataclasses import asdict
from io import BytesIO
from ipaddress import IPv4Address
import json
from pathlib import Path
import queue
import secrets
import socket
import threading
import time
import tkinter as tk
from PIL import Image, ImageDraw, ImageTk

from h3_common import (DatagramArchive, StrictWindow, decode_jpeg, dump, line,
                       manifest, sha_file, utc_now, wire)
from mjpeg_avi import MjpegAvi
import optical_clock


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--run-id', required=True)
    parser.add_argument('--software-sha', required=True)
    parser.add_argument('--firmware-sha256', required=True)
    parser.add_argument('--bind', type=IPv4Address, default=IPv4Address('192.168.50.10'))
    parser.add_argument('--peer-ip', type=IPv4Address, default=IPv4Address('192.168.50.2'))
    parser.add_argument('--port', type=int, default=5600)
    parser.add_argument('--frames', type=int, default=300)
    parser.add_argument('--max-seconds', type=float, default=300)
    parser.add_argument('--source-period-ms', type=int, default=200)
    parser.add_argument('--stop-evidence', type=Path, required=True,
                        help='parent creates genuine STOP evidence here; tool never issues STOP')
    args = parser.parse_args()
    if (args.frames < 100 or not 1 <= args.port <= 65535 or args.max_seconds <= 0
            or args.source_period_ms < 100 or len(args.software_sha) != 40
            or len(args.firmware_sha256) != 64):
        parser.error('invalid limits, SHA, or optical period (minimum 100 ms)')
    try:
        int(args.software_sha, 16)
        int(args.firmware_sha256, 16)
    except ValueError:
        parser.error('SHA must be hexadecimal')
    args.software_sha = args.software_sha.lower()
    args.firmware_sha256 = args.firmware_sha256.lower()
    if args.stop_evidence.exists():
        parser.error('STOP evidence must be a new, absent path for this run')
    args.output.mkdir(parents=True, exist_ok=False)
    root = args.output
    (root / 'frames').mkdir()
    session = secrets.randbits(32)
    config = {**{k: str(v) if isinstance(v, (Path, IPv4Address)) else v for k, v in vars(args).items()},
              'utc_start': utc_now(), 'optical_session': session,
              'data_window': 'first configured N completed frames; no warmup or fastest-window choice',
              'latency_gate': 'external physical screen recording required; draw/submit times are diagnostics'}
    config['host_source_sha256'] = {path.name: sha_file(path) for path in sorted(Path(__file__).resolve().parent.glob('*.py'))}
    config['unchanged_receiver_dependency_sha256'] = sha_file(wire.__file__)
    dump(root / 'RUN_CONFIG.json', config)
    archive = DatagramArchive(root)
    frames_log = (root / 'frames.jsonl').open('x', encoding='utf-8')
    display_log = (root / 'display.jsonl').open('x', encoding='utf-8')
    source_log = (root / 'optical_reference.jsonl').open('x', encoding='utf-8')
    window = StrictWindow(args.frames, str(args.peer_ip))
    decoded_video = MjpegAvi(root / 'decoded_mjpeg.avi', 320, 240)
    display_video = MjpegAvi(root / 'display_mjpeg.avi', 656, 280)
    ready = queue.Queue(maxsize=32)
    stopped = threading.Event()
    errors, shown_ids = [], []
    data_done = threading.Event()
    start = time.monotonic_ns()
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    worker = None
    window_ui = None

    def receive():
        closure = False
        try:
            while not stopped.is_set():
                try:
                    payload, peer = sock.recvfrom(65535)
                except socket.timeout:
                    window.expire(time.monotonic_ns())
                    continue
                now = time.monotonic_ns()
                row = archive.append(payload, peer, now, 'closure' if closure else 'data')
                if closure:
                    frame = window.receiver.feed(payload, peer, now / 1e9)
                    if frame is None:
                        continue
                    try:
                        image = decode_jpeg(frame.jpeg)
                    except (OSError, ValueError):
                        image = None
                    result = frame, image
                else:
                    result = window.feed(payload, peer, now)
                if result is None:
                    continue
                frame, image = result
                filename = f"{'closure' if closure else 'data'}_{row['index']:09d}_{frame.info.frame_id:08x}.jpg"
                path = root / 'frames' / filename
                path.write_bytes(frame.jpeg)
                line(frames_log, {'datagram_index': row['index'], 'phase': row['phase'],
                     'frame': asdict(frame.info), 'monotonic_ns': now, 'utc': utc_now(),
                     'file': path.relative_to(root).as_posix(), 'sha256': sha_file(path),
                     'jpeg_decoded': image is not None, 'dimensions': list(image.size) if image else None})
                if image is not None:
                    decoded_video.append(frame.jpeg)
                    try:
                        ready.put_nowait((row['phase'], frame.info.frame_id, image, now))
                    except queue.Full:
                        if not closure:
                            window.errors['display_queue_overflows'] += 1
                        errors.append({'kind': 'display_queue_overflow', 'phase': row['phase'], 'utc': utc_now()})
                if not closure and len(window.frame_ids) >= args.frames:
                    dump(root / 'DATA_WINDOW.json', window.finish())
                    closure = True
                    data_done.set()
                    print('DATA_WINDOW_COMPLETE: preserve capture; request genuine Supervisor STOP and supply STOP evidence.', flush=True)
        except Exception as error:
            errors.append({'kind': 'receive_exception', 'error': repr(error), 'utc': utc_now()})
            stopped.set()

    try:
        sock.bind((str(args.bind), args.port))
        sock.settimeout(.05)
        window_ui = tk.Tk()
        window_ui.title(f'H3 {args.run_id} — physical reference / received video')
        window_ui.geometry('672x340')
        label = tk.Label(window_ui)
        label.pack()
        status = tk.Label(window_ui, text='Receiver armed. Start through Supervisor. Keep external recording active.')
        status.pack()
        reference = optical_clock.render(session, 0)
        received_image = Image.new('RGB', (320, 240), '#333333')
        photo = None
        sequence, next_source = 0, 0

        def close():
            errors.append({'kind': 'operator_closed_before_stop_evidence', 'utc': utc_now()})
            stopped.set()

        window_ui.protocol('WM_DELETE_WINDOW', close)
        worker = threading.Thread(target=receive, name='H3PCReceiver', daemon=True)
        worker.start()
        print(f'RECEIVER_ARMED run={args.run_id} optical_session={session:08x}; no board command sent.', flush=True)
        while not stopped.is_set():
            now = time.monotonic_ns()
            if (now - start) / 1e9 > args.max_seconds:
                errors.append({'kind': 'capture_deadline', 'utc': utc_now()})
                break
            changed, displayed = False, None
            if now >= next_source:
                reference = optical_clock.render(session, sequence, (now - start) // 1_000_000)
                line(source_log, {'session': session, 'sequence': sequence, 'utc': utc_now(),
                                  'draw_request_ns': now, 'endpoint': 'software_request_only'})
                sequence = (sequence + 1) & 0xffffffff
                next_source = now + args.source_period_ms * 1_000_000
                changed = True
            try:
                # One image per UI iteration: never silently replace pending frames.
                phase, ident, received_image, completed_ns = ready.get_nowait()
                displayed = phase, ident, completed_ns
                changed = True
            except queue.Empty:
                pass
            if changed:
                canvas = Image.new('RGB', (656, 280), 'white')
                canvas.paste(reference, (0, 0))
                canvas.paste(received_image, (336, 0))
                ImageDraw.Draw(canvas).text((8, 250), 'PC reference | camera must view reference; received image at right', fill='black')
                photo = ImageTk.PhotoImage(canvas)
                label.configure(image=photo)
                window_ui.update_idletasks()
                stream = BytesIO()
                canvas.save(stream, 'JPEG', quality=90)
                display_video.append(stream.getvalue())
                if displayed:
                    phase, ident, completed_ns = displayed
                    if phase == 'data':
                        shown_ids.append(ident)
                    line(display_log, {'phase': phase, 'frame_id': ident, 'utc': utc_now(),
                         'completed_ns': completed_ns, 'tk_submit_ns': time.monotonic_ns(),
                         'endpoint': 'Tk submission, not proof of physical pixel transition'})
            window_ui.update()
            if data_done.is_set():
                status.configure(text='Data window ended. Await genuine Supervisor STOP evidence; raw closure traffic retained.')
                if args.stop_evidence.exists() and ready.empty():
                    # Verify later; mere file presence never makes the STOP gate pass.
                    break
            time.sleep(.001)
    except KeyboardInterrupt:
        errors.append({'kind': 'operator_interrupt', 'utc': utc_now()})
    except Exception as error:
        errors.append({'kind': 'live_exception', 'error': repr(error), 'utc': utc_now()})
    finally:
        stopped.set()
        if worker is not None:
            worker.join(timeout=2)
            if worker.is_alive():
                errors.append({'kind': 'receiver_thread_did_not_join'})
        sock.close()
        if window_ui is not None:
            window_ui.destroy()
        archive.close()
        frames_log.close()
        display_log.close()
        source_log.close()
        decoded_video.close()
        display_video.close()
        if window.frozen is None:
            dump(root / 'DATA_WINDOW.json', window.finish())
        display_pass = shown_ids == window.frame_ids and not errors
        summary = {'run_id': args.run_id, 'software_sha': args.software_sha,
                   'utc_end': utc_now(), 'data_status': window.frozen['status'],
                   'display_status': 'PASS' if display_pass else 'FAIL',
                   'displayed_data_frame_ids': shown_ids, 'errors': errors,
                   'total_wire_stats_including_closure': asdict(window.receiver.stats),
                   'closure_note': 'DATA_WINDOW is frozen; suffix datagrams/statistics remain preserved separately.',
                   'status': 'DATA_PASS_STOP_PENDING' if window.frozen['status'] == 'PASS' and display_pass else 'FAIL',
                   'physical_latency_status': 'NOT_VERIFIED',
                   'note': 'Final H3 requires independent PCAP, physical optical video, and genuine STOP evidence.'}
        dump(root / 'CAPTURE_SUMMARY.json', summary)
        manifest(root)
        print(json.dumps(summary, ensure_ascii=False), flush=True)
    return 0 if summary['status'] == 'DATA_PASS_STOP_PENDING' else 1


if __name__ == '__main__':
    raise SystemExit(main())
