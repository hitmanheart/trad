import unittest

from unittest.mock import MagicMock

import pandas as pd

from core.position_sizing.position_sizer import PositionSizer


class TestPositionSizer(unittest.TestCase):
    def setUp(self):
        # Mock RiskManager
        self.risk_manager = MagicMock()
        self.risk_manager.size_positions.return_value = pd.DataFrame(
            {
                "symbol": ["AAPL"],
                "target_position": [100],
                "some_other_col": [0],  # To test that only required columns are returned
            }
        )

        # Mock EnvironmentPolicy
        self.env_policy = MagicMock()
        self.env_policy.get_adjustment_factor.return_value = 1.0

    def test_initialization(self):
        """Test the PositionSizer initializes correctly."""
        position_sizer = PositionSizer(self.risk_manager, self.env_policy)
        self.assertIsNotNone(position_sizer)
        self.assertEqual(position_sizer.risk_manager, self.risk_manager)
        self.assertEqual(position_sizer.env_policy, self.env_policy)

    def test_determine_target_positions(self):
        """Test determining target positions."""
        position_sizer = PositionSizer(self.risk_manager, self.env_policy)

        raw_signals = pd.DataFrame({"symbol": ["AAPL"], "signal_strength": [1.0]})

        final_positions = position_sizer.determine_target_positions(raw_signals)

        # Check that the adjustment factor was retrieved
        self.env_policy.get_adjustment_factor.assert_called_once()

        # Check that the risk manager was called with adjusted signals
        self.risk_manager.size_positions.assert_called_once()
        call_args = self.risk_manager.size_positions.call_args[0][0]
        self.assertTrue("adjusted_signal" in call_args.columns)
        self.assertEqual(call_args["adjusted_signal"].iloc[0], 1.0)

        # Check the returned DataFrame
        self.assertIsInstance(final_positions, pd.DataFrame)
        self.assertListEqual(list(final_positions.columns), ["symbol", "target_position"])
        self.assertEqual(final_positions.shape[0], 1)
        self.assertEqual(final_positions["symbol"].iloc[0], "AAPL")
        self.assertEqual(final_positions["target_position"].iloc[0], 100)

    def test_environmental_adjustment(self):
        """Test that the environmental adjustment factor is applied correctly."""
        # Set a different adjustment factor
        self.env_policy.get_adjustment_factor.return_value = 0.5

        position_sizer = PositionSizer(self.risk_manager, self.env_policy)

        raw_signals = pd.DataFrame({"symbol": ["AAPL"], "signal_strength": [1.0]})

        position_sizer.determine_target_positions(raw_signals)

        # Check that the risk manager was called with the correct adjusted signal
        self.risk_manager.size_positions.assert_called_once()
        call_args = self.risk_manager.size_positions.call_args[0][0]
        self.assertEqual(call_args["adjusted_signal"].iloc[0], 0.5)


if __name__ == "__main__":
    unittest.main()
