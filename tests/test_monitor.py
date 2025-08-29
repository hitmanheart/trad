import json
import unittest

from unittest.mock import MagicMock, patch

from autogen.monitor import StrategyEvolutionMonitor


class TestStrategyEvolutionMonitor(unittest.TestCase):

    def setUp(self):
        """Set up a mock config and a monitor instance for tests."""
        self.config = {
            "convergence_threshold": 0.95,
            "stagnation_generations": 3,
            "diversity_threshold": 0.05,
            "interventions": {
                "increase_mutation_rate": {"factor": 1.5},
                "trigger_cataclysm": {"survival_rate": 0.2}
            }
        }
        # Mock the file loading
        with patch('builtins.open', unittest.mock.mock_open(read_data=json.dumps(self.config))):
            with patch('pathlib.Path.exists', return_value=True):
                self.monitor = StrategyEvolutionMonitor(config_path='fake/path/monitor_config.json')

    def _create_mock_strategy(self, name: str, params: dict) -> MagicMock:
        """Helper to create a mock GeneratedStrategy."""
        strategy = MagicMock()
        strategy.name = name
        strategy.get_params.return_value = params
        strategy.to_dict.return_value = {"name": name, "params": params}
        return strategy

    def test_observe_and_diagnose_stagnation(self):
        """Test that the monitor correctly diagnoses stagnation."""
        populations = {
            'trend': [self._create_mock_strategy('s1', {'p': 1}), self._create_mock_strategy('s2', {'p': 2})]
        }
        # Simulate 3 generations with no improvement in max_fitness
        fitnesses_gen1 = {'trend': [0.8, 0.5]}
        fitnesses_gen2 = {'trend': [0.8, 0.6]}
        fitnesses_gen3 = {'trend': [0.8, 0.7]}

        self.monitor.observe(generation=1, populations=populations, fitnesses=fitnesses_gen1)
        self.monitor.observe(generation=2, populations=populations, fitnesses=fitnesses_gen2)
        self.monitor.observe(generation=3, populations=populations, fitnesses=fitnesses_gen3)

        diagnoses = self.monitor.diagnose()
        self.assertIn('stagnation', diagnoses.get('trend', []))

    def test_diagnose_premature_convergence(self):
        """Test that the monitor correctly diagnoses premature convergence."""
        # Create a population with very low diversity
        populations = {
            'conservative': [
                self._create_mock_strategy('s1', {'p': 1, 'q': 1}),
                self._create_mock_strategy('s2', {'p': 1, 'q': 1}) # Identical to s1
            ]
        }
        # Simulate high fitness scores that are very close to each other
        fitnesses = {'conservative': [0.99, 0.98]}

        self.monitor.observe(generation=1, populations=populations, fitnesses=fitnesses)
        diagnoses = self.monitor.diagnose()

        self.assertIn('premature_convergence', diagnoses.get('conservative', []))

    def test_recommend_interventions_for_stagnation(self):
        """Test that the monitor recommends correct interventions for stagnation."""
        diagnoses = {'trend': ['stagnation']}
        recommendations = self.monitor.recommend_interventions(diagnoses)

        self.assertIn('trend', recommendations)
        actions = [rec['action'] for rec in recommendations['trend']]
        self.assertIn('increase_mutation_rate', actions)
        self.assertIn('trigger_cataclysm', actions)

    def test_recommend_interventions_for_convergence(self):
        """Test that the monitor recommends correct interventions for premature convergence."""
        diagnoses = {'conservative': ['premature_convergence']}
        recommendations = self.monitor.recommend_interventions(diagnoses)

        self.assertIn('conservative', recommendations)
        actions = [rec['action'] for rec in recommendations['conservative']]
        self.assertIn('increase_mutation_rate', actions)
        # Should not recommend cataclysm for just convergence
        self.assertNotIn('trigger_cataclysm', actions)

if __name__ == '__main__':
    unittest.main()
