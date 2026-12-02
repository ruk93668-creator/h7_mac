"""Generate an isolated UDP acceptance project from frozen production inputs."""

from copy import deepcopy
from pathlib import Path
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import xml.etree.ElementTree as ET

from audit_project import (
    BOOT_DEFINE, CREATOR_MACRO, OUTPUT_NAME, PRODUCTION_UNIT, TARGET_NAME,
    TEST_FILES, TEST_GROUP, _target, audit_project, canonical_path,
)

ROOT = Path(__file__).resolve().parents[4]
BASELINE = "67307d1729fdc1643179705f6d746cad047d63bf"
ORIGINAL_PROJECT = "MDK-ARM/h7_mac.uvprojx"
TEST_DIRECTORY = "Tests/Ethernet/UdpVideo/Acceptance"
PROJECT_NAME = "h7_mac_udp_acceptance.uvprojx"
SHIPPING_FILES = (
    "acceptance_control_tasks.c", "udp_acceptance_controller.c", "udp_acceptance_controller.h",
    "prepare_acceptance.py", "audit_project.py", "audit_design.py", "acceptance_peer.py",
)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT).decode("utf-8").strip()


def _set(node, path, value):
    element = node.find(path)
    if element is None:
        raise ValueError(f"Missing inherited project setting {path}")
    element.text = value


def derive_project(tree, artifacts_dir=r"..\output\Ethernet\udp_video_acceptance\local\artifacts\\"):
    """Return a new tree. The caller's original XML remains unmodified."""
    result = deepcopy(tree if isinstance(tree, ET.ElementTree) else ET.ElementTree(tree))
    root = result.getroot()
    old = _target(root, "h7_mac_CM7")
    targets = root.find("Targets")
    for target in list(targets):
        if target is not old:
            targets.remove(target)
    _set(old, "TargetName", TARGET_NAME)
    for infos in root.findall("./RTE/components/component/targetInfos"):
        for info in list(infos):
            if info.get("name") == "h7_mac_CM7":
                info.set("name", TARGET_NAME)
            else:
                infos.remove(info)
    common = "./TargetOption/TargetCommonOption/"
    artifact_text = str(artifacts_dir).rstrip("\\/") + "\\"
    for setting in ("OutputDirectory", "ListingPath"):
        _set(old, common+setting, artifact_text)
    _set(old, common+"OutputName", OUTPUT_NAME)
    _set(old, common+"CreateHexFile", "1")
    _set(old, common+"CreateBatchFile", "1")
    _set(old, "./TargetOption/Utilities/Flash4", "")
    _set(old, "./TargetOption/Utilities/Flash1/UpdateFlashBeforeDebugging", "0")
    for phase in ("BeforeCompile", "BeforeMake", "AfterMake"):
        for number in ("1", "2"):
            _set(old, common+phase+"/RunUserProg"+number, "0")
            _set(old, common+phase+"/UserProg"+number+"Name", "")
    define = old.find("./TargetOption/TargetArmAds/Cads/VariousControls/Define")
    if BOOT_DEFINE in (define.text or "") or "ControlTask_Create" in (define.text or ""):
        raise ValueError("Unexpected pre-existing acceptance target defines")
    define.text = (define.text or "") + "," + BOOT_DEFINE

    # Use the baseline's complete inheritance template, including Cads/Aads sentinel values.
    production_files = [file for file in old.findall("./Groups/Group/Files/File")
                        if canonical_path(file.findtext("FilePath", "")) == PRODUCTION_UNIT]
    if len(production_files) != 1 or production_files[0].find("FileOption") is not None:
        raise ValueError("Production creator FileOption requires renewed review")
    template = deepcopy(next(iter(old.findall("./Groups/Group/GroupOption"))))
    template.tag = "FileOption"
    template.find("GroupArmAds").tag = "FileArmAds"
    _set(template, "./CommonProperty/IncludeInBuild", "2")
    _set(template, "./CommonProperty/UseCPPCompiler", "2")
    _set(template, "./FileArmAds/Cads/VariousControls/Define", CREATOR_MACRO)
    production_files[0].append(template)

    group = ET.SubElement(old.find("Groups"), "Group")
    ET.SubElement(group, "GroupName").text = TEST_GROUP
    files = ET.SubElement(group, "Files")
    for path in TEST_FILES:
        file = ET.SubElement(files, "File")
        ET.SubElement(file, "FileName").text = path.rsplit("/", 1)[-1]
        ET.SubElement(file, "FileType").text = "5" if path.endswith(".h") else "1"
        ET.SubElement(file, "FilePath").text = path
    return result


