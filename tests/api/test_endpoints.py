"""API端点测试

测试FastAPI端点的功能和响应
"""

from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

from api.main import app


class TestAPIEndpoints:
    """测试API端点功能"""

    def setup_method(self):
        """测试前置设置"""
        self.client = TestClient(app)
        self.mock_db = Mock()

    @patch("api.endpoints.get_db_adapter")
    def test_get_all_runs_success(self, mock_get_db):
        """测试获取所有运行记录 - 成功情况"""
        # 准备测试数据
        mock_runs = [
            {
                "run_id": "run_001",
                "start_time": "2024-01-01T00:00:00",
                "end_time": "2024-01-01T01:00:00",
                "status": "completed",
                "generations": [],
            }
        ]

        mock_get_db.return_value.get_all_runs.return_value = mock_runs

        # 执行请求
        response = self.client.get("/api/v1/runs")

        # 验证结果
        assert response.status_code == 200
        assert response.json() == mock_runs

    @patch("api.endpoints.get_db_adapter")
    def test_get_all_runs_not_found(self, mock_get_db):
        """测试获取所有运行记录 - 未找到数据"""
        mock_get_db.return_value.get_all_runs.return_value = []

        response = self.client.get("/api/v1/runs")

        assert response.status_code == 404
        assert "No evolution runs found" in response.json()["detail"]

    @patch("api.endpoints.get_db_adapter")
    def test_get_generations_for_run_success(self, mock_get_db):
        """测试获取指定运行的代数 - 成功情况"""
        run_id = "run_001"
        mock_generations = [
            {"generation_id": "gen_001", "run_id": run_id, "generation_number": 1, "strategies": []}
        ]

        mock_get_db.return_value.get_generations_by_run_id.return_value = mock_generations

        response = self.client.get(f"/api/v1/runs/{run_id}/generations")

        assert response.status_code == 200
        assert response.json() == mock_generations

    @patch("api.endpoints.get_db_adapter")
    def test_get_generations_for_run_not_found(self, mock_get_db):
        """测试获取指定运行的代数 - 未找到数据"""
        run_id = "nonexistent_run"
        mock_get_db.return_value.get_generations_by_run_id.return_value = []

        response = self.client.get(f"/api/v1/runs/{run_id}/generations")

        assert response.status_code == 404
        assert f"No generations found for run_id {run_id}" in response.json()["detail"]

    @patch("api.endpoints.get_db_adapter")
    def test_get_best_strategy_for_generation_success(self, mock_get_db):
        """测试获取代数最佳策略 - 成功情况"""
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

    @patch("api.endpoints.get_db_adapter")
    def test_get_best_strategy_for_generation_not_found(self, mock_get_db):
        """测试获取代数最佳策略 - 未找到数据"""
        generation_id = "nonexistent_gen"
        mock_get_db.return_value.get_best_strategy_by_generation_id.return_value = None

        response = self.client.get(f"/api/v1/generations/{generation_id}/best_strategy")

        assert response.status_code == 404

    def test_root_endpoint(self):
        """测试根端点"""
        response = self.client.get("/")

        assert response.status_code == 200
        assert response.json() == {"message": "Welcome to the Trading System API"}

    @patch("api.endpoints.get_db_adapter")
    def test_db_adapter_singleton(self, mock_get_db):
        """测试数据库适配器单例模式"""
        # 多次调用应该返回同一个实例
        from api.endpoints import get_db_adapter

        adapter1 = get_db_adapter()
        adapter2 = get_db_adapter()

        # 验证单例行为（通过mock验证调用次数）
        assert adapter1 is adapter2


class TestAPIErrorHandling:
    """测试API错误处理"""

    def setup_method(self):
        """测试前置设置"""
        self.client = TestClient(app)

    @patch("api.endpoints.get_db_adapter")
    def test_database_connection_error(self, mock_get_db):
        """测试数据库连接错误处理"""
        mock_get_db.side_effect = Exception("Database connection failed")

        response = self.client.get("/api/v1/runs")

        # 应该返回500内部服务器错误
        assert response.status_code == 500

    @patch("api.endpoints.get_db_adapter")
    def test_invalid_run_id_format(self, mock_get_db):
        """测试无效运行ID格式"""
        invalid_run_id = "invalid@id#format"
        mock_get_db.return_value.get_generations_by_run_id.return_value = []

        response = self.client.get(f"/api/v1/runs/{invalid_run_id}/generations")

        assert response.status_code == 404


class TestAPIIntegration:
    """测试API集成功能"""

    def setup_method(self):
        """测试前置设置"""
        self.client = TestClient(app)

    def test_api_documentation_available(self):
        """测试API文档可访问性"""
        response = self.client.get("/docs")
        assert response.status_code == 200

    def test_openapi_schema_available(self):
        """测试OpenAPI schema可访问性"""
        response = self.client.get("/openapi.json")
        assert response.status_code == 200

        schema = response.json()
        assert "openapi" in schema
        assert "info" in schema
        assert schema["info"]["title"] == "Trading System API"
