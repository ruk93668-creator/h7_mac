"""源码与原 Receiver 回归共同运行，输出逐项结果。"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import unittest

os.environ["QT_MEDIA_BACKEND"] = "windows"
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[3]
HOST = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HOST), str(ROOT / "Tests/Ethernet/UdpVideo")]


class Results(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.records = []

    def addSuccess(self, test):
        super().addSuccess(test)
        self.records.append({"id": test.id(), "status": "PASS"})

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self.records.append({"id": test.id(), "status": "FAIL", "error": self._exc_info_to_string(err, test)})

    def addError(self, test, err):
        super().addError(test, err)
        self.records.append({"id": test.id(), "status": "ERROR", "error": self._exc_info_to_string(err, test)})


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    suite = unittest.TestSuite()
    suite.addTests(unittest.defaultTestLoader.discover(str(HOST / "tests"), pattern="test_*.py"))
    suite.addTests(unittest.defaultTestLoader.loadTestsFromName("test_udp_video_receiver"))
    result = unittest.TextTestRunner(verbosity=2, resultclass=Results).run(suite)
    receiver = ROOT / "Tests/Ethernet/UdpVideo/udp_video_receiver.py"
    original_test = receiver.with_name("test_udp_video_receiver.py")
    original_module = sys.modules["test_udp_video_receiver"]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps({"status": "PASS" if result.wasSuccessful() else "FAIL",
        "tests": result.testsRun, "results": result.records,
        "original_receiver_tests": sum(item["id"].startswith("test_udp_video_receiver.") for item in result.records),
        "original_receiver_checks": sum(original_module.ReceiverTests.assertions.values()),
        "receiver_sha256": hashlib.sha256(receiver.read_bytes()).hexdigest(),
        "original_test_sha256": hashlib.sha256(original_test.read_bytes()).hexdigest()},
        ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
