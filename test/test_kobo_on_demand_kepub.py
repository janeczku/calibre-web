"""Run with python -m unittest discover -s test -p 'test_kobo_on_demand_kepub.py'."""

from contextlib import closing
from datetime import datetime
from io import BytesIO
from pathlib import Path
from shutil import copyfile
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit
from uuid import uuid4
from zipfile import ZipFile

from lxml import html

from cps import app, cli_param, config, config_sql, ub, updater_thread, web_server
from cps.binary_helper import SUPPORTED_KEPUBIFY_BINARIES
from cps.main import main


def write_epub(path, fixed_layout=False, converted=False):
    layout = '<meta property="rendition:layout">pre-paginated</meta>' if fixed_layout else ""
    chapter = '<span class="koboSpan">Chapter</span>' if converted else "Chapter"
    with ZipFile(path, "w") as book:
        book.writestr("mimetype", "application/epub+zip")
        book.writestr("META-INF/container.xml", '''
            <container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0">
              <rootfiles><rootfile full-path="package.opf" media-type="application/oebps-package+xml"/></rootfiles>
            </container>''')
        book.writestr("package.opf", f'''
            <package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="id">
              <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
                <dc:identifier id="id">book</dc:identifier><dc:title>Fixture</dc:title>
                <dc:language>en</dc:language><meta property="dcterms:modified">2024-01-01T00:00:00Z</meta>
                {layout}
              </metadata>
              <manifest><item id="chapter" href="chapter.xhtml" media-type="application/xhtml+xml"/></manifest>
              <spine><itemref idref="chapter"/></spine>
            </package>''')
        book.writestr("chapter.xhtml", f'<html xmlns="http://www.w3.org/1999/xhtml"><head><title>Fixture</title>'
                      f'</head><body><p>{chapter}</p></body></html>')


class KoboOnDemandKepubTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        root = Path(temp.name)
        cls.library = root / "library"
        cls.library.mkdir()
        library = cls.library / "metadata.db"
        copyfile(Path(__file__).resolve().parents[1] / "library" / "metadata.db", library)
        with closing(sqlite3.connect(library)) as db, db:
            db.create_function("title_sort", 1, str)
            db.create_function("uuid4", 0, lambda: str(uuid4()))
            for book_id in (1, 2, 3):
                directory = cls.library / str(book_id)
                directory.mkdir()
                source = directory / "book.epub"
                write_epub(source, fixed_layout=book_id == 2)
                db.execute("INSERT INTO books (id, title, path) VALUES (?, 'Fixture', ?)", (book_id, str(book_id)))
                db.execute("INSERT INTO data (book, format, uncompressed_size, name) VALUES (?, 'EPUB', ?, 'book')",
                           (book_id, source.stat().st_size))
                if book_id == 3:
                    stored = directory / "book.kepub"
                    write_epub(stored, converted=True)
                    db.execute(
                        "INSERT INTO data (book, format, uncompressed_size, name) VALUES (?, 'KEPUB', ?, 'book')",
                        (book_id, stored.stat().st_size)
                    )
            cls.book_uuids = dict(db.execute("SELECT id, uuid FROM books"))
        bindir = root / "bin"
        bindir.mkdir()
        cls.binary = bindir / SUPPORTED_KEPUBIFY_BINARIES[-1]
        cls.binary.touch(mode=0o755)

        settings = str(root / "app.db")
        ub.init_db(settings)
        key, _ = config_sql.get_encryption_key(str(root))
        config_sql.load_configuration(ub.session, key)
        with ub.session.bind.begin() as connection:
            connection.exec_driver_sql(
                "UPDATE settings SET config_calibre_dir=?, config_kobo_sync=1, "
                "config_embed_metadata=0, config_kepubifypath=?", (str(cls.library), str(bindir))
            )
        user = ub.session.query(ub.User).filter_by(name="admin").one()
        token = ub.RemoteAuthToken()
        token.user_id, token.token_type, token.expiration = user.id, 1, datetime.max
        ub.session.add(token)
        ub.session.commit()
        cls.token_page = f"/kobo_auth/generate_auth_token/{user.id}"
        cls.url = f"/kobo/{token.auth_token}"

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
        self.outputs = []

    def snapshot(self):
        return {path.relative_to(self.library): path.read_bytes()
                for path in self.library.rglob("*") if path.is_file()}

    def download_entries(self, book_id):
        response = self.client.get(f"{self.url}/v1/library/{self.book_uuids[book_id]}/metadata")
        self.assertEqual(response.status_code, 200)
        return response.get_json()[0]["DownloadUrls"]

    def convert_fixture(self, command, **kwargs):
        binary, flag, output, source = command
        self.assertEqual((Path(binary), flag, Path(source)), (self.binary, "--output", self.library / "1/book.epub"))
        self.assertTrue(kwargs["check"])
        self.assertGreater(kwargs["timeout"], 0)
        self.outputs.append(Path(output))
        write_epub(output, converted=True)

    def test_default_preserves_library_conversion(self):
        self.assertFalse(config.config_kobo_kepub_on_demand)
        with patch("cps.helper.convert_book_format") as queue_conversion:
            response = self.client.get(f"{self.url}/v1/library/sync")
            self.assertEqual(response.status_code, 200)
            self.assertTrue(queue_conversion.called)
            queue_conversion.reset_mock()
            self.assertEqual(self.client.get(self.token_page).status_code, 200)
            self.assertTrue(queue_conversion.called)
        self.assertEqual({item["Format"] for item in self.download_entries(1)}, {"EPUB3", "EPUB"})
        self.assertEqual(self.client.get(f"{self.url}/download/1/kepub").status_code, 404)

    def test_admin_can_enable_and_disable_on_demand_conversion(self):
        self.download_entries(1)  # Authenticate as the fixture's admin user.
        page = self.client.get("/admin/config")
        self.assertEqual(page.status_code, 200)
        setting = "config_kobo_kepub_on_demand"
        form, = html.fromstring(page.data).xpath(f'//input[@id="{setting}"]/ancestor::form')
        original = dict(form.form_values())
        self.assertNotIn(setting, original)
        try:
            response = self.client.post("/admin/ajaxconfig", data={**original, setting: "on"})
            self.assertEqual(response.get_json()["result"][0]["type"], "success")
            self.assertTrue(config.config_kobo_kepub_on_demand)
            self.assertEqual([item["Format"] for item in self.download_entries(1)], ["KEPUB"])
        finally:
            response = self.client.post("/admin/ajaxconfig", data=original)
            self.assertEqual(response.get_json()["result"][0]["type"], "success")
        self.assertFalse(config.config_kobo_kepub_on_demand)

    def test_download_streams_generated_kepub_and_cleans_up(self):
        before = self.snapshot()
        with patch.object(config, "config_kobo_kepub_on_demand", True), \
                patch("cps.helper.convert_book_format") as queue_conversion, \
                patch("cps.kobo.subprocess.run", side_effect=self.convert_fixture) as convert:
            self.assertEqual(self.client.get(f"{self.url}/v1/library/sync").status_code, 200)
            self.assertEqual(self.client.get(self.token_page).status_code, 200)
            queue_conversion.assert_not_called()
            entries = self.download_entries(1)
            self.assertEqual([item["Format"] for item in entries], ["KEPUB"])
            convert.assert_not_called()
            link = urlsplit(entries[0]["Url"]).path
            self.assertEqual(self.client.get("/kobo/invalid/download/1/kepub").status_code, 401)

            with closing(self.client.get(link, buffered=False)) as response:
                self.assertEqual(response.status_code, 200)
                self.assertIn(".kepub.epub", response.headers["Content-Disposition"])
                self.assertTrue(self.outputs[-1].is_file())
                contents = response.get_data()
                self.assertEqual(response.content_length, len(contents))
                with ZipFile(BytesIO(contents)) as book:
                    self.assertIn(b"koboSpan", book.read("chapter.xhtml"))
            self.assertFalse(self.outputs[-1].parent.exists())

            with closing(self.client.get(link, headers={"Range": "bytes=0-9"}, buffered=False)) as response:
                self.assertEqual(response.status_code, 206)
                self.assertEqual(response.content_length, 10)
                self.assertTrue(self.outputs[-1].is_file())
                # Close without consuming the response, like a client disconnect.
            self.assertFalse(self.outputs[-1].parent.exists())

            with closing(self.client.get(link, headers={"Range": "bytes=999999-"})) as response:
                self.assertEqual(response.status_code, 416)
            self.assertFalse(self.outputs[-1].parent.exists())
        self.assertEqual(self.snapshot(), before)

    def test_stored_formats_and_epub_fallback(self):
        with patch.object(config, "config_kobo_kepub_on_demand", True), \
                patch("cps.kobo.subprocess.run") as convert:
            self.assertEqual({item["Format"] for item in self.download_entries(2)}, {"EPUB3FL"})
            self.assertEqual(self.client.get(f"{self.url}/download/2/kepub").status_code, 404)
            self.assertEqual([item["Format"] for item in self.download_entries(3)], ["KEPUB"])
            with closing(self.client.get(f"{self.url}/download/3/kepub")) as response:
                self.assertEqual(response.data, (self.library / "3/book.kepub").read_bytes())
            with patch.object(config, "config_kepubifypath", ""):
                self.assertEqual({item["Format"] for item in self.download_entries(1)}, {"EPUB3", "EPUB"})
            convert.assert_not_called()

    def test_timeout_removes_partial_output(self):
        def time_out(command, **kwargs):
            self.convert_fixture(command, **kwargs)
            raise subprocess.TimeoutExpired(command, kwargs["timeout"])

        with patch.object(config, "config_kobo_kepub_on_demand", True), \
                patch("cps.kobo.subprocess.run", side_effect=time_out):
            self.assertEqual(self.client.get(f"{self.url}/download/1/kepub").status_code, 503)
        self.assertFalse(self.outputs[-1].parent.exists())