def build_project(original_path, output_path, artifacts_dir):
    original_path, output_path = Path(original_path), Path(output_path)
    if original_path.resolve() == output_path.resolve() or output_path.exists():
        raise FileExistsError(output_path)
    original = ET.parse(original_path)
    result = derive_project(original, artifacts_dir)
    report = audit_project(original, result)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    ET.indent(result, space="  ")
    result.write(output_path, encoding="utf-8", xml_declaration=True)
    audit_project(original_path, output_path)
    return report


def _protected(path):
    return (not path.startswith("Tests/") and Path(path).suffix.lower() in (".c", ".h")
            or path == ORIGINAL_PROJECT
            or path.startswith("MDK-ARM/") and Path(path).suffix.lower() in (".sct", ".ini", ".uvoptx"))


def prepare(destination):
    destination = Path(destination).resolve()
    if destination.exists():
        raise FileExistsError(destination)
    git("merge-base", "--is-ancestor", BASELINE, "HEAD")
    baseline_paths = git("ls-tree", "-r", "--name-only", BASELINE).splitlines()
    protected = sorted(path for path in baseline_paths if _protected(path))
    dirty = git("diff", BASELINE, "--name-only").splitlines()
    if any(_protected(path) for path in dirty):
        raise ValueError("Production inputs differ from the frozen baseline")
    archive_evidence = json.loads((ROOT / "Docs/Ethernet/UDP/Hardware/Acceptance_A0_A1/SOURCE_EVIDENCE.json")
                                 .read_text(encoding="utf-8"))
    expected = archive_evidence["protected_inputs_sha256"]
    for path in protected:
        if digest(ROOT / path) != expected[path]:
            raise ValueError(f"Original source bytes changed: {path}")
    original_hashes = {path: digest(ROOT / path) for path in protected}
    test_names = [TEST_DIRECTORY + "/" + name for name in SHIPPING_FILES]
    if any(not (ROOT / name).is_file() for name in test_names):
        raise FileNotFoundError("A declared acceptance shipping input is missing")
    for required in TEST_FILES:
        if required.removeprefix("../") not in test_names:
            raise FileNotFoundError(required)
    test_hashes = {path: digest(ROOT / path) for path in test_names}
    destination.mkdir()
    source = destination / "source"
    artifact = destination / "artifacts"
    artifact.mkdir()
    archive = destination / "baseline_source.tar"
    subprocess.run(["git", "archive", "--format=tar", "-o", archive, BASELINE], cwd=ROOT, check=True)
    source.mkdir()
    with tarfile.open(archive) as package:
        for member in package.getmembers():
            path = Path(member.name)
            if path.is_absolute() or ".." in path.parts or member.issym() or member.islnk():
                raise ValueError(f"Unsafe archive entry {member.name}")
        package.extractall(source)
    for path in test_names:
        target = source / path
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / path, target)
    if any(digest(source / path) != value for path, value in original_hashes.items()):
        raise ValueError("Snapshot production hashes differ")
    if any(digest(source / path) != value for path, value in test_hashes.items()):
        raise ValueError("Snapshot test hashes differ")
    project = source / "MDK-ARM" / PROJECT_NAME
    report = build_project(source / ORIGINAL_PROJECT, project, artifact)
    manifest = {
        "baseline": BASELINE, "source_head": git("rev-parse", "HEAD"),
        "branch": git("branch", "--show-current"), "production_sha256": original_hashes,
        "test_sha256": test_hashes, "archive_sha256": digest(archive),
        "generated_project": str(project), "generated_project_sha256": digest(project),
        "artifact_directory": str(artifact), "project_audit": report,
        "hardware": "NOT_RUN", "automatic_flash": False,
    }
    with (destination / "input_manifest.json").open("x", encoding="utf-8") as output:
        json.dump(manifest, output, ensure_ascii=False, indent=2)
        output.write("\n")
    if any(digest(ROOT / path) != value for path, value in original_hashes.items()):
        raise ValueError("Original production inputs changed during snapshot")
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    manifest = prepare(args.destination)
    print(json.dumps({"status": "PASS", "project": manifest["generated_project"],
                      "production_files": len(manifest["production_sha256"]),
                      "test_files": len(manifest["test_sha256"])}))


if __name__ == "__main__":
    main()
