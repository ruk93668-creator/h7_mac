"""大原始日志分片不截断、不按文本重编码，错误分片不能恢复成有效证据。"""
import hashlib
from pathlib import Path
import tempfile
import unittest

from tir.evidence import write_new
from tir.hashes import IntegrityError, raw_sha256, strict_loads
from tir.review_package import package_review, restore_review, verify_package


class ReviewPackageTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.base=Path(self.temp.name);self.source=self.base/'source';self.source.mkdir()
        self.data='原始\x00日志\r\n数据'.encode('utf-8')+b'\xff\x80'
        (self.source/'journal').mkdir();(self.source/'journal/events.jsonl').write_bytes(self.data)
        (self.source/'small.json').write_bytes(b'{}')
        write_new(self.source/'review_selection.json',{'scope':'TEXT_REVIEW_SUBSET_NOT_STANDALONE_SEAL',
            'schema_version':1,'metadata_only':True,'full_run_manifest_sha256':'a'*64,
            'included':[{'path':path,'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest()}
                        for path,data in [('journal/events.jsonl',self.data),('small.json',b'{}')]],'excluded':[]})
        self.source_sha=raw_sha256(self.source/'review_selection.json');self.package=self.base/'package'

    def make(self):
        return package_review(self.source,self.package,source_selection_sha256=self.source_sha,chunk_bytes=5)

    def manifest(self):return strict_loads((self.package/'package_manifest.json').read_bytes())

    def replace_manifest(self,value):
        path=self.package/'package_manifest.json';path.unlink();write_new(path,value)
        digest=raw_sha256(path);(self.package/'package_manifest.sha256').write_text(digest+'\n',encoding='ascii');return digest

    def test_pkg_01_cross_utf8_boundary_round_trip_is_exact_raw_bytes(self):
        result=self.make();value=self.manifest();parts=value['files'][0]['parts']
        self.assertGreater(len(parts),1);self.assertTrue(all(p['bytes']<=5 for p in parts))
        self.assertEqual(result['chunked_source_files'],1)
        restored=self.base/'restored';restore_review(self.package,restored,expected_manifest_sha256=result['manifest_sha256'])
        self.assertEqual((restored/'journal/events.jsonl').read_bytes(),self.data)
        self.assertEqual(raw_sha256(restored/'review_selection.json'),self.source_sha)
        self.assertEqual((self.source/'journal/events.jsonl').read_bytes(),self.data)

    def test_pkg_02_tampered_chunk_is_rejected(self):
        result=self.make();part=self.manifest()['files'][0]['parts'][0]
        (self.package/part['path']).write_bytes(b'xxxxx')
        with self.assertRaises(IntegrityError):verify_package(self.package,expected_manifest_sha256=result['manifest_sha256'])

    def test_pkg_03_missing_chunk_is_rejected(self):
        result=self.make();(self.package/self.manifest()['files'][0]['parts'][1]['path']).unlink()
        with self.assertRaises((IntegrityError,OSError)):verify_package(self.package,expected_manifest_sha256=result['manifest_sha256'])

    def test_pkg_04_reordered_chunks_rejected_even_with_new_manifest_anchor(self):
        self.make();value=self.manifest();value['files'][0]['parts'].reverse();digest=self.replace_manifest(value)
        with self.assertRaises(IntegrityError):verify_package(self.package,expected_manifest_sha256=digest)

    def test_pkg_05_path_escape_is_rejected(self):
        self.make();value=self.manifest();value['files'][0]['parts'][0]['path']='../escape.bin';digest=self.replace_manifest(value)
        with self.assertRaises(IntegrityError):verify_package(self.package,expected_manifest_sha256=digest)

    def test_pkg_06_complete_original_file_identity_cannot_be_replaced(self):
        self.make();value=self.manifest();value['files'][0]['sha256']='b'*64;digest=self.replace_manifest(value)
        with self.assertRaises(IntegrityError):verify_package(self.package,expected_manifest_sha256=digest)

    def test_pkg_07_wrong_source_selection_anchor_is_rejected_before_copy(self):
        with self.assertRaises(IntegrityError):package_review(self.source,self.package,source_selection_sha256='b'*64,chunk_bytes=5)
        self.assertFalse(self.package.exists())

    def test_pkg_08_restore_cannot_write_into_package(self):
        result=self.make()
        with self.assertRaises(IntegrityError):restore_review(self.package,self.package/'inside',expected_manifest_sha256=result['manifest_sha256'])

    def test_pkg_09_undeclared_source_payload_is_rejected(self):
        (self.source/'not-selected.bin').write_bytes(b'not a declared review file')
        with self.assertRaises(IntegrityError):self.make()
        self.assertFalse(self.package.exists())

    def test_pkg_10_overlapping_offsets_are_rejected(self):
        self.make();value=self.manifest();value['files'][0]['parts'][1]['offset']=0;digest=self.replace_manifest(value)
        with self.assertRaises(IntegrityError):verify_package(self.package,expected_manifest_sha256=digest)


if __name__=='__main__':unittest.main()
