import unittest
from unittest.mock import Mock, patch
import pandas as pd

from strategies.base_trader import BaseTrader, TraderStatus
from strategies.simple_trader import SimpleTrader
from core.exceptions import DataValidationError, DecisionLogicError

class TestBaseTrader(unittest.TestCase):

    def setUp(self):
        self.config = {"name": "TestTrader"}
        self.trader = BaseTrader(config=self.config)

    def test_initialization(self):
        self.assertEqual(self.trader.name, 'TestTrader')
        self.assertIsInstance(self.trader.get_decision_stats(), dict)

    def test_make_decision_requires_subclass(self):
        with self.assertRaises(NotImplementedError):
            self.trader._core_decision_logic(None)

    @patch('strategies.base_trader.BaseTrader._validate_data')
    @patch('strategies.base_trader.BaseTrader._core_decision_logic')
    @patch('strategies.base_trader.BaseTrader._update_state')
    @patch('strategies.base_trader.BaseTrader._log_metrics')
    def test_template_method_flow(self, mock_log, mock_update, mock_decision, mock_validate):
        self.trader.initialize()
        mock_decision.return_value = {"action": "buy"}
        data = pd.DataFrame({'price': [10]})
        
        self.trader.make_decision(data)

        mock_validate.assert_called_once_with(data)
        mock_decision.assert_called_once_with(data)
        mock_update.assert_called_once_with({"action": "buy"})
        mock_log.assert_called_once_with({"action": "buy"})

    @patch('strategies.base_trader.BaseTrader._handle_error')
    def test_error_handling(self, mock_handle_error):
        self.trader.initialize()
        data = pd.DataFrame({'price': [10]})
        with patch.object(self.trader, '_validate_data', side_effect=Exception("Test Error")):
            self.trader.make_decision(data)
            mock_handle_error.assert_called_once()

class TestTraderStatus(unittest.TestCase):

    def setUp(self):
        self.trader = BaseTrader()

    def test_initial_status(self):
        self.assertEqual(self.trader.get_status(), TraderStatus.CREATED)

    def test_initialize_status(self):
        self.trader.initialize()
        self.assertEqual(self.trader.get_status(), TraderStatus.INITIALIZED)

    def test_running_status(self):
        self.trader.initialize()
        with patch.object(self.trader, '_core_decision_logic', return_value={}):
            self.trader.make_decision({})
        self.assertEqual(self.trader.get_status(), TraderStatus.RUNNING)

    def test_error_status(self):
        self.trader.initialize()
        with patch.object(self.trader, '_validate_data', side_effect=Exception("Test Error")):
            self.trader.make_decision({})
        self.assertEqual(self.trader.get_status(), TraderStatus.ERROR)

    def test_shutdown_status(self):
        self.trader.shutdown()
        self.assertEqual(self.trader.get_status(), TraderStatus.STOPPED)

    def test_recovery(self):
        self.trader.status = TraderStatus.ERROR
        self.assertTrue(self.trader.recover())
        self.assertEqual(self.trader.get_status(), TraderStatus.RUNNING)
        self.assertFalse(self.trader.recover()) # Should not recover if not in ERROR state

    def test_decision_in_wrong_state(self):
        self.trader.status = TraderStatus.STOPPED
        decision = self.trader.make_decision({})
        self.assertEqual(decision['action'], 'hold')

class TestSimpleTrader(unittest.TestCase):

    def setUp(self):
        self.trader = SimpleTrader()
        self.trader.initialize()

    def test_validate_data_success(self):
        data = {"price": 15}
        try:
            self.trader._validate_data(data)
        except DataValidationError:
            self.fail("DataValidationError raised unexpectedly")

    def test_validate_data_missing_price(self):
        with self.assertRaises(DataValidationError):
            self.trader._validate_data({"value": 10})

    def test_validate_data_invalid_price(self):
        with self.assertRaises(DataValidationError):
            self.trader._validate_data({"price": -5})

    def test_decision_logic_buy(self):
        data = {"price": 9}
        decision = self.trader._core_decision_logic(data)
        self.assertEqual(decision['action'], 'buy')

    def test_decision_logic_sell(self):
        data = {"price": 21}
        decision = self.trader._core_decision_logic(data)
        self.assertEqual(decision['action'], 'sell')

    def test_decision_logic_hold(self):
        data = {"price": 15}
        decision = self.trader._core_decision_logic(data)
        self.assertEqual(decision['action'], 'hold')

    def test_decision_logic_missing_data(self):
        with self.assertRaises(DecisionLogicError):
            self.trader._core_decision_logic({"value": 10})

if __name__ == '__main__':
    unittest.main()