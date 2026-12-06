"""Audit the independent UDP acceptance Keil configuration without building."""

from copy import deepcopy
from pathlib import Path
import argparse
import json
import posixpath
import re
import xml.etree.ElementTree as ET

TARGET_NAME = "U1C_UDP_Acceptance_CM7"
CREATOR_MACRO = "ControlTask_Create=UdpAcceptance_ProductControlTaskCreate"
PRODUCTION_UNIT = "../CM7/ApplicationV3/Tasks/service_tasks.c"
TEST_GROUP = "UDP Acceptance / Test Only"
TEST_FILES = (
    "../Tests/Ethernet/UdpVideo/Acceptance/acceptance_control_tasks.c",
    "../Tests/Ethernet/UdpVideo/Acceptance/udp_acceptance_controller.c",
    "../Tests/Ethernet/UdpVideo/Acceptance/udp_acceptance_controller.h",
)
BOOT_DEFINE = "APP_NETWORK_BOOT=0"
OUTPUT_NAME = "h7_udp_acceptance_cm7"


def _root(value):
    if isinstance(value, ET.ElementTree):
        return value.getroot()
    if isinstance(value, ET.Element):
        return value
    return ET.parse(value).getroot()


def _target(root, name):
    matches = [target for target in root.findall("./Targets/Target")
               if target.findtext("TargetName") == name]
    if len(matches) != 1:
        raise ValueError(f"Expected one target {name}")
    return matches[0]


def _text(element, path, default=""):
    return element.findtext(path, default=default) or default


def canonical_path(value):
    return posixpath.normpath(value.replace("\\", "/"))


def _tokens(value, separator=","):
    pattern = r"[;,]" if separator == "," else ";"
    return [token.strip() for token in re.split(pattern, value) if token.strip()]


def _option_map(option):
    """Preserve every raw leaf; effective summaries never replace this evidence."""
    if option is None:
        return {}
    result = {}

    def visit(node, prefix):
        if not list(node):
            result[prefix] = (node.text or "").strip()
        for child in node:
            visit(child, prefix + "/" + child.tag)
    visit(option, option.tag)
    return result


def _controls(option, scope, language):
    if option is None:
        return None
    arm = {"TargetOption": "TargetArmAds", "GroupOption": "GroupArmAds",
           "FileOption": "FileArmAds"}[scope]
    return option.find(f"./{arm}/{language}/VariousControls")


def _effective(target, group, file):
    scopes = ((target.find("TargetOption"), "TargetOption"),
              (group.find("GroupOption"), "GroupOption"),
              (file.find("FileOption"), "FileOption"))
    enabled = True
    defines, includes, misc = [], [], []
    for option, name in scopes:
        if option is None:
            continue
        include = _text(option, "./CommonProperty/IncludeInBuild", "2")
        if include not in ("0", "1", "2"):
            raise ValueError(f"Unknown {name} IncludeInBuild={include}")
        if include == "0":
            enabled = False
        if name == "TargetOption":
            includes.extend(_tokens(_text(option, "./TargetCommonOption/IncludePath"), ";"))
        control = _controls(option, name, "Aads" if _text(file, "FileType") == "2" else "Cads")
        if control is None:
            continue
        defines.extend(_tokens(_text(control, "Define")))
        undefined = {token.split("=")[0] for token in _tokens(_text(control, "Undefine"))}
        defines = [token for token in defines if token.split("=")[0] not in undefined]
        includes.extend(_tokens(_text(control, "IncludePath"), ";"))
        value = _text(control, "MiscControls")
        if value:
            misc.append(value)
    return {"enabled": enabled, "defines": defines,
            "include_paths": includes, "misc_controls": misc}


def effective_units(target):
    units = []
    names = set()
    for group in target.findall("./Groups/Group"):
        name = _text(group, "GroupName")
        if name in names:
            raise ValueError(f"Duplicate group {name}")
        names.add(name)
        for file in group.findall("./Files/File"):
            path = canonical_path(_text(file, "FilePath"))
            if path == ".":
                raise ValueError("Missing file path")
            units.append({
                "group": name, "file": path, "type": _text(file, "FileType"),
                **_effective(target, group, file),
                "group_options": _option_map(group.find("GroupOption")),
                "file_options": _option_map(file.find("FileOption")),
            })
    active = [unit["file"].casefold() for unit in units
              if unit["enabled"] and unit["type"] in ("1", "2", "8")]
    if len(active) != len(set(active)):
        raise ValueError("Duplicate active compilation input")
    return units


