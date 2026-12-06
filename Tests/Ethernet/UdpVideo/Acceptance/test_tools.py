"""Offline positive/negative checks for acceptance project and first-frame tools."""
from copy import deepcopy
from io import BytesIO
import argparse
import json
from pathlib import Path
import sys
import unittest
import xml.etree.ElementTree as ET
import zlib
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path.insert(0, str(HERE))
from audit_project import CREATOR_MACRO, PRODUCTION_UNIT, TARGET_NAME, audit_project, effective_units
from prepare_acceptance import derive_project
from acceptance_peer import validate_first_frame, Receiver
from udp_video_receiver import CompletedFrame, FrameInfo, HEADER, MAGIC, VERSION

class CountedCase(unittest.TestCase):
    checks = 0

    def assertEqual(self, *args, **kwargs):
        type(self).checks += 1
        return super().assertEqual(*args, **kwargs)

    def assertTrue(self, *args, **kwargs):
        type(self).checks += 1
        return super().assertTrue(*args, **kwargs)

    def assertFalse(self, *args, **kwargs):
        type(self).checks += 1
        return super().assertFalse(*args, **kwargs)

    def assertRaises(self, *args, **kwargs):
        type(self).checks += 1
        return super().assertRaises(*args, **kwargs)

class ProjectTests(CountedCase):

    def setUp(self):
        self.original = ET.parse(ROOT / 'MDK-ARM/h7_mac.uvprojx')
        self.acceptance = derive_project(self.original)

    def target(self):
        return self.acceptance.getroot().find('./Targets/Target')

    def creator(self):
        return next((file for file in self.target().findall('./Groups/Group/Files/File') if file.findtext('FilePath', '').replace('\\', '/') == PRODUCTION_UNIT))

    def rejected(self):
        with self.assertRaises(ValueError):
            audit_project(self.original, self.acceptance)

    def test_positive_original_is_immutable_and_only_creator_macro_is_local(self):
        before = ET.tostring(self.original.getroot())
        result = audit_project(self.original, self.acceptance)
        self.assertEqual(ET.tostring(self.original.getroot()), before)
        self.assertEqual(self.target().findtext('TargetName'), TARGET_NAME)
        defined = [unit for unit in effective_units(self.target()) if CREATOR_MACRO in unit['defines']]
        self.assertEqual(len(defined), 1)
        self.assertEqual(defined[0]['file'], PRODUCTION_UNIT)
        self.assertEqual(result['status'], 'PASS')

    def test_creator_macro_removed_is_rejected(self):
        self.creator().find('.//Define').text = ''
        self.rejected()

    def test_creator_macro_at_target_is_rejected(self):
        node = self.target().find('./TargetOption/TargetArmAds/Cads/VariousControls/Define')
        node.text += ',' + CREATOR_MACRO
        self.rejected()

    def test_changed_original_target_compiler_is_rejected(self):
        self.target().find('./TargetOption/TargetArmAds/ArmAdsMisc/AdsCpuType').text = 'Cortex-M4'
        self.rejected()

    def test_changed_original_group_define_is_rejected(self):
        group = next((group for group in self.target().findall('./Groups/Group') if group.find('./GroupOption/GroupArmAds/Cads/VariousControls/Define') is not None))
        group.find('./GroupOption/GroupArmAds/Cads/VariousControls/Define').text = 'GLOBAL_BAD=1'
        self.rejected()

    def test_changed_original_group_disabled_is_rejected(self):
        group = next((group for group in self.target().findall('./Groups/Group') if group.find('GroupOption') is None))
        option = ET.SubElement(group, 'GroupOption')
        common = ET.SubElement(option, 'CommonProperty')
        ET.SubElement(common, 'IncludeInBuild').text = '0'
        self.rejected()

    def test_creator_disabled_is_rejected(self):
        self.creator().find('./FileOption/CommonProperty/IncludeInBuild').text = '0'
        self.rejected()

    def test_creator_cpp_override_is_rejected(self):
        self.creator().find('./FileOption/CommonProperty/UseCPPCompiler').text = '1'
        self.rejected()

    def test_duplicate_creator_source_is_rejected(self):
        parent = next((files for files in self.target().findall('./Groups/Group/Files') if self.creator() in list(files)))
        parent.append(deepcopy(self.creator()))
        self.rejected()

    def test_test_source_disabled_is_rejected(self):
        test_group = self.target().findall('./Groups/Group')[-1]
        option = ET.SubElement(test_group.find('./Files/File'), 'FileOption')
        common = ET.SubElement(option, 'CommonProperty')
        ET.SubElement(common, 'IncludeInBuild').text = '0'
        self.rejected()

    def test_old_cm4_download_hook_is_rejected(self):
        self.target().find('./TargetOption/Utilities/Flash4').text = 'program_cm4.ini'
        self.rejected()

    def test_empty_enabled_user_command_is_rejected(self):
        self.target().find('./TargetOption/TargetCommonOption/AfterMake/RunUserProg2').text = '1'
        self.rejected()

    def test_production_output_directory_is_rejected(self):
        self.target().find('./TargetOption/TargetCommonOption/OutputDirectory').text = 'h7_mac_CM7\\'
        self.rejected()

    def test_original_rte_target_association_is_rejected(self):
        self.acceptance.getroot().find('./RTE/components/component/targetInfos/targetInfo').set('name', 'h7_mac_CM7')
        self.rejected()

    def test_second_target_is_rejected(self):
        self.acceptance.getroot().find('Targets').append(deepcopy(self.target()))
        self.rejected()

    def test_file_inheritance_sentinels_and_parent_disabling(self):
        target = ET.fromstring('\n<Target><TargetName>example</TargetName><TargetOption><TargetArmAds><Cads><VariousControls><Define>A=1</Define><IncludePath>target</IncludePath></VariousControls></Cads></TargetArmAds></TargetOption>\n<Groups><Group><GroupName>group</GroupName><GroupOption><CommonProperty><IncludeInBuild>0</IncludeInBuild></CommonProperty><GroupArmAds><Cads><VariousControls><Define>B=2</Define><IncludePath>group</IncludePath></VariousControls></Cads></GroupArmAds></GroupOption>\n<Files><File><FilePath>sample.c</FilePath><FileType>1</FileType><FileOption><CommonProperty><IncludeInBuild>2</IncludeInBuild></CommonProperty><FileArmAds><Cads><VariousControls><Define>C=3</Define><IncludePath>file</IncludePath></VariousControls></Cads></FileArmAds></FileOption></File></Files></Group></Groups></Target>')
        unit = effective_units(target)[0]
        self.assertFalse(unit['enabled'])
        self.assertEqual(unit['defines'], ['A=1', 'B=2', 'C=3'])
        self.assertEqual(unit['include_paths'], ['target', 'group', 'file'])
        target.find('.//GroupOption/CommonProperty/IncludeInBuild').text = '2'
        self.assertTrue(effective_units(target)[0]['enabled'])

