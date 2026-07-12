"""增强训练契约测试 - Phase 3 Step 3.1 契约测试增强

验证扩展后的训练接口契约正确实现，确保参数统一化和向后兼容性。基于现有测试基础设施，扩展契约测试覆盖范围。
测试覆盖：1. BaseEnvTrader 边界契约验证 2. UnifiedTrainingEvaluator 增强方法的契约验证
3. 统一训练配置的验证契约 4. 参数转换工具的契约验证 5. 向后兼容性验证
"""

from __future__ import annotations

import inspect
from datetime import datetime

import numpy as np
import pandas as pd
import pytest

from share.contracts.training_contracts import (
    EvaluationMetrics,
    ParameterMigrationInfo,
    TrainingAlgorithm,
    TrainingConfig,
    TrainingMode,
    TrainingResult,
)
from strategies.ai_traders.ai_base_trader import BaseEnvTrader
from strategies.ai_traders.unified_training_evaluator import UnifiedTrainingEvaluator
from tests.base.base_test_case import BaseTestCase


class TestEnhancedTrainingContracts(BaseTestCase):
    """增强训练契约测试。
    基于BaseTestCase提供的统一测试基础设施。
    验证训练系统扩展后的契约完整性和正确性。
    """

    def setup_method(self, method: object | None = None) -> None:
        """测试前置设置"""
        super().setup_method(method)

        # 创建测试用的训练配置
        self.test_config = TrainingConfig(
            algorithm=TrainingAlgorithm.PPO,
            training_mode=TrainingMode.REINFORCEMENT_LEARNING,
            epochs=10,
            batch_size=32,
            learning_rate=0.001,
            evaluation_episodes=50,
        )

        # 创建测试数据
        self.test_data = pd.DataFrame(
            {
                "timestamp": pd.date_range("2023-01-01", periods=100, freq="1h"),
                "price": np.random.randn(100).cumsum() + 100,
                "volume": np.random.randint(1000, 10000, 100),
            }
        )

    def test_base_env_trader_enhanced_methods(self) -> None:
        """测试 BaseEnvTrader 历史兼容边界契约"""
        # BaseEnvTrader 仅作为 legacy compatibility base，不再承载旧训练抽象壳。
        assert not inspect.isabstract(BaseEnvTrader), "BaseEnvTrader 不应再作为正式训练抽象基类"

        abstract_methods = BaseEnvTrader.__abstractmethods__
        assert "train_model" not in abstract_methods
        assert not hasattr(BaseEnvTrader, "train_model"), (
            "BaseEnvTrader 不应再暴露 train_model 历史训练壳"
        )

        # 验证历史 coordinate_training 协调壳已退役，避免被误接回正式主链
        assert not hasattr(BaseEnvTrader, "coordinate_training"), (
            "BaseEnvTrader 不应再暴露 coordinate_training 历史协调壳"
        )

    def test_unified_evaluator_enhanced_methods(self) -> None:
        """测试 UnifiedTrainingEvaluator 增强方法的契约"""
        # 创建评估器实例进行测试
        evaluator = UnifiedTrainingEvaluator()

        # 验证核心方法存在
        core_methods = ["evaluate", "get_supported_modes", "validate_config"]
        for method_name in core_methods:
            assert hasattr(evaluator, method_name), (
                f"UnifiedTrainingEvaluator 缺少方法: {method_name}"
            )
            assert callable(getattr(evaluator, method_name)), f"方法 {method_name} 应该可调用"

        # 验证 evaluate 方法签名
        eval_sig = inspect.signature(evaluator.evaluate)
        eval_params = list(eval_sig.parameters.keys())

        # evaluate 方法应该接受必要参数（request是第一个参数，不是self）
        assert len(eval_params) >= 1, "evaluate 方法应该接受必要参数"
        assert "request" in eval_params, "evaluate 方法应该有 request 参数"

        # 验证支持的模式方法返回类型
        supported_modes = evaluator.get_supported_modes()
        assert isinstance(supported_modes, (list, set, tuple)), (
            "get_supported_modes 应该返回可迭代的模式集合"
        )

    def test_training_config_validation(self) -> None:
        """测试统一训练配置的验证契约"""
        # 测试有效配置创建
        valid_config = TrainingConfig(
            algorithm=TrainingAlgorithm.PPO,
            training_mode=TrainingMode.REINFORCEMENT_LEARNING,
            epochs=100,
            batch_size=64,
            learning_rate=0.001,
        )

        # 验证配置字段完整性
        assert valid_config.algorithm == TrainingAlgorithm.PPO
        assert valid_config.training_mode == TrainingMode.REINFORCEMENT_LEARNING
        assert valid_config.epochs == 100
        assert valid_config.batch_size == 64
        assert valid_config.learning_rate == 0.001

        # 验证审计字段自动生成
        assert valid_config.trace_id is not None
        assert isinstance(valid_config.trace_id, str)
        assert len(valid_config.trace_id) > 0

        assert valid_config.created_at is not None
        assert isinstance(valid_config.created_at, datetime)

        # 测试参数验证规则
        with pytest.raises(ValueError):
            TrainingConfig(
                algorithm=TrainingAlgorithm.PPO,
                epochs=0,  # 无效值：应该 >= 1
            )

        with pytest.raises(ValueError):
            TrainingConfig(
                algorithm=TrainingAlgorithm.PPO,
                learning_rate=0.0,  # 无效值：应该 > 0
            )

        with pytest.raises(ValueError):
            TrainingConfig(
                algorithm=TrainingAlgorithm.PPO,
                validation_split=0.8,  # 无效值：应该 <= 0.5
            )

    def test_parameter_conversion_contracts(self) -> None:
        """测试参数转换工具的契约"""
        # 测试 ParameterMigrationInfo 结构
        migration_info = ParameterMigrationInfo(
            source_format="legacy_dict",
            target_format="TrainingConfig",
            conversion_rules={"old_param": "new_param"},
            migrated_fields=["epochs", "batch_size"],
            skipped_fields=["deprecated_param"],
            warnings=["参数 deprecated_param 已废弃"],
        )

        # 验证字段完整
        assert migration_info.source_format == "legacy_dict"
        assert migration_info.target_format == "TrainingConfig"
        assert isinstance(migration_info.conversion_rules, dict)
        assert isinstance(migration_info.migrated_fields, list)
        assert isinstance(migration_info.skipped_fields, list)
        assert isinstance(migration_info.warnings, list)

        # 验证审计字段
        assert migration_info.migration_id is not None
        assert isinstance(migration_info.migration_id, str)
        assert migration_info.migrated_at is not None
        assert isinstance(migration_info.migrated_at, datetime)
        assert migration_info.migrated_by == "parameter_converter"

    def test_training_result_contract(self) -> None:
        """测试训练结果契约"""
        # 创建评估指标
        evaluation = EvaluationMetrics(
            accuracy=0.85,
            mean_reward=150.5,
            std_reward=25.3,
            training_time=3600.0,
            sample_count=1000,
        )

        # 创建训练结果
        result = TrainingResult(
            success=True,
            metrics={"final_reward": 150.5, "convergence_loss": 0.01},
            evaluation=evaluation,
            training_time=3600.0,
            metadata={"algorithm_version": "1.2.0"},
        )

        # 验证结果结构
        assert result.success is True
        assert isinstance(result.metrics, dict)
        assert result.evaluation is not None
        assert isinstance(result.evaluation, EvaluationMetrics)
        assert result.training_time == 3600.0
        assert isinstance(result.metadata, dict)

        # 验证审计字段
        assert result.trace_id is not None
        assert isinstance(result.trace_id, str)
        assert result.completed_at is not None
        assert isinstance(result.completed_at, datetime)

    def test_evaluation_metrics_contract(self) -> None:
        """测试评估指标契约"""
        # 测试完整的评估指标
        metrics = EvaluationMetrics(
            accuracy=0.92,
            loss=0.05,
            mean_reward=200.0,
            std_reward=30.0,
            episode_length=150.0,
            precision=0.88,
            recall=0.90,
            f1_score=0.89,
            training_time=7200.0,
            convergence_epoch=45,
            sample_count=5000,
            validation_score=0.87,
        )

        # 验证字段类型和范围
        accuracy = metrics.accuracy
        loss = metrics.loss
        std_reward = metrics.std_reward
        episode_length = metrics.episode_length
        precision = metrics.precision
        recall = metrics.recall
        f1_score = metrics.f1_score
        training_time = metrics.training_time
        convergence_epoch = metrics.convergence_epoch

        assert accuracy is not None
        assert loss is not None
        assert std_reward is not None
        assert episode_length is not None
        assert precision is not None
        assert recall is not None
        assert f1_score is not None
        assert training_time is not None
        assert convergence_epoch is not None

        assert 0.0 <= accuracy <= 1.0
        assert loss >= 0.0
        assert std_reward >= 0.0
        assert episode_length >= 0.0
        assert 0.0 <= precision <= 1.0
        assert 0.0 <= recall <= 1.0
        assert 0.0 <= f1_score <= 1.0
        assert training_time >= 0.0
        assert convergence_epoch >= 0
        assert metrics.sample_count >= 0

        # 验证审计字段
        assert metrics.evaluated_at is not None
        assert isinstance(metrics.evaluated_at, datetime)
        assert metrics.evaluator_version is not None
        assert isinstance(metrics.evaluator_version, str)

    def test_backward_compatibility_legacy_parameters(self) -> None:
        """验证遗留参数调用方式的兼容性"""
        # 测试遗留参数格式的兼容性
        legacy_params: dict[str, object] = {
            "n_episodes": 100,  # 旧参数名
            "lr": 0.001,  # 旧参数名
            "batch": 32,  # 旧参数名
        }

        # 创建包含遗留参数的配置
        config_with_legacy = TrainingConfig(
            algorithm=TrainingAlgorithm.PPO,
            epochs=100,
            batch_size=32,
            learning_rate=0.001,
            legacy_params=legacy_params,
        )

        # 验证遗留参数被正确保存
        assert config_with_legacy.legacy_params is not None
        assert config_with_legacy.legacy_params == legacy_params

        # 验证主要参数仍然有效
        assert config_with_legacy.epochs == 100
        assert config_with_legacy.batch_size == 32
        assert config_with_legacy.learning_rate == 0.001

    def test_algorithm_specific_parameter_defaults(self) -> None:
        """测试算法特定参数的默认值"""
        # 测试 PPO 算法的默认参数
        ppo_config = TrainingConfig(
            algorithm=TrainingAlgorithm.PPO,
            training_mode=TrainingMode.REINFORCEMENT_LEARNING,
            epochs=10,
        )

        # 验证 PPO 特定参数被自动设置
        assert ppo_config.rl_params is not None
        assert isinstance(ppo_config.rl_params, dict)
        assert "n_steps" in ppo_config.rl_params
        assert "gamma" in ppo_config.rl_params
        assert "gae_lambda" in ppo_config.rl_params
        assert "clip_range" in ppo_config.rl_params

    def test_supervised_learning_parameter_defaults(self) -> None:
        """测试监督学习参数的默认值"""
        # 测试监督学习模式的默认参数
        sl_config = TrainingConfig(
            algorithm=TrainingAlgorithm.SUPERVISED,
            training_mode=TrainingMode.SUPERVISED_LEARNING,
            epochs=10,
        )

        # 验证监督学习特定参数被自动设置
        assert sl_config.sl_params is not None
        assert isinstance(sl_config.sl_params, dict)
        assert "optimizer" in sl_config.sl_params
        assert "loss_function" in sl_config.sl_params
        assert "early_stopping" in sl_config.sl_params
        assert "patience" in sl_config.sl_params
        assert "monitor" in sl_config.sl_params

    def test_contract_field_completeness(self) -> None:
        """测试契约字段完整性"""
        # 验证 TrainingConfig 的所有必需字段
        config_fields = set(TrainingConfig.model_fields.keys())
        expected_fields = {
            "algorithm",
            "training_mode",
            "epochs",
            "batch_size",
            "learning_rate",
            "rl_params",
            "sl_params",
            "evaluation_episodes",
            "validation_split",
            "model_params",
            "env_params",
            "device",
            "seed",
            "save_path",
            "legacy_params",
            "trace_id",
            "created_at",
            "created_by",
        }

        assert expected_fields.issubset(config_fields), (
            f"TrainingConfig 缺少字段: {expected_fields - config_fields}"
        )

        # 验证 EvaluationMetrics 的字段
        metrics_fields = set(EvaluationMetrics.model_fields.keys())
        expected_metrics_fields = {
            "accuracy",
            "loss",
            "mean_reward",
            "std_reward",
            "episode_length",
            "precision",
            "recall",
            "f1_score",
            "training_time",
            "convergence_epoch",
            "sample_count",
            "validation_score",
            "evaluated_at",
            "evaluator_version",
        }

        assert expected_metrics_fields.issubset(metrics_fields), (
            f"EvaluationMetrics 缺少字段: {expected_metrics_fields - metrics_fields}"
        )

        # 验证 TrainingResult 的字段
        result_fields = set(TrainingResult.model_fields.keys())
        expected_result_fields = {
            "success",
            "model",
            "model_path",
            "metrics",
            "evaluation",
            "history",
            "metadata",
            "error_message",
            "training_time",
            "trace_id",
            "completed_at",
        }

        assert expected_result_fields.issubset(result_fields), (
            f"TrainingResult 缺少字段: {expected_result_fields - result_fields}"
        )

    def test_existing_ai_trader_compatibility(self) -> None:
        """确保现有 AI 交易员子类功能不受影响"""
        # 这个测试验证现有的交易员实现仍然可以正常工作
        # 由于我们采用扩展而非破坏性修改的方式，现有功能应该保持不变

        # 验证 BaseEnvTrader 的基本结构没有被破坏
        assert hasattr(BaseEnvTrader, "__abstractmethods__")
        assert "train_model" not in BaseEnvTrader.__abstractmethods__

        # 验证已退役的 coordinate_training 没有以抽象方法形式残留
        assert "coordinate_training" not in BaseEnvTrader.__abstractmethods__

    def test_configuration_service_integration(self) -> None:
        """验证现有配置和服务注册正常工作"""
        # 测试配置系统集成
        config = TrainingConfig(
            algorithm=TrainingAlgorithm.PPO,
            epochs=50,
        )

        # 验证配置可以正常序列化和反序列化
        config_dict = config.model_dump()
        assert isinstance(config_dict, dict)
        # Pydantic默认保持枚举对象，而不是序列化为字符串
        assert config_dict["algorithm"] == TrainingAlgorithm.PPO  # 枚举对象保持不变
        assert config_dict["epochs"] == 50

        # 验证可以从字典重建配置
        rebuilt_config = TrainingConfig.model_validate(config_dict)
        assert rebuilt_config.algorithm == TrainingAlgorithm.PPO
        assert rebuilt_config.epochs == 50

    def test_parameter_validation_edge_cases(self) -> None:
        """测试参数验证的边界情况"""
        # 测试边界值
        edge_config = TrainingConfig(
            algorithm=TrainingAlgorithm.PPO,
            epochs=1,  # 最小值
            batch_size=1,  # 最小值
            learning_rate=1e-10,  # 接近最小值
            validation_split=0.0,  # 最小值
        )

        assert edge_config.epochs == 1
        assert edge_config.batch_size == 1
        assert edge_config.learning_rate == 1e-10
        assert edge_config.validation_split == 0.0

        # 测试最大值
        max_config = TrainingConfig(
            algorithm=TrainingAlgorithm.PPO,
            epochs=10000,  # 最大值
            batch_size=1024,  # 最大值
            learning_rate=1.0,  # 最大值
            validation_split=0.5,  # 最大值
            evaluation_episodes=10000,  # 最大值
        )

        assert max_config.epochs == 10000
        assert max_config.batch_size == 1024
        assert max_config.learning_rate == 1.0
        assert max_config.validation_split == 0.5
        assert max_config.evaluation_episodes == 10000
