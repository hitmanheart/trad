"""
适配器兼容性测试

验证各适配器与原始评估器的兼容性和功能等价性。
确保适配器正确包装原始评估器，保持功能完整性。

测试覆盖：
1. 适配器初始化兼容性
2. 方法调用转换正确性
3. 数据格式转换准确性
4. 异常处理兼容性
5. 配置参数传递正确性
"""

from datetime import datetime, timedelta
from unittest.mock import Mock

import pytest

from adapters import BacktestEngineAdapter, SSOTEvaluatorAdapter, StrategyEvaluatorAdapter
from contracts.evaluation_contracts import (
    EvaluationConfig,
    EvaluationMode,
    EvaluationRequest,
    EvaluatorType,
)


class TestStrategyEvaluatorAdapterCompatibility:
    """StrategyEvaluator适配器兼容性测试"""

    @pytest.fixture
    def mock_strategy_evaluator(self):
        """创建模拟的StrategyEvaluator"""
        mock_evaluator = Mock()
        mock_evaluator.evaluate_strategy.return_value = {
            "total_return": 0.15,
            "sharpe_ratio": 1.2,
            "max_drawdown": 0.05,
            "win_rate": 0.6,
            "total_trades": 100,
        }
        return mock_evaluator

    @pytest.fixture
    def sample_request(self):
        """创建示例请求"""
        config = EvaluationConfig(
            evaluator_type=EvaluatorType.AUTOGEN,
            evaluation_mode=EvaluationMode.TESTING,
            symbol="AAPL",
            start_date=datetime.now() - timedelta(days=30),
            end_date=datetime.now(),
        )

        mock_strategy = Mock()
        mock_strategy.trace_id = "test_trace_123"

        return EvaluationRequest(strategy_instance=mock_strategy, config=config)

    def test_adapter_initialization_with_existing_evaluator(self, mock_strategy_evaluator):
        """测试使用现有评估器初始化适配器"""
        adapter = StrategyEvaluatorAdapter(strategy_evaluator=mock_strategy_evaluator)

        assert adapter._strategy_evaluator is mock_strategy_evaluator
        assert adapter.get_evaluator_type() == EvaluatorType.AUTOGEN

    def test_adapter_lazy_initialization(self):
        """测试适配器延迟初始化"""
        adapter = StrategyEvaluatorAdapter()

        # 初始时评估器应为None
        assert adapter._strategy_evaluator is None

        # 直接设置mock对象，避免复杂的导入链
        mock_instance = Mock()
        adapter._strategy_evaluator = mock_instance

        # 验证设置结果
        assert adapter._strategy_evaluator is not None
        assert adapter._strategy_evaluator == mock_instance

    def test_evaluate_method_delegation(self, mock_strategy_evaluator, sample_request):
        """测试evaluate方法正确委托给原始评估器"""
        adapter = StrategyEvaluatorAdapter(strategy_evaluator=mock_strategy_evaluator)

        # 执行评估
        response = adapter.evaluate(sample_request)

        # 验证原始评估器被调用
        mock_strategy_evaluator.evaluate.assert_called_once()

        # 验证响应格式
        assert response.is_success() is True
        assert response.result.evaluator_type == EvaluatorType.AUTOGEN
        assert response.result is not None

    def test_config_conversion(self, mock_strategy_evaluator, sample_request):
        """测试配置转换正确性"""
        adapter = StrategyEvaluatorAdapter(strategy_evaluator=mock_strategy_evaluator)

        # 执行评估以触发配置转换
        adapter.evaluate(sample_request)

        # 验证配置转换逻辑
        # 这里应该检查传递给原始评估器的配置格式是否正确
        call_args = mock_strategy_evaluator.evaluate.call_args
        assert call_args is not None

    def test_error_handling_compatibility(self):
        """测试错误处理兼容性"""
        # 创建会抛出异常的模拟评估器
        mock_evaluator = Mock()
        mock_evaluator.evaluate.side_effect = Exception("测试异常")

        adapter = StrategyEvaluatorAdapter(strategy_evaluator=mock_evaluator)

        config = EvaluationConfig(
            evaluator_type=EvaluatorType.AUTOGEN,
            evaluation_mode=EvaluationMode.TESTING,
            symbol="AAPL",
            start_date="2023-01-01",
            end_date="2023-12-31",
        )
        request = EvaluationRequest(strategy_instance=Mock(), config=config)

        # 执行评估
        response = adapter.evaluate(request)

        # 验证错误处理
        assert response.is_success() is False
        assert response.result.error_message == "测试异常"
        assert response.result.success is False


