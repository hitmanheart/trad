#!/usr/bin/env python3
"""API endpoints tests."""

from __future__ import annotations

import ast
from pathlib import Path
from unittest.mock import Mock, patch

import pytest
from fastapi.testclient import TestClient
from pymongo.errors import ServerSelectionTimeoutError

from zapi.adapters.mongo_persistence import EvolutionDatabaseUnavailableError, MongoPersistenceAdapter
from zapi.endpoints import evolution
from zapi.main import app
from zinfra.di.bootstrap import reset_container
from zinfra.di.container import Container


def test_mongo_persistence_adapter_does_not_expose_local_singleton() -> None:
    tree = ast.parse(Path("zapi/adapters/mongo_persistence.py").read_text(encoding="utf-8"))
    function_names = {
        node.name
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    assigned_names = {
        target.id
        for node in ast.walk(tree)
        if isinstance(node, ast.Assign)
        for target in node.targets
        if isinstance(target, ast.Name)
    }

    assert "get_db_adapter" not in function_names
    assert "_db_adapter_instance" not in assigned_names


def _reset_and_register_evolution_api_dependencies() -> None:
    """测试隔离：重置 DI 后恢复 evolution API 依赖注册。"""
    reset_container()
    evolution.register_evolution_api_dependencies(Container.get_instance())


def test_mongo_adapter_maps_ping_failure_to_backend_unavailable() -> None:
    adapter = MongoPersistenceAdapter.__new__(MongoPersistenceAdapter)
    adapter.client = Mock()
    adapter.client.admin.command.side_effect = ServerSelectionTimeoutError("MongoDB unavailable")

    with pytest.raises(EvolutionDatabaseUnavailableError):
        adapter.ping()


def test_mongo_adapter_maps_query_failure_to_backend_unavailable() -> None:
    adapter = MongoPersistenceAdapter.__new__(MongoPersistenceAdapter)
    adapter.collection = Mock()
    adapter.collection.aggregate.side_effect = ServerSelectionTimeoutError("MongoDB unavailable")

    with pytest.raises(EvolutionDatabaseUnavailableError):
        adapter.get_all_runs()


@pytest.mark.parametrize(
    ("method_name", "collection_method", "args"),
    [
        ("get_generations_by_run_id", "find", ("run-1",)),
        ("get_best_strategy_by_generation_id", "find_one", ("507f1f77bcf86cd799439011",)),
    ],
)
def test_mongo_adapter_maps_all_record_read_failures_to_backend_unavailable(
    method_name: str,
    collection_method: str,
    args: tuple[str, ...],
) -> None:
    adapter = MongoPersistenceAdapter.__new__(MongoPersistenceAdapter)
    adapter.collection = Mock()
    getattr(adapter.collection, collection_method).side_effect = ServerSelectionTimeoutError("MongoDB unavailable")

    with pytest.raises(EvolutionDatabaseUnavailableError, match="MongoDB unavailable"):
        getattr(adapter, method_name)(*args)


class TestAPIEndpoints:
    """Test API endpoints functionality."""

    def setup_method(self) -> None:
        """Set up test environment."""
        self.client = TestClient(app)
        self.mock_db = Mock()
        _reset_and_register_evolution_api_dependencies()

    @patch("zapi.endpoints.evolution.get_db_adapter")
    def test_get_all_runs_success(self, mock_get_db: Mock) -> None:
        """Test get all runs - success case."""
        # Prepare test data
        mock_runs = [
            {
                "run_id": "run_001",
                "start_time": "2024-01-01T00:00:00",
                "end_time": "2024-01-01T01:00:00",
                "status": "completed",
                "generations": [],
            },
        ]

        mock_get_db.return_value.get_all_runs.return_value = mock_runs

        # Execute request
        response = self.client.get("/api/v1/runs")

        # Verify result
        assert response.status_code == 200
        assert response.json() == mock_runs

    @patch("zapi.endpoints.evolution.get_db_adapter")
    def test_get_all_runs_not_found(self, mock_get_db: Mock) -> None:
        """Test get all runs - not found case."""
        mock_get_db.return_value.get_all_runs.return_value = []

        response = self.client.get("/api/v1/runs")

        assert response.status_code == 404
        assert "No evolution runs found" in response.json()["detail"]

    @patch("zapi.endpoints.evolution.get_db_adapter")
    def test_get_generations_for_run_success(self, mock_get_db: Mock) -> None:
        """Test get generations for run - success case."""
        run_id = "run_001"
        mock_generations = [
            {
                "generation_id": "gen_001",
                "run_id": run_id,
                "generation_number": 1,
                "strategies": [],
            },
        ]

        mock_get_db.return_value.get_generations_by_run_id.return_value = mock_generations

        response = self.client.get(f"/api/v1/runs/{run_id}/generations")

        assert response.status_code == 200
        assert response.json() == mock_generations

    @patch("zapi.endpoints.evolution.get_db_adapter")
    def test_get_generations_for_run_not_found(self, mock_get_db: Mock) -> None:
        """Test get generations for run - not found case."""
        run_id = "nonexistent_run"
        mock_get_db.return_value.get_generations_by_run_id.return_value = []

        response = self.client.get(f"/api/v1/runs/{run_id}/generations")

        assert response.status_code == 404
        assert f"No generations found for run_id {run_id}" in response.json()["detail"]

    @patch("zapi.endpoints.evolution.get_db_adapter")
    def test_get_best_strategy_for_generation_success(self, mock_get_db: Mock) -> None:
        """Test get best strategy for generation - success case."""
        generation_id = "gen_001"
        mock_strategy = {
            "strategy_id": "strategy_001",
            "code": "def strategy(): pass",
            "fitness": 0.95,
            "metrics": {"return": 0.15, "sharpe": 1.2},
        }

        mock_get_db.return_value.get_best_strategy_by_generation_id.return_value = mock_strategy

        response = self.client.get(f"/api/v1/generations/{generation_id}/best_strategy")

        assert response.status_code == 200
        assert response.json() == mock_strategy

    @patch("zapi.endpoints.evolution.get_db_adapter")
    def test_get_best_strategy_for_generation_not_found(self, mock_get_db: Mock) -> None:
        """Test get best strategy for generation - not found case."""
        generation_id = "nonexistent_gen"
        mock_get_db.return_value.get_best_strategy_by_generation_id.return_value = None

        response = self.client.get(f"/api/v1/generations/{generation_id}/best_strategy")

        assert response.status_code == 404

    def test_root_endpoint(self) -> None:
        """Test root endpoint."""
        response = self.client.get("/")

        assert response.status_code == 200
        assert response.json() == {"message": "Welcome to the Trading System API"}

    def test_liveness_health_does_not_require_database(self) -> None:
        response = self.client.get("/health")

        assert response.status_code == 200
        assert response.json() == {"status": "ok", "version": "1.0.0"}

    @patch("zapi.endpoints.evolution.get_db_adapter")
    def test_readiness_reports_mongodb_ready(self, mock_get_db: Mock) -> None:
        response = self.client.get("/readyz")

        assert response.status_code == 200
        assert response.json() == {"status": "ready", "dependency": "mongodb"}
        mock_get_db.return_value.ping.assert_called_once_with()

    @patch("zapi.endpoints.evolution.get_db_adapter")
    def test_readiness_reports_mongodb_unavailable(self, mock_get_db: Mock) -> None:
        mock_get_db.return_value.ping.side_effect = EvolutionDatabaseUnavailableError("MongoDB unavailable")

        response = self.client.get("/readyz")

        assert response.status_code == 503
        assert response.json()["detail"] == "Evolution database unavailable"

    def test_db_adapter_singleton(self) -> None:
        """Test endpoint dependency resolves a stable adapter instance via DI."""
        from zapi.endpoints.evolution import get_db_adapter

        expected = Mock()
        Container.get_instance().register_instance(
            evolution.EVOLUTION_DB_ADAPTER_DI_KEY,
            expected,
            allow_override=True,
        )

        adapter1 = get_db_adapter()
        adapter2 = get_db_adapter()

        assert adapter1 is expected
        assert adapter2 is expected


class TestAPIErrorHandling:
    """Test API error handling."""

    def setup_method(self) -> None:
        """Set up test environment."""
        self.client = TestClient(app, raise_server_exceptions=False)
        _reset_and_register_evolution_api_dependencies()

    @patch("zapi.endpoints.evolution.get_db_adapter")
    def test_database_connection_error(self, mock_get_db: Mock) -> None:
        """Test database connection error handling."""
        mock_get_db.side_effect = Exception("Database connection failed")

        response = self.client.get("/api/v1/runs")

        # 使用 global exception handler 返回 HTTP 500，而不是让 TestClient 直接抛异常。
        assert response.status_code == 500

    @patch("zapi.endpoints.evolution.get_db_adapter")
    def test_mongodb_unavailable_is_not_reported_as_not_found(self, mock_get_db: Mock) -> None:
        mock_get_db.return_value.get_all_runs.side_effect = EvolutionDatabaseUnavailableError("MongoDB unavailable")

        response = self.client.get("/api/v1/runs")

        assert response.status_code == 503
        assert response.json()["detail"] == "Evolution database unavailable"

    @patch("zapi.endpoints.evolution.get_db_adapter")
    def test_invalid_run_id_format(self, mock_get_db: Mock) -> None:
        """Test invalid run ID format."""
        invalid_run_id = "invalid@id#format"
        mock_get_db.return_value.get_generations_by_run_id.return_value = []

        response = self.client.get(f"/api/v1/runs/{invalid_run_id}/generations")

        assert response.status_code == 404


class TestAPIIntegration:
    """Test API integration functionality."""

    def setup_method(self) -> None:
        """Set up test environment."""
        self.client = TestClient(app)
        _reset_and_register_evolution_api_dependencies()

    def test_api_documentation_available(self) -> None:
        """Test API documentation availability."""
        response = self.client.get("/docs")
        assert response.status_code == 200

    def test_openapi_schema_available(self) -> None:
        """Test OpenAPI schema availability."""
        response = self.client.get("/openapi.json")
        assert response.status_code == 200

        schema = response.json()
        assert "openapi" in schema
        assert "info" in schema
        assert schema["info"]["title"] == "Trading System API"


if __name__ == "__main__":
    import unittest

    unittest.main()
