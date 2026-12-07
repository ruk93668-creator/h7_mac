"""合成正反例仅验证PC解析器，不是额外实板运行。"""
from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("verify_coexist", ROOT / "verify_coexist.py")
VERIFY = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(VERIFY)
RAW = (ROOT / "evidence/P6_20261207/report.hex").read_bytes()
LAYOUT = VERIFY.load_layout()
PAYLOAD, _ = VERIFY.parse_hex(RAW)
FIELDS = {field["path"]: field for field in LAYOUT["fields"]}


def record(kind, address, data):
    prefix = bytes([len(data)]) + address.to_bytes(2, "big") + bytes([kind]) + data
    return ":" + (prefix + bytes([(-sum(prefix)) & 255])).hex().upper()


def synthetic(payload, extra=()):
    lines = [record(4, 0, (VERIFY.ADDRESS >> 16).to_bytes(2, "big"))]
    for offset in range(0, len(payload), 16):
        lines.append(record(0, (VERIFY.ADDRESS + offset) & 0xFFFF, payload[offset:offset + 16]))
    return ("\n".join([*lines, *extra, record(1, 0, b"")]) + "\n").encode("ascii")


def changed(path, value):
    field = FIELDS[path]
    payload = bytearray(PAYLOAD)
    payload[field["offset"]:field["offset"] + field["size"]] = value.to_bytes(field["size"], "little", signed=field["signed"])
    return synthetic(payload)


