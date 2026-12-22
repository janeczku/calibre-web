import threading
from types import SimpleNamespace

from cryptography.fernet import Fernet
from sqlalchemy import create_engine
from sqlalchemy.orm import scoped_session, sessionmaker

from cps import cli_param, config_sql


def test_setting_saved_from_another_thread_can_be_reloaded(tmp_path, monkeypatch):
    monkeypatch.setattr(cli_param, "logpath", str(tmp_path / "calibre-web.log"))
    engine = create_engine(f"sqlite:///{tmp_path / 'app.db'}")
    config_sql._Base.metadata.create_all(engine)
    session = scoped_session(sessionmaker(bind=engine))
    session.add(config_sql._Settings())
    session.commit()

    cfg = config_sql.ConfigSQL()
    cfg._session = session
    cfg._fernet = Fernet(Fernet.generate_key())
    cfg.cli = SimpleNamespace()
    cfg.load()

    def save_from_request_thread():
        cfg.config_calibre_uuid = "saved-from-request"
        cfg.save()

    worker = threading.Thread(target=save_from_request_thread)
    worker.start()
    worker.join()

    cfg.load()

    assert cfg.config_calibre_uuid == "saved-from-request"


def test_store_calibre_uuid_uses_an_application_context():
    class FakeSession:
        def query(self, _model):
            return self

        def one_or_none(self):
            return SimpleNamespace(uuid="stored")

    class FakeCalibreDB:
        @property
        def session(self):
            from flask import g
            g.get("calibre_session")
            return FakeSession()

    cfg = config_sql.ConfigSQL()
    cfg.config_calibre_uuid = "stored"
    cfg.store_calibre_uuid(FakeCalibreDB(), object())
