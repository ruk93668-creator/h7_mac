"""Produce an isolated five-service H3 image; never edit product inputs or a board."""
from pathlib import Path
from copy import deepcopy
import argparse
import difflib
import hashlib
import json
import re
import shutil
import subprocess
import tarfile
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[3]
BASELINE = "50ed5bcdcd4e680ad551d7a8975dda7771dd9d07"
TARGET = "H3_V3_Acceptance_CM7"
NAME = "h7_h3_v3_cm7"
PROJECT = "MDK-ARM/h7_mac.uvprojx"
TEMP = "Tests/Ethernet/MainH3/Temp"
VARIANTS = ("CM7/ApplicationV3/Core/app_services.c",
            "CM7/ApplicationV3/Runtime/queue_pool.c", "Common/Runtime/Inc/runtime_event.h")


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def save(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def git(*args):
    return subprocess.check_output(["git", *map(str, args)], cwd=ROOT)


def replace_once(data, before, after):
    if data.count(before) != 1:
        raise ValueError("Frozen template differs: " + repr(before[:80]))
    return data.replace(before, after, 1)


def relocate_includes(data, original):
    """Keep every quoted header bound to its original source tree when relocated."""
    def target(match):
        name = match[1].decode("ascii")
        source = (original.parent / name).resolve()
        if source.is_file():
            return b'#include "' + source.as_posix().encode("ascii") + b'"'
        return match[0]
    return re.sub(rb'#include "([^"\r\n]+)"', target, data)


def derive_inputs(source_root, derived_root):
    source, derived = Path(source_root).resolve(), Path(derived_root).resolve()
    derived.mkdir(parents=True, exist_ok=True)
    records = {}
    for name in VARIANTS:
        original = source / name
        before = original.read_bytes()
        data = before
        if name.endswith("app_services.c"):
            data = replace_once(data, b'#include <stddef.h>', b'#include <stddef.h>\n#include "h3_test_service.h"')
            data = replace_once(data, b'static AppV3ServiceInstance_t s_camera, s_usb, s_storage, s_network;',
                                b'static AppV3ServiceInstance_t s_camera, s_usb, s_storage, s_network;\n' +
                                '//验收派生构建独有，不进入正式产品。\n'.encode('utf-8') +
                                b'static StackType_t s_h3_test_stack[768U] __attribute__((aligned(8)));\n'
                                b'static AppV3ServiceInstance_t s_h3_test;')
            data = replace_once(data, b'        &s_network\r\n    }\r\n};' if b'\r\n' in before else b'        &s_network\n    }\n};',
                                b'        &s_network\n    },\n    {\n'
                                b'        { RUNTIME_TARGET_H3_TEST, "H3Test", H3Test_Run,\n'
                                b'          s_h3_test_stack, STACK_WORDS(s_h3_test_stack), 1U, RUNTIME_EVENT_BOOT_READY },\n'
                                b'        H3Test_Init, H3Test_Discard, &s_h3_test\n    }\n};')
            data = relocate_includes(data, original)
            output = derived / "app_services.c"
        elif name.endswith("queue_pool.c"):
            data = replace_once(data, b'#define MESSAGE_SLOTS 12U', b'#define MESSAGE_SLOTS 13U')
            data = replace_once(data, b'#define SIGNAL_SLOTS 4U', b'#define SIGNAL_SLOTS 5U')
            # Correct the inherited capacity comment in this test-only variant.
            data = re.sub(rb'//[^\r\n]*\r?\n(?=#define MESSAGE_SLOTS)',
                          '//验收派生构建：八业务通道、五服务邮箱；正式产品仍为十二槽。\n'.encode('utf-8'), data, count=1)
            data = relocate_includes(data, original)
            output = derived / "queue_pool.c"
        else:
            data = replace_once(data, b'    RUNTIME_TARGET_COUNT', b'    RUNTIME_TARGET_H3_TEST,\n    RUNTIME_TARGET_COUNT')
            output = derived / "include/runtime_event.h"
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(data)
        records[name] = {"original_sha256": sha(original), "derived_path": str(output),
                         "derived_sha256": sha(output), "original_unchanged": original.read_bytes() == before}
        encoding = 'gbk' if name.endswith('runtime_event.h') else 'utf-8'
        patch = ''.join(difflib.unified_diff(before.decode(encoding).splitlines(True),
                                            data.decode(encoding).splitlines(True),
                                            fromfile=name, tofile=str(output)))
        (derived / (Path(name).name + '.patch')).write_text(patch, encoding='utf-8')
    save(derived / "derivation.json", {"baseline": BASELINE, "variants": records,
                                    "product_services": 4, "acceptance_services": 5,
                                    "product_task_identities": 6, "acceptance_task_identities": 7,
                                    "message_slots": 13, "signal_slots": 5,
                                    "extra_stack_words": 768, "new_task_priority": 1})
    return records


def set_field(node, name, value):
    field = node.find(name)
    if field is None:
        raise ValueError("Missing frozen project field " + name)
    field.text = str(value)


def derive_project(source, derived, artifacts):
    source, derived, artifacts = map(lambda p: Path(p).resolve(), (source, derived, artifacts))
    tree = ET.parse(source / PROJECT)
    result = deepcopy(tree)
    root = result.getroot()
    targets = root.find("Targets")
    target = next(t for t in targets if t.findtext("TargetName") == "h7_mac_CM7")
    for other in list(targets):
        if other is not target:
            targets.remove(other)
    set_field(target, "TargetName", TARGET)
    for infos in root.findall("./RTE/components/component/targetInfos"):
        for info in list(infos):
            if info.get("name") == "h7_mac_CM7":
                info.set("name", TARGET)
            else:
                infos.remove(info)
    prefix = "TargetOption/TargetCommonOption/"
    for name in ("OutputDirectory", "ListingPath"):
        set_field(target, prefix + name, str(artifacts) + "\\")
    for name, value in (("OutputName", NAME), ("CreateHexFile", 1), ("CreateBatchFile", 1)):
        set_field(target, prefix + name, value)
    set_field(target, "TargetOption/Utilities/Flash4", "")
    set_field(target, "TargetOption/Utilities/Flash1/UpdateFlashBeforeDebugging", "0")
    for phase in ("BeforeCompile", "BeforeMake", "AfterMake"):
        for number in ("1", "2"):
            set_field(target, prefix + phase + "/RunUserProg" + number, "0")
            set_field(target, prefix + phase + "/UserProg" + number + "Name", "")
    controls = target.find("TargetOption/TargetArmAds/Cads/VariousControls")
    include = controls.find("IncludePath")
    extra_includes = (derived / "include", source / TEMP,
                      source / "CM7/ApplicationV3/Tasks", source / "CM7/ApplicationV3/Runtime")
    include.text = ";".join(map(str, extra_includes)) + ";" + include.text
    misc = controls.find("MiscControls")
    misc.text = (misc.text or "") + ' --preinclude "' + (derived / "include/runtime_event.h").as_posix() + '"'
    replacements = {VARIANTS[0]: derived / "app_services.c", VARIANTS[1]: derived / "queue_pool.c"}
    found = []
    for file in target.findall("Groups/Group/Files/File"):
        name = file.findtext("FilePath", "").replace("\\", "/").removeprefix("../")
        if name in replacements:
            if file.find("FileOption") is not None:
                raise ValueError("Renew review of source-level compile configuration: " + name)
            set_field(file, "FilePath", replacements[name])
            found.append(name)
    if sorted(found) != sorted(replacements):
        raise ValueError("Derived source replacement is not one-to-one")
    group = ET.SubElement(target.find("Groups"), "Group")
    ET.SubElement(group, "GroupName").text = "H3 temporary V3 Test Service"
    files = ET.SubElement(group, "Files")
    for path in sorted((source / TEMP).glob("*")):
        if path.suffix not in (".c", ".h"):
            continue
        file = ET.SubElement(files, "File")
        for key, value in (("FileName", path.name), ("FileType", "1" if path.suffix == ".c" else "5"),
                           ("FilePath", str(path))):
            ET.SubElement(file, key).text = value
    output = source / "MDK-ARM/h7_mac_h3_v3.uvprojx"
    if output.exists():
        raise FileExistsError(output)
    ET.indent(result, space="  ")
    result.write(output, encoding="utf-8", xml_declaration=True)
    return output


def protected(name):
    return (not name.startswith(("Tests/", "Docs/")) and
            (Path(name).suffix.lower() in (".c", ".h", ".s", ".sct", ".uvprojx", ".ini", ".uvoptx")
             or name.startswith("MDK-ARM/RTE/")))


def prepare(destination):
    destination = Path(destination).resolve()
    if destination.exists():
        raise FileExistsError(destination)
    blobs = {}
    for entry in git("ls-tree", "-r", "-z", BASELINE).split(b'\0'):
        if entry:
            metadata, name = entry.split(b'\t', 1)
            blobs[name.decode('utf-8')] = metadata.split()[2].decode('ascii')
    inputs = {n: sha(ROOT / n) for n in blobs if protected(n)}
    for name in inputs:
        data = (ROOT / name).read_bytes()
        blob_id = hashlib.sha1(b'blob ' + str(len(data)).encode('ascii') + b'\0' + data).hexdigest()
        if blob_id != blobs[name]:
            raise ValueError("Working production input differs from frozen M1: " + name)
    destination.mkdir(parents=True)
    source, derived, artifacts = destination / "source", destination / "derived", destination / "artifacts"
    source.mkdir()
    artifacts.mkdir()
    # No full design/evidence copy: extract build inputs from the frozen commit only.
    roots = ["CM7", "CM4", "Common", "Board", "Drivers", "Middlewares", "ThirdParty", "Platform", "MDK-ARM"]
    archive = destination / "frozen_build_inputs.tar"
    subprocess.run(["git", "archive", "--format=tar", "-o", str(archive), BASELINE, *roots], cwd=ROOT, check=True)
    with tarfile.open(archive) as package:
        for member in package.getmembers():
            if Path(member.name).is_absolute() or ".." in Path(member.name).parts or member.issym() or member.islnk():
                raise ValueError("Unsafe archive member")
        package.extractall(source)
    test_files = list((ROOT / TEMP).glob("*.c")) + list((ROOT / TEMP).glob("*.h"))
    if {p.name for p in test_files} != {"h3_test_service.c", "h3_test_service.h", "h3_control_bridge.c", "h3_control_bridge.h", "h3_poll_link.c"}:
        raise ValueError("Temporary controller file set is incomplete")
    tests = {}
    for path in test_files:
        relative = path.relative_to(ROOT)
        target = source / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)
        tests[relative.as_posix()] = sha(target)
    variants = derive_inputs(source, derived)
    project = derive_project(source, derived, artifacts)
    manifest = {"baseline": BASELINE, "source_commit": git("rev-parse", "HEAD").decode().strip(),
                "branch": git("branch", "--show-current").decode().strip(), "product_sha256": inputs,
                "temporary_sha256": tests, "derived": variants, "project": str(project),
                "project_sha256": sha(project), "archive_sha256": sha(archive), "artifacts": str(artifacts),
                "hardware": "NOT_RUN", "automatic_flash": False}
    for name, value in inputs.items():
        if sha(ROOT / name) != value or sha(source / name) != value:
            raise ValueError("Frozen production input changed during preparation: " + name)
    save(destination / "input_manifest.json", manifest)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    manifest = prepare(args.destination)
    print(json.dumps({"status": "PASS", "project": manifest["project"],
                      "production_inputs": len(manifest["product_sha256"]), "hardware": "NOT_RUN"}))


if __name__ == "__main__":
    main()
