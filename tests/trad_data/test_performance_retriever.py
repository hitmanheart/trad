"""Test methods"""

from unittest.mock import MagicMock, patch

import pandas as pd
import pytest
from pymongo.errors import ConnectionFailure

from trad_data.performance_retriever import PerformanceRetriever


@pytest.fixture
def db_config():
    """Provides a standard database configuration for tests."""
    return {
        "host": "mock_mongo",
        "port": 27017,
        "database": "performance_db",
        "collection": "daily_metrics",
    }


@patch("trad_data.performance_retriever.MongoClient")
def test_connection_success(mock_mongo_client, db_config):
    """Test that the retriever connects to MongoDB successfully."""
    # Arrange

    mock_client = MagicMock()

    mock_mongo_client.return_value = mock_client

    # Act

    retriever = PerformanceRetriever(db_config=db_config)

    # Assert

    mock_mongo_client.assert_called_once_with(
        db_config["host"],
        db_config["port"],
        serverSelectionTimeoutMS=5000,
    )

    mock_client.admin.command.assert_called_once_with("ismaster")

    assert retriever.client is not None

    retriever.close()


@patch("trad_data.performance_retriever.MongoClient")
def test_connection_failure(mock_mongo_client, db_config):
    """Test that the retriever handles connection failures gracefully."""
    # Arrange

    mock_mongo_client.side_effect = ConnectionFailure("Mock connection error")

    # Act

    retriever = PerformanceRetriever(db_config=db_config)

    # Assert

    assert retriever.client is None


def test_retriever_disabled_without_config():
    """Test that the retriever is disabled if no config is provided."""
    retriever = PerformanceRetriever(db_config=None)

    assert retriever.client is None

    # Attempting to get performance should return an empty DataFrame without error

    df = retriever.get_performance("any_strategy")

    assert isinstance(df, pd.DataFrame)

    assert df.empty


@patch("trad_data.performance_retriever.MongoClient")
def test_get_performance_success(mock_mongo_client, db_config):
    """Test retrieving performance data for a strategy."""
    # Arrange

    mock_collection = MagicMock()

    mock_cursor = [
        {"_id": "id1", "date": "2023-01-01", "strategy_id": "champion_v1", "daily_return": 0.01},
        {"_id": "id2", "date": "2023-01-02", "strategy_id": "champion_v1", "daily_return": -0.005},
    ]

    mock_collection.find.return_value = mock_cursor

    mock_client = MagicMock()

    mock_client.__getitem__.return_value.__getitem__.return_value = mock_collection

    mock_mongo_client.return_value = mock_client

    retriever = PerformanceRetriever(db_config)

    # Act

    df = retriever.get_performance("champion_v1")

    # Assert

    mock_collection.find.assert_called_once_with({"strategy_id": "champion_v1"})

    assert not df.empty

    assert len(df) == 2

    assert "_id" not in df.columns

    assert "strategy_id" not in df.columns

    assert "daily_return" in df.columns

    assert df["daily_return"].iloc[0] == 0.01


@patch("trad_data.performance_retriever.MongoClient")
def test_get_performance_with_date_range(mock_mongo_client, db_config):
    """Test retrieving performance data with a date range."""
    # Arrange

    mock_collection = MagicMock()

    mock_collection.find.return_value = []  # The actual data doesn't matter for this test

    mock_client = MagicMock()

    mock_client.__getitem__.return_value.__getitem__.return_value = mock_collection

    mock_mongo_client.return_value = mock_client

    retriever = PerformanceRetriever(db_config)

    # Act

    start_date = "2023-01-01"

    end_date = "2023-01-31"

    retriever.get_performance("strategy_x", start_date=start_date, end_date=end_date)

    # Assert

    expected_query = {"strategy_id": "strategy_x", "date": {"$gte": start_date, "$lte": end_date}}

    mock_collection.find.assert_called_once_with(expected_query)


@patch("trad_data.performance_retriever.MongoClient")
def test_get_performance_no_data_found(mock_mongo_client, db_config):
    """Test that an empty DataFrame is returned when no data is found."""
    # Arrange

    mock_collection = MagicMock()

    mock_collection.find.return_value = []  # Simulate no data found

    mock_client = MagicMock()

    mock_client.__getitem__.return_value.__getitem__.return_value = mock_collection

    mock_mongo_client.return_value = mock_client

    retriever = PerformanceRetriever(db_config)

    # Act

    df = retriever.get_performance("non_existent_strategy")

    # Assert

    assert isinstance(df, pd.DataFrame)

    assert df.empty
