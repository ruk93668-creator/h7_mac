"""新 V3 证据发布契约：真实字节绑定，不需要编译或运行原固件。"""
import copy
import hashlib
from pathlib import Path
import tempfile
import unittest

from tir.adapters.v3_product import _bound_case_specs
from tir.hashes import IntegrityError
from tir.model import CaseSpec,validate_record


class V3PublicationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.source=self.root/"Tests/original.c"
        self.source.parent.mkdir();self.source.write_bytes(b"int original_assertion(void) { return 0; }\n")
        digest=hashlib.sha256(self.source.read_bytes()).hexdigest()
        spec=CaseSpec("V3-PUBLICATION","native-1","Original assertion","a"*40,"Tests/original.c",1,
            assertion_sources=[{"path":"Tests/original.c","revision":"a"*40,"sha256":digest}]).to_dict()
        self.prepared={"product_snapshot":{"root":str(self.root)},"cases":[{"native_id":1,"case_spec":spec}]}
        root=self.root
        class Binder:
            def _bind(self,path,role):
                data=path.read_bytes();sha=hashlib.sha256(data).hexdigest();relative="evidence/"+sha
                target=root/relative;target.parent.mkdir(exist_ok=True);target.write_bytes(data)
                return {"artifact_ref":relative,"sha256":sha,"bytes":len(data)}
        self.binder=Binder()

    def test_v3pub_01_actual_source_becomes_bound_artifact(self):
        original=copy.deepcopy(self.prepared)
        published=_bound_case_specs(self.prepared,self.binder)[1]
        validate_record("case_spec",published)
        reference=published["assertion_sources"][0]
        self.assertEqual((self.root/reference["artifact_ref"]).read_bytes(),self.source.read_bytes())
        self.assertEqual(reference["sha256"],hashlib.sha256(self.source.read_bytes()).hexdigest())
        self.assertEqual(self.prepared,original)
        self.assertNotIn("path",reference)
        self.assertEqual(reference["source_path"],"Tests/original.c")

    def test_v3pub_02_changed_assertion_is_rejected_before_publication(self):
        self.source.write_bytes(b"altered assertion")
        with self.assertRaises(IntegrityError):_bound_case_specs(self.prepared,self.binder)


if __name__=="__main__":unittest.main()
