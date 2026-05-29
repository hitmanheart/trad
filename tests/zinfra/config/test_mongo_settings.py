import pytest


def test_mongo_uri_from_env_precedence(monkeypatch: pytest.MonkeyPatch) -> None:
    from zinfra.config.mongo_settings import mongo_uri_from_env

    monkeypatch.setenv("TRAD_MONGO_URI", "mongodb://top:27017")
    assert mongo_uri_from_env() == "mongodb://top:27017"


def test_mongo_db_name_from_env_precedence(monkeypatch: pytest.MonkeyPatch) -> None:
    from zinfra.config.mongo_settings import mongo_db_name_from_env

    monkeypatch.setenv("TRAD_MONGO_DB_NAME", "top_db")
    assert mongo_db_name_from_env() == "top_db"


def test_legacy_mongo_env_is_fail_fast(monkeypatch: pytest.MonkeyPatch) -> None:
    from zinfra.config.mongo_settings import mongo_uri_from_env

    monkeypatch.setenv("MONGO_HOST", "mongo")
    with pytest.raises(ValueError, match="Legacy Mongo env vars are no longer supported"):
        mongo_uri_from_env()


def test_empty_mongo_uri_env_is_fail_fast(monkeypatch: pytest.MonkeyPatch) -> None:
    from zinfra.config.mongo_settings import mongo_uri_from_env

    monkeypatch.setenv("TRAD_MONGO_URI", "")
    with pytest.raises(ValueError, match="Mongo URI env var is set but empty"):
        mongo_uri_from_env()


def test_empty_mongo_db_name_env_is_fail_fast(monkeypatch: pytest.MonkeyPatch) -> None:
    from zinfra.config.mongo_settings import mongo_db_name_from_env

    monkeypatch.setenv("TRAD_MONGO_DB_NAME", "")
    with pytest.raises(ValueError, match="Mongo DB name env var is set but empty"):
        mongo_db_name_from_env()
