"""真实 ARMCC/ARMASM/链接/转换纵向链路和输入故障；不访问硬件。"""
import json
import os
from pathlib import Path
import sys
import unittest
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tir.attempts import AttemptStore
from tir.events import EventLog
from tir.process import ProcessManager
from tir.toolchain import ArmToolchain, ToolchainError, raw_hash
from tir.adapters.keil_capture import capture
from tir.adapters.keil_build import KeilRebuildAdapter
from tir.model import validate_record
from tir.runner import Runner
from tir.evidence import seal,verify,freeze_build_spec
from tir.planner import bind_build_plan
from tir.hashes import structural_digest
import xml.etree.ElementTree as ET


@unittest.skipUnless(Path('D:/32/ARM/ARMCC/Bin/armcc.exe').is_file(), 'ARMCC5 is required')
class RealToolchainTests(unittest.TestCase):
    def setUp(self):
        workspace = Path(os.environ.get('TIR_TEST_REPO', Path(__file__).resolve().parents[3])).resolve()
        self.root = workspace/'output/QspiMainlineR1/P1/toolchain-tests'/uuid.uuid4().hex
        self.root.mkdir(parents=True, exist_ok=False)
        self.log = EventLog(self.root/'journal/events.jsonl')
        self.attempts = AttemptStore(self.root, self.root.name, self.log)
        self.c = self.root/'sample.c'; self.c.write_text('extern int AsmValue(void);\nint Test_Entry(void) { return AsmValue(); }\n')
        self.s = self.root/'sample.s'; self.s.write_text(' AREA |.text|, CODE, READONLY\n THUMB\n EXPORT AsmValue\nAsmValue PROC\n MOVS r0,#7\n BX lr\n ENDP\n END\n')
        self.scatter = self.root/'test.sct';self.scatter.write_text('LR 0x08000000 0x100000 { ER 0x08000000 { .ANY (+RO) } RW 0x20000000 0x10000 { .ANY (+RW +ZI) } }\n')
        if self._testMethodName=='test_compile_failure_is_not_pass':self.c.write_text('not valid C ###\n')
        if self._testMethodName=='test_assembly_failure_is_not_pass':self.s.write_text(' INVALID INSTRUCTION\n END\n')
        if self._testMethodName=='test_runtime_library_provenance':self.c.write_text('double Test_Entry(double a,double b){return a/b;}\n')
        opt='O2' if self._testMethodName=='test_real_o2_propagation' else 'O0'
        self.cell='sample/'+opt;spec_ref='inputs/toolchain-buildspec.json'
        descriptors=[dict(unit_id=n,kind=k,source=dict(logical_path='tests/toolchain/'+p.name,sha256=raw_hash(p)),
            effective_config_digest=structural_digest('tir.test-tool-config',dict(kind=k,optimization=opt if k=='COMPILE' else 'NOT_APPLICABLE')))
            for n,k,p in [('c','COMPILE',self.c),('s','ASSEMBLE',self.s)]]
        units,links=bind_build_plan(descriptors,{'image':['c','s']},cell_id=self.cell,input_set_id='sample-input',target='sample',mode=opt,
            entry='Missing_Entry' if self._testMethodName=='test_link_failure_is_not_pass' else 'Test_Entry',scatter_digest=raw_hash(self.scatter),build_spec_ref=spec_ref)
        spec_digest=freeze_build_spec(self.root,spec_ref,dict(units=units,links=links))
        self.attempt = self.attempts.allocate(self.cell,'sample-input',spec_digest,['c','s'],['image'],
            build_spec_ref=spec_ref,expected_units=units,expected_links={'image':links[0]['ordered_unit_inputs']},expected_link_specs=links)
        self.manager = ProcessManager(self.root,self.log,self.attempts)
        self.context = dict(cell_id=self.cell,input_set_id='sample-input',attempt_id=self.attempt['attempt_id'],
                            expected_links={'image':links[0]['ordered_unit_inputs']})
        self.tools = ArmToolchain(self.manager,self.root,self.context)

    def tearDown(self):
        current=self.attempts.get(self.attempt['attempt_id'])
        if current['state'] not in {'SUCCEEDED','FAILED','BLOCKED','ABORTED','INVALID'}:
            self.attempts.transition(current['attempt_id'],'ABORTED','test ended; no implicit continuation')
        self.log.close()

    def producers(self,opt='O0'):
        c=self.tools.compile(self.c,self.root/'sample.o',['--cpu','Cortex-M7.fp.sp','--c99'],opt,'c')
        s=self.tools.assemble(self.s,self.root/'asm.o',['--cpu','Cortex-M7','--thumb'],'s')
        self.assertEqual(c['status'],'SUCCEEDED',c);self.assertEqual(s['status'],'SUCCEEDED',s)
        return c,s

    def test_real_compile_assemble_link_fromelf(self):
        identity=self.tools.identify();self.assertEqual(set(identity),{'armcc','armasm','armlink','fromelf'})
        c,s=self.producers()
        self.assertEqual(c['observed_optimization'],'-O0')
        self.assertEqual(s['observed_optimization'],'NOT_APPLICABLE')
        validate_record('compile_record',c);validate_record('assembly_record',s)
        linked=self.tools.link([c,s],self.root/'sample.axf',[],'image',self.scatter,'Test_Entry')
        self.assertEqual(linked['status'],'SUCCEEDED',linked)
        validate_record('link_record',linked)
        self.assertEqual([x['producer_record_id'] for x in linked['ordered_inputs']],[c['record_id'],s['record_id']])
        converted=self.tools.fromelf(self.root/'sample.axf',self.root/'sample.hex')
        self.assertEqual(converted['status'],'SUCCEEDED',converted)
        self.assertTrue((self.root/'sample.hex').read_text().rstrip().endswith(':00000001FF'))
        finished=self.attempts.finish(self.attempt['attempt_id'])
        self.assertEqual(finished['state'],'SUCCEEDED',finished)

    def test_real_o2_propagation(self):
        c,s=self.producers('O2');self.assertEqual(c['observed_optimization'],'-O2')
        self.assertIn('-O2',c['argv']);self.assertNotIn('-O0',c['argv'])

    def test_real_combined_hex_conversion(self):
        c,s=self.producers()
        linked=self.tools.link([c,s],self.root/'combined.axf',[],'image',self.scatter,'Test_Entry')
        self.assertEqual(linked['status'],'SUCCEEDED',linked)
        converted=self.tools.fromelf(self.root/'combined.axf',self.root/'combined.hex',combined=True)
        self.assertEqual(converted['status'],'SUCCEEDED',converted)
        self.assertIn('--i32combined',converted['argv'])
        self.assertTrue((self.root/'combined.hex').read_text().rstrip().endswith(':00000001FF'))
        self.assertEqual(self.attempts.finish(self.attempt['attempt_id'])['state'],'SUCCEEDED')

    def test_runtime_library_provenance(self):
        self.c.write_text('double Test_Entry(double a,double b){return a/b;}\n')
        c,s=self.producers()
        linked=self.tools.link([c,s],self.root/'runtime.axf',[],'image',self.scatter,'Test_Entry')
        self.assertEqual(linked['status'],'SUCCEEDED',linked)
        self.assertTrue(linked['resolved_libraries'])
        self.assertTrue(any(x['selected_members'] for x in linked['resolved_libraries']))
        for library in linked['resolved_libraries']:
            self.assertEqual(raw_hash(library['physical_path']),library['sha256'])
        validate_record('link_record',linked)

    def test_compile_failure_is_not_pass(self):
        self.c.write_text('not valid C ###\n')
        result=self.tools.compile(self.c,self.root/'bad.o',['--cpu','Cortex-M7.fp.sp','--c99'],'O0','c')
        self.assertEqual(result['status'],'ERROR');self.assertNotEqual(result['exit_code'],0)
        self.assertEqual(result['output_artifacts'],[])

    def test_assembly_failure_is_not_pass(self):
        self.s.write_text(' INVALID INSTRUCTION\n END\n')
        result=self.tools.assemble(self.s,self.root/'bad.o',['--cpu','Cortex-M7','--thumb'],'s')
        self.assertEqual(result['status'],'ERROR');self.assertNotEqual(result['exit_code'],0)

    def test_link_failure_is_not_pass(self):
        c,s=self.producers()
        result=self.tools.link([c,s],self.root/'bad.axf',[],'image',self.scatter,'Missing_Entry')
        self.assertEqual(result['status'],'ERROR');self.assertNotEqual(result['exit_code'],0)

    def test_tampered_object_rejected(self):
        c,s=self.producers();(self.root/'sample.o').write_bytes(b'changed')
        with self.assertRaisesRegex(ToolchainError,'bytes changed'):
            self.tools.link([c,s],self.root/'bad.axf',[],'image',self.scatter,'Test_Entry')

    def test_expected_link_mismatch_rejected(self):
        c,s=self.producers()
        with self.assertRaisesRegex(ToolchainError,'do not close'):
            self.tools.link([s,c],self.root/'bad.axf',[],'image',self.scatter,'Test_Entry')

    def test_cross_attempt_rejected(self):
        c,s=self.producers();c['attempt_id']='other'
        with self.assertRaisesRegex(ToolchainError,'another attempt'):
            self.tools.link([c,s],self.root/'bad.axf',[],'image',self.scatter,'Test_Entry')

    def test_expected_unit_missing_rejected(self):
        with self.assertRaisesRegex(ToolchainError,'absent'):
            self.tools.compile(self.c,self.root/'bad.o',[],'O0','missing')