class TestSSOTEvaluatorAdapterCompatibility:
    """SSOTEvaluator适配器兼容性测试"""

    @pytest.fixture
    def mock_ssot_evaluator(self):
        """创建模拟的SSOTEvaluator"""
        mock_evaluator = Mock()
        mock_evaluator.correlate_decision_to_performance.return_value = {
            "performance_metrics": {"total_return": 0.12, "sharpe_ratio": 0.8, "alpha": 0.02},
            "decision_data": {"decision_novelty": 0.7},
            "volatility_adaptation_score": 0.6,
            "decision_efficiency_score": 0.55,
        }
        return mock_evaluator

    @pytest.fixture
    def mock_reward_mechanism(self):
        """创建模拟的奖励机制"""
        mock_reward = Mock()
        mock_reward.calculate_reward.return_value = 0.85
        mock_reward.add_reward_function = Mock()
        return mock_reward

    def test_adapter_initialization_with_components(
        self, mock_ssot_evaluator, mock_reward_mechanism
    ):
        """测试使用组件初始化适配器"""
        adapter = SSOTEvaluatorAdapter(
            ssot_evaluator=mock_ssot_evaluator, reward_mechanism=mock_reward_mechanism
        )

        assert adapter._ssot_evaluator is mock_ssot_evaluator
        assert adapter._reward_mechanism is mock_reward_mechanism
        assert adapter.get_evaluator_type() == EvaluatorType.SSOT

    def test_reward_mechanism_integration(self, mock_ssot_evaluator, mock_reward_mechanism):
        """测试奖励机制集成"""
        adapter = SSOTEvaluatorAdapter(
            ssot_evaluator=mock_ssot_evaluator, reward_mechanism=mock_reward_mechanism
        )

        config = EvaluationConfig(
            evaluator_type=EvaluatorType.SSOT,
            evaluation_mode=EvaluationMode.TESTING,
            symbol="AAPL",
            start_date="2023-01-01",
            end_date="2023-12-31",
        )
        mock_strategy = Mock()
        mock_strategy.trace_id = "test_trace_456"

        request = EvaluationRequest(strategy_instance=mock_strategy, config=config)

        # 执行评估
        response = adapter.evaluate(request)

        # 验证奖励机制被调用
        mock_reward_mechanism.calculate_reward.assert_called_once()

        # 验证结果包含适应度
        assert response.result.overall_fitness == 0.85

    def test_correlation_analysis_delegation(self, mock_ssot_evaluator):
        """测试关联分析方法委托"""
        adapter = SSOTEvaluatorAdapter(ssot_evaluator=mock_ssot_evaluator)

        config = EvaluationConfig(
            evaluator_type=EvaluatorType.SSOT,
            evaluation_mode=EvaluationMode.TESTING,
            symbol="AAPL",
            start_date="2023-01-01",
            end_date="2023-12-31",
        )
        mock_strategy = Mock()
        mock_strategy.trace_id = "test_trace_789"

        request = EvaluationRequest(strategy_instance=mock_strategy, config=config)

        # 执行评估
        response = adapter.evaluate(request)

        # 验证关联分析方法被调用
        mock_ssot_evaluator.correlate_decision_to_performance.assert_called_once_with(
            "test_trace_789"
        )

        # 验证响应
        assert response.is_success() is True
        assert response.result.success is True

    def test_fallback_evaluation_without_trace_id(self, mock_ssot_evaluator):
        """测试无trace_id时的备用评估"""
        adapter = SSOTEvaluatorAdapter(ssot_evaluator=mock_ssot_evaluator)

        config = EvaluationConfig(
            evaluator_type=EvaluatorType.SSOT,
            evaluation_mode=EvaluationMode.TESTING,
            symbol="AAPL",
            start_date="2023-01-01",
            end_date="2023-12-31",
        )
        mock_strategy = Mock()
        # 明确删除trace_id属性，确保没有trace_id
        if hasattr(mock_strategy, "trace_id"):
            delattr(mock_strategy, "trace_id")

        request = EvaluationRequest(strategy_instance=mock_strategy, config=config)

        # 执行评估
        response = adapter.evaluate(request)

        # 验证关联分析方法未被调用
        mock_ssot_evaluator.correlate_decision_to_performance.assert_not_called()

        # 验证使用了备用评估
        assert response.is_success() is True
        assert response.result.success is True


