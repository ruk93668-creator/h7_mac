"""证据系统自身测试，与历史 BSP/实板证据分离。"""
import tempfile
import unittest
from pathlib import Path

from tir.evidence import RecordStore, seal, validate_records, verify
from tir.hashes import IntegrityError, raw_sha256


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.store = RecordStore(self.root)

    def test_real_byte_seal_and_verify(self):
        (self.root / 'raw.log').write_bytes(b'\xff\xfe\r\n')
        from tir.model import CaseResult
        payload = CaseResult(cell_id='fixture', case_id='one', lifecycle='FINISHED', status='FAIL',
                             cause_stage='TEST', assertion_count=None, assertion_count_kind='NOT_RECORDED',
                             first_failure={'line': 123}, terminal_marker_seen=True).to_dict()
        self.store.put({'record_id': 'case1', 'record_type': 'CaseResult', **payload})
        self.assertEqual(seal(self.root, required_records=['case1'])['status'], 'PASS')
        self.assertEqual(verify(self.root)['records'], 1)

    def test_tampered_obj_rejected(self):
        (self.root / 'data.bin').write_bytes(b'original')
        seal(self.root)
        (self.root / 'data.bin').write_bytes(b'changed!')
        with self.assertRaises(IntegrityError):
            verify(self.root)

    def test_missing_log_rejected(self):
        log = self.root / 'raw.log'
        log.write_bytes(b'raw')
        seal(self.root)
        log.unlink()
        with self.assertRaises(IntegrityError):
            verify(self.root)

    def test_additional_file_rejected(self):
        seal(self.root)
        (self.root / 'extra.json').write_text('{}')
        with self.assertRaises(IntegrityError):
            verify(self.root)

    def test_manifest_order_is_utf8_not_windows_case_order(self):
        import json
        (self.root / 'Zulu.txt').write_bytes(b'Z')
        (self.root / 'alpha.txt').write_bytes(b'a')
        seal(self.root)
        names = [r['path'] for r in json.loads((self.root / 'manifest.json').read_bytes())['files']]
        self.assertEqual(names, ['Zulu.txt', 'alpha.txt'])

    def test_historical_evidence_is_not_recursively_snapshotted_as_code(self):
        from tir.cli import source_binding
        (self.root / 'tir').mkdir(); (self.root / 'tir/current.py').write_bytes(b'pass\n')
        (self.root / 'evidence').mkdir(); (self.root / 'evidence/old.json').write_bytes(b'{}')
        self.assertEqual([r['path'] for r in source_binding(self.root)], ['tir/current.py'])

    def test_review_subset_is_explicit_and_preserves_bytes(self):
        from tir.evidence import export_review
        import json
        (self.root / 'raw.log').write_bytes(b'\xff\r\n')
        (self.root / 'program.axf').write_bytes(b'binary fixture, not a real firmware')
        seal(self.root)
        out = self.root.parent / (self.root.name + '_review')
        def cleanup():
            if out.exists():
                resolved = out.resolve()
                if resolved.parent != self.root.parent.resolve() or resolved.name != self.root.name + '_review':
                    raise AssertionError('临时审计目录越界，停止清理')
                __import__('shutil').rmtree(resolved)
        self.addCleanup(cleanup)
        result = export_review(self.root, out)
        self.assertEqual((out / 'raw.log').read_bytes(), b'\xff\r\n')
        self.assertFalse((out / 'program.axf').exists())
        self.assertEqual(result['excluded'], 1)
        self.assertEqual(json.loads((out / 'review_selection.json').read_bytes())['scope'], 'TEXT_REVIEW_SUBSET_NOT_STANDALONE_SEAL')
        with self.assertRaises(FileExistsError):
            export_review(self.root, out)

    def test_required_record_missing(self):
        with self.assertRaises(IntegrityError):
            seal(self.root, required_records=['missing'])

    def test_cannot_overwrite_record_or_seal(self):
        self.store.put({'record_id': 'one'})
        with self.assertRaises(FileExistsError):
            self.store.put({'record_id': 'one'})
        seal(self.root)
        with self.assertRaises(IntegrityError):
            seal(self.root)

    def test_dangling_reference_rejected(self):
        self.store.put({'record_id': 'one', 'compile_record_ids': ['unknown']})
        with self.assertRaises(IntegrityError):
            seal(self.root)

    def test_incomplete_execution_cannot_pass(self):
        record = {'record_id': 'one', 'record_type': 'CaseResult', 'status': 'PASS',
                  'terminal_marker_seen': False}
        self.assertTrue(validate_records([record], self.root))

    def pair(self):
        p = self.root / 'real.bin'; p.write_bytes(b'object')
        artifact = {'artifact_ref': 'real.bin', 'sha256': raw_sha256(p), 'role': 'OBJECT'}
        producer = {'record_id': 'c1', 'record_type': 'CompileRecord', 'attempt_id': 'a',
                    'cell_id': 'cell', 'input_set_id': 'input', 'exit_code': 0,
                    'validation_status': 'VALID', 'output_artifacts': [artifact]}
        link = {'record_id': 'l1', 'record_type': 'LinkRecord', 'attempt_id': 'a',
                'cell_id': 'cell', 'input_set_id': 'input',
                'expected_link_id': 'image', 'expected_inputs': [['unit', 'OBJECT', 0]],
                'ordered_inputs': [dict(artifact, expected_unit_id='unit', output_role='OBJECT',
                                       occurrence=0, producer_kind='COMPILE', producer_record_id='c1')]}
        return producer, link

    def test_link_reference_closure_only(self):
        self.assertEqual(validate_records(list(self.pair()), self.root, {'a': {'expected_links': {'image': ['unit']}}},
                                          strict_tool_schemas=False), [])

    def test_incomplete_tool_schema_cannot_seal(self):
        for record in self.pair():
            self.store.put(record)
        with self.assertRaises(IntegrityError):
            seal(self.root)

    def test_link_cross_attempt(self):
        producer, link = self.pair(); producer['attempt_id'] = 'old'
        self.assertIn('跨 Attempt 链接', validate_records([producer, link], self.root, {'a': {'expected_links': {'image': ['unit']}}}))

    def test_link_missing_unit(self):
        producer, link = self.pair(); link['expected_inputs'].append(['missing', 'OBJECT', 0])
        self.assertIn('ExpectedLink 输入未逐项闭合', validate_records([producer, link], self.root, {'a': {'expected_links': {'image': ['unit']}}}))

    def test_link_failed_producer(self):
        producer, link = self.pair(); producer['exit_code'] = 1
        self.assertIn('链接引用失败/无效生产者', validate_records([producer, link], self.root, {'a': {'expected_links': {'image': ['unit']}}}))