@unittest.skipUnless(os.name=='nt' and sys.maxsize>2**32,'64-bit Windows process observation')
class CaptureTests(unittest.TestCase):
    def test_actual_nested_process_exit(self):
        workspace=Path(os.environ.get('TIR_TEST_REPO', Path(__file__).resolve().parents[3])).resolve()
        dest=workspace/'output/QspiMainlineR1/P1/capture-tests'/uuid.uuid4().hex
        command=[sys.executable,'-c','import subprocess,sys; subprocess.run([sys.executable,"-c","raise SystemExit(7)"]); raise SystemExit(0)']
        result=capture(command,workspace,dest,30)
        self.assertTrue(result['capture_complete'],result)
        self.assertTrue(any(r['exit_code']==7 for r in result['processes']))
        self.assertTrue(all(r.get('argv') and r.get('cwd') and r.get('executable_sha256') for r in result['processes']))

    def test_actual_process_instances_have_unique_capture_identity(self):
        workspace=Path(os.environ.get('TIR_TEST_REPO', Path(__file__).resolve().parents[3])).resolve()
        dest=workspace/'output/QspiMainlineR1/P1/capture-tests'/uuid.uuid4().hex
        command=[sys.executable,'-c','import subprocess,sys; [subprocess.run([sys.executable,"-c","raise SystemExit(0)",str(i)]) for i in range(24)]']
        result=capture(command,workspace,dest,90)
        self.assertTrue(result['capture_complete'],result)
        # Windows 可以另建真实 conhost；要求指定的 24 个子进程逐个存在，不能把宿主误计为测试子进程。
        native=[r for r in result['processes'] if r.get('argv',[])[1:3]==['-c','raise SystemExit(0)']]
        self.assertEqual(sorted(int(r['argv'][3]) for r in native),list(range(24)))
        self.assertTrue(all(r['pid']==result['root_pid'] or r in native or Path(r['executable_path']).name.lower()=='conhost.exe' for r in result['processes']))
        self.assertEqual(len({r['capture_id'] for r in result['processes']}),len(result['processes']))
        root=next(r for r in result['processes'] if r['pid']==result['root_pid'])
        self.assertTrue(all(r['parent_capture_id']==root['capture_id'] for r in result['processes'] if r is not root))
        streams=[p for r in result['processes'] for p in r.get('raw_streams',{}).values()]
        self.assertEqual(len(streams),len(set(streams)))


