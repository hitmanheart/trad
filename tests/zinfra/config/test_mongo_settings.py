import pytest


def test_mongo_uri_from_env_precedence(monkeypatch):
    from zinfra.config.mongo_settings import mongo_uri_from_env

    monkeypatch.setenv("MONGODB_URI", "mongodb://middle:27017")
    monkeypatch.setenv("TRAD_MONGO_URI", "mongodb://top:27017")
    assert mongo_uri_from_env() == "mongodb://top:27017"


def test_mongo_db_name_from_env_precedence(monkeypatch):
    from zinfra.config.mongo_settings import mongo_db_name_from_env

    monkeypatch.setenv("MONGODB_DATABASE", "middle_db")
    monkeypatch.setenv("TRAD_MONGO_DB_NAME", "top_db")
    assert mongo_db_name_from_env() == "top_db"


def test_empty_mongo_uri_env_is_fail_fast(monkeypatch):
    from zinfra.config.mongo_settings import mongo_uri_from_env

    monkeypatch.setenv("TRAD_MONGO_URI", "")
    with pytest.raises(ValueError, match="Mongo URI env var is set but empty"):
        mongo_uri_from_env()


def test_empty_mongo_db_name_env_is_fail_fast(monkeypatch):
    from zinfra.config.mongo_settings import mongo_db_name_from_env

    monkeypatch.setenv("TRAD_MONGO_DB_NAME", "")
    with pytest.raises(ValueError, match="Mongo DB name env var is set but empty"):
        mongo_db_name_from_env()
