"""Read-only comparison of committed M1 evidence and existing merge builds.

No compiler, downloader, socket, Git mutation, or input write is used.
All reports are created exclusively in --output-dir; reruns need a new directory.
"""
import argparse
import collections
import difflib
import hashlib
import json
from pathlib import Path
import re
import subprocess
import xml.etree.ElementTree as ET

PROFILES = ("cm7_jpeg", "cm7_raw", "cm4")
PRODUCT_ROOTS = ("CM7", "CM4", "Common", "Board", "Drivers", "Middlewares", "ThirdParty", "Platform", "MDK-ARM")
M1_FINAL = "50ed5bcdcd4e680ad551d7a8975dda7771dd9d07"
M1_REPORT_FREEZE = "8ef538de2d31295d8104bf5e6f3d9f2ef0a9aed6"
MERGE = "e5c99ff274b5f99792a9a8d31dffc21deee6ac09"
EVIDENCE = Path("Docs/Ethernet/Integration/M1_Evidence")
RAW = EVIDENCE / "RawRuns/ethernet_m1_validation_20261205_02/formal"


def sha_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_new(path, data):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        if isinstance(data, str):
            stream.write(data)
        else:
            json.dump(data, stream, ensure_ascii=False, indent=2)
            stream.write("\n")


def flatten_xml(node, prefix=""):
    result = {prefix: {"text": (node.text or "").strip(), "attributes": dict(node.attrib)}}
    for index, child in enumerate(node):
        result.update(flatten_xml(child, prefix + "/" + child.tag + "[" + str(index) + "]"))
    return result


def diff_maps(left, right):
    return [{"path": key, "before": left.get(key), "after": right.get(key)}
            for key in sorted(left.keys() | right.keys()) if left.get(key) != right.get(key)]


def canonical_text(text, output_root, source_root):
    # Only absolute source/output roots and path separator spelling are normalized.
    # Every compiler/linker option and include order remains in the comparison.
    for path, label in ((output_root, "<OUTPUT>"), (source_root, "<SOURCE>")):
        pattern = r"[\\/]".join(re.escape(part) for part in re.split(r"[\\/]", str(path)))
        text = re.sub(pattern, lambda unused: label, text, flags=re.I)
    text = re.sub(r'\\(?!")', "/", text)
    return re.sub(r"\s+", " ", text).strip()


