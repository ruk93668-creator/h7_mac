"""Offline reference for the U0 Type 0/1, Q=255 profile. No sockets."""
from dataclasses import dataclass
import struct

from jpeg_markers import REFERENCE, require

UDP_HEADER_BYTES = 8
UDP_DATAGRAM_LIMIT = 1400
UDP_PAYLOAD_LIMIT = UDP_DATAGRAM_LIMIT - UDP_HEADER_BYTES
RTP_HEADER_BYTES = 12
JPEG_HEADER_BYTES = 8
QUANT_HEADER_BYTES = 4
QUANT_BYTES = 128
CONTINUATION_SCAN_BYTES = UDP_PAYLOAD_LIMIT - RTP_HEADER_BYTES - JPEG_HEADER_BYTES
FIRST_SCAN_BYTES = CONTINUATION_SCAN_BYTES - QUANT_HEADER_BYTES - QUANT_BYTES
MAX_SCAN_BYTES = 61440
MAX_FRAGMENTS = 1 + (MAX_SCAN_BYTES - FIRST_SCAN_BYTES + CONTINUATION_SCAN_BYTES - 1) // CONTINUATION_SCAN_BYTES
JPEG_PT = 26


@dataclass(frozen=True)
class Packet:
    sequence: int
    timestamp: int
    ssrc: int
    marker: bool
    offset: int
    kind: int
    dimensions: tuple
    tables: bytes
    scan: bytes


def shape(kind, width, height):
    require(kind in (0, 1), "Unsupported RTP/JPEG Type")
    require(all(0 < n <= 2040 and n % 8 == 0 for n in (width, height)), "Bad dimensions")


def quant_valid(tables):
    return len(tables) == QUANT_BYTES and all(tables)


def timestamp_for_offer(previous_timestamp, previous_offer_ms, offer_ms):
    """Map a 32-bit millisecond snapshot to 90 kHz modulo 2^32."""
    return (previous_timestamp + 90*((offer_ms - previous_offer_ms) & 0xffffffff)) & 0xffffffff


def packetize(scan, tables, kind, width, height, sequence, timestamp, ssrc):
    shape(kind, width, height)
    require(0 < len(scan) <= MAX_SCAN_BYTES and quant_valid(tables), "Bad scan or quantizers")
    offset = 0
    packets = []
    while offset < len(scan):
        capacity = FIRST_SCAN_BYTES if offset == 0 else CONTINUATION_SCAN_BYTES
        end = min(offset + capacity, len(scan))
        rtp = struct.pack("!BBHII", 0x80, JPEG_PT | (0x80 if end == len(scan) else 0),
                          (sequence + len(packets)) & 0xffff, timestamp & 0xffffffff, ssrc)
        jpeg = b"\x00" + offset.to_bytes(3, "big") + bytes((kind, 255, width//8, height//8))
        quant = struct.pack("!BBH", 0, 0, QUANT_BYTES) + tables if offset == 0 else b""
        packets.append(rtp + jpeg + quant + scan[offset:end])
        offset = end
    return packets


def parse_packet(data):
    require(RTP_HEADER_BYTES + JPEG_HEADER_BYTES < len(data) <= UDP_PAYLOAD_LIMIT, "Bad UDP payload size")
    flags, payload, sequence, timestamp, ssrc = struct.unpack_from("!BBHII", data)
    require(flags == 0x80 and payload & 0x7f == JPEG_PT and data[12] == 0, "Bad RTP/JPEG header")
    offset = int.from_bytes(data[13:16], "big")
    kind, quality, width, height = data[16:20]
    width, height = width * 8, height * 8
    shape(kind, width, height)
    require(quality == 255, "Unexpected Q")
    cursor = RTP_HEADER_BYTES + JPEG_HEADER_BYTES
    tables = b""
    if offset == 0:
        require(len(data) > cursor + QUANT_HEADER_BYTES + QUANT_BYTES, "Truncated quantizer header")
        require(struct.unpack_from("!BBH", data, cursor) == (0, 0, QUANT_BYTES), "Unexpected quantizer header")
        cursor += QUANT_HEADER_BYTES
        tables = data[cursor:cursor+QUANT_BYTES]
        require(quant_valid(tables), "Bad quantizer coefficient")
        cursor += QUANT_BYTES
    scan = data[cursor:]
    require(0 < len(scan) and offset + len(scan) <= MAX_SCAN_BYTES, "Bad scan extent")
    return Packet(sequence, timestamp, ssrc, bool(payload & 0x80), offset, kind, (width,height), tables, scan)


def reassemble(datagrams):
    """Reassemble one frame from an offline batch, rejecting conflicts and holes."""
    fragments = {}
    identity = None
    for data in datagrams:
        packet = parse_packet(data)
        ident = (packet.ssrc, packet.timestamp, packet.kind, packet.dimensions)
        if identity is None:
            identity = ident
        require(ident == identity, "Mixed frames or source")
        previous = fragments.get(packet.offset)
        if previous is not None:
            require(previous == packet, "Conflicting duplicate")
            continue
        require(len(fragments) < MAX_FRAGMENTS, "Fragment count budget exceeded")
        fragments[packet.offset] = packet
    parts = sorted(fragments.values(), key=lambda p: p.offset)
    require(parts and parts[0].offset == 0 and parts[-1].marker, "Missing boundary fragments")
    offset = 0
    for i, packet in enumerate(parts):
        require(packet.offset == offset, "Overlapping fragments or hole")
        require(packet.sequence == (parts[0].sequence + i) & 0xffff, "Sequence gap")
        require(packet.marker == (i == len(parts)-1), "Marker before end of frame")
        offset += len(packet.scan)
    return parts[0], b"".join(packet.scan for packet in parts)


def jpeg_segment(code, payload):
    return b"\xff" + bytes((code,)) + struct.pack("!H", 2 + len(payload)) + payload


def rebuild_jpeg(first, scan):
    width, height = first.dimensions
    sof = struct.pack("!BHHB", 8, height, width, 3) + bytes(
        (1, 0x21 if first.kind == 0 else 0x22, 0, 2, 0x11, 1, 3, 0x11, 1))
    sos = bytes.fromhex("03010002110311003f00")
    tables = (jpeg_segment(0xDB, bytes((i,)) + first.tables[64*i:64*(i+1)]) for i in range(2))
    huffman = (jpeg_segment(0xC4, bytes.fromhex(item["complete_dht_table_hex"]))
               for item in REFERENCE["huffman"].values())
    return (b"\xff\xd8" + b"".join(tables) + jpeg_segment(0xC0, sof) +
            b"".join(huffman) + jpeg_segment(0xDA, sos) + scan + b"\xff\xd9")