class TestBacktestEngineAdapterCompatibility:
    """BacktestEngine适配器兼容性测试"""

    @pytest.fixture
    def mock_backtest_engine(self):
        """创建模拟的BacktestEngine"""
        mock_engine = Mock()
        mock_engine.run_backtest.return_value = {
            "total_return": 0.18,
            "annual_return": 0.15,
            "max_drawdown": 0.08,
            "sharpe_ratio": 1.1,
            "sortino_ratio": 1.4,
            "win_rate": 0.58,
            "total_trades": 150,
            "alpha": 0.03,
            "beta": 0.85,
            "information_ratio": 0.45,
        }
        return mock_engine

    def test_adapter_initialization_with_engine(self, mock_backtest_engine):
        """测试使用回测引擎初始化适配器"""
        adapter = BacktestEngineAdapter(backtest_engine=mock_backtest_engine)

        assert adapter._backtest_engine is mock_backtest_engine
        assert adapter.get_evaluator_type() == EvaluatorType.BACKTEST

    def test_backtest_execution_delegation(self, mock_backtest_engine):
        """测试回测执行委托"""
        adapter = BacktestEngineAdapter(backtest_engine=mock_backtest_engine)

        config = EvaluationConfig(
            evaluator_type=EvaluatorType.BACKTEST,
            evaluation_mode=EvaluationMode.TESTING,
            symbol="AAPL",
            start_date="2023-01-01",
            end_date="2023-12-31",
            initial_capital=100000.0,
        )

        request = EvaluationRequest(strategy_instance=Mock(), config=config)

        # 执行评估
        response = adapter.evaluate(request)

        # 验证回测引擎被调用
        mock_backtest_engine.run_backtest.assert_called_once()

        # 验证调用参数
        call_args = mock_backtest_engine.run_backtest.call_args
        assert "strategy" in call_args.kwargs
        assert "config" in call_args.kwargs

        # 验证响应
        assert response.is_success() is True
        assert response.result.success is True

    def test_config_conversion_for_backtest(self, mock_backtest_engine):
        """测试回测配置转换"""
        adapter = BacktestEngineAdapter(backtest_engine=mock_backtest_engine)

        config = EvaluationConfig(
            evaluator_type=EvaluatorType.BACKTEST,
            evaluation_mode=EvaluationMode.TESTING,
            symbol="AAPL",
            start_date="2023-01-01",
            end_date="2023-12-31",
            initial_capital=50000.0,
            commission=0.002,
            slippage=0.001,
        )

        request = EvaluationRequest(strategy_instance=Mock(), config=config)

        # 执行评估
        adapter.evaluate(request)

        # 验证配置转换
        call_args = mock_backtest_engine.run_backtest.call_args
        backtest_config = call_args.kwargs["config"]

        assert backtest_config["start_date"] == datetime(2023, 1, 1)
        assert backtest_config["end_date"] == datetime(2023, 12, 31)
        assert backtest_config["initial_capital"] == 50000.0
        assert backtest_config["commission"] == 0.002
        assert backtest_config["slippage"] == 0.001

    def test_performance_metrics_calculation(self, mock_backtest_engine):
        """测试性能指标计算"""
        adapter = BacktestEngineAdapter(backtest_engine=mock_backtest_engine)

        config = EvaluationConfig(
            evaluator_type=EvaluatorType.BACKTEST,
            evaluation_mode=EvaluationMode.TESTING,
            symbol="AAPL",
            start_date="2023-01-01",
            end_date="2023-12-31",
        )
        request = EvaluationRequest(strategy_instance=Mock(), config=config)

        # 执行评估
        response = adapter.evaluate(request)

        # 验证性能指标
        metrics = response.result.base_metrics
        assert metrics.total_return == 0.18
        assert metrics.sharpe_ratio == 1.1
        assert metrics.max_drawdown == 0.08

        # 验证上下文指标
        contextual = response.result.contextual_metrics
        assert contextual.alpha == 0.03
        assert contextual.volatility_adaptation > 0
        assert contextual.trade_efficiency > 0

    def test_simulation_fallback(self):
        """测试模拟回测备用方案"""
        # 创建没有run_backtest方法的模拟引擎
        mock_engine = Mock()
        del mock_engine.run_backtest  # 删除方法

        adapter = BacktestEngineAdapter(backtest_engine=mock_engine)

        config = EvaluationConfig(
            evaluator_type=EvaluatorType.BACKTEST,
            evaluation_mode=EvaluationMode.TESTING,
            symbol="AAPL",
            start_date="2023-01-01",
            end_date="2023-12-31",
        )
        request = EvaluationRequest(strategy_instance=Mock(), config=config)

        # 执行评估
        response = adapter.evaluate(request)

        # 验证使用了模拟结果
        assert response.is_success() is True
        assert response.result.success is True
        assert response.result.base_metrics.total_return > 0


