"""比较器自测使用实际临时输入和结果文件，不只传入兼容布尔值。"""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from tir.compare import compare_cases
from tir.hashes import raw_sha256


def case(status, **kwargs):
    return dict(suite_id='one', profile='product', case_id=1, optimization='O2',
                status=status, assertion_count=None, assertion_count_kind='NOT_RECORDED',
                terminal_marker_seen=status == 'PASS', terminal_marker='RETURNED', **kwargs)


class ComparisonTests(unittest.TestCase):
    def setUp(self):
        scratch = Path(__file__).resolve().parents[3] / 'output/QspiMainlineR1/p1_compare_selftests'
        scratch.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=scratch)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.binding = {'test_source':'tests/case.c','assertion_sources':['tests/case.c'],
                        'expected_terminal_marker':'RETURNED'}
        self.proofs = {}
        for side in ('left','right'):
            root = self.root / side; root.mkdir()
            files = []
            for path,logical,role,data in [
                ('inputs/case.c','tests/case.c','TEST',b'assert(actual == expected);'),
                ('inputs/adapter.py','adapters/adapter.py','ADAPTER',b'explicit parameters'),
                ('inputs/tool.bin','tools/armcc.exe','TOOL',b'test fixture tool identity'),
                ('inputs/config.json','tests/config.json','CONFIG',b'{"optimization":"O2"}')]:
                p=root/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data)
                files.append({'path':path,'logical_path':logical,'role':role,'bytes':len(data),'sha256':raw_sha256(p)})
            spec={'suite_id':'one','profile':'product','case_id':1,'optimization':'O2','source_binding':self.binding}
            p=root/'inputs/binding.json';p.write_text(json.dumps({'schema_version':1,'files':files,'cases':[spec]}),encoding='utf-8')
            self.proofs[side]={'root':str(root),'manifest':{'artifact_ref':'inputs/binding.json','sha256':raw_sha256(p)}}

    def row(self, side, status, **kwargs):
        result=case(status,**kwargs);result['source_binding']=copy.deepcopy(self.binding)
        self.commit_result(side,result)
        return result

    def commit_result(self,side,row):
        root=self.root/side;p=root/'results/case.json';p.parent.mkdir(exist_ok=True)
        p.write_text(json.dumps({k:v for k,v in row.items() if k not in ('evidence_root','raw_artifact_refs')}),encoding='utf-8')
        row['evidence_root']=str(root)
        row['raw_artifact_refs']=[{'artifact_ref':'results/case.json','sha256':raw_sha256(p),'kind':'CASE_RESULT'}]

    def compare(self,a,b):
        return compare_cases(a,b,True,input_bindings=self.proofs)

    def test_baseline_fail_is_not_full_pass(self):
        r=self.compare([self.row('left','FAIL')],[self.row('right','FAIL')])
        self.assertEqual(r['result'],'EQUIVALENT_WITH_FAILURES')
        self.assertEqual(r['status'],'NOT_VERIFIED')

    def test_missing_is_incomplete(self):
        self.assertEqual(self.compare([self.row('left','PASS')],[])['status'],'BLOCKED')

    def test_both_compile_fail_not_pass(self):
        self.assertEqual(self.compare([self.row('left','NOT_RUN')],[self.row('right','NOT_RUN')])['status'],'BLOCKED')

    def test_input_mismatch_invalidates_equivalence(self):
        self.assertFalse(compare_cases([case('PASS')],[case('PASS')],False)['outcome_equivalence'])

    def test_duplicate_id_rejected(self):
        with self.assertRaises(ValueError):compare_cases([case('PASS'),case('PASS')],[],True)

    def test_real_bound_pass_and_failure_difference(self):
        self.assertEqual(self.compare([self.row('left','PASS')],[self.row('right','PASS')])['status'],'PASS')
        self.assertEqual(self.compare([self.row('left','FAIL',first_failure=1)],[self.row('right','FAIL',first_failure=2)])['status'],'NEEDS_FIX')

    def test_bool_only_can_never_full_pass(self):
        r=compare_cases([case('PASS')],[case('PASS')],True)
        self.assertEqual(r['status'],'BLOCKED');self.assertFalse(r['outcome_equivalence'])

    def test_changed_test_file_blocks(self):
        a,b=self.row('left','PASS'),self.row('right','PASS')
        (self.root/'right/inputs/case.c').write_bytes(b'weakened assertion')
        self.assertEqual(self.compare([a],[b])['status'],'BLOCKED')

    def test_missing_manifest_ref_blocks(self):
        a,b=self.row('left','PASS'),self.row('right','PASS')
        self.proofs['right']['manifest']['artifact_ref']='inputs/missing.json'
        self.assertEqual(self.compare([a],[b])['status'],'BLOCKED')

    def test_missing_raw_result_blocks(self):
        a,b=self.row('left','PASS'),self.row('right','PASS')
        (self.root/'right/results/case.json').unlink()
        self.assertEqual(self.compare([a],[b])['status'],'BLOCKED')

    def test_forged_pass_without_raw_update_blocks(self):
        a,b=self.row('left','FAIL'),self.row('right','FAIL')
        a['status']='PASS';b['status']='PASS';a['terminal_marker_seen']=b['terminal_marker_seen']=True
        self.assertEqual(self.compare([a],[b])['status'],'BLOCKED')

    def test_terminal_marker_is_required(self):
        a,b=self.row('left','PASS'),self.row('right','PASS')
        b['terminal_marker_seen']=False;self.commit_result('right',b)
        self.assertEqual(self.compare([a],[b])['status'],'BLOCKED')

    def test_assertion_count_kind_is_semantic(self):
        a,b=self.row('left','PASS'),self.row('right','PASS')
        a.update(assertion_count=1,assertion_count_kind='EXECUTED_COUNTER')
        b.update(assertion_count=1,assertion_count_kind='STATIC_SITES')
        self.commit_result('left',a);self.commit_result('right',b)
        self.assertEqual(self.compare([a],[b])['status'],'NEEDS_FIX')

    def test_source_binding_is_semantic(self):
        a,b=self.row('left','PASS'),self.row('right','PASS')
        b['source_binding']['assertion_sources']=[];self.commit_result('right',b)
        self.assertEqual(self.compare([a],[b])['status'],'BLOCKED')

    def test_result_path_escape_blocks(self):
        a,b=self.row('left','PASS'),self.row('right','PASS')
        b['raw_artifact_refs'][0]['artifact_ref']='../outside.json'
        self.assertEqual(self.compare([a],[b])['status'],'BLOCKED')

    def test_boolean_case_id_rejected(self):
        row=case('PASS');row['case_id']=True
        with self.assertRaises(ValueError):compare_cases([row],[],True)
