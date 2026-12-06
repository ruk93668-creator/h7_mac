"""Check the first complete U1-C JPEG frame with CRC32 and Pillow decoding."""

import argparse
from dataclasses import asdict
import hashlib
from io import BytesIO
import json
from pathlib import Path
import socket
import sys
import time
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from udp_video_receiver import CompletedFrame, Receiver

LOCAL_IP = "192.168.50.10"
BOARD_IP = "192.168.50.2"
PORT = 5600


def validate_first_frame(frame: CompletedFrame, width=320, height=240) -> dict:
    """Decode one bounded frame and preserve its original byte identity."""
    from PIL import Image

    if len(frame.jpeg) != frame.info.length or not 1 <= len(frame.jpeg) <= 61440:
        raise ValueError("JPEG length mismatch")
    actual_crc = zlib.crc32(frame.jpeg) & 0xFFFFFFFF
    if actual_crc != frame.info.crc32:
        raise ValueError("JPEG CRC32 mismatch")
    with Image.open(BytesIO(frame.jpeg)) as image:
        if image.format != "JPEG" or image.size != (width, height):
            raise ValueError("JPEG format or resolution mismatch")
        image.verify()
    with Image.open(BytesIO(frame.jpeg)) as image:
        image.load()
        decoded_size = image.size
    return {
        "status": "PASS",
        "frame_id": frame.info.frame_id,
        "timestamp_ms": frame.info.timestamp_ms,
        "length": len(frame.jpeg),
        "crc32": f"{actual_crc:08x}",
        "sha256": hashlib.sha256(frame.jpeg).hexdigest(),
        "decoded_width": decoded_size[0],
        "decoded_height": decoded_size[1],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--jpeg", type=Path, required=True)
    parser.add_argument("--timeout", type=float, default=30.0)
    args = parser.parse_args()
    if args.timeout <= 0:
        parser.error("timeout must be positive")
    if args.output.exists() or args.jpeg.exists():
        parser.error("output paths must be new")

    receiver = Receiver(peer_ip=BOARD_IP)
    report = {
        "status": "FAIL", "scope": "first_complete_received_jpeg",
        "local_ip": LOCAL_IP, "board_ip": BOARD_IP, "port": PORT,
        "strict_single_wire_frame": False,
    }
    started = time.monotonic()
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.bind((LOCAL_IP, PORT))
            sock.settimeout(0.05)
            while time.monotonic() - started < args.timeout:
                try:
                    datagram, peer = sock.recvfrom(65535)
                except socket.timeout:
                    receiver.expire(time.monotonic())
                    continue
                frame = receiver.feed(datagram, peer, time.monotonic())
                if frame is None:
                    continue
                report.update(validate_first_frame(frame))
                args.jpeg.parent.mkdir(parents=True, exist_ok=True)
                with args.jpeg.open("xb") as output:
                    output.write(frame.jpeg)
                break
            else:
                raise TimeoutError("no complete valid JPEG within acceptance timeout")
    except (OSError, ValueError, TimeoutError, ImportError) as error:
        report["status"] = "FAIL"
        report["error"] = str(error)
    report["elapsed_seconds"] = time.monotonic() - started
    report["receiver"] = asdict(receiver.stats)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as output:
        json.dump(report, output, ensure_ascii=False, indent=2)
        output.write("\n")
    print(json.dumps(report, ensure_ascii=False))
    return report["status"] != "PASS"


if __name__ == "__main__":
    raise SystemExit(main())
