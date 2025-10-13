"""
参数优化器契约测�?
契约验证�?1. 与AIEvolutionaryFramework的集成契�?2. 与UnifiedConfigManagerV2的配置契�?3. 参数优化器的公共接口契约
4. 遗传算法操作的行为契�?5. 奖励机制的扩展契�?6. 优化结果的数据契�?7. 异常处理和错误恢复契�?
Author: AI Assistant
Date: 2025-01-15
"""

from dataclasses import asdict
from unittest.mock import Mock, patch

import numpy as np
import pytest

from config.unified_config_v2 import UnifiedConfigManagerV2
from zservices.ai.ai_evolutionary_framework import AIEvolutionaryFramework, RLEvaluationConfig
from zservices.autogen.parameter_optimizer import (
    OptimizationConfig,
    ParameterOptimizer,
    RewardMechanism,
)


class TestOptimizationConfigContract:
    """测试OptimizationConfig的契约规�?""
    
    def test_config_dataclass_contract(self):
        """验证配置类的数据类契�?""
        config = OptimizationConfig()
        
        # 验证是数据类
        assert hasattr(config, '__dataclass_fields__')
        
        # 验证必需字段存在
        required_fields = {
            'population_size', 'generations', 'mutation_rate', 'crossover_rate',
            'elite_ratio', 'early_stopping_patience', 'convergence_threshold',
            'tournament_size', 'adaptive_mutation', 'diversity_threshold',
            'evaluation_config'
        }
        
        actual_fields = set(config.__dataclass_fields__.keys())
        assert required_fields.issubset(actual_fields), f"缺少必需字段: {required_fields - actual_fields}"
    
    def test_config_serialization_contract(self):
        """验证配置序列化契�?""
        config = OptimizationConfig()
        
        # 验证可序列化为字�?        config_dict = asdict(config)
        assert isinstance(config_dict, dict)
        
        # 验证所有值都是可序列化的类型
        def is_serializable(obj):
            try:
                import json
                json.dumps(obj)
                return True
            except (TypeError, ValueError):
                return False
        
        for key, value in config_dict.items():
            assert is_serializable(value), f"字段 {key} 的�?{value} 不可序列�?
    
    def test_config_validation_contract(self):
        """验证配置验证契约"""
        # 验证数值范围约�?        config = OptimizationConfig()
        
        assert 0 < config.population_size <= 1000, "种群大小应在合理范围�?
        assert 0 < config.generations <= 10000, "代数应在合理范围�?
        assert 0.0 <= config.mutation_rate <= 1.0, "变异率应在[0,1]范围�?
        assert 0.0 <= config.crossover_rate <= 1.0, "交叉率应在[0,1]范围�?
        assert 0.0 <= config.elite_ratio <= 1.0, "精英比例应在[0,1]范围�?
        assert config.early_stopping_patience > 0, "早停耐心应为正数"
        assert config.convergence_threshold > 0, "收敛阈值应为正�?
        assert config.tournament_size > 0, "锦标赛大小应为正�?
        assert isinstance(config.adaptive_mutation, bool), "自适应变异应为布尔�?
        assert config.diversity_threshold >= 0, "多样性阈值应非负"
    
    def test_evaluation_config_contract(self):
        """验证评估配置契约"""
        config = OptimizationConfig()
        eval_config = config.evaluation_config
        
        # 验证评估配置结构
        assert isinstance(eval_config, dict), "评估配置应为字典"
        
        # 验证必需的评估参�?        expected_keys = {'n_eval_episodes', 'eval_freq', 'deterministic'}
        actual_keys = set(eval_config.keys())
        assert expected_keys.issubset(actual_keys), f"评估配置缺少必需�? {expected_keys - actual_keys}"
        
        # 验证参数类型和范�?        assert isinstance(eval_config['n_eval_episodes'], int) and eval_config['n_eval_episodes'] > 0
        assert isinstance(eval_config['eval_freq'], int) and eval_config['eval_freq'] > 0
        assert isinstance(eval_config['deterministic'], bool)


class TestRewardMechanismContract:
    """测试RewardMechanism的契约规�?""
    
    def setup_method(self):
        """测试前置设置"""
        self.reward_mechanism = RewardMechanism()
    
    def test_initialization_contract(self):
        """验证初始化契�?""
        # 验证必需属性存�?        assert hasattr(self.reward_mechanism, 'reward_functions')
        assert hasattr(self.reward_mechanism, 'weights')
        assert hasattr(self.reward_mechanism, 'config')
        assert hasattr(self.reward_mechanism, 'logger')
        
        # 验证属性类�?        assert isinstance(self.reward_mechanism.reward_functions, dict)
        assert isinstance(self.reward_mechanism.weights, dict)
        assert isinstance(self.reward_mechanism.config, dict)
        
        # 验证默认奖励函数注册
        default_functions = {'fitness_reward', 'diversity_reward', 'stability_reward'}
        registered_functions = set(self.reward_mechanism.reward_functions.keys())
        assert default_functions.issubset(registered_functions), f"缺少默认奖励函数: {default_functions - registered_functions}"
    
    def test_reward_function_registration_contract(self):
        """验证奖励函数注册契约"""
        def test_reward_function(individual, context):
            return 0.5
        
        # 验证注册接口
        self.reward_mechanism.register_reward_function("test", test_reward_function, 0.3)
        
        # 验证注册结果
        assert "test" in self.reward_mechanism.reward_functions
        assert self.reward_mechanism.reward_functions["test"] == test_reward_function
        assert self.reward_mechanism.weights["test"] == 0.3
        
        # 验证函数签名契约
        individual = {"param": 1.0}
        context = {"fitness_score": 0.8}
        
        try:
            result = test_reward_function(individual, context)
            assert isinstance(result, (int, float)), "奖励函数应返回数�?
        except Exception as e:
            pytest.fail(f"奖励函数调用失败: {e}")
    
    def test_composite_reward_calculation_contract(self):
        """验证复合奖励计算契约"""
        individual = {"param1": 1.0, "param2": 2.0}
        context = {"fitness_score": 0.8, "population": [individual]}
        
        reward = self.reward_mechanism.calculate_composite_reward(individual, context)
        
        # 验证返回值契�?        assert isinstance(reward, (int, float)), "复合奖励应为数�?
        assert not np.isnan(reward), "复合奖励不应为NaN"
        assert not np.isinf(reward), "复合奖励不应为无穷大"
        
        # 验证奖励范围合理性（虽然没有严格限制，但应该在合理范围内�?        assert -1000 <= reward <= 1000, "复合奖励应在合理范围�?
    
    def test_dynamic_weight_adjustment_contract(self):
        """验证动态权重调整契�?""
        original_weights = dict(self.reward_mechanism.weights)
        
        # 验证原始权重已正确保�?        assert isinstance(original_weights, dict)
        assert len(original_weights) > 0
        
        # 验证支持的市场条�?        supported_conditions = ["bull", "bear", "sideways", "high_vol", "low_vol"]
        
        for condition in supported_conditions:
            self.reward_mechanism.adjust_weights_dynamically(condition)
            
            # 验证权重仍然存在且为数�?            for name, weight in self.reward_mechanism.weights.items():
                assert isinstance(weight, (int, float)), f"权重 {name} 应为数�?
                assert weight >= 0, f"权重 {name} 应非�?
        
        # 验证不支持的条件不会崩溃
        self.reward_mechanism.adjust_weights_dynamically("unknown_condition")
        
        # 权重字典结构应保持完�?        assert isinstance(self.reward_mechanism.weights, dict)
    
    def test_reward_function_error_handling_contract(self):
        """验证奖励函数错误处理契约"""
        def error_function(individual, context):
            raise ValueError("Test error")
        
        self.reward_mechanism.register_reward_function("error", error_function, 1.0)
        
        individual = {"param": 1.0}
        context = {"fitness_score": 0.5}
        
        # 验证错误处理不会导致整体失败
        reward = self.reward_mechanism.calculate_composite_reward(individual, context)
        
        assert isinstance(reward, (int, float)), "即使有错误函数，也应返回有效奖励"
        assert not np.isnan(reward), "错误处理后不应返回NaN"


