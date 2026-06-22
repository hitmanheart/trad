"""
文件路径：tests/fixtures/common.py
文件名：common.py
文件职责：提供全仓可复用的低副作用通用 pytest fixture，避免 tests/conftest.py 继续膨胀。
"""

from __future__ import annotations

import json
import logging
import shutil
import tempfile
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol
from unittest.mock import Mock

import pytest


class JsonFileWriter(Protocol):
    def __call__(self, path: Path, payload: dict[str, Any] | list[Any]) -> Path: ...


class JsonLinesFileWriter(Protocol):
    def __call__(self, path: Path, rows: list[dict[str, Any] | str]) -> Path: ...


def write_json_test_file(path: Path, payload: dict[str, Any] | list[Any]) -> Path:
    """Write deterministic JSON test data and return the written path."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def write_jsonl_test_file(path: Path, rows: list[dict[str, Any] | str]) -> Path:
    """Write deterministic JSONL test data; string rows are written as-is."""
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        row if isinstance(row, str) else json.dumps(row, ensure_ascii=False)
        for row in rows
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


@pytest.fixture
def json_file_writer() -> JsonFileWriter:
    """Reusable JSON writer for tests that only need stable local fixtures."""
    return write_json_test_file


@pytest.fixture
def jsonl_file_writer() -> JsonLinesFileWriter:
    """Reusable JSONL writer for tests that mix valid and invalid rows."""
    return write_jsonl_test_file


@pytest.fixture
def temp_dir() -> Iterator[str]:
    """Temporary directory fixture."""
    temp_dir = tempfile.mkdtemp()
    yield temp_dir
    shutil.rmtree(temp_dir, ignore_errors=True)


@pytest.fixture
def mock_redis_client() -> Mock:
    """Mock Redis client."""
    mock_client = Mock()
    mock_client.get.return_value = None
    mock_client.set.return_value = True
    mock_client.delete.return_value = 1
    mock_client.exists.return_value = False
    mock_client.ping.return_value = True
    return mock_client


@pytest.fixture
def mock_mongo_client() -> Mock:
    """Mock MongoDB client."""
    mock_client = Mock()
    mock_db = Mock()
    mock_collection = Mock()

    mock_client.__getitem__.return_value = mock_db
    mock_db.__getitem__.return_value = mock_collection

    mock_collection.find.return_value = []
    mock_collection.find_one.return_value = None
    mock_collection.insert_one.return_value = Mock(inserted_id="test_id")
    mock_collection.update_one.return_value = Mock(modified_count=1)
    mock_collection.delete_one.return_value = Mock(deleted_count=1)

    return mock_client


@pytest.fixture
def test_data() -> dict[str, list[object]]:
    """Test data fixture."""
    return {
        "symbols": ["AAPL", "GOOGL", "MSFT"],
        "dates": ["2023-01-01", "2023-01-02", "2023-01-03"],
        "prices": [150.0, 151.0, 149.0],
    }


@pytest.fixture
def sample_data() -> dict[str, object]:
    """Provide sample test data."""
    return {
        "test_key": "test_value",
        "timestamp": datetime.now().isoformat(),
        "data": [1, 2, 3, 4, 5],
    }


@pytest.fixture
def mock_logger() -> Mock:
    """Mock logger."""
    return Mock(spec=logging.Logger)


@pytest.fixture
def mock_database_service() -> Mock:
    """Mock database service."""
    mock_service = Mock()
    mock_service.get_market_data.return_value = []
    mock_service.save_signals.return_value = True
    mock_service.get_positions.return_value = []
    mock_service.update_position.return_value = True
    return mock_service


@pytest.fixture
def mock_trading_service() -> Mock:
    """Mock trading service."""
    mock_service = Mock()
    mock_service.place_order.return_value = {"order_id": "test_123", "status": "filled"}
    mock_service.cancel_order.return_value = True
    mock_service.get_account_info.return_value = {"balance": 100000, "available": 50000}
    return mock_service


@pytest.fixture
def mock_risk_service() -> Mock:
    """Mock risk management service."""
    mock_service = Mock()
    mock_service.check_risk.return_value = {"status": "pass", "risk_score": 0.3}
    mock_service.calculate_position_size.return_value = 1000
    mock_service.validate_order.return_value = True
    return mock_service


@pytest.fixture
def integration_test_environment(
    mock_database_service: Mock,
    mock_trading_service: Mock,
    mock_risk_service: Mock,
    complete_workflow_data: dict[str, object],
) -> dict[str, object]:
    """Integration test environment."""
    return {
        "database": mock_database_service,
        "trading": mock_trading_service,
        "risk": mock_risk_service,
        "test_data": complete_workflow_data,
        "config": complete_workflow_data["config"],
    }
