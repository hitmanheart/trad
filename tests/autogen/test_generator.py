import unittest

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
            entry_signals=entry_signals, exit_signals=exit_signals, stop_loss_rules=[], take_profit_rules=[]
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

        search_space_indicators = {indicator.name: indicator for indicator in entry_signals + exit_signals}

        generated_indicators = config.parameters["indicators"]
        for indicator_config in generated_indicators:
            name = indicator_config["name"]
            self.assertIn(name, search_space_indicators)

            indicator_space = search_space_indicators[name]
            for param_name, param_value in indicator_config.items():
                if param_name in ["name", "id", "indicator_class"]:
                    continue

                param_space = next((p for p in indicator_space.parameters if p.name == param_name), None)
                self.assertIsNotNone(param_space)
                self.assertIn(param_value, param_space.range)

    def test_generate_conditions_within_search_space(self):
        """Test if the buy and sell conditions are valid and from the search space."""
        config = self.generator.generate("test_strategy_003")
        params = config.parameters

        buy_conditions = params["buy_logic"].get("conditions", [])
        self.assertGreater(len(buy_conditions), 0)

        sell_conditions = params["sell_logic"].get("conditions", [])
        self.assertGreater(len(sell_conditions), 0)

        indicator_instance_ids = {ind["id"] for ind in params["indicators"]}

        # Check that the generated conditions use valid indicator instances
        for cond in buy_conditions + sell_conditions:
            instance_id, _, _ = cond
            self.assertIn(instance_id, indicator_instance_ids)


if __name__ == "__main__":
    unittest.main()
