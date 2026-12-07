"""验证缓存只在一次调用内复用；真实字节变化与路径别名不得放行。"""
import hashlib
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tir.hashes import IntegrityError,raw_sha256
from tir.verification_cache import VerificationCache


class VerificationCacheTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix="tir-verification-cache-");self.root=Path(self.temp.name)
        self.file=self.root/"artifact.bin";self.file.write_bytes(b"original")
        self.sha=hashlib.sha256(b"original").hexdigest()

    def tearDown(self):self.temp.cleanup()

    def rows(self):return [dict(path="artifact.bin",sha256=self.sha,bytes=8)]

    def test_duplicate_references_hash_once_then_fresh_final_pass(self):
        with patch("tir.verification_cache.raw_sha256",wraps=raw_sha256) as hashing:
            scope=VerificationCache(self.root)
            for _ in range(10):scope.verify("artifact.bin",self.sha,8)
            self.assertEqual(hashing.call_count,1)
            scope.fresh_recheck();self.assertEqual(hashing.call_count,2)
            with self.assertRaises(IntegrityError):scope.verify("artifact.bin",self.sha)

    def test_conflicting_expected_hash_rejected_without_reread(self):
        with patch("tir.verification_cache.raw_sha256",wraps=raw_sha256) as hashing:
            scope=VerificationCache(self.root);scope.verify("artifact.bin",self.sha)
            with self.assertRaises(IntegrityError):scope.verify("artifact.bin","0"*64)
            with self.assertRaises(IntegrityError):scope.verify("artifact.bin",self.sha,7)
            self.assertEqual(hashing.call_count,1)

    def test_same_size_and_restored_timestamp_change_detected(self):
        scope=VerificationCache(self.root,self.rows());stamp=self.file.stat()
        self.file.write_bytes(b"modified");os.utime(self.file,ns=(stamp.st_atime_ns,stamp.st_mtime_ns))
        with self.assertRaises(IntegrityError):scope.fresh_recheck()
        with self.assertRaises(IntegrityError):scope.verify("artifact.bin",self.sha)

    def test_new_scope_never_reuses_prior_verified_bytes(self):
        first=VerificationCache(self.root);first.verify("artifact.bin",self.sha);first.close()
        self.file.write_bytes(b"modified")
        with self.assertRaises(IntegrityError):VerificationCache(self.root).verify("artifact.bin",self.sha)

    def test_added_or_removed_manifest_file_rejected(self):
        scope=VerificationCache(self.root,self.rows());(self.root/"extra.bin").write_bytes(b"extra")
        with self.assertRaises(IntegrityError):scope.fresh_recheck()
        (self.root/"extra.bin").unlink();self.file.unlink()
        with self.assertRaises(IntegrityError):VerificationCache(self.root,self.rows())

    def test_untrusted_seed_is_really_hashed(self):
        with self.assertRaises(IntegrityError):VerificationCache(self.root,[dict(path="artifact.bin",sha256="0"*64,bytes=8)])

    def test_logical_path_aliases_and_escape_rejected(self):
        scope=VerificationCache(self.root);scope.verify("artifact.bin",self.sha)
        for path in ("Artifact.bin","../artifact.bin",str(self.file.resolve()),"a\\b"):
            with self.assertRaises(IntegrityError):scope.verify(path,self.sha)

    def test_final_pass_rejects_injected_reparse_observation(self):
        # 模拟属性读取突然报告重解析点；本项只证明缓存不会绕过这个守卫。
        scope=VerificationCache(self.root,self.rows())
        from tir.hashes import is_reparse_point
        def changed(path):return Path(path)==self.file or is_reparse_point(path)
        with patch("tir.verification_cache.is_reparse_point",side_effect=changed):
            with self.assertRaises(IntegrityError):scope.fresh_recheck()
