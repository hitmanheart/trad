# 文件路径: tests/zservices/autogen/persistence/test_mongo_adapter_compatibility.py
# 文件名: test_mongo_adapter_compatibility.py
# 功能: MongoPersistenceAdapter 向后兼容契约测试（db_name 参数别名 + 输入口径错误证据化）

from __future__ import annotations

from unittest.mock import MagicMock, patch

from zservices.autogen.persistence.mongo_adapter import MongoPersistenceAdapter


@patch("zservices.autogen.persistence.mongo_adapter.MongoClient")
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


@patch("zservices.autogen.persistence.mongo_adapter.MongoClient")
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


@patch("zservices.autogen.persistence.mongo_adapter.MongoClient")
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

    with patch("zservices.autogen.persistence.mongo_adapter.write_legacy_fallback_evidence") as write_mock:
        got = adapter.get_generation_results(generation_id="not-a-valid-objectid")

    assert got == []
    assert not mock_collection.find.called

    assert write_mock.called
    kwargs = write_mock.call_args.kwargs
    assert kwargs.get("module_key") == "zservices.autogen.persistence.mongo_adapter.invalid_object_id_fallbacks"
    counters = kwargs.get("counters")
    assert isinstance(counters, dict)
    assert counters.get("generation_id") == 1
