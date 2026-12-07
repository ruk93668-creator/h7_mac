"""独立子进程执行基础设施自测，逐例保留真实状态，不计造断言数。"""
import argparse
import json
from pathlib import Path
import unittest


class ObservedResult(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.rows = []

    def record(self, test, status, detail=None):
        self.rows.append({'case_id': test.id(), 'status': status, 'detail': detail,
                          'assertion_count': None, 'assertion_count_kind': 'NOT_RECORDED'})

    def addSuccess(self, test):
        super().addSuccess(test); self.record(test, 'PASS')

    def addFailure(self, test, err):
        super().addFailure(test, err); self.record(test, 'FAIL', self._exc_info_to_string(err, test))

    def addError(self, test, err):
        super().addError(test, err); self.record(test, 'ERROR', self._exc_info_to_string(err, test))

    def addSkip(self, test, reason):
        super().addSkip(test, reason); self.record(test, 'NOT_RUN', reason)

    def addExpectedFailure(self, test, err):
        super().addExpectedFailure(test, err); self.record(test, 'FAIL', self._exc_info_to_string(err, test))

    def addUnexpectedSuccess(self, test):
        super().addUnexpectedSuccess(test); self.record(test, 'FAIL', 'unexpected success')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--start', required=True, type=Path)
    args = parser.parse_args()
    suite = unittest.defaultTestLoader.discover(str(args.start))
    planned = suite.countTestCases()
    result = unittest.TextTestRunner(verbosity=2, resultclass=ObservedResult).run(suite)
    report = {'schema_version': 1, 'scope': 'INFRASTRUCTURE_SELF_TEST', 'planned': planned,
              'executed': result.testsRun, 'rows': result.rows,
              'summary': {s: sum(r['status'] == s for r in result.rows) for s in ('PASS', 'FAIL', 'ERROR', 'NOT_RUN')},
              'status': 'PASS' if result.wasSuccessful() and planned == result.testsRun and not result.skipped else 'NEEDS_FIX',
              'hardware': 'NOT_RUN'}
    with args.output.open('xb') as stream:
        stream.write((json.dumps(report, ensure_ascii=False, indent=2) + '\n').encode('utf-8'))
    return int(report['status'] != 'PASS')


if __name__ == '__main__':
    raise SystemExit(main())
