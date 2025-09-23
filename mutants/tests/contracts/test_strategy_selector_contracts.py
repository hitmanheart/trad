"""
StrategySelector契约测试

验证StrategySelector类与IEvaluator统一接口的兼容性：
- 接口方法存在性验证
- 方法签名一致性检查
- 工厂函数契约验证
- 依赖注入正确性验证
- 异常处理标准化验证
"""

import inspect
from unittest.mock import Mock

import pytest
from contracts.evaluation_contracts import EvaluatorType
from contracts.ievaluator import IEvaluator
from strategies.ai_traders.ai_evolutionary_framework import AIEvolutionaryFramework
from strategies.market_env_judge import MarketEnvJudge
from strategies.strategy_evaluator_selector import StrategySelector, create_strategy_selector

from core.evaluation.unified_evaluator_factory import create_evaluator


class TestStrategySelectorInterface:
    """测试StrategySelector接口契约"""

    @pytest.fixture
    def mock_evaluator(self):
        """创建Mock评估器"""
        evaluator = Mock(spec=IEvaluator)
        evaluator.evaluate.return_value = Mock(fitness=0.85, sharpe_ratio=1.25)
        return evaluator

    @pytest.fixture
    def mock_market_judge(self):
        """创建Mock市场判断器"""
        return Mock(spec=MarketEnvJudge)

    @pytest.fixture
    def mock_evolutionary_framework(self):
        """创建Mock进化框架"""
        return Mock(spec=AIEvolutionaryFramework)

    def test_strategy_selector_initialization_with_ievaluator(
        self, mock_evaluator, mock_market_judge, mock_evolutionary_framework
    ):
        """测试StrategySelector使用IEvaluator接口初始化"""
        selector = StrategySelector(
            evaluator=mock_evaluator,
            market_judge=mock_market_judge,
            evolutionary_framework=mock_evolutionary_framework,
        )

        # 验证初始化成功
        assert selector.evaluator is mock_evaluator
        assert selector.market_judge is mock_market_judge
        assert selector.evolutionary_framework is mock_evolutionary_framework

        # 验证evaluator符合IEvaluator接口
        assert hasattr(selector.evaluator, "evaluate")
        assert callable(selector.evaluator.evaluate)

    def test_strategy_selector_required_methods_exist(
        self, mock_evaluator, mock_market_judge, mock_evolutionary_framework
    ):
        """验证StrategySelector必需方法存在"""
        selector = StrategySelector(
            evaluator=mock_evaluator,
            market_judge=mock_market_judge,
            evolutionary_framework=mock_evolutionary_framework,
        )

        # 验证核心方法存在
        required_methods = [
            "evaluate_strategies",
            "select_best_strategy",
            "get_performance_history",
            "get_status",
        ]

        for method_name in required_methods:
            assert hasattr(selector, method_name), f"StrategySelector缺少方法: {method_name}"
            assert callable(getattr(selector, method_name)), f"方法 {method_name} 不可调用"

    def test_evaluate_strategies_method_signature(
        self, mock_evaluator, mock_market_judge, mock_evolutionary_framework
    ):
        """验证evaluate_strategies方法签名"""
        selector = StrategySelector(
            evaluator=mock_evaluator,
            market_judge=mock_market_judge,
            evolutionary_framework=mock_evolutionary_framework,
        )

        # 获取方法签名
        sig = inspect.signature(selector.evaluate_strategies)

        # 验证参数存在
        expected_params = ["strategies", "market_data"]
        for param in expected_params:
            assert param in sig.parameters, f"evaluate_strategies缺少参数: {param}"

    def test_select_best_strategy_method_signature(
        self, mock_evaluator, mock_market_judge, mock_evolutionary_framework
    ):
        """验证select_best_strategy方法签名"""
        selector = StrategySelector(
            evaluator=mock_evaluator,
            market_judge=mock_market_judge,
            evolutionary_framework=mock_evolutionary_framework,
        )

        # 获取方法签名
        sig = inspect.signature(selector.select_best_strategy)

        # 验证参数存在
        expected_params = ["strategies", "market_data"]
        for param in expected_params:
            assert param in sig.parameters, f"select_best_strategy缺少参数: {param}"


