# 文件路径: tests/autogen/persistence/test_mongo_adapter_compatibility.py
# 文件名: test_mongo_adapter_compatibility.py
# 功能: MongoPersistenceAdapter 向后兼容契约测试（db_name 参数别名）

from __future__ import annotations

from unittest.mock import MagicMock, patch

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