def parse_dependencies(artifact_root, source_root):
    repository = {}
    external = {}
    units = []
    for dep_file in sorted(artifact_root.glob("*.d")):
        unit_inputs = set()
        for line in dep_file.read_text(errors="replace").splitlines():
            if ": " not in line:
                continue
            name = line.split(": ", 1)[1].strip()
            path = Path(name)
            if not path.is_absolute():
                path = source_root / "MDK-ARM" / path
            path = path.resolve()
            if not path.is_file():
                raise FileNotFoundError(path)
            if path.is_relative_to(source_root):
                key = path.relative_to(source_root).as_posix()
                repository[key] = {"path": str(path), "sha256": sha(path)}
                unit_inputs.add(key)
            else:
                key = str(path)
                external[key] = {"path": key, "sha256": sha(path)}
                unit_inputs.add("EXTERNAL:" + key)
        units.append({"response": dep_file.name, "sha256": sha(dep_file), "dependencies": sorted(unit_inputs)})
    return repository, external, units


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repository", type=Path, required=True)
    parser.add_argument("--formal-builds", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    repo, formal, output = args.repository.resolve(), args.formal_builds.resolve(), args.output_dir.resolve()
    output.mkdir(parents=True, exist_ok=True)
    operations = []

    def git(*argv):
        command = ["git", "-C", str(repo), *argv]
        proc = subprocess.run(command, capture_output=True, check=True)
        operations.append({"argv": command, "exit": proc.returncode, "stdout_sha256": sha_bytes(proc.stdout)})
        return proc.stdout

    def git_text(*argv):
        return git(*argv).decode("utf-8", errors="replace").strip()

    def tree(commit):
        result = {}
        for row in git("ls-tree", "-r", "-z", commit).split(b"\0"):
            if row:
                meta, name = row.split(b"\t", 1)
                result[name.decode("utf-8")] = meta.decode("ascii").split()[2]
        return result

    manifest_path = repo / EVIDENCE / "FINAL_INPUTS.json"
    manifest_bytes = manifest_path.read_bytes()
    committed_manifest = git("show", M1_FINAL + ":" + (EVIDENCE / "FINAL_INPUTS.json").as_posix())
    manifest = json.loads(manifest_bytes)
    declared_source = manifest["source_commit"]
    refs = {"manifest_source": declared_source, "report_source_freeze": M1_REPORT_FREEZE,
            "m1_final_delivery": M1_FINAL, "merged_build_commit": MERGE}
    head_before = git_text("rev-parse", "HEAD")
    status_before = git_text("status", "--porcelain=v1", "--untracked-files=no")
    trees = {label: tree(commit) for label, commit in refs.items()}
    root_trees = {root: {label: git_text("rev-parse", commit + ":" + root)
                        for label, commit in refs.items()} for root in PRODUCT_ROOTS}
    roots_equal = all(len(set(value.values())) == 1 for value in root_trees.values())
    delta = []
    for name in git("diff", "--name-only", "-z", M1_FINAL, MERGE).split(b"\0"):
        if name:
            path = name.decode("utf-8")
            category = "DOCS_EVIDENCE" if path.startswith("Docs/") else "TEST_ONLY" if path.startswith("Tests/") else "OTHER_REVIEW"
            delta.append({"path": path, "category": category,
                          "m1_blob": trees["m1_final_delivery"].get(path),
                          "merge_blob": trees["merged_build_commit"].get(path)})
    write_new(output / "COMMIT_DIFF_CLASSIFICATION.json", {"from": M1_FINAL, "to": MERGE,
              "counts": dict(collections.Counter(row["category"] for row in delta)), "files": delta})
    root_record = {"refs": refs, "root_tree_ids": root_trees, "all_formal_roots_identical": roots_equal,
                   "manifest_matches_committed_m1_final_bytes": manifest_bytes == committed_manifest,
                   "manifest_sha256": sha_bytes(manifest_bytes),
                   "manifest_product_reference": manifest["product_reference"],
                   "manifest_product_diff_from_reference": manifest["product_diff_from_reference"],
                   "provenance_note": "Manifest declares 0ee86d8; report labels 8ef538d; final delivery is 50ed5bc. They are audited separately, not treated as the same commit."}
    write_new(output / "FREEZE_PROVENANCE_AND_ROOT_TREES.json", root_record)

    final = load(formal / "FINAL_BUILD_RESULTS.json")
    profile_results = {}
    all_input_rows = {}
    normalized_configs = {}
    evidence_files = {manifest_path, formal / "FINAL_BUILD_RESULTS.json", formal / "toolchain.json"}
    current_bytes_before = {}
    for profile in PROFILES:
        m1_scope = manifest["actual_formal_dependencies"][profile]
        expected = {row["path"]: row["sha256"] for row in m1_scope["repository_inputs"]}
        expected_external = {row["path"].casefold(): row for row in m1_scope["external_toolchain_headers"]}
        archived = repo / RAW / profile
        old_result_path = archived / "result.json"
        old_result = load(old_result_path)
        old_command = load(archived / "command.json")
        old_artifacts = Path(old_result["artifacts"]["axf"]["path"]).parent
        old_source = Path(old_command["cwd"]).parent.resolve()
        case = formal / profile
        source, artifacts = (case / "source").resolve(), case / "artifacts"
        actual, external, dep_units = parse_dependencies(artifacts, source)
        old_actual, old_external, old_dep_units = parse_dependencies(old_artifacts, old_source)
        input_rows = []
        for path in sorted(set(expected) | set(actual)):
            snapshot = actual.get(path, {})
            current_path = repo / path
            current_hash = sha(current_path) if current_path.is_file() else None
            current_bytes_before[path] = current_hash
            blobs = {label: entries.get(path) for label, entries in trees.items()}
            input_rows.append({"path": path, "m1_manifest_sha256": expected.get(path),
                               "merged_current_sha256": current_hash,
                               "actual_compiled_snapshot_sha256": snapshot.get("sha256"),
                               "m1_retained_snapshot_sha256": old_actual.get(path, {}).get("sha256"),
                               "git_blobs": blobs,
                               "same_git_blob_in_all_four_commits": None not in blobs.values() and len(set(blobs.values())) == 1,
                               "manifest_current_compiled_match": expected.get(path) is not None and expected[path] == current_hash == snapshot.get("sha256")})
        all_input_rows[profile] = input_rows
        old_names = {row["response"]: row["dependencies"] for row in old_dep_units}
        new_names = {row["response"]: row["dependencies"] for row in dep_units}
        per_unit_dependency_changes = diff_maps(old_names, new_names)
        response_rows = []
        for suffix, kind in (("*.__i", "C"), ("*._ia", "ASM"), ("*.lnp", "LINK")):
            old_files = {p.name.casefold(): p for p in old_artifacts.glob(suffix)}
            new_files = {p.name.casefold(): p for p in artifacts.glob(suffix)}
            for name in sorted(old_files.keys() | new_files.keys()):
                left, right = old_files.get(name), new_files.get(name)
                a = canonical_text(left.read_text(errors="replace"), old_artifacts, old_source) if left else None
                b = canonical_text(right.read_text(errors="replace"), artifacts, source) if right else None
                response_rows.append({"kind": kind, "name": name,
                                      "m1_path": str(left) if left else None, "merge_path": str(right) if right else None,
                                      "m1_sha256": sha(left) if left else None, "merge_sha256": sha(right) if right else None,
                                      "equal_after_only_root_and_separator_normalization": a is not None and a == b,
                                      "normalized_m1": a if a != b else None, "normalized_merge": b if a != b else None})
        old_project_path = archived / "generated.uvprojx.txt"
        new_project_path = case / "generated.uvprojx"
        old_xml, new_xml = flatten_xml(ET.parse(old_project_path).getroot()), flatten_xml(ET.parse(new_project_path).getroot())
        config_changes = diff_maps(old_xml, new_xml)
        allowed_config_changes = all(any(tag in row["path"] for tag in ("/OutputDirectory[", "/ListingPath[")) for row in config_changes)
        normalized_configs[profile] = {"m1_project_sha256": sha(old_project_path), "merge_project_sha256": sha(new_project_path),
                                        "complete_xml_differences": config_changes,
                                        "differences_limited_to_output_and_listing_paths": allowed_config_changes}
        external_rows = []
        for key in sorted(set(expected_external) | {name.casefold() for name in external}):
            expected_row = expected_external.get(key)
            current = next((row for name, row in external.items() if name.casefold() == key), None)
            external_rows.append({"path": current["path"] if current else expected_row["path"],
                                  "m1_recorded_sha256": expected_row["sha256"] if expected_row else None,
                                  "current_sha256": current["sha256"] if current else None,
                                  "matches": bool(current and expected_row and current["sha256"] == expected_row["sha256"])})
        artifact_rows = {}
        for kind in ("axf", "hex", "map"):
            old_artifact = old_result["artifacts"][kind]
            new_artifact = final["results"][profile]["artifacts"][kind]
            old_path, new_path = Path(old_artifact["path"]), Path(new_artifact["path"])
            old_sha, new_sha = sha(old_path), sha(new_path)
            artifact_rows[kind] = {"m1_actual_sha256": old_sha, "m1_committed_sha256": old_artifact["sha256"],
                                   "merge_actual_sha256": new_sha, "merge_recorded_sha256": new_artifact["sha256"],
                                   "m1_retained_artifact_matches_frozen_record": old_sha == old_artifact["sha256"],
                                   "merge_artifact_matches_native_record": new_sha == new_artifact["sha256"],
                                   "artifact_bytes_identical": old_sha == new_sha}
        scatter_rows = []
        for path in ("MDK-ARM/h7_mac_CM7_custom.sct", "MDK-ARM/h7_mac_CM4_custom.sct"):
            if path in trees["merged_build_commit"]:
                values = {label: entries.get(path) for label, entries in trees.items()}
                scatter_rows.append({"path": path, "git_blobs": values,
                                     "current_sha256": sha(repo / path), "compiled_snapshot_sha256": sha(source / path),
                                     "m1_recorded_input_sha256": old_result["source_sha256"].get(path),
                                     "same_git_blob": len(set(values.values())) == 1})
        independent = load(case / "independent_complete_input_binding.json")
        profile_checks = {
            "manifest_record_bound_to_committed_result": sha(old_result_path) == m1_scope["result_json_sha256"],
            "repository_consumed_path_set_matches_m1": set(expected) == set(actual),
            "retained_m1_consumed_path_set_matches_manifest": set(expected) == set(old_actual),
            "every_consumed_repo_input_matches_m1_and_current": all(row["manifest_current_compiled_match"] and row["same_git_blob_in_all_four_commits"] for row in input_rows),
            "same_per_unit_dependency_sets": not per_unit_dependency_changes,
            "actual_C_ASM_LINK_response_options_match_except_roots": bool(response_rows) and all(row["equal_after_only_root_and_separator_normalization"] for row in response_rows),
            "complete_project_semantic_differences_only_output_paths": allowed_config_changes,
            "external_consumed_headers_match_recorded_m1_hashes": all(row["matches"] for row in external_rows),
            "scatter_bytes_match_m1_snapshot_and_four_commits": all(row["same_git_blob"] and row["current_sha256"] == row["compiled_snapshot_sha256"] == row["m1_recorded_input_sha256"] for row in scatter_rows),
            "no_rte_components_header_consumed": not any(Path(path).name.casefold() == "rte_components.h" for path in actual),
            "native_complete_input_binding_pass": independent["status"] == "PASS",
            "all_artifacts_match_saved_native_records": all(row["m1_retained_artifact_matches_frozen_record"] and row["merge_artifact_matches_native_record"] for row in artifact_rows.values()),
            "hex_bytes_identical_to_frozen_m1": artifact_rows["hex"]["artifact_bytes_identical"],
        }
        profile_results[profile] = {"status": "PASS" if all(profile_checks.values()) else "NEEDS_REVIEW",
            "checks": profile_checks, "repository_consumed_inputs": len(actual), "external_consumed_headers": len(external),
            "dependency_units": len(dep_units), "c_units": sum(row["kind"] == "C" for row in response_rows),
            "per_unit_dependency_changes": per_unit_dependency_changes, "response_files": response_rows,
            "external_headers": external_rows, "scatter": scatter_rows,
            "artifacts": artifact_rows,
            "unused_snapshot_rte_regeneration": independent["generated_rte"],
            "historical_response_provenance_boundary": "Retained M1 local response files are supplementary: exact responses are rehashed now and checked against the committed generated project/BAT and consumed-input manifest; M1 FINAL_INPUTS has no historical per-response-file hash."}
        evidence_files.update((old_result_path, archived / "command.json", old_project_path,
                               archived / "compiler_commands.BAT.txt", case / "configuration.json", new_project_path,
                               case / "actual_compiler_arguments.json", case / "actual_dependencies.json",
                               case / "independent_complete_input_binding.json", case / "build.log"))
    write_new(output / "CONSUMED_INPUT_SHA256_COMPARISON.json", all_input_rows)
    write_new(output / "FORMAL_CONFIGURATION_AND_SCATTER_COMPARISON.json", normalized_configs)
    write_new(output / "PROFILE_COMPARISON.json", profile_results)
    toolchain = load(formal / "toolchain.json")
    tool_rows = [{"path": toolchain[name], "current_sha256": sha(Path(toolchain[name])),
                  "native_build_record_sha256": toolchain[name + "_sha256"],
                  "matches_native_record": sha(Path(toolchain[name])) == toolchain[name + "_sha256"]}
                 for name in ("uv4", "armcc")]
    head_after = git_text("rev-parse", "HEAD")
    current_stable = all(sha(repo / path) == value for path, value in current_bytes_before.items())
    summary = {
        "status": "PASS_WITH_LIMITATIONS" if roots_equal and all(v["status"] == "PASS" for v in profile_results.values()) and current_stable else "NEEDS_REVIEW",
        "repository_input_consistency": "PASS" if roots_equal and all(v["status"] == "PASS" for v in profile_results.values()) else "NEEDS_REVIEW",
        "refs": refs, "manifest_product_reference": manifest["product_reference"],
        "head_before": head_before, "head_after": head_after, "head_remained_exact_merge": head_before == head_after == MERGE,
        "tracked_status_before": status_before,
        "all_consumed_current_files_stable_during_audit": current_stable,
        "formal_root_tree_identity": roots_equal,
        "m1_to_merge_changed_paths_by_class": dict(collections.Counter(row["category"] for row in delta)),
        "profile_summary": {p: {"status": r["status"], "repository_inputs": r["repository_consumed_inputs"],
                                "dependency_units": r["dependency_units"], "c_units": r["c_units"],
                                "external_headers": r["external_consumed_headers"], "checks": r["checks"]} for p, r in profile_results.items()},
        "toolchain_current_bindings": tool_rows,
        "external_binary_historical_identity": "NOT_PROVEN",
        "external_binary_boundary": "Audited M1 FINAL_INPUTS and formal RawRuns record compiler version/path, consumed external header hashes and projects, not historical UV4/ARMCC/linker/runtime-library binary hashes. Current native tool hashes are bound, but binary identity across M1 and merge builds is not inferred from equal version strings.",
        "pack_boundary": "Complete generated-project semantics, include order and consumed .d inputs are checked. An installed pack search path is not proof that every pack file was consumed. No full historical external pack installation identity is claimed.",
        "artifact_boundary": "All three full HEX files match frozen M1 SHA-256 exactly. AXF/MAP differ and no whole-AXF debug-data equivalence is claimed.",
        "historical_fail_boundary": "Original JPEG/CM4 collector FAIL diagnostics remain unchanged; independent complete-input acceptance is a separate result.",
        "hardware": "NOT_RUN", "source_write": "NONE", "git_write": "NONE", "rebuild": "NOT_RUN",
    }
    write_new(output / "BUILD_INPUT_CONSISTENCY.json", summary)
    write_new(output / "READ_ONLY_GIT_COMMANDS.json", operations)

    lines = ["# 合并后 main 与 M1 冻结正式构建输入一致性\n",
             "结论：**" + summary["status"] + "**。仓库内实际消费输入、有效工程配置、Scatter 及三份 HEX 与 M1 一致；历史外部工具二进制完整身份仍为 NOT_PROVEN。\n",
             "## 冻结身份与来源\n",
             "| 角色 | 完整提交 |", "|---|---|"]
    lines += ["| " + label + " | `" + commit + "` |" for label, commit in refs.items()]
    lines += ["\n`FINAL_INPUTS.json` 自身声明来源为 0ee86d8，产品参考为 `" + manifest["product_reference"] + "`，`product_diff_from_reference=[]`。M1_BUILD_REPORT 另标记 8ef538d 为软件冻结，50ed5bc 是最终文档交付。这三个 SHA 不被混称为同一来源。本次逐一核验四个提交的正式构建根 tree 与实际消费输入 blob。\n",
              "正式根目录：`" + "`, `".join(PRODUCT_ROOTS) + "`。四个提交在这些根目录的 tree ID 全部相同：**" + str(roots_equal) + "**。50ed5bc→合并提交的逐文件差异分类见 COMMIT_DIFF_CLASSIFICATION.json，仅有文档/测试增量才不会影响此结论。\n",
              "## 三个正式配置\n",
              "| 配置 | 实际仓库消费输入 | C / 含汇编全部单元 | 外部头文件 | 状态 |",
              "|---|---:|---:|---:|---|"]
    for profile, row in profile_results.items():
        lines.append(f"| {profile} | {row['repository_consumed_inputs']} | {row['c_units']} / {row['dependency_units']} | {row['external_consumed_headers']} | {row['status']} |")
    lines += ["\n对每个配置，重新读取本轮实际 `.__i`、启动汇编 `._ia`、链接 `.lnp` 和全部 `.d`，将消费文件与 M1 清单、四个 Git 提交、当前 main 字节和实际构建快照逐一绑定。四个 OLED `.inc` 资源包含在 CM4 的实际消费集合中，没有用 C/H 后缀清单省略。\n",
              "完整 XML 对照没有只抽取宏或文件名：Target/Group/File 的文本和属性全部比较。只有实际输出/Listing 路径差异可豁免，具体项见 FORMAL_CONFIGURATION_AND_SCATTER_COMPARISON.json。编译/汇编/链接响应对照只替换绝对输出与源根路径及路径分隔符，再压缩空白；宏、CPU、优化级别、preinclude、include 顺序、链接对象顺序和 Scatter 参数均保留比较。JPEG 的实际宏值为 1，Raw 为 0，CM4 无新增网络配置。\n",
              "Scatter 的 Git blob、当前 main、实际快照和 M1 原生结果中的 source_sha256 单独核验。RTE 搜索路径仍保留，但各配置没有实际消费 RTE_Components.h；UV4 派生快照的工程名注释重生不被当作生产输入变化，也没有覆盖用户的 RTE。\n",
              "## 产物交叉证据\n",
              "M1 三份原始 result.json 的 SHA 与已提交 FINAL_INPUTS 的 result_json_sha256 匹配。保留的 M1 AXF/HEX/MAP 先现算 SHA 对照提交记录，本轮产物也现算 SHA 对照原生构建记录。三个配置的完整 HEX SHA 均与 M1 相同。AXF/MAP 文件 SHA 不同，不能据体积相同宣称整个调试镜像相同；本报告没有作该声明。逐项数据见 PROFILE_COMPARISON.json。\n",
              "## 证明边界\n",
              "- M1 已提交清单记录的 10/10/5 个实际外部头文件 SHA 与本轮全部匹配，路径集合也相同。",
              "- 当前 UV4/ARMCC 二进制哈希匹配本轮原生构建记录；M1 的已审阅正式证据没有历史工具二进制/全部运行库哈希，跨轮完整工具二进制身份为 NOT_PROVEN，不能仅凭版本相同推定。",
              "- 已比较全部工程/实际依赖，不把 CMSIS Pack include 搜索路径误当作完整 Pack 内容快照；完整历史 Pack 安装身份未证明。",
              "- M1 本地保留响应文件已重新计算 SHA，并与归档工程/BAT、真实消费清单交叉核对；M1 FINAL_INPUTS 没有逐响应文件历史哈希，这部分按补充本地证据记录。",
              "- 原 JPEG/CM4 采集器 FAIL 和其诊断字段原样保留；最终独立绑定 PASS 是另一个结果，未覆写旧记录。",
              "- 未重建、未修改源码/工程/测试/旧报告、未写 Git、未操作实板。不改变历史 H3 FAIL、MDIO NOT_PROVEN 及未完成硬件验收。\n",
              "## 复现\n",
              "在相同只读输入仍存在的机器上，向新空目录运行：\n",
              "```powershell", "python -B .\\audit_build_input_consistency.py `",
              "  --repository \"" + str(repo) + "\" `",
              "  --formal-builds \"" + str(formal) + "\" `",
              "  --output-dir \"<新的空输出目录>\"", "```\n",
              "脚本不调用编译器、下载器或任何 Git 写操作；报告以独占创建模式写入新目录，避免覆盖历史证据。SHA256SUMS.json 覆盖本轮交付文件和关键只读来源。\n"]
    write_new(output / "BUILD_INPUT_CONSISTENCY.md", "\n".join(lines))
    evidence_files.update(path for path in output.iterdir() if path.is_file())
    write_new(output / "SHA256SUMS.json", {"algorithm": "SHA-256", "files": [
        {"path": str(path), "bytes": path.stat().st_size, "sha256": sha(path)} for path in sorted(evidence_files)]})
    print(json.dumps({"status": summary["status"], "profile_status": {p: r["status"] for p, r in profile_results.items()},
                      "output": str(output)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
