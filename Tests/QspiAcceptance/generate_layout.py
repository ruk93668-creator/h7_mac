"""一次性从冻结 ARM AXF DWARF 提取布局；日常验证器只需Python标准库。"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys


EXPECTED_AXF_SHA256 = "906f00fce24505bfd6b20ee753a8886b4aab241cc42588c69992e62449260f7f"
EXPECTED_SOURCE_SHA256 = "e791c443821905eead529a9627fd759fd15f7cd93457cd14ebfc0c2da6bee1f1"


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def serialize(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--axf", type=Path, required=True)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--dependencies", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(args.dependencies.resolve(strict=True)))
    from elftools.elf.elffile import ELFFile
    from elftools.dwarf.dwarf_expr import DWARFExprParser
    import elftools

    if digest(args.axf) != EXPECTED_AXF_SHA256 or digest(args.source) != EXPECTED_SOURCE_SHA256:
        raise ValueError("冻结AXF或共存入口源身份不匹配")

    def name(die):
        attribute = die.attributes.get("DW_AT_name")
        return attribute.value.decode("utf-8", errors="strict") if attribute else die.tag

    def unwrap(die):
        while die.tag in {"DW_TAG_typedef", "DW_TAG_const_type", "DW_TAG_volatile_type", "DW_TAG_restrict_type"}:
            die = die.get_DIE_from_attribute("DW_AT_type")
        return die

    fields, structures = [], []
    with args.axf.open("rb") as stream:
        elf = ELFFile(stream)
        if elf.elfclass != 32 or not elf.little_endian:
            raise ValueError("不是预期的32位小端ARM镜像")
        symbol = next(s for s in elf.get_section_by_name(".symtab").iter_symbols() if s.name == "g_qspi_coexist_report")
        dwarf = elf.get_dwarf_info()
        candidates = [d for cu in dwarf.iter_CUs() for d in cu.iter_DIEs()
                      if d.tag == "DW_TAG_variable" and name(d) == "g_qspi_coexist_report" and "DW_AT_type" in d.attributes]
        types = [unwrap(d.get_DIE_from_attribute("DW_AT_type")) for d in candidates]
        report_type = next(d for d in types if d.attributes.get("DW_AT_byte_size") and d.attributes["DW_AT_byte_size"].value == 420)
        if symbol["st_value"] != 0x20013C98 or symbol["st_size"] != 420:
            raise ValueError("报告符号范围不是冻结420字节版本")

        def visit(die, offset, path):
            declared_type = name(die)
            actual = unwrap(die)
            width = actual.attributes["DW_AT_byte_size"].value
            if actual.tag == "DW_TAG_structure_type":
                structures.append(dict(path=path, offset=offset, size=width, declared_type=declared_type))
                for member in actual.iter_children():
                    if member.tag != "DW_TAG_member":
                        continue
                    displacement = member.attributes["DW_AT_data_member_location"].value
                    if not isinstance(displacement, int):
                        operations = DWARFExprParser(dwarf.structs).parse_expr(displacement)
                        if len(operations) != 1 or operations[0].op_name != "DW_OP_plus_uconst":
                            raise ValueError("无法证明的成员偏移表达式")
                        displacement = operations[0].args[0]
                    member_path = path + "." + name(member) if path else name(member)
                    visit(member.get_DIE_from_attribute("DW_AT_type"), offset + displacement, member_path)
                return
            if actual.tag not in {"DW_TAG_base_type", "DW_TAG_enumeration_type"}:
                raise ValueError("未支持的报告字段类型")
            encoding = actual.attributes.get("DW_AT_encoding")
            row = dict(path=path, offset=offset, size=width, declared_type=declared_type,
                       kind="ENUM" if actual.tag == "DW_TAG_enumeration_type" else "INTEGER",
                       signed=bool(encoding and encoding.value in (5, 6)), dwarf_die_offset=actual.offset)
            if actual.tag == "DW_TAG_enumeration_type":
                row["enumerators"] = {name(entry): entry.attributes["DW_AT_const_value"].value
                                      for entry in actual.iter_children() if entry.tag == "DW_TAG_enumerator"}
            fields.append(row)

        visit(report_type, 0, "")
        layout = dict(schema_version=1, format="QSPI_COEXIST_V1_DWARF_LAYOUT", report_version=1,
                      symbol="g_qspi_coexist_report", address=symbol["st_value"], size=symbol["st_size"],
                      byte_order="little", elf_class=32,
                      axf_sha256=digest(args.axf), source_sha256=digest(args.source),
                      source_path="Tests/QspiFlashQ1/Integration/coexistence.c", source_revision="745e73cbcf93aeb4e68d0bd4180228e9a5a05006",
                      fields=fields, structures=structures)

    args.output.mkdir(parents=True, exist_ok=False)
    raw = serialize(layout)
    with (args.output / "layout.json").open("xb") as stream:
        stream.write(raw)
    layout_sha = hashlib.sha256(raw).hexdigest()
    (args.output / "layout.sha256").write_text(layout_sha + "  layout.json\n", encoding="ascii", newline="\n")
    generator = Path(__file__).resolve()
    provenance = dict(schema_version=1, generated_utc=datetime.now(timezone.utc).isoformat(),
                      method="ELF symbol plus recursive DWARF member offsets, byte sizes and complete enum members",
                      generator_sha256=digest(generator), python_sha256=digest(sys.executable),
                      pyelftools_version=getattr(elftools, "__version__", None),
                      pyelftools_entry_sha256=digest(elftools.__file__),
                      inputs=dict(axf=dict(path=str(args.axf.resolve()), sha256=digest(args.axf)),
                                  source=dict(path=str(args.source.resolve()), sha256=digest(args.source))),
                      layout_sha256=layout_sha, fields=len(fields), structures=len(structures),
                      scope="LAYOUT_EXTRACTION_ONLY_NOT_BOARD_EXECUTION")
    (args.output / "layout_generation.json").write_bytes(serialize(provenance))
    print(json.dumps(dict(layout=str(args.output / "layout.json"), sha256=layout_sha,
                          fields=len(fields), structures=len(structures)), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
