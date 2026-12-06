"""Read the JPEG marker stream; deliberately do not Huffman-decode the scan."""
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import struct

SOF = {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}
NAMES = {**{k: f"SOF{k-0xC0}" for k in SOF}, **{0xE0+k: f"APP{k}" for k in range(16)},
         **{0xD0+k: f"RST{k}" for k in range(8)},
         0xD8: "SOI", 0xD9: "EOI", 0xDA: "SOS", 0xDB: "DQT", 0xDD: "DRI",
         0xC4: "DHT", 0xFE: "COM", 0x01: "TEM"}
REFERENCE = json.loads(Path(__file__).with_name("rfc2435_tables.json").read_bytes())


def require(condition, message):
    if not condition:
        raise ValueError(message)


@dataclass(frozen=True)
class Marker:
    code: int
    offset: int
    end: int
    payload: bytes

    def record(self):
        return {"marker": NAMES.get(self.code, f"FF{self.code:02X}"), "offset": self.offset,
                "end": self.end, "payload_bytes": len(self.payload)}


@dataclass(frozen=True)
class Scan:
    components: tuple  # (component ID, DC table, AC table), in scan order
    spectral: tuple    # Ss, Se, Ah/Al byte
    start: int
    end: int
    stuffed_bytes: int
    restarts: tuple


@dataclass
class Jpeg:
    markers: list
    sof: int
    precision: int
    width: int
    height: int
    components: tuple  # (component ID, H sampling, V sampling, quantizer ID)
    quantizers: dict   # ID -> (precision flag, coefficients in wire order)
    huffman: dict      # complete DHT table bytes, keyed by Tc/Th selector
    intervals: list
    scans: list


def markers(data):
    """Yield (marker, optional scan extent) including RST markers within each scan."""
    require(data[:2] == b"\xff\xd8", "Missing JPEG SOI")
    yield Marker(0xD8, 0, 2, b""), None
    cursor = 2
    while cursor < len(data):
        require(data[cursor] == 0xFF, f"Expected JPEG marker at {cursor}")
        offset = cursor
        while cursor < len(data) and data[cursor] == 0xFF:
            cursor += 1
        require(cursor < len(data), "Truncated marker")
        code = data[cursor]
        cursor += 1
        require(code not in (0, 0xD8) and not 0xD0 <= code <= 0xD7, "Misplaced marker")
        if code == 0xD9:
            require(cursor == len(data), "Bytes after JPEG EOI")
            yield Marker(code, offset, cursor, b""), None
            return
        if code == 1:
            yield Marker(code, offset, cursor, b""), None
            continue
        require(cursor + 2 <= len(data), "Truncated marker length")
        size = int.from_bytes(data[cursor:cursor+2], "big")
        end = cursor + size
        require(size >= 2 and end <= len(data), "Invalid marker size")
        marker = Marker(code, offset, end, data[cursor+2:end])
        cursor = end
        if code != 0xDA:
            yield marker, None
            continue
        start = cursor
        restarts = []
        stuffed = 0
        while True:
            prefix = data.find(b"\xff", cursor)
            require(prefix >= 0, "Unterminated JPEG scan")
            cursor = prefix + 1
            while cursor < len(data) and data[cursor] == 0xFF:
                cursor += 1
            require(cursor < len(data), "Truncated scan marker")
            if data[cursor] == 0:
                require(cursor == prefix + 1, "Invalid entropy byte stuffing")
                stuffed += 1
                cursor += 1
            elif 0xD0 <= data[cursor] <= 0xD7:
                restarts.append(Marker(data[cursor], prefix, cursor+1, b""))
                cursor += 1
            else:
                yield marker, (start, prefix, stuffed, tuple(restarts))
                for restart in restarts:
                    yield restart, None
                cursor = prefix
                break
    raise ValueError("Missing JPEG EOI")


def read_dqt(payload, tables):
    require(bool(payload), "Empty DQT")
    cursor = 0
    while cursor < len(payload):
        precision, ident = payload[cursor] >> 4, payload[cursor] & 15
        require(precision in (0, 1) and ident <= 3, "Invalid DQT selector")
        step = 1 + precision
        end = cursor + 1 + 64 * step
        require(end <= len(payload) and ident not in tables, "Short or repeated DQT table")
        tables[ident] = (precision, payload[cursor+1:end])
        cursor = end