class FirstFrameTests(CountedCase):

    @staticmethod
    def jpeg(width=320, height=240):
        from PIL import Image
        output = BytesIO()
        Image.new('RGB', (width, height), (32, 97, 159)).save(output, format='JPEG', quality=85, subsampling=2)
        return output.getvalue()

    @staticmethod
    def frame(data, crc=None):
        return CompletedFrame(FrameInfo(7, len(data), 1234, zlib.crc32(data) & 4294967295 if crc is None else crc), data)

    def test_decodes_first_complete_320x240_frame(self):
        result = validate_first_frame(self.frame(self.jpeg()))
        self.assertEqual(result['status'], 'PASS')
        self.assertEqual((result['decoded_width'], result['decoded_height']), (320, 240))

    def test_crc_mismatch_is_rejected_before_decoding(self):
        with self.assertRaises(ValueError):
            validate_first_frame(self.frame(self.jpeg(), crc=0))

    def test_wrong_resolution_is_rejected(self):
        with self.assertRaises(ValueError):
            validate_first_frame(self.frame(self.jpeg(160, 120)))

    def test_damaged_jpeg_with_matching_crc_is_rejected_by_decoder(self):
        with self.assertRaises((ValueError, OSError)):
            validate_first_frame(self.frame(b'broken JPEG data'))

    def test_truncated_jpeg_is_rejected(self):
        with self.assertRaises((ValueError, OSError)):
            validate_first_frame(self.frame(self.jpeg()[:-200]))

    def test_reverse_fragments_crc_decode_and_first_frame_contract(self):
        jpeg = self.jpeg()
        checksum = zlib.crc32(jpeg) & 4294967295
        datagrams = []
        for offset in range(0, len(jpeg), 1364):
            payload = jpeg[offset:offset + 1364]
            flags = (1 if offset == 0 else 0) | (2 if offset + len(payload) == len(jpeg) else 0)
            datagrams.append(HEADER.pack(MAGIC, VERSION, flags, 7, offset, len(jpeg), len(payload), 0, 1234, checksum) + payload)
        receiver = Receiver(peer_ip='192.168.50.2')
        complete = [frame for i, datagram in enumerate(reversed(datagrams)) if (frame := receiver.feed(datagram, ('192.168.50.2', 40000), i / 1000))]
        self.assertEqual(len(complete), 1)
        self.assertEqual(complete[0].jpeg, jpeg)
        self.assertEqual(validate_first_frame(complete[0])['status'], 'PASS')

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    suite = unittest.defaultTestLoader.loadTestsFromNames([__name__ + '.ProjectTests', __name__ + '.FirstFrameTests'])
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    report = {'status': 'PASS' if result.wasSuccessful() else 'FAIL', 'tests': result.testsRun, 'failures': len(result.failures), 'errors': len(result.errors), 'checks': ProjectTests.checks + FirstFrameTests.checks, 'hardware': 'NOT_RUN'}
    if args.output:
        if args.output.exists():
            raise FileExistsError(args.output)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report))
    return not result.wasSuccessful()
if __name__ == '__main__':
    raise SystemExit(main())
