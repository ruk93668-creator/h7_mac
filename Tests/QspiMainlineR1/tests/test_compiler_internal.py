"""新增内部编译证据用例；不修改已有断言，不将元数据测试当成构建。"""
import copy
import json
from pathlib import Path
import unittest

from tir.compiler_internal import validate_compiler_internal
from tir.model import validate_record


class CompilerInternalEvidenceTests(unittest.TestCase):
    def setUp(self):
        path=Path(__file__).resolve().parents[1]/"fixtures/compiler_internal/actual_inline_assembly_records.json"
        self.fixture=json.loads(path.read_bytes())
        self.records=copy.deepcopy(self.fixture["records"])
        self.frozen=copy.deepcopy(self.fixture["frozen_attempts"])

    def helpers(self):
        return [r for r in self.records if r.get("kind")=="COMPILER_INTERNAL"]

    def errors(self):
        index={r.get("record_id",r.get("process_id")):r for r in self.records}
        return validate_compiler_internal(self.records,index,self.frozen)

    def parent(self):
        return next(r for r in self.records if r.get("kind")=="COMPILE")

    def test_ci_01_real_inline_assembly_metadata_schema_and_graph(self):
        self.assertEqual({r["operation"] for r in self.helpers()},{"GENERATED_ASSEMBLY","PARTIAL_LINK"})
        for helper in self.helpers():validate_record("compiler_internal_record",helper)
        self.assertEqual(self.errors(),[])

    def test_ci_02_missing_parent_is_rejected(self):
        helper=self.helpers()[0];del helper["parent_compile_record_id"]
        with self.assertRaises(ValueError):validate_record("compiler_internal_record",helper)
        self.assertTrue(self.errors())

    def test_ci_03_missing_tool_hash_is_rejected(self):
        helper=self.helpers()[0];del helper["executable"]["sha256"]
        with self.assertRaises(ValueError):validate_record("compiler_internal_record",helper)
        self.assertTrue(self.errors())

    def test_ci_04_cross_attempt_is_rejected(self):
        self.helpers()[0]["attempt_id"]="0"*64
        self.assertTrue(self.errors())

    def test_ci_05_wrong_completed_object_is_rejected(self):
        self.parent()["completed_object_observation"]["sha256"]="0"*64
        self.assertTrue(self.errors())

    def test_ci_06_prior_input_bytes_must_match_producer(self):
        partial=next(r for r in self.helpers() if r["operation"]=="PARTIAL_LINK")
        item=next(i for i in partial["ordered_inputs"] if i["provenance"]=="PRIOR_COMPILER_INTERNAL_OUTPUT")
        item["sha256"]="0"*64
        self.assertTrue(self.errors())

    def test_ci_07_reordered_internal_steps_are_rejected(self):
        parent=self.parent();parent["compiler_internal_record_ids"].reverse();parent["compiler_internal_process_ids"].reverse()
        self.assertTrue(self.errors())

    def test_ci_08_unit_ownership_is_not_inferred_from_parent_boolean(self):
        self.helpers()[0]["owner_expected_unit_id"]="0"*64
        self.assertTrue(self.errors())

    def test_ci_09_unproven_effective_command_is_rejected(self):
        self.helpers()[0]["effective_argv"].append("--invented-extra-option")
        self.assertTrue(self.errors())

    def test_ci_10_malformed_helper_returns_diagnostics(self):
        self.helpers()[0]["effective_argv"]=None
        self.assertTrue(self.errors())


if __name__=="__main__":unittest.main()
