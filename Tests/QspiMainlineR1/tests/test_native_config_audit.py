"""新增独立配置闭合测试；同优化等级不代表同一实际编译配置。"""
import copy
import unittest

from tir.hashes import structural_digest
from tir.native_config_audit import audit_unit


class NativeConfigurationClosureTests(unittest.TestCase):
    def fixture(self,kind):
        logical=["--cpu","Cortex-M7","--c99","-I","product/inc","-DVALUE=4"]
        flags=["--cpu","Cortex-M7","--c99","-I","C:/f/product/inc","-DVALUE=4"]
        source="C:/f/product/CM7/a.c";input_id="i"*64;cell={"mock":"qspi/q11/candidate/O0","hal":"qspi-hal/q11/candidate/O0",
            "v3":"v3/product/main/O0","history":"history-dcmi/original/main/O0","usb":"usb-core/current-layout/main/O0"}[kind]
        binding={"path":"CM7/a.c","sha256":"a"*64}
        configuration={"optimization":"O0","logical_flags":logical}
        prepared={"configuration":configuration,"input_set_id":input_id,"product_snapshot":{"root":"C:/f/product"},"flags":flags}
        spec={"configuration":configuration}
        if kind=="mock":
            prepared["source"]="original.c";domain="tir.qspi-unit-config"
            identity=structural_digest("tir.qspi-unit",{"cell_id":cell,"source":prepared["source"],"configuration":configuration})
            payload={"flags":logical,"optimization":"O0"}
        elif kind=="hal":
            configuration["sources"]=[binding];prepared["sources"]=[source];domain="tir.qspi-hal-compile-config"
            identity=structural_digest("tir.qspi-hal-unit",{"cell_id":cell,"source":binding,"config":configuration})
            payload={"flags":logical,"optimization":"O0"}
        elif kind=="v3":
            configuration.update(sources=[binding],flags=logical,per_source={"product/CM7/a.c":["-DLOCAL=1"]})
            prepared.update(sources=[source],product_root="C:/f/product",per_source_flags={source:["-DLOCAL=1"]})
            domain="tir.v3-compile-config";identity=structural_digest("tir.v3-unit",{"cell_id":cell,"source":binding,"configuration":configuration})
            payload={"optimization":"O0","flags":logical,"file_flags":["-DLOCAL=1"]};flags=[*flags,"-DLOCAL=1"]
        elif kind=="history":
            prepared["generated_root"]="C:/f/generated";domain="tir.history-unit-config"
            spec["original_pipeline"]={"sources":[source],"flags":flags}
            identity=structural_digest("tir.history-unit",{"cell_id":cell,"source":"product/CM7/a.c","purpose":"primary","input_set_id":input_id})
            payload={"flags":logical,"optimization":"O0"}
        else:
            spec["original_pipeline"]={"sources":[source],"logical_sources":["product/CM7/a.c"],"flags":flags}
            domain="tir.usb-unit-config";identity=structural_digest("tir.usb-unit",{"cell_id":cell,"source":"product/CM7/a.c","input_set_id":input_id})
            payload={"flags":logical,"optimization":"O0"}
        unit={"unit_id":identity,"effective_config_digest":structural_digest(domain,payload),
              "source":{"logical_path":"product/"+"a"*64+"/a.c","sha256":"a"*64}}
        argv=["C:/tools/armcc.exe",*flags,"-O0","--depend=C:/out/a.o.d","-c",source,"-o","C:/out/a.o"]
        record={"record_id":"compile","cell_id":cell,"attempt_id":"a"*64,"input_set_id":input_id,"expected_unit_id":identity,
                "argv":argv,"argv_raw":argv,"compiler_sha256":"b"*64,"translation_unit":{**unit["source"],"physical_path":source},
                "validation_status":"VALID","status":"SUCCEEDED","output_artifacts":[{"role":"object","physical_path":"C:/out/a.o"}]}
        process={"argv":argv,"cell_id":cell,"attempt_id":"a"*64,"input_set_id":input_id,"executable_sha256":"b"*64,
                 "role":"COMPILE","pid":101,"validation_status":"VALID"}
        return [spec,prepared,unit,record,process]

    def audit(self,values):return audit_unit(*values,prepared_file="C:/f/prepared.json")

    def test_cfg_01_all_five_native_domains_are_independently_closed(self):
        for kind in ("mock","hal","v3","history","usb"):
            with self.subTest(kind=kind):self.assertEqual(self.audit(self.fixture(kind))["status"],"PASS")

    def test_cfg_02_same_optimization_with_changed_define_is_rejected(self):
        values=self.fixture("mock");argv=values[3]["argv"].copy();argv[argv.index("-DVALUE=4")]="-DVALUE=9"
        values[3]["argv"]=values[3]["argv_raw"]=values[4]["argv"]=argv
        self.assertEqual(self.audit(values)["status"],"NEEDS_FIX")

    def test_cfg_03_digest_from_other_namespace_is_rejected(self):
        values=self.fixture("hal");values[2]["effective_config_digest"]=structural_digest("tir.wrong-domain",{"flags":values[0]["configuration"]["logical_flags"],"optimization":"O0"})
        self.assertEqual(self.audit(values)["status"],"NEEDS_FIX")

    def test_cfg_04_v3_file_override_cannot_be_dropped(self):
        values=self.fixture("v3");argv=[arg for arg in values[3]["argv"] if arg!="-DLOCAL=1"]
        values[3]["argv"]=values[3]["argv_raw"]=values[4]["argv"]=argv
        self.assertEqual(self.audit(values)["status"],"NEEDS_FIX")

    def test_cfg_05_wrong_process_or_source_mapping_is_rejected(self):
        values=self.fixture("usb");values[4]["input_set_id"]="another"
        self.assertEqual(self.audit(values)["status"],"NEEDS_FIX")

    def test_cfg_06_unimplemented_mapping_never_becomes_pass(self):
        values=self.fixture("mock");values[3]["cell_id"]=values[4]["cell_id"]="unknown/adapter"
        self.assertEqual(self.audit(values)["status"],"NOT_VERIFIED")

    def test_cfg_07_unique_actual_source_filters_unrelated_bindings_without_changing_uid(self):
        values=self.fixture('v3');spec,prepared,unit,record,process=values
        configuration=spec['configuration'];binding=configuration['sources'][0]
        configuration['sources'].insert(0,{'path':'CM7/unrelated.c','sha256':'c'*64})
        prepared['sources'].insert(0,'C:/f/product/CM7/unrelated.c')
        identity=structural_digest('tir.v3-unit',{'cell_id':record['cell_id'],'source':binding,'configuration':configuration})
        unit['unit_id']=record['expected_unit_id']=identity
        result=self.audit(values)
        self.assertEqual(result['status'],'PASS')
        self.assertEqual(result['recomputed_unit_id'],identity)

    def test_cfg_08_source_cannot_borrow_another_units_full_uid(self):
        values=self.fixture('v3');spec,prepared,unit,record,process=values
        configuration=spec['configuration'];binding=configuration['sources'][0]
        configuration['sources'].append({'path':'CM7/other.c','sha256':'c'*64})
        prepared['sources'].append('C:/f/product/CM7/other.c')
        identity=structural_digest('tir.v3-unit',{'cell_id':record['cell_id'],'source':binding,'configuration':configuration})
        unit['unit_id']=record['expected_unit_id']=identity
        argv=record['argv'].copy();argv[-3]='C:/f/product/CM7/other.c'
        record['argv']=record['argv_raw']=process['argv']=argv
        record['translation_unit']['physical_path']=argv[-3]
        self.assertEqual(self.audit(values)['status'],'NEEDS_FIX')

    def test_cfg_09_ambiguous_actual_source_binding_is_rejected(self):
        values=self.fixture('hal');configuration=values[0]['configuration']
        configuration['sources'].append(copy.deepcopy(configuration['sources'][0]))
        values[1]['sources'].append(values[1]['sources'][0])
        self.assertEqual(self.audit(values)['status'],'NEEDS_FIX')


if __name__=="__main__":unittest.main()
