"""Run the fixed R1 gate, supplementary R1.1 tests and optional H4 recheck."""
import argparse
from hashlib import sha256
import io
import json
from pathlib import Path
import subprocess
import sys
import unittest


def audit_profile(root, u0, tshark):
    from audit_h4 import CAPTURE_SHA256, PCAP, parts, tcp_body
    from jpeg_capacity import admit_jpeg

    pcap = root / PCAP
    if sha256(pcap.read_bytes()).hexdigest() != CAPTURE_SHA256:
        raise ValueError("H4 PCAP SHA-256 changed")
    frozen = json.loads((u0 / "h4_100_frames.json").read_bytes())["frame_records"]
    digests, sizes = [], []
    for seq, jpeg, _crc in parts(tcp_body(tshark, pcap)):
        extent = admit_jpeg(jpeg, h4=True)
        digest = sha256(jpeg).hexdigest()
        if frozen[seq - 1]["sha256"] != digest:
            raise ValueError(f"H4 frame {seq} differs")
        digests.append(digest)
        sizes.append(extent.scan_bytes)
    if len(digests) != 100:
        raise ValueError("expected 100 Profile 1 JPEGs")
    return {"status": "PASS", "frames": len(digests), "scan_bytes_min": min(sizes),
            "scan_bytes_max": max(sizes), "pcap_sha256": CAPTURE_SHA256,
            "frame_sha256_in_order": digests}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tshark", type=Path, help="recheck all 100 frames from archived H4 PCAPNG")
    args = parser.parse_args()
    folder = Path(__file__).resolve().parent
    u0 = folder.parent
    r1 = u0 / "R1"
    sys.path[:0] = [str(r1), str(u0)]
    from test_r1 import ASSERTIONS

    legacy = subprocess.run([sys.executable, "-B", str(r1 / "run_r1.py")],
                            capture_output=True, text=True, check=False)
    reports = json.loads(legacy.stdout)
    log = io.StringIO()
    suite = unittest.defaultTestLoader.discover(str(folder), pattern="test_r11.py")
    result = unittest.TextTestRunner(stream=log, verbosity=2).run(suite)
    supplemental = result.wasSuccessful() and not result.skipped and result.testsRun > 0
    profile = {"status": "NOT_RUN"}
    if args.tshark:
        try:
            profile = audit_profile(folder.parents[3], u0, args.tshark)
        except (OSError, ValueError, subprocess.CalledProcessError) as error:
            profile = {"status": "FAIL", "reason": str(error)}
    passed = legacy.returncode == 0 and supplemental and profile["status"] != "FAIL"
    evidence = {"status": "PASS" if passed else "FAIL",
                "baseline": "37f0e40cdcbe531518c2ecb03bed63f532904af7",
                "u0": reports["u0"], "r1": reports["r1"], "r1_gate": reports["r1_gate"],
                "r11": {"status": "PASS" if supplemental else "FAIL", "tests": result.testsRun,
                        "assertions": sum(ASSERTIONS.values()),
                        "assertions_by_case": dict(sorted(ASSERTIONS.items()))},
                "historical_h4_profile1": profile, "new_hardware": "NOT_RUN"}
    if not passed:
        evidence["failure_log"] = reports.get("failure_log", "") + log.getvalue()
    print(json.dumps(evidence, indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
