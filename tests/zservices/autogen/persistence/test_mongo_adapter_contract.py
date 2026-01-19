# 文件路径: tests/zservices/autogen/persistence/test_mongo_adapter_contract.py
# 文件名: test_mongo_adapter_contract.py
# 功能: MongoPersistenceAdapter 契约测试（输入错误 evidence + 稳定参数口径）

from __future__ import annotations

from unittest.mock import MagicMock, patch

from zservices.autogen.persistence.mongo_adapter import MongoPersistenceAdapter


@patch("zservices.autogen.persistence.mongo_adapter.MongoClient")
def test_database_name_used(mock_client):
    # 使用 database_name。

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
