#!/usr/bin/env python3
"""MoE training engine tests."""

from unittest.mock import Mock, patch

from strategies.ai_traders.role_training_engines import MoETrainingEngine


class TestMoETrainingEngine:
    """Test MoETrainingEngine class."""

    def setup_method(self):
        """Test setup."""
        # Mock dependencies
        self.mock_data_manager = Mock()
        self.mock_model_manager = Mock()
        self.mock_config_manager = Mock()

        # Create training engine instance
        self.training_engine = MoETrainingEngine(
            data_manager=self.mock_data_manager,
            model_manager=self.mock_model_manager,
            config_manager=self.mock_config_manager
        )

    def test_initialization(self):
        """Test initialization."""
        assert self.training_engine.data_manager == self.mock_data_manager
        assert self.training_engine.model_manager == self.mock_model_manager
        assert self.training_engine.config_manager == self.mock_config_manager
        assert self.training_engine.is_training is False

    def test_start_training_success(self):
        """Test successful training start."""
        # Mock config
        self.mock_config_manager.get_moe_config.return_value = {
            "training_batch_size": 32,
            "learning_rate": 0.001
        }

        # Mock data manager
        self.mock_data_manager.get_training_data.return_value = [
            {"features": [1, 2, 3], "target": 0},
            {"features": [4, 5, 6], "target": 1}
        ]

        # Mock model manager
        self.mock_model_manager.train_model.return_value = {
            "loss": 0.1,
            "accuracy": 0.85
        }

        result = self.training_engine.start_training()

        assert result is True
        assert self.training_engine.is_training is True

        # Verify method calls
        self.mock_config_manager.get_moe_config.assert_called_once()
        self.mock_data_manager.get_training_data.assert_called_once()
        self.mock_model_manager.train_model.assert_called_once()

    def test_start_training_already_running(self):
        """Test training start when already running."""
        self.training_engine.is_training = True

        result = self.training_engine.start_training()

        assert result is False
        assert self.training_engine.is_training is True

    def test_start_training_no_data(self):
        """Test training start with no data."""
        self.mock_config_manager.get_moe_config.return_value = {
            "training_batch_size": 32,
            "learning_rate": 0.001
        }

        self.mock_data_manager.get_training_data.return_value = []

        result = self.training_engine.start_training()

        assert result is False
        assert self.training_engine.is_training is False

    def test_stop_training_success(self):
        """Test successful training stop."""
        self.training_engine.is_training = True

        result = self.training_engine.stop_training()

        assert result is True
        assert self.training_engine.is_training is False

    def test_stop_training_not_running(self):
        """Test training stop when not running."""
        self.training_engine.is_training = False

        result = self.training_engine.stop_training()

        assert result is False
        assert self.training_engine.is_training is False

    def test_get_training_status(self):
        """Test get training status."""
        # Test when not training
        status = self.training_engine.get_training_status()
        assert status["is_training"] is False
        assert "last_training_time" in status

        # Test when training
        self.training_engine.is_training = True
        self.training_engine.last_training_time = "2024-01-01 10:00:00"

        status = self.training_engine.get_training_status()
        assert status["is_training"] is True
        assert status["last_training_time"] == "2024-01-01 10:00:00"

    def test_update_training_config(self):
        """Test update training config."""
        new_config = {
            "training_batch_size": 64,
            "learning_rate": 0.002
        }

        result = self.training_engine.update_training_config(new_config)

        assert result is True
        assert self.training_engine.training_config == new_config

    def test_update_training_config_invalid(self):
        """Test update invalid training config."""
        invalid_config = {
            "invalid_key": "invalid_value"
        }

        result = self.training_engine.update_training_config(invalid_config)

        assert result is False

    def test_get_training_metrics(self):
        """Test get training metrics."""
        # Mock metrics
        self.training_engine.training_metrics = {
            "loss": 0.15,
            "accuracy": 0.82,
            "epoch": 10
        }

        metrics = self.training_engine.get_training_metrics()

        assert metrics["loss"] == 0.15
        assert metrics["accuracy"] == 0.82
        assert metrics["epoch"] == 10

    def test_reset_training_metrics(self):
        """Test reset training metrics."""
        self.training_engine.training_metrics = {
            "loss": 0.15,
            "accuracy": 0.82
        }

        result = self.training_engine.reset_training_metrics()

        assert result is True
        assert self.training_engine.training_metrics == {}

    def test_validate_training_data(self):
        """Test validate training data."""
        valid_data = [
            {"features": [1, 2, 3], "target": 0},
            {"features": [4, 5, 6], "target": 1}
        ]

        result = self.training_engine.validate_training_data(valid_data)

        assert result is True

    def test_validate_training_data_invalid(self):
        """Test validate invalid training data."""
        invalid_data = [
            {"features": [1, 2, 3]},  # Missing target
            {"target": 0}  # Missing features
        ]

        result = self.training_engine.validate_training_data(invalid_data)

        assert result is False

    def test_preprocess_training_data(self):
        """Test preprocess training data."""
        raw_data = [
            {"features": [1, 2, 3], "target": 0},
            {"features": [4, 5, 6], "target": 1}
        ]

        processed_data = self.training_engine.preprocess_training_data(raw_data)

        assert len(processed_data) == 2
        assert "features" in processed_data[0]
        assert "target" in processed_data[0]

    @patch('strategies.ai_traders.role_training_engines.logger')
    def test_training_exception_handling(self, mock_logger):
        """Test training exception handling."""
        self.mock_config_manager.get_moe_config.return_value = {
            "training_batch_size": 32,
            "learning_rate": 0.001
        }

        self.mock_data_manager.get_training_data.return_value = [
            {"features": [1, 2, 3], "target": 0}
        ]

        # Mock training to raise exception
        self.mock_model_manager.train_model.side_effect = Exception("Training failed")

        result = self.training_engine.start_training()

        assert result is False
        assert self.training_engine.is_training is False
        mock_logger.error.assert_called()

    def test_training_progress_callback(self):
        """Test training progress callback."""
        progress_data = {
            "epoch": 5,
            "loss": 0.2,
            "accuracy": 0.8
        }

        # Mock callback
        callback_called = False
        def progress_callback(data):
            nonlocal callback_called
            callback_called = True
            assert data["epoch"] == 5

        self.training_engine.set_progress_callback(progress_callback)
        self.training_engine._notify_progress(progress_data)

        assert callback_called is True
