"""API端点测试模块

测试api/endpoints.py中定义的所有FastAPI端点，包括：
- 获取所有进化运行列表
- 获取特定运行的代列表
- 获取特定代的最佳策略
"""

from datetime import datetime
from unittest.mock import Mock, patch

import pytest
from fastapi import HTTPException

from api.endpoints import get_db_adapter, router
from api.models.evolution_models import EvolutionRun, Generation, Strategy
from autogen.persistence.mongo_adapter import MongoPersistenceAdapter


class TestGetDbAdapter:
    """测试数据库适配器依赖注入"""

    def test_get_db_adapter_yields_instance(self):
        """测试get_db_adapter返回MongoPersistenceAdapter实例"""
        with patch("api.endpoints.MongoPersistenceAdapter") as mock_adapter_class:
            mock_adapter = Mock()
            mock_adapter_class.return_value = mock_adapter

            # 获取生成器
            generator = get_db_adapter()

            # 测试yield的值
            db_instance = next(generator)
            assert db_instance == mock_adapter

            # 测试finally块中的close调用
            try:
                next(generator)
            except StopIteration:
                pass

            mock_adapter.close.assert_called_once()

    def test_get_db_adapter_closes_on_exception(self):
        """测试异常情况下数据库连接正确关闭"""
        with patch("api.endpoints.MongoPersistenceAdapter") as mock_adapter_class:
            mock_adapter = Mock()
            mock_adapter_class.return_value = mock_adapter

            generator = get_db_adapter()
            next(generator)  # 获取实例

            # 模拟异常
            try:
                generator.throw(Exception("Test exception"))
            except Exception:
                pass

            # 验证close被调用
            mock_adapter.close.assert_called_once()


class TestGetAllRuns:
    """测试获取所有进化运行端点"""

    def setup_method(self):
        """设置测试环境"""
        self.mock_db = Mock(spec=MongoPersistenceAdapter)

        # 创建测试数据
        self.sample_runs = [
            EvolutionRun(
                run_id="run_001",
                start_time=datetime(2024, 1, 1, 10, 0, 0),
                end_time=datetime(2024, 1, 1, 12, 0, 0),
                status="completed",
                generations=[],
            ),
            EvolutionRun(
                run_id="run_002",
                start_time=datetime(2024, 1, 2, 10, 0, 0),
                end_time=None,
                status="running",
                generations=[],
            ),
        ]

    def test_get_all_runs_success(self):
        """测试成功获取所有运行"""
        from api.endpoints import get_all_runs

        # 模拟数据库返回
        self.mock_db.get_all_runs.return_value = self.sample_runs

        # 调用端点
        result = get_all_runs(self.mock_db)

        # 验证结果
        assert result == self.sample_runs
        assert len(result) == 2
        assert result[0].run_id == "run_001"
        assert result[1].run_id == "run_002"

        # 验证数据库调用
        self.mock_db.get_all_runs.assert_called_once()

    def test_get_all_runs_empty_result(self):
        """测试没有找到运行时抛出404异常"""
        from api.endpoints import get_all_runs

        # 模拟数据库返回空列表
        self.mock_db.get_all_runs.return_value = []

        # 验证抛出HTTPException
        with pytest.raises(HTTPException) as exc_info:
            get_all_runs(self.mock_db)

        assert exc_info.value.status_code == 404
        assert "No evolution runs found" in str(exc_info.value.detail)

    def test_get_all_runs_none_result(self):
        """测试数据库返回None时抛出404异常"""
        from api.endpoints import get_all_runs

        # 模拟数据库返回None
        self.mock_db.get_all_runs.return_value = None

        # 验证抛出HTTPException
        with pytest.raises(HTTPException) as exc_info:
            get_all_runs(self.mock_db)

        assert exc_info.value.status_code == 404
        assert "No evolution runs found" in str(exc_info.value.detail)