class TestParameterOptimizerContract:
    """测试ParameterOptimizer的契约规�?""
    
    def setup_method(self):
        """测试前置设置"""
        self.mock_ai_framework = Mock(spec=AIEvolutionaryFramework)
        self.config = OptimizationConfig(population_size=10, generations=5)
        self.optimizer = ParameterOptimizer(
            ai_framework=self.mock_ai_framework,
            config=self.config
        )
    
    def test_initialization_contract(self):
        """验证初始化契�?""
        # 验证必需属性存�?        required_attributes = [
            'ai_framework', 'config', 'reward_mechanism', 'logger',
            'config_manager', '_current_generation', '_best_individual',
            '_best_fitness', '_fitness_history', '_diversity_history',
            '_convergence_counter', '_stats'
        ]
        
        for attr in required_attributes:
            assert hasattr(self.optimizer, attr), f"缺少必需属�? {attr}"
        
        # 验证初始状�?        assert self.optimizer._current_generation == 0
        assert self.optimizer._best_fitness == float('-inf')
        assert self.optimizer._best_individual is None
        assert isinstance(self.optimizer._fitness_history, list)
        assert isinstance(self.optimizer._stats, dict)
    
    def test_config_manager_integration_contract(self):
        """验证配置管理器集成契�?""
        # 验证配置管理器类�?        assert isinstance(self.optimizer.config_manager, UnifiedConfigManagerV2)
        
        # 验证配置管理器方法可�?        assert hasattr(self.optimizer.config_manager, 'get_config')
        
        # 验证可以获取配置（即使为空）
        try:
            config = self.optimizer.config_manager.get_config("parameter_optimizer", {})
            assert isinstance(config, dict)
        except Exception as e:
            pytest.fail(f"配置管理器集成失�? {e}")
    
    def test_ai_framework_integration_contract(self):
        """验证AI框架集成契约"""
        # 验证AI框架接口
        if self.optimizer.ai_framework:
            assert hasattr(self.optimizer.ai_framework, '_evaluate_individual_with_rl')
        
        # 验证评估配置转换
        rl_config = RLEvaluationConfig(**self.config.evaluation_config)
        assert isinstance(rl_config, RLEvaluationConfig)
        
        # 验证评估调用契约
        self.mock_ai_framework._evaluate_individual_with_rl.return_value = 0.8
        
        individual = {"param": 1.0}
        population = [individual]
        context = {}
        
        fitness_scores = self.optimizer.evaluate_population(population, context)
        
        assert len(fitness_scores) == len(population)
        assert all(isinstance(score, (int, float)) for score in fitness_scores)
        
        # 验证AI框架被正确调�?        self.mock_ai_framework._evaluate_individual_with_rl.assert_called()
    
    def test_population_initialization_contract(self):
        """验证种群初始化契�?""
        param_space = {
            "numeric_range": (1.0, 10.0),
            "integer_range": (1, 10),
            "discrete_choice": ["A", "B", "C"],
            "nested_config": {
                "sub_param1": (0.1, 1.0),
                "sub_param2": ["X", "Y"]
            },
            "fixed_value": "constant"
        }
        
        population = self.optimizer.initialize_population(param_space, 5)
        
        # 验证种群结构契约
        assert isinstance(population, list)
        assert len(population) == 5
        
        for individual in population:
            assert isinstance(individual, dict)
            assert "id" in individual, "每个个体必须有ID"
            
            # 验证参数范围契约
            assert 1.0 <= individual["numeric_range"] <= 10.0
            assert 1 <= individual["integer_range"] <= 10
            assert individual["discrete_choice"] in ["A", "B", "C"]
            assert individual["fixed_value"] == "constant"
            
            # 验证嵌套参数契约
            nested = individual["nested_config"]
            assert isinstance(nested, dict)
            assert 0.1 <= nested["sub_param1"] <= 1.0
            assert nested["sub_param2"] in ["X", "Y"]
    
    def test_genetic_operations_contract(self):
        """验证遗传算法操作契约"""
        # 测试选择操作契约
        population = [
            {"id": "ind1", "param": 1.0},
            {"id": "ind2", "param": 2.0},
            {"id": "ind3", "param": 3.0}
        ]
        fitness_scores = [0.1, 0.9, 0.5]
        
        selected = self.optimizer.selection(population, fitness_scores)
        
        assert isinstance(selected, list)
        assert len(selected) == len(population)
        assert all(isinstance(ind, dict) for ind in selected)
        assert all("id" in ind for ind in selected)
        
        # 测试交叉操作契约
        parent1 = {"id": "p1", "param1": 1.0, "param2": 2.0}
        parent2 = {"id": "p2", "param1": 3.0, "param2": 4.0}
        
        child1, child2 = self.optimizer.crossover(parent1, parent2)
        
        assert isinstance(child1, dict) and isinstance(child2, dict)
        assert child1["id"] != parent1["id"] and child2["id"] != parent2["id"]
        assert "param1" in child1 and "param2" in child1
        assert "param1" in child2 and "param2" in child2
        
        # 测试变异操作契约
        individual = {"id": "ind", "param": 1.0}
        mutated = self.optimizer.mutation(individual, 0.1)
        
        assert isinstance(mutated, dict)
        assert mutated["id"] != individual["id"]
        assert "param" in mutated
        assert individual["param"] == 1.0  # 原个体不�?    
    def test_optimization_result_contract(self):
        """验证优化结果契约"""
        self.mock_ai_framework._evaluate_individual_with_rl.return_value = 0.8
        
        param_space = {"param": (1, 10)}
        context = {}
        
        result = self.optimizer.run_optimization(param_space, context)
        
        # 验证结果结构契约
        required_keys = {
            "best_individual", "best_fitness", "generations_completed",
            "fitness_history", "statistics", "convergence_info"
        }
        
        actual_keys = set(result.keys())
        assert required_keys.issubset(actual_keys), f"结果缺少必需�? {required_keys - actual_keys}"
        
        # 验证结果类型契约
        assert isinstance(result["best_individual"], (dict, type(None)))
        assert isinstance(result["best_fitness"], (int, float))
        assert isinstance(result["generations_completed"], int)
        assert isinstance(result["fitness_history"], list)
        assert isinstance(result["statistics"], dict)
        assert isinstance(result["convergence_info"], dict)
        
        # 验证收敛信息契约
        convergence_info = result["convergence_info"]
        assert "converged" in convergence_info
        assert isinstance(convergence_info["converged"], bool)
        
        # 验证统计信息契约
        stats = result["statistics"]
        required_stats = {"total_evaluations", "successful_evaluations", "failed_evaluations"}
        assert required_stats.issubset(set(stats.keys()))
        
        for stat_key in required_stats:
            assert isinstance(stats[stat_key], int)
            assert stats[stat_key] >= 0
    
    def test_error_handling_contract(self):
        """验证错误处理契约"""
        # 测试种群初始化失败处�?        with patch.object(self.optimizer, 'initialize_population', return_value=[]):
            result = self.optimizer.run_optimization({"param": (1, 10)}, {})
            
            assert "error" in result
            assert result["best_individual"] is None
            assert result["best_fitness"] == 0.0
        
        # 测试评估失败处理
        self.mock_ai_framework._evaluate_individual_with_rl.side_effect = Exception("Evaluation error")
        
        population = [{"id": "ind1", "param": 1.0}]
        fitness_scores = self.optimizer.evaluate_population(population, {})
        
        # 应该返回默认值而不是崩�?        assert len(fitness_scores) == 1
        assert fitness_scores[0] == 0.0
        
        # 统计信息应该记录失败
        assert self.optimizer._stats["failed_evaluations"] > 0
    
    def test_logging_contract(self):
        """验证日志记录契约"""
        # 验证日志器存�?        assert hasattr(self.optimizer, 'logger')
        assert self.optimizer.logger is not None
        
        # 验证日志方法可用
        log_methods = ['debug', 'info', 'warning', 'error']
        for method in log_methods:
            assert hasattr(self.optimizer.logger, method)
    
    def test_thread_safety_contract(self):
        """验证线程安全契约"""
        # 验证优化器实例状态隔�?        optimizer1 = ParameterOptimizer(config=OptimizationConfig(population_size=5))
        optimizer2 = ParameterOptimizer(config=OptimizationConfig(population_size=10))
        
        # 修改一个实例不应影响另一�?        optimizer1._current_generation = 5
        optimizer1._best_fitness = 0.8
        
        assert optimizer2._current_generation == 0
        assert optimizer2._best_fitness == float('-inf')
        
        # 验证配置独立�?        assert optimizer1.config.population_size == 5
        assert optimizer2.config.population_size == 10


