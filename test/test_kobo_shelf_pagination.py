"""Run with python -m unittest discover -s test -p 'test_kobo_shelf_pagination.py'."""

from contextlib import closing
from datetime import datetime
from pathlib import Path
from shutil import copyfile
import sqlite3
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import uuid4

from cps import app, cli_param, config_sql, ub, updater_thread, web_server
from cps.main import main
from cps.services.SyncToken import SyncToken


class KoboShelfPaginationTest(unittest.TestCase):
    shelf_date = datetime(2024, 1, 1)

    @classmethod
    def setUpClass(cls):
        temp = TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        root = Path(temp.name)
        library = root / "metadata.db"
        copyfile(Path(__file__).resolve().parents[1] / "library" / "metadata.db", library)
        with closing(sqlite3.connect(library)) as db, db:
            db.create_function("title_sort", 1, str)
            db.create_function("uuid4", 0, lambda: str(uuid4()))
            for number in range(1, 8):
                db.execute("INSERT INTO books (id, title, timestamp, path) VALUES (?, ?, ?, ?)",
                           (number, str(number), "2023-01-01 00:00:00", str(number)))
                db.execute("INSERT INTO data (book, format, uncompressed_size, name) VALUES (?, 'EPUB', 10, 'book')",
                           (number,))
        settings = str(root / "app.db")
        ub.init_db(settings)
        key, _ = config_sql.get_encryption_key(str(root))
        config_sql.load_configuration(ub.session, key)
        with ub.session.bind.begin() as connection:
            connection.exec_driver_sql(
                "UPDATE settings SET config_calibre_dir=?, config_kobo_sync=1, "
                "config_kobo_sync_limit=2, config_kepubifypath=''", (str(root),)
            )
        user = ub.session.query(ub.User).filter_by(name="admin").one()
        user.kobo_only_shelves_sync = True
        token = ub.RemoteAuthToken()
        token.user_id, token.token_type, token.expiration = user.id, 1, datetime.max
        ub.session.add(token)

        for name, members, date in (
            ("Synced", (1, 2, 3, 4, 5, 6), cls.shelf_date),
            ("Overlap", (2, 3, 4), datetime(2023, 12, 1)),
            ("Not synced", (7,), cls.shelf_date),
        ):
            shelf = ub.Shelf(name=name, user_id=user.id, kobo_sync=name != "Not synced")
            ub.session.add(shelf)
            for book_id in members:
                shelf.books.append(ub.BookShelf(book_id=book_id, date_added=date))
        ub.session.add(ub.ArchivedBook(user_id=user.id, book_id=6, is_archived=True))
        ub.session.commit()
        cls.user_id, cls.url = user.id, f"/kobo/{token.auth_token}/v1/library/sync"

        gdrive = str(root / "gdrive.db")
        with patch.object(cli_param, "gd_path", gdrive), \
                patch.object(sys, "argv", ["cps.py", "-p", settings, "-g", gdrive, "-o", str(root / "test.log")]), \
                patch.object(updater_thread, "start"), patch.object(web_server, "start", return_value=True), \
                patch("cps.schedule.register_scheduled_tasks"), patch("cps.schedule.register_startup_tasks"):
            try:
                main()
            except SystemExit as error:
                if error.code != 0:
                    raise

    def setUp(self):
        ub.session.query(ub.KoboSyncedBooks).delete()
        ub.session.commit()
        self.client = app.test_client()

    def sync_pages(self, headers):
        pages = []
        for _ in range(5):
            response = self.client.get(self.url, headers=headers)
            self.assertEqual(response.status_code, 200)
            page = []
            for result in response.get_json():
                for kind in ("NewEntitlement", "ChangedEntitlement"):
                    if kind in result:
                        item = result[kind]
                        page.append((int(item["BookMetadata"]["Title"]), kind, item["BookEntitlement"]["IsRemoved"]))
            pages.append(page)
            if response.headers.get("x-kobo-sync") != "continue":
                return pages
            headers = {"x-kobo-synctoken": response.headers["x-kobo-synctoken"]}
        self.fail("Kobo shelf sync never finished")

    def test_fresh_sync_sends_each_book_once_across_batches(self):
        pages = self.sync_pages({})
        self.assertEqual([[row[0] for row in page] for page in pages], [[1, 2], [3, 4], [5, 6]])
        for number, kind, archived in (row for page in pages for row in page):
            self.assertEqual(archived, number == 6)
            if number != 6:
                self.assertEqual(kind, "NewEntitlement")

    def test_existing_sync_recovers_books_older_than_its_token(self):
        for book_id in (1, 2):
            ub.session.add(ub.KoboSyncedBooks(user_id=self.user_id, book_id=book_id))
        ub.session.commit()
        headers = {}
        SyncToken(books_last_modified=self.shelf_date, books_last_created=self.shelf_date).to_headers(headers)
        new = "NewEntitlement"
        self.assertEqual(self.sync_pages(headers), [
            [(3, new, False), (4, new, False)],
            [(5, new, False), (6, "ChangedEntitlement", True)],
        ])

    def test_completed_sync_only_offers_new_shelf_books(self):
        for book_id in range(1, 7):
            ub.session.add(ub.KoboSyncedBooks(user_id=self.user_id, book_id=book_id))
        shelf = ub.Shelf(name="New shelf", user_id=self.user_id, kobo_sync=True)
        ub.session.add(shelf)
        for book_id in (1, 7):
            shelf.books.append(ub.BookShelf(book_id=book_id, date_added=datetime(2024, 1, 2)))
        ub.session.commit()
        self.addCleanup(self.remove_shelf, shelf.id)

        headers = {}
        SyncToken(books_last_modified=self.shelf_date, books_last_created=self.shelf_date).to_headers(headers)
        self.assertEqual(self.sync_pages(headers), [[(7, "NewEntitlement", False)]])
        self.assertEqual(self.sync_pages(headers), [[]])

    @staticmethod
    def remove_shelf(shelf_id):
        ub.session.delete(ub.session.get(ub.Shelf, shelf_id))
        ub.session.commit()
