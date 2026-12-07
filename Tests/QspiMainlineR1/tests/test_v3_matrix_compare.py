"""完整 V3 原始选择器校验，不能通过两侧同步漏项宣称一致。"""
import copy
import unittest

from tir.hashes import IntegrityError
from tir.p3_product_compare import expected_ids, validate_matrix


class V3MatrixSelectionTests(unittest.TestCase):
    def matrix(self):
        return {'rows': [{'profile': profile, 'optimization': mode,
                          'cases': [{'native_case_id': value} for value in ids]}
                         for profile, ids in expected_ids().items() for mode in ('O0', 'O2')]}

    def test_v3cmp_01_all_original_selectors_exactly_once(self):
        rows = validate_matrix(self.matrix())
        self.assertEqual(len(rows), 38)
        self.assertEqual(sum(len(row['cases']) for row in rows.values()), 656)

    def test_v3cmp_02_missing_both_sides_profile_is_not_complete(self):
        value = self.matrix(); value['rows'].pop()
        with self.assertRaises(IntegrityError): validate_matrix(value)

    def test_v3cmp_03_duplicate_native_id_is_rejected(self):
        value = self.matrix(); value['rows'][0]['cases'][-1] = copy.deepcopy(value['rows'][0]['cases'][0])
        with self.assertRaises(IntegrityError): validate_matrix(value)

    def test_v3cmp_04_substituted_optimization_is_rejected(self):
        value = self.matrix(); value['rows'][0]['optimization'] = 'O1'
        with self.assertRaises(IntegrityError): validate_matrix(value)


if __name__ == '__main__': unittest.main()
