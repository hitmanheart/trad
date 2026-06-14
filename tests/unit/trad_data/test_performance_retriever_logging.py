"""
文件路径：tests/unit/trad_data/test_performance_retriever_logging.py
文件名：test_performance_retriever_logging.py
文件职责：验证 trad_data.performance_retriever 的连接与查询路径使用参数化日志。
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pandas as pd
import pytest
from pymongo.errors import ConnectionFailure, PyMongoError

from trad_data import performance_retriever as performance_retriever_module
from trad_data.performance_retriever import PerformanceRetriever


@pytest.fixture
def db_config() -> dict[str, object]:
    return {
        "host": "mock_mongo",
        "port": 27017,
        "database": "performance_db",
        "collection": "daily_metrics",
    }


@patch("trad_data.performance_retriever.MongoClient")
def test_connect_logs_info_on_success(mock_mongo_client, db_config) -> None:
    mock_client = MagicMock()
    mock_mongo_client.return_value = mock_client

    with patch.object(performance_retriever_module.logger, "info") as mock_info:
        retriever = PerformanceRetriever(db_config=db_config)

    assert retriever.client is not None
    mock_info.assert_called_once_with("成功连接到性能数据库: %s:%s", "mock_mongo", 27017)


@patch("trad_data.performance_retriever.MongoClient")
def test_connect_logs_error_on_failure(mock_mongo_client, db_config) -> None:
    error = ConnectionFailure("Mock connection error")
    mock_mongo_client.side_effect = error

    with patch.object(performance_retriever_module.logger, "error") as mock_error:
        retriever = PerformanceRetriever(db_config=db_config)

    assert retriever.client is None
    mock_error.assert_called_once_with("连接性能数据库失败: %s", error, exc_info=True)


@patch("trad_data.performance_retriever.MongoClient")
def test_get_performance_logs_warning_when_no_data_found(mock_mongo_client, db_config) -> None:
    mock_collection = MagicMock()
    mock_collection.find.return_value = []
    mock_client = MagicMock()
    mock_client.__getitem__.return_value.__getitem__.return_value = mock_collection
    mock_mongo_client.return_value = mock_client
    retriever = PerformanceRetriever(db_config)

    with patch.object(performance_retriever_module.logger, "warning") as mock_warning:
        out = retriever.get_performance("missing_strategy")

    assert isinstance(out, pd.DataFrame)
    assert out.empty
    mock_warning.assert_called_once_with(
        "在数据库中未找到策略ID为 '%s' 的性能数据。",
        "missing_strategy",
    )


@patch("trad_data.performance_retriever.MongoClient")
def test_get_performance_logs_warning_when_daily_return_missing(mock_mongo_client, db_config) -> None:
    mock_collection = MagicMock()
    mock_collection.find.return_value = [{"_id": "1", "strategy_id": "s1", "date": "2024-01-01"}]
    mock_client = MagicMock()
    mock_client.__getitem__.return_value.__getitem__.return_value = mock_collection
    mock_mongo_client.return_value = mock_client
    retriever = PerformanceRetriever(db_config)

    with patch.object(performance_retriever_module.logger, "warning") as mock_warning:
        out = retriever.get_performance("s1")

    assert "daily_return" not in out.columns
    mock_warning.assert_called_once_with(
        "策略 '%s' 的性能数据中缺少 'daily_return' 字段。",
        "s1",
    )


@patch("trad_data.performance_retriever.MongoClient")
def test_get_performance_logs_error_on_query_failure(mock_mongo_client, db_config) -> None:
    mock_collection = MagicMock()
    error = PyMongoError("query failed")
    mock_collection.find.side_effect = error
    mock_client = MagicMock()
    mock_client.__getitem__.return_value.__getitem__.return_value = mock_collection
    mock_mongo_client.return_value = mock_client
    retriever = PerformanceRetriever(db_config)

    with patch.object(performance_retriever_module.logger, "error") as mock_error:
        out = retriever.get_performance("s2")

    assert out.empty
    mock_error.assert_called_once_with(
        "从数据库检索策略 '%s' 的性能数据时出错: %s",
        "s2",
        error,
        exc_info=True,
    )
