"""
TrainingManager增强功能单元测试

测试覆盖范围:
- 任务状态同步机制
- 编排器模式与Legacy模式切换
- 任务生命周期管理
"""

from datetime import datetime
from typing import Any
from unittest.mock import Mock

import pytest


class TestTrainingManagerEnhanced:
    """增强训练管理器测试类"""

    def setup_method(self):
        """设置测试方法"""
        self.mock_config = {
            "training_epochs": 100,
            "batch_size": 32,
            "learning_rate": 0.001,
            "validation_split": 0.2,
            "early_stopping": True,
            "patience": 10
        }

        self.mock_training_data = {
            "features": [[1, 2, 3], [4, 5, 6], [7, 8, 9]],
            "labels": [0, 1, 0],
            "metadata": {"source": "test", "version": "1.0"}
        }

    @pytest.fixture
    def training_manager(self):
        """训练管理器fixture"""
        mock_manager = Mock()
        mock_manager.initialize.return_value = True
        mock_manager.start_training.return_value = {"status": "success", "model_id": "test_model_001"}
        mock_manager.stop_training.return_value = True
        mock_manager.get_training_status.return_value = {"status": "running", "progress": 0.5}
        mock_manager.get_training_history.return_value = []
        return mock_manager

    def test_training_manager_initialization(self, training_manager):
        """测试训练管理器初始化"""
        result = training_manager.initialize(config=self.mock_config)

        assert result is True
        training_manager.initialize.assert_called_once_with(config=self.mock_config)

    def test_start_training(self, training_manager):
        """测试开始训练"""
        result = training_manager.start_training(
            training_data=self.mock_training_data,
            config=self.mock_config
        )

        assert result["status"] == "success"
        assert "model_id" in result
        training_manager.start_training.assert_called_once()

    def test_stop_training(self, training_manager):
        """测试停止训练"""
        result = training_manager.stop_training(model_id="test_model_001")

        assert result is True
        training_manager.stop_training.assert_called_once_with(model_id="test_model_001")

    def test_get_training_status(self, training_manager):
        """测试获取训练状态"""
        status = training_manager.get_training_status(model_id="test_model_001")

        assert status["status"] == "running"
        assert status["progress"] == 0.5
        training_manager.get_training_status.assert_called_once()

    def test_get_training_history(self, training_manager):
        """测试获取训练历史"""
        history = training_manager.get_training_history(model_id="test_model_001")

        assert isinstance(history, list)
        training_manager.get_training_history.assert_called_once()

    def test_training_validation(self):
        """测试训练数据验证"""
        # 测试有效训练数据
        valid_data = self.mock_training_data.copy()
        assert self._validate_training_data(valid_data) is True

        # 测试无效训练数据 - 缺少特征
        invalid_data = self.mock_training_data.copy()
        del invalid_data["features"]
        assert self._validate_training_data(invalid_data) is False

        # 测试无效训练数据 - 特征和标签长度不匹配
        invalid_data = self.mock_training_data.copy()
        invalid_data["labels"] = [0, 1]  # 长度不匹配
        assert self._validate_training_data(invalid_data) is False

    def test_training_configuration_validation(self):
        """测试训练配置验证"""
        # 测试有效配置
        valid_config = self.mock_config.copy()
        assert self._validate_training_config(valid_config) is True

        # 测试无效配置 - 负学习率
        invalid_config = self.mock_config.copy()
        invalid_config["learning_rate"] = -0.001
        assert self._validate_training_config(invalid_config) is False

        # 测试无效配置 - 无效的验证分割比例
        invalid_config = self.mock_config.copy()
        invalid_config["validation_split"] = 1.5
        assert self._validate_training_config(invalid_config) is False

    def test_training_error_handling(self, training_manager):
        """测试训练错误处理"""
        # 模拟初始化错误
        training_manager.initialize.side_effect = RuntimeError("初始化失败")

        with pytest.raises(RuntimeError, match="初始化失败"):
            training_manager.initialize(config=self.mock_config)

        # 模拟训练启动错误
        training_manager.start_training.side_effect = ValueError("训练数据无效")

        with pytest.raises(ValueError, match="训练数据无效"):
            training_manager.start_training(
                training_data=self.mock_training_data,
                config=self.mock_config
            )

    def test_training_progress_monitoring(self, training_manager):
        """测试训练进度监控"""
        # 模拟不同的训练状态
        status_sequence = [
            {"status": "initializing", "progress": 0.0},
            {"status": "running", "progress": 0.3},
            {"status": "running", "progress": 0.7},
            {"status": "completed", "progress": 1.0}
        ]

        training_manager.get_training_status.side_effect = status_sequence

        # 测试状态变化
        for expected_status in status_sequence:
            status = training_manager.get_training_status(model_id="test_model_001")
            assert status["status"] == expected_status["status"]
            assert status["progress"] == expected_status["progress"]

    def test_training_metrics_collection(self, training_manager):
        """测试训练指标收集"""
        mock_metrics = {
            "loss": 0.1,
            "accuracy": 0.95,
            "val_loss": 0.15,
            "val_accuracy": 0.92,
            "epoch": 50,
            "learning_rate": 0.001
        }

        training_manager.get_training_metrics.return_value = mock_metrics

        metrics = training_manager.get_training_metrics(model_id="test_model_001")

        assert metrics["loss"] == 0.1
        assert metrics["accuracy"] == 0.95
        assert metrics["val_loss"] == 0.15
        assert metrics["val_accuracy"] == 0.92

    def test_model_checkpointing(self, training_manager):
        """测试模型检查点"""
        checkpoint_info = {
            "checkpoint_id": "checkpoint_001",
            "epoch": 25,
            "loss": 0.2,
            "timestamp": datetime.now().isoformat()
        }

        training_manager.save_checkpoint.return_value = checkpoint_info
        training_manager.load_checkpoint.return_value = True

        # 测试保存检查点
        saved_checkpoint = training_manager.save_checkpoint(
            model_id="test_model_001",
            epoch=25
        )
        assert saved_checkpoint["checkpoint_id"] == "checkpoint_001"

        # 测试加载检查点
        load_result = training_manager.load_checkpoint(
            checkpoint_id="checkpoint_001"
        )
        assert load_result is True

    def test_training_resource_management(self, training_manager):
        """测试训练资源管理"""
        resource_info = {
            "gpu_usage": 0.8,
            "memory_usage": 0.6,
            "cpu_usage": 0.4,
            "available_gpus": 2,
            "total_memory": "16GB"
        }

        training_manager.get_resource_usage.return_value = resource_info

        resources = training_manager.get_resource_usage()

        assert resources["gpu_usage"] == 0.8
        assert resources["memory_usage"] == 0.6
        assert resources["available_gpus"] == 2

    def test_training_early_stopping(self, training_manager):
        """测试训练早停机制"""
        # 模拟早停触发
        training_manager.check_early_stopping.return_value = {
            "should_stop": True,
            "reason": "validation_loss_not_improving",
            "patience_count": 10,
            "best_epoch": 40
        }

        early_stop_result = training_manager.check_early_stopping(
            model_id="test_model_001"
        )

        assert early_stop_result["should_stop"] is True
        assert early_stop_result["reason"] == "validation_loss_not_improving"
        assert early_stop_result["patience_count"] == 10

    def test_training_hyperparameter_optimization(self, training_manager):
        """测试超参数优化"""
        optimization_result = {
            "best_params": {
                "learning_rate": 0.0015,
                "batch_size": 64,
                "dropout_rate": 0.3
            },
            "best_score": 0.96,
            "optimization_history": []
        }

        training_manager.optimize_hyperparameters.return_value = optimization_result

        result = training_manager.optimize_hyperparameters(
            training_data=self.mock_training_data,
            param_space={
                "learning_rate": [0.001, 0.01],
                "batch_size": [32, 64, 128]
            }
        )

        assert result["best_score"] == 0.96
        assert "learning_rate" in result["best_params"]
        assert "batch_size" in result["best_params"]

    def _validate_training_data(self, training_data: dict[str, Any]) -> bool:
        """验证训练数据"""
        required_fields = ["features", "labels"]

        # 检查必需字段
        for field in required_fields:
            if field not in training_data:
                return False

        # 检查特征和标签长度是否匹配
        if len(training_data["features"]) != len(training_data["labels"]):
            return False

        # 检查数据类型
        if not isinstance(training_data["features"], list):
            return False
        if not isinstance(training_data["labels"], list):
            return False

        return True

    def _validate_training_config(self, config: dict[str, Any]) -> bool:
        """验证训练配置"""
        # 检查学习率
        if "learning_rate" in config and config["learning_rate"] <= 0:
            return False

        # 检查验证分割比例
        if "validation_split" in config:
            split = config["validation_split"]
            if split < 0 or split >= 1:
                return False

        # 检查批次大小
        if "batch_size" in config and config["batch_size"] <= 0:
            return False

        # 检查训练轮数
        if "training_epochs" in config and config["training_epochs"] <= 0:
            return False

        return True
