from types import SimpleNamespace
from unittest.mock import Mock

import pytest


class _FakeCollection:
    def create_index(self, *args: object, **kwargs: object) -> None:
        return None


class _FakeDB:
    def __init__(self) -> None:
        self._collections = {"download_tasks": _FakeCollection()}

    def __getitem__(self, name: str) -> _FakeCollection:
        return self._collections.setdefault(name, _FakeCollection())


class _FakeClient:
    def __init__(self, uri: str):
        self.uri = uri
        self._dbs: dict[str, _FakeDB] = {}

    def __getitem__(self, name: str) -> _FakeDB:
        return self._dbs.setdefault(name, _FakeDB())


def test_task_queue_manager_uses_explicit_args(monkeypatch: pytest.MonkeyPatch) -> None:
    from zservices.jobs import task_queue_manager as tqm

    monkeypatch.setattr(tqm, "MongoClient", lambda uri: _FakeClient(str(uri)))
    monkeypatch.setenv("TRAD_MONGO_URI", "mongodb://env:27017")
    monkeypatch.setenv("TRAD_MONGO_DB_NAME", "env_db")

    mgr = tqm.TaskQueueManager(mongo_uri="mongodb://explicit:27017", db_name="explicit_db")
    assert isinstance(mgr.client, _FakeClient)
    assert mgr.client.uri == "mongodb://explicit:27017"
    assert mgr.db is mgr.client["explicit_db"]


def test_task_queue_manager_uses_env_vars(monkeypatch: pytest.MonkeyPatch) -> None:
    from zservices.jobs import task_queue_manager as tqm

    monkeypatch.setattr(tqm, "MongoClient", lambda uri: _FakeClient(str(uri)))
    monkeypatch.setenv("TRAD_MONGO_URI", "mongodb://env:27017")
    monkeypatch.setenv("TRAD_MONGO_DB_NAME", "env_db")

    mgr = tqm.TaskQueueManager()
    assert isinstance(mgr.client, _FakeClient)
    assert mgr.client.uri == "mongodb://env:27017"
    assert mgr.db is mgr.client["env_db"]


def test_task_queue_manager_empty_env_is_fail_fast(monkeypatch: pytest.MonkeyPatch) -> None:
    from zservices.jobs import task_queue_manager as tqm

    monkeypatch.setattr(tqm, "MongoClient", lambda uri: _FakeClient(str(uri)))
    monkeypatch.setenv("TRAD_MONGO_URI", "")

    with pytest.raises(ValueError, match="env var is set but empty"):
        tqm.TaskQueueManager()


def test_task_queue_manager_can_fall_back_to_unified_config(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.jobs import task_queue_manager as tqm

    monkeypatch.setattr(tqm, "MongoClient", lambda uri: _FakeClient(str(uri)))
    monkeypatch.delenv("TRAD_MONGO_URI", raising=False)
    monkeypatch.delenv("TRAD_MONGO_DB_NAME", raising=False)

    import config.unified_config_v2 as uc

    monkeypatch.setattr(
        uc,
        "get_database_config",
        lambda: uc.DatabaseConfig(host="mongo", port=27017, database="trad_db"),
    )

    mgr = tqm.TaskQueueManager()
    assert isinstance(mgr.client, _FakeClient)
    assert mgr.client.uri == "mongodb://mongo:27017"
    assert mgr.db is mgr.client["trad_db"]


def test_resolve_task_queue_manager_prefers_explicit_manager() -> None:
    from zservices.jobs.task_queue_manager import resolve_task_queue_manager

    explicit_manager = Mock()
    owner_manager = Mock()
    owner = SimpleNamespace(task_queue_manager=owner_manager)

    resolved = resolve_task_queue_manager(explicit_manager, owner=owner)

    assert resolved is explicit_manager


def test_resolve_task_queue_manager_uses_owner_public_manager() -> None:
    from zservices.jobs.task_queue_manager import resolve_task_queue_manager

    owner_manager = Mock()
    owner = SimpleNamespace(task_queue_manager=owner_manager)

    resolved = resolve_task_queue_manager(owner=owner)

    assert resolved is owner_manager


def test_resolve_task_queue_manager_uses_legacy_owner_task_manager() -> None:
    from zservices.jobs.task_queue_manager import resolve_task_queue_manager

    owner_manager = Mock()
    owner = SimpleNamespace(task_manager=owner_manager)

    resolved = resolve_task_queue_manager(owner=owner)

    assert resolved is owner_manager


def test_resolve_task_queue_manager_uses_owner_private_manager() -> None:
    from zservices.jobs.task_queue_manager import resolve_task_queue_manager

    owner_manager = Mock()
    owner = SimpleNamespace(_task_queue_manager=owner_manager)

    resolved = resolve_task_queue_manager(owner=owner)

    assert resolved is owner_manager
