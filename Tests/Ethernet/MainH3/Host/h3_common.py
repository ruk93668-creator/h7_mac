"""Strict H3 audit over the unchanged UDP Video production-wire receiver."""
from __future__ import annotations
from dataclasses import asdict
from datetime import datetime, timezone
from io import BytesIO
import hashlib
import json
from pathlib import Path
import struct
import sys
import zlib

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'UdpVideo'))
import udp_video_receiver as wire

ZERO_STATS = ('invalid_datagrams', 'foreign_datagrams', 'duplicate_fragments',
              'retired_fragments', 'conflicting_frames', 'crc_errors',
              'timed_out_frames', 'evicted_frames')


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec='microseconds')


def sha_file(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as source:
        for block in iter(lambda: source.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def dump(path, value):
    with Path(path).open('x', encoding='utf-8') as output:
        json.dump(value, output, ensure_ascii=False, indent=2, allow_nan=False)


def line(output, value):
    output.write(json.dumps(value, ensure_ascii=False, allow_nan=False) + '\n')
    output.flush()


def manifest(directory):
    root = Path(directory)
    rows = [{'path': path.relative_to(root).as_posix(), 'bytes': path.stat().st_size,
             'sha256': sha_file(path)} for path in sorted(root.rglob('*'))
            if path.is_file() and path.name != 'SHA256SUMS.json']
    dump(root / 'SHA256SUMS.json', rows)
    return rows


def decode_jpeg(jpeg, width=320, height=240):
    with Image.open(BytesIO(jpeg), formats=['JPEG']) as image:
        if image.size != (width, height):
            raise ValueError(f'JPEG dimensions {image.size} != {(width, height)}')
        image.verify()
    with Image.open(BytesIO(jpeg), formats=['JPEG']) as image:
        image.load()
        return image.convert('RGB')


class DatagramArchive:
    """Exact raw payload bytes; length prefix and offsets are independently checked."""
    def __init__(self, directory):
        self.binary = (Path(directory) / 'datagrams.bin').open('xb')
        self.index = (Path(directory) / 'datagrams.jsonl').open('x', encoding='utf-8')
        self.count = 0

    def append(self, payload, peer, mono_ns, phase):
        offset = self.binary.tell()
        self.binary.write(struct.pack('!I', len(payload)) + payload)
        self.binary.flush()
        row = {'index': self.count, 'offset': offset, 'length': len(payload),
               'peer': list(peer), 'monotonic_ns': mono_ns, 'utc': utc_now(),
               'phase': phase, 'sha256': hashlib.sha256(payload).hexdigest()}
        line(self.index, row)
        self.count += 1
        return row

    def close(self):
        self.binary.close()
        self.index.close()


def read_archive(directory):
    root = Path(directory)
    with (root / 'datagrams.bin').open('rb') as binary, (root / 'datagrams.jsonl').open(encoding='utf-8') as index:
        for count, raw in enumerate(index):
            row = json.loads(raw)
            if row['index'] != count or binary.tell() != row['offset']:
                raise ValueError('datagram index/offset mismatch')
            length_data = binary.read(4)
            if len(length_data) != 4:
                raise ValueError('truncated datagram length')
            length = struct.unpack('!I', length_data)[0]
            payload = binary.read(length)
            if length != row['length'] or len(payload) != length or hashlib.sha256(payload).hexdigest() != row['sha256']:
                raise ValueError('datagram byte/hash mismatch')
            yield row, payload
        if binary.read(1):
            raise ValueError('unindexed datagram data')


class StrictWindow:
    """First N complete frames, without a warmup or a fastest-window search."""
    def __init__(self, limit, peer_ip):
        if limit < 100:
            raise ValueError('H3 requires at least 100 frames')
        self.limit = limit
        self.receiver = wire.Receiver(peer_ip=peer_ip)
        self.fragment_seen = set()
        self.current_id = None
        self.next_offset = 0
        self.last_complete_id = None
        self.first_ns = self.last_ns = None
        self.first_datagram_ns = None
        self.frame_ids = []
        self.errors = {'missing_frame_ids': 0, 'duplicate_frame_ids': 0,
                       'reordered_frames': 0, 'reordered_fragments': 0,
                       'decode_errors': 0, 'display_queue_overflows': 0}
        self.frozen = None
        self.last_seen_ns = None

    def _clock(self, mono_ns):
        if type(mono_ns) is not int or mono_ns < 0 or (self.last_seen_ns is not None and mono_ns < self.last_seen_ns):
            raise ValueError('nonnegative monotonic integer nanoseconds required')
        self.last_seen_ns = mono_ns

    def feed(self, payload, peer, mono_ns):
        if self.frozen is not None:
            raise ValueError('data window already closed')
        self._clock(mono_ns)
        if self.first_datagram_ns is None:
            self.first_datagram_ns = mono_ns
        try:
            fragment = wire.parse_datagram(payload)
        except ValueError:
            fragment = None
        if fragment is not None and peer[0] == self.receiver.peer_ip:
            ident, offset = fragment.info.frame_id, fragment.offset
            key = ident, offset
            if key not in self.fragment_seen:
                self.fragment_seen.add(key)
                if self.current_id is None:
                    self.current_id, self.next_offset = ident, 0
                if ident != self.current_id:
                    self.errors['reordered_frames'] += 1
                    self.current_id, self.next_offset = ident, 0
                if offset != self.next_offset:
                    self.errors['reordered_fragments'] += 1
                self.next_offset = offset + len(fragment.payload)
        frame = self.receiver.feed(payload, tuple(peer), mono_ns / 1e9)
        if frame is None:
            return None
        ident = frame.info.frame_id
        if ident in self.frame_ids:
            self.errors['duplicate_frame_ids'] += 1
        if self.last_complete_id is not None:
            distance = (ident - self.last_complete_id) & 0xffffffff
            if 1 < distance < 0x80000000:
                self.errors['missing_frame_ids'] += distance - 1
            elif distance != 1:
                self.errors['reordered_frames'] += 1
        self.last_complete_id = ident
        self.current_id, self.next_offset = None, 0
        self.frame_ids.append(ident)
        self.first_ns = mono_ns if self.first_ns is None else self.first_ns
        self.last_ns = mono_ns
        try:
            decoded = decode_jpeg(frame.jpeg)
        except (OSError, ValueError, Image.DecompressionBombError):
            decoded = None
            self.errors['decode_errors'] += 1
        return frame, decoded

    def expire(self, mono_ns):
        if self.frozen is None:
            self._clock(mono_ns)
            self.receiver.expire(mono_ns / 1e9)

    def finish(self):
        if self.frozen is not None:
            return self.frozen
        count = len(self.frame_ids)
        span = (self.last_ns - self.first_ns) / 1e9 if count > 1 else 0
        fps = (count - 1) / span if span > 0 else 0
        stats = asdict(self.receiver.stats)
        passed = (count == self.limit and fps >= 25 and self.receiver.pending_count == 0
                  and all(stats[name] == 0 for name in ZERO_STATS)
                  and not any(self.errors.values()))
        self.frozen = {'status': 'PASS' if passed else 'FAIL', 'frames_required': self.limit,
                       'frames': count, 'fps': fps, 'span_seconds': span,
                       'fps_rule': '(N-1)/(last_completion-first_completion), first N frames including all prior errors',
                       'window_first_datagram_ns': self.first_datagram_ns,
                       'first_completion_ns': self.first_ns, 'last_completion_ns': self.last_ns,
                       'frame_ids': self.frame_ids, 'pending_frames_at_boundary': self.receiver.pending_count,
                       'wire_stats': stats, 'strict_errors': dict(self.errors)}
        return self.frozen
