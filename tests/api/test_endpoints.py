#!/usr/bin/env python3
"""API endpoints tests."""

from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

from zapi.main import app
from zapi.endpoints import evolution


def _reset_db_singleton() -> None:
    """测试隔离：确保每个用例使用新的（可被 patch 的）DB 适配器实例。"""
    evolution._DB_ADAPTER_SINGLETON = None  # type: ignore[attr-defined]


class TestAPIEndpoints:
    """Test API endpoints functionality."""

    def setup_method(self):
        """Set up test environment."""
        self.client = TestClient(app)
        self.mock_db = Mock()
        _reset_db_singleton()

    @patch("zapi.endpoints.evolution.get_db_adapter")
    def test_get_all_runs_success(self, mock_get_db):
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
    def test_get_all_runs_not_found(self, mock_get_db):
        """Test get all runs - not found case."""
        mock_get_db.return_value.get_all_runs.return_value = []

        response = self.client.get("/api/v1/runs")

        assert response.status_code == 404
        assert "No evolution runs found" in response.json()["detail"]

    @patch("zapi.endpoints.evolution.get_db_adapter")
    def test_get_generations_for_run_success(self, mock_get_db):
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
    def test_get_generations_for_run_not_found(self, mock_get_db):
        """Test get generations for run - not found case."""
        run_id = "nonexistent_run"
        mock_get_db.return_value.get_generations_by_run_id.return_value = []

        response = self.client.get(f"/api/v1/runs/{run_id}/generations")

        assert response.status_code == 404
        assert f"No generations found for run_id {run_id}" in response.json()["detail"]

    @patch("zapi.endpoints.evolution.get_db_adapter")
    def test_get_best_strategy_for_generation_success(self, mock_get_db):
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
    def test_get_best_strategy_for_generation_not_found(self, mock_get_db):
        """Test get best strategy for generation - not found case."""
        generation_id = "nonexistent_gen"
        mock_get_db.return_value.get_best_strategy_by_generation_id.return_value = None

        response = self.client.get(f"/api/v1/generations/{generation_id}/best_strategy")

        assert response.status_code == 404

    def test_root_endpoint(self):
        """Test root endpoint."""
        response = self.client.get("/")

        assert response.status_code == 200
        assert response.json() == {"message": "Welcome to the Trading System API"}

    @patch("zapi.endpoints.evolution.get_db_adapter")
    def test_db_adapter_singleton(self, mock_get_db):
        """Test database adapter singleton pattern."""
        # Multiple calls should return the same instance
        from zapi.endpoints import get_db_adapter

        adapter1 = get_db_adapter()
        adapter2 = get_db_adapter()

        # Verify singleton behavior (via mock call count verification)
        assert adapter1 is adapter2


class TestAPIErrorHandling:
    """Test API error handling."""

    def setup_method(self):
        """Set up test environment."""
        self.client = TestClient(app)
        _reset_db_singleton()

    @patch("zapi.endpoints.evolution.get_db_adapter")
    def test_database_connection_error(self, mock_get_db):
        """Test database connection error handling."""
        mock_get_db.side_effect = Exception("Database connection failed")

        response = self.client.get("/api/v1/runs")

        # Should return 500 internal server error
        assert response.status_code == 500

    @patch("zapi.endpoints.evolution.get_db_adapter")
    def test_invalid_run_id_format(self, mock_get_db):
        """Test invalid run ID format."""
        invalid_run_id = "invalid@id#format"
        mock_get_db.return_value.get_generations_by_run_id.return_value = []

        response = self.client.get(f"/api/v1/runs/{invalid_run_id}/generations")

        assert response.status_code == 404


class TestAPIIntegration:
    """Test API integration functionality."""

    def setup_method(self):
        """Set up test environment."""
        self.client = TestClient(app)
        _reset_db_singleton()

    def test_api_documentation_available(self):
        """Test API documentation availability."""
        response = self.client.get("/docs")
        assert response.status_code == 200

    def test_openapi_schema_available(self):
        """Test OpenAPI schema availability."""
        response = self.client.get("/openapi.json")
        assert response.status_code == 200

        schema = response.json()
        assert "openapi" in schema
        assert "info" in schema
        assert schema["info"]["title"] == "Trading System API"


def test_api_endpoints_get_db_adapter_delegates_to_zapi():
    """迁移期兼容入口不应成为独立 patch 点：应动态委托到 zapi.endpoints.evolution.get_db_adapter。"""
    import warnings
    from unittest.mock import Mock, patch

    from api import endpoints as api_endpoints

    api_endpoints._DEPRECATION_WARNED = False  # type: ignore[attr-defined]
    sentinel = Mock(name="db_adapter")

    with patch("zapi.endpoints.evolution.get_db_adapter", return_value=sentinel):
        with warnings.catch_warnings(record=True) as w:
            warnings.simplefilter("always", DeprecationWarning)
            got = api_endpoints.get_db_adapter()

        assert got is sentinel
        assert any(issubclass(x.category, DeprecationWarning) for x in w)


if __name__ == "__main__":
    import unittest

    unittest.main()