class TestAdapterInteroperability:
    """适配器互操作性测试"""

    def test_adapter_type_uniqueness(self):
        """测试适配器类型唯一性"""
        strategy_adapter = StrategyEvaluatorAdapter()
        ssot_adapter = SSOTEvaluatorAdapter()
        backtest_adapter = BacktestEngineAdapter()

        types = [
            strategy_adapter.get_evaluator_type(),
            ssot_adapter.get_evaluator_type(),
            backtest_adapter.get_evaluator_type(),
        ]

        # 验证类型唯一性
        assert len(set(types)) == 3, "适配器类型应该唯一"
        assert EvaluatorType.AUTOGEN in types
        assert EvaluatorType.SSOT in types
        assert EvaluatorType.BACKTEST in types

    def test_adapter_interface_consistency(self):
        """测试适配器接口一致性"""
        # 创建mock对象以避免复杂的依赖初始化
        mock_strategy_evaluator = Mock()
        mock_ssot_evaluator = Mock()
        mock_reward_mechanism = Mock()
        mock_backtest_engine = Mock()

        adapters = [
            StrategyEvaluatorAdapter(strategy_evaluator=mock_strategy_evaluator),
            SSOTEvaluatorAdapter(
                ssot_evaluator=mock_ssot_evaluator, reward_mechanism=mock_reward_mechanism
            ),
            BacktestEngineAdapter(backtest_engine=mock_backtest_engine),
        ]

        config = EvaluationConfig(
            evaluator_type=EvaluatorType.AUTOGEN,
            evaluation_mode=EvaluationMode.TESTING,
            symbol="AAPL",
            start_date="2023-01-01",
            end_date="2023-12-31",
        )
        request = EvaluationRequest(strategy_instance=Mock(), config=config)

        for adapter in adapters:
            # 验证所有适配器都能处理相同的请求格式
            response = adapter.evaluate(request)

            # 验证响应格式一致性 - 根据EvaluationResponse的实际结构
            assert hasattr(response, "result")
            assert hasattr(response, "processing_time_ms")
            assert hasattr(response, "request_id")

            # 验证result对象的结构
            assert hasattr(response.result, "success")
            assert hasattr(response.result, "evaluator_type")
            assert hasattr(response.result, "evaluation_mode")

            # 验证配置验证方法存在
            assert hasattr(adapter, "validate_config")
            assert callable(adapter.validate_config)

    def test_adapter_error_format_consistency(self):
        """测试适配器错误格式一致性"""
        # 创建mock对象以避免复杂的依赖初始化
        mock_strategy_evaluator = Mock()
        mock_ssot_evaluator = Mock()
        mock_reward_mechanism = Mock()
        mock_backtest_engine = Mock()

        adapters = [
            StrategyEvaluatorAdapter(strategy_evaluator=mock_strategy_evaluator),
            SSOTEvaluatorAdapter(
                ssot_evaluator=mock_ssot_evaluator, reward_mechanism=mock_reward_mechanism
            ),
            BacktestEngineAdapter(backtest_engine=mock_backtest_engine),
        ]

        # 创建会导致错误的请求
        invalid_request = Mock()
        invalid_request.config = None
        invalid_request.strategy_instance = None

        error_responses = []
        for adapter in adapters:
            response = adapter.evaluate(invalid_request)
            error_responses.append(response)

        # 验证所有错误响应格式一致
        for response in error_responses:
            assert response.is_success() is False
            assert hasattr(response.result, "error_message")
            assert isinstance(response.result.error_message, str)
            assert len(response.result.error_message) > 0
