"""
IEvaluator接口契约测试

验证所有评估器适配器是否符合IEvaluator统一接口契约。
确保接口一致性、方法签名正确性和返回值格式标准化。

测试覆盖：
1. 接口方法存在性验证
2. 方法签名一致性检查
3. 返回值类型和格式验证
4. 异常处理标准化验证
5. 配置验证功能测试
"""

import inspect
from unittest.mock import patch

import pytest

from adapters import BacktestEngineAdapter, SSOTEvaluatorAdapter, StrategyEvaluatorAdapter
from contracts.evaluation_contracts import (
    BasePerformanceMetrics,
    ContextualPerformanceMetrics,
    EvaluationConfig,
    EvaluationMode,
    EvaluationRequest,
    EvaluationResponse,
    EvaluationResult,
    EvaluatorType,
    NoveltyMetrics,
)
from contracts.ievaluator import BaseEvaluator
from core.evaluation.unified_evaluator_factory import EvaluatorFactory


class TestIEvaluatorContracts:
    """IEvaluator接口契约测试套件"""

    @pytest.fixture
    def sample_config(self):
        """创建示例评估配置"""
        return EvaluationConfig(
            evaluator_type=EvaluatorType.SSOT,
            evaluation_mode=EvaluationMode.TESTING,
            symbol="AAPL",
            start_date="2023-01-01",
            end_date="2023-12-31",
        )

    @pytest.fixture(params=[StrategyEvaluatorAdapter, SSOTEvaluatorAdapter, BacktestEngineAdapter])
    def adapter_class(self, request):
        """参数化适配器类"""
        return request.param

    def test_adapter_implements_ievaluator(self, adapter_class):
        """测试适配器是否正确实现IEvaluator接口"""
        adapter = adapter_class()

        # 验证继承关系
        assert isinstance(adapter, BaseEvaluator)

        # 验证必需方法存在
        required_methods = [
            "evaluate",
            "get_evaluator_type",
            "validate_config",
            "get_supported_modes",
        ]
        for method_name in required_methods:
            assert hasattr(adapter, method_name), f"缺少方法: {method_name}"
            assert callable(getattr(adapter, method_name)), f"方法不可调用: {method_name}"

    def test_evaluate_method_signature(self, adapter_class):
        """测试evaluate方法签名一致性"""
        adapter = adapter_class()

        # 验证方法存在
        assert hasattr(adapter, "evaluate")
        assert callable(adapter.evaluate)

        # 验证方法签名（通过inspect检查）
        sig = inspect.signature(adapter.evaluate)
        params = list(sig.parameters.keys())

        # 应该有request参数（适配器使用request而不是config）
        assert "request" in params

        # 返回类型应该是EvaluationResponse
        return_annotation = sig.return_annotation
        assert (
            return_annotation == EvaluationResponse
            or str(return_annotation) == "EvaluationResponse"
        )

    def test_evaluation_result_structure(self, adapter_class, sample_config):
        """测试评估结果结构一致性"""
        adapter = adapter_class()

        # 创建评估请求
        request = EvaluationRequest(config=sample_config)

        # 根据适配器类型选择合适的mock方法
        if adapter_class.__name__ == "BacktestEngineAdapter":
            mock_method = "_perform_backtest_evaluation"
        elif adapter_class.__name__ == "SSOTEvaluatorAdapter":
            mock_method = "_perform_ssot_evaluation"
        else:
            mock_method = "_ensure_evaluator_initialized"

        # 创建mock结果
        mock_result = EvaluationResult(
            evaluator_type=adapter.get_evaluator_type(),
            evaluation_mode=sample_config.evaluation_mode,
            success=True,
        )

        # 执行评估（使用mock避免实际计算）
        with patch.object(adapter, mock_method, return_value=mock_result):
            response = adapter.evaluate(request)

        # 验证响应类型
        assert isinstance(response, EvaluationResponse)

        # 验证结果类型
        result = response.result
        assert isinstance(result, EvaluationResult)

        # 验证必需字段
        assert hasattr(result, "evaluator_type")
        assert hasattr(result, "evaluation_mode")
        assert hasattr(result, "success")
        assert hasattr(result, "base_metrics")
        assert hasattr(result, "contextual_metrics")
        assert hasattr(result, "novelty_metrics")
        assert hasattr(result, "overall_fitness")

        # 验证指标类型
        assert isinstance(result.base_metrics, BasePerformanceMetrics)
        assert isinstance(result.contextual_metrics, ContextualPerformanceMetrics)
        assert isinstance(result.novelty_metrics, NoveltyMetrics)

    def test_validate_config_method(self, adapter_class, sample_config):
        """测试配置验证方法"""
        adapter = adapter_class()

        # 验证方法存在
        assert hasattr(adapter, "validate_config")
        assert callable(adapter.validate_config)

        # 测试有效配置
        result = adapter.validate_config(sample_config)

        # 验证返回值格式（BaseEvaluator返回ValidationResult）
        assert isinstance(result, dict)
        assert "is_valid" in result
        assert "errors" in result
        assert isinstance(result["is_valid"], bool)
        assert isinstance(result["errors"], list)

        # 测试无效配置
        invalid_config = EvaluationConfig(
            evaluator_type=EvaluatorType.SSOT,
            evaluation_mode=EvaluationMode.TESTING,
            symbol="AAPL",
            start_date="2023-01-01",
            end_date="2023-12-31",
            # 缺少initial_capital字段
        )
        result = adapter.validate_config(invalid_config)
        assert isinstance(result, dict)
        assert "is_valid" in result
        assert "errors" in result
        assert isinstance(result["is_valid"], bool)
        assert isinstance(result["errors"], list)

    def test_performance_metrics_consistency(self, adapter_class, sample_config):
        """测试性能指标一致性"""
        adapter = adapter_class()

        # 创建评估请求
        request = EvaluationRequest(config=sample_config)

        # 根据适配器类型选择合适的mock方法
        if adapter_class.__name__ == "BacktestEngineAdapter":
            mock_method = "_perform_backtest_evaluation"
        elif adapter_class.__name__ == "SSOTEvaluatorAdapter":
            mock_method = "_perform_ssot_evaluation"
        else:
            mock_method = "_ensure_evaluator_initialized"

        # 创建mock结果
        mock_result = EvaluationResult(
            evaluator_type=adapter.get_evaluator_type(),
            evaluation_mode=sample_config.evaluation_mode,
            success=True,
        )

        # 执行评估（使用mock避免实际计算）
        with patch.object(adapter, mock_method, return_value=mock_result):
            response = adapter.evaluate(request)

        result = response.result

        # 验证基础指标
        base_metrics = result.base_metrics
        assert isinstance(base_metrics.total_return, int | float)
        assert isinstance(base_metrics.annual_return, int | float)
        assert isinstance(base_metrics.max_drawdown, int | float)
        assert isinstance(base_metrics.volatility, int | float)
        assert isinstance(base_metrics.sharpe_ratio, int | float)
        assert isinstance(base_metrics.win_rate, int | float)
        assert isinstance(base_metrics.total_trades, int)

        # 验证情境指标
        contextual_metrics = result.contextual_metrics
        assert isinstance(contextual_metrics.alpha, int | float)
        assert isinstance(contextual_metrics.beta, int | float)
        assert isinstance(contextual_metrics.volatility_adaptation, int | float)
        assert isinstance(contextual_metrics.trend_adaptation, int | float)

        # 验证新颖性指标
        novelty_metrics = result.novelty_metrics
        assert isinstance(novelty_metrics.novelty_score, int | float)
        assert isinstance(novelty_metrics.diversity_score, int | float)
        assert isinstance(novelty_metrics.innovation_index, int | float)

    def test_concurrent_evaluation_safety(self, adapter_class, sample_config):
        """测试并发评估安全性"""
        adapter = adapter_class()

        # 模拟并发调用
        import threading

        results = []
        errors = []

        def evaluate_worker():
            try:
                # 创建评估请求
                request = EvaluationRequest(config=sample_config)
                # 根据适配器类型选择合适的mock方法
                if adapter_class.__name__ == "BacktestEngineAdapter":
                    mock_method = "_perform_backtest_evaluation"
                elif adapter_class.__name__ == "SSOTEvaluatorAdapter":
                    mock_method = "_perform_ssot_evaluation"
                else:
                    mock_method = "_ensure_evaluator_initialized"

                # 创建mock结果
                mock_result = EvaluationResult(
                    evaluator_type=adapter.get_evaluator_type(),
                    evaluation_mode=sample_config.evaluation_mode,
                    success=True,
                )

                # 执行评估（使用mock避免实际计算）
                with patch.object(adapter, mock_method, return_value=mock_result):
                    response = adapter.evaluate(request)
                    results.append(response)
            except Exception as e:
                errors.append(e)

        # 创建多个线程
        threads = []
        for _ in range(3):
            thread = threading.Thread(target=evaluate_worker)
            threads.append(thread)
            thread.start()

        # 等待所有线程完成
        for thread in threads:
            thread.join()

        # 验证结果
        assert len(errors) == 0, f"并发评估出现错误: {errors}"
        assert len(results) == 3, "并发评估结果数量不正确"

        # 验证所有结果都是有效的EvaluationResponse
        for response in results:
            assert isinstance(response, EvaluationResponse)
            assert isinstance(response.result, EvaluationResult)


