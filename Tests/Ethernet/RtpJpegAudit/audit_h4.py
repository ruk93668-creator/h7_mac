"""Read-only audit of the archived H4 TCP stream and all 100 JPEG frames."""
import argparse
from collections import Counter
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import subprocess
import zlib

from jpeg_markers import REFERENCE, huffman_comparison, parse, require, type_without_restart
from rtp_model import packetize, reassemble, rebuild_jpeg

CAPTURE_SHA256 = "cedb850db5d17e737db6b43b0b5908a26ff87448cd1adbc44282b4057dbdc05b"
H4 = ("Docs/Ethernet/Integration/Evidence/N5R2R3/Hardware/H4_20261129/"
      "H4_2_JPEG100_20261129_163644_350288")
PCAP = H4 + "/H4_JPEG100_original.pcapng"
ZIGZAG = tuple(row*8+col for diagonal in range(15)
               for row, col in sorted(((row, diagonal-row) for row in range(8)
                                       if 0 <= diagonal-row < 8),
                                      reverse=diagonal % 2 == 0))


def tshark_read(tshark, path, *args):
    process = subprocess.run([str(tshark), "-n", "-r", str(path), *args], check=True, capture_output=True)
    return process.stdout.decode("ascii")


def tcp_body(tshark, path):
    streams = tshark_read(tshark, path, "-Y", "tcp", "-T", "fields", "-e", "tcp.stream").splitlines()
    require(set(streams) == {"0"}, "Expected one TCP stream")
    text = tshark_read(tshark, path, "-q", "-z", "follow,tcp,raw,0")
    require("Node 0: 192.168.137.1:" in text and "Node 1: 192.168.137.163:80" in text, "Unexpected H4 peers")
    client, board = bytearray(), bytearray()
    for line in text.splitlines():
        if re.fullmatch(r"\t?[0-9a-fA-F]+", line):
            (board if line.startswith("\t") else client).extend(bytes.fromhex(line.strip()))
    require(client.startswith(b"GET /stream.mjpg HTTP/1.1\r\n") and client.count(b"\r\n\r\n") == 1,
            "Unexpected H4 HTTP request")
    header, separator, body = bytes(board).partition(b"\r\n\r\n")
    require(separator and header.startswith(b"HTTP/1.1 200 ") and
            b"\r\nContent-Type: multipart/x-mixed-replace; boundary=h7frame" in header, "Unexpected H4 HTTP reply")
    return body


def parts(body):
    cursor = 0
    for sequence in range(1, 101):
        header_end = body.find(b"\r\n\r\n", cursor)
        require(header_end >= cursor, "Incomplete multipart header")
        header = body[cursor:header_end]
        boundary, *lines = header.split(b"\r\n")
        require(boundary == b"--h7frame", f"Invalid multipart boundary at frame {sequence}")
        fields = {key.lower(): value.strip() for key, value in (line.split(b":", 1) for line in lines)}
        require(len(fields) == len(lines) and fields[b"content-type"] == b"image/jpeg", "Invalid part headers")
        require(fields[b"x-frame-sequence"] == str(sequence).encode("ascii"), "Sequence gap")
        length = int(fields[b"content-length"])
        wire_crc = fields[b"x-frame-crc32"].decode("ascii").upper()
        begin = header_end + 4
        end = begin + length
        jpeg = body[begin:end]
        require(4 <= length <= 61440 and len(jpeg) == length and body[end:end+2] == b"\r\n", "Bad part extent")
        require(re.fullmatch(r"[0-9A-F]{8}", wire_crc) and f"{zlib.crc32(jpeg):08X}" == wire_crc, "JPEG CRC differs")
        yield sequence, jpeg, wire_crc
        cursor = end + 2
    require(cursor == len(body), "Trailing data after the first 100 complete frames")