class TestSystemIntegrationContract:
    """测试系统集成契约"""
    
    def test_config_system_integration_contract(self):
        """验证配置系统集成契约"""
        # 验证可以使用统一配置管理�?        config_manager = UnifiedConfigManagerV2()
        optimizer = ParameterOptimizer()
        
        # 验证配置管理器实例一致�?        assert optimizer.config_manager is config_manager or isinstance(optimizer.config_manager, UnifiedConfigManagerV2)
        
        # 验证配置获取接口
        try:
            config = optimizer.config_manager.get_config("parameter_optimizer", {})
            assert isinstance(config, dict)
        except Exception as e:
            pytest.fail(f"配置系统集成失败: {e}")
    
    def test_ai_framework_compatibility_contract(self):
        """验证AI框架兼容性契�?""
        # 验证可以在没有AI框架的情况下工作
        optimizer_without_ai = ParameterOptimizer()
        
        param_space = {"param": (1, 10)}
        context = {}
        
        result = optimizer_without_ai.run_optimization(param_space, context)
        
        # 应该能正常完成优�?        assert result["best_individual"] is not None
        assert result["best_fitness"] >= 0.0
        
        # 验证与真实AI框架的兼容性（通过Mock验证接口�?        mock_framework = Mock(spec=AIEvolutionaryFramework)
        mock_framework._evaluate_individual_with_rl.return_value = 0.7
        
        optimizer_with_ai = ParameterOptimizer(ai_framework=mock_framework)
        result_with_ai = optimizer_with_ai.run_optimization(param_space, context)
        
        assert result_with_ai["best_individual"] is not None
        assert mock_framework._evaluate_individual_with_rl.called
    
    def test_extensibility_contract(self):
        """验证扩展性契�?""
        optimizer = ParameterOptimizer()
        
        # 验证可以扩展奖励机制
        def custom_reward(individual, context):
            return sum(individual.get(k, 0) for k in individual if isinstance(individual.get(k), (int, float)))
        
        optimizer.reward_mechanism.register_reward_function("custom", custom_reward, 0.5)
        
        # 验证扩展后仍能正常工�?        individual = {"param1": 1.0, "param2": 2.0}
        context = {"fitness_score": 0.8, "population": [individual]}
        
        reward = optimizer.reward_mechanism.calculate_composite_reward(individual, context)
        assert isinstance(reward, (int, float))
    
    def test_backward_compatibility_contract(self):
        """验证向后兼容性契�?""
        # 验证默认参数的向后兼容�?        optimizer_default = ParameterOptimizer()
        optimizer_explicit = ParameterOptimizer(
            ai_framework=None,
            config=OptimizationConfig()
        )
        
        # 两种初始化方式应该产生相同的行为
        assert type(optimizer_default.config) is type(optimizer_explicit.config)
        assert optimizer_default.ai_framework == optimizer_explicit.ai_framework
        
        # 验证接口稳定�?        required_methods = [
            'initialize_population', 'evaluate_population', 'selection',
            'crossover', 'mutation', 'run_optimization'
        ]
        
        for method in required_methods:
            assert hasattr(optimizer_default, method)
            assert callable(getattr(optimizer_default, method))


class TestPerformanceContract:
    """测试性能契约"""
    
    def test_memory_usage_contract(self):
        """验证内存使用契约"""
        import gc
        
        # 测试大种群的内存使用
        config = OptimizationConfig(population_size=100, generations=2)
        optimizer = ParameterOptimizer(config=config)
        
        param_space = {"param": (1, 100)}
        
        # 记录初始内存
        gc.collect()
        initial_objects = len(gc.get_objects())
        
        # 运行优化（仅测试内存使用，不保存结果�?        optimizer.run_optimization(param_space, {})
        
        # 检查内存增长是否合�?        gc.collect()
        final_objects = len(gc.get_objects())
        
        # 内存增长应该在合理范围内（这是一个宽松的检查）
        memory_growth = final_objects - initial_objects
        assert memory_growth < 10000, f"内存增长过大: {memory_growth} 个对�?
    
    def test_execution_time_contract(self):
        """验证执行时间契约"""
        import time
        
        config = OptimizationConfig(population_size=20, generations=3)
        optimizer = ParameterOptimizer(config=config)
        
        param_space = {"param": (1, 10)}
        context = {}
        
        start_time = time.time()
        result = optimizer.run_optimization(param_space, context)
        end_time = time.time()
        
        execution_time = end_time - start_time
        
        # 执行时间应该在合理范围内（小规模优化应该很快完成�?        assert execution_time < 30.0, f"执行时间过长: {execution_time:.2f} �?
        
        # 验证结果有效�?        assert result["best_individual"] is not None
        assert result["generations_completed"] <= config.generations


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
