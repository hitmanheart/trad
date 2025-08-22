import unittest
from unittest.mock import patch
import pandas as pd

from strategies.hook_trader import HookTrader
from core.exceptions import DecisionLogicError

class TestHookTrader(unittest.TestCase):

    def setUp(self):
        """Set up a HookTrader instance for testing."""
        self.trader = HookTrader(config={"name": "TestHookTrader"})
        self.trader.initialize()

    def test_initialization(self):
        """Test that the trader is initialized correctly."""
        self.assertEqual(self.trader.name, "TestHookTrader")
        self.assertFalse(self.trader.pre_hook_called)
        self.assertFalse(self.trader.post_hook_called)

    def test_decision_logic(self):
        """Test the core decision logic under various price conditions."""
        self.assertEqual(self.trader._core_decision_logic({"price": 200})['action'], "sell")
        self.assertEqual(self.trader._core_decision_logic({"price": 30})['action'], "buy")
        self.assertEqual(self.trader._core_decision_logic({"price": 100})['action'], "hold")

    def test_decision_logic_error(self):
        """Test that decision logic raises an error if price is missing."""
        with self.assertRaises(DecisionLogicError):
            self.trader._core_decision_logic({"data": "no price"})

    def test_hooks_are_called(self):
        """Verify that pre and post decision hooks are called during make_decision."""
        test_data = {"price": 120}
        self.trader.make_decision(test_data)
        self.assertTrue(self.trader.pre_hook_called)
        self.assertTrue(self.trader.post_hook_called)

    def test_validate_data_error(self):
        """Test that data validation raises an error for invalid data."""
        with self.assertRaises(ValueError):
            self.trader._validate_data({"wrong_key": 100})

if __name__ == '__main__':
    unittest.main()