"""审计子集只导出元数据及原始双流，不携带声明的产品/工具原字节。"""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from tir.evidence import export_review,seal,verify,write_new
from tir.runner import Runner


class ReviewSubsetDeclarationTests(unittest.TestCase):
    def setUp(self):
        self.temporary=tempfile.TemporaryDirectory();self.addCleanup(self.temporary.cleanup)
        self.base=Path(self.temporary.name)
        self.runner=Runner.create(self.base/'runs',plan_digest='a'*64,run_id='export-source')
        self.root=self.runner.root

    def file(self,relative,data):
        path=self.root/relative;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data)
        return {'path':Path(relative).name,'sha256':hashlib.sha256(data).hexdigest(),'bytes':len(data)}

    def snapshot(self,directory,declaration,nested=False):
        row=self.file(directory+'/original.json',b'{"original_product_bytes":true}\n')
        snapshot={'schema_version':1,'root':str(self.root/directory),'input_set_id':'a'*64,'files':[row]}
        write_new(self.root/declaration,{'historical_snapshot':snapshot} if nested else snapshot)

    def finish(self):
        self.runner.close();return seal(self.root)

    def test_exp_01_dynamic_snapshot_json_excluded_manifest_retained(self):
        self.snapshot('inputs/shared-custom-name','inputs/shared-custom-name.snapshot.json')
        before=self.finish();destination=self.base/'review'
        result=export_review(self.root,destination,metadata_only=True)
        self.assertFalse((destination/'inputs/shared-custom-name/original.json').exists())
        self.assertTrue((destination/'inputs/shared-custom-name.snapshot.json').is_file())
        selection=json.loads((destination/'review_selection.json').read_bytes())
        self.assertEqual(selection['scope'],'TEXT_REVIEW_SUBSET_NOT_STANDALONE_SEAL')
        self.assertEqual(selection['full_run_manifest_sha256'],before['manifest_sha256'])
        self.assertEqual(result['scope'],selection['scope'])
        self.assertEqual(verify(self.root)['manifest_sha256'],before['manifest_sha256'])

    def test_exp_02_nested_prepare_declared_historical_snapshot_is_excluded(self):
        self.snapshot('inputs/cell/opaque-copy','inputs/cell/prepared.json',nested=True)
        self.finish();destination=self.base/'review'
        export_review(self.root,destination,metadata_only=True)
        self.assertFalse((destination/'inputs/cell/opaque-copy/original.json').exists())
        self.assertTrue((destination/'inputs/cell/prepared.json').exists())
        selection=json.loads((destination/'review_selection.json').read_bytes())
        self.assertEqual(selection['excluded_declared_snapshot_roots'][0]['root_relative'],'inputs/cell/opaque-copy')

    def test_exp_03_declared_runtime_package_json_is_not_metadata(self):
        data=b'{"package_source_bytes":true}\n';relative='inputs/odd-layout/vendor-package/direct_url.json'
        row=self.file(relative,data)
        write_new(self.root/'inputs/environment/manifest.json',{'runtime_id':'runtime-test','packages':[],
            'identity':{},'files':[{'artifact_ref':relative,'kind':'DISTRIBUTION_METADATA','sha256':row['sha256'],'bytes':row['bytes']}]})
        self.finish();destination=self.base/'review'
        export_review(self.root,destination,metadata_only=True)
        self.assertFalse((destination/relative).exists())
        self.assertTrue((destination/'inputs/environment/manifest.json').is_file())

    def test_exp_04_stdout_stderr_raw_bytes_preserved(self):
        streams={'stdout.bin':b'\xff\x00raw stdout\r\n','stderr.bin':b'\x80raw error\n'}
        for name,data in streams.items():self.file('processes/observed/'+name,data)
        write_new(self.root/'inputs/buildplans/config.json',{'compiler_flags':['-O2'],'scope':'METADATA'})
        self.finish();destination=self.base/'review'
        export_review(self.root,destination,metadata_only=True)
        for name,data in streams.items():self.assertEqual((destination/'processes/observed'/name).read_bytes(),data)
        self.assertTrue((destination/'inputs/buildplans/config.json').is_file())

    def test_exp_05_control_snapshots_outside_inputs_are_excluded(self):
        self.snapshot('trees/baseline','trees/baseline_tree.snapshot.json')
        self.snapshot('trees/candidate','trees/candidate_tree.snapshot.json')
        self.snapshot('opaque-driver','driver.snapshot.json')
        self.finish();destination=self.base/'review'
        export_review(self.root,destination,metadata_only=True)
        for directory in ['trees/baseline','trees/candidate','opaque-driver']:
            self.assertFalse((destination/directory/'original.json').exists())
        for declaration in ['trees/baseline_tree.snapshot.json','trees/candidate_tree.snapshot.json','driver.snapshot.json']:
            self.assertTrue((destination/declaration).is_file())
        selection=json.loads((destination/'review_selection.json').read_bytes())
        self.assertEqual(len(selection['excluded_declared_snapshot_roots']),3)

    def test_exp_06_original_control_logs_and_response_metadata_preserved(self):
        files={'legacy_output/usb/string.log':b'actual historical output\xff\n',
               'runs/old-profile/actual.log':b'FAIL original assertion\r\n',
               'compiler/captured.rsp':b'-O2 --cpu=Cortex-M7\n'}
        for relative,data in files.items():self.file(relative,data)
        self.snapshot('opaque-driver','driver.snapshot.json')
        self.file('opaque-driver/tool.log',b'not an execution log: frozen source input\n')
        self.finish();destination=self.base/'review'
        export_review(self.root,destination,metadata_only=True)
        for relative,data in files.items():self.assertEqual((destination/relative).read_bytes(),data)
        self.assertFalse((destination/'opaque-driver/tool.log').exists())


if __name__=='__main__':unittest.main()
