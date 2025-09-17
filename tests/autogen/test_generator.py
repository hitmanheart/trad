import unittest
from unittest.mock import patch

from autogen.generated_strategy import GeneratedStrategy
from autogen.generator import StrategyGenerator
from autogen.search_space import IndicatorSpace, ParameterSpace, StrategySearchSpace


class TestStrategyGenerator(unittest.TestCase):
    def setUp(self):
        """Set up a mock search space for the generator."""
        # Create a complete search space with buy/sell conditions
        entry_signals = [
            IndicatorSpace(
                name="sma",
                indicator_class="indicators.sma.SMA",
                parameters=[
                    ParameterSpace(name="window", param_type="int", range=[10, 20, 50]),
                ],
            ),
            IndicatorSpace(
                name="rsi",
                indicator_class="indicators.rsi.RSI",
                parameters=[
                    ParameterSpace(name="period", param_type="int", range=[14, 21]),
                ],
            ),
            IndicatorSpace(
                name="macd",
                indicator_class="indicators.macd.MACD",
                parameters=[
                    ParameterSpace(name="fast", param_type="int", range=[12]),
                    ParameterSpace(name="slow", param_type="int", range=[26]),
                    ParameterSpace(name="signal", param_type="int", range=[9]),
                ],
            ),
        ]

        exit_signals = [
            IndicatorSpace(
                name="sma",
                indicator_class="indicators.sma.SMA",
                parameters=[
                    ParameterSpace(name="window", param_type="int", range=[10, 20, 50]),
                ],
            ),
            IndicatorSpace(
                name="rsi",
                indicator_class="indicators.rsi.RSI",
                parameters=[
                    ParameterSpace(name="period", param_type="int", range=[14, 21]),
                ],
            ),
        ]

        # Create search space with all required components
        self.search_space = StrategySearchSpace(
            entry_signals=entry_signals,
            exit_signals=exit_signals,
            stop_loss_rules=[],
            take_profit_rules=[],
        )
        self.generator = StrategyGenerator(self.search_space)

    def test_generate_strategy_structure(self):
        """Test if the generated strategy has the correct structure."""
        strategy_id = "test_strategy_001"
        config = self.generator.generate(strategy_id)

        # GeneratedStrategy doesn't have strategy_id attribute, check parameters instead
        self.assertIsNotNone(config.parameters)

        params = config.parameters
        self.assertIn("indicators", params)
        self.assertIn("buy_logic", params)
        self.assertIn("sell_logic", params)
        self.assertIsInstance(params["indicators"], list)
        self.assertIsInstance(params["buy_logic"], dict)
        self.assertIsInstance(params["sell_logic"], dict)

    def test_generate_indicators_within_search_space(self):
        """Test if the generated indicators and their parameters are within the search space."""
        config = self.generator.generate("test_strategy_002")
        entry_signals = self.search_space.entry_signals
        exit_signals = self.search_space.exit_signals

        search_space_indicators = {
            indicator.name: indicator for indicator in entry_signals + exit_signals
        }

        generated_indicators = config.parameters["indicators"]
        for indicator_config in generated_indicators:
            name = indicator_config["name"]
            self.assertIn(name, search_space_indicators)

            indicator_space = search_space_indicators[name]
            for param_name, param_value in indicator_config.items():
                if param_name in ["name", "id", "indicator_class"]:
                    continue

                param_space = next(
                    (p for p in indicator_space.parameters if p.name == param_name), None
                )
                self.assertIsNotNone(param_space)
                self.assertIn(param_value, param_space.range)

    def test_generate_conditions_within_search_space(self):
        """Test if the buy and sell conditions are valid and from the search space."""
        config = self.generator.generate("test_strategy_003")
        params = config.parameters

        buy_conditions = params["buy_logic"].get("conditions", [])
        # 允许空条件列表
        self.assertIsInstance(buy_conditions, list)

        sell_conditions = params["sell_logic"].get("conditions", [])
        # 允许空条件列表
        self.assertIsInstance(sell_conditions, list)

        indicator_instance_ids = {ind["id"] for ind in params["indicators"]}

        # Check that the generated conditions use valid indicator instances
        for cond in buy_conditions + sell_conditions:
            if len(cond) >= 3:
                instance_id, _, _ = cond
                self.assertIn(instance_id, indicator_instance_ids)

    def test_convert_search_space(self):
        """测试搜索空间转换功能"""
        converted = self.generator._convert_search_space(self.search_space)

        # 验证转换后的结构
        self.assertIn("indicators", converted)
        self.assertIn("buy_conditions", converted)
        self.assertIn("sell_conditions", converted)
        self.assertIn("symbols", converted)

        # 验证指标转换
        indicators = converted["indicators"]
        self.assertIn("sma", indicators)
        self.assertIn("rsi", indicators)
        self.assertIn("macd", indicators)

        # 验证默认符号
        self.assertEqual(converted["symbols"], ["AAPL", "GOOG", "MSFT"])

    @patch("secrets.choice")
    def test_resolve_conditions(self, mock_choice):
        """测试条件解析功能"""
        conditions_sample = [("sma", ">", "rsi"), ("rsi", "<", 30)]

        indicator_map = {"sma": ["sma_1", "sma_2"], "rsi": ["rsi_1"]}

        # 模拟choice函数的返回值
        mock_choice.side_effect = ["sma_1", "rsi_1", "rsi_1"]

        result = self.generator._resolve_conditions(conditions_sample, indicator_map)

        # 验证解析结果
        self.assertEqual(len(result), 2)
        self.assertEqual(result[0], ("sma_1", ">", "rsi_1"))
        self.assertEqual(result[1], ("rsi_1", "<", 30))

    def test_mutate_strategy(self):
        """测试策略变异功能"""
        # 创建一个基础策略
        original_strategy = GeneratedStrategy(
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
        )

        # 测试变异
        with patch("random.choices") as mock_choices:
            with patch.object(
                self.generator, "_mutate_indicator_parameter", return_value=True
            ) as mock_mutate:
                mock_choices.return_value = [mock_mutate]

                mutated_strategy = self.generator.mutate(original_strategy)

                # 验证变异结果
                self.assertIsInstance(mutated_strategy, GeneratedStrategy)

                # 验证策略结构保持完整
                self.assertIn("indicators", mutated_strategy.parameters)
                self.assertIn("buy_logic", mutated_strategy.parameters)
                self.assertIn("sell_logic", mutated_strategy.parameters)

    def test_mutate_indicator_parameter(self):
        """测试指标参数变异"""
        strategy = GeneratedStrategy(
            parameters={
                "indicators": [
                    {
                        "name": "sma",
                        "id": "sma_1",
                        "indicator_class": "indicators.sma.SMA",
                        "window": 20,
                    }
                ]
            },
            symbols=["AAPL"],
        )

        # 模拟参数变异
        with patch("secrets.choice", return_value=50):  # 新的window值
            result = self.generator._mutate_indicator_parameter(strategy)

            # 验证变异成功
            self.assertTrue(result)

            # 验证参数已更改
            indicator = strategy.parameters["indicators"][0]
            self.assertEqual(indicator["window"], 50)

    def test_mutate_with_max_retries(self):
        """测试变异达到最大重试次数的情况"""
        original_strategy = GeneratedStrategy(
            parameters={
                "indicators": [],
                "buy_logic": {"conditions": []},
                "sell_logic": {"conditions": []},
            },
            symbols=["AAPL"],
            strategy_id="test_strategy_id",
        )

        # 模拟所有变异操作都失败
        with patch("random.choices") as mock_choices:
            with patch.object(
                self.generator, "_mutate_indicator_parameter", return_value=False
            ) as mock_mutate:
                mock_choices.return_value = [mock_mutate]

                mutated_strategy = self.generator.mutate(original_strategy, max_retries=2)

                # 应该返回原策略的副本
                self.assertIsInstance(mutated_strategy, GeneratedStrategy)
                # 验证参数保持一致
                self.assertEqual(mutated_strategy.parameters, original_strategy.parameters)


if __name__ == "__main__":
    unittest.main()
