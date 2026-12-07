"""标准库核验冻结P6空闲只读实板报告；不连接调试器、不执行固件。"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re


LAYOUT_SHA256 = "f8d3027e3dbdf715a044c6cac444c96bc6b17c563f52a77878e612be0777a650"
AXF_SHA256 = "906f00fce24505bfd6b20ee753a8886b4aab241cc42588c69992e62449260f7f"
DEFAULT_LAYOUT = Path(__file__).resolve().parent / "evidence/P6_20261207/layout.json"
ADDRESS, SIZE = 0x20013C98, 420


class InvalidEvidence(ValueError):
    """输入不完整或来源布局不能证明，不能按功能FAIL继续解码。"""


def _no_duplicates(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise InvalidEvidence("JSON字段重复: " + key)
        result[key] = value
    return result


def load_layout(path=DEFAULT_LAYOUT):
    raw = Path(path).read_bytes()
    if hashlib.sha256(raw).hexdigest() != LAYOUT_SHA256:
        raise InvalidEvidence("固定version1 DWARF布局SHA256不匹配")
    layout = json.loads(raw, object_pairs_hook=_no_duplicates)
    if (layout.get("schema_version") != 1 or layout.get("report_version") != 1 or
            layout.get("format") != "QSPI_COEXIST_V1_DWARF_LAYOUT" or
            layout.get("address") != ADDRESS or layout.get("size") != SIZE or
            layout.get("byte_order") != "little" or layout.get("elf_class") != 32 or
            layout.get("axf_sha256") != AXF_SHA256):
        raise InvalidEvidence("布局头不是受支持的冻结420B版本")
    occupied, names = set(), set()
    for field in layout["fields"]:
        name, offset, size = field["path"], field["offset"], field["size"]
        if (not isinstance(name, str) or name in names or not re.fullmatch(r"[a-z_][a-z0-9_]*(?:\.[a-z_][a-z0-9_]*)*", name) or
                type(offset) is not int or type(size) is not int or size not in (1, 2, 4, 8) or
                offset < 0 or offset + size > SIZE or type(field["signed"]) is not bool):
            raise InvalidEvidence("无效的DWARF字段定义")
        span = set(range(offset, offset + size))
        if occupied & span:
            raise InvalidEvidence("DWARF字段重叠")
        occupied |= span
        names.add(name)
        if field["kind"] == "ENUM" and (not field.get("enumerators") or
                not all(type(value) is int for value in field["enumerators"].values())):
            raise InvalidEvidence("枚举完整签名缺失")
    if len(names) != 106 or max(occupied) != SIZE - 1:
        raise InvalidEvidence("布局字段集合不完整")
    return layout


def parse_hex(raw):
    """逐记录校验；即使重复字节相同也拒绝overlap，EOF之后不接受记录。"""
    try:
        text = raw.decode("ascii")
    except UnicodeDecodeError as error:
        raise InvalidEvidence("Intel HEX含非ASCII字节") from error
    memory, extended, eof, count = {}, 0, False, 0
    for number, line in enumerate(text.splitlines(), 1):
        if not line:
            continue
        if eof:
            raise InvalidEvidence("EOF之后仍有记录")
        if not re.fullmatch(r":[0-9A-Fa-f]+", line) or len(line[1:]) % 2:
            raise InvalidEvidence("非法Intel HEX文本，第%d行" % number)
        packet = bytes.fromhex(line[1:])
        if len(packet) < 5 or len(packet) != packet[0] + 5 or sum(packet) & 255:
            raise InvalidEvidence("长度或校验和错误，第%d行" % number)
        length, kind = packet[0], packet[3]
        address, data = int.from_bytes(packet[1:3], "big"), packet[4:-1]
        if kind == 0:
            if address + length > 0x10000:
                raise InvalidEvidence("数据记录跨越16位地址边界")
            for index, value in enumerate(data):
                absolute = extended + address + index
                if absolute > 0xFFFFFFFF or absolute in memory:
                    raise InvalidEvidence("地址溢出或重复覆盖")
                if not ADDRESS <= absolute < ADDRESS + SIZE:
                    raise InvalidEvidence("数据地址超出冻结报告范围")
                memory[absolute] = value
        elif kind == 1:
            if length != 0 or address != 0:
                raise InvalidEvidence("非法EOF记录")
            eof = True
        elif kind in (2, 4):
            if length != 2 or address != 0:
                raise InvalidEvidence("非法扩展地址记录")
            extended = int.from_bytes(data, "big") << (4 if kind == 2 else 16)
        elif kind in (3, 5):
            if length != 4 or address != 0:
                raise InvalidEvidence("非法起始地址记录")
        else:
            raise InvalidEvidence("不支持的Intel HEX记录类型")
        count += 1
    if not eof:
        raise InvalidEvidence("缺少EOF记录")
    if set(memory) != set(range(ADDRESS, ADDRESS + SIZE)):
        raise InvalidEvidence("报告必须完整且仅包含[0x20013C98,0x20013E3C)的420B")
    return bytes(memory[address] for address in range(ADDRESS, ADDRESS + SIZE)), count


def _expectations():
    expected = dict(version=1, size=420, phase=5, complete=1, consumed=1,
                    result=0, init_result=0, id_result=0, status_result=0,
                    fast_result=0, quad_result=0, diagnostics_result=0, fault_result=0,
                    id=0xEF4018, fast_completed=256, quad_completed=256, differences=0,
                    primask=0, basepri=0)
    for prefix in ("status.", "diagnostics.status."):
        expected.update({prefix + name: value for name, value in dict(busy=0, wel=0, qe=1, sus=0).items()})
    diag = dict(stage=6, ready=1, fault=0, attempts=1, msp_called=1,
                prepare_result=0, msp_result=0, result=0, cleanup_result=0,
                hal_status=0, hal_error=0, hal_state=1, kernel_clock_hz=240000000,
                serial_clock_hz=120000000, prescaler=1, init_timeout_ms=5000,
                cleanup_elapsed_ms=0, cr=0x01000011, dcr=0x00170700, sr=0,
                jedec_id=0xEF4018, received_bytes=3, read_mode=2,
                read_address=0x00FFE000, read_requested=256, read_completed=256,
                read_stage=5, read_opcode=0x6B, read_hal_status=0, read_hal_error=0,
                read_hal_state=1, read_cr=0x01000011, read_dcr=0x00170700,
                read_sr=0, status_valid_mask=7, read_result=0,
                read_cleanup_result=0, read_cleanup_elapsed_ms=0)
    expected.update({"diagnostics." + key: value for key, value in diag.items()})
    faults = ("fault_origin fault_stage fault_latched primary_result cleanup_result last_cleanup_result "
              "cleanup_stage last_cleanup_stage cleanup_attempted cleanup_hal_status last_cleanup_hal_status "
              "fault_address fault_opcode hal_status hal_error hal_state flash_completion_unknown "
              "wren_possible mutation_possible recovery_attempts recovery_result recovery_stage recovery_elapsed_ms "
              "controller_idle_verified flash_idle_verified confirmed_write_address confirmed_write_bytes confirmed_write_opcode").split()
    expected.update({"fault." + key: 0 for key in faults})
    return expected


def verify(raw, layout):
    canonical_layout = (json.dumps(layout, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8")
    if hashlib.sha256(canonical_layout).hexdigest() != LAYOUT_SHA256:
        raise InvalidEvidence("调用者传入的布局不是已绑定的冻结DWARF模型")
    payload, record_count = parse_hex(raw)
    fields, failures = {}, []
    for field in layout["fields"]:
        value = int.from_bytes(payload[field["offset"]:field["offset"] + field["size"]],
                               "little", signed=field["signed"])
        fields[field["path"]] = value
        if field["kind"] == "ENUM" and value not in field["enumerators"].values():
            failures.append(dict(field=field["path"], reason="UNKNOWN_ENUM_VALUE", actual=value))
    expected = _expectations()
    variable = {"started_ms", "elapsed_ms", "stack_words", "tick_before", "tick_after",
                "diagnostics.elapsed_ms", "diagnostics.read_elapsed_ms"}
    variable |= {prefix + key for prefix in ("status.", "diagnostics.status.") for key in ("sr1", "sr2", "sr3")}
    if set(fields) != set(expected) | variable:
        raise InvalidEvidence("固定布局与全部通过判据字段未闭合")
    for name, value in expected.items():
        if fields[name] != value:
            failures.append(dict(field=name, expected=value, actual=fields[name]))
    for prefix in ("status.", "diagnostics.status."):
        for key in ("sr1", "sr2", "sr3"):
            if not 0 <= fields[prefix + key] <= 255:
                failures.append(dict(field=prefix + key, reason="STATUS_NOT_A_BYTE"))
        raw_flags = {"busy": fields[prefix + "sr1"] & 1,
                     "wel": (fields[prefix + "sr1"] >> 1) & 1,
                     "qe": (fields[prefix + "sr2"] >> 1) & 1,
                     "sus": (fields[prefix + "sr2"] >> 7) & 1}
        for key, value in raw_flags.items():
            if fields[prefix + key] != value:
                failures.append(dict(field=prefix + key, reason="RAW_STATUS_FLAG_MISMATCH"))
    if not 0 < fields["stack_words"] <= 768:
        failures.append(dict(field="stack_words", reason="INVALID_OBSERVED_STACK_WATERMARK"))
    elapsed = fields["elapsed_ms"]
    for name, delta in (("tick_before", (fields["tick_before"] - fields["started_ms"]) & 0xFFFFFFFF),
                        ("tick_after", (fields["tick_after"] - fields["started_ms"]) & 0xFFFFFFFF),
                        ("diagnostics.elapsed_ms", fields["diagnostics.elapsed_ms"]),
                        ("diagnostics.read_elapsed_ms", fields["diagnostics.read_elapsed_ms"])):
        if delta > elapsed:
            failures.append(dict(field=name, reason="TIME_OUTSIDE_REPORTED_TRANSACTION", elapsed=elapsed, actual=delta))
    nested = {}
    for path, value in fields.items():
        target = nested
        *parents, leaf = path.split(".")
        for parent in parents:
            target = target.setdefault(parent, {})
        target[leaf] = value
    return dict(schema_version=1, status="FIELD_READONLY_SMOKE_PASS" if not failures else "FIELD_READONLY_SMOKE_FAIL",
                evidence_type="USER_SAVED_BOARD_RAM_REPORT", report_sha256=hashlib.sha256(raw).hexdigest(),
                layout_sha256=LAYOUT_SHA256, axf_sha256=layout["axf_sha256"],
                intel_hex=dict(checksums_valid=True, eof=True, records=record_count, data_bytes=SIZE,
                               address=ADDRESS, end_exclusive=ADDRESS + SIZE, duplicate_addresses=0),
                decoded_fields=len(fields), failures=failures, values=nested,
                acceptance_scope="ONE_SHOT_120MHZ_STARTUP_IDLE_READ_0B_6B_256_BYTES",
                limitations=dict(nonuniform_array_data="NOT_VERIFIED", active_camera_usb_sd_coexistence="NOT_VERIFIED",
                                 long_term_stability="NOT_VERIFIED", option_bytes="NOT_VERIFIED", supply_voltage="NOT_VERIFIED",
                                 physical_waveforms="NOT_VERIFIED", internal_flash_backup="NOT_VERIFIED",
                                 independent_download_readback="NOT_VERIFIED", full_tir_acceptance="BLOCKED",
                                 h2_download_admission="NOT_RETROACTIVELY_APPROVED"),
                interpretation=dict(elapsed_includes_task_delays=True, throughput_not_derived=True,
                                    stack_watermark_is_observation_only=True,
                                    zero_fault_idle_verification_flags_mean_not_executed=True,
                                    report_does_not_contain_array_payload=True))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--layout", type=Path, default=DEFAULT_LAYOUT)
    parser.add_argument("--expected-report-sha256")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    try:
        raw = args.report.read_bytes()
        if args.expected_report_sha256 and hashlib.sha256(raw).hexdigest() != args.expected_report_sha256:
            raise InvalidEvidence("原始现场HEX SHA256不匹配")
        result = verify(raw, load_layout(args.layout))
        exit_code = 0 if result["status"] == "FIELD_READONLY_SMOKE_PASS" else 1
    except (InvalidEvidence, OSError, ValueError, KeyError, TypeError) as error:
        result = dict(schema_version=1, status="INVALID_INPUT", reason=str(error))
        exit_code = 2
    text = json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n"
    if args.output:
        with args.output.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(text)
    print(text, end="")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
