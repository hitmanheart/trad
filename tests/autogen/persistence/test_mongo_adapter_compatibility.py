# 文件路径: tests/autogen/persistence/test_mongo_adapter_compatibility.py
# 文件名: test_mongo_adapter_compatibility.py
# 功能: MongoPersistenceAdapter 向后兼容契约测试（db_name 参数别名、MongoAdapter 迁移期别名）

from __future__ import annotations

import importlib
import warnings as pywarnings
from unittest.mock import MagicMock, patch

import pytest

import autogen.persistence as persistence
import autogen.persistence.mongo_adapter as mongo_adapter_module
from autogen.persistence.mongo_adapter import MongoPersistenceAdapter


@patch("autogen.persistence.mongo_adapter.MongoClient")
def test_db_name_alias_overrides_database_name(mock_client):
    # db_name(旧参数名) 的优先级高于 database_name(新参数名)。

    mock_db = MagicMock()
    mock_client_instance = MagicMock()
    mock_client_instance.__getitem__.return_value = mock_db
    mock_client.return_value = mock_client_instance

    MongoPersistenceAdapter(
        connection_string="mongodb://localhost:27017",
        database_name="new_db",
        db_name="legacy_db",
        collection_name="test_collection",
    )

    mock_client_instance.__getitem__.assert_called_with("legacy_db")


@patch("autogen.persistence.mongo_adapter.MongoClient")
def test_database_name_used_when_no_alias(mock_client):
    # 未提供 db_name 时使用 database_name。

    mock_db = MagicMock()
    mock_client_instance = MagicMock()
    mock_client_instance.__getitem__.return_value = mock_db
    mock_client.return_value = mock_client_instance

    MongoPersistenceAdapter(
        connection_string="mongodb://localhost:27017",
        database_name="new_db",
        collection_name="test_collection",
    )

    mock_client_instance.__getitem__.assert_called_with("new_db")


def test_persistence_module_import_does_not_warn_on_legacy_alias():
    # 仅导入模块不应触发 MongoAdapter deprecate warning（避免噪音）。
    with pywarnings.catch_warnings(record=True) as captured:
        pywarnings.simplefilter("always", DeprecationWarning)
        importlib.reload(persistence)

    assert not any(isinstance(w.message, DeprecationWarning) for w in captured)


def test_mongo_adapter_alias_emits_deprecation_warning_on_access():
    # 访问 legacy alias 时才发 warning（薄层 + 可观测化）。
    with pytest.warns(DeprecationWarning):
        alias = getattr(persistence, "MongoAdapter")

    assert alias is MongoPersistenceAdapter


def test_mongo_adapter_module_import_does_not_warn_on_legacy_alias():
    # 仅导入模块不应触发 MongoAdapter deprecate warning（避免噪音）。
    with pywarnings.catch_warnings(record=True) as captured:
        pywarnings.simplefilter("always", DeprecationWarning)
        importlib.reload(mongo_adapter_module)

    assert not any(isinstance(w.message, DeprecationWarning) for w in captured)


def test_mongo_adapter_module_alias_emits_deprecation_warning_on_access():
    with pytest.warns(DeprecationWarning):
        alias = getattr(mongo_adapter_module, "MongoAdapter")

    # 注意：模块 reload 后类对象会变化，契约应以“同模块内同一符号”为准。
    assert alias is getattr(mongo_adapter_module, "MongoPersistenceAdapter")


@patch("autogen.persistence.mongo_adapter.MongoClient")
def test_invalid_generation_id_returns_empty_and_records_evidence(mock_client):
    mock_collection = MagicMock()
    mock_db = MagicMock()
    mock_db.__getitem__.return_value = mock_collection

    mock_client_instance = MagicMock()
    mock_client_instance.__getitem__.return_value = mock_db
    mock_client.return_value = mock_client_instance

    adapter = MongoPersistenceAdapter(
        connection_string="mongodb://localhost:27017",
        database_name="autogen_results",
        collection_name="generations",
    )

    with patch("autogen.persistence.mongo_adapter.write_legacy_fallback_evidence") as write_mock:
        got = adapter.get_generation_results(generation_id="not-a-valid-objectid")

    assert got == []
    assert not mock_collection.find.called

    assert write_mock.called
    kwargs = write_mock.call_args.kwargs
    assert kwargs.get("module_key") == "autogen.persistence.mongo_adapter.invalid_object_id_fallbacks"
    counters = kwargs.get("counters")
    assert isinstance(counters, dict)
    assert counters.get("generation_id") == 1