class TestGetGenerationsForRun:
    """测试获取特定运行的代列表端点"""

    def setup_method(self):
        """设置测试环境"""
        self.mock_db = Mock(spec=MongoPersistenceAdapter)

        # 创建测试数据
        self.sample_generations = [
            Generation(
                generation_id="gen_001", run_id="run_001", generation_number=1, strategies=[]
            ),
            Generation(
                generation_id="gen_002", run_id="run_001", generation_number=2, strategies=[]
            ),
        ]

    def test_get_generations_for_run_success(self):
        """测试成功获取特定运行的代列表"""
        from api.endpoints import get_generations_for_run

        run_id = "run_001"

        # 模拟数据库返回
        self.mock_db.get_generations_by_run_id.return_value = self.sample_generations

        # 调用端点
        result = get_generations_for_run(run_id, self.mock_db)

        # 验证结果
        assert result == self.sample_generations
        assert len(result) == 2
        assert all(gen.run_id == run_id for gen in result)

        # 验证数据库调用
        self.mock_db.get_generations_by_run_id.assert_called_once_with(run_id)

    def test_get_generations_for_run_empty_result(self):
        """测试没有找到代时抛出404异常"""
        from api.endpoints import get_generations_for_run

        run_id = "nonexistent_run"

        # 模拟数据库返回空列表
        self.mock_db.get_generations_by_run_id.return_value = []

        # 验证抛出HTTPException
        with pytest.raises(HTTPException) as exc_info:
            get_generations_for_run(run_id, self.mock_db)

        assert exc_info.value.status_code == 404
        assert f"No generations found for run_id {run_id}" in str(exc_info.value.detail)

    def test_get_generations_for_run_none_result(self):
        """测试数据库返回None时抛出404异常"""
        from api.endpoints import get_generations_for_run

        run_id = "run_001"

        # 模拟数据库返回None
        self.mock_db.get_generations_by_run_id.return_value = None

        # 验证抛出HTTPException
        with pytest.raises(HTTPException) as exc_info:
            get_generations_for_run(run_id, self.mock_db)

        assert exc_info.value.status_code == 404
        assert f"No generations found for run_id {run_id}" in str(exc_info.value.detail)


class TestGetBestStrategyForGeneration:
    """测试获取特定代的最佳策略端点"""

    def setup_method(self):
        """设置测试环境"""
        self.mock_db = Mock(spec=MongoPersistenceAdapter)

        # 创建测试数据
        self.sample_strategy = Strategy(
            strategy_id="strategy_001",
            code="def strategy(): return 'buy'",
            fitness=0.85,
            metrics={"return": 0.15, "sharpe_ratio": 1.2, "max_drawdown": 0.05},
        )

    def test_get_best_strategy_for_generation_success(self):
        """测试成功获取特定代的最佳策略"""
        from api.endpoints import get_best_strategy_for_generation

        generation_id = "gen_001"

        # 模拟数据库返回
        self.mock_db.get_best_strategy_by_generation_id.return_value = self.sample_strategy

        # 调用端点
        result = get_best_strategy_for_generation(generation_id, self.mock_db)

        # 验证结果
        assert result == self.sample_strategy
        assert result.strategy_id == "strategy_001"
        assert result.fitness == 0.85
        assert "return" in result.metrics

        # 验证数据库调用
        self.mock_db.get_best_strategy_by_generation_id.assert_called_once_with(generation_id)

    def test_get_best_strategy_for_generation_not_found(self):
        """测试没有找到策略时抛出404异常"""
        from api.endpoints import get_best_strategy_for_generation

        generation_id = "nonexistent_gen"

        # 模拟数据库返回None
        self.mock_db.get_best_strategy_by_generation_id.return_value = None

        # 验证抛出HTTPException
        with pytest.raises(HTTPException) as exc_info:
            get_best_strategy_for_generation(generation_id, self.mock_db)

        assert exc_info.value.status_code == 404
        assert f"No strategy found for generation_id {generation_id}" in str(exc_info.value.detail)

    def test_get_best_strategy_for_generation_empty_strategy(self):
        """测试数据库返回空策略时抛出404异常"""
        from api.endpoints import get_best_strategy_for_generation

        generation_id = "gen_001"

        # 模拟数据库返回空字典或空对象
        self.mock_db.get_best_strategy_by_generation_id.return_value = {}

        # 验证抛出HTTPException
        with pytest.raises(HTTPException) as exc_info:
            get_best_strategy_for_generation(generation_id, self.mock_db)

        assert exc_info.value.status_code == 404
        assert f"No strategy found for generation_id {generation_id}" in str(exc_info.value.detail)


class TestEndpointsIntegration:
    """端点集成测试"""

    def test_router_includes_all_endpoints(self):
        """测试路由器包含所有预期的端点"""
        # 获取路由器中的所有路由
        routes = router.routes

        # 验证路由数量和路径
        route_paths = [route.path for route in routes]

        expected_paths = [
            "/runs",
            "/runs/{run_id}/generations",
            "/generations/{generation_id}/best_strategy",
        ]

        for expected_path in expected_paths:
            assert expected_path in route_paths

    def test_endpoints_have_correct_methods(self):
        """测试端点使用正确的HTTP方法"""
        routes = router.routes

        for route in routes:
            # 所有端点都应该是GET方法
            assert "GET" in route.methods

    def test_endpoints_have_response_models(self):
        """测试端点定义了正确的响应模型"""
        routes = router.routes

        # 检查每个路由是否有响应模型
        for route in routes:
            if hasattr(route, "response_model"):
                assert route.response_model is not None
