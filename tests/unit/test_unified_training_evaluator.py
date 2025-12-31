"""
UnifiedTrainingEvaluator 单元测试

测试评估协调器的核心功能：
1. 评估器路由和选择
2. 请求标准化
3. 结果格式统一
4. 异常处理和降级
5. 配置验证
6. 新增公共方法测试（calculate_performance_metrics, evaluate_rl_model等）
"""

from unittest.mock import Mock, patch

import numpy as np
import pandas as pd
import pytest

from share.contracts.evaluation_contracts import (
    EvaluationConfig,
    EvaluationMode,
    EvaluationRequest,
    EvaluationResponse,
    EvaluatorType,
)
from share.contracts.unified_evaluator_schema import (
    PerformanceMetrics,
)
from strategies.ai_traders.unified_training_evaluator import UnifiedTrainingEvaluator


class TestUnifiedTrainingEvaluator:
    """UnifiedTrainingEvaluator 主要功能测试"""

    @pytest.fixture
    def evaluator(self):
        """创建评估器实例"""
        return UnifiedTrainingEvaluator()

    @pytest.fixture
    def sample_config(self):
        """创建示例配置"""
        return EvaluationConfig(
            evaluator_type=EvaluatorType.SSOT,
            evaluation_mode=EvaluationMode.TRAINING,
            symbol="000001.SZ",
            start_date="2023-01-01",
            end_date="2023-12-31",
            initial_capital=100000.0,
        )

    @pytest.fixture
    def sample_request(self, sample_config):
        """创建示例请求"""
        return EvaluationRequest(config=sample_config)

    @pytest.fixture
    def sample_portfolio_history(self):
        """创建示例投资组合历史数据"""
        np.random.seed(42)
        dates = pd.date_range(start="2023-01-01", periods=252, freq="D")
        returns = np.random.normal(0.0008, 0.02, 252)
        portfolio_values = np.cumprod(1 + returns) * 100000

        return pd.DataFrame(
            {
                "timestamp": dates,
                "portfolio_value": portfolio_values,
                "cash": np.random.uniform(0.1, 0.3, 252) * 100000,
                "positions": [{"AAPL": np.random.uniform(0.1, 0.5)} for _ in range(252)],
            }
        )

    @pytest.fixture
    def sample_trade_history(self):
        """创建示例交易历史数据"""
        np.random.seed(42)
        return [
            {
                "timestamp": pd.Timestamp("2023-01-01") + pd.Timedelta(days=i * 10),
                "symbol": "AAPL",
                "action": "buy" if i % 2 == 0 else "sell",
                "quantity": np.random.randint(10, 100),
                "price": np.random.uniform(150, 200),
                "commission": 1.0,
            }
            for i in range(25)
        ]

    def test_initialization(self, evaluator):
        """测试初始化"""
        assert evaluator is not None
        assert hasattr(evaluator, "_ssot_evaluator")
        assert hasattr(evaluator, "_backtest_engine")
        assert hasattr(evaluator, "_autogen_evaluator")

    def test_calculate_performance_metrics_normal_case(
        self, evaluator, sample_portfolio_history, sample_trade_history
    ):
        """测试calculate_performance_metrics方法 - 正常情况"""
        # 设置固定随机种子确保结果可重用
        np.random.seed(42)

        # 从portfolio_history计算收益率序列
        portfolio_values = sample_portfolio_history["portfolio_value"]
        returns = portfolio_values.pct_change().dropna()

        result = evaluator.calculate_performance_metrics(returns)

        # 验证返回结果是字典
        assert isinstance(result, dict)

        # 验证包含核心性能指标
        expected_keys = [
            "total_return",
            "annualized_return",
            "volatility",
            "max_drawdown",
            "var_95",
            "cvar_95",
            "sharpe_ratio",
            "sortino_ratio",
            "calmar_ratio",
            "information_ratio",
            "recovery_factor",
            "stability_score",
            "skewness",
            "kurtosis",
        ]

        for key in expected_keys:
            assert key in result, f"缺少指标: {key}"
            assert isinstance(result[key], (int, float)), f"指标 {key} 类型错误"

        # 验证关键指标的合理性
        assert -1 <= result["total_return"] <= 10  # 总收益率在合理范围
        assert 0 <= result["volatility"] <= 5  # 波动率非负且合理
        assert result["max_drawdown"] <= 0  # 最大回撤为负数

    def test_calculate_performance_metrics_empty_data(self, evaluator):
        """测试calculate_performance_metrics方法 - 空数据情况"""
        empty_returns = pd.Series([], dtype=float)

        result = evaluator.calculate_performance_metrics(empty_returns)

        # 验证返回结果是字典
        assert isinstance(result, dict)

        # 验证空数据时的默认值
        assert result["total_return"] == 0.0
        assert result["annualized_return"] == 0.0
        assert result["volatility"] == 0.0
        assert result["max_drawdown"] == 0.0

    def test_calculate_performance_metrics_edge_cases(self, evaluator):
        """测试calculate_performance_metrics方法 - 边界情况"""
        # 测试单一数据点
        single_return = pd.Series([0.01])
        result = evaluator.calculate_performance_metrics(single_return)
        assert isinstance(result, dict)
        assert abs(result["total_return"] - 0.01) < 1e-10  # 使用容差断言

        # 测试全零收益
        zero_returns = pd.Series([0.0] * 10)
        result = evaluator.calculate_performance_metrics(zero_returns)
        assert isinstance(result, dict)
        assert result["total_return"] == 0.0
        assert result["volatility"] == 0.0

        # 测试极端负收益率
        negative_returns = pd.Series([-0.1] * 5)
        result = evaluator.calculate_performance_metrics(negative_returns)
        assert isinstance(result, dict)
        assert result["total_return"] < 0
        assert result["max_drawdown"] < 0

    @patch("strategies.ai_traders.unified_training_evaluator.HAS_RL_SUPPORT", True)
    def test_evaluate_rl_model_with_support(self, evaluator):
        """测试evaluate_rl_model方法 - 有RL支持"""
        # 模拟RL模型和环境
        mock_model = Mock()
        mock_env = Mock()
        episodes = 10

        # 模拟_evaluate_rl_model的返回值
        with patch.object(evaluator, "_evaluate_rl_model") as mock_evaluate:
            expected_result = {
                "total_return": 0.15,
                "sharpe_ratio": 1.2,
                "max_drawdown": -0.08,
                "portfolio_history": {"mock": "data"},
                "trade_history": [{"mock": "trade"}],
                "evaluation_time": "2023-01-01T00:00:00",
            }
            mock_evaluate.return_value = expected_result

            result = evaluator.evaluate_rl_model(mock_model, mock_env, episodes)

            # 验证调用
            mock_evaluate.assert_called_once_with(mock_model, mock_env, {"episodes": episodes})

            # 验证返回结果
            assert isinstance(result, dict)
            assert "total_return" in result
            assert "sharpe_ratio" in result
            assert result == expected_result

    @patch("strategies.ai_traders.unified_training_evaluator.HAS_RL_SUPPORT", False)
    def test_evaluate_rl_model_without_support(self, evaluator):
        """测试evaluate_rl_model方法 - 无RL支持"""
        mock_model = Mock()
        mock_env = Mock()
        episodes = 10

        # 应该返回模拟结果而不是抛出异常
        result = evaluator.evaluate_rl_model(mock_model, mock_env, episodes)

        # 验证返回的是字典类型的模拟结果
        assert isinstance(result, dict)
        assert result["model_type"] == "rl"
        assert result["episodes"] == episodes
        assert "performance_metrics" in result

    def test_evaluate_rl_model_parameter_validation(self, evaluator):
        """测试evaluate_rl_model方法 - 参数验证"""
        # 测试None参数
        result = evaluator.evaluate_rl_model(None, None, 5)
        assert isinstance(result, dict)

        # 测试负数episodes
        mock_model = Mock()
        mock_env = Mock()
        result = evaluator.evaluate_rl_model(mock_model, mock_env, -1)
        assert isinstance(result, dict)

    def test_evaluate_with_ssot_evaluator(self, evaluator, sample_request):
        """测试SSOT评估器路由"""
        # 注入 stub evaluator，禁止走“随机/模拟数据兜底”路径
        stub = Mock()
        stub.evaluate.return_value = {
            "success": True,
            "performance_metrics": PerformanceMetrics().to_dict(),
            "portfolio_history": [{"timestamp": "2023-01-01T00:00:00", "equity": 100000.0}],
            "trade_history": [
                {"timestamp": "2023-01-02T09:30:00", "symbol": "000001.SZ", "side": "buy", "qty": 1, "price": 10.0}
            ],
        }
        evaluator._ssot_evaluator = stub

        response = evaluator.evaluate(sample_request)

        # 验证响应基本结构
        assert isinstance(response, EvaluationResponse)
        assert response.is_success()
        assert response.result.evaluator_type == EvaluatorType.SSOT
        assert response.result.evaluation_mode == EvaluationMode.TRAINING

        # 验证统一性能指标存在且合理（22个字段）
        metrics = response.result.performance_metrics
        assert isinstance(metrics, PerformanceMetrics)

        # 验证收益指标
        assert hasattr(metrics, "total_return")
        assert hasattr(metrics, "annualized_return")
        assert hasattr(metrics, "cumulative_return")

        # 验证风险指标
        assert hasattr(metrics, "max_drawdown")
        assert hasattr(metrics, "volatility")
        assert hasattr(metrics, "downside_deviation")
        assert hasattr(metrics, "var_95")

        # 验证效率指标
        assert hasattr(metrics, "sharpe_ratio")
        assert hasattr(metrics, "sortino_ratio")
        assert hasattr(metrics, "calmar_ratio")
        assert hasattr(metrics, "information_ratio")

        # 验证稳定性指标
        assert hasattr(metrics, "win_rate")
        assert hasattr(metrics, "profit_factor")
        assert hasattr(metrics, "recovery_factor")
        assert hasattr(metrics, "stability_score")

        # 验证行为指标
        assert hasattr(metrics, "total_trades")
        assert hasattr(metrics, "winning_trades")
        assert hasattr(metrics, "losing_trades")
        assert hasattr(metrics, "avg_trade_duration")

        # 验证相对指标
        assert hasattr(metrics, "beta")
        assert hasattr(metrics, "alpha")

        # 验证指标值在合理范围
        assert isinstance(metrics.total_return, (int, float))
        assert isinstance(metrics.sharpe_ratio, (int, float))
        assert isinstance(metrics.max_drawdown, (int, float))
        assert 0 <= metrics.win_rate <= 1
        assert metrics.total_trades >= 0

        # 验证投资组合历史和交易历史存在
        assert response.result.portfolio_history is not None
        assert response.result.trade_history is not None
        assert len(response.result.trade_history) > 0

        # 验证元数据
        assert response.result.metadata is not None
        assert "evaluation_mode" in response.result.metadata
        assert response.result.metadata["evaluation_mode"] == "ssot"

    def test_evaluate_with_backtest_engine(self, evaluator, sample_config):
        """测试回测引擎路由"""
        sample_config.evaluator_type = EvaluatorType.BACKTEST
        request = EvaluationRequest(config=sample_config)

        # 注入 stub backtest engine，禁止走“随机/模拟数据兜底”路径
        stub = Mock()
        stub.run_backtest.return_value = {
            "success": True,
            "performance_metrics": PerformanceMetrics().to_dict(),
            "portfolio_history": [{"timestamp": "2023-01-01T00:00:00", "equity": 100000.0}],
            "trade_history": [
                {"timestamp": "2023-01-02T09:30:00", "symbol": "000001.SZ", "side": "buy", "qty": 1, "price": 10.0}
            ],
        }
        evaluator._backtest_engine = stub

        response = evaluator.evaluate(request)

        # 验证响应结构
        assert response.is_success()
        assert response.result.evaluator_type == EvaluatorType.BACKTEST

        # 验证统一性能指标存在且合理
        metrics = response.result.performance_metrics
        assert hasattr(metrics, "total_return")
        assert hasattr(metrics, "annualized_return")
        assert hasattr(metrics, "sharpe_ratio")
        assert hasattr(metrics, "max_drawdown")
        assert hasattr(metrics, "win_rate")
        assert hasattr(metrics, "total_trades")

        # 验证指标值在合理范围
        assert isinstance(metrics.total_return, (int, float))
        assert isinstance(metrics.sharpe_ratio, (int, float))
        assert isinstance(metrics.max_drawdown, (int, float))
        assert 0 <= metrics.win_rate <= 1
        assert metrics.total_trades >= 0

        # 验证投资组合历史和交易历史存在
        assert response.result.portfolio_history is not None
        assert response.result.trade_history is not None
        assert len(response.result.trade_history) > 0

        # 验证元数据
        assert response.result.metadata is not None
        assert "evaluation_mode" in response.result.metadata
        assert response.result.metadata["evaluation_mode"] == "backtest"

    def test_evaluate_with_autogen_evaluator(self, evaluator, sample_config):
        """测试AutoGen评估器路由"""
        sample_config.evaluator_type = EvaluatorType.AUTOGEN
        request = EvaluationRequest(config=sample_config)

        # 注入 stub evaluator，禁止走“随机/模拟数据兜底”路径
        stub = Mock()
        stub.evaluate.return_value = {
            "success": True,
            "performance_metrics": PerformanceMetrics().to_dict(),
            "portfolio_history": [{"timestamp": "2023-01-01T00:00:00", "equity": 100000.0}],
            "trade_history": [
                {"timestamp": "2023-01-02T09:30:00", "symbol": "000001.SZ", "side": "buy", "qty": 1, "price": 10.0}
            ],
        }
        evaluator._autogen_evaluator = stub

        response = evaluator.evaluate(request)

        # 验证响应结构
        assert response.is_success()
        assert response.result.evaluator_type == EvaluatorType.AUTOGEN

        # 验证统一性能指标存在且合理
        metrics = response.result.performance_metrics
        assert hasattr(metrics, "total_return")
        assert hasattr(metrics, "annualized_return")
        assert hasattr(metrics, "sharpe_ratio")
        assert hasattr(metrics, "max_drawdown")
        assert hasattr(metrics, "win_rate")
        assert hasattr(metrics, "total_trades")

        # 验证指标值在合理范围
        assert isinstance(metrics.total_return, (int, float))
        assert isinstance(metrics.sharpe_ratio, (int, float))
        assert isinstance(metrics.max_drawdown, (int, float))
        assert 0 <= metrics.win_rate <= 1
        assert metrics.total_trades >= 0

        # 验证投资组合历史和交易历史存在
        assert response.result.portfolio_history is not None
        assert response.result.trade_history is not None
        assert len(response.result.trade_history) > 0

        # 验证元数据
        assert response.result.metadata is not None
        assert "evaluation_mode" in response.result.metadata
        assert response.result.metadata["evaluation_mode"] == "autogen"

    def test_invalid_evaluator_type(self, evaluator, sample_config):
        """测试无效评估器类型"""
        # 创建无效的评估器类型（通过直接修改枚举值）
        sample_config.evaluator_type = "invalid_type"
        request = EvaluationRequest(config=sample_config)

        response = evaluator.evaluate(request)

        # 验证错误处理
        assert not response.is_success()
        assert "不支持的评估器类型" in response.result.error_message
        assert response.result.success is False

    def test_ssot_evaluator_exception(self, evaluator, sample_request):
        """测试SSOT评估器异常处理"""
        # 模拟在_evaluate_with_ssot方法中抛出异常
        with patch.object(evaluator, "_evaluate_with_ssot") as mock_ssot:
            mock_ssot.side_effect = Exception("SSOT评估失败")

            response = evaluator.evaluate(sample_request)

            # 验证异常处理
            assert not response.is_success()
            assert response.result.error_message == "SSOT评估失败"

    def test_backtest_engine_exception(self, evaluator, sample_config):
        """测试回测引擎异常处理"""
        sample_config.evaluator_type = EvaluatorType.BACKTEST
        request = EvaluationRequest(config=sample_config)

        # 模拟在_evaluate_with_backtest方法中抛出异常
        with patch.object(evaluator, "_evaluate_with_backtest") as mock_backtest:
            mock_backtest.side_effect = Exception("回测失败")

            response = evaluator.evaluate(request)

            # 验证异常处理
            assert not response.is_success()
            assert response.result.error_message == "回测失败"

    def test_autogen_evaluator_exception(self, evaluator, sample_config):
        """测试AutoGen评估器异常处理"""
        sample_config.evaluator_type = EvaluatorType.AUTOGEN
        request = EvaluationRequest(config=sample_config)

        # 模拟在_evaluate_with_autogen方法中抛出异常
        with patch.object(evaluator, "_evaluate_with_autogen") as mock_autogen:
            mock_autogen.side_effect = Exception("AutoGen评估失败")

            response = evaluator.evaluate(request)

            # 验证异常处理
            assert not response.is_success()
            assert response.result.error_message == "AutoGen评估失败"


