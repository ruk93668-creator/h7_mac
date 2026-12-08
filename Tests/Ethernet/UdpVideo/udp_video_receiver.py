"""Receive the project's H7 UDP Video V1 fragments and reassemble JPEGs."""

import argparse
from dataclasses import asdict, dataclass, field
from io import BytesIO
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import IPv4Address
import json
from pathlib import Path
import socket
import struct
from threading import Condition, Thread
import time
import zlib


HEADER = struct.Struct("!HBBIIIHHII")
MAGIC = 0x4837
VERSION = 1
FIRST = 1
LAST = 2
MAX_DATAGRAM = 1392
MAX_FRAGMENT = 1364
MAX_JPEG = 61440
MAX_PENDING = 2
FRAME_ID_MASK = 0xFFFFFFFF
FRAME_ID_HALF_RANGE = 1 << 31
RECENT_FRAME_IDS = 64
RECENT_FRAME_MASK = (1 << RECENT_FRAME_IDS) - 1
FRAME_TIMEOUT_MS = 500
DISPLAY_MAX_PIXELS = 1920 * 1080


@dataclass(frozen=True)
class FrameInfo:
    frame_id: int
    length: int
    timestamp_ms: int
    crc32: int


@dataclass(frozen=True)
class Fragment:
    info: FrameInfo
    offset: int
    payload: bytes


def parse_datagram(datagram: bytes) -> Fragment:
    """Validate the wire envelope and exact fragment bounds before allocation."""
    if not HEADER.size < len(datagram) <= MAX_DATAGRAM:
        raise ValueError("invalid UDP payload size")

    magic, version, flags, frame_id, offset, size, length, reserved, timestamp, crc = (
        HEADER.unpack_from(datagram)
    )
    if magic != MAGIC or version != VERSION or reserved != 0:
        raise ValueError("invalid H7 header")
    if not 1 <= size <= MAX_JPEG or offset >= size or offset % MAX_FRAGMENT:
        raise ValueError("invalid JPEG range")
    if length != min(MAX_FRAGMENT, size - offset) or len(datagram) != HEADER.size + length:
        raise ValueError("invalid fragment size")

    expected_flags = (FIRST if offset == 0 else 0) | (LAST if offset + length == size else 0)
    if flags != expected_flags:
        raise ValueError("invalid fragment flags")

    return Fragment(FrameInfo(frame_id, size, timestamp, crc), offset, datagram[HEADER.size:])


@dataclass(frozen=True)
class CompletedFrame:
    info: FrameInfo
    jpeg: bytes


@dataclass
class ReceiverStats:
    datagrams_received: int = 0
    invalid_datagrams: int = 0
    foreign_datagrams: int = 0
    duplicate_fragments: int = 0
    retired_fragments: int = 0
    conflicting_frames: int = 0
    crc_errors: int = 0
    timed_out_frames: int = 0
    evicted_frames: int = 0
    completed_frames: int = 0
    completed_bytes: int = 0


@dataclass
class _PendingFrame:
    info: FrameInfo
    deadline: float
    data: bytearray = field(init=False)
    mask: int = 0

    def __post_init__(self):
        self.data = bytearray(self.info.length)


