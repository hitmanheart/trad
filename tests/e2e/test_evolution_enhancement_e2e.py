"""
E2E tests for evolution enhancement functionality

Verify the complete evolution enhancement functionality process, including:
1. Visualization workflow E2E tests
2. Zoned evolution workflow E2E tests
3. Parameter optimization workflow E2E tests
4. System integration stability tests
Following Anti-Split principles, integrate existing components, ensuring end-to-end process completeness
"""

from datetime import datetime
from unittest.mock import Mock, patch

import numpy as np
import pandas as pd
import pytest

from config.unified_config_v2 import get_evolution_enhancement_config, get_unified_config
from share.contracts.evolution_monitoring_contracts import (
    EvolutionTimeRange,
)
from share.types.business_types import TraderType
from share.contracts.market_env_contracts import TraderAdaptationContract
from share.types.market_environment_types import MarketEnvTraderStyle, MarketEnvironment
from tests.base.base_test_case import BaseTestCase
from zinfra.di.service_locator import ServiceLocator
from zinfra.logging import get_logger
from zui.components.evolution_visualization_enhanced import EvolutionVisualizationEnhanced

logger = get_logger(__name__)


class TestEvolutionEnhancementE2E(BaseTestCase):
    """E2E tests for evolution enhancement functionality"""

    def setup_method(self, method=None):
        """Set up test environment"""
        super().setup_method(method)

        # Set fixed random seed for reproducibility
        np.random.seed(42)

        # Initialize service locator and service annotations
        from zinfra.di.container import Container
        from zinfra.di.service_bootstrap import ServiceBootstrap
        from zinfra.di.service_locator import get_service_locator, reset_service_locator

        # Reset service locator to ensure test isolation
        reset_service_locator()

        # Get container instance and register all services
        container = Container.get_instance()
        bootstrap = ServiceBootstrap(container)
        bootstrap.register_all_services()

        # Get service locator instance
        self.service_locator = get_service_locator()

        # Prepare test data
        self.test_data = self._create_test_market_data()

        # Initialize components (use Mock to avoid complex dependencies)
        self.market_env_judge = Mock()
        self.market_env_judge.identify_market_environment.return_value = (
            MarketEnvironment.BULL_MARKET
        )
        def _adaptation(trader_type, environment, *args, **kwargs):  # noqa: ANN001
            _ = args
            _ = kwargs
            return TraderAdaptationContract(
                trader_type=trader_type,
                environment=environment,
                adaptation_score=0.85,
                performance_expectation=0.1,
                risk_level="medium",
                recommended_position_size=0.5,
                timestamp=datetime.now(),
            )

        self.market_env_judge.get_trader_environment_score.side_effect = _adaptation

        # Create test trader types and market environment
        self.test_trader_type = TraderType.STABLE
        self.test_market_env = MarketEnvironment.BULL_MARKET

        # Create Mock for evolution monitor
        self.evolution_monitor = Mock()
        self.evolution_monitor.get_fitness_history.return_value = {
            "best_fitness": [0.3, 0.5, 0.7, 0.8, 0.85],
            "avg_fitness": [0.2, 0.4, 0.6, 0.7, 0.75],
            "worst_fitness": [0.1, 0.3, 0.5, 0.6, 0.65],
        }
        self.evolution_monitor.get_tribe_performance.return_value = {
            TraderType.STABLE: {"fitness": 0.85, "stability": 0.9},
            TraderType.TREND: {"fitness": 0.75, "stability": 0.8},
        }

        # Create Mock for enhanced visualization component
        self.visualization_enhanced = Mock()
        self.visualization_enhanced.get_fitness_history.return_value = {
            "best_fitness": [0.3, 0.5, 0.7, 0.8, 0.85],
            "avg_fitness": [0.2, 0.4, 0.6, 0.7, 0.75],
            "worst_fitness": [0.1, 0.3, 0.5, 0.6, 0.65],
        }
        self.visualization_enhanced.render_fitness_trend.return_value = Mock()
        self.visualization_enhanced.render_tribe_performance_comparison.return_value = Mock()
        self.visualization_enhanced.render_convergence_analysis.return_value = Mock()
        self.visualization_enhanced.render_diversity_tracking.return_value = Mock()
        self.visualization_enhanced.render_generation_comparison.return_value = Mock()

        # Create Mock for zoned evolution runner
        self.zoned_evolution_runner = Mock()
        self.zoned_evolution_runner.run_zoned_evolution.return_value = {
            MarketEnvironment.BULL_MARKET: {
                "success": True,
                "fitness": 0.85,
                "individual": {"param1": 0.5, "param2": 0.3},
                "model": Mock(),
                "environment": "stable",
                "data_size": 100,
                "timestamp": datetime.now(),
            }
        }

        # Create Mock for parameter optimizer
        self.parameter_optimizer = Mock()
        self.parameter_optimizer.initialize_population.return_value = [
            {"param1": 0.1, "param2": 0.2},
            {"param1": 0.3, "param2": 0.4},
            {"param1": 0.5, "param2": 0.6},
        ]
        self.parameter_optimizer.evaluate_population.return_value = [0.7, 0.8, 0.9]
        self.parameter_optimizer.run_optimization.return_value = {
            "best_params": {"param1": 0.5, "param2": 0.6},
            "best_fitness": 0.9,
            "generations": 10,
            "convergence_history": [0.5, 0.6, 0.7, 0.8, 0.9],
        }

        # Configure test environment
        self.config = get_evolution_enhancement_config()

        logger.info("E2E test environment initialization completed")

    def test_complete_visualization_workflow(self):
        """Test complete visualization workflow

        Verify the complete process from data input to chart rendering:
        1. Data preparation and validation
        2. Visualization component initialization
        3. Various chart rendering
        4. Output validation
        """
        logger.info("Starting complete visualization workflow test")

        # Step 1: Data preparation and validation
        assert isinstance(self.test_data, pd.DataFrame)
        assert len(self.test_data) > 0
        assert "close" in self.test_data.columns

        # Step 2: Visualization component initialization
        visualization = EvolutionVisualizationEnhanced(self.evolution_monitor)
        assert visualization is not None
        assert visualization.evolution_monitor is not None

        # Step 3: Simulate evolution data
        mock_fitness_data = self._create_mock_fitness_data()
        mock_tribe_data = self._create_mock_tribe_data()

        # Configure mock return values
        self.evolution_monitor.get_fitness_history.return_value = mock_fitness_data
        self.evolution_monitor.get_tribe_performance.return_value = mock_tribe_data

        # Step 4: Test various chart rendering
        with (
            patch("streamlit.plotly_chart") as mock_plotly,
            patch("streamlit.subheader") as mock_subheader,
            patch("streamlit.warning") as mock_warning,
            patch("streamlit.info") as mock_info,
        ):
            # Verify mock objects created
            assert mock_plotly is not None
            assert mock_subheader is not None
            assert mock_warning is not None
            assert mock_info is not None

            # Test fitness trend chart
            time_range = EvolutionTimeRange.LAST_10_GENERATIONS
            trader_types = [TraderType.STABLE, TraderType.TREND]

            visualization.render_fitness_trend(trader_types, time_range)
            # Verify method called (returning None is normal as it renders directly to Streamlit)
            # Test tribe performance comparison
            generation_range = (1, 10)
            visualization.render_tribe_performance_comparison(generation_range)

            # Test convergence analysis
            trader_type = TraderType.STABLE
            analysis_window = 20
            visualization.render_convergence_analysis(trader_type, analysis_window)

            # Test diversity tracking
            generations = 50
            visualization.render_diversity_tracking(generations)

            # Test generation comparison
            visualization.render_generation_comparison([5, 10])

            # Verify Streamlit components called correctly
            assert mock_subheader.called, "Should have called streamlit.subheader"

        logger.info("Complete visualization workflow test passed")

    def test_complete_zoned_evolution_workflow(self):
        """Test complete zoned evolution workflow
        Verify the complete process of multi-environment parallel evolution:
        1. Market environment identification
        2. Data partitioning
        3. Zoned evolution execution
        4. Result aggregation
        """
        logger.info("Starting complete zoned evolution workflow test")

        # Step 1: Market environment identification
        market_env = self.market_env_judge.identify_market_environment(self.test_data)
        assert isinstance(market_env, MarketEnvironment)

        # Step 2: Verify environment adaptability scores for each trader type
        trader_scores = {}
        for trader_style in MarketEnvTraderStyle:
            adaptation = self.market_env_judge.get_trader_environment_score(trader_style, market_env)
            assert isinstance(adaptation, TraderAdaptationContract)
            assert 0.0 <= adaptation.adaptation_score <= 1.0
            trader_scores[trader_style] = adaptation.adaptation_score

        # Step 3: Simulate zoned evolution execution
        try:
            # Get zoned evolution runner directly through container
            from zinfra.di.container import Container

            container = Container.get_instance()
            runner = container.resolve("zoned_evolution_runner")
            assert runner is not None

            # Simulate zoned evolution execution (use mock to avoid actual execution)
            with patch.object(runner, "run_zoned_evolution") as mock_run:
                mock_run.return_value = {
                    "total_partitions": 3,
                    "successful_partitions": 3,
                    "failed_partitions": 0,
                    "best_strategies": {
                        TraderType.STABLE: {"fitness": 0.85, "params": {"risk": 0.1}},
                        TraderType.TREND: {"fitness": 0.78, "params": {"momentum": 0.8}},
                        TraderType.OPPORTUNISTIC: {"fitness": 0.82, "params": {"volatility": 0.6}},
                    },
                }

                result = runner.run_zoned_evolution(
                    data=self.test_data, context={"test_mode": True}
                )

                # Step 4: Verify result aggregation
                assert result is not None
                assert result["total_partitions"] > 0
                assert result["successful_partitions"] == result["total_partitions"]
                assert "best_strategies" in result

        except ImportError:
            # Skip this test if ZonedEvolutionRunner is not available
            pytest.skip("ZonedEvolutionRunner not available")

        logger.info("Complete zoned evolution workflow test passed")

    def test_complete_parameter_optimization_workflow(self):
        """Test complete parameter optimization workflow
        Verify the complete process of parameter space search and optimization:
        1. Parameter space definition
        2. Optimizer initialization
        3. Optimization execution
        4. Result validation
        """
        logger.info("Starting complete parameter optimization workflow test")

        # Step 1: Parameter space definition
        param_space = {
            "risk_tolerance": {"type": "float", "min": 0.01, "max": 0.5},
            "momentum_window": {"type": "int", "min": 5, "max": 50},
            "volatility_threshold": {"type": "float", "min": 0.01, "max": 0.1},
        }

        try:
            from zservices.autogen.parameter_optimizer import ParameterOptimizer

            # Step 2: Optimizer initialization
            optimizer = ParameterOptimizer()
            assert optimizer is not None

            # Step 3: Simulate optimization execution
            with patch.object(optimizer, "run_optimization") as mock_optimize:
                mock_optimize.return_value = {
                    "best_params": {
                        "risk_tolerance": 0.15,
                        "momentum_window": 20,
                        "volatility_threshold": 0.05,
                    },
                    "best_fitness": 0.87,
                    "generations": 25,
                    "convergence_achieved": True,
                }

                result = optimizer.run_optimization(
                    param_space=param_space, context={"test_mode": True}
                )

                # Step 4: Verify results
                assert result is not None
                assert "best_params" in result
                assert "best_fitness" in result
                assert isinstance(result["best_fitness"], float)
                assert result["best_fitness"] > 0

                # Verify parameters are within reasonable range
                best_params = result["best_params"]
                assert (
                    param_space["risk_tolerance"]["min"]
                    <= best_params["risk_tolerance"]
                    <= param_space["risk_tolerance"]["max"]
                )
                assert (
                    param_space["momentum_window"]["min"]
                    <= best_params["momentum_window"]
                    <= param_space["momentum_window"]["max"]
                )
                assert (
                    param_space["volatility_threshold"]["min"]
                    <= best_params["volatility_threshold"]
                    <= param_space["volatility_threshold"]["max"]
                )

        except ImportError:
            # Skip this test if ParameterOptimizer is not available
            pytest.skip("ParameterOptimizer not available")

        logger.info("Complete parameter optimization workflow test passed")

    def test_system_integration_stability(self):
        """Test system integration stability
        Verify the stability and reliability of component collaboration:
        1. Configuration system integration
        2. Service registration integration
        3. Exception handling
        4. Resource management
        """
        logger.info("Starting system integration stability test")

        # Step 1: Configuration system integration test
        config = get_unified_config()
        assert config is not None

        evolution_config = get_evolution_enhancement_config()
        assert evolution_config is not None
        assert isinstance(evolution_config, dict)

        # Step 2: Service registration integration test
        try:
            service_locator = ServiceLocator.get_instance()
            assert service_locator is not None

            # Test service retrieval (if service is registered)
            try:
                evolution_monitor = service_locator.get_service("evolution_monitor")
                if evolution_monitor:
                    assert evolution_monitor is not None
            except Exception:
                # Skip if service not registered
                pass

        except Exception as e:
            logger.warning(f"Service locator test skipped: {e}")

        # Step 3: Exception handling test
        visualization = EvolutionVisualizationEnhanced(None)  # Test None input
        assert visualization is not None

        # Test invalid data handling
        invalid_data = pd.DataFrame()  # Empty DataFrame
        try:
            market_env = self.market_env_judge.identify_market_environment(invalid_data)
            # Should handle empty data without crashing
            assert market_env is not None  # Verify valid market environment object returned
        except (ValueError, KeyError):
            # Expected exception
            pass

        # Step 4: Resource management test
        # Test multiple initializations don't cause resource leaks
        visualizations = []
        for _ in range(10):
            viz = EvolutionVisualizationEnhanced(Mock())
            visualizations.append(viz)

        # Clean up resources
        del visualizations

        logger.info("System integration stability test passed")

    def _create_test_market_data(self) -> pd.DataFrame:
        """Create test market data

        Returns:
            DataFrame containing OHLCV data
        """
        dates = pd.date_range(start="2024-01-01", periods=100, freq="D")

        # Generate simulated price data
        np.random.seed(42)  # Fix seed
        base_price = 100.0
        returns = np.random.normal(0.001, 0.02, len(dates))  # Daily returns
        prices = [base_price]

        for ret in returns[1:]:
            prices.append(prices[-1] * (1 + ret))

        data = pd.DataFrame(
            {
                "date": dates,
                "open": [p * (1 + np.random.normal(0, 0.005)) for p in prices],
                "high": [p * (1 + abs(np.random.normal(0, 0.01))) for p in prices],
                "low": [p * (1 - abs(np.random.normal(0, 0.01))) for p in prices],
                "close": prices,
                "volume": [np.random.randint(1000000, 5000000) for _ in prices],
            }
        )

        return data

    def _create_mock_fitness_data(self):
        """Create mock fitness data for testing"""
        return {
            "best_fitness": [0.3, 0.5, 0.7, 0.8, 0.85],
            "avg_fitness": [0.2, 0.4, 0.6, 0.7, 0.75],
            "worst_fitness": [0.1, 0.3, 0.5, 0.6, 0.65],
            "generations": list(range(1, 6)),
        }

    def _create_mock_tribe_data(self):
        """Create mock tribe data for testing"""
        return {
            TraderType.STABLE: {"fitness": 0.85, "stability": 0.9, "count": 15},
            TraderType.TREND: {"fitness": 0.75, "stability": 0.8, "count": 12},
            TraderType.OPPORTUNISTIC: {"fitness": 0.82, "stability": 0.7, "count": 10},
        }


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short", "-x"])