class TestRequestNormalization:
    """请求标准化测试"""

    @pytest.fixture
    def evaluator(self):
        return UnifiedTrainingEvaluator()

    def test_normalize_ssot_request(self, evaluator):
        """测试SSOT请求标准化"""
        config = EvaluationConfig(
            evaluator_type=EvaluatorType.SSOT,
            evaluation_mode=EvaluationMode.TRAINING,
            symbol="000001.SZ",
            start_date="2023-01-01",
            end_date="2023-12-31",
            strategy_config={"param1": "value1"},
        )
        request = EvaluationRequest(config=config)

        normalized = evaluator._normalize_request(request)

        # 验证返回的是EvaluationRequest对象
        assert isinstance(normalized, EvaluationRequest)
        # 验证SSOT特定字段
        assert hasattr(normalized.config, "symbol")
        assert hasattr(normalized.config, "start_date")
        assert hasattr(normalized.config, "end_date")
        assert hasattr(normalized.config, "strategy_config")
        assert normalized.config.symbol == "000001.SZ"

    def test_normalize_backtest_request(self, evaluator):
        """测试回测请求标准化"""
        config = EvaluationConfig(
            evaluator_type=EvaluatorType.BACKTEST,
            evaluation_mode=EvaluationMode.VALIDATION,
            symbol="000002.SZ",
            start_date="2023-01-01",
            end_date="2023-12-31",
            initial_capital=200000.0,
            commission=0.002,
        )
        request = EvaluationRequest(config=config)

        normalized = evaluator._normalize_request(request)

        # 验证返回的是EvaluationRequest对象
        assert isinstance(normalized, EvaluationRequest)
        # 验证回测特定字段
        assert hasattr(normalized.config, "initial_capital")
        assert hasattr(normalized.config, "commission")
        assert hasattr(normalized.config, "slippage")
        assert normalized.config.initial_capital == 200000.0
        assert normalized.config.commission == 0.002

    def test_normalize_autogen_request(self, evaluator):
        """测试AutoGen请求标准化"""
        config = EvaluationConfig(
            evaluator_type=EvaluatorType.AUTOGEN,
            evaluation_mode=EvaluationMode.TESTING,
            symbol="000003.SZ",
            start_date="2023-01-01",
            end_date="2023-12-31",
            evaluator_specific_config={"autogen_param": "value"},
        )
        request = EvaluationRequest(
            config=config, population_phenotypes=[{"gene1": 0.5, "gene2": 0.8}]
        )

        normalized = evaluator._normalize_request(request)

        # 验证返回的是EvaluationRequest对象
        assert isinstance(normalized, EvaluationRequest)
        # 验证AutoGen特定字段
        assert hasattr(normalized, "population_phenotypes")
        assert hasattr(normalized.config, "evaluator_specific_config")
        assert len(normalized.population_phenotypes) == 1
        assert normalized.config.evaluator_specific_config["autogen_param"] == "value"