@unittest.skipUnless(Path('D:/32/UV4/UV4.exe').is_file(),'Keil UV4 required')
class KeilActualTests(unittest.TestCase):
    def test_actual_keil_rebuild(self):
        workspace=Path(os.environ.get('TIR_TEST_REPO', Path(__file__).resolve().parents[3])).resolve()
        runner=Runner.create(workspace/'output/QspiMainlineR1/P1/keil-minimal',plan_digest=raw_hash(__file__))
        root=runner.root
        tree=root/'inputs/product';mdk=tree/'MDK-ARM';mdk.mkdir(parents=True)
        document=ET.parse(workspace/'MDK-ARM/h7_mac.uvprojx').getroot()
        targets=document.find('Targets');selected=targets.find('Target')
        for target in list(targets):
            if target is not selected:targets.remove(target)
        selected.find('TargetName').text='Fixture_CM4'
        groups=selected.find('Groups');groups.clear();group=ET.SubElement(groups,'Group')
        ET.SubElement(group,'GroupName').text='Fixture';files=ET.SubElement(group,'Files')
        for name,kind in [('sample.c','1'),('sample.s','2')]:
            file=ET.SubElement(files,'File');ET.SubElement(file,'FileName').text=name
            ET.SubElement(file,'FileType').text=kind;ET.SubElement(file,'FilePath').text='..\\'+name
        common=selected.find('./TargetOption/TargetCommonOption')
        common.find('OutputDirectory').text='Objects\\';common.find('OutputName').text='fixture'
        linker=selected.find('.//LDads');linker.find('ScatterFile').text='.\\test.sct';linker.find('Misc').text='--entry=Test_Entry'
        for tag in ('IncludePath','Define','MiscControls'):
            node=selected.find('.//Cads/VariousControls/'+tag)
            if node is not None:node.text=''
        (tree/'sample.c').write_text('extern int AsmValue(void);\nint Test_Entry(void){return AsmValue();}\n')
        if self._testMethodName=='test_actual_keil_inline_assembly_rebuild':
            (tree/'sample.c').write_text('extern int AsmValue(void);\n__asm int EmbeddedValue(void)\n{\n MOVS r0,#3\n BX lr\n}\nint Test_Entry(void){return EmbeddedValue()+AsmValue();}\n')
        if self._testMethodName=='test_actual_keil_runtime_library_rebuild':
            (tree/'sample.c').write_text('extern int AsmValue(void);\nint Test_Entry(double a,double b){return AsmValue()+(int)(a/b);}\n')
        (tree/'sample.s').write_text(' AREA |.text|, CODE, READONLY\n THUMB\n EXPORT AsmValue\nAsmValue PROC\n MOVS r0,#7\n BX lr\n ENDP\n END\n')
        (mdk/'test.sct').write_text('LR 0x08000000 0x100000 { ER 0x08000000 { .ANY (+RO) } RW 0x20000000 0x10000 { .ANY (+RW +ZI) } }\n')
        ET.ElementTree(document).write(mdk/'h7_mac.uvprojx',encoding='utf-8',xml_declaration=True)
        rte=mdk/'RTE/_Fixture_CM4';rte.mkdir(parents=True)
        template=(workspace/'MDK-ARM/RTE/_h7_mac_CM4/RTE_Components.h').read_bytes()
        (rte/'RTE_Components.h').write_bytes(template.replace(b'h7_mac_CM4',b'Fixture_CM4'))
        prepared=KeilRebuildAdapter.prepare(tree,'Fixture_CM4','CM4')
        units,links=bind_build_plan(prepared['expected_units'],{prepared['expected_link_id']:prepared['expected_input_units']},
            cell_id='keil/CM4',input_set_id='fixture',target='Fixture_CM4',mode='CM4',entry='Test_Entry',
            scatter_digest=raw_hash(mdk/'test.sct'),build_spec_ref='inputs/keil-fixture-plan.json')
        prepared['expected_units']=units;prepared['expected_links']=links
        spec_ref='inputs/keil-fixture-plan.json'
        spec_digest=freeze_build_spec(root,spec_ref,dict(units=units,links=links,prepared=prepared))
        with runner:
            log=runner.log;store=runner.attempts
            attempt=store.allocate('keil/CM4','fixture',spec_digest,[u['unit_id'] for u in prepared['expected_units']],
                [prepared['expected_link_id']],expected_units=prepared['expected_units'],
                expected_links={prepared['expected_link_id']:links[0]['ordered_unit_inputs']},expected_link_specs=links,build_spec_ref=spec_ref)
            context=dict(cell_id='keil/CM4',input_set_id='fixture',attempt_id=attempt['attempt_id'])
            manager=runner.processes;adapter=KeilRebuildAdapter(manager,root,context)
            result=adapter.rebuild(prepared,timeout_ms=180000)
            validate_record('keil_build_record',result)
            for path in (root/'records/tools').glob('*.json'):
                record=json.loads(path.read_text(encoding='utf-8'))
                schema={'COMPILE':'compile_record','ASSEMBLE':'assembly_record','LINK':'link_record'}.get(record['kind'])
                if schema:validate_record(schema,record)
            self.assertTrue(result['actual_command_capture_complete'],result['issues'])
            self.assertEqual(result['status'],'SUCCEEDED',result['issues'])
            self.assertEqual(len(result['observed_compile_record_ids']),1)
            self.assertEqual(len(result['assembly_record_refs']),1)
            self.assertEqual(len(result['link_record_ids']),1)
            if self._testMethodName=='test_actual_keil_runtime_library_rebuild':
                records=[json.loads(p.read_text(encoding='utf-8')) for p in (root/'records/tools').glob('*.json')]
                linked=next(r for r in records if r['kind']=='LINK')
                self.assertTrue(linked['resolved_libraries'])
                self.assertTrue(any(r['selected_members'] for r in linked['resolved_libraries']))
                for library in linked['resolved_libraries']:
                    self.assertEqual(raw_hash(root/library['artifact_ref']),library['sha256'])
            if self._testMethodName=='test_actual_keil_inline_assembly_rebuild':
                records=[json.loads(p.read_text(encoding='utf-8')) for p in (root/'records/tools').glob('*.json')]
                helpers=[r for r in records if r['kind']=='COMPILER_INTERNAL']
                self.assertEqual({r['operation'] for r in helpers},{'GENERATED_ASSEMBLY','PARTIAL_LINK'})
                self.assertTrue(all(r['ordered_inputs'] and r['output_artifacts'] and r['exit_code']==0 for r in helpers))
                parent=next(r for r in records if r['kind']=='COMPILE')
                self.assertEqual(set(parent['compiler_internal_record_ids']),{r['record_id'] for r in helpers})
                self.assertEqual(parent['completed_object_observation']['sha256'],parent['output_artifacts'][0]['sha256'])
                for helper in helpers:
                    for artifact in helper['ordered_inputs']+helper['output_artifacts']:
                        self.assertEqual(raw_hash(root/artifact['artifact_ref']),artifact['sha256'])
            closure=store.finish(attempt['attempt_id'])
            self.assertEqual(closure['state'],'SUCCEEDED',closure)
        sealed=seal(root)
        self.assertEqual(sealed['status'],'PASS',sealed)
        self.assertEqual(verify(root),sealed)

    def test_actual_keil_inline_assembly_rebuild(self):
        self.test_actual_keil_rebuild()

    def test_actual_keil_runtime_library_rebuild(self):
        self.test_actual_keil_rebuild()


if __name__=='__main__':unittest.main()
