import unittest

from unittest.mock import MagicMock, patch

from autogen.persistence.result_persistence import ResultPersistence


class StrategyWithDict:
    def to_dict(self):
        return {}


class TestResultPersistence(unittest.TestCase):
    @patch("autogen.persistence.result_persistence.MongoPersistenceAdapter")
    def setUp(self, mock_mongo_adapter):
        """Set up the test with a mocked adapter."""
        self.mock_adapter_instance = mock_mongo_adapter.return_value
        self.persistence = ResultPersistence()
        # Replace the automatically created adapter with our mock instance
        self.persistence.adapter = self.mock_adapter_instance

    def _create_mock_strategy(self, name):
        """Creates a mock strategy object with a to_dict method."""
        strategy = MagicMock(spec=StrategyWithDict)
        strategy.to_dict.return_value = {"name": name, "params": {"p1": 1}}
        # Prevent it from being treated as a DEAP individual by removing the 'fitness' attribute
        del strategy.fitness
        return strategy

    def test_save_generation_results_calls_adapter(self):
        """Test that save_generation_results calls the adapter's method."""
        generation = 1
        # Mocking TraderType enum
        trader_type = MagicMock()
        trader_type.CONSERVATIVE.name = "CONSERVATIVE"

        best_strategies = {
            trader_type.CONSERVATIVE: [(self._create_mock_strategy("best_strat_1"), {"sharpe_ratio": 1.5})]
        }
        population = {
            trader_type.CONSERVATIVE: [
                self._create_mock_strategy("pop_strat_1"),
                self._create_mock_strategy("pop_strat_2"),
            ]
        }

        # The method in AutogenService now passes population_by_trader
        self.persistence.save_generation_results(generation, best_strategies, population)

        # Verify that the adapter's save method was called once
        self.mock_adapter_instance.save_generation_results.assert_called_once()

        # Verify the structure of the data passed to the adapter
        call_args, _ = self.mock_adapter_instance.save_generation_results.call_args
        saved_data = call_args[0]

        self.assertIn("generation", saved_data)
        self.assertEqual(saved_data["generation"], generation)

        self.assertIn("best_strategies_by_trader", saved_data)
        self.assertIn("CONSERVATIVE", saved_data["best_strategies_by_trader"])
        self.assertEqual(len(saved_data["best_strategies_by_trader"]["CONSERVATIVE"]), 1)
        # The data is prepared, so we check the dict representation
        self.assertEqual(saved_data["best_strategies_by_trader"]["CONSERVATIVE"][0][0]["name"], "best_strat_1")
        self.assertEqual(saved_data["best_strategies_by_trader"]["CONSERVATIVE"][0][1]["sharpe_ratio"], 1.5)

        self.assertIn("population_by_trader", saved_data)
        self.assertIn("CONSERVATIVE", saved_data["population_by_trader"])
        self.assertEqual(len(saved_data["population_by_trader"]["CONSERVATIVE"]), 2)
        self.assertEqual(saved_data["population_by_trader"]["CONSERVATIVE"][0]["name"], "pop_strat_1")


if __name__ == "__main__":
    unittest.main()
