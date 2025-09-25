"""
UnifiedTrainingEvaluator 单元测试

测试评估协调器的核心功能：
1. 评估器路由和选择
2. 请求标准化
3. 结果格式统一
4. 异常处理和降级
5. 配置验证
"""

from unittest.mock import patch

import pytest
from contracts.evaluation_contracts import (
    EvaluationConfig,
    EvaluationMode,
    EvaluationRequest,
    EvaluationResponse,
    EvaluatorType,
)
from unified_training_evaluator import UnifiedTrainingEvaluator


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

    def test_initialization(self, evaluator):
        """测试初始化"""
        assert evaluator is not None
        assert hasattr(evaluator, "_ssot_evaluator")
        assert hasattr(evaluator, "_backtest_engine")
        assert hasattr(evaluator, "_autogen_evaluator")

    def test_evaluate_with_ssot_evaluator(self, evaluator, sample_request):
        """测试SSOT评估器路由"""
        # Mock SSOT评估器
        mock_ssot_result = {
            "fitness": 0.85,
            "total_return": 0.15,
            "sharpe_ratio": 1.2,
            "max_drawdown": 0.08,
            "win_rate": 0.65,
            "total_trades": 100,
        }

        with patch.object(evaluator, "_ssot_evaluator") as mock_ssot:
            mock_ssot.evaluate.return_value = mock_ssot_result

            response = evaluator.evaluate(sample_request)

            # 验证调用
            mock_ssot.evaluate.assert_called_once()

            # 验证响应
            assert isinstance(response, EvaluationResponse)
            assert response.is_success()
            assert response.result.evaluator_type == EvaluatorType.SSOT
            assert response.result.overall_fitness == 0.85
            assert response.result.performance_metrics.total_return == 0.15
            assert response.result.performance_metrics.sharpe_ratio == 1.2

    def test_evaluate_with_backtest_engine(self, evaluator, sample_config):
        """测试回测引擎路由"""
        sample_config.evaluator_type = EvaluatorType.BACKTEST
        request = EvaluationRequest(config=sample_config)

        # Mock回测引擎结果
        mock_backtest_result = {
            "total_return": 0.12,
            "annual_return": 0.10,
            "max_drawdown": 0.06,
            "sharpe_ratio": 1.1,
            "volatility": 0.15,
            "total_trades": 80,
            "winning_trades": 50,
            "losing_trades": 30,
        }

        with patch.object(evaluator, "_backtest_engine") as mock_backtest:
            mock_backtest.run_backtest.return_value = mock_backtest_result

            response = evaluator.evaluate(request)

            # 验证调用
            mock_backtest.run_backtest.assert_called_once()

            # 验证响应
            assert response.is_success()
            assert response.result.evaluator_type == EvaluatorType.BACKTEST
            assert response.result.performance_metrics.total_return == 0.12
            assert response.result.performance_metrics.annual_return == 0.10
            assert response.result.performance_metrics.total_trades == 80

    def test_evaluate_with_autogen_evaluator(self, evaluator, sample_config):
        """测试AutoGen评估器路由"""
        sample_config.evaluator_type = EvaluatorType.AUTOGEN
        request = EvaluationRequest(config=sample_config)

        # Mock AutoGen评估器结果
        mock_autogen_result = {
            "base_performance": {
                "total_return": 0.18,
                "sharpe_ratio": 1.3,
                "max_drawdown": 0.09,
                "win_rate": 0.68,
            },
            "contextual_performance": {
                "alpha": 0.05,
                "beta": 0.9,
                "volatility_adaptation": 0.7,
                "trade_efficiency": 0.8,
            },
            "novelty_metrics": {
                "novelty_score": 0.75,
                "diversity_score": 0.6,
                "innovation_index": 0.8,
            },
        }

        with patch.object(evaluator, "_autogen_evaluator") as mock_autogen:
            mock_autogen.evaluate.return_value = mock_autogen_result

            response = evaluator.evaluate(request)

            # 验证调用
            mock_autogen.evaluate.assert_called_once()

            # 验证响应
            assert response.is_success()
            assert response.result.evaluator_type == EvaluatorType.AUTOGEN
            assert response.result.performance_metrics.total_return == 0.18
            assert response.result.performance_metrics.alpha == 0.05
            assert response.result.novelty_metrics.novelty_score == 0.75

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
        with patch.object(evaluator, "_ssot_evaluator") as mock_ssot:
            mock_ssot.evaluate.side_effect = Exception("SSOT评估失败")

            response = evaluator.evaluate(sample_request)

            # 验证异常处理
            assert not response.is_success()
            assert "SSOT评估器执行失败" in response.result.error_message
            assert "SSOT评估失败" in response.result.error_message

    def test_backtest_engine_exception(self, evaluator, sample_config):
        """测试回测引擎异常处理"""
        sample_config.evaluator_type = EvaluatorType.BACKTEST
        request = EvaluationRequest(config=sample_config)

        with patch.object(evaluator, "_backtest_engine") as mock_backtest:
            mock_backtest.run_backtest.side_effect = Exception("回测失败")

            response = evaluator.evaluate(request)

            # 验证异常处理
            assert not response.is_success()
            assert "回测引擎执行失败" in response.result.error_message
            assert "回测失败" in response.result.error_message

    def test_autogen_evaluator_exception(self, evaluator, sample_config):
        """测试AutoGen评估器异常处理"""
        sample_config.evaluator_type = EvaluatorType.AUTOGEN
        request = EvaluationRequest(config=sample_config)

        with patch.object(evaluator, "_autogen_evaluator") as mock_autogen:
            mock_autogen.evaluate.side_effect = Exception("AutoGen评估失败")

            response = evaluator.evaluate(request)

            # 验证异常处理
            assert not response.is_success()
            assert "AutoGen评估器执行失败" in response.result.error_message
            assert "AutoGen评估失败" in response.result.error_message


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

        # 验证SSOT特定字段
        assert "symbol" in normalized
        assert "start_date" in normalized
        assert "end_date" in normalized
        assert "strategy_config" in normalized
        assert normalized["symbol"] == "000001.SZ"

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

        # 验证回测特定字段
        assert "initial_capital" in normalized
        assert "commission" in normalized
        assert "slippage" in normalized
        assert normalized["initial_capital"] == 200000.0
        assert normalized["commission"] == 0.002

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

        # 验证AutoGen特定字段
        assert "population_phenotypes" in normalized
        assert "evaluator_specific_config" in normalized
        assert len(normalized["population_phenotypes"]) == 1
        assert normalized["evaluator_specific_config"]["autogen_param"] == "value"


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

        # 验证基础指标
        assert formatted.performance_metrics.total_return == 0.15
        assert formatted.performance_metrics.sharpe_ratio == 1.2
        assert formatted.performance_metrics.max_drawdown == 0.08
        assert formatted.performance_metrics.win_rate == 0.65
        assert formatted.performance_metrics.total_trades == 100

    def test_format_backtest_result(self, evaluator):
        """测试回测结果格式化"""
        raw_result = {
            "total_return": 0.12,
            "annual_return": 0.10,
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

        # 验证基础指标
        assert formatted.performance_metrics.total_return == 0.12
        assert formatted.performance_metrics.annual_return == 0.10
        assert formatted.performance_metrics.volatility == 0.15
        assert formatted.performance_metrics.calmar_ratio == 1.67

        # 验证历史数据
        assert len(formatted.portfolio_history) == 1
        assert len(formatted.trade_history) == 1

    def test_format_autogen_result(self, evaluator):
        """测试AutoGen结果格式化"""
        raw_result = {
            "base_performance": {
                "total_return": 0.18,
                "sharpe_ratio": 1.3,
                "max_drawdown": 0.09,
                "win_rate": 0.68,
                "total_trades": 120,
            },
            "contextual_performance": {
                "alpha": 0.05,
                "beta": 0.9,
                "volatility_adaptation": 0.7,
                "trade_efficiency": 0.8,
            },
            "novelty_metrics": {
                "novelty_score": 0.75,
                "diversity_score": 0.6,
                "innovation_index": 0.8,
            },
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

        # 验证基础指标
        assert formatted.performance_metrics.total_return == 0.18
        assert formatted.performance_metrics.sharpe_ratio == 1.3
        assert formatted.performance_metrics.win_rate == 0.68

        # 验证情境指标
        assert formatted.performance_metrics.alpha == 0.05
        assert formatted.performance_metrics.beta == 0.9
        assert formatted.performance_metrics.volatility_adaptation == 0.7

        # 验证新颖性指标
        assert formatted.novelty_metrics.novelty_score == 0.75
        assert formatted.novelty_metrics.diversity_score == 0.6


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
        assert formatted.overall_fitness == 0.0
        assert formatted.performance_metrics.total_return == 0.0

    def test_partial_result_handling(self, evaluator):
        """测试部分结果处理"""
        config = EvaluationConfig(
            evaluator_type=EvaluatorType.BACKTEST,
            evaluation_mode=EvaluationMode.VALIDATION,
            symbol="000002.SZ",
            start_date="2023-01-01",
            end_date="2023-12-31",
        )

        # 测试部分字段结果
        partial_result = {
            "total_return": 0.10,
            "sharpe_ratio": 1.0,
            # 缺少其他字段
        }

        formatted = evaluator._format_backtest_result(partial_result, config)

        assert formatted.success is True
        assert formatted.performance_metrics.total_return == 0.10
        assert formatted.performance_metrics.sharpe_ratio == 1.0
        # 缺少的字段应使用默认值
        assert formatted.performance_metrics.max_drawdown == 0.0
        assert formatted.performance_metrics.volatility == 0.0

    def test_none_request_handling(self, evaluator):
        """测试None请求处理"""
        response = evaluator.evaluate(None)

        assert not response.is_success()
        assert "评估请求不能为空" in response.result.error_message

    def test_invalid_config_handling(self, evaluator):
        """测试无效配置处理"""
        # 创建缺少必需字段的配置
        invalid_request = EvaluationRequest(config=None)

        response = evaluator.evaluate(invalid_request)

        assert not response.is_success()
        assert "评估配置不能为空" in response.result.error_message
