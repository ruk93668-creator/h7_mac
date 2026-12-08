"""Offline fixtures for QF2 capture verification."""
import hashlib
from pathlib import Path
import struct
import tempfile
import unittest
import zlib

from verify_archive import AREAS, RECORD, inspect


def finished(number=1, volume=71):
    data = bytes(range(256)) * 16
    metadata = bytearray(b"\xff" * 4096)
    checks = []
    for kind, letter in enumerate("HCIJDE"):
        page = bytearray(b"\xff" * 256)
        page[:8] = f"QFB{letter}0001".encode()
        parent = (None, 0, 0, 2, 2, 4)[kind]
        for offset, value in enumerate((1, kind, volume, number, 0xffd000, 4096,
                                        zlib.crc32(data), checks[0] if checks else 0,
                                        checks[parent] if parent is not None else 0, RECORD, 0)):
            struct.pack_into("<I", page, 8 + offset * 4, value)
        checks.append(zlib.crc32(page))
        struct.pack_into("<I", page, 48, checks[-1])
        metadata[kind * 256:kind * 256 + 256] = page
    return metadata + data


class ArchiveTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dirs = [Path(temp.name) / name for name in ("first", "second")]
        for folder in self.dirs:
            folder.mkdir()
            for name, _, size in AREAS:
                (folder / (name + ".bin")).write_bytes(b"\xff" * size)

    def replace(self, offset, data):
        for folder in self.dirs:
            with (folder / "pool.bin").open("r+b") as f:
                f.seek(offset)
                f.write(data)

    def test_empty(self):
        report = inspect(*self.dirs, None)
        self.assertEqual(report["format_append_capacity"], 128)
        self.assertEqual(report["areas"][0]["pass2_sha256"], hashlib.sha256(b"\xff" * 1048576).hexdigest())
        self.assertFalse(report["write_authorized"])

    def test_nonuniform_done(self):
        self.replace(0, finished())
        self.assertEqual(inspect(*self.dirs, 71)["format_append_capacity"], 127)
        for volume in (None, 72):
            self.assertFalse(inspect(*self.dirs, volume)["sequence_valid"])

    def test_hole(self):
        self.replace(RECORD, finished(2))
        self.assertFalse(inspect(*self.dirs, 71)["sequence_valid"])

    def test_full(self):
        self.replace(0, b"".join(finished(i + 1) for i in range(128)))
        report = inspect(*self.dirs, 71)
        self.assertTrue(report["sequence_valid"])
        self.assertEqual(report["format_append_capacity"], 0)

    def test_corruption(self):
        for offset in (0, 20, 48, 256, 768, 1280, 1536, 4096):
            record = finished()
            record[offset] ^= 1
            self.replace(0, record)
            self.assertFalse(inspect(*self.dirs, 71)["sequence_valid"], offset)

    def test_mismatch(self):
        with (self.dirs[1] / "pool.bin").open("r+b") as f:
            f.seek(257)
            f.write(b"X")
        with self.assertRaisesRegex(ValueError, "0x00200101"):
            inspect(*self.dirs, None)

    def test_short(self):
        (self.dirs[1] / "config_a.bin").write_bytes(b"")
        with self.assertRaisesRegex(ValueError, "expected 4096"):
            inspect(*self.dirs, None)

    def test_samefile(self):
        with self.assertRaisesRegex(ValueError, "same input"):
            inspect(self.dirs[0], self.dirs[0], None)


if __name__ == "__main__":
    unittest.main(verbosity=2)
