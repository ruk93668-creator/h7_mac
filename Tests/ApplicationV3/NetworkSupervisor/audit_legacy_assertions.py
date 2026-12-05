"""Verify that M1 keeps the frozen production fixture's CHECK expressions intact."""
from pathlib import Path
import argparse
import hashlib
import json
import re
import subprocess

ROOT = Path(__file__).resolve().parents[3]
BASELINE = "78278968afafe881f8bda2584c490206ef9a191a"
FIXTURE = "Tests/ApplicationV3/startup_test.c"


def checks(text):
    expressions = []
    for match in re.finditer(r"\b(CHECK|VIDEO_CHECK)\s*\(", text):
        if text[text.rfind("\n", 0, match.start()) + 1:match.start()].lstrip().startswith("#define"):
            continue
        depth, at, quote, escaped = 1, match.end(), None, False
        start = at
        while at < len(text) and depth:
            char = text[at]
            if quote:
                if escaped:
                    escaped = False
                elif char == "\\":
                    escaped = True
                elif char == quote:
                    quote = None
            elif char in ("'", '"'):
                quote = char
            elif char == "(":
                depth += 1
            elif char == ")":
                depth -= 1
            at += 1
        assert depth == 0
        expressions.append(match.group(1) + "(" + re.sub(r"\s+", "", text[start:at - 1]) + ")")
    return expressions


def fingerprint(expressions):
    return hashlib.sha256("\n".join(expressions).encode()).hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    original = subprocess.check_output(["git", "-c", "safe.directory=" + ROOT.as_posix(),
        "show", BASELINE + ":" + FIXTURE], cwd=ROOT).decode("utf-8-sig")
    current = (ROOT / FIXTURE).read_text(encoding="utf-8-sig")
    old, new = checks(original), checks(current)
    cursor = 0
    for expression in new:
        if cursor < len(old) and old[cursor] == expression:
            cursor += 1
    name = "static uint32_t Test_NetworkTypedBackpressure("
    def extract_143(text):
        start = text.index(name)
        end = text.index("static uint32_t Test_NetworkTypedRestart(", start)
        return checks(text[start:end])
    old143, new143 = extract_143(original), extract_143(current)
    result = {"baseline": BASELINE, "fixture": FIXTURE,
        "status": "PASS" if cursor == len(old) and old143 == new143 else "FAIL",
        "original_assertion_sites": len(old), "current_assertion_sites": len(new),
        "all_original_expressions_preserved_in_order": cursor == len(old),
        "original_fingerprint": fingerprint(old), "current_fingerprint": fingerprint(new),
        "scenario_143": {"original_sites": len(old143), "current_sites": len(new143),
            "unchanged": old143 == new143, "fingerprint": fingerprint(old143),
            "runtime_classification": "CONTRACT_SUPERSEDED_EXPECTED_FAIL_NOT_PASS",
            "mailbox_replacement": "NetworkSupervisor scenario 17",
            "production_admission": "NetworkSupervisor scenario 10"}}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))
    return result["status"] != "PASS"

if __name__ == "__main__":
    raise SystemExit(main())