class TestEvaluatorFactory:
    """评估器工厂测试套件"""

    def test_factory_create_all_evaluator_types(self):
        """测试工厂能创建所有评估器类型"""
        factory = EvaluatorFactory()

        # 测试创建所有评估器类型
        for evaluator_type in EvaluatorType:
            evaluator = factory.create_evaluator(evaluator_type.value)

            # 验证评估器具有必要的方法
            assert hasattr(evaluator, "evaluate"), (
                f"{evaluator_type.value} evaluator missing evaluate method"
            )
            assert hasattr(evaluator, "get_evaluator_type"), (
                f"{evaluator_type.value} evaluator missing get_evaluator_type method"
            )
            assert hasattr(evaluator, "validate_config"), (
                f"{evaluator_type.value} evaluator missing validate_config method"
            )
            assert hasattr(evaluator, "get_supported_modes"), (
                f"{evaluator_type.value} evaluator missing get_supported_modes method"
            )

    def test_factory_caching_mechanism(self):
        """测试工厂缓存机制"""
        factory = EvaluatorFactory()

        # 测试缓存功能
        evaluator1 = factory.create_evaluator(EvaluatorType.SSOT, cache_key="test_cache")
        evaluator2 = factory.create_evaluator(EvaluatorType.SSOT, cache_key="test_cache")

        # 验证缓存生效 - 应该返回同一个实例
        assert evaluator1 is evaluator2, "缓存机制应该返回同一个实例"

    def test_factory_error_handling(self):
        """测试工厂错误处理"""
        factory = EvaluatorFactory()

        # 测试不存在的评估器类型
        with pytest.raises(ValueError, match="不支持的评估器类型"):
            factory.create_evaluator("nonexistent_type")

    def test_factory_integration(self):
        """测试工厂与评估器集成"""
        factory = EvaluatorFactory()

        # 创建SSOT评估器
        evaluator = factory.create_evaluator(EvaluatorType.SSOT)

        # 测试评估器基本功能
        assert evaluator.get_evaluator_type() == EvaluatorType.SSOT
        assert isinstance(evaluator.get_supported_modes(), list)
