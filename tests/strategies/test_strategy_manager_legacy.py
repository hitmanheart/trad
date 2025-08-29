import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '../../')))

import json
import unittest

from unittest.mock import mock_open, patch

from strategies.strategy_manager import StrategyManager


class TestStrategyManager(unittest.TestCase):

    def setUp(self):
        """Set up a mock environment for each test."""
        self.config = {
            'environment': 'test_env',
            'strategy_registry_path': 'config/test_registry.json',
            'strategies': [
                {'name': 'ChampionStrategy', 'enabled': True, 'type': 'standard'},
                {'name': 'ChallengerStrategy1', 'enabled': True, 'type': 'standard'},
                {'name': 'ChallengerStrategy2', 'enabled': True, 'type': 'standard'},
            ]
        }
        self.mock_registry_data = {
            "environments": {
                "test_env": {
                    "champion_strategy_id": "ChampionStrategy",
                    "challenger_strategies": [
                        {"id": "ChallengerStrategy1", "status": "active"},
                        {"id": "ChallengerStrategy2", "status": "active"}
                    ]
                }
            }
        }

    @patch('builtins.open', new_callable=mock_open)
    def test_promote_challenger_to_champion_success(self, mock_file):
        """Test successfully promoting a challenger to a champion."""
        # Arrange
        mock_file.return_value.read.return_value = json.dumps(self.mock_registry_data)
        manager = StrategyManager(strategy_dir="", config=self.config, data_cache=None, load_strategies=False)

        # Act
        success = manager.promote_challenger_to_champion('ChallengerStrategy1', 'test_env')

        # Assert
        self.assertTrue(success)

        # Verify the file was written to
        mock_file.assert_called_with('config/test_registry.json', 'w', encoding='utf-8')

        # Verify the content written
        written_content = "".join(call.args[0] for call in mock_file().write.call_args_list)
        updated_registry = json.loads(written_content)

        env_config = updated_registry['environments']['test_env']
        self.assertEqual(env_config['champion_strategy_id'], 'ChallengerStrategy1')
        self.assertEqual(env_config['previous_champion_id'], 'ChampionStrategy')
        self.assertIn('last_promotion_date', env_config)

        promoted_challenger = next(c for c in env_config['challenger_strategies'] if c['id'] == 'ChallengerStrategy1')
        self.assertEqual(promoted_challenger['status'], 'promoted')
        self.assertIn('end_date', promoted_challenger)

    @patch('builtins.open', new_callable=mock_open)
    def test_demote_champion_to_disabled_success(self, mock_file):
        """Test successfully demoting a champion and promoting a challenger."""
        # Arrange
        mock_file.return_value.read.return_value = json.dumps(self.mock_registry_data)
        manager = StrategyManager(strategy_dir="", config=self.config, data_cache=None, load_strategies=False)

        # Act
        with patch.object(manager, '_write_registry', return_value=True) as mock_write:
            success = manager.demote_champion_to_disabled('ChampionStrategy', 'performance_degradation', 'test_env')

        # Assert
        self.assertTrue(success)
        mock_write.assert_called_once()

if __name__ == '__main__':
    unittest.main()
