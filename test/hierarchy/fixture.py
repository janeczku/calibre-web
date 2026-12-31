"""Synthetic library and application state, entirely in a supplied directory."""

import json
from pathlib import Path
import shutil
import sqlite3
import sys
from unittest.mock import patch
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]


def make_library(directory):
    library = Path(directory) / 'library'
    library.mkdir()
    shutil.copyfile(ROOT / 'library' / 'metadata.db', library / 'metadata.db')
    with sqlite3.connect(library / 'metadata.db') as connection:
        connection.create_function('title_sort', 1, lambda title: title)
        connection.create_function('uuid4', 0, lambda: str(uuid4()))
        for book in range(1, 13):
            connection.execute('INSERT INTO books(id,title,author_sort,path) VALUES (?,?,?,?)',
                               (book, 'Book %02d' % book, 'Test Author', 'Test/%s' % book))
        connection.execute("INSERT INTO authors(id,name,sort) VALUES (1,'Test Author','Test Author')")
        connection.executemany('INSERT INTO books_authors_link(book,author) VALUES (?,1)',
                               [(book,) for book in range(1, 13)])
        tags = {1: 'A', 2: 'A.B', 3: 'A.C', 4: 'AB.Other', 5: 'Virtual.Parent.Leaf',
                6: 'A..Broken', 7: 'A. Spaced', 8: 'Special%_/#.Leaf', 9: '<script>.Leaf',
                10: 'Secret.Child', 11: 'a.Lower', 12: '平面'}
        connection.executemany('INSERT INTO tags(id,name) VALUES (?,?)', tags.items())
        links = [(1, 1), (2, 2), (3, 3), (4, 2), (4, 3), (5, 5), (6, 6),
                 (7, 7), (8, 8), (9, 9), (10, 10), (11, 4), (11, 11), (11, 12)]
        connection.executemany('INSERT INTO books_tags_link(book,tag) VALUES (?,?)', links)
        connection.executemany('INSERT INTO languages(id,lang_code) VALUES (?,?)', [(1, 'eng'), (2, 'fra')])
        connection.executemany('INSERT INTO books_languages_link(book,lang_code) VALUES (?,?)',
                               [(book, 2 if book == 3 else 1) for book in range(1, 13)])
        for col_id, label, multiple, datatype in [(1, 'genre', 1, 'text'), (2, 'subject', 0, 'text'),
                                                    (3, 'status', 0, 'enumeration'), (4, 'flat', 1, 'text'),
                                                    (5, 'dewey', 0, 'text')]:
            connection.execute('INSERT INTO custom_columns(id,label,name,datatype,is_multiple,normalized) '
                               'VALUES (?,?,?,?,?,1)', (col_id, label, label.title(), datatype, multiple))
            connection.execute('CREATE TABLE custom_column_%d (id INTEGER PRIMARY KEY, value TEXT NOT NULL)' % col_id)
            connection.execute('CREATE TABLE books_custom_column_%d_link '
                               '(book INTEGER NOT NULL,value INTEGER NOT NULL,PRIMARY KEY(book,value))' % col_id)
            connection.executemany('INSERT INTO custom_column_%d VALUES (?,?)' % col_id,
                                   [(1, 'Science.Math'), (2, 'Science.Physics')])
            connection.executemany('INSERT INTO books_custom_column_%d_link VALUES (?,?)' % col_id,
                                   [(1, 1), (2, 1), (3, 2)] + ([(2, 2)] if multiple else []))
        connection.execute('INSERT OR REPLACE INTO preferences(key,val) VALUES (?,?)',
                           ('categories_using_hierarchy', json.dumps(['tags', '#genre', '#subject', '#status'])))
        connection.execute('UPDATE custom_column_5 SET value=? WHERE id=1', ('220.6',))
        connection.execute('UPDATE custom_column_5 SET value=? WHERE id=2', ('322.23',))
    return library


def make_app(directory):
    sys.path.insert(0, str(ROOT))
    import cps
    from cps import config, db
    import cps.main
    cps.cli_param.gd_path = str(Path(directory) / 'gdrive.db')
    from cps import schedule
    library = make_library(directory)
    args = ['cps.py', '-p', str(Path(directory) / 'app.db'),
            '-o', str(Path(directory) / 'calibre-web.log'), '-i', '127.0.0.1']
    with patch.object(sys, 'argv', args), patch('signal.signal'), patch.object(cps.updater_thread, 'start'), \
            patch.object(schedule, 'register_scheduled_tasks'), patch.object(schedule, 'register_startup_tasks'), \
            patch.object(cps.web_server, 'start', return_value=True), patch.object(sys, 'exit'):
        cps.main.main()
    from cps import ub, constants
    for user in ub.session.query(ub.User):
        user.sidebar_view = constants.SIDEBAR_RECENT | constants.SIDEBAR_CATEGORY
    ub.session.commit()
    config.config_calibre_dir = str(library)
    config.config_anonbrowse = 1
    config.config_books_per_page = 2
    config.config_theme = 0
    config.config_ratelimiter = False
    config.config_default_locale = 'en'
    config.save()
    db.CalibreDB.update_config(config, str(library), str(Path(directory) / 'app.db'))
    cps.app.config.update(TESTING=True, WTF_CSRF_ENABLED=False, RATELIMIT_ENABLED=False)
    return cps.app