def quant_q_matches(quant):
    expected = list(quant.values())
    if set(quant) != {0,1} or any(prec != 0 for prec, _ in expected):
        return []
    natural = [bytes.fromhex(table) for table in REFERENCE["appendix_a_quantizers_row_major_hex"]]
    matches = []
    for q in range(1,100):
        scale = 5000//q if q < 50 else 200 - 2*q
        scaled = [bytes(max(1, min(255, (value * scale + 50)//100)) for value in table)
                  for table in natural]
        for layout, candidate in (("appendix_a_array_order", scaled),
                                  ("jpeg_zigzag", [bytes(t[i] for i in ZIGZAG) for t in scaled])):
            if candidate == [quant[0][1], quant[1][1]]:
                matches.append({"q":q, "layout":layout})
    return matches


def compare_pixels(original, rebuilt):
    from PIL import Image
    with Image.open(BytesIO(original)) as a, Image.open(BytesIO(rebuilt)) as b:
        return a.size == b.size and a.convert("RGB").tobytes() == b.convert("RGB").tobytes()


def audit(tshark, pcap, h4_review, check_pixels):
    require(sha256(pcap.read_bytes()).hexdigest() == CAPTURE_SHA256, "H4 PCAP SHA-256 mismatch")
    h4 = json.loads(h4_review.read_bytes())
    old = {item["sequence"]: item["sha256"] for item in h4["frames"]}
    require(len(old) == 100, "H4 original reference frame count differs")
    records, unique_dqt, unique_dht = [], {}, {}
    for seq, raw, wire in parts(tcp_body(tshark, pcap)):
        sha = sha256(raw).hexdigest()
        require(old[seq] == sha, f"H4 frame {seq} SHA-256 differs")
        frame = parse(raw)
        kind, problems = type_without_restart(frame)
        dqt = {str(table): {"precision_bits": 8*(1+p), "hex": v.hex()}
               for table, (p,v) in sorted(frame.quantizers.items())}
        dht = {f"{table:02x}": value.hex() for table, value in sorted(frame.huffman.items())}
        key_dqt = sha256(b"".join(m.payload for m in frame.markers if m.code == 0xDB)).hexdigest()
        key_dht = sha256(b"".join(m.payload for m in frame.markers if m.code == 0xC4)).hexdigest()
        unique_dqt[key_dqt] = {"tables":dqt, "rfc_algorithm_matches":quant_q_matches(frame.quantizers)}
        unique_dht[key_dht] = {"tables":dht, "comparison":huffman_comparison(frame)}
        scans = [{"selectors":s.components, "spectral":s.spectral, "start":s.start, "end":s.end,
                  "bytes":s.end-s.start, "stuffed_ff00":s.stuffed_bytes, "restarts":[m.record() for m in s.restarts]}
                 for s in frame.scans]
        record = {"sequence":seq, "jpeg_bytes":len(raw), "crc32":wire, "sha256":sha,
                  "sof":f"FF{frame.sof:02X}", "precision":frame.precision,
                  "size":[frame.width,frame.height],"components":frame.components,
                  "dqt_sha256":key_dqt, "dht_sha256":key_dht, "dri":frame.intervals, "scans":scans,
                  "markers":[m.record() for m in frame.markers], "type":kind, "failed_checks":problems}
        if kind is not None:
            scan = raw[frame.scans[0].start:frame.scans[0].end]
            quant = frame.quantizers[0][1] + frame.quantizers[1][1]
            packets = packetize(scan, quant, kind, frame.width, frame.height, 65532, seq*4500, 0x13579BDF)
            first, joined = reassemble(reversed(packets))
            require(joined == scan and first.tables == quant, "RTP/JPEG model did not preserve source bytes")
            rebuilt = rebuild_jpeg(first, joined)
            record["reference_packet_count"] = len(packets)
            record["scan_sha256"] = sha256(scan).hexdigest()
            if check_pixels:
                record["pixel_roundtrip_match"] = compare_pixels(raw, rebuilt)
                require(record["pixel_roundtrip_match"], f"Frame {seq} decoded pixels differ")
        records.append(record)
    require(len(records) == 100 and sha256(pcap.read_bytes()).hexdigest() == CAPTURE_SHA256,
            "Capture integrity or count failed")
    return {
        "pcap":PCAP,"pcap_sha256":CAPTURE_SHA256,"source_commit":"4cb476eef970f0b5a04eefd722adcf72255a94cc",
        "frames":len(records), "type_counts":dict(Counter(str(r["type"]) for r in records)),
        "sof_counts":dict(Counter(r["sof"] for r in records)), "dri_frames":sum(bool(r["dri"]) for r in records),
        "rst_frames":sum(any(s["restarts"] for s in r["scans"]) for r in records),
        "all_dqt_identical":len(unique_dqt)==1,"all_dht_identical":len(unique_dht)==1,
        "dqt_sets":unique_dqt, "dht_sets":unique_dht,
        "rfc_table_source":REFERENCE["source"], "rfc_text_sha256":REFERENCE["source_sha256"],
        "pixel_roundtrip_matches":sum(bool(r.get("pixel_roundtrip_match")) for r in records) if check_pixels else None,
        "frame_records":records,
    }


def main():
    root = Path(__file__).resolve().parents[3]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pcap", type=Path, default=root/PCAP)
    parser.add_argument("--h4-review", type=Path, default=root/H4/"H4_PCAP_Reassembly.json")
    parser.add_argument("--tshark", default="tshark")
    parser.add_argument("--check-pixels", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = audit(args.tshark, args.pcap, args.h4_review, args.check_pixels)
    with args.output.open("x", encoding="utf-8", newline="\n") as output:
        json.dump(result, output, indent=2)
        output.write("\n")
    print(json.dumps({k:result[k] for k in ("frames","type_counts","dri_frames","rst_frames",
                                           "all_dqt_identical","all_dht_identical","pixel_roundtrip_matches")}))


if __name__ == "__main__":
    main()
