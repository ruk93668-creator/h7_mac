"""物理副本只能在完整身份及原字节一致时合并，不能降低严格比较规则。"""
import copy
import hashlib
from pathlib import Path
import tempfile
import unittest

from tir.comparison_aliases import normalize_manifest
from tir.hashes import IntegrityError, canonical_bytes


class ComparisonAliasClosureTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)

    def row(self,path,content=b'original observer',role='ASSERTION'):
        file=self.root/path;file.parent.mkdir(parents=True,exist_ok=True);file.write_bytes(content)
        return {'path':path,'logical_path':'tests/generated/observer.py','role':role,
                'bytes':len(content),'sha256':hashlib.sha256(content).hexdigest()}

    def manifest(self,*rows):
        return {'schema_version':1,'files':list(rows),'cases':[{'case_id':'original-42','source_binding':{'x':'unchanged'}}]}

    def test_alias_01_identical_content_different_physical_paths_preserves_full_ledger(self):
        value=self.manifest(self.row('blobs/a'),self.row('aliases/b'));before=canonical_bytes(value)
        normalized,ledger=normalize_manifest(self.root,value)
        self.assertEqual(len(normalized['files']),1)
        self.assertEqual(ledger['groups'][0]['retained'],value['files'][0])
        self.assertEqual(ledger['groups'][0]['physical_aliases'],[value['files'][1]])
        self.assertEqual(canonical_bytes(value),before)

    def test_alias_02_role_conflict_refused_even_for_equal_bytes(self):
        value=self.manifest(self.row('a'),self.row('b',role='TEST'))
        with self.assertRaises(IntegrityError):normalize_manifest(self.root,value)

    def test_alias_03_actual_content_conflict_refused(self):
        value=self.manifest(self.row('a'),self.row('b',content=b'different observer'))
        with self.assertRaises(IntegrityError):normalize_manifest(self.root,value)

    def test_alias_04_declared_length_mismatch_refused(self):
        value=self.manifest(self.row('a'),self.row('b'));value['files'][1]['bytes']+=1
        with self.assertRaises(IntegrityError):normalize_manifest(self.root,value)

    def test_alias_05_case_collection_is_byte_identical(self):
        value=self.manifest(self.row('a'),self.row('b'));cases=canonical_bytes(value['cases'])
        normalized,ledger=normalize_manifest(self.root,value)
        self.assertEqual(canonical_bytes(normalized['cases']),cases)
        self.assertTrue(ledger['case_collection_unchanged'])

    def test_alias_06_tampered_alias_is_not_hidden_by_matching_declared_hash(self):
        value=self.manifest(self.row('a'),self.row('b'));(self.root/'b').write_bytes(b'changed content')
        with self.assertRaises(IntegrityError):normalize_manifest(self.root,value)


if __name__=='__main__':unittest.main()