class CoexistVerifierTests(unittest.TestCase):
    def assert_rejected(self, raw):
        with self.assertRaises(VERIFY.InvalidEvidence):
            VERIFY.verify(raw, LAYOUT)

    def assert_failed(self, path, value):
        result = VERIFY.verify(changed(path, value), LAYOUT)
        self.assertEqual(result["status"], "FIELD_READONLY_SMOKE_FAIL")
        self.assertTrue(result["failures"])

    def test_01_original_420_byte_report(self):
        result = VERIFY.verify(RAW, LAYOUT)
        self.assertEqual(result["status"], "FIELD_READONLY_SMOKE_PASS")
        self.assertEqual(result["decoded_fields"], 106)
        self.assertEqual(result["intel_hex"]["records"], 29)
        self.assertEqual(result["report_sha256"], "7c59b6e7928aca3d09826bd516cf091c74a080a30e0284f565e76bf42edaba20")
        self.assertEqual(result["values"]["id"], 0xEF4018)

    def test_02_zero_fault_idle_flags_are_not_failed_cleanup(self):
        result = VERIFY.verify(RAW, LAYOUT)
        self.assertEqual(result["values"]["fault"]["controller_idle_verified"], 0)
        self.assertEqual(result["values"]["fault"]["flash_idle_verified"], 0)
        self.assertEqual(result["values"]["fault"]["recovery_attempts"], 0)
        self.assertEqual(result["failures"], [])

    def test_03_actual_dwarf_short_enums(self):
        for path in ("fault.fault_origin", "fault.cleanup_stage", "fault.last_cleanup_stage", "fault.recovery_stage"):
            self.assertEqual(FIELDS[path]["size"], 1)
            self.assertTrue(FIELDS[path]["enumerators"])
        self.assertEqual(FIELDS["fault.last_cleanup_stage"]["offset"], 337)

    def test_04_tick_wrap_is_unsigned(self):
        payload = bytearray(PAYLOAD)
        for path, value in {"started_ms": 0xFFFFFFF0, "tick_before": 0xFFFFFFFA, "tick_after": 0xFFFFFFFA}.items():
            field = FIELDS[path]
            payload[field["offset"]:field["offset"] + 4] = value.to_bytes(4, "little")
        self.assertEqual(VERIFY.verify(synthetic(payload), LAYOUT)["status"], "FIELD_READONLY_SMOKE_PASS")

    def test_05_checksum_corruption(self):
        lines = RAW.decode("ascii").splitlines()
        lines[1] = lines[1][:-2] + ("00" if lines[1][-2:] != "00" else "01")
        self.assert_rejected(("\n".join(lines) + "\n").encode("ascii"))

    def test_06_missing_entire_data_record(self):
        lines = RAW.decode("ascii").splitlines()
        del lines[2]
        self.assert_rejected(("\n".join(lines) + "\n").encode("ascii"))

    def test_07_single_byte_hole(self):
        self.assert_rejected(synthetic(PAYLOAD[:-1]))

    def test_08_same_byte_overlap(self):
        self.assert_rejected(synthetic(PAYLOAD, [record(0, VERIFY.ADDRESS & 0xFFFF, PAYLOAD[:1])]))

    def test_09_conflicting_overlap(self):
        self.assert_rejected(synthetic(PAYLOAD, [record(0, VERIFY.ADDRESS & 0xFFFF, bytes([PAYLOAD[0] ^ 1]))]))

    def test_10_missing_eof(self):
        self.assert_rejected(b"\n".join(RAW.splitlines()[:-1]) + b"\n")

    def test_11_record_after_eof(self):
        self.assert_rejected(RAW + b":00000001FF\n")

    def test_12_extra_data_outside_range(self):
        self.assert_rejected(synthetic(PAYLOAD, [record(0, (VERIFY.ADDRESS + VERIFY.SIZE) & 0xFFFF, b"\0")]))

    def test_13_unknown_record_type(self):
        self.assert_rejected(synthetic(PAYLOAD, [record(6, 0, b"")]))

    def test_14_non_ascii_and_record_length(self):
        self.assert_rejected(RAW + b"\xff")
        self.assert_rejected(RAW.replace(b":02000004", b":03000004", 1))

    def test_15_wrong_report_size(self):
        self.assert_failed("size", 416)

    def test_16_wrong_version(self):
        self.assert_failed("version", 2)

    def test_17_failed_or_incomplete_phase(self):
        for path, value in (("phase", 6), ("complete", 0), ("consumed", 0)):
            with self.subTest(path=path):
                self.assert_failed(path, value)

    def test_18_each_top_result_preserved(self):
        for path in ("result", "init_result", "id_result", "status_result", "fast_result", "quad_result", "diagnostics_result", "fault_result"):
            with self.subTest(path=path):
                self.assert_failed(path, -9)

    def test_19_fault_and_write_history(self):
        for path in ("fault.fault_latched", "fault.wren_possible", "fault.mutation_possible", "fault.flash_completion_unknown", "fault.recovery_attempts"):
            with self.subTest(path=path):
                self.assert_failed(path, 1)

    def test_20_unknown_fault_enum(self):
        self.assert_failed("fault.fault_origin", 255)

    def test_21_hal_and_cleanup_errors(self):
        for path in ("diagnostics.hal_error", "diagnostics.read_hal_error", "diagnostics.cleanup_result", "diagnostics.read_cleanup_result"):
            with self.subTest(path=path):
                self.assert_failed(path, 1)

    def test_22_ready_and_attempts(self):
        for path, value in (("diagnostics.ready", 0), ("diagnostics.fault", 1), ("diagnostics.attempts", 2)):
            with self.subTest(path=path):
                self.assert_failed(path, value)

    def test_23_clock_cannot_be_downgraded_to_pass(self):
        self.assert_failed("diagnostics.serial_clock_hz", 30000000)
        self.assert_failed("diagnostics.kernel_clock_hz", 120000000)
        self.assert_failed("diagnostics.prescaler", 7)

    def test_24_clock_register_configuration(self):
        self.assert_failed("diagnostics.cr", 0x01000001)
        self.assert_failed("diagnostics.read_cr", 0x01000015)
        self.assert_failed("diagnostics.dcr", 0)

    def test_25_partial_reads(self):
        for path in ("fast_completed", "quad_completed", "diagnostics.read_completed", "diagnostics.read_requested"):
            with self.subTest(path=path):
                self.assert_failed(path, 255)

    def test_26_difference_and_read_protocol(self):
        self.assert_failed("differences", 1)
        self.assert_failed("diagnostics.read_mode", 1)
        self.assert_failed("diagnostics.read_opcode", 0x0B)
        self.assert_failed("diagnostics.read_address", 0)

    def test_27_status_flags_and_raw_bytes(self):
        self.assert_failed("status.qe", 0)
        result = VERIFY.verify(changed("status.sr2", 0), LAYOUT)
        self.assertTrue(any(row.get("reason") == "RAW_STATUS_FLAG_MISMATCH" for row in result["failures"]))
        self.assert_failed("diagnostics.status.busy", 1)
        self.assert_failed("diagnostics.status_valid_mask", 3)

    def test_28_context_and_stack(self):
        self.assert_failed("primask", 1)
        self.assert_failed("basepri", 0x50)
        self.assert_failed("stack_words", 0)
        self.assert_failed("stack_words", 769)

    def test_29_time_observation_consistency(self):
        self.assert_failed("tick_after", 999999)
        self.assert_failed("diagnostics.read_elapsed_ms", 999999)

    def test_30_layout_tampering_is_not_accepted(self):
        for change in ("offset", "enum_size", "missing_field", "wrong_axf"):
            modified = copy.deepcopy(LAYOUT)
            if change == "offset":
                modified["fields"][0]["offset"] = 4
            elif change == "enum_size":
                next(field for field in modified["fields"] if field["path"] == "fault.cleanup_stage")["size"] = 4
            elif change == "missing_field":
                modified["fields"].pop()
            else:
                modified["axf_sha256"] = "0" * 64
            raw = json.dumps(modified).encode("utf-8")
            with self.subTest(change=change), patch.object(Path, "read_bytes", return_value=raw):
                with self.assertRaises(VERIFY.InvalidEvidence):
                    VERIFY.load_layout(Path("not-read-from-disk.json"))

    def test_31_source_hex_never_changed(self):
        self.assertEqual(hashlib.sha256((ROOT / "evidence/P6_20261207/report.hex").read_bytes()).hexdigest(),
                         "7c59b6e7928aca3d09826bd516cf091c74a080a30e0284f565e76bf42edaba20")

    def test_32_library_api_cannot_bypass_layout_proof(self):
        modified = copy.deepcopy(LAYOUT)
        modified["fields"][0]["offset"] = 4
        with self.assertRaises(VERIFY.InvalidEvidence):
            VERIFY.verify(RAW, modified)


if __name__ == "__main__":
    unittest.main()
