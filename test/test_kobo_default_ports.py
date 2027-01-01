import sys
import unittest

sys.argv = ["cps.py", "-p", "/tmp/cwcfg/app.db"]
import cps  # noqa: E402

app = cps.create_app()

import cps.kobo as kobo  # noqa: E402
from cps import config  # noqa: E402


class KoboDownloadUrlPortTest(unittest.TestCase):
    def url(self, port, base_url):
        config.config_external_port = port
        with app.test_request_context("/kobo/tok/v1/library/sync", base_url=base_url):
            return kobo.get_download_url_for_book(1, "EPUB")

    def test_http_default_port_is_omitted(self):
        self.assertEqual(self.url(80, "http://calibre.mysite.com"), "http://calibre.mysite.com/kobo/None/download/1/epub")

    def test_https_default_port_is_omitted(self):
        self.assertEqual(self.url(443, "https://calibre.mysite.com"), "https://calibre.mysite.com/kobo/None/download/1/epub")

    def test_non_default_port_is_kept(self):
        self.assertEqual(self.url(8083, "http://calibre.mysite.com"), "http://calibre.mysite.com:8083/kobo/None/download/1/epub")

    def test_http_on_port_443_is_kept(self):
        self.assertEqual(self.url(443, "http://calibre.mysite.com"), "http://calibre.mysite.com:443/kobo/None/download/1/epub")


if __name__ == "__main__":
    unittest.main()