def parse_project(value):
    root = _root(value)
    targets = root.findall("./Targets/Target")
    if not targets:
        raise ValueError("Project has no direct Targets/Target")
    names = [_text(target, "TargetName") for target in targets]
    if len(names) != len(set(names)):
        raise ValueError("Duplicate target")
    return {"targets": [
        {"name": _text(target, "TargetName"),
         "target_options": _option_map(target.find("TargetOption")),
         "units": effective_units(target)}
        for target in targets
    ]}


def _semantic(node):
    return (node.tag, tuple(sorted(node.attrib.items())), (node.text or "").strip(),
            tuple(_semantic(child) for child in node))


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _set_from_original(candidate, original, path):
    target = candidate.find(path)
    source = original.find(path)
    _require(target is not None and source is not None, f"Missing option {path}")
    target.text = source.text


def audit_project(original_value, acceptance_value):
    original_root = _root(original_value)
    acceptance_root = _root(acceptance_value)
    old = _target(original_root, "h7_mac_CM7")
    new = _target(acceptance_root, TARGET_NAME)
    _require(len(acceptance_root.findall("./Targets/Target")) == 1,
             "Acceptance project must contain only one target")
    expected_rte = deepcopy(original_root.find("RTE"))
    for infos in expected_rte.findall("./components/component/targetInfos"):
        for info in list(infos):
            if info.get("name") == "h7_mac_CM7":
                info.set("name", TARGET_NAME)
            else:
                infos.remove(info)
    _require(_semantic(acceptance_root.find("RTE")) == _semantic(expected_rte),
             "RTE component or target association changed")
    expected_other = [child for child in original_root if child.tag not in ("Targets", "RTE")]
    actual_other = [child for child in acceptance_root if child.tag not in ("Targets", "RTE")]
    _require([_semantic(child) for child in expected_other] == [_semantic(child) for child in actual_other],
             "Project metadata changed")
    original_report = effective_units(old)
    acceptance_report = effective_units(new)
    active = [u for u in acceptance_report if u["enabled"] and u["type"] in ("1", "2", "8")]
    production = [u for u in active if u["file"] == PRODUCTION_UNIT]
    _require(len(production) == 1, "Production service_tasks.c must be compiled exactly once")
    for unit in active:
        hits = [d for d in unit["defines"] if d.split("=")[0] == "ControlTask_Create"]
        _require(hits == ([CREATOR_MACRO] if unit["file"] == PRODUCTION_UNIT else []),
                 f"Creator macro leaked or missing in {unit['file']}")
        _require(BOOT_DEFINE in unit["defines"] or unit["type"] == "2",
                 f"APP_NETWORK_BOOT not fixed in {unit['file']}")
    _require(acceptance_root.findtext("./Targets/Target/TargetOption/Utilities/Flash4") in ("", None),
             "Flash4 must be empty")
    _require(_text(new, "./TargetOption/Utilities/Flash1/UpdateFlashBeforeDebugging") == "0",
             "Automatic flash update must be disabled")
    for phase in ("BeforeCompile", "BeforeMake", "AfterMake"):
        for number in ("1", "2"):
            common = "./TargetOption/TargetCommonOption/"
            _require(_text(new, common+phase+"/RunUserProg"+number) == "0",
                     f"Enabled {phase} user command")
            _require(not _text(new, common+phase+"/UserProg"+number+"Name"),
                     f"Nonempty {phase} user command")
    common = "./TargetOption/TargetCommonOption/"
    _require(_text(new, common+"OutputName") == OUTPUT_NAME, "Wrong output name")
    _require(_text(new, common+"CreateHexFile") == "1", "HEX output not enabled")
    _require(_text(new, common+"CreateBatchFile") == "1", "Compiler command batch disabled")
    _require(_text(new, common+"OutputDirectory") and _text(new, common+"ListingPath"),
             "Independent output directories missing")
    _require(_text(new, common+"OutputDirectory") == _text(new, common+"ListingPath"),
             "Artifacts and listings must share the declared independent folder")

    _require(canonical_path(_text(new, common+"OutputDirectory")).rstrip("/").split("/")[-1] == "artifacts",
             "Output must use an independent artifacts directory")

    normalized = deepcopy(new)
    normalized.find("TargetName").text = "h7_mac_CM7"
    for option in ("OutputDirectory", "ListingPath", "OutputName", "CreateHexFile", "CreateBatchFile"):
        _set_from_original(normalized, old, common+option)
    _set_from_original(normalized, old, "./TargetOption/Utilities/Flash4")
    _set_from_original(normalized, old, "./TargetOption/Utilities/Flash1/UpdateFlashBeforeDebugging")
    for phase in ("BeforeCompile", "BeforeMake", "AfterMake"):
        for number in ("1", "2"):
            for field in ("RunUserProg"+number, "UserProg"+number+"Name"):
                _set_from_original(normalized, old, common+phase+"/"+field)

    define_path = "./TargetOption/TargetArmAds/Cads/VariousControls/Define"
    old_defines = _tokens(_text(old, define_path))
    new_defines = _tokens(_text(new, define_path))
    _require(new_defines == old_defines+[BOOT_DEFINE], "Target defines changed outside approved boot flag")
    _set_from_original(normalized, old, define_path)
    test_groups = [g for g in normalized.findall("./Groups/Group") if _text(g, "GroupName") == TEST_GROUP]
    _require(len(test_groups) == 1, "Expected one dedicated test group")
    test_group = test_groups[0]
    _require(test_group.find("GroupOption") is None, "Test group must inherit target options")
    files = test_group.findall("./Files/File")
    _require([canonical_path(_text(f, "FilePath")) for f in files] == list(TEST_FILES),
             "Unexpected acceptance files")
    _require([_text(f, "FileType") for f in files] == ["1", "1", "5"], "Wrong test file types")
    _require(all(f.find("FileOption") is None for f in files), "Test files must inherit target options")
    normalized.find("Groups").remove(test_group)
    production_files = [f for f in normalized.findall("./Groups/Group/Files/File")
                        if canonical_path(_text(f, "FilePath")) == PRODUCTION_UNIT]
    prod = production_files[0]
    original_files = [f for f in old.findall("./Groups/Group/Files/File")
                      if canonical_path(_text(f, "FilePath")) == PRODUCTION_UNIT]
    _require(len(original_files) == 1 and original_files[0].find("FileOption") is None,
             "Baseline service_tasks options require renewed generator review")
    specific = prod.find("./FileOption/FileArmAds/Cads/VariousControls/Define")
    _require(specific is not None and _tokens(specific.text or "") == [CREATOR_MACRO],
             "Expected the creator rename as one file-only Define")
    _require(not any((leaf.text or "").strip() for leaf in prod.findall(
        "./FileOption/FileArmAds/Cads/VariousControls/*") if leaf.tag != "Define"),
        "Unexpected file-specific controls")
    # All other FileOption leaves must use the same inherit sentinels as the baseline template.
    template = next(iter(old.findall("./Groups/Group/GroupOption")))
    expected_file = deepcopy(template)
    expected_file.tag = "FileOption"
    expected_file.find("GroupArmAds").tag = "FileArmAds"
    expected_file.find("./FileArmAds/Cads/VariousControls/Define").text = CREATOR_MACRO
    expected_file.find("./CommonProperty/IncludeInBuild").text = "2"
    expected_file.find("./CommonProperty/UseCPPCompiler").text = "2"
    _require(_semantic(prod.find("FileOption")) == _semantic(expected_file),
             "Unexpected per-file compile override")
    prod.remove(prod.find("FileOption"))
    _require(_semantic(normalized) == _semantic(old),
             "Production Target/Group/File configuration drift")
    return {"status": "PASS", "target": TARGET_NAME,
            "original_target": "h7_mac_CM7", "production_units_preserved": len(original_report),
            "active_source_count": len(active), "units": acceptance_report,
            "file_rename": {"file": PRODUCTION_UNIT, "define": CREATOR_MACRO},
            "target_group_file_semantics": "EXACT_OUTSIDE_ALLOWLIST"}


audit = audit_project


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original", type=Path)
    parser.add_argument("acceptance", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = audit_project(args.original, args.acceptance)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as output:
        json.dump(result, output, ensure_ascii=False, indent=2)
        output.write("\n")
    print(json.dumps({"status": result["status"], "active_sources": result["active_source_count"]}))


if __name__ == "__main__":
    main()
