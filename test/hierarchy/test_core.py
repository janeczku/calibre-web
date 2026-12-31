import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location('hierarchy_core', Path(__file__).resolve().parents[2] / 'cps/hierarchy.py')
hierarchy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hierarchy)


class TestHierarchyCore(unittest.TestCase):
    def test_virtual_parents(self):
        tree = hierarchy.build_tree([(1, 'A.B.C')])
        self.assertEqual(hierarchy.find_node(tree, 'A.B')['count'], 1)
        self.assertEqual(tree[0]['path'], 'A')

    def test_counts_union_books_across_siblings_and_parent(self):
        tree = hierarchy.build_tree([(1, 'A.B'), (2, 'A.C'), (3, 'A.B'),
                                     (3, 'A.C'), (3, 'A'), (3, 'A.B')])
        self.assertEqual(tree[0]['count'], 3)
        self.assertEqual([node['count'] for node in tree[0]['children']], [2, 2])

    def test_noncanonical_values_remain_literal(self):
        for value in ['.A', 'A.', 'A..B', 'A. B', ' A.B', 'A.B ']:
            with self.subTest(value=value):
                self.assertEqual(hierarchy.components(value), (value,))
                self.assertFalse(hierarchy.contains(value, 'A'))
                self.assertTrue(hierarchy.contains(value, value))

    def test_boundaries_and_literal_characters(self):
        for prefix in ['A', 'A%_', 'Étagère', '平面', '<script>', 'A/#']:
            with self.subTest(prefix=prefix):
                self.assertTrue(hierarchy.contains(prefix + '.B', prefix))
                self.assertFalse(hierarchy.contains(prefix + 'B', prefix))
        self.assertFalse(hierarchy.contains(None, 'A'))

    def test_flat_field_and_case_preservation(self):
        self.assertFalse(hierarchy.contains('A.B', 'A', None))
        self.assertFalse(hierarchy.contains('a.B', 'A'))
        tree = hierarchy.build_tree([(1, 'A.B'), (1, 'a.C')])
        self.assertEqual(len(tree), 2)

    def test_sorting_and_homonyms(self):
        tree = hierarchy.build_tree([(1, 'Z.Leaf'), (1, 'A.Leaf')], reverse=True)
        self.assertEqual([node['name'] for node in tree], ['Z', 'A'])
        self.assertEqual(hierarchy.find_node(tree, 'A.Leaf')['path'], 'A.Leaf')
        self.assertIsNone(hierarchy.find_node(tree, 'A.Missing'))

    def test_breadcrumbs_and_empty_values(self):
        self.assertEqual(hierarchy.breadcrumbs('A.B'), [('A', 'A'), ('B', 'A.B')])
        self.assertEqual(hierarchy.build_tree([(1, None), (1, '')]), [])

    def test_deep_paths(self):
        path = '.'.join('Level%d' % n for n in range(1100))
        tree = hierarchy.build_tree([(1, path)])
        self.assertEqual(hierarchy.find_node(tree, path)['count'], 1)

    def test_arrow_path_with_four_levels_and_decimal_label(self):
        levels = ('200 - Religion', '220 - Bible', '220:1-220:9 - Général',
                  '220:6 - Interprétation et critique (exégèse)')
        path = ' > '.join(levels)
        self.assertEqual(hierarchy.components(path, ' > '), levels)
        tree = hierarchy.build_tree([(1, path)], ' > ')
        self.assertEqual(hierarchy.find_node(tree, path, ' > ')['count'], 1)
        self.assertEqual(len(hierarchy.breadcrumbs(path, ' > ')), 4)
        self.assertEqual(hierarchy.components('220.6', ' > '), ('220.6',))

    def test_alternative_separators_preserve_dots_and_distinct_counts(self):
        for separator in ('>', ' > ', '|', ' | ', '/', ' / '):
            with self.subTest(separator=separator):
                path = separator.join(('Domain', '220.6', 'Leaf'))
                other = separator.join(('Domain', '220.61', 'Leaf'))
                tree = hierarchy.build_tree([(1, path), (1, other), (2, path)], separator)
                self.assertEqual(tree[0]['count'], 2)
                self.assertEqual(hierarchy.find_node(tree, path, separator)['count'], 2)
                self.assertFalse(hierarchy.contains(other, separator.join(('Domain', '220.6')), separator))
                self.assertEqual(hierarchy.components('220.6', separator), ('220.6',))

    def test_noncanonical_alternative_paths_remain_literal(self):
        for separator, value in [('>', 'A>>B'), (' > ', 'A >  B'),
                                 ('|', '|A'), (' | ', 'A | '), ('/', 'A//B')]:
            with self.subTest(separator=separator, value=value):
                self.assertEqual(hierarchy.components(value, separator), (value,))
                self.assertFalse(hierarchy.contains(value, 'A', separator))


if __name__ == '__main__':
    unittest.main()