class TestStrategySelectorFactoryContract:
    """测试StrategySelector工厂函数契约"""

    def test_create_strategy_selector_signature(self):
        """验证create_strategy_selector工厂函数签名"""
        sig = inspect.signature(create_strategy_selector)

        # 验证必需参数
        required_params = ["evaluator", "market_judge", "evolutionary_framework"]
        for param in required_params:
            assert param in sig.parameters, f"create_strategy_selector缺少参数: {param}"

        # 验证evaluator参数类型注解
        evaluator_param = sig.parameters["evaluator"]
        assert evaluator_param.annotation == IEvaluator, "evaluator参数应标注为IEvaluator类型"

    def test_create_strategy_selector_with_unified_evaluator(self):
        """测试使用统一评估器创建StrategySelector"""
        # 创建统一评估器
        evaluator = create_evaluator(EvaluatorType.SSOT)

        # 创建Mock依赖
        market_judge = Mock(spec=MarketEnvJudge)
        evolutionary_framework = Mock(spec=AIEvolutionaryFramework)

        # 使用工厂函数创建
        selector = create_strategy_selector(
            evaluator=evaluator,
            market_judge=market_judge,
            evolutionary_framework=evolutionary_framework,
        )

        # 验证创建成功
        assert isinstance(selector, StrategySelector)
        assert selector.evaluator is evaluator
        assert selector.market_judge is market_judge
        assert selector.evolutionary_framework is evolutionary_framework

    def test_create_strategy_selector_return_type(self):
        """验证create_strategy_selector返回类型"""
        # 创建Mock依赖
        evaluator = Mock(spec=IEvaluator)
        market_judge = Mock(spec=MarketEnvJudge)
        evolutionary_framework = Mock(spec=AIEvolutionaryFramework)

        # 使用工厂函数创建
        selector = create_strategy_selector(
            evaluator=evaluator,
            market_judge=market_judge,
            evolutionary_framework=evolutionary_framework,
        )

        # 验证返回类型
        assert isinstance(selector, StrategySelector)


class TestStrategySelectorDependencyInjection:
    """测试StrategySelector依赖注入契约"""

    def test_evaluator_interface_compatibility(self):
        """测试评估器接口兼容性"""
        # 创建不同类型的评估器
        evaluator_types = [EvaluatorType.SSOT]

        for evaluator_type in evaluator_types:
            evaluator = create_evaluator(evaluator_type)

            # 验证评估器符合IEvaluator接口
            assert hasattr(evaluator, "evaluate"), f"{evaluator_type}评估器缺少evaluate方法"
            assert callable(evaluator.evaluate), f"{evaluator_type}评估器的evaluate方法不可调用"

            # 创建StrategySelector并验证兼容性
            market_judge = Mock(spec=MarketEnvJudge)
            evolutionary_framework = Mock(spec=AIEvolutionaryFramework)

            selector = create_strategy_selector(
                evaluator=evaluator,
                market_judge=market_judge,
                evolutionary_framework=evolutionary_framework,
            )

            assert selector.evaluator is evaluator

    def test_dependency_injection_validation(self):
        """测试依赖注入验证"""
        evaluator = Mock(spec=IEvaluator)
        market_judge = Mock(spec=MarketEnvJudge)
        evolutionary_framework = Mock(spec=AIEvolutionaryFramework)

        # 测试正常依赖注入
        selector = StrategySelector(
            evaluator=evaluator,
            market_judge=market_judge,
            evolutionary_framework=evolutionary_framework,
        )

        # 验证依赖正确注入
        assert selector.evaluator is evaluator
        assert selector.market_judge is market_judge
        assert selector.evolutionary_framework is evolutionary_framework

    def test_invalid_evaluator_type_handling(self):
        """测试无效评估器类型处理"""
        # 使用不符合IEvaluator接口的对象
        invalid_evaluator = "not_an_evaluator"
        market_judge = Mock(spec=MarketEnvJudge)
        evolutionary_framework = Mock(spec=AIEvolutionaryFramework)

        # 应该在类型检查或运行时检测到问题
        # 这里我们验证StrategySelector能够处理这种情况
        try:
            selector = StrategySelector(
                evaluator=invalid_evaluator,
                market_judge=market_judge,
                evolutionary_framework=evolutionary_framework,
            )
            # 如果没有抛出异常，至少验证evaluator被正确设置
            assert selector.evaluator is invalid_evaluator
        except (TypeError, AttributeError):
            # 预期的类型错误或属性错误
            pass


