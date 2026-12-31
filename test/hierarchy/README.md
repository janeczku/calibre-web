# Isolated category tests

From the repository root, using Python >= 3.10 and the normal runtime dependencies:

```sh
python3 -m venv /tmp/calibre-web-test-venv
/tmp/calibre-web-test-venv/bin/python -m pip install -r requirements.txt
/tmp/calibre-web-test-venv/bin/python -m unittest discover -s test/hierarchy -v
```

The eleven pure-core tests can also run without installing Flask or SQLAlchemy:

```sh
python3 -m unittest discover -s test/hierarchy -p test_core.py -v
```

The integration fixture copies the repository's empty Calibre schema into a
temporary directory and inserts synthetic metadata. It creates a separate
`app.db`, log and guest/admin accounts. It uses Flask's test client and disables
startup/scheduled jobs. No personal library, external service, reader or email
account is used. Do not point these tests at an existing installation.

For a disposable browser preview, run either theme on loopback only:

```sh
/tmp/calibre-web-test-venv/bin/python test/hierarchy/preview.py --port 18083 --theme 0
/tmp/calibre-web-test-venv/bin/python test/hierarchy/preview.py --port 18084 --theme 1
```

Open `/category/tree`. Theme `0` is Standard, `1` is caliBlur. Stop with Ctrl+C;
the temporary library and settings are removed on exit. The preview uses the
Flask development server and synthetic metadata with no ebook files.

Coverage includes virtual parents, distinct book counts, canonical and literal
paths, case and Unicode, SQL wildcard characters, exact legacy URLs, declared
single/multiple custom text columns and enumerations, ignored/unknown fields,
invalid or absent preferences, per-field separators, flat fallback for unsupported
separators, decimal labels and four-level Genre paths, language and
content restrictions, archives, guest authentication, both themed templates,
HTML escaping, proxy prefixes, and web/OPDS pagination.

The SQL parameter-limit check uses `sqlite3.Connection.setlimit()` when available
(Python >= 3.11); the same query's fixed parameter count is checked on Python
3.10. The deep-path test exercises the Python core, not unbounded browser nesting.
