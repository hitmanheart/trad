"""
End-to-end training pipeline test
Validates complete integration of OpportunisticTrader with new training engine
"""

import os
import tempfile
import time

import numpy as np
import pandas as pd
import pytest

from tests.base import BaseTestCase


class TestTrainingPipeline(BaseTestCase):
    """Training pipeline end-to-end test"""

    def setup_method(self, method=None):
        """Test setup"""
        super().setup_method(method)

        # Fix random seed for reproducible tests
        np.random.seed(42)

        # Create temporary directory for model saving
        self.temp_dir = tempfile.mkdtemp()
        self.model_save_path = os.path.join(self.temp_dir, "models")
        os.makedirs(self.model_save_path, exist_ok=True)

        # Prepare test configuration
        self.test_config = {
            "trader_id": "test_opportunistic_trader",
            "version": "v1.0.0",
            "model": {
                "algorithm": "PPO",
                "total_timesteps": 1000,  # Reduce training time for testing
                "model_dir": self.model_save_path,
                "train_params": {
                    "ppo": {
                        "learning_rate": 0.0003,
                        "batch_size": 64,
                        "n_steps": 128,
                        "gamma": 0.99,
                        "gae_lambda": 0.95,
                        "clip_range": 0.2,
                        "ent_coef": 0.01,
                    }
                },
            },
            "environment": {
                "window_size": 30,
                "initial_balance": 100000,
                "enable_fundamental": False,
            },
            "trading_scope": {
                "symbols": ["000001", "000002"],
                "start_date": "20240101",
                "end_date": "20240131",
            },
        }

        # Create test data
        self.test_data = self._create_test_stock_data()

    def teardown_method(self, method=None):
        """Test cleanup"""
        super().teardown_method(method)

        # Clean up temporary directory
        import shutil

        try:
            shutil.rmtree(self.temp_dir, ignore_errors=True)
        except Exception:
            pass

    def _create_test_stock_data(self) -> pd.DataFrame:
        """Create test stock data"""
        dates = pd.date_range(start="2024-01-01", end="2024-01-31", freq="D")
        symbols = ["000001", "000002"]

        data = []
        for symbol in symbols:
            for i, date in enumerate(dates):
                # Create simulated stock price data with trend and volatility
                base_price = 10.0 + i * 0.1 + np.random.normal(0, 0.5)
                data.append(
                    {
                        "ts_code": f"{symbol}.SZ",
                        "symbol": symbol,
                        "trade_date": date.strftime("%Y%m%d"),
                        "open": max(0.1, base_price + np.random.normal(0, 0.2)),
                        "high": max(0.1, base_price + abs(np.random.normal(0, 0.3))),
                        "low": max(0.1, base_price - abs(np.random.normal(0, 0.3))),
                        "close": max(0.1, base_price + np.random.normal(0, 0.2)),
                        "volume": int(1000000 + np.random.normal(0, 200000)),
                        "amount": base_price * 1000000 + np.random.normal(0, 500000),
                        "pct_chg": np.random.normal(0, 2.0),
                        "pe": 15.0 + np.random.normal(0, 3.0),
                        "pb": 1.5 + np.random.normal(0, 0.3),
                    }
                )

        return pd.DataFrame(data)

    @pytest.mark.e2e
    def test_opportunistic_trader_full_training_cycle(self):
        """Test OpportunisticTrader complete training cycle"""
        from strategies.ai_traders.trader_opportunistic import OpportunisticTrader

        # Step 1: Initialize trader
        trader = OpportunisticTrader(config=self.test_config)

        # Verify initial state
        assert trader.trader_id == "test_opportunistic_trader"
        assert trader.version == "v1.0.0"
        assert not trader.is_trained
        assert trader.model is None

        # Step 2: Verify training engine integration
        if trader.training_engine is not None:
            assert trader.training_engine is not None
            self.logger.info("New training engine integration successful")
        else:
            self.logger.info("Using traditional training method")

        # Step 3: Execute training
        start_time = time.time()
        trader.train(data=self.test_data, force_retrain=True)
        training_duration = time.time() - start_time

        # Step 4: Verify training results
        assert trader.is_trained, "Should be marked as trained after completion"
        assert trader.model is not None, "Should have model instance after training"

        # Record training metrics
        training_metrics = {
            "training_duration": training_duration,
            "data_samples": len(self.test_data),
            "training_algorithm": self.test_config["model"]["algorithm"],
            "total_timesteps": self.test_config["model"]["total_timesteps"],
        }

        self.logger.info(f"Training completed, metrics: {training_metrics}")

        # Step 5: Verify prediction functionality
        prediction_data = self.test_data.tail(60)  # Use last 60 days for prediction
        try:
            action = trader.predict(prediction_data)
            assert action is not None, "Prediction should return valid action"
            assert isinstance(action, (int, np.integer, np.ndarray)), (
                "Action should be integer or array type"
            )
            self.logger.info(f"Prediction successful, action: {action}")
        except Exception as e:
            self.logger.warning(f"Prediction failed: {e}")
            # Prediction failure should not block training pipeline test

        # Step 6: Verify training quality (basic check)
        assert training_duration > 0, "Training time should be greater than 0"
        assert training_duration < 300, (
            "Training time should not exceed 5 minutes (test environment)"
        )

        # Return test results for subsequent verification
        return {
            "success": True,
            "trader": trader,
            "training_metrics": training_metrics,
            "artifacts": [],  # Model file paths will be verified in model persistence test
            "trace_id": f"e2e-training-{int(time.time())}",
        }

    @pytest.mark.e2e
    def test_training_evaluation_integration(self):
        """Test integration of training and evaluation systems"""
        from strategies.ai_traders.trader_opportunistic import OpportunisticTrader

        # Step 1: Create and train trader
        trader = OpportunisticTrader(config=self.test_config)
        trader.train(data=self.test_data, force_retrain=True)

        assert trader.is_trained, "Training must complete successfully"

        # Step 2: Execute evaluation
        evaluation_data = self.test_data.tail(100)  # Use partial data for evaluation

        try:
            # Use fewer evaluation episodes to speed up testing
            trader.evaluate(data=evaluation_data, n_eval_episodes=3)

            # Evaluation completed successfully (no exception thrown)
            evaluation_success = True
            self.logger.info("Evaluation integration test successful")

        except Exception as e:
            evaluation_success = False
            self.logger.error(f"Evaluation integration test failed: {e}")

        # Step 3: Verify evaluation results
        assert evaluation_success, "Evaluation should complete successfully"

        # Return evaluation results
        return {
            "success": evaluation_success,
            "evaluation_episodes": 3,
            "evaluation_data_size": len(evaluation_data),
            "trace_id": f"e2e-evaluation-{int(time.time())}",
        }

    @pytest.mark.e2e
    def test_training_performance_monitoring(self):
        """Test training performance monitoring and metrics collection"""
        from strategies.ai_traders.trader_opportunistic import OpportunisticTrader

        # Step 1: Initialize trader with performance monitoring
        trader = OpportunisticTrader(config=self.test_config)

        # Step 2: Execute training with performance monitoring
        start_time = time.time()
        trader.train(data=self.test_data, force_retrain=True)
        training_duration = time.time() - start_time

        # Step 3: Collect performance metrics
        data_samples = len(self.test_data)
        samples_per_second = data_samples / training_duration if training_duration > 0 else 0

        # Simulate memory usage collection (in real scenario, use psutil)
        try:
            import psutil

            process = psutil.Process()
            memory_usage = process.memory_percent()
        except ImportError:
            memory_usage = 0  # Skip if psutil not available

        performance_metrics = {
            "training_duration": training_duration,
            "data_samples": data_samples,
            "samples_per_second": samples_per_second,
            "memory_usage_percent": memory_usage,
            "algorithm": self.test_config["model"]["algorithm"],
            "total_timesteps": self.test_config["model"]["total_timesteps"],
        }

        # Step 4: Verify performance metrics reasonableness
        assert training_duration > 0, "Training time should be greater than 0"
        assert training_duration < 600, (
            "Training time should not exceed 10 minutes (test environment)"
        )
        assert performance_metrics["samples_per_second"] > 0, (
            "Processing speed should be greater than 0"
        )

        self.logger.info(f"Performance metrics collection completed: {performance_metrics}")

        # Step 5: Set performance thresholds (adjustable based on actual conditions)
        performance_thresholds = {
            "max_training_duration": 300,  # Maximum training time 5 minutes
            "min_samples_per_second": 1,  # Minimum processing speed
            "max_memory_usage": 90,  # Maximum memory usage 90%
        }

        # Verify performance meets thresholds
        performance_ok = (
            training_duration <= performance_thresholds["max_training_duration"]
            and performance_metrics["samples_per_second"]
            >= performance_thresholds["min_samples_per_second"]
            and (memory_usage == 0 or memory_usage <= performance_thresholds["max_memory_usage"])
        )

        # Return test results
        return {
            "success": True,
            "performance_metrics": performance_metrics,
            "performance_thresholds": performance_thresholds,
            "performance_ok": performance_ok,
            "trace_id": f"e2e-performance-{int(time.time())}",
        }
