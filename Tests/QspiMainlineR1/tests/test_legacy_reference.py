"""旧对照静默观察器保持原始返回值，并拒绝未声明的包来源。"""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

from tir.hashes import structural_digest
from tir.runner import Runner
from tir.runtime_inputs import prepare_runtime,worker_environment


class LegacyObserverTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='tir-reference-observer-')
        self.root=Path(self.temp.name)
        self.deps=self.root/'deps';(self.deps/'elftools').mkdir(parents=True)
        (self.deps/'elftools/__init__.py').write_bytes(b"__version__='0.0'\n")
        meta=self.deps/'pyelftools-0.0.dist-info';meta.mkdir()
        (meta/'METADATA').write_bytes(b'Name: pyelftools\nVersion: 0.0\n')
        self.runner=Runner.create(self.root/'runs',plan_digest=structural_digest('tir.reference-test',{}))
        self.ref=prepare_runtime(self.runner.root,[self.deps],packages=('elftools',))
        self.bootstrap=self.root/'bootstrap';self.bootstrap.mkdir()
        source=Path(__file__).resolve().parents[1]/'tir/legacy_sitecustomize.py'
        (self.bootstrap/'sitecustomize.py').write_bytes(source.read_bytes())
        self.audit=self.root/'audit';self.audit.mkdir()

    def tearDown(self):
        self.runner.close()
        for p in self.root.rglob('*'):
            if p.is_file():p.chmod(0o666)
        self.temp.cleanup()

    def run_child(self,name,code,*,observe,declared=True):
        a=self.runner.attempts.allocate(name,self.ref['runtime_id'],structural_digest('tir.reference-test-build',{}))
        paths=[self.ref['pythonpath'] if declared else str(self.deps)]
        env={**worker_environment(self.ref),'PYTHONIOENCODING':'utf-8'}
        if observe:
            paths.insert(0,str(self.bootstrap));env['TIR_LEGACY_IMPORT_AUDIT']=str(self.audit)
        env['PYTHONPATH']=os.pathsep.join(paths)
        return self.runner.processes.spawn([sys.executable,'-B','-c',code],self.root,attempt_id=a['attempt_id'],
            role='LEGACY_OBSERVER_TEST',timeout_ms=30000,environment=env)

    def test_output_and_nonzero_exit_are_unchanged(self):
        code="import elftools;print(elftools.__version__);raise SystemExit(7)"
        a=self.run_child('control',code,observe=False)
        b=self.run_child('observed',code,observe=True)
        self.assertEqual((a['exit_code'],b['exit_code']),(7,7))
        for key in ('stdout_path','stderr_path'):
            self.assertEqual(Path(a[key]).read_bytes(),Path(b[key]).read_bytes())
        rows=[json.loads(p.read_bytes()) for p in self.audit.glob('*.json')]
        self.assertEqual(len(rows),1);self.assertEqual(rows[0]['status'],'PASS')
        self.assertTrue(any(m['module']=='elftools' for m in rows[0]['modules']))

    def test_undeclared_import_is_reported_without_rewriting_exit(self):
        p=self.run_child('wrong-root',"import elftools;print('unchanged')",observe=True,declared=False)
        self.assertEqual(p['exit_code'],0)
        self.assertEqual(Path(p['stdout_path']).read_bytes().strip(),b'unchanged')
        rows=[json.loads(p.read_bytes()) for p in self.audit.glob('*.json')]
        self.assertEqual(len(rows),1);self.assertEqual(rows[0]['status'],'INVALID')
        self.assertTrue(any('undeclared' in e for e in rows[0]['errors']))
