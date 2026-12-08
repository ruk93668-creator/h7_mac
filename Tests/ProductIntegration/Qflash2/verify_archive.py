"""Compare two independent read-only captures on the PC. No device access."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import zlib


SECTOR = 4096
RECORD = 2 * SECTOR
POOL = 0x200000
AREAS = (("pool", POOL, 128 * RECORD), ("config_a", 0xFFC000, SECTOR),
         ("config_b", 0xFFD000, SECTOR))
MAGICS = (b"QFBH0001", b"QFBC0001", b"QFBI0001", b"QFBJ0001", b"QFBD0001", b"QFBE0001")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def record_state(record, number, volume):
    if record == b"\xff" * RECORD:
        return "EMPTY"
    if volume is None:
        return "UNBOUND"
    target = struct.unpack_from("<I", record, 24)[0]
    if target not in (0xFFC000, 0xFFD000):
        return "INVALID_TARGET"
    data_crc = zlib.crc32(record[SECTOR:])
    header = intent = done = 0
    for kind, magic in enumerate(MAGICS):
        ref = (0, header, header, intent, intent, done)[kind]
        page = bytearray(b"\xff" * 256)
        struct.pack_into("<8s11I", page, 0, magic, 1, kind, volume, number, target,
                         SECTOR, data_crc, header, ref, RECORD, 0)
        crc = zlib.crc32(page)
        struct.pack_into("<I", page, 48, crc)
        if page != record[kind * 256:(kind + 1) * 256]:
            return "UNRESOLVED_PAGE_" + str(kind)
        if kind == 0:
            header = crc
        elif kind == 2:
            intent = crc
        elif kind == 4:
            done = crc
    return "DONE" if record[1536:SECTOR] == b"\xff" * 2560 else "INVALID_RESERVED"


def inspect(first, second, volume):
    areas = []
    records = []
    for name, base, size in AREAS:
        paths = [folder / (name + ".bin") for folder in (first, second)]
        if paths[0].samefile(paths[1]):
            raise ValueError(f"{name}: same input file")
        a, b = (path.read_bytes() for path in paths)
        if len(a) != size or len(b) != size:
            raise ValueError(f"{name}: expected {size} bytes, got {len(a)}, {len(b)}")
        if a != b:
            offset = next(i for i in range(size) if a[i] != b[i])
            raise ValueError(f"{name}: mismatch at flash offset {base + offset:#010x}")
        areas.append(dict(name=name, base=base, bytes=size, pass1_sha256=digest(a),
                          pass2_sha256=digest(b), sectors=[
                              digest(a[i:i + SECTOR]) for i in range(0, size, SECTOR)]))
        if name == "pool":
            records = [record_state(a[i:i + RECORD], i // RECORD + 1, volume)
                       for i in range(0, size, RECORD)]
    used = records.count("DONE")
    blank = records.count("EMPTY")
    valid = records == ["DONE"] * used + ["EMPTY"] * blank
    return dict(areas=areas, records=records, sequence_valid=valid, empty_pairs=blank,
                format_append_capacity=blank if valid else 0, write_authorized=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pass1", type=Path)
    parser.add_argument("pass2", type=Path)
    parser.add_argument("--volume-id", type=lambda value: int(value, 0))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.volume_id is not None and not 1 <= args.volume_id <= 0xffffffff:
        parser.error("volume ID must be a registered nonzero u32")
    report = inspect(args.pass1, args.pass2, args.volume_id)
    report["registered_volume_id"] = args.volume_id
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2)
        stream.write("\n")
    return 0 if report["sequence_valid"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