def read_dht(payload, tables):
    require(bool(payload), "Empty DHT")
    cursor = 0
    while cursor < len(payload):
        selector = payload[cursor]
        require(selector >> 4 <= 1 and selector & 15 <= 3, "Invalid DHT selector")
        require(cursor + 17 <= len(payload), "Truncated DHT counts")
        size = sum(payload[cursor+1:cursor+17])
        end = cursor + 17 + size
        require(0 < size <= 256 and end <= len(payload) and selector not in tables,
                "Short or repeated DHT table")
        tables[selector] = payload[cursor:end]
        cursor = end


def parse(data):
    frame = Jpeg([], 0, 0, 0, 0, (), {}, {}, [], [])
    for marker, scan in markers(data):
        frame.markers.append(marker)
        code, payload = marker.code, marker.payload
        if code == 0xDB:
            read_dqt(payload, frame.quantizers)
        elif code == 0xC4:
            read_dht(payload, frame.huffman)
        elif code in SOF:
            require(not frame.sof and len(payload) >= 6, "Invalid SOF")
            frame.sof = code
            frame.precision, frame.height, frame.width, count = struct.unpack_from("!BHHB", payload)
            require(count > 0 and len(payload) == 6 + 3*count, "Invalid SOF components")
            frame.components = tuple((payload[i], payload[i+1] >> 4, payload[i+1] & 15, payload[i+2])
                                     for i in range(6, len(payload), 3))
        elif code == 0xDD:
            require(len(payload) == 2, "Invalid DRI size")
            frame.intervals.append(int.from_bytes(payload, "big"))
        elif code == 0xDA:
            require(frame.sof and payload and 0 < payload[0] <= 4 and len(payload) == 4 + 2*payload[0],
                    "Invalid SOS components")
            selectors = tuple((payload[i], payload[i+1] >> 4, payload[i+1] & 15)
                              for i in range(1, len(payload)-3, 2))
            frame.scans.append(Scan(selectors, tuple(payload[-3:]), *scan))
    require(frame.sof and frame.scans, "JPEG must have SOF and SOS")
    return frame


def huffman_comparison(frame):
    standard = {int(k, 16): bytes.fromhex(val["complete_dht_table_hex"])
                for k, val in REFERENCE["huffman"].items()}
    results = {}
    for selector in sorted(standard.keys() | frame.huffman.keys()):
        expected, actual = standard.get(selector), frame.huffman.get(selector)
        differences = [] if expected is None or actual is None else [
            {"offset": i, "expected": e, "actual": a}
            for i, (e, a) in enumerate(zip(expected, actual)) if e != a
        ]
        results[f"{selector:02x}"] = {
            "matches": actual is not None and expected is not None and actual == expected,
            "expected_bytes": len(expected) if expected is not None else None,
            "actual_bytes": len(actual) if actual is not None else None,
            "mismatching_offsets": differences,
            "actual_sha256": sha256(actual).hexdigest() if actual is not None else None,
        }
    return results


def type_without_restart(frame):
    """Return RFC 2435 Type 0/1, or None with failed contract checks."""
    shapes = {((1,2,1,0),(2,1,1,1),(3,1,1,1)): 0,
              ((1,2,2,0),(2,1,1,1),(3,1,1,1)): 1}
    kind = shapes.get(frame.components)
    scans = frame.scans
    allowed = {0xD8, 0xD9, 0xDA, 0xDB, 0xC0, 0xC4, 0xFE} | set(range(0xE0,0xF0))
    conditions = {
        "baseline_8_bit": frame.sof == 0xC0 and frame.precision == 8,
        "component_layout": kind is not None,
        "size_units": all(0 < n <= 2040 and n % 8 == 0 for n in (frame.width, frame.height)),
        "quantizers": set(frame.quantizers) == {0, 1} and
            all(p == 0 and len(v) == 64 and all(v) for p, v in frame.quantizers.values()),
        "standard_huffman": all(v["matches"] for v in huffman_comparison(frame).values()),
        "single_scan": len(scans) == 1 and scans[0].start < scans[0].end and
            scans[0].components == ((1,0,0),(2,1,1),(3,1,1)) and scans[0].spectral == (0,63,0),
        "no_restart": not frame.intervals and not any(s.restarts for s in scans),
        "supported_markers": all(marker.code in allowed for marker in frame.markers) and
            all(marker.code not in (0xC4, 0xDB) or marker.end < scans[0].start for marker in frame.markers),
    }
    errors = [name for name, passed in conditions.items() if not passed]
    return (kind if not errors else None), errors
