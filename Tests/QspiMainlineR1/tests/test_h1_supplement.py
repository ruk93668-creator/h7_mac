from pathlib import Path
import hashlib
import tempfile
import unittest

from tir.h1_supplement import PROFILES,_copy,_check_inputs
from tir.hashes import IntegrityError,canonical_bytes


class HistoricalSupplementInputs(unittest.TestCase):
    def test_frozen_profile_bindings_are_canonical_json(self):
        self.assertTrue(canonical_bytes(PROFILES))
        self.assertEqual(set(PROFILES),{'backup','write','backup120'})
        for pair in PROFILES.values():
            self.assertEqual(len(pair),2)
            for digest in pair:self.assertEqual(len(bytes.fromhex(digest)),32)

    def test_wrong_source_digest_is_rejected_before_copy(self):
        with tempfile.TemporaryDirectory() as name:
            root=Path(name);source=root/'source';source.write_bytes(b'original')
            target=root/'copy';ledger=[]
            with self.assertRaises(IntegrityError):_copy(source,target,'0'*64,ledger,'HISTORICAL_AXF')
            self.assertFalse(target.exists());self.assertEqual(ledger,[])
            self.assertEqual(source.read_bytes(),b'original')

    def test_original_and_copied_bytes_are_rechecked(self):
        with tempfile.TemporaryDirectory() as name:
            root=Path(name);source=root/'source';source.write_bytes(b'original')
            target=root/'copy';ledger=[]
            _copy(source,target,hashlib.sha256(b'original').hexdigest(),ledger,'HISTORICAL_AXF')
            _check_inputs(ledger);target.write_bytes(b'corrupt!')
            with self.assertRaises(IntegrityError):_check_inputs(ledger)
            self.assertEqual(source.read_bytes(),b'original')
