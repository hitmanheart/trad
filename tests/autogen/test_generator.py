import unittest
import random
from unittest.mock import patch

from autogen.generator import StrategyGenerator

class TestStrategyGenerator(unittest.TestCase):

    def setUp(self):
        """Set up a mock search space for the generator."""
        self.search_space = {
            'symbols': ['AAPL', 'GOOG', 'MSFT'],
            'indicators': {
                'SMA': {'window': [10, 20, 50]},
                'RSI': {'period': [14, 21]},
                'MACD': {'fast': [12], 'slow': [26], 'signal': [9]}
            },
            'buy_conditions': [
                ('SMA', 'cross_above', 'close'),
                ('RSI', 'less_than', 30)
            ],
            'sell_conditions': [
                ('SMA', 'cross_below', 'close'),
                ('RSI', 'greater_than', 70)
            ]
        }
        self.generator = StrategyGenerator(self.search_space)

    def test_generate_strategy_structure(self):
        """Test if the generated strategy has the correct structure."""
        strategy_id = "test_strategy_001"
        config = self.generator.generate(strategy_id)

        self.assertEqual(config['id'], strategy_id)
        self.assertEqual(config['class'], 'autogen.generated_strategy.GeneratedStrategy')
        self.assertIn('symbols', config)
        self.assertIn('params', config)

        params = config['params']
        self.assertIn('indicators', params)
        self.assertIn('buy_logic', params)
        self.assertIn('sell_logic', params)

        self.assertIsInstance(params['indicators'], list)
        self.assertIsInstance(params['buy_logic'], dict)
        self.assertIsInstance(params['sell_logic'], dict)

    def test_generate_indicators_within_search_space(self):
        """Test if the generated indicators and their parameters are within the search space."""
        config = self.generator.generate("test_strategy_002")
        
        generated_indicators = config['params']['indicators']
        search_space_indicators = self.search_space['indicators']

        # Check if all defined indicators in search space are generated
        self.assertEqual(len(generated_indicators), len(search_space_indicators))

        for indicator_config in generated_indicators:
            name = indicator_config['name']
            self.assertIn(name, search_space_indicators)
            
            for param_name, param_value in indicator_config.items():
                if param_name in ['name', 'id']: continue
                
                # Check if the parameter value is one of the allowed values
                self.assertIn(param_value, search_space_indicators[name][param_name])

    def test_generate_conditions_within_search_space(self):
        """Test if the buy and sell conditions are valid and from the search space."""
        config = self.generator.generate("test_strategy_003")
        params = config['params']

        buy_conditions = params['buy_logic']['conditions']
        sell_conditions = params['sell_logic']['conditions']

        self.assertGreater(len(buy_conditions), 0)
        self.assertGreater(len(sell_conditions), 0)

        indicator_instance_ids = {ind['id'] for ind in params['indicators']}

        for cond in buy_conditions + sell_conditions:
            instance_id, operator, value = cond
            self.assertIn(instance_id, indicator_instance_ids)
            
            # Find original indicator name from instance_id (e.g., 'sma_0' -> 'SMA')
            original_name = instance_id.split('_')[0].upper()
            
            # Reconstruct the template to check its existence in the search space
            condition_template = (original_name, operator, value)
            self.assertIn(condition_template, self.search_space['buy_conditions'] + self.search_space['sell_conditions'])

if __name__ == '__main__':
    unittest.main()