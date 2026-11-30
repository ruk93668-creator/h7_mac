"""Emit test evidence. Invoke from any directory with Python 3.11+."""
import io
import json
from pathlib import Path
import re
import subprocess
import sys
import unittest


def main():
    folder = Path(__file__).resolve().parent
    legacy = folder.parent
    sys.path.insert(0, str(legacy))
    from test_r1 import ASSERTIONS

    u0 = subprocess.run(
        [sys.executable, "-B", "-m", "unittest", "discover", "-s", str(legacy), "-v"],
        capture_output=True, text=True, check=False)
    u0_log = u0.stdout + u0.stderr
    count = re.search(r"^Ran (\d+) tests?", u0_log, re.MULTILINE)
    u0_count = int(count[1]) if count else 0

    output = io.StringIO()
    suite = unittest.defaultTestLoader.discover(str(folder), pattern="test_r1.py")
    result = unittest.TextTestRunner(stream=output, verbosity=2).run(suite)
    u0_passed = u0.returncode == 0 and u0_count == 21
    frozen = json.loads((folder / "test_results.json").read_bytes())["r1"]
    r1_passed = (result.wasSuccessful() and not result.skipped and result.testsRun == 26 and
                 sum(ASSERTIONS.values()) == 570 and ASSERTIONS == frozen["assertions_by_case"])
    evidence = {
        "status": "PASS" if u0_passed and r1_passed else "FAIL",
        "scope": "offline Python models only",
        "baseline": "82a840f1604f7be7b14341aec04d9a7107bad9b3",
        "python": sys.version.split()[0],
        "u0": {"status": "PASS" if u0_passed else "FAIL", "tests": u0_count,
               "passed_cases": re.findall(r"^test_(.+) \.\.\. ok$", u0_log, re.MULTILINE)},
        "r1_gate": {"tests": 26, "assertions": 570, "require_frozen_per_case": True},
        "r1": {"status": "PASS" if r1_passed else "FAIL", "tests": result.testsRun,
               "assertions": sum(ASSERTIONS.values()), "assertions_by_case": dict(sorted(ASSERTIONS.items()))},
        "hardware": "NOT_RUN",
    }
    if not (u0_passed and r1_passed):
        evidence["failure_log"] = u0_log + output.getvalue()
    print(json.dumps(evidence, indent=2))
    return 0 if u0_passed and r1_passed else 1


if __name__ == "__main__":
    sys.exit(main())
