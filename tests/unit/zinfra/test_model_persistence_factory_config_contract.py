"""文件路径：tests/unit/zinfra/test_model_persistence_factory_config_contract.py
文件名：test_model_persistence_factory_config_contract.py
文件职责：验证模型持久化工厂配置 payload 类型收窄后仍保持合并与环境变量覆盖契约。
"""

from __future__ import annotations

from collections.abc import Mapping
from types import SimpleNamespace
from unittest.mock import Mock

from zinfra.persistence.model_persistence_factory import (
    ModelPersistenceFactory,
    PersistenceType,
    resolve_model_persistence_factory,
)


def _mapping_value(payload: Mapping[str, object], key: str) -> Mapping[str, object]:
    value = payload[key]
    assert isinstance(value, Mapping)
    return value


def test_merge_config_copies_nested_defaults_without_mutating_template(monkeypatch) -> None:
    monkeypatch.delenv("MODEL_PERSISTENCE_TYPE", raising=False)
    monkeypatch.delenv("MODEL_BASE_DIR", raising=False)
    monkeypatch.delenv("MODEL_COMPRESS", raising=False)
    monkeypatch.delenv("MONGO_URI", raising=False)
    monkeypatch.delenv("MONGODB_URI", raising=False)
    monkeypatch.delenv("MONGO_DB_NAME", raising=False)
    monkeypatch.delenv("TRAD_MONGO_URI", raising=False)
    monkeypatch.delenv("TRAD_MONGO_DB_NAME", raising=False)

    before = ModelPersistenceFactory.get_config_template()

    merged = ModelPersistenceFactory._merge_config(
        {
            "filesystem": {"base_dir": "/tmp/model-a", "compress_models": False},
            "mongodb": {"database_name": "models_a"},
        }
    )

    after = ModelPersistenceFactory.get_config_template()
    after_mongodb = _mapping_value(after, "mongodb")
    assert before == after
    assert merged["type"] == PersistenceType.AUTO
    assert merged["filesystem"] == {
        "base_dir": "/tmp/model-a",
        "compress_models": False,
        "auto_backup": True,
    }
    assert merged["mongodb"] == {
        "connection_string": after_mongodb["connection_string"],
        "database_name": "models_a",
        "collection_name": "model_metadata",
        "gridfs_bucket": "model_files",
        "use_gridfs_threshold": 16 * 1024 * 1024,
    }


def test_merge_config_applies_environment_overrides(monkeypatch) -> None:
    monkeypatch.setenv("MODEL_PERSISTENCE_TYPE", "filesystem")
    monkeypatch.setenv("MODEL_BASE_DIR", "/tmp/model-env")
    monkeypatch.setenv("MODEL_COMPRESS", "no")

    merged = ModelPersistenceFactory._merge_config(None)

    assert merged["type"] == PersistenceType.FILESYSTEM
    assert merged["filesystem"] == {
        "base_dir": "/tmp/model-env",
        "compress_models": False,
        "auto_backup": True,
    }


def test_resolve_model_persistence_factory_prefers_explicit_factory() -> None:
    explicit_factory = Mock()
    owner_factory = Mock()
    owner = SimpleNamespace(model_persistence_factory=owner_factory)

    resolved = resolve_model_persistence_factory(explicit_factory, owner=owner)

    assert resolved is explicit_factory


def test_resolve_model_persistence_factory_uses_owner_public_factory() -> None:
    owner_factory = Mock()
    owner = SimpleNamespace(model_persistence_factory=owner_factory)

    resolved = resolve_model_persistence_factory(owner=owner)

    assert resolved is owner_factory


def test_resolve_model_persistence_factory_uses_owner_private_factory() -> None:
    owner_factory = Mock()
    owner = SimpleNamespace(_model_persistence_factory=owner_factory)

    resolved = resolve_model_persistence_factory(owner=owner)

    assert resolved is owner_factory


def test_resolve_model_persistence_factory_falls_back_to_class_factory() -> None:
    resolved = resolve_model_persistence_factory()

    assert resolved is ModelPersistenceFactory