class TestResultFormatting:
    """结果格式化测试"""

    @pytest.fixture
    def evaluator(self):
        return UnifiedTrainingEvaluator()

    def test_format_ssot_result(self, evaluator):
        """测试SSOT结果格式化"""
        raw_result = {
            "fitness": 0.85,
            "total_return": 0.15,
            "sharpe_ratio": 1.2,
            "max_drawdown": 0.08,
            "win_rate": 0.65,
            "total_trades": 100,
            "winning_trades": 65,
            "losing_trades": 35,
        }

        config = EvaluationConfig(
            evaluator_type=EvaluatorType.SSOT,
            evaluation_mode=EvaluationMode.TRAINING,
            symbol="000001.SZ",
            start_date="2023-01-01",
            end_date="2023-12-31",
        )

        formatted = evaluator._format_ssot_result(raw_result, config)

        # 验证基础字段
        assert formatted.evaluator_type == EvaluatorType.SSOT
        assert formatted.evaluation_mode == EvaluationMode.TRAINING
        assert formatted.overall_fitness == 0.85
        assert formatted.success is True

        # 验证统一性能指标（通过PerformanceMetrics访问）
        assert formatted.performance_metrics.total_return == 0.15
        assert formatted.performance_metrics.sharpe_ratio == 1.2
        assert formatted.performance_metrics.max_drawdown == 0.08
        assert formatted.performance_metrics.win_rate == 0.65
        assert formatted.performance_metrics.total_trades == 100
        assert formatted.performance_metrics.winning_trades == 65
        assert formatted.performance_metrics.losing_trades == 35

    def test_format_backtest_result(self, evaluator):
        """测试回测结果格式化"""
        raw_result = {
            "total_return": 0.12,
            "annualized_return": 0.10,
            "max_drawdown": 0.06,
            "sharpe_ratio": 1.1,
            "volatility": 0.15,
            "calmar_ratio": 1.67,
            "total_trades": 80,
            "winning_trades": 50,
            "losing_trades": 30,
            "portfolio_history": [{"date": "2023-01-01", "value": 100000}],
            "trade_history": [{"date": "2023-01-02", "action": "buy"}],
        }

        config = EvaluationConfig(
            evaluator_type=EvaluatorType.BACKTEST,
            evaluation_mode=EvaluationMode.VALIDATION,
            symbol="000002.SZ",
            start_date="2023-01-01",
            end_date="2023-12-31",
        )

        formatted = evaluator._format_backtest_result(raw_result, config)

        # 验证基础字段
        assert formatted.evaluator_type == EvaluatorType.BACKTEST
        assert formatted.evaluation_mode == EvaluationMode.VALIDATION
        assert formatted.success is True

        # 验证统一性能指标（通过PerformanceMetrics访问）
        assert formatted.performance_metrics.total_return == 0.12
        assert formatted.performance_metrics.annualized_return == 0.10
        assert formatted.performance_metrics.volatility == 0.15
        assert formatted.performance_metrics.calmar_ratio == 1.67
        assert formatted.performance_metrics.total_trades == 80
        assert formatted.performance_metrics.winning_trades == 50
        assert formatted.performance_metrics.losing_trades == 30

        # 验证历史数据
        assert len(formatted.portfolio_history) == 1
        assert len(formatted.trade_history) == 1

    def test_format_autogen_result(self, evaluator):
        """测试AutoGen结果格式化"""
        # 使用统一的PerformanceMetrics 35字段结构
        raw_result = {
            "performance_metrics": {
                # 收益指标组 (3字段)
                "total_return": 0.18,
                "annualized_return": 0.18,
                "cumulative_return": 0.20,
                # 风险指标组 (5字段)
                "volatility": 0.16,
                "max_drawdown": 0.09,
                "var_95": -0.022,
                "cvar_95": -0.035,
                "downside_deviation": 0.10,
                # 效率指标组 (4字段)
                "sharpe_ratio": 1.3,
                "sortino_ratio": 1.6,
                "calmar_ratio": 2.0,
                "information_ratio": 1.0,
                # 稳定性指标组 (6字段)
                "win_rate": 0.68,
                "profit_factor": 1.9,
                "recovery_factor": 1.2,
                "stability_score": 0.85,
                "consistency_score": 0.75,
                "overall_fitness": 0.80,
                # 行为指标组 (3字段)
                "trade_frequency": 2.5,
                "avg_holding_period": 5.2,
                "turnover_rate": 1.8,
                # 相对指标组 (3字段)
                "alpha": 0.05,
                "beta": 0.9,
                "tracking_error": 0.08,
                # 交易统计指标组 (5字段)
                "total_trades": 120,
                "winning_trades": 82,
                "losing_trades": 38,
                "avg_trade_duration": 4.5,
                # 适应性指标组 (4字段)
                "volatility_adaptation": 0.7,
                "trend_adaptation": 0.68,
                "trade_efficiency": 0.75,
                "position_efficiency": 0.72,
                # 新颖性指标组 (3字段)
                "novelty_score": 0.75,
                "diversity_score": 0.6,
                "innovation_index": 0.8,
            },
            "portfolio_history": [],
            "trade_history": [],
            "metadata": {},
            "fitness": 0.85,
        }

        config = EvaluationConfig(
            evaluator_type=EvaluatorType.AUTOGEN,
            evaluation_mode=EvaluationMode.TESTING,
            symbol="000003.SZ",
            start_date="2023-01-01",
            end_date="2023-12-31",
        )

        formatted = evaluator._format_autogen_result(raw_result, config)

        # 验证基础字段
        assert formatted.evaluator_type == EvaluatorType.AUTOGEN
        assert formatted.evaluation_mode == EvaluationMode.TESTING
        assert formatted.success is True

        # 验证统一性能指标（从35个字段中验证关键字段）
        assert formatted.performance_metrics.total_return == 0.18
        assert formatted.performance_metrics.sharpe_ratio == 1.3
        assert formatted.performance_metrics.win_rate == 0.68
        assert formatted.performance_metrics.max_drawdown == 0.09
        assert formatted.performance_metrics.total_trades == 120

        # 验证上下文性能指标（直接通过performance_metrics访问）
        assert formatted.performance_metrics.alpha == 0.05
        assert formatted.performance_metrics.beta == 0.9
        assert formatted.performance_metrics.volatility_adaptation == 0.7

        # 验证新颖性指标（直接通过performance_metrics访问）
        assert formatted.performance_metrics.novelty_score == 0.75
        assert formatted.performance_metrics.diversity_score == 0.6
        assert formatted.performance_metrics.innovation_index == 0.8


