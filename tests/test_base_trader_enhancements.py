import unittest
from unittest.mock import Mock, patch
import pandas as pd

from strategies.base_trader import BaseTrader, TraderStatus
from core.exceptions import DataValidationError

class TestBaseTraderEnhancements(unittest.TestCase):

    def setUp(self):
        """Set up a basic BaseTrader instance for testing."""
        self.config = {"name": "TestTrader"}
        self.trader = BaseTrader(config=self.config)
        self.trader.initialize()

    def test_pre_decision_hook_is_called(self):
        """Verify that the _pre_decision_hooks method is called in the decision process."""
        with patch.object(self.trader, '_pre_decision_hooks') as mock_pre_hooks, \
             patch.object(self.trader, '_core_decision_logic', return_value={'action': 'hold'}) as mock_core_logic:
            
            test_data = pd.DataFrame({'price': [100]})
            self.trader.make_decision(test_data)
            
            mock_pre_hooks.assert_called_once_with(test_data)

    def test_post_decision_hook_is_called(self):
        """Verify that the _post_decision_hooks method is called after the core logic."""
        with patch.object(self.trader, '_post_decision_hooks') as mock_post_hooks, \
             patch.object(self.trader, '_core_decision_logic', return_value={'action': 'buy'}) as mock_core_logic:
            
            test_data = pd.DataFrame({'price': [100]})
            decision = {'action': 'buy'}
            self.trader.make_decision(test_data)
            
            mock_post_hooks.assert_called_once_with(test_data, decision)

    def test_hooks_are_not_called_if_validation_fails(self):
        """Ensure hooks are not called if data validation fails."""
        with patch.object(self.trader, '_validate_data', side_effect=DataValidationError("Invalid data")) as mock_validate, \
             patch.object(self.trader, '_pre_decision_hooks') as mock_pre_hooks, \
             patch.object(self.trader, '_post_decision_hooks') as mock_post_hooks, \
             patch.object(self.trader, '_handle_error') as mock_handle_error:

            test_data = pd.DataFrame({'price': [-10]}) # Invalid data
            self.trader.make_decision(test_data)

            mock_validate.assert_called_once_with(test_data)
            mock_pre_hooks.assert_not_called()
            mock_post_hooks.assert_not_called()
            mock_handle_error.assert_called_once()
            self.assertEqual(self.trader.get_status(), TraderStatus.ERROR)

    def test_transition_to_updates_status_and_logs(self):
        """Verify the _transition_to method updates status and logs the change."""
        with patch.object(self.trader.logger, 'info') as mock_log_info:
            self.trader._transition_to(TraderStatus.RUNNING)
            self.assertEqual(self.trader.get_status(), TraderStatus.RUNNING)
            mock_log_info.assert_called_with("Trader 'TestTrader' status changed from INITIALIZED to RUNNING")

    def test_transition_to_invalid_state(self):
        """Verify that transitioning to an invalid state raises an error."""
        with self.assertRaises(ValueError):
            self.trader._transition_to("INVALID_STATUS")

    @patch('strategies.base_trader.BaseTrader._transition_to')
    def test_initialize_calls_transition_to(self, mock_transition_to):
        """Verify that initialize calls _transition_to."""
        trader = BaseTrader(config=self.config)
        trader.initialize()
        mock_transition_to.assert_called_with(TraderStatus.INITIALIZED)
        
if __name__ == '__main__':
    unittest.main()