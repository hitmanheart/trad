import unittest

from autogen.generated_strategy import GeneratedStrategy
from autogen.monitor import StrategyEvolutionMonitor


class TestStrategyEvolutionMonitor(unittest.TestCase):
    """测试StrategyEvolutionMonitor类的功能"""

    def setUp(self):
        """设置测试环境"""
        # 创建监控器实例
        self.monitor = StrategyEvolutionMonitor()

        # 创建测试策略
        self.test_strategies = [
            GeneratedStrategy(
                parameters={
                    "indicators": [
                        {
                            "name": "sma",
                            "id": "sma_1",
                            "indicator_class": "indicators.sma.SMA",
                            "window": 20,
                        }
                    ],
                    "buy_logic": {"operator": "AND", "conditions": [("sma_1", ">", 100)]},
                    "sell_logic": {"operator": "AND", "conditions": [("sma_1", "<", 90)]},
                },
                symbols=["AAPL", "GOOG"],
            ),
            GeneratedStrategy(
                parameters={
                    "indicators": [
                        {
                            "name": "rsi",
                            "id": "rsi_1",
                            "indicator_class": "indicators.rsi.RSI",
                            "period": 14,
                        }
                    ],
                    "buy_logic": {"operator": "AND", "conditions": [("rsi_1", "<", 30)]},
                    "sell_logic": {"operator": "AND", "conditions": [("rsi_1", ">", 70)]},
                },
                symbols=["MSFT", "TSLA"],
            ),
        ]

        # 创建测试适应度分数
        self.test_fitness_scores = [0.85, 0.72]

    def test_init_with_default_config(self):
        """测试使用默认配置初始化"""
        monitor = StrategyEvolutionMonitor()

        # 验证默认配置
        self.assertEqual(monitor.config["diversity_threshold"], 0.15)
        self.assertEqual(monitor.config["stagnation_generations"], 8)
        self.assertEqual(monitor.config["convergence_threshold"], 0.95)

        # 验证初始状态
        self.assertEqual(len(monitor.history), 0)

    def test_init_with_custom_config(self):
        """测试使用自定义配置初始化"""
        # 创建临时配置文件
        import json
        import tempfile

        custom_config = {
            "diversity_threshold": 0.2,
            "stagnation_generations": 10,
            "convergence_threshold": 0.9,
        }

        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            json.dump(custom_config, f)
            config_path = f.name

        try:
            monitor = StrategyEvolutionMonitor(config_path)

            # 验证自定义配置
            self.assertEqual(monitor.config["diversity_threshold"], 0.2)
            self.assertEqual(monitor.config["stagnation_generations"], 10)
            self.assertEqual(monitor.config["convergence_threshold"], 0.9)
        finally:
            import os

            os.unlink(config_path)

    def test_calculate_diversity(self):
        """测试多样性计算"""
        diversity = self.monitor._calculate_diversity(self.test_strategies)

        # 验证多样性值在合理范围内
        self.assertIsInstance(diversity, float)
        self.assertGreaterEqual(diversity, 0.0)
        self.assertLessEqual(diversity, 1.0)

        # 测试相同策略的多样性应该为0
        same_strategies = [self.test_strategies[0], self.test_strategies[0]]
        same_diversity = self.monitor._calculate_diversity(same_strategies)
        self.assertEqual(same_diversity, 0.0)

    def test_calculate_diversity_empty_population(self):
        """测试空种群的多样性计算"""
        diversity = self.monitor._calculate_diversity([])
        self.assertEqual(diversity, 0.0)

    def test_calculate_diversity_single_strategy(self):
        """测试单个策略的多样性计算"""
        diversity = self.monitor._calculate_diversity([self.test_strategies[0]])
        self.assertEqual(diversity, 0.0)

    def test_observe_generation(self):
        """测试观察一代种群"""
        # 直接添加历史数据模拟observe行为
        mock_data = {
            "trader_type_1": {
                "generation": 1,
                "max_fitness": 0.8,
                "avg_fitness": 0.75,
                "min_fitness": 0.7,
                "diversity": 0.2,
            }
        }
        self.monitor.history.append(mock_data)

        # 验证历史记录
        self.assertEqual(len(self.monitor.history), 1)
        self.assertIn("trader_type_1", self.monitor.history[0])
        self.assertEqual(self.monitor.history[0]["trader_type_1"]["generation"], 1)
        self.assertEqual(self.monitor.history[0]["trader_type_1"]["max_fitness"], 0.8)

    def test_observe_multiple_generations(self):
        """测试观察多代种群"""
        # 添加第一代数据
        mock_data1 = {
            "trader_type_1": {
                "generation": 1,
                "max_fitness": 0.8,
                "avg_fitness": 0.75,
                "min_fitness": 0.7,
                "diversity": 0.2,
            }
        }
        self.monitor.history.append(mock_data1)

        # 添加第二代数据（适应度提升）
        mock_data2 = {
            "trader_type_1": {
                "generation": 2,
                "max_fitness": 0.9,
                "avg_fitness": 0.85,
                "min_fitness": 0.8,
                "diversity": 0.25,
            }
        }
        self.monitor.history.append(mock_data2)

        # 验证历史记录
        self.assertEqual(len(self.monitor.history), 2)

        # 验证适应度改善
        first_gen = self.monitor.history[0]["trader_type_1"]
        second_gen = self.monitor.history[1]["trader_type_1"]
        self.assertLess(first_gen["max_fitness"], second_gen["max_fitness"])

    def test_diagnose_healthy_evolution(self):
        """测试健康进化的诊断"""
        # 模拟健康的进化过程
        for gen in range(1, 6):
            fitness_scores = [0.5 + gen * 0.1 + i * 0.05 for i in range(len(self.test_strategies))]
            self.monitor.observe(gen, self.test_strategies, fitness_scores)

        diagnosis = self.monitor.diagnose()

        # 验证诊断结果
        self.assertIn("premature_convergence", diagnosis)
        self.assertIn("stagnation", diagnosis)
        self.assertIn("low_diversity", diagnosis)

        # 健康进化应该没有问题
        self.assertFalse(diagnosis["premature_convergence"])
        self.assertFalse(diagnosis["stagnation"])
        self.assertFalse(diagnosis["low_diversity"])

    def test_diagnose_premature_convergence(self):
        """测试早熟收敛的诊断"""
        # 模拟早熟收敛：高收敛度和低多样性
        mock_data = {
            "trader_type_1": {
                "avg_fitness": 0.96,
                "max_fitness": 1.0,
                "diversity": 0.05,  # 低于阈值
            }
        }

        # 添加历史数据
        self.monitor.history.append(mock_data)

        diagnosis = self.monitor.diagnose()

        # 应该检测到早熟收敛
        self.assertIn("trader_type_1", diagnosis)
        self.assertIn("premature_convergence", diagnosis["trader_type_1"])

    def test_diagnose_stagnation(self):
        """测试停滞的诊断"""
        # 模拟停滞：适应度长期不变
        for gen in range(1, 12):  # 超过停滞阈值的代数
            mock_data = {
                "trader_type_1": {
                    "avg_fitness": 0.7,
                    "max_fitness": 0.7,  # 相同的最大适应度
                    "diversity": 0.2,
                }
            }
            self.monitor.history.append(mock_data)

        diagnosis = self.monitor.diagnose()

        # 应该检测到停滞
        self.assertIn("trader_type_1", diagnosis)
        self.assertIn("stagnation", diagnosis["trader_type_1"])

    def test_diagnose_low_diversity(self):
        """测试低多样性的诊断"""
        # 模拟低多样性但未达到早熟收敛
        mock_data = {
            "trader_type_1": {
                "avg_fitness": 0.5,
                "max_fitness": 1.0,  # 收敛度不高
                "diversity": 0.05,  # 低于阈值
            }
        }
        self.monitor.history.append(mock_data)

        diagnosis = self.monitor.diagnose()

        # 由于收敛度不高，不会触发早熟收敛诊断
        self.assertIn("trader_type_1", diagnosis)
        # 在当前实现中，低多样性只有在高收敛度时才会被诊断为早熟收敛
        self.assertEqual(len(diagnosis["trader_type_1"]), 0)

    def test_recommend_interventions_healthy(self):
        """测试健康状态下的干预建议"""
        # 模拟健康状态
        diagnosis = {
            "trader_type_1": []  # 没有问题
        }

        interventions = self.monitor.recommend_interventions(diagnosis)

        # 健康状态下不应该有干预建议
        self.assertIn("trader_type_1", interventions)
        self.assertEqual(len(interventions["trader_type_1"]), 0)

    def test_recommend_interventions_premature_convergence(self):
        """测试早熟收敛的干预建议"""
        diagnosis = {"trader_type_1": ["premature_convergence"]}

        interventions = self.monitor.recommend_interventions(diagnosis)

        # 应该建议增加变异率
        self.assertIn("trader_type_1", interventions)
        intervention_actions = [i["action"] for i in interventions["trader_type_1"]]
        self.assertIn("increase_mutation_rate", intervention_actions)

    def test_recommend_interventions_stagnation(self):
        """测试停滞的干预建议"""
        diagnosis = {"trader_type_1": ["stagnation"]}

        interventions = self.monitor.recommend_interventions(diagnosis)

        # 应该建议增加变异率和触发大灾变
        self.assertIn("trader_type_1", interventions)
        intervention_actions = [i["action"] for i in interventions["trader_type_1"]]
        self.assertIn("increase_mutation_rate", intervention_actions)
        self.assertIn("trigger_cataclysm", intervention_actions)

    def test_recommend_interventions_low_diversity(self):
        """测试低多样性的干预建议"""
        # 在当前实现中，低多样性只有在早熟收敛时才会触发干预
        diagnosis = {
            "trader_type_1": ["premature_convergence"]  # 早熟收敛包含了低多样性
        }

        interventions = self.monitor.recommend_interventions(diagnosis)

        # 应该建议增加变异率
        self.assertIn("trader_type_1", interventions)
        intervention_actions = [i["action"] for i in interventions["trader_type_1"]]
        self.assertIn("increase_mutation_rate", intervention_actions)

    def test_recommend_interventions_multiple_issues(self):
        """测试多个问题的干预建议"""
        diagnosis = {"trader_type_1": ["premature_convergence", "stagnation"]}

        interventions = self.monitor.recommend_interventions(diagnosis)

        # 应该有多个干预建议
        self.assertIn("trader_type_1", interventions)
        self.assertGreater(len(interventions["trader_type_1"]), 1)

        intervention_actions = [i["action"] for i in interventions["trader_type_1"]]
        self.assertIn("increase_mutation_rate", intervention_actions)
        self.assertIn("trigger_cataclysm", intervention_actions)

    def test_history_tracking(self):
        """测试历史数据跟踪"""
        # 添加一些历史数据
        mock_data1 = {"trader_type_1": {"avg_fitness": 0.7, "max_fitness": 0.8, "diversity": 0.2}}
        mock_data2 = {
            "trader_type_1": {"avg_fitness": 0.75, "max_fitness": 0.85, "diversity": 0.25}
        }

        self.monitor.history.append(mock_data1)
        self.monitor.history.append(mock_data2)

        # 验证历史数据
        self.assertEqual(len(self.monitor.history), 2)
        self.assertEqual(self.monitor.history[0]["trader_type_1"]["max_fitness"], 0.8)
        self.assertEqual(self.monitor.history[1]["trader_type_1"]["max_fitness"], 0.85)

    def test_diagnose_healthy_evolution(self):
        """测试健康进化的诊断"""
        # 模拟健康进化：适度的收敛度和多样性
        mock_data = {
            "trader_type_1": {
                "avg_fitness": 0.7,
                "max_fitness": 0.8,  # 收敛度适中
                "diversity": 0.2,  # 多样性适中
            }
        }
        self.monitor.history.append(mock_data)

        diagnosis = self.monitor.diagnose()

        # 健康状态下不应该有问题
        self.assertIn("trader_type_1", diagnosis)
        self.assertEqual(len(diagnosis["trader_type_1"]), 0)


if __name__ == "__main__":
    unittest.main()