class Receiver:
    """Reassemble up to two frames from one IPv4/UDP source at a time."""

    def __init__(self, timeout_ms: int = FRAME_TIMEOUT_MS, peer_ip: str | None = None):
        if timeout_ms <= 0:
            raise ValueError("frame timeout must be positive")
        self.timeout = timeout_ms / 1000
        self.source_idle = max(1.0, self.timeout)
        self.peer_ip = str(IPv4Address(peer_ip)) if peer_ip is not None else None
        self.active_peer: tuple[str, int] | None = None
        self._peer_deadline = 0.0
        self._pending: dict[int, _PendingFrame] = {}
        self._newest_frame_id: int | None = None
        self._retired = 0
        self.stats = ReceiverStats()

    @property
    def pending_count(self) -> int:
        return len(self._pending)

    def _distance(self, frame_id: int) -> int:
        # Modular distance allows interleaved fragments across uint32 wrap.
        if self._newest_frame_id is None:
            self._newest_frame_id = frame_id
        forward = (frame_id - self._newest_frame_id) & FRAME_ID_MASK
        if 0 < forward < FRAME_ID_HALF_RANGE:
            self._newest_frame_id = frame_id
            self._retired = (
                (self._retired << forward) & RECENT_FRAME_MASK if forward < RECENT_FRAME_IDS else 0
            )
        return (self._newest_frame_id - frame_id) & FRAME_ID_MASK

    def _retire(self, frame_id: int) -> None:
        self._pending.pop(frame_id)
        distance = self._distance(frame_id)
        if distance < RECENT_FRAME_IDS:
            self._retired |= 1 << distance

    def expire(self, now: float) -> None:
        """Run on socket timeouts as well as on input; duplicates never renew a frame."""
        for frame_id, pending in tuple(self._pending.items()):
            if now >= pending.deadline:
                self._retire(frame_id)
                self.stats.timed_out_frames += 1

        if self.active_peer is not None and now >= self._peer_deadline:
            self.active_peer = None
            self._newest_frame_id = None
            self._retired = 0

    def feed(self, datagram: bytes, peer: tuple[str, int], now: float) -> CompletedFrame | None:
        self.expire(now)
        self.stats.datagrams_received += 1
        if (self.peer_ip is not None and peer[0] != self.peer_ip) or (
            self.active_peer is not None and peer != self.active_peer
        ):
            self.stats.foreign_datagrams += 1
            return None

        try:
            fragment = parse_datagram(datagram)
        except ValueError:
            self.stats.invalid_datagrams += 1
            return None

        info = fragment.info
        distance = self._distance(info.frame_id)
        if distance >= RECENT_FRAME_IDS or self._retired & (1 << distance):
            self.stats.retired_fragments += 1
            return None
        self.active_peer = peer
        self._peer_deadline = now + self.source_idle

        pending = self._pending.get(info.frame_id)
        if pending is None:
            if len(self._pending) == MAX_PENDING:
                self._retire(next(iter(self._pending)))
                self.stats.evicted_frames += 1
            pending = _PendingFrame(info, now + self.timeout)
            self._pending[info.frame_id] = pending
        elif pending.info != info:
            self._retire(info.frame_id)
            self.stats.conflicting_frames += 1
            return None

        offset = fragment.offset
        end = offset + len(fragment.payload)
        bit = 1 << (offset // MAX_FRAGMENT)
        if pending.mask & bit:
            if pending.data[offset:end] == fragment.payload:
                self.stats.duplicate_fragments += 1
            else:
                self._retire(info.frame_id)
                self.stats.conflicting_frames += 1
            return None

        pending.data[offset:end] = fragment.payload
        pending.mask |= bit
        fragment_count = (info.length + MAX_FRAGMENT - 1) // MAX_FRAGMENT
        if pending.mask != (1 << fragment_count) - 1:
            return None

        self._retire(info.frame_id)
        if zlib.crc32(pending.data) != info.crc32:
            self.stats.crc_errors += 1
            return None

        self.stats.completed_frames += 1
        self.stats.completed_bytes += info.length
        return CompletedFrame(info, bytes(pending.data))


class _WebPreview(ThreadingHTTPServer):
    """Serve the latest complete frame without blocking the UDP receive loop."""

    def __init__(self, port):
        self.changed = Condition()
        self.sequence = 0
        self.jpeg = None
        self.closed = False
        super().__init__(("127.0.0.1", port), _PreviewRequest)
        self.worker = Thread(target=self.serve_forever, daemon=True)
        self.worker.start()

    def publish(self, jpeg):
        with self.changed:
            self.jpeg = jpeg
            self.sequence += 1
            self.changed.notify_all()

    def close(self):
        with self.changed:
            self.closed = True
            self.changed.notify_all()
        self.shutdown()
        self.worker.join()
        self.server_close()


class _PreviewRequest(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/":
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(b'<!doctype html><title>H7 UDP Video</title>'
                             b'<img src="/stream.mjpg" alt="Waiting for UDP video">')
            return
        if self.path != "/stream.mjpg":
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=h7frame")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        preview = self.server
        sequence = 0
        self.connection.settimeout(5)
        try:
            while True:
                with preview.changed:
                    preview.changed.wait_for(lambda: preview.closed or sequence != preview.sequence)
                    if preview.closed:
                        return
                    jpeg, sequence = preview.jpeg, preview.sequence
                header = f"--h7frame\r\nContent-Type: image/jpeg\r\nContent-Length: {len(jpeg)}\r\n\r\n"
                self.wfile.write(header.encode("ascii") + jpeg + b"\r\n")
        except OSError:
            return


class _Display:
    """Optional desktop view. Keep only the most recently displayed image."""

    def __init__(self):
        import tkinter
        from PIL import Image, ImageTk

        self._image = Image
        self._image_tk = ImageTk
        try:
            self._window = tkinter.Tk()
        except tkinter.TclError as error:
            raise OSError(f"cannot open display: {error}") from error
        self._window.title("H7 UDP Video")
        self._label = tkinter.Label(self._window)
        self._label.pack()
        self._photo = None
        self.closed = False
        self._window.protocol("WM_DELETE_WINDOW", self.close)

    def close(self) -> None:
        if not self.closed:
            self.closed = True
            self._window.destroy()

    def poll(self) -> None:
        if not self.closed:
            self._window.update()

    def show(self, frame: CompletedFrame) -> bool:
        try:
            with self._image.open(BytesIO(frame.jpeg), formats=["JPEG"]) as image:
                if image.width * image.height > DISPLAY_MAX_PIXELS:
                    return False
                self._photo = self._image_tk.PhotoImage(image.convert("RGB"))
        except (OSError, ValueError, self._image.DecompressionBombError):
            return False
        self._label.configure(image=self._photo)
        return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bind", default="0.0.0.0", type=IPv4Address, help="local IPv4")
    parser.add_argument("--port", required=True, type=int, help="UDP Video destination port")
    parser.add_argument("--peer-ip", type=IPv4Address, help="optional board IPv4 filter")
    parser.add_argument("--output-dir", type=Path, help="save validated JPEGs without overwriting")
    parser.add_argument("--frame-timeout-ms", type=int, default=FRAME_TIMEOUT_MS)
    parser.add_argument("--limit", type=int, default=0, help="stop after this many complete frames")
    parser.add_argument("--display", action="store_true", help="show video using Tk and Pillow")
    parser.add_argument("--web-port", type=int, help="serve browser preview on localhost at this port")
    args = parser.parse_args()
    if args.web_port is not None and not 1 <= args.web_port <= 65535:
        parser.error("web port must be 1–65535")
    if not 1 <= args.port <= 65535 or args.limit < 0 or args.frame_timeout_ms <= 0:
        parser.error("port must be 1–65535, timeout positive, and limit nonnegative")

    receiver = Receiver(args.frame_timeout_ms, args.peer_ip)
    display = None
    preview = None
    display_rejected = 0
    try:
        if args.output_dir is not None:
            args.output_dir.mkdir(parents=True, exist_ok=True)
        if args.display:
            display = _Display()

        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.bind((str(args.bind), args.port))
            if args.web_port is not None:
                preview = _WebPreview(args.web_port)
                print(f"Browser preview: http://127.0.0.1:{args.web_port}/", flush=True)
            sock.settimeout(0.05)
            while not args.limit or receiver.stats.completed_frames < args.limit:
                if display is not None:
                    display.poll()
                    if display.closed:
                        break
                try:
                    datagram, peer = sock.recvfrom(65535)
                except socket.timeout:
                    receiver.expire(time.monotonic())
                    continue
                frame = receiver.feed(datagram, peer, time.monotonic())
                if frame is None:
                    continue
                if preview is not None:
                    preview.publish(frame.jpeg)
                if args.output_dir is not None:
                    filename = f"frame_{receiver.stats.completed_frames:08d}_{frame.info.frame_id:08x}.jpg"
                    with (args.output_dir / filename).open("xb") as output:
                        output.write(frame.jpeg)
                if display is not None and not display.show(frame):
                    display_rejected += 1
    except KeyboardInterrupt:
        pass
    except (ImportError, OSError) as error:
        parser.exit(1, f"udp video receiver: {error}\n")
    finally:
        if preview is not None:
            preview.close()
        if display is not None:
            display.close()
        print(json.dumps({**asdict(receiver.stats), "display_rejected": display_rejected}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
