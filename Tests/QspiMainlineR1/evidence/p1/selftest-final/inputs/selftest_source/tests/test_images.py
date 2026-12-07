import tempfile
import unittest
from pathlib import Path

from tir.images import compare_images, parse_hex


def record(kind, data=b'', address=0):
    raw = bytes([len(data)]) + address.to_bytes(2, 'big') + bytes([kind]) + data
    return ':' + (raw + bytes([-sum(raw) & 255])).hex().upper() + '\n'


class ImageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'fixture.hex'

    def load(self, text):
        self.path.write_bytes(text.encode('ascii'))
        return parse_hex(self.path, [(0x08000000, 0x08100000)])

    def test_nonuniform_data_and_holes(self):
        image = self.load(record(4, b'\x08\x00') + record(0, b'\x00\xff\x55\xaa') +
                          record(0, b'\x17', 8) + record(1))
        self.assertEqual(len(image['memory']), 5)
        self.assertNotIn(0x08000004, image['memory'])
        self.assertTrue(compare_images(image, image)['load_bytes_equal'])

    def test_overlap_even_identical_rejected(self):
        with self.assertRaises(ValueError):
            self.load(record(4, b'\x08\x00') + record(0, b'a') * 2 + record(1))

    def test_bad_checksum_rejected(self):
        with self.assertRaises(ValueError):
            self.load(':010000004000\n' + record(1))

    def test_data_after_eof_rejected(self):
        with self.assertRaises(ValueError):
            self.load(record(1) + record(0, b'a'))

    def test_missing_eof_rejected(self):
        with self.assertRaises(ValueError):
            self.load(record(4, b'\x08\x00') + record(0, b'a'))

    def test_wrong_bank_rejected(self):
        with self.assertRaises(ValueError):
            self.load(record(4, b'\x08\x10') + record(0, b'a') + record(1))

    def test_full_difference_ranges(self):
        a = self.load(record(4, b'\x08\x00') + record(0, b'abcdef') + record(1))
        b = self.load(record(4, b'\x08\x00') + record(0, b'axcdyf') + record(0, b'z', 10) + record(1))
        result = compare_images(a, b)
        self.assertEqual(len(result['differences']), 3)
        self.assertFalse(result['load_bytes_equal'])
        self.assertEqual(result['status'], 'NEEDS_FIX')
