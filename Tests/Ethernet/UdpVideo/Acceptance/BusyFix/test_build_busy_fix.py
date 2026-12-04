"""Pure XML tests; no Keil invocation, image generation or hardware access."""
from copy import deepcopy
from contextlib import contextmanager
import argparse
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

import build_busy_fix as helper
import audit_completed_build as post_audit


class BusyFixProjectTests(unittest.TestCase):
    def setUp(self):
        self.original = ET.parse(helper.ROOT / helper.ORIGINAL_PROJECT)
        self.original_bytes = ET.tostring(self.original.getroot())
        self.candidate = helper.derive_busy_project(self.original, "D:/fresh/BusyFix/artifacts")

    def test_unique_identity_and_original_isolation(self):
        report = helper.audit_busy_project(self.original, self.candidate)
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(report["target"], "UDP_Acceptance_BUSY_FIX_CM7")
        self.assertEqual(report["output_name"], "h7_udp_acceptance_busy_fix_cm7")
        self.assertEqual(ET.tostring(self.original.getroot()), self.original_bytes)

    def test_old_output_name_is_rejected(self):
        self.candidate.find("./Targets/Target/TargetOption/TargetCommonOption/OutputName").text = helper.LEGACY_OUTPUT
        with self.assertRaises(ValueError): helper.audit_busy_project(self.original, self.candidate)

    def test_old_target_name_is_rejected(self):
        self.candidate.find("./Targets/Target/TargetName").text = helper.LEGACY_TARGET
        with self.assertRaises(ValueError): helper.audit_busy_project(self.original, self.candidate)

    def test_flash_hook_is_rejected(self):
        self.candidate.find("./Targets/Target/TargetOption/Utilities/Flash4").text = "program_cm4.ini"
        with self.assertRaises(ValueError): helper.audit_busy_project(self.original, self.candidate)

    def test_creator_macro_leak_is_rejected(self):
        define = self.candidate.find("./Targets/Target/TargetOption/TargetArmAds/Cads/VariousControls/Define")
        define.text += ",ControlTask_Create=AnotherCreator"
        with self.assertRaises(ValueError): helper.audit_busy_project(self.original, self.candidate)

    def test_duplicate_source_is_rejected(self):
        files = self.candidate.find("./Targets/Target/Groups/Group/Files")
        files.append(deepcopy(files.find("File")))
        with self.assertRaises(ValueError): helper.audit_busy_project(self.original, self.candidate)

    def test_changed_stack_define_is_rejected(self):
        define = self.candidate.find("./Targets/Target/TargetOption/TargetArmAds/Cads/VariousControls/Define")
        define.text += ",NEW_TASK_STACK=16384"
        with self.assertRaises(ValueError): helper.audit_busy_project(self.original, self.candidate)

    def test_automatic_download_is_rejected(self):
        self.candidate.find("./Targets/Target/TargetOption/Utilities/Flash1/UpdateFlashBeforeDebugging").text = "1"
        with self.assertRaises(ValueError): helper.audit_busy_project(self.original, self.candidate)

    def test_controller_stack_keeps_unknown(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "test.htm"
            path.write_text('<P><STRONG><a name="[1]"></a>Acceptance_ReadCommand</STRONG> '
                            '(Thumb, 168 bytes, Stack size 40 bytes)\n'
                            '<BR><BR>[Stack]<UL><LI>Max Depth = 256 + Unknown Stack Size<LI>'
                            'Call Chain = Acceptance_ReadCommand &rArr; callback\n', encoding="utf-8")
            report = helper.controller_callgraph(path)
            self.assertEqual(report["functions"]["Acceptance_ReadCommand"]["local_stack_bytes"], 40)
            self.assertEqual(report["functions"]["Acceptance_ReadCommand"]["max_depth_text"], "256 + Unknown Stack Size")
            self.assertFalse(report["complete_task_stack_bound"])
            self.assertIsNone(report["functions"]["Acceptance_AdmitForeground"]["local_stack_bytes"])

    def test_controller_ram_uses_owner_object(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "test.map"
            path.write_text('    s_acceptance 0x20000000 Data 999 other.o(.bss)\n'
                            '    s_acceptance 0x20000010 Data 136 udp_acceptance_controller.o(.bss)\n', encoding="utf-8")
            report = helper.controller_objects(path)
            self.assertEqual(report["s_acceptance"]["bytes"], 136)
            self.assertEqual(report["s_acceptance"]["address"], 0x20000010)
            self.assertIsNone(report["g_udp_acceptance_status"])

    def test_archived_fixtures_are_not_production_inputs(self):
        self.assertFalse(helper.is_production_input("Docs/Ethernet/UDP/AcceptanceBusyFix/Evidence/fixture.c"))
        self.assertFalse(helper.is_production_input("Docs/Ethernet/UDP/AcceptanceBusyFix/Evidence/fixture.h"))
        self.assertFalse(helper.is_production_input("Tests/Ethernet/UdpVideo/Acceptance/acceptance_controller_fixture.c"))

    def test_real_production_changes_remain_protected(self):
        for path in ("CM7/ApplicationV3/Core/app_tasks.c", "CM7/BSP/bsp_dcmi.c", "Common/Inc/camera_config.h",
                     "Platform/Ethernet/eth_mac.c", "ThirdParty/lwip/src/core/udp.c", "CM4/Core/Src/main.c"):
            self.assertTrue(helper.is_production_input(path), path)

    def test_formal_keil_changes_remain_protected(self):
        for path in ("MDK-ARM/h7_mac.uvprojx", "MDK-ARM/h7_mac_CM7_custom.sct", "MDK-ARM/h7_mac.uvoptx",
                     "MDK-ARM/program_cm4.ini"):
            self.assertTrue(helper.is_production_input(path), path)

    @contextmanager
    def dependency_fixture(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, artifacts = root / "source", root / "artifacts"
            project = source / "MDK-ARM/project.uvprojx"
            project.parent.mkdir(parents=True)
            artifacts.mkdir()
            (source / "a.c").write_text("int a;\n", encoding="utf-8")
            (source / "b.c").write_text("int b;\n", encoding="utf-8")
            (source / "common.h").write_text("#define TEST 1\n", encoding="utf-8")
            for name in ("a", "b"):
                target = (artifacts / (name + ".o")).as_posix()
                (artifacts / (name + ".d")).write_text(
                    target + ": ../" + name + ".c\n" + target + ": ../common.h\n", encoding="utf-8")
            active = [{"file": "../a.c"}, {"file": "../b.c"}]
            yield source, project, artifacts, active

    def assert_dependency_failure(self, project, artifacts, active, code):
        report = post_audit.dependency_coverage(active, project, artifacts)
        self.assertEqual(report["status"], "FAIL")
        self.assertIn(code, {error["code"] for error in report["errors"]})

    def test_dependency_complete_source_coverage_passes(self):
        with self.dependency_fixture() as (_, project, artifacts, active):
            report = post_audit.dependency_coverage(active, project, artifacts)
            self.assertEqual(report["status"], "PASS")
            self.assertEqual(report["active_source_count"], 2)
            self.assertEqual(report["dependency_file_count"], 2)
            self.assertEqual(len(report["dependency_paths"]), 3)
            self.assertTrue(all(len(row["dependency_files"]) == 1 for row in report["source_coverage"]))

    def test_dependency_missing_single_file_fails(self):
        with self.dependency_fixture() as (_, project, artifacts, active):
            (artifacts / "a.d").unlink()
            self.assert_dependency_failure(project, artifacts, active, "SOURCE_DEPENDENCY_COVERAGE_NOT_UNIQUE")

    def test_dependency_missing_all_files_fails(self):
        with self.dependency_fixture() as (_, project, artifacts, active):
            (artifacts / "a.d").unlink()
            (artifacts / "b.d").unlink()
            self.assert_dependency_failure(project, artifacts, active, "NO_DEPENDENCY_FILES")

    def test_dependency_empty_file_fails(self):
        with self.dependency_fixture() as (_, project, artifacts, active):
            (artifacts / "a.d").write_text("", encoding="utf-8")
            self.assert_dependency_failure(project, artifacts, active, "EMPTY_DEPENDENCY_FILE")

    def test_dependency_unparseable_line_fails(self):
        with self.dependency_fixture() as (_, project, artifacts, active):
            path = artifacts / "a.d"
            path.write_text(path.read_text() + "not a dependency rule\n", encoding="utf-8")
            self.assert_dependency_failure(project, artifacts, active, "UNPARSEABLE_DEPENDENCY_LINE")

    def test_dependency_undecodable_file_fails(self):
        with self.dependency_fixture() as (_, project, artifacts, active):
            (artifacts / "a.d").write_bytes(b"\xff")
            self.assert_dependency_failure(project, artifacts, active, "UNREADABLE_DEPENDENCY_FILE")

    def test_dependency_missing_header_fails(self):
        with self.dependency_fixture() as (source, project, artifacts, active):
            (source / "common.h").unlink()
            self.assert_dependency_failure(project, artifacts, active, "MISSING_DEPENDENCY")

    def test_dependency_missing_source_fails(self):
        with self.dependency_fixture() as (source, project, artifacts, active):
            (source / "a.c").unlink()
            self.assert_dependency_failure(project, artifacts, active, "MISSING_ACTIVE_SOURCE")

    def test_dependency_wrong_object_owner_fails(self):
        with self.dependency_fixture() as (_, project, artifacts, active):
            path = artifacts / "a.d"
            path.write_text(path.read_text().replace("a.o:", "b.o:"), encoding="utf-8")
            self.assert_dependency_failure(project, artifacts, active, "DEPENDENCY_TARGET_MISMATCH")

    def test_dependency_one_file_cannot_cover_multiple_sources(self):
        with self.dependency_fixture() as (_, project, artifacts, active):
            path = artifacts / "a.d"
            path.write_text(path.read_text() + (artifacts / "a.o").as_posix() + ": ../b.c\n", encoding="utf-8")
            self.assert_dependency_failure(project, artifacts, active, "DEPENDENCY_SOURCE_NOT_UNIQUE")

    def test_dependency_duplicate_source_owner_fails(self):
        with self.dependency_fixture() as (_, project, artifacts, active):
            (artifacts / "alias.d").write_text((artifacts / "a.d").read_text().replace("a.o:", "alias.o:"), encoding="utf-8")
            self.assert_dependency_failure(project, artifacts, active, "SOURCE_DEPENDENCY_COVERAGE_NOT_UNIQUE")

    def test_dependency_source_must_be_listed_in_its_file(self):
        with self.dependency_fixture() as (_, project, artifacts, active):
            (artifacts / "a.d").write_text((artifacts / "a.o").as_posix() + ": ../common.h\n", encoding="utf-8")
            self.assert_dependency_failure(project, artifacts, active, "DEPENDENCY_SOURCE_NOT_UNIQUE")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(BusyFixProjectTests)
    names = [test.id() for test in suite]
    log = io.StringIO()
    result = unittest.TextTestRunner(stream=log, verbosity=2).run(suite)
    print(log.getvalue(), end="")
    failed = {test.id() for test, _ in result.failures + result.errors}
    payload = {"status": "PASS" if result.wasSuccessful() else "FAIL", "tests": result.testsRun,
               "failures": len(result.failures), "errors": len(result.errors),
               "cases": [{"name": name, "status": "FAIL" if name in failed else "PASS"} for name in names],
               "source_sha256": {name: hashlib.sha256((helper.ROOT / name).read_bytes()).hexdigest() for name in (
                   "MDK-ARM/h7_mac.uvprojx", "Tests/Ethernet/UdpVideo/Acceptance/BusyFix/build_busy_fix.py",
                   "Tests/Ethernet/UdpVideo/Acceptance/BusyFix/audit_completed_build.py",
                   "Tests/Ethernet/UdpVideo/Acceptance/BusyFix/test_build_busy_fix.py")},
               "compile": "NOT_RUN", "hardware": "NOT_RUN"}
    if args.output:
        args.output.mkdir(parents=True, exist_ok=False)
        (args.output / "results.json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        (args.output / "raw_test_log.txt").write_text(log.getvalue(), encoding="utf-8")
    raise SystemExit(0 if result.wasSuccessful() else 1)
