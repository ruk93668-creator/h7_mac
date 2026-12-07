"""核心契约自测；不执行产品固件，不改原测试断言。"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tir.hashes import (IntegrityError, canonical_bytes, ensure_unique_paths,
    is_reparse_point, resolve_inside, strict_loads, structural_digest, validate_logical_path)
from tir.model import CaseResult, Cell, ExpectedLink, ExpectedUnit, Status, validate_record
from tir.planner import attempt_id, bind_build_plan, expand, validate_build_plan
from tir.snapshot import capture_files, identify_tool, materialize, verify_snapshot

#冻结框架可以位于无 Git 的隔离树，源码仓库由正式自测入口显式提供。
REPO = Path(os.environ.get("TIR_TEST_REPO",str(Path(__file__).resolve().parents[3]))).resolve()
FROZEN = "3f02925785c0dfda3fadbd155b01abcf46fd0e32"


class CanonicalTests(unittest.TestCase):
    def test_encoding_vector(self):
        self.assertEqual(canonical_bytes({"domain": "tir.example", "schema_version": 1, "value": {}}),
                         b'{"domain":"tir.example","schema_version":1,"value":{}}')

    def test_control_and_unicode_vector(self):
        self.assertEqual(canonical_bytes({"z": "中/\u2028", "a": '\x00\b\t\n\f\r"\\'}),
                         '{"a":"\\u0000\\b\\t\\n\\f\\r\\"\\\\","z":"中/\u2028"}'.encode())

    def test_ordered_arrays_and_keys(self):
        self.assertEqual(canonical_bytes({"b": 1, "a": 2}), canonical_bytes({"a": 2, "b": 1}))
        self.assertNotEqual(structural_digest("x", [1, 2]), structural_digest("x", [2, 1]))

    def test_domain_separation(self):
        self.assertNotEqual(structural_digest("one", {}), structural_digest("two", {}))
        self.assertNotEqual(structural_digest("one", {}, 1), structural_digest("one", {}, 2))

    def test_invalid_values(self):
        for value in [1.0, float("nan"), 2**63, -(2**63)-1, {1: "x"}, "\ud800", (1, 2)]:
            with self.subTest(value=repr(value)), self.assertRaises(IntegrityError):
                canonical_bytes(value)

    def test_strict_json_rejects_ambiguity(self):
        for data in ['{"x":1,"x":2}', '[1.0]', '[NaN]', '-0', '\ufeff{}', '"\\ud800"', b'"\xff"']:
            with self.subTest(data=repr(data)), self.assertRaises(IntegrityError):
                strict_loads(data)

    def test_valid_integer_bounds(self):
        self.assertEqual(strict_loads(b'[-9223372036854775808,9223372036854775807,true,null]'),
                         [-(2**63), 2**63-1, True, None])

    def test_no_unicode_normalization(self):
        self.assertNotEqual(canonical_bytes("é"), canonical_bytes("e\u0301"))

    def test_attempt_identity_vector(self):
        expected = hashlib.sha256(b'{"domain":"tir.build-attempt","schema_version":1,"value":{"cell_id":"c","ordinal":1,"run_id":"r"}}').hexdigest()
        self.assertEqual(attempt_id("r", "c", 1), expected)
        self.assertNotEqual(attempt_id("r", "c", 1), attempt_id("r", "c", 2))


class PathTests(unittest.TestCase):
    def test_safe_paths(self):
        self.assertEqual(validate_logical_path("product/CM7/源.c"), "product/CM7/源.c")

    def test_invalid_paths(self):
        for path in ["../x", "product/../x", "/product/x", "C:/x", "\\\\host\\x", "product//x", "product/CON.txt", "product/x.", "product/x ", "other/x", "product/a:b"]:
            with self.subTest(path=path), self.assertRaises(IntegrityError):
                validate_logical_path(path)

    def test_alias_collisions(self):
        with self.assertRaises(IntegrityError):
            ensure_unique_paths(["product/Camera.c", "product/camera.c"])

    def test_windows_reparse_attribute_is_rejected_on_python311(self):
        with patch.object(Path,"lstat",return_value=SimpleNamespace(st_mode=0,st_file_attributes=0x400)):
            self.assertTrue(is_reparse_point(Path("junction")))

    def test_escape_and_noncreation(self):
        with tempfile.TemporaryDirectory(dir=_scratch()) as temp:
            root = Path(temp)
            with self.assertRaises(IntegrityError):
                resolve_inside(root, "../outside")
            self.assertEqual(resolve_inside(root, "safe/no-file"), root/"safe/no-file")
            self.assertFalse((root/"safe").exists())


def _scratch():
    path = REPO/"output/QspiMainlineR1/p1_core_selftests"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _cell(identity="s/p/main/O0"):
    return {"cell_id": identity, "variant": "main", "product_revision": FROZEN,
            "test_revision": FROZEN, "overlay_set_id": "none", "optimization_requested": "O0",
            "compiler_policy_id": "armcc5", "case_ids": ["one"], "deadline_ms": 1000}


def _unit(identity="u", output="artifacts/one.o"):
    return ExpectedUnit(unit_id=identity, cell_id="c", input_set_id="i", target="t", mode="JPEG",
        kind="COMPILE", source={"logical_path": "product/a.c", "sha256": "a"*64},
        effective_config_digest="c"*64, project_origin=None, build_spec_ref="b",
        expected_outputs=[{"role": "object", "logical_path": output}],
        expected_link_memberships=[{"expected_link_id": "l", "input_role": "object", "occurrences": 1}])


def _link(unit="u"):
    return ExpectedLink(expected_link_id="l", cell_id="c", input_set_id="i", entry="main",
        scatter_digest="s"*64, ordered_unit_inputs=[{"expected_unit_id": unit, "output_role": "object", "occurrence": 1}],
        expected_output_roles=["axf", "map"])


class ModelAndPlanTests(unittest.TestCase):
    def test_frozen_model_deep_containers(self):
        row=_cell(); cell=Cell(**row);row["case_ids"].append("later")
        self.assertEqual(cell.case_ids, ("one",))
        self.assertEqual(cell.to_dict()["case_ids"], ["one"])

    def test_pass_needs_terminal_marker(self):
        with self.assertRaises(IntegrityError):
            CaseResult("c", "case", "FINISHED", Status.PASS, None, None, "NOT_RECORDED")

    def test_case_result_bound_artifact_preserves_hash(self):
        ref={"artifact_ref":"results/case.json","sha256":"a"*64,"kind":"CASE_RESULT"}
        result=CaseResult("c","case","FINISHED",Status.PASS,None,None,"NOT_RECORDED",
                          terminal_marker_seen=True,raw_artifact_refs=[ref,"results/raw.log"])
        self.assertEqual(result.to_dict()["raw_artifact_refs"],[ref,"results/raw.log"])
        validate_record("result",result.to_dict())

    def test_case_result_bound_artifact_rejects_unsafe_or_missing_hash(self):
        for ref in [{"artifact_ref":"results/x","sha256":None},
                    {"artifact_ref":"results/x","sha256":"short"},
                    {"artifact_ref":"../outside","sha256":"a"*64},
                    {"artifact_ref":"results/x"}]:
            with self.subTest(ref=ref),self.assertRaises(IntegrityError):
                CaseResult("c","case","FINISHED",Status.FAIL,None,None,"NOT_RECORDED",raw_artifact_refs=[ref])

    def test_missing_assertion_count_stays_null(self):
        with self.assertRaises(IntegrityError):
            CaseResult("c", "case", "FINISHED", Status.FAIL, None, 0, "NOT_RECORDED")

    def test_duplicate_cells(self):
        with self.assertRaises(IntegrityError):
            expand({"schema_version": 1, "plan_id": "p", "cells": [_cell(), _cell()]})

    def test_dependency_order(self):
        a,b=_cell("a/p/main/O0"),_cell("b/p/main/O0")
        cells=expand({"schema_version":1,"plan_id":"p","cells":[b,a],"profiles":["p"],"dependencies":{b["cell_id"]:[a["cell_id"]]}})
        self.assertEqual([c.cell_id for c in cells], [a["cell_id"], b["cell_id"]])

    def test_dependency_cycle(self):
        a,b=_cell("a/p/main/O0"),_cell("b/p/main/O0")
        with self.assertRaises(IntegrityError):
            expand({"schema_version":1,"plan_id":"p","cells":[a,b],"dependencies":{a["cell_id"]:[b["cell_id"]],b["cell_id"]:[a["cell_id"]]}})

    def test_unknown_profile(self):
        with self.assertRaises(IntegrityError):
            expand({"schema_version":1,"plan_id":"p","cells":[_cell()],"profiles":["other"]})

    def test_closed_plan(self):
        validate_build_plan([_unit()], [_link()])

    def test_missing_expected_unit(self):
        with self.assertRaises(IntegrityError):
            validate_build_plan([_unit()], [_link("missing")])

    def test_duplicate_expected_output(self):
        with self.assertRaises(IntegrityError):
            validate_build_plan([_unit(),_unit("v")], [_link()])

    def test_unclosed_link_membership(self):
        unit=_unit().to_dict();unit["expected_link_memberships"]=[]
        with self.assertRaises(IntegrityError):
            validate_build_plan([unit], [_link()])

    def test_cross_cell_link(self):
        link=_link().to_dict();link["cell_id"]="other"
        with self.assertRaises(IntegrityError):
            validate_build_plan([_unit()], [link])

    def test_object_only_needs_reason(self):
        with self.assertRaises(IntegrityError):
            validate_build_plan([], [], link_required=False)
        validate_build_plan([], [], link_required=False, no_link_reason="syntax check only")

    def test_bind_real_input_descriptors_to_full_models(self):
        descriptor={"unit_id":"u","kind":"ASSEMBLE","source":{"logical_path":"product/startup.s","sha256":"a"*64},
                    "effective_config_digest":"c"*64}
        units,links=bind_build_plan([descriptor],{"l":["u"]},cell_id="c",input_set_id="i",target="t",mode="COEX",
                                   entry="Entry",scatter_digest="d"*64,build_spec_ref="frozen-build-spec")
        self.assertEqual(units[0]["expected_outputs"],[{"role":"object","logical_path":"artifacts/objects/u.o"}])
        self.assertEqual(units[0]["expected_link_memberships"],[{"expected_link_id":"l","input_role":"object","occurrences":1}])
        self.assertEqual(links[0]["ordered_unit_inputs"],[{"expected_unit_id":"u","output_role":"object","occurrence":1}])
        validate_record("expected_unit",units[0]);validate_record("expected_link",links[0])

    def test_bind_minimal_or_forged_descriptors_cannot_invent_inputs(self):
        for descriptor in [{"unit_id":"u","kind":"COMPILE"},
                           {"unit_id":"u","kind":"COMPILE","source":{"logical_path":"product/a.c","sha256":"wrong"},"effective_config_digest":"c"*64}]:
            with self.subTest(descriptor=descriptor),self.assertRaises(IntegrityError):
                bind_build_plan([descriptor],{"l":["u"]},cell_id="c",input_set_id="i",target="t",mode="COEX",
                                entry="Entry",scatter_digest="d"*64,build_spec_ref="frozen-build-spec")


class SnapshotTests(unittest.TestCase):
    def test_git_only_snapshot_and_mutation(self):
        with tempfile.TemporaryDirectory(dir=_scratch()) as temp:
            snap=materialize(REPO,FROZEN,Path(temp)/"inputs",paths=["CM7/BSP/QSPI/bsp_qspi.h"],readonly=False)
            self.assertEqual(verify_snapshot(snap)["files_verified"],1)
            source=snap.root/"CM7/BSP/QSPI/bsp_qspi.h"
            source.write_bytes(source.read_bytes()+b"changed")
            with self.assertRaises(IntegrityError):verify_snapshot(snap)

    def test_snapshot_extra_and_missing_files(self):
        with tempfile.TemporaryDirectory(dir=_scratch()) as temp:
            snap=materialize(REPO,FROZEN,Path(temp)/"inputs",paths=["CM7/BSP/QSPI/bsp_qspi.h"],readonly=False)
            extra=snap.root/"unexpected.txt";extra.write_bytes(b"x")
            with self.assertRaises(IntegrityError):verify_snapshot(snap)
            extra.unlink();(snap.root/"CM7/BSP/QSPI/bsp_qspi.h").unlink()
            with self.assertRaises(IntegrityError):verify_snapshot(snap)

    def test_snapshot_manifest_is_immutable(self):
        with tempfile.TemporaryDirectory(dir=_scratch()) as temp:
            snap=materialize(REPO,FROZEN,Path(temp)/"inputs",paths=["CM7/BSP/QSPI/bsp_qspi.h"],readonly=False)
            with self.assertRaises(TypeError):snap.files[0]["sha256"]="forged"

    def test_full_revision_required(self):
        with tempfile.TemporaryDirectory(dir=_scratch()) as temp:
            with self.assertRaises(IntegrityError):materialize(REPO,"HEAD",Path(temp)/"inputs")

    def test_output_reuse_forbidden(self):
        with tempfile.TemporaryDirectory(dir=_scratch()) as temp:
            with self.assertRaises(FileExistsError):materialize(REPO,FROZEN,temp,paths=["CM7/BSP/QSPI/bsp_qspi.h"])

    def test_overlay_hash_must_match(self):
        with tempfile.TemporaryDirectory(dir=_scratch()) as temp:
            with self.assertRaises(IntegrityError):
                materialize(REPO,FROZEN,Path(temp)/"inputs",paths=["CM7/BSP/QSPI/bsp_qspi.h"],readonly=False,
                    overlays=[{"target_path":"CM7/BSP/QSPI/bsp_qspi.h","source_revision":FROZEN,"source_path":"CM7/BSP/QSPI/bsp_qspi.h","before_sha256":"wrong","after_sha256":"wrong","reason":"test"}])

    def test_capture_is_content_bound(self):
        with tempfile.TemporaryDirectory(dir=_scratch()) as temp:
            path=Path(temp)/"a.c";path.write_bytes(b"a\r\n")
            before=capture_files(temp);path.write_bytes(b"a\n")
            self.assertNotEqual(before["logical_input_digest"],capture_files(temp)["logical_input_digest"])

    def test_tool_identity_without_implicit_execution(self):
        tool=identify_tool(sys.executable)
        self.assertEqual(tool["version_status"],"NOT_RUN")
        self.assertEqual(tool["sha256"],hashlib.sha256(Path(sys.executable).read_bytes()).hexdigest())


class SchemaTests(unittest.TestCase):
    def test_cell_schema(self):
        validate_record("cell",_cell())

    def test_plan_schema_and_model(self):
        validate_record("plan",{"schema_version":1,"plan_id":"p","cells":[_cell()]})

    def test_reject_unknown_schema_fields(self):
        row=_cell();row["silent_override"]=True
        with self.assertRaises(IntegrityError):validate_record("cell",row)

    def test_reject_wrong_integer_type(self):
        row=_cell();row["deadline_ms"]=True
        with self.assertRaises(IntegrityError):validate_record("cell",row)
        with self.assertRaises(IntegrityError):Cell(**row)

    def test_result_semantics_after_schema(self):
        row={"schema_version":1,"cell_id":"c","case_id":"x","lifecycle":"FINISHED", "status":"PASS","cause_stage":None,"assertion_count":None,"assertion_count_kind":"NOT_RECORDED"}
        with self.assertRaises(IntegrityError):validate_record("result",row)
        row["terminal_marker_seen"]=True
        validate_record("result",row)

    def test_schema_path_is_not_a_file_access_escape(self):
        with self.assertRaises(IntegrityError):validate_record("../../outside",{})

    def test_event_schema(self):
        row={"schema_version":1,"sequence":1,"previous_event_id":None,"utc":"now","kind":"CREATED","payload":{},"event_id":"a"*64}
        validate_record("event",row)
        row["event_id"]="short"
        with self.assertRaises(IntegrityError):validate_record("event",row)

    def test_manifest_schema(self):
        row={"schema_version":1,"files":[{"path":"artifact/x","bytes":1,"sha256":"a"*64}]}
        validate_record("manifest",row)
        row["files"][0]["bytes"]=-1
        with self.assertRaises(IntegrityError):validate_record("manifest",row)

    def test_tool_schemas_do_not_hide_missing_approved_fields(self):
        mandatory={
            "compile_record":{"expected_unit_id","translation_unit","dependency_manifest_id","compiler_sha256"},
            "assembly_record":{"assembler","effective_config","dependency_manifest_id","diagnostics_artifacts"},
            "link_record":{"expected_link_id","ordered_inputs","resolved_libraries","scatter","diagnostics_artifacts"},
            "keil_build_record":{"expected_units","expected_links","unit_realizations","build_batch_artifacts","build_log_artifacts"}}
        directory=Path(__file__).resolve().parents[1]/"schemas"
        for kind,names in mandatory.items():
            schema=json.loads((directory/(kind+".schema.json")).read_bytes())
            self.assertTrue(names <= set(schema["required"]),kind)
            with self.subTest(kind=kind),self.assertRaises(IntegrityError):
                validate_record(kind,{"schema_version":1,"record_id":"incomplete"})


if __name__ == "__main__":
    unittest.main()
