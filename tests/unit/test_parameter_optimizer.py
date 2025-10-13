"""
参数优化器单元测�?
测试覆盖�?1. OptimizationConfig数据�?2. RewardMechanism奖励机制
3. ParameterOptimizer核心功能
4. 遗传算法操作（选择、交叉、变异）
5. 种群初始化和评估
6. 优化流程和早停机�?7. 异常处理和边界情�?
Author: AI Assistant
Date: 2025-01-15
"""

import copy
from dataclasses import asdict
from unittest.mock import Mock, patch

import pytest

from zservices.ai.ai_evolutionary_framework import AIEvolutionaryFramework
from zservices.autogen.parameter_optimizer import (
    OptimizationConfig,
    ParameterOptimizer,
    RewardMechanism,
)


class TestOptimizationConfig:
    """测试OptimizationConfig数据�?""
    
    def test_default_config(self):
        """测试默认配置"""
        config = OptimizationConfig()
        
        assert config.population_size == 50
        assert config.generations == 100
        assert config.mutation_rate == 0.1
        assert config.crossover_rate == 0.8
        assert config.elite_ratio == 0.1
        assert config.early_stopping_patience == 20
        assert config.convergence_threshold == 1e-6
        assert config.tournament_size == 3
        assert config.adaptive_mutation is True
        assert config.diversity_threshold == 0.01
        assert isinstance(config.evaluation_config, dict)
    
    def test_custom_config(self):
        """测试自定义配�?""
        custom_config = OptimizationConfig(
            population_size=100,
            generations=200,
            mutation_rate=0.2,
            crossover_rate=0.9,
            elite_ratio=0.2,
            early_stopping_patience=30,
            convergence_threshold=1e-5,
            tournament_size=5,
            adaptive_mutation=False,
            diversity_threshold=0.02
        )
        
        assert custom_config.population_size == 100
        assert custom_config.generations == 200
        assert custom_config.mutation_rate == 0.2
        assert custom_config.crossover_rate == 0.9
        assert custom_config.elite_ratio == 0.2
        assert custom_config.early_stopping_patience == 30
        assert custom_config.convergence_threshold == 1e-5
        assert custom_config.tournament_size == 5
        assert custom_config.adaptive_mutation is False
        assert custom_config.diversity_threshold == 0.02
    
    def test_config_serialization(self):
        """测试配置序列�?""
        config = OptimizationConfig()
        config_dict = asdict(config)
        
        assert isinstance(config_dict, dict)
        assert "population_size" in config_dict
        assert "evaluation_config" in config_dict


class TestRewardMechanism:
    """测试RewardMechanism奖励机制"""
    
    def setup_method(self):
        """测试前置设置"""
        self.reward_mechanism = RewardMechanism()
    
    def test_initialization(self):
        """测试初始�?""
        assert isinstance(self.reward_mechanism.reward_functions, dict)
        assert isinstance(self.reward_mechanism.weights, dict)
        
        # 检查默认奖励函�?        assert "fitness_reward" in self.reward_mechanism.reward_functions
        assert "diversity_reward" in self.reward_mechanism.reward_functions
        assert "stability_reward" in self.reward_mechanism.reward_functions
    
    def test_register_reward_function(self):
        """测试注册奖励函数"""
        def custom_reward(individual, context):
            return 0.5
        
        self.reward_mechanism.register_reward_function("custom", custom_reward, 0.3)
        
        assert "custom" in self.reward_mechanism.reward_functions
        assert self.reward_mechanism.weights["custom"] == 0.3
        assert self.reward_mechanism.reward_functions["custom"] == custom_reward
    
    def test_calculate_composite_reward(self):
        """测试复合奖励计算"""
        individual = {"param1": 1.0, "param2": 2.0}
        context = {"fitness_score": 0.8, "population": [individual]}
        
        reward = self.reward_mechanism.calculate_composite_reward(individual, context)
        
        assert isinstance(reward, float)
        assert 0.0 <= reward <= 1.0
    
    def test_calculate_composite_reward_with_custom_function(self):
        """测试带自定义函数的复合奖励计�?""
        def high_reward(individual, context):
            return 1.0
        
        self.reward_mechanism.register_reward_function("high", high_reward, 2.0)
        
        individual = {"param1": 1.0}
        context = {"fitness_score": 0.5, "population": [individual]}
        
        reward = self.reward_mechanism.calculate_composite_reward(individual, context)
        
        assert isinstance(reward, float)
        assert reward > 0.5  # 应该受到高权重函数影�?    
    def test_adjust_weights_dynamically(self):
        """测试动态权重调�?""
        # 修复：移除未使用的original_weights变量
        # original_weights = copy.deepcopy(self.reward_mechanism.weights)
        
        # 测试高波动市�?        self.reward_mechanism.adjust_weights_dynamically("high_vol")
        assert self.reward_mechanism.weights["stability_reward"] == 0.4
        assert self.reward_mechanism.weights["diversity_reward"] == 0.05
        
        # 测试低波动市�?        self.reward_mechanism.adjust_weights_dynamically("low_vol")
        assert self.reward_mechanism.weights["diversity_reward"] == 0.3
        assert self.reward_mechanism.weights["stability_reward"] == 0.1
        
        # 测试趋势市场
        self.reward_mechanism.adjust_weights_dynamically("bull")
        assert self.reward_mechanism.weights["stability_reward"] == 0.2
        assert self.reward_mechanism.weights["diversity_reward"] == 0.1
    
    def test_diversity_reward_calculation(self):
        """测试多样性奖励计�?""
        individual1 = {"param1": 1.0, "param2": 2.0}
        individual2 = {"param1": 3.0, "param2": 4.0}
        population = [individual1, individual2]
        
        context = {"population": population}
        
        diversity_reward = self.reward_mechanism._calculate_diversity_reward(individual1, context)
        
        assert isinstance(diversity_reward, float)
        assert diversity_reward >= 0.0
    
    def test_stability_reward_calculation(self):
        """测试稳定性奖励计�?""
        individual = {"param1": 1.0}
        history = [
            {"fitness": 0.8},
            {"fitness": 0.82},
            {"fitness": 0.81},
            {"fitness": 0.83}
        ]
        context = {"performance_history": history}
        
        stability_reward = self.reward_mechanism._calculate_stability_reward(individual, context)
        
        assert isinstance(stability_reward, float)
        assert 0.0 <= stability_reward <= 1.0
    
    def test_individual_distance_calculation(self):
        """测试个体距离计算"""
        ind1 = {"param1": 1.0, "param2": 2.0, "param3": "A"}
        ind2 = {"param1": 3.0, "param2": 2.0, "param3": "B"}
        
        distance = self.reward_mechanism._calculate_individual_distance(ind1, ind2)
        
        assert isinstance(distance, float)
        assert distance >= 0.0
    
    def test_reward_function_error_handling(self):
        """测试奖励函数错误处理"""
        def error_function(individual, context):
            raise ValueError("Test error")
        
        self.reward_mechanism.register_reward_function("error", error_function, 1.0)
        
        individual = {"param1": 1.0}
        context = {"fitness_score": 0.5}
        
        # 应该能处理错误并返回有效�?        reward = self.reward_mechanism.calculate_composite_reward(individual, context)
        assert isinstance(reward, float)