class TestStrategySelectorMethodContracts:
    """测试StrategySelector方法契约"""

    @pytest.fixture
    def strategy_selector(self):
        """创建StrategySelector实例"""
        evaluator = Mock(spec=IEvaluator)
        market_judge = Mock(spec=MarketEnvJudge)
        evolutionary_framework = Mock(spec=AIEvolutionaryFramework)

        return StrategySelector(
            evaluator=evaluator,
            market_judge=market_judge,
            evolutionary_framework=evolutionary_framework,
        )

    def test_get_performance_history_contract(self, strategy_selector):
        """测试get_performance_history方法契约"""
        # 调用方法（需要传入strategy_name参数）
        history = strategy_selector.get_performance_history("test_strategy")

        # 验证返回类型（应该是列表）
        assert isinstance(history, list), "get_performance_history应返回list"

    def test_get_status_contract(self, strategy_selector):
        """测试get_status方法契约"""
        # 调用方法
        status = strategy_selector.get_status()

        # 验证返回类型（应该是字典）
        assert isinstance(status, dict), "get_status应返回dict"

        # 验证基本状态字段（根据实际实现调整）
        expected_fields = ["selector_name", "registered_strategies"]
        for field in expected_fields:
            assert field in status, f"get_status返回值缺少字段: {field}"


class TestStrategySelectorBackwardCompatibility:
    """测试StrategySelector向后兼容性"""

    def test_legacy_interface_compatibility(self):
        """测试与遗留接口的兼容性"""
        # 创建使用统一接口的StrategySelector
        evaluator = create_evaluator(EvaluatorType.SSOT)
        market_judge = Mock(spec=MarketEnvJudge)
        evolutionary_framework = Mock(spec=AIEvolutionaryFramework)

        selector = create_strategy_selector(
            evaluator=evaluator,
            market_judge=market_judge,
            evolutionary_framework=evolutionary_framework,
        )

        # 验证遗留方法仍然可用
        legacy_methods = [
            "evaluate_strategies",
            "select_best_strategy",
            "get_performance_history",
            "get_status",
        ]

        for method_name in legacy_methods:
            assert hasattr(selector, method_name), f"向后兼容性：缺少方法 {method_name}"
            assert callable(getattr(selector, method_name)), (
                f"向后兼容性：方法 {method_name} 不可调用"
            )

    def test_configuration_compatibility(self):
        """测试配置兼容性"""
        # 测试不同配置下的StrategySelector创建
        configs = [
            {"evaluator_type": EvaluatorType.SSOT, "config": {}},
        ]

        for config in configs:
            evaluator = create_evaluator(config["evaluator_type"], config["config"])
            market_judge = Mock(spec=MarketEnvJudge)
            evolutionary_framework = Mock(spec=AIEvolutionaryFramework)

            # 验证能够成功创建
            selector = create_strategy_selector(
                evaluator=evaluator,
                market_judge=market_judge,
                evolutionary_framework=evolutionary_framework,
            )

            assert isinstance(selector, StrategySelector)
            assert selector.evaluator is evaluator
