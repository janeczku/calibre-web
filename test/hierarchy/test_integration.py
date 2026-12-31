import json
import base64
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest
from urllib.parse import parse_qs, urlsplit

from lxml import etree, html

from fixture import make_app

ATOM = {'a': 'http://www.w3.org/2005/Atom'}


class TestCategoryIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.directory = tempfile.TemporaryDirectory(prefix='calibre-web-hierarchy-')
        cls.app = make_app(cls.directory.name)
        cls.library = Path(cls.directory.name) / 'library/metadata.db'
        cls.snapshot = Path(cls.directory.name) / 'snapshot.db'
        shutil.copyfile(cls.library, cls.snapshot)

    @classmethod
    def tearDownClass(cls):
        from cps import ub
        ub.dispose()
        cls.directory.cleanup()

    def setUp(self):
        from cps import ub, config, constants
        shutil.copyfile(self.snapshot, self.library)
        self.client = self.app.test_client()
        self.guest = ub.session.query(ub.User).filter_by(name='Guest').one()
        self.guest.sidebar_view = constants.SIDEBAR_RECENT | constants.SIDEBAR_CATEGORY
        self.guest.allowed_tags = self.guest.denied_tags = ''
        self.guest.allowed_column_value = self.guest.denied_column_value = ''
        self.guest.default_language = 'all'
        ub.session.query(ub.ArchivedBook).delete()
        ub.session.commit()
        config.config_columns_to_ignore = ''
        config.config_read_column = config.config_restricted_column = 0
        config.config_theme = 0
        config.config_anonbrowse = 1
        config.config_books_per_page = 2

    def selection(self, field='tags', path='A'):
        from cps import calibre_db, db, hierarchy
        with self.app.test_request_context('/'):
            source = calibre_db.category_source(field)
            tree = calibre_db.category_tree(source)
            node = hierarchy.find_node(tree, path, source['separator'])
            ids = [row[0] for row in calibre_db.session.query(db.Books.id)
                   .filter(calibre_db.common_filters()).filter(calibre_db.category_filter(source, path))
                   .order_by(db.Books.id)]
            return node, ids

    def tree(self, response):
        self.assertEqual(response.status_code, 200)
        return html.fromstring(response.get_data(as_text=True))

    def feed(self, response):
        self.assertEqual(response.status_code, 200)
        return etree.fromstring(response.data)

    def set_separator(self, field, separator):
        with sqlite3.connect(self.library) as connection:
            row = connection.execute('SELECT val FROM preferences WHERE key=?',
                                     ('categories_hierarchy_separators',)).fetchone()
            separators = json.loads(row[0]) if row else {}
            separators[field] = separator
            connection.execute('INSERT OR REPLACE INTO preferences(key,val) VALUES (?,?)',
                               ('categories_hierarchy_separators', json.dumps(separators)))

    def test_counts_selection_and_noncanonical_paths_agree(self):
        for path, expected in [('A', [1, 2, 3, 4]), ('A.B', [2, 4]), ('A.C', [3, 4]),
                               ('Virtual.Parent', [5]), ('A..Broken', [6]), ('A. Spaced', [7]),
                               ('Special%_/#', [8]), ('<script>', [9]), ('a', [11])]:
            with self.subTest(path=path):
                node, ids = self.selection(path=path)
                self.assertEqual(ids, expected)
                self.assertEqual(node['count'], len(expected))

    def test_custom_multiple_single_and_enumeration(self):
        for field in ['#genre', '#subject', '#status']:
            with self.subTest(field=field):
                node, ids = self.selection(field, 'Science')
                self.assertEqual(ids, [1, 2, 3])
                self.assertEqual(node['count'], 3)
                self.tree(self.client.get('/category/tree', query_string={'field': field}))
        self.assertEqual(self.client.get('/category/tree?field=%23flat').status_code, 404)

    def test_restrictions_language_and_archives_apply_to_counts(self):
        from cps import ub, config
        self.guest.denied_tags = 'A.C'
        ub.session.commit()
        self.assertEqual(self.selection()[1], [1, 2])
        self.guest.denied_tags = ''
        self.guest.allowed_tags = 'A.B'
        ub.session.commit()
        self.assertEqual(self.selection()[1], [2, 4])
        self.guest.allowed_tags = ''
        self.guest.default_language = 'eng'
        ub.session.add(ub.ArchivedBook(user_id=self.guest.id, book_id=2, is_archived=True))
        ub.session.commit()
        node, ids = self.selection()
        self.assertEqual(ids, [1, 4])
        self.assertEqual(node['count'], 2)
        self.guest.default_language = 'all'
        config.config_restricted_column = 1
        self.guest.denied_column_value = 'Science.Physics'
        ub.session.commit()
        self.assertEqual(self.selection()[1], [1, 4])

    def test_hidden_branch_returns_404_for_web_and_opds(self):
        from cps import ub
        self.guest.denied_tags = 'Secret.Child'
        ub.session.commit()
        root = self.tree(self.client.get('/category/tree'))
        self.assertNotIn('Secret', root.text_content())
        for url in ['/category/tree/books', '/opds/category/tree', '/opds/category/tree/books']:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url, query_string={'field': 'tags', 'node': 'Secret'}).status_code, 404)

    def test_category_visibility_and_login_guards(self):
        from cps import ub, config, constants
        self.guest.sidebar_view = constants.SIDEBAR_RECENT
        ub.session.commit()
        for url in ['/category/tree', '/category/tree/books?node=A', '/opds/category/tree']:
            self.assertEqual(self.client.get(url).status_code, 404)
        config.config_anonbrowse = 0
        self.assertEqual(self.client.get('/category/tree').status_code, 302)
        self.assertEqual(self.client.get('/opds/category/tree').status_code, 401)

    def test_authenticated_user_and_basic_auth_override_guest_restrictions(self):
        from cps import ub
        self.guest.denied_tags = 'Secret.Child'
        ub.session.commit()
        credentials = base64.b64encode(b'admin:admin123').decode('ascii')
        root = self.feed(self.client.get('/opds/category/tree/books?node=Secret',
                         headers={'Authorization': 'Basic ' + credentials}))
        self.assertEqual(root.xpath('a:entry/a:title/text()', namespaces=ATOM), ['Book 10'])
        response = self.client.post('/login', data={'username': 'admin', 'password': 'admin123'})
        self.assertEqual(response.status_code, 302)
        root = self.tree(self.client.get('/category/tree/books?node=Secret'))
        self.assertIn('Book 10', root.text_content())

    def test_default_list_opt_in_and_none_are_preserved(self):
        root = self.tree(self.client.get('/category'))
        self.assertEqual(len(root.xpath('//details')), 0)
        self.assertTrue(root.xpath('//a[@id="category-tree-view"]'))
        root = self.tree(self.client.get('/category/tree'))
        self.assertTrue(root.xpath('//details/summary/a'))
        self.assertTrue(root.xpath('//a[contains(@href,"/category/stored/-1")]'))
        self.assertEqual(self.client.get('/category').status_code, 302)
        self.assertEqual(self.client.get('/category?view=list').status_code, 200)
        root = self.tree(self.client.get('/category/stored/1'))
        self.assertEqual(root.xpath('//p[contains(@class,"title")]/text()'), ['Book 01'])

    def test_sort_and_pagination_retain_field_and_path_in_both_themes(self):
        from cps import config
        for theme in [0, 1]:
            with self.subTest(theme=theme):
                config.config_theme = theme
                root = self.tree(self.client.get('/category/tree/books', query_string={'field': '#genre', 'node': 'Science'}))
                self.assertEqual(len(root.xpath('//p[contains(@class,"title")]')), 2)
                sort = root.xpath('//a[@id="asc"]/@href')[0]
                self.assertEqual(parse_qs(urlsplit(sort).query)['field'], ['#genre'])
                next_page = root.xpath('//a[contains(concat(" ",normalize-space(@class)," ")," next ")]/@href')[0]
                root = self.tree(self.client.get(next_page))
                self.assertEqual(root.xpath('//p[contains(@class,"title")]/text()'), ['Book 03'])

    def test_html_and_query_characters_are_escaped(self):
        root = self.tree(self.client.get('/category/tree'))
        self.assertFalse(root.xpath('//script[not(@src) and contains(text(),"Leaf")]'))
        links = root.xpath('//a[contains(text(),"<script>")]/@href')
        self.assertTrue(links)
        self.tree(self.client.get(links[0]))
        root = self.tree(self.client.get('/category/tree/books', query_string={'node': 'Special%_/#'}))
        self.assertIn('Book 08', root.text_content())

    def test_ignored_undeclared_and_missing_custom_fields(self):
        from cps import config
        config.config_columns_to_ignore = 'Genre'
        for field in ['#genre', '#flat', '#missing', '__class__']:
            self.assertEqual(self.client.get('/category/tree', query_string={'field': field}).status_code, 404)

    def test_invalid_or_missing_preferences_do_not_infer_custom_hierarchies(self):
        for value in ['broken json', '{}', 'null']:
            with self.subTest(value=value):
                with sqlite3.connect(self.library) as connection:
                    connection.execute('UPDATE preferences SET val=? WHERE key=?',
                                       (value, 'categories_using_hierarchy'))
                self.assertEqual(self.client.get('/category/tree?field=%23genre').status_code, 404)
                self.tree(self.client.get('/category/tree'))

    def test_unknown_declared_separator_stays_flat(self):
        with sqlite3.connect(self.library) as connection:
            connection.execute('INSERT OR REPLACE INTO preferences(key,val) VALUES (?,?)',
                               ('categories_hierarchy_separators', json.dumps({'#genre': '::'})))
        node, ids = self.selection('#genre', 'Science')
        self.assertIsNone(node)
        self.assertEqual(ids, [])
        node, ids = self.selection('#genre', 'Science.Math')
        self.assertEqual(node['count'], 2)

    def test_separators_are_configured_per_field_and_dots_stay_literal(self):
        for separator in ('>', ' > ', '|', ' | ', '/', ' / '):
            with self.subTest(separator=separator):
                self.set_separator('#genre', separator)
                with sqlite3.connect(self.library) as connection:
                    connection.execute('UPDATE custom_column_1 SET value=? WHERE id=1',
                                       (separator.join(('Domain', '220.6')),))
                    connection.execute('UPDATE custom_column_1 SET value=? WHERE id=2',
                                       (separator.join(('Domain', '220.61')),))
                node, ids = self.selection('#genre', 'Domain')
                self.assertEqual(node['count'], 3)
                self.assertEqual(ids, [1, 2, 3])
                node, ids = self.selection('#genre', separator.join(('Domain', '220.6')))
                self.assertEqual(ids, [1, 2])
                self.assertEqual(node['name'], '220.6')
                node, ids = self.selection('#subject', 'Science')
                self.assertEqual(node['count'], 3)
                self.assertEqual(self.selection()[1], [1, 2, 3, 4])

    def test_supplied_genre_has_four_levels_and_dewey_remains_unchanged(self):
        from cps import config
        levels = ('200 - Religion', '220 - Bible', '220:1-220:9 - Général',
                  '220:6 - Interprétation et critique (exégèse)')
        path = ' > '.join(levels)
        self.set_separator('#genre', ' > ')
        with sqlite3.connect(self.library) as connection:
            connection.execute('UPDATE custom_column_1 SET value=? WHERE id=1', (path,))
            connection.execute('UPDATE custom_column_1 SET value=? WHERE id=2',
                               (' > '.join(levels[:3] + ('Other',)),))
        node, ids = self.selection('#genre', path)
        self.assertEqual(node['name'], levels[-1])
        self.assertEqual(node['count'], 2)
        self.assertEqual(ids, [1, 2])
        for theme in (0, 1):
            with self.subTest(theme=theme):
                config.config_theme = theme
                root = self.tree(self.client.get('/category/tree', query_string={'field': '#genre'}))
                self.assertEqual(root.xpath('//code[@class="category-separator"]/text()'), [' > '])
                self.assertEqual(len(root.xpath('//details')), 3)
                root = self.tree(self.client.get('/category/tree/books',
                                 query_string={'field': '#genre', 'node': path}))
                self.assertEqual(len(root.xpath('//nav[contains(@class,"category-navigation")]/a')), 5)
                self.assertIn(levels[-1], root.text_content())
        self.assertEqual(self.client.get('/category/tree?field=%23dewey').status_code, 404)
        with sqlite3.connect(self.library) as connection:
            self.assertEqual(connection.execute('SELECT value FROM custom_column_5 ORDER BY id').fetchall(),
                             [('220.6',), ('322.23',)])

    def test_changing_separator_never_rewrites_existing_genre_values(self):
        value = ('200 - Religion.220 - Bible.220:1-220:9 - Général.'
                 '220:6 - Interprétation et critique (exégèse)')
        with sqlite3.connect(self.library) as connection:
            connection.execute('UPDATE custom_column_1 SET value=? WHERE id=1', (value,))
        self.set_separator('#genre', ' > ')
        node, ids = self.selection('#genre', value)
        self.assertEqual(node['name'], value)
        self.assertEqual(node['children'], [])
        self.assertEqual(ids, [1, 2])
        self.assertIsNone(self.selection('#genre', '200 - Religion')[0])
        with sqlite3.connect(self.library) as connection:
            self.assertEqual(connection.execute('SELECT value FROM custom_column_1 WHERE id=1').fetchone()[0], value)

    def test_arrow_web_and_opds_pagination_keep_the_full_path(self):
        from cps import config
        parent = 'Root > 220.6 > Interprétation et critique (exégèse)'
        self.set_separator('#genre', ' > ')
        with sqlite3.connect(self.library) as connection:
            connection.execute('UPDATE custom_column_1 SET value=? WHERE id=1', (parent + ' > Leaf',))
            connection.execute('UPDATE custom_column_1 SET value=? WHERE id=2', (parent + ' > Other',))
        for theme in (0, 1):
            config.config_theme = theme
            root = self.tree(self.client.get('/category/tree/books', query_string={'field': '#genre', 'node': parent}))
            next_page = root.xpath('//a[contains(concat(" ",normalize-space(@class)," ")," next ")]/@href')[0]
            self.assertEqual(parse_qs(urlsplit(next_page).query)['node'], [parent])
            sort = root.xpath('//a[@id="asc"]/@href')[0]
            self.assertEqual(parse_qs(urlsplit(sort).query)['node'], [parent])
            root = self.tree(self.client.get(next_page))
            self.assertEqual(root.xpath('//p[contains(@class,"title")]/text()'), ['Book 03'])
        root = self.feed(self.client.get('/opds/category/tree', query_string={'field': '#genre', 'node': parent}))
        acquire = root.xpath('a:entry[a:title="All books"]/a:link/@href', namespaces=ATOM)[0]
        self.assertEqual(parse_qs(urlsplit(acquire).query)['node'], [parent])
        root = self.feed(self.client.get(acquire))
        next_page = root.xpath('a:link[@rel="next"]/@href', namespaces=ATOM)[0]
        self.assertEqual(parse_qs(urlsplit(next_page).query)['node'], [parent])
        root = self.feed(self.client.get(next_page))
        self.assertEqual(root.xpath('a:entry/a:title/text()', namespaces=ATOM), ['Book 03'])

    def test_arrow_and_pipe_restrictions_use_stored_values(self):
        from cps import ub, config
        for separator in (' > ', ' | '):
            with self.subTest(separator=separator):
                self.set_separator('#genre', separator)
                first, second = separator.join(('Domain', '220.6')), separator.join(('Domain', '322.23'))
                with sqlite3.connect(self.library) as connection:
                    connection.execute('UPDATE custom_column_1 SET value=? WHERE id=1', (first,))
                    connection.execute('UPDATE custom_column_1 SET value=? WHERE id=2', (second,))
                config.config_restricted_column = 1
                self.guest.denied_column_value = first
                ub.session.commit()
                node, ids = self.selection('#genre', 'Domain')
                self.assertEqual(node['count'], 1)
                self.assertEqual(ids, [3])
                for url in ('/category/tree/books', '/opds/category/tree/books'):
                    self.assertEqual(self.client.get(url, query_string={'field': '#genre', 'node': first}).status_code, 404)

    def test_tag_separator_is_read_from_calibre(self):
        self.set_separator('tags', '>')
        with sqlite3.connect(self.library) as connection:
            connection.execute("UPDATE tags SET name='Domain' WHERE id=1")
            connection.execute("UPDATE tags SET name='Domain>220.6' WHERE id=2")
            connection.execute("UPDATE tags SET name='Domain>220.61' WHERE id=3")
        node, ids = self.selection('tags', 'Domain')
        self.assertEqual(node['count'], 4)
        self.assertEqual(ids, [1, 2, 3, 4])
        self.assertEqual(self.selection('tags', 'Domain>220.6')[1], [2, 4])
        root = self.feed(self.client.get('/opds/category/1'))
        self.assertEqual(root.xpath('a:entry/a:title/text()', namespaces=ATOM), ['Book 01'])

    def test_malformed_separator_declarations_stay_flat(self):
        for value in (None, '', 42, [], {}, '::'):
            with self.subTest(value=value):
                self.set_separator('#genre', value)
                node, ids = self.selection('#genre', 'Science.Math')
                self.assertEqual(node['count'], 2)
                self.assertEqual(node['children'], [])
                self.assertEqual(ids, [1, 2])
                self.assertIsNone(self.selection('#genre', 'Science')[0])

    def test_metadata_changes_are_visible_without_a_process_cache(self):
        self.tree(self.client.get('/category/tree/books?node=Virtual.Parent'))
        with sqlite3.connect(self.library) as connection:
            connection.execute('UPDATE tags SET name=? WHERE id=5', ('Moved.Parent.Leaf',))
        self.assertEqual(self.client.get('/category/tree/books?node=Virtual.Parent').status_code, 404)
        root = self.tree(self.client.get('/category/tree/books?node=Moved.Parent'))
        self.assertIn('Book 05', root.text_content())

    def test_missing_preferences_table_still_allows_explicit_tag_tree(self):
        with sqlite3.connect(self.library) as connection:
            connection.execute('DROP TABLE preferences')
        self.tree(self.client.get('/category/tree'))
        self.assertEqual(self.client.get('/category/tree?field=%23genre').status_code, 404)

    def test_reverse_proxy_prefix_and_opds_parent_links(self):
        root = self.tree(self.client.get('/category/tree/books',
                        query_string={'field': '#genre', 'node': 'Science'},
                        environ_overrides={'SCRIPT_NAME': '/library'}))
        next_page = root.xpath('//a[contains(concat(" ",normalize-space(@class)," ")," next ")]/@href')[0]
        self.assertTrue(next_page.startswith('/library/category/tree/books?'))
        self.assertEqual(parse_qs(urlsplit(next_page).query)['field'], ['#genre'])
        root = self.feed(self.client.get('/opds/category/tree',
                         query_string={'field': 'tags', 'node': 'Virtual.Parent'}))
        up = root.xpath('a:link[@rel="up"]/@href', namespaces=ATOM)[0]
        self.assertEqual(parse_qs(urlsplit(up).query)['node'], ['Virtual'])

    def test_opds_restrictions_and_encoding_match_web(self):
        from cps import ub
        self.guest.denied_tags = 'A.C'
        ub.session.commit()
        root = self.feed(self.client.get('/opds/category/tree/books', query_string={'field': 'tags', 'node': 'A'}))
        self.assertEqual(root.xpath('a:entry/a:title/text()', namespaces=ATOM), ['Book 01', 'Book 02'])
        root = self.feed(self.client.get('/opds/category/tree', query_string={'field': 'tags', 'node': 'Special%_/#'}))
        links = root.xpath('a:entry/a:link/@href', namespaces=ATOM)
        self.assertTrue(links)
        self.feed(self.client.get(links[0]))

    def test_opds_navigation_and_acquisition_pagination(self):
        root = self.feed(self.client.get('/opds/category/tree'))
        self.assertEqual(root.xpath('a:entry/a:title/text()', namespaces=ATOM), ['Categories', 'Genre'])
        next_page = root.xpath('a:link[@rel="next"]/@href', namespaces=ATOM)[0]
        root = self.feed(self.client.get(next_page))
        self.assertEqual(root.xpath('a:entry/a:title/text()', namespaces=ATOM), ['Subject', 'Status'])
        root = self.feed(self.client.get('/opds/category/tree', query_string={'field': '#genre', 'node': 'Science'}))
        acquire = root.xpath('a:entry[a:title="All books"]/a:link/@href', namespaces=ATOM)[0]
        root = self.feed(self.client.get(acquire))
        self.assertEqual(root.xpath('a:entry/a:title/text()', namespaces=ATOM), ['Book 01', 'Book 02'])
        self.assertEqual(root.xpath('a:link[@rel="start"]/@href', namespaces=ATOM), ['/opds'])
        self.assertIn('node=Science', root.xpath('a:link[@rel="up"]/@href', namespaces=ATOM)[0])
        next_page = root.xpath('a:link[@rel="next"]/@href', namespaces=ATOM)[0]
        self.assertEqual(parse_qs(urlsplit(next_page).query)['field'], ['#genre'])
        root = self.feed(self.client.get(next_page))
        self.assertEqual(root.xpath('a:entry/a:title/text()', namespaces=ATOM), ['Book 03'])
        previous = root.xpath('a:link[@rel="previous"]/@href', namespaces=ATOM)[0]
        self.assertIn('node=Science', previous)

    def test_legacy_opds_links_remain_exact(self):
        root = self.feed(self.client.get('/opds/category/1'))
        self.assertEqual(root.xpath('a:entry/a:title/text()', namespaces=ATOM), ['Book 01'])
        self.feed(self.client.get('/opds/category'))

    def test_large_branch_uses_constant_parameters(self):
        from cps import calibre_db, db
        with sqlite3.connect(self.library) as connection:
            connection.executemany('INSERT INTO tags(id,name) VALUES (?,?)',
                                   [(100 + i, 'Scale.Node%04d' % i) for i in range(1500)])
            connection.executemany('INSERT INTO books_tags_link(book,tag) VALUES (1,?)',
                                   [(100 + i,) for i in range(1500)])
        with self.app.test_request_context('/'):
            source = calibre_db.category_source('tags')
            query = calibre_db.session.query(db.Books.id).filter(calibre_db.category_filter(source, 'Scale'))
            self.assertLess(len(query.statement.compile().params), 10)
            connection = calibre_db.session.connection().connection.driver_connection
            previous = (connection.setlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER, 40)
                        if hasattr(connection, 'setlimit') else None)
            try:
                self.assertEqual([row[0] for row in query], [1])
            finally:
                if previous is not None:
                    connection.setlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER, previous)
            tree = calibre_db.category_tree(source)
            from cps import hierarchy
            self.assertEqual(hierarchy.find_node(tree, 'Scale')['count'], 1)


if __name__ == '__main__':
    unittest.main()