class TestParameterOptimizer:
    """测试ParameterOptimizer参数优化�?""
    
    def setup_method(self):
        """测试前置设置"""
        self.mock_ai_framework = Mock(spec=AIEvolutionaryFramework)
        self.config = OptimizationConfig(
            population_size=10,
            generations=5,
            early_stopping_patience=3
        )
        self.optimizer = ParameterOptimizer(
            ai_framework=self.mock_ai_framework,
            config=self.config
        )
    
    def test_initialization(self):
        """测试初始�?""
        assert self.optimizer.ai_framework == self.mock_ai_framework
        assert self.optimizer.config == self.config
        assert isinstance(self.optimizer.reward_mechanism, RewardMechanism)
        assert self.optimizer._current_generation == 0
        assert self.optimizer._best_fitness == float('-inf')
        assert self.optimizer._best_individual is None
    
    def test_initialization_without_ai_framework(self):
        """测试无AI框架初始�?""
        optimizer = ParameterOptimizer(config=self.config)
        
        assert optimizer.ai_framework is None
        assert optimizer.config == self.config
    
    def test_initialize_population_numeric_range(self):
        """测试数值范围参数的种群初始�?""
        param_space = {
            "learning_rate": (0.001, 0.1),
            "batch_size": (16, 128),
            "hidden_units": (64, 512)
        }
        
        population = self.optimizer.initialize_population(param_space, 5)
        
        assert len(population) == 5
        for individual in population:
            assert "id" in individual
            assert 0.001 <= individual["learning_rate"] <= 0.1
            assert 16 <= individual["batch_size"] <= 128
            assert 64 <= individual["hidden_units"] <= 512
            assert isinstance(individual["batch_size"], int)
            assert isinstance(individual["hidden_units"], int)
    
    def test_initialize_population_discrete_choices(self):
        """测试离散选择参数的种群初始化"""
        param_space = {
            "optimizer": ["adam", "sgd", "rmsprop"],
            "activation": ["relu", "tanh", "sigmoid"],
            "dropout_rate": [0.1, 0.2, 0.3, 0.4, 0.5]
        }
        
        population = self.optimizer.initialize_population(param_space, 5)
        
        assert len(population) == 5
        for individual in population:
            assert individual["optimizer"] in ["adam", "sgd", "rmsprop"]
            assert individual["activation"] in ["relu", "tanh", "sigmoid"]
            assert individual["dropout_rate"] in [0.1, 0.2, 0.3, 0.4, 0.5]
    
    def test_initialize_population_nested_params(self):
        """测试嵌套参数的种群初始化"""
        param_space = {
            "model_config": {
                "layers": (2, 5),
                "units_per_layer": (32, 256),
                "activation": ["relu", "tanh"]
            },
            "training_config": {
                "epochs": (10, 100),
                "learning_rate": (0.001, 0.1)
            }
        }
        
        population = self.optimizer.initialize_population(param_space, 3)
        
        assert len(population) == 3
        for individual in population:
            assert "model_config" in individual
            assert "training_config" in individual
            
            model_config = individual["model_config"]
            assert 2 <= model_config["layers"] <= 5
            assert 32 <= model_config["units_per_layer"] <= 256
            assert model_config["activation"] in ["relu", "tanh"]
            
            training_config = individual["training_config"]
            assert 10 <= training_config["epochs"] <= 100
            assert 0.001 <= training_config["learning_rate"] <= 0.1
    
    def test_initialize_population_fixed_values(self):
        """测试固定值参数的种群初始�?""
        param_space = {
            "fixed_param": "fixed_value",
            "variable_param": (1, 10)
        }
        
        population = self.optimizer.initialize_population(param_space, 3)
        
        for individual in population:
            assert individual["fixed_param"] == "fixed_value"
            assert 1 <= individual["variable_param"] <= 10
    
    def test_evaluate_population_with_ai_framework(self):
        """测试使用AI框架的种群评�?""
        # 模拟AI框架返回�?        self.mock_ai_framework._evaluate_individual_with_rl.return_value = 0.8
        
        population = [
            {"id": "ind1", "param1": 1.0},
            {"id": "ind2", "param1": 2.0}
        ]
        context = {"test_context": True}
        
        fitness_scores = self.optimizer.evaluate_population(population, context)
        
        assert len(fitness_scores) == 2
        assert all(isinstance(score, float) for score in fitness_scores)
        assert self.mock_ai_framework._evaluate_individual_with_rl.call_count == 2
    
    def test_evaluate_population_without_ai_framework(self):
        """测试无AI框架的种群评�?""
        optimizer = ParameterOptimizer(config=self.config)
        
        population = [
            {"id": "ind1", "param1": 1.0},
            {"id": "ind2", "param1": 2.0}
        ]
        context = {}
        
        with patch('random.uniform', return_value=0.7):
            # Mock复合奖励计算，使其返回基础适应�?            with patch.object(optimizer.reward_mechanism, 'calculate_composite_reward', 
                            side_effect=lambda ind, ctx: ctx.get('fitness_score', 0.0)):
                fitness_scores = optimizer.evaluate_population(population, context)
        
        assert len(fitness_scores) == 2
        assert all(score == 0.7 for score in fitness_scores)
    
    def test_evaluate_population_with_errors(self):
        """测试评估过程中的错误处理"""
        self.mock_ai_framework._evaluate_individual_with_rl.side_effect = [0.8, Exception("Evaluation error")]
        
        population = [
            {"id": "ind1", "param1": 1.0},
            {"id": "ind2", "param1": 2.0}
        ]
        context = {}
        
        fitness_scores = self.optimizer.evaluate_population(population, context)
        
        assert len(fitness_scores) == 2
        assert fitness_scores[0] > 0  # 第一个成�?        assert fitness_scores[1] == 0.0  # 第二个失败，返回0
    
    def test_selection_elite_preservation(self):
        """测试精英保留选择"""
        population = [
            {"id": "ind1", "param1": 1.0},
            {"id": "ind2", "param1": 2.0},
            {"id": "ind3", "param1": 3.0},
            {"id": "ind4", "param1": 4.0}
        ]
        fitness_scores = [0.1, 0.9, 0.3, 0.7]
        
        selected = self.optimizer.selection(population, fitness_scores)
        
        assert len(selected) == len(population)
        # 第一个应该是最佳个体（fitness=0.9�?        assert selected[0]["param1"] == 2.0
    
    def test_crossover_operation(self):
        """测试交叉操作"""
        parent1 = {"id": "p1", "param1": 1.0, "param2": 2.0, "param3": "A"}
        parent2 = {"id": "p2", "param1": 3.0, "param2": 4.0, "param3": "B"}
        
        child1, child2 = self.optimizer.crossover(parent1, parent2)
        
        # 检查ID更新
        assert child1["id"] != parent1["id"]
        assert child2["id"] != parent2["id"]
        
        # 检查参数交�?        assert child1["param1"] in [1.0, 3.0]
        assert child2["param1"] in [1.0, 3.0]
    
    def test_mutation_operation(self):
        """测试变异操作"""
        individual = {"id": "ind1", "param1": 1.0, "param2": 100, "param3": [1, 2, 3]}
        
        with patch('random.random', return_value=0.05):  # 确保变异发生
            with patch('numpy.random.normal', return_value=0.1):
                mutated = self.optimizer.mutation(individual, 0.1)
        
        # 检查ID更新
        assert mutated["id"] != individual["id"]
        
        # 原个体不应被修改
        assert individual["param1"] == 1.0
    
    def test_mutation_different_parameter_types(self):
        """测试不同参数类型的变�?""
        individual = {
            "id": "ind1",
            "float_param": 1.5,
            "int_param": 10,
            "list_param": [1, 2, 3],
            "dict_param": {"key": 5},
            "string_param": "test"
        }
        
        with patch('random.random', return_value=0.0):  # 确保所有参数都变异
            mutated = self.optimizer.mutation(individual, 1.0)
        
        # 检查各种类型的处理
        assert isinstance(mutated["float_param"], float)
        assert isinstance(mutated["int_param"], int)
        assert isinstance(mutated["list_param"], list)
        assert isinstance(mutated["dict_param"], dict)
        assert mutated["string_param"] == "test"  # 字符串不变异
    
    def test_tournament_selection(self):
        """测试锦标赛选择"""
        population = [
            {"id": "ind1", "param1": 1.0},
            {"id": "ind2", "param1": 2.0},
            {"id": "ind3", "param1": 3.0}
        ]
        fitness_scores = [0.1, 0.9, 0.3]
        
        with patch('random.sample', return_value=[0, 1, 2]):
            winner = self.optimizer._tournament_selection(population, fitness_scores)
        
        # 应该选择适应度最高的个体
        assert winner["param1"] == 2.0
    
    def test_adaptive_mutation_rate(self):
        """测试自适应变异�?""
        # 测试早期代数
        self.optimizer._current_generation = 0
        early_rate = self.optimizer._get_adaptive_mutation_rate(0)
        
        # 测试后期代数
        late_rate = self.optimizer._get_adaptive_mutation_rate(self.config.generations - 1)
        
        # 早期变异率应该高于后�?        assert early_rate >= late_rate
        
        # 测试收敛状态下的变异率增加
        self.optimizer._convergence_counter = 10
        # 使用合理的代数值（在配置范围内�?        mid_generation = self.config.generations // 2
        convergence_rate = self.optimizer._get_adaptive_mutation_rate(mid_generation)
        
        # 收敛时变异率应该增加
        assert convergence_rate > self.config.mutation_rate
    
    def test_population_diversity_calculation(self):
        """测试种群多样性计�?""
        # 高多样性种�?        diverse_population = [
            {"param1": 1.0, "param2": 1.0},
            {"param1": 5.0, "param2": 5.0},
            {"param1": 10.0, "param2": 10.0}
        ]
        
        # 低多样性种�?        similar_population = [
            {"param1": 1.0, "param2": 1.0},
            {"param1": 1.1, "param2": 1.1},
            {"param1": 1.2, "param2": 1.2}
        ]
        
        diverse_score = self.optimizer._calculate_population_diversity(diverse_population)
        similar_score = self.optimizer._calculate_population_diversity(similar_population)
        
        assert diverse_score > similar_score
        assert diverse_score >= 0.0
        assert similar_score >= 0.0
    
    def test_early_stopping_conditions(self):
        """测试早停条件"""
        # 测试收敛早停
        self.optimizer._convergence_counter = self.config.early_stopping_patience
        assert self.optimizer._should_early_stop() is True
        
        # 测试多样性早�?        self.optimizer._convergence_counter = 0
        self.optimizer._fitness_history = [
            {"diversity": 0.005} for _ in range(15)
        ]
        assert self.optimizer._should_early_stop() is True
        
        # 测试正常情况
        self.optimizer._convergence_counter = 0
        self.optimizer._fitness_history = [
            {"diversity": 0.1} for _ in range(5)
        ]
        assert self.optimizer._should_early_stop() is False
    
    @patch('zservices.autogen.parameter_optimizer.datetime')
    def test_run_optimization_success(self, mock_datetime):
        """测试成功的优化运�?""
        # 模拟时间
        mock_datetime.now.return_value = "2025-01-15"
        
        # 模拟AI框架评估
        self.mock_ai_framework._evaluate_individual_with_rl.return_value = 0.8
        
        param_space = {
            "param1": (1, 10),
            "param2": ["A", "B", "C"]
        }
        context = {"test": True}
        
        result = self.optimizer.run_optimization(param_space, context)
        
        assert "best_individual" in result
        assert "best_fitness" in result
        assert "generations_completed" in result
        assert "fitness_history" in result
        assert "statistics" in result
        assert "convergence_info" in result
        
        assert result["best_individual"] is not None
        assert result["best_fitness"] > 0
        assert len(result["fitness_history"]) > 0
    
    def test_run_optimization_early_stopping(self):
        """测试早停的优化运�?""
        # 设置会触发早停的配置
        config = OptimizationConfig(
            population_size=5,
            generations=100,
            early_stopping_patience=2
        )
        optimizer = ParameterOptimizer(
            ai_framework=self.mock_ai_framework,
            config=config
        )
        
        # 模拟稳定的适应度（触发收敛�?        self.mock_ai_framework._evaluate_individual_with_rl.return_value = 0.5
        
        param_space = {"param1": (1, 10)}
        context = {}
        
        result = optimizer.run_optimization(param_space, context)
        
        # 应该在早停触发前结束
        assert result["generations_completed"] < config.generations
        assert result["convergence_info"]["converged"] is True
    
    def test_run_optimization_population_initialization_failure(self):
        """测试种群初始化失败的处理"""
        with patch.object(self.optimizer, 'initialize_population', return_value=[]):
            param_space = {"param1": (1, 10)}
            context = {}
            
            result = self.optimizer.run_optimization(param_space, context)
            
            assert "error" in result
            assert result["best_individual"] is None
            assert result["best_fitness"] == 0.0
    
    def test_run_optimization_evaluation_failure(self):
        """测试评估失败的处�?""
        with patch.object(self.optimizer, 'evaluate_population', side_effect=Exception("Evaluation failed")):
            param_space = {"param1": (1, 10)}
            context = {}
            
            result = self.optimizer.run_optimization(param_space, context)
            
            assert "error" in result
            assert "Evaluation failed" in result["error"]
    
    def test_statistics_tracking(self):
        """测试统计信息跟踪"""
        # 模拟成功和失败的评估
        self.mock_ai_framework._evaluate_individual_with_rl.side_effect = [
            0.8, Exception("Error"), 0.7, 0.9
        ]
        
        population = [{"id": f"ind{i}"} for i in range(4)]
        context = {}
        
        self.optimizer.evaluate_population(population, context)
        
        stats = self.optimizer._stats
        assert stats["total_evaluations"] == 4
        assert stats["successful_evaluations"] == 3
        assert stats["failed_evaluations"] == 1
    
    def test_parameter_space_edge_cases(self):
        """测试参数空间边界情况"""
        # 空参数空�?        empty_space = {}
        population = self.optimizer.initialize_population(empty_space, 3)
        assert len(population) == 3
        for individual in population:
            assert "id" in individual
            assert len(individual) == 1  # 只有ID
        
        # 单点参数空间
        single_point_space = {"param1": 5}
        population = self.optimizer.initialize_population(single_point_space, 3)
        for individual in population:
            assert individual["param1"] == 5
        
        # 无效范围
        invalid_range_space = {"param1": (10, 1)}  # max < min
        population = self.optimizer.initialize_population(invalid_range_space, 2)
        # 应该能处理无效范围而不崩溃，但个体可能缺少某些参数
        assert len(population) == 2
        # 检查个体是否有ID（基本结构完整）
        for individual in population:
            assert "id" in individual


class TestIntegrationScenarios:
    """集成场景测试"""
    
    def test_complete_optimization_workflow(self):
        """测试完整的优化工作流"""
        # 创建真实的配�?        config = OptimizationConfig(
            population_size=6,
            generations=3,
            early_stopping_patience=5
        )
        
        # 不使用AI框架，使用模拟评�?        optimizer = ParameterOptimizer(config=config)
        
        # 定义参数空间
        param_space = {
            "learning_rate": (0.001, 0.1),
            "batch_size": [16, 32, 64],
            "optimizer_type": ["adam", "sgd"],
            "model_config": {
                "layers": (2, 4),
                "units": (32, 128)
            }
        }
        
        context = {"environment": "test"}
        
        # 运行优化
        result = optimizer.run_optimization(param_space, context)
        
        # 验证结果
        assert result["best_individual"] is not None
        assert result["best_fitness"] >= 0.0
        assert result["generations_completed"] <= config.generations
        assert len(result["fitness_history"]) == result["generations_completed"]
        
        # 验证最佳个体的参数在有效范围内
        best_individual = result["best_individual"]
        assert 0.001 <= best_individual["learning_rate"] <= 0.1
        assert best_individual["batch_size"] in [16, 32, 64]
        assert best_individual["optimizer_type"] in ["adam", "sgd"]
        assert 2 <= best_individual["model_config"]["layers"] <= 4
        assert 32 <= best_individual["model_config"]["units"] <= 128
    
    def test_reward_mechanism_integration(self):
        """测试奖励机制集成"""
        optimizer = ParameterOptimizer()
        
        # 注册自定义奖励函�?        def parameter_penalty(individual, context):
            # 对参数数量进行惩�?            return max(0.0, 1.0 - len(individual) * 0.1)
        
        optimizer.reward_mechanism.register_reward_function(
            "param_penalty", parameter_penalty, 0.2
        )
        
        # 测试不同复杂度的个体
        simple_individual = {"param1": 1.0}
        complex_individual = {"param1": 1.0, "param2": 2.0, "param3": 3.0, "param4": 4.0}
        
        context = {"fitness_score": 0.8, "population": [simple_individual, complex_individual]}
        
        simple_reward = optimizer.reward_mechanism.calculate_composite_reward(
            simple_individual, context
        )
        complex_reward = optimizer.reward_mechanism.calculate_composite_reward(
            complex_individual, context
        )
        
        # 简单个体应该获得更高的奖励（由于参数惩罚）
        assert simple_reward >= complex_reward
    
    def test_dynamic_market_adaptation(self):
        """测试动态市场适应"""
        optimizer = ParameterOptimizer()
        
        # 测试不同市场条件下的权重调整
        original_weights = copy.deepcopy(optimizer.reward_mechanism.weights)
        
        # 高波动市�?        optimizer.reward_mechanism.adjust_weights_dynamically("high_vol")
        high_vol_weights = copy.deepcopy(optimizer.reward_mechanism.weights)
        
        # 低波动市�?        optimizer.reward_mechanism.adjust_weights_dynamically("low_vol")
        low_vol_weights = copy.deepcopy(optimizer.reward_mechanism.weights)
        
        # 验证权重确实发生了变�?        assert high_vol_weights != original_weights
        assert low_vol_weights != original_weights
        assert high_vol_weights != low_vol_weights
        
        # 验证高波动市场更重视稳定�?        assert high_vol_weights["stability_reward"] > low_vol_weights["stability_reward"]
        
        # 验证低波动市场更重视多样�?        assert low_vol_weights["diversity_reward"] > high_vol_weights["diversity_reward"]


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
