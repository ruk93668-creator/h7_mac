"""真实断言文件位置、不可变拷贝和发布失败条件。"""
import hashlib
from pathlib import Path
import tempfile
import unittest

from tir.case_specs import freeze_case,publish_case
from tir.hashes import IntegrityError


class CaseSpecsTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix="tir-case-spec-");self.root=Path(self.temp.name)
        self.data=b"// frozen original\nint Dispatch(unsigned id)\n{ return id; }\n";self.sha=hashlib.sha256(self.data).hexdigest()
        (self.root/"original.c").write_bytes(self.data)
        self.sources=[dict(source_path="Tests/Original/original.c",revision="frozen",sha256=self.sha)]

    def tearDown(self):self.temp.cleanup()

    def spec(self):return freeze_case(suite_id="REAL",case_id="native-1",display_name="Original native case",test_revision="frozen",test_path=self.sources[0]["source_path"],source=self.data,assertion_sources=self.sources,profile="original",anchor="Dispatch",terminal_marker="RETURN")

    def test_actual_source_line_and_independent_published_copy(self):
        spec=self.spec();self.assertEqual(spec["source_line"],2)
        result=publish_case(spec,{self.sources[0]["source_path"]:dict(artifact_ref="original.c",sha256=self.sha)},self.root)
        self.assertEqual(result["assertion_sources"][0]["artifact_ref"],"original.c")
        self.assertEqual(result["assertion_sources"][0]["source_path"],self.sources[0]["source_path"])
        self.assertNotIn("path",result["assertion_sources"][0])
        self.assertNotIn("artifact_ref",spec["assertion_sources"][0])
        result["assertion_sources"][0]["source_path"]="changed"
        self.assertEqual(spec["assertion_sources"][0]["source_path"],self.sources[0]["source_path"])

    def test_unpublished_or_wrong_source_rejected(self):
        spec=self.spec()
        with self.assertRaises(IntegrityError):publish_case(spec,{},self.root)
        with self.assertRaises(IntegrityError):publish_case(spec,{self.sources[0]["source_path"]:dict(artifact_ref="original.c",sha256="0"*64)},self.root)
        (self.root/"original.c").write_bytes(b"different actual bytes")
        with self.assertRaises(IntegrityError):publish_case(spec,{self.sources[0]["source_path"]:dict(artifact_ref="original.c",sha256=self.sha)},self.root)

    def test_missing_source_entry_or_wrong_frozen_bytes_rejected(self):
        with self.assertRaises(IntegrityError):freeze_case(suite_id="REAL",case_id="1",display_name="Original",test_revision="frozen",test_path=self.sources[0]["source_path"],source=b"changed",assertion_sources=self.sources,profile="original",anchor="Dispatch",terminal_marker="RETURN")
        with self.assertRaises(IntegrityError):freeze_case(suite_id="REAL",case_id="1",display_name="Original",test_revision="frozen",test_path=self.sources[0]["source_path"],source=self.data,assertion_sources=self.sources,profile="original",anchor="Missing",terminal_marker="RETURN")
