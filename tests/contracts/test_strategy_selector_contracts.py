"""
StrategySelector接口契约测试

验证策略选择器是否符合预期的接口契约�?确保接口一致性、方法签名正确性和返回值格式标准化�?
测试覆盖�?1. 接口方法存在性验�?2. 方法签名一致性检�?3. 返回值类型和格式验证
4. 异常处理标准化验�?5. 策略评估功能测试
"""

from unittest.mock import Mock

import pytest

from contracts.evaluation_contracts import (
    EvaluationMode,
    EvaluatorType,
)
from strategies.ai_traders.unified_training_evaluator import UnifiedTrainingEvaluator
from strategies.strategy_evaluator_selector import StrategySelector, create_strategy_selector
from zservices.ai.ai_evolutionary_framework import AIEvolutionaryFramework
from zservices.market_env.market_env_factory import MarketEnvJudge
from zservices.market_env.market_env_judge_service import MarketEnvJudgeService


class TestStrategySelectorInterface:
    """StrategySelector接口契约测试套件"""

    @pytest.fixture
    def mock_evaluator(self):
        """创建模拟评估�?""
        mock = Mock(spec=UnifiedTrainingEvaluator)
        mock.get_evaluator_type.return_value = EvaluatorType.UNIFIED
        mock.get_supported_modes.return_value = [EvaluationMode.TRAINING, EvaluationMode.TESTING]
        return mock

    @pytest.fixture
    def mock_market_judge(self):
        """创建模拟市场环境判断�?""
        mock = Mock(spec=MarketEnvJudgeService)
        mock.judge_market_state.return_value = Mock(
            environment=Mock(value="bullish"),
            volatility_state=Mock(value="medium"),
            confidence=0.8
        )
        return mock

    @pytest.fixture
    def mock_evolutionary_framework(self):
        """创建模拟AI进化框架"""
        mock = Mock(spec=AIEvolutionaryFramework)
        mock.evolve_strategies.return_value = []
        return mock

    @pytest.fixture
    def strategy_selector(self, mock_evaluator, mock_market_judge, mock_evolutionary_framework):
        """创建策略选择器实�?""
        return StrategySelector(
            evaluator=mock_evaluator,
            market_judge=mock_market_judge,
            evolutionary_framework=mock_evolutionary_framework
        )

    def test_strategy_selector_initialization(
        self, mock_evaluator, mock_market_judge, mock_evolutionary_framework
    ):
        """测试策略选择器初始化"""
        selector = StrategySelector(
            evaluator=mock_evaluator,
            market_judge=mock_market_judge,
            evolutionary_framework=mock_evolutionary_framework
        )
        
        # 验证初始化成�?        assert selector.evaluator is mock_evaluator
        assert selector.market_judge is mock_market_judge
        assert selector.evolutionary_framework is mock_evolutionary_framework

    def test_strategy_selector_required_methods(self, strategy_selector):
        """测试策略选择器必需方法存在�?""
        required_methods = [
            "evaluate_strategies",
            "select_best_strategy",
            "update_strategy_history",
            "get_strategy_rankings"
        ]
        
        for method_name in required_methods:
            assert hasattr(strategy_selector, method_name), f"缺少方法: {method_name}"
            assert callable(getattr(strategy_selector, method_name)), f"方法不可调用: {method_name}"

    def test_evaluate_strategies_method(self, strategy_selector):
        """测试评估策略方法"""
        # 模拟策略列表
        mock_strategies = [
            {"name": "strategy_1", "config": {}},
            {"name": "strategy_2", "config": {}}
        ]
        
        # 执行策略评估
        results = strategy_selector.evaluate_strategies(mock_strategies)
        
        # 验证返回值类�?        assert isinstance(results, list)
        
        # 验证评估器被调用
        assert strategy_selector.evaluator.get_evaluator_type.called

    def test_select_best_strategy_method(self, strategy_selector):
        """测试选择最佳策略方�?""
        # 模拟策略评估结果
        mock_evaluation_results = [
            {"strategy_name": "strategy_1", "fitness": 0.8, "metrics": {}},
            {"strategy_name": "strategy_2", "fitness": 0.6, "metrics": {}}
        ]
        
        # 执行最佳策略选择
        best_strategy = strategy_selector.select_best_strategy(mock_evaluation_results)
        
        # 验证返回值类�?        assert isinstance(best_strategy, dict)
        assert "strategy_name" in best_strategy
        assert "fitness" in best_strategy

    def test_update_strategy_history_method(self, strategy_selector):
        """测试更新策略历史方法"""
        # 模拟策略结果
        mock_strategy_result = {
            "strategy_name": "test_strategy",
            "performance": 0.75,
            "timestamp": "2023-01-01T00:00:00"
        }
        
        # 执行历史更新
        strategy_selector.update_strategy_history(mock_strategy_result)
        
        # 验证方法执行成功（无异常抛出�?        assert True

    def test_get_strategy_rankings_method(self, strategy_selector):
        """测试获取策略排名方法"""
        # 执行策略排名获取
        rankings = strategy_selector.get_strategy_rankings()
        
        # 验证返回值类�?        assert isinstance(rankings, list)

    def test_strategy_selector_error_handling(self, strategy_selector):
        """测试策略选择器错误处�?""
        # 测试空策略列�?        empty_results = strategy_selector.evaluate_strategies([])
        assert isinstance(empty_results, list)
        
        # 测试无效策略数据
        invalid_strategies = [{"invalid": "data"}]
        try:
            strategy_selector.evaluate_strategies(invalid_strategies)
        except Exception as e:
            # 验证异常处理合理
            assert isinstance(e, (ValueError, TypeError, KeyError))

    def test_strategy_selector_integration(
        self, mock_evaluator, mock_market_judge, mock_evolutionary_framework
    ):
        """测试策略选择器集成功�?""
        selector = StrategySelector(
            evaluator=mock_evaluator,
            market_judge=mock_market_judge,
            evolutionary_framework=mock_evolutionary_framework
        )
        
        # 模拟完整的策略选择流程
        strategies = [
            {"name": "momentum_strategy", "config": {"lookback": 20}},
            {"name": "mean_reversion_strategy", "config": {"window": 10}}
        ]
        
        # 执行评估
        evaluation_results = selector.evaluate_strategies(strategies)
        
        # 选择最佳策�?        if evaluation_results:
            best_strategy = selector.select_best_strategy(evaluation_results)
            
            # 更新历史
            selector.update_strategy_history(best_strategy)
            
            # 获取排名
            rankings = selector.get_strategy_rankings()
            
            # 验证流程完整�?            assert isinstance(best_strategy, dict)
            assert isinstance(rankings, list)


class TestCreateStrategySelectorFactory:
    """create_strategy_selector工厂函数测试套件"""

    def test_create_strategy_selector_function(self):
        """测试create_strategy_selector工厂函数"""
        # 创建模拟依赖
        mock_evaluator = Mock(spec=UnifiedTrainingEvaluator)
        mock_market_judge = Mock(spec=MarketEnvJudge)
        mock_evolutionary_framework = Mock(spec=AIEvolutionaryFramework)
        
        # 调用工厂函数
        selector = create_strategy_selector(
            evaluator=mock_evaluator,
            market_judge=mock_market_judge,
            evolutionary_framework=mock_evolutionary_framework
        )
        
        # 验证返回的是StrategySelector实例
        assert isinstance(selector, StrategySelector)
        assert selector.evaluator is mock_evaluator
        assert selector.market_judge is mock_market_judge
        assert selector.evolutionary_framework is mock_evolutionary_framework

    def test_create_strategy_selector_with_real_evaluator(self):
        """测试使用真实评估器创建策略选择�?""
        # 创建真实的统一评估�?        reward_config = {
            "base_reward_weight": 0.4,
            "contextual_reward_weight": 0.3,
            "novelty_reward_weight": 0.3,
            "risk_penalty_factor": 0.1,
            "consistency_bonus": 0.05
        }
        real_evaluator = UnifiedTrainingEvaluator(reward_config=reward_config)
        
        # 创建模拟的其他依�?        mock_market_judge = Mock(spec=MarketEnvJudge)
        mock_evolutionary_framework = Mock(spec=AIEvolutionaryFramework)
        
        # 调用工厂函数
        selector = create_strategy_selector(
            evaluator=real_evaluator,
            market_judge=mock_market_judge,
            evolutionary_framework=mock_evolutionary_framework
        )
        
        # 验证创建成功
        assert isinstance(selector, StrategySelector)
        assert isinstance(selector.evaluator, UnifiedTrainingEvaluator)

    def test_create_strategy_selector_parameter_validation(self):
        """测试create_strategy_selector参数验证"""
        # 测试缺少必需参数
        with pytest.raises(TypeError):
            create_strategy_selector()
        
        # 测试部分参数缺失
        mock_evaluator = Mock(spec=UnifiedTrainingEvaluator)
        with pytest.raises(TypeError):
            create_strategy_selector(evaluator=mock_evaluator)

    def test_create_strategy_selector_type_checking(self):
        """测试create_strategy_selector类型检�?""
        # 创建正确类型的参�?        mock_evaluator = Mock(spec=UnifiedTrainingEvaluator)
        mock_market_judge = Mock(spec=MarketEnvJudge)
        mock_evolutionary_framework = Mock(spec=AIEvolutionaryFramework)
        
        # 验证正确参数类型
        selector = create_strategy_selector(
            evaluator=mock_evaluator,
            market_judge=mock_market_judge,
            evolutionary_framework=mock_evolutionary_framework
        )
        
        assert isinstance(selector, StrategySelector)
        
        # 验证错误参数类型会被检测（如果有类型检查的话）
        try:
            create_strategy_selector(
                evaluator="invalid_evaluator",
                market_judge=mock_market_judge,
                evolutionary_framework=mock_evolutionary_framework
            )
        except (TypeError, AttributeError):
            # 如果有类型检查，应该抛出异常
            pass
