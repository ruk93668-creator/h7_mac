"""运行时原字节、实际导入根及篡改拒绝；真实文件与子进程检查。"""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

from tir.hashes import IntegrityError,structural_digest
from tir.runner import Runner
from tir.runtime_inputs import prepare_runtime,verify_runtime,worker_environment,comparison_files


class RuntimeInputsTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix="tir-runtime-test-")
        self.root=Path(self.temp.name);self.deps=self.root/"deps";self.deps.mkdir()
        package=self.deps/"elftools";package.mkdir();(package/"__init__.py").write_text("__version__='0.0'\n",encoding="utf-8")
        metadata=self.deps/"pyelftools-0.0.dist-info";metadata.mkdir();(metadata/"METADATA").write_text("Name: pyelftools\nVersion: 0.0\n",encoding="utf-8")
        self.runner=Runner.create(self.root/"runs",plan_digest=structural_digest("tir.runtime-test",{}))

    def tearDown(self):
        self.runner.close()
        for path in self.root.rglob("*"):
            if path.is_file():path.chmod(0o666)
        self.temp.cleanup()

    def prepare(self):return prepare_runtime(self.runner.root,[self.deps],packages=("elftools",))

    def test_original_and_copy_bytes_verified(self):
        ref=self.prepare()
        self.assertEqual(verify_runtime(ref)["status"],"PASS")
        rows=comparison_files(ref)
        self.assertTrue(any(r["logical_path"]=="tools/python/python.exe" for r in rows))
        self.assertTrue(any(r["logical_path"]=="tools/python-packages/elftools/__init__.py" for r in rows))
        self.assertTrue(all(r["role"]=="TOOL" for r in rows))
        (self.deps/"elftools/__init__.py").write_text("__version__='tampered'\n",encoding="utf-8")
        with self.assertRaises(IntegrityError):verify_runtime(ref)

    def test_injected_copy_bytecode_rejected(self):
        ref=self.prepare();cache=Path(ref["pythonpath"])/"elftools/__pycache__";cache.mkdir()
        (cache/"unknown.pyc").write_bytes(b"unbound")
        with self.assertRaises(IntegrityError):verify_runtime(ref)

    def test_new_original_file_rejected(self):
        ref=self.prepare();(self.deps/"elftools/new_module.py").write_text("value=1\n",encoding="utf-8")
        with self.assertRaises(IntegrityError):verify_runtime(ref)

    def _spawn(self,ref,path):
        attempt=self.runner.attempts.allocate("runtime",ref["runtime_id"],structural_digest("tir.runtime-test-build",{}),[],[],expected_units=[],expected_links={})
        source=Path(__file__).resolve().parents[1]
        return self.runner.processes.spawn([sys.executable,"-B","-c","import json;from tir.runtime_inputs import worker_attest;print(json.dumps(worker_attest()))"],self.root,
            attempt_id=attempt["attempt_id"],role="RUNTIME_ATTEST",timeout_ms=30000,
            environment={**worker_environment(ref),"PYTHONPATH":os.pathsep.join([str(source),str(path)])})

    def test_real_child_imports_only_frozen_root(self):
        ref=self.prepare();record=self._spawn(ref,ref["pythonpath"])
        self.assertEqual(record["status"],"SUCCEEDED")
        result=json.loads(Path(record["stdout_path"]).read_bytes())
        self.assertEqual(result["runtime_id"],ref["runtime_id"])
        self.assertTrue(all(Path(m["file"]).is_relative_to(Path(ref["pythonpath"])) for m in result["modules"]))

    def test_real_child_rejects_other_import_root(self):
        ref=self.prepare();record=self._spawn(ref,self.deps)
        self.assertNotEqual(record["exit_code"],0)
        self.assertIn("outside its declared package root",Path(record["stderr_path"]).read_text())