class TestEdgeCases:
    """边界情况测试"""

    @pytest.fixture
    def evaluator(self):
        return UnifiedTrainingEvaluator()

    def test_empty_result_handling(self, evaluator):
        """测试空结果处理"""
        config = EvaluationConfig(
            evaluator_type=EvaluatorType.SSOT,
            evaluation_mode=EvaluationMode.TRAINING,
            symbol="000001.SZ",
            start_date="2023-01-01",
            end_date="2023-12-31",
        )

        # 测试空字典结果
        empty_result = {}
        formatted = evaluator._format_ssot_result(empty_result, config)
        assert formatted.success is True
        assert formatted.evaluator_type == EvaluatorType.SSOT

    def test_partial_result_handling(self, evaluator):
        """测试部分结果处理"""
        config = EvaluationConfig(
            evaluator_type=EvaluatorType.BACKTEST,
            evaluation_mode=EvaluationMode.VALIDATION,
            symbol="000002.SZ",
            start_date="2023-01-01",
            end_date="2023-12-31",
        )

        # 测试只有部分字段的结果
        partial_result = {
            "total_return": 0.05,
            "sharpe_ratio": 0.8,
            # 缺少其他字段
        }

        formatted = evaluator._format_backtest_result(partial_result, config)
        assert formatted.success is True
        assert formatted.performance_metrics.total_return == 0.05
        assert formatted.performance_metrics.sharpe_ratio == 0.8

    def test_none_request_handling(self, evaluator):
        """测试None请求处理"""
        response = evaluator.evaluate(None)
        assert not response.is_success()
        assert response.result.error_message is not None

    def test_invalid_config_handling(self, evaluator):
        """测试无效配置处理"""
        # 创建缺少必要字段的配置
        invalid_config = EvaluationConfig(
            evaluator_type=EvaluatorType.SSOT,
            evaluation_mode=EvaluationMode.TRAINING,
            symbol="AAPL",
            start_date="2023-01-01",
            end_date="2023-12-31",
        )

        # 测试配置验证
        validation_result = evaluator.validate_config(invalid_config)
        assert isinstance(validation_result, dict)
        assert "is_valid" in validation_result
        assert "validation_errors" in validation_result
