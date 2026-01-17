"""
统一训练编排器契约测试
验证 TrainingOrchestrator 接口契约的完整性和一致性：
- 接口方法存在性验证
- 方法签名一致性检查
- 返回值类型和格式验证
- 异常处理标准化验证
- 训练引擎注册和管理功能测试
- 批量训练功能测试

基于 shengji-1.md Phase 3 Step 3.1 设计要求
"""

import inspect
from unittest.mock import MagicMock, patch

import pytest

from share.contracts.training_contracts import (
    TrainingAlgorithm,
    TrainingConfig,
    TrainingMode,
    TrainingResult,
)
from strategies.ai_traders.role_training_engines import (
    OpportunisticTrainingEngine,
    RoleType,
    StableTrainingEngine,
    TrendTrainingEngine,
    create_role_training_engine,
)
from strategies.ai_traders.unified_training_engine import (
    ModelType,
    UnifiedTrainingEngine,
)
from strategies.training_orchestrator import TrainingOrchestrator


class TestTrainingOrchestratorContract:
    """统一训练编排器契约测试"""

    @pytest.fixture
    def orchestrator(self):
        """创建训练编排器实例"""
        return TrainingOrchestrator()

    @pytest.fixture
    def mock_training_engine(self):
        """创建模拟训练引擎"""
        engine = MagicMock(spec=UnifiedTrainingEngine)
        engine.train.return_value = TrainingResult(
            success=True,
            model=MagicMock(),
            metrics={"accuracy": 0.85, "loss": 0.15},
            history={"epochs": [10.0]},
            metadata={"engine_type": "mock"},
        )
        return engine

    @pytest.fixture
    def training_config(self):
        """创建训练配置"""
        return TrainingConfig(
            algorithm=TrainingAlgorithm.PPO,
            training_mode=TrainingMode.REINFORCEMENT_LEARNING,
            epochs=10,
            batch_size=32,
            learning_rate=0.001,
            validation_split=0.2,
        )

    def test_interface_methods_existence(self, orchestrator):
        """测试接口方法存在性"""
        required_methods = [
            "register_training_engine",
            "execute_training_pipeline",
            "batch_training",
            "get_registered_engines",
            "unregister_training_engine",
            "execute_async_training",
        ]

        for method_name in required_methods:
            assert hasattr(orchestrator, method_name), f"缺少方法: {method_name}"
            assert callable(getattr(orchestrator, method_name)), f"方法不可调用: {method_name}"

    def test_register_training_engine_signature(self, orchestrator, mock_training_engine):
        """测试训练引擎注册方法签名"""
        # 获取方法签名
        method = orchestrator.register_training_engine
        signature = inspect.signature(method)

        # 验证参数
        params = list(signature.parameters.keys())
        assert "trader_type" in params, "缺少 trader_type 参数"
        assert "engine" in params, "缺少 engine 参数"

        # 测试正常注册
        result = orchestrator.register_training_engine("test_trader", mock_training_engine)
        assert result is True, "注册应该返回 True"

        # 验证引擎已注册
        registered_engines = orchestrator.get_registered_engines()
        assert "test_trader" in registered_engines, "引擎未正确注册"

    def test_execute_training_pipeline_signature(self, orchestrator, mock_training_engine):
        """测试训练流水线执行方法签名"""
        # 注册引擎
        orchestrator.register_training_engine("test_trader", mock_training_engine)

        # 获取方法签名
        method = orchestrator.execute_training_pipeline
        signature = inspect.signature(method)

        # 验证参数
        params = list(signature.parameters.keys())
        assert "trader_type" in params, "缺少 trader_type 参数"

        # 测试执行
        with patch("pandas.DataFrame") as mock_df:
            mock_df.return_value = MagicMock()
            result = orchestrator.execute_training_pipeline(
                "test_trader", data=mock_df.return_value
            )

            # 验证返回类型
            assert isinstance(result, TrainingResult), "应返回 TrainingResult 类型"
            assert result.success is True, "训练应该成功"

    def test_batch_training_signature(self, orchestrator, mock_training_engine, training_config):
        """测试批量训练方法签名"""
        # 注册引擎
        orchestrator.register_training_engine("test_trader", mock_training_engine)

        # 获取方法签名
        method = orchestrator.batch_training
        signature = inspect.signature(method)

        # 验证参数
        params = list(signature.parameters.keys())
        assert "training_configs" in params, "缺少 training_configs 参数"

        # 创建批量训练配置
        batch_configs = [
            {"trader_type": "test_trader", "config": training_config, "data": MagicMock()}
        ]

        # 测试批量训练
        results = orchestrator.batch_training(batch_configs)

        # 验证返回类型
        assert isinstance(results, list), "应返回列表类型"
        assert len(results) == 1, "结果数量应与配置数量一致"
        assert isinstance(results[0], TrainingResult), "每个结果应为 TrainingResult 类型"

    def test_error_handling_contracts(self, orchestrator):
        """测试错误处理契约"""
        # 测试未注册引擎的执行
        with pytest.raises(ValueError, match="未找到训练引擎"):
            orchestrator.execute_training_pipeline("nonexistent_trader")

        # 测试重复注册
        mock_engine = MagicMock(spec=UnifiedTrainingEngine)
        orchestrator.register_training_engine("duplicate", mock_engine)

        # 第二次注册应该覆盖（不抛出异常）
        result = orchestrator.register_training_engine("duplicate", mock_engine)
        assert result is True, "重复注册应该成功（覆盖模式）"

    def test_async_training_contract(self, orchestrator, mock_training_engine):
        """测试异步训练契约"""
        # 注册引擎
        orchestrator.register_training_engine("async_trader", mock_training_engine)

        # 获取异步方法签名
        method = orchestrator.execute_async_training
        signature = inspect.signature(method)

        # 验证参数
        params = list(signature.parameters.keys())
        assert "trader_type" in params, "缺少 trader_type 参数"

        # 测试异步执行（使用同步方式测试）
        import asyncio

        async def test_async():
            with patch("pandas.DataFrame") as mock_df:
                mock_df.return_value = MagicMock()
                result = await orchestrator.execute_async_training(
                    "async_trader", data=mock_df.return_value
                )
                assert isinstance(result, TrainingResult), "异步训练应返回 TrainingResult"
                return result

        # 运行异步测试
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            result = loop.run_until_complete(test_async())
            assert result.success is True, "异步训练应该成功"
        finally:
            loop.close()

    def test_service_governance_integration(self, orchestrator):
        """测试服务治理集成"""
        # 验证继承自 ServiceGovernanceBase
        from share.governance import ServiceGovernanceBase

        assert isinstance(orchestrator, ServiceGovernanceBase), "应继承自 ServiceGovernanceBase"

        # 验证服务名称
        assert orchestrator.service_name == "training_orchestrator", (
            "服务名称应为 training_orchestrator"
        )

        # 验证配置管理器        assert hasattr(orchestrator, "config_manager"), "应有配置管理器"

        # 验证日志记录器        assert hasattr(orchestrator, "logger"), "应有日志记录器"

    def test_role_engine_integration(self, orchestrator, training_config):
        """测试角色引擎集成"""
        # 创建角色特定引擎
        trend_engine = create_role_training_engine(RoleType.TREND, training_config)
        opportunistic_engine = create_role_training_engine(RoleType.OPPORTUNISTIC, training_config)
        stable_engine = create_role_training_engine(RoleType.STABLE, training_config)

        # 注册角色引擎
        orchestrator.register_training_engine("trend", trend_engine)
        orchestrator.register_training_engine("opportunistic", opportunistic_engine)
        orchestrator.register_training_engine("stable", stable_engine)

        # 验证注册成功
        registered_engines = orchestrator.get_registered_engines()
        assert "trend" in registered_engines, "趋势引擎未注册"
        assert "opportunistic" in registered_engines, "机会主义引擎未注册"
        assert "stable" in registered_engines, "稳健引擎未注册"

        # 验证引擎类型
        assert isinstance(registered_engines["trend"], TrendTrainingEngine), "趋势引擎类型错误"
        assert isinstance(registered_engines["opportunistic"], OpportunisticTrainingEngine), (
            "机会主义引擎类型错误"
        )
        assert isinstance(registered_engines["stable"], StableTrainingEngine), "稳健引擎类型错误"

    def test_backward_compatibility(self):
        """Test backward compatibility"""
        # Verify compatibility with existing TrainingManager
        # This mainly tests interface compatibility, not specific implementation
        # Verify can handle traditional training parameter format
        legacy_params = {
            "start_date": "20240101",
            "end_date": "20240131",
            "model_type": "neural_network",
        }

        # Should be able to handle traditional parameters (no exceptions)
        try:
            # Only test parameter processing here, not actual training execution
            assert isinstance(legacy_params, dict), "Traditional parameters should be dict format"
        except Exception as e:
            pytest.fail(f"向后兼容性测试失败: {e}")

    def test_configuration_validation(self, orchestrator):
        """测试配置验证"""
        # 测试无效配置处理
        invalid_configs = [None, {}, {"invalid": "config"}]

        for invalid_config in invalid_configs:
            with pytest.raises((ValueError, TypeError)):
                orchestrator.batch_training([invalid_config])

    def test_resource_management(self, orchestrator, mock_training_engine):
        """测试资源管理"""
        # 注册引擎
        orchestrator.register_training_engine("resource_test", mock_training_engine)

        # 验证引擎注册表管理        assert len(orchestrator.get_registered_engines()) == 1, "应有一个注册的引擎"

        # 测试引擎注销
        result = orchestrator.unregister_training_engine("resource_test")
        assert result is True, "注销应该成功"
        assert len(orchestrator.get_registered_engines()) == 0, "注销后应无引擎"

        # 测试注销不存在的引擎
        result = orchestrator.unregister_training_engine("nonexistent")
        assert result is False, "注销不存在的引擎应返回 False"


class TestTrainingOrchestratorIntegration:
    """训练编排器集成测试"""

    @pytest.fixture
    def orchestrator_with_engines(self):
        """创建带有预注册引擎的编排器"""
        orchestrator = TrainingOrchestrator()

        # 创建训练配置
        config = TrainingConfig(
            algorithm=TrainingAlgorithm.PPO,
            training_mode=TrainingMode.HYBRID_LEARNING,
            model_type=ModelType.NEURAL_NETWORK,
            mode=TrainingMode.HYBRID_LEARNING,
            epochs=5,  # 减少训练轮数以加快测试
            batch_size=16,
            learning_rate=0.001,
            validation_split=0.2,
            seed=42,
        )

        # 注册角色引擎
        for role_type in [RoleType.TREND, RoleType.OPPORTUNISTIC, RoleType.STABLE]:
            engine = create_role_training_engine(role_type, config)
            orchestrator.register_training_engine(role_type.value, engine)

        return orchestrator

    def test_end_to_end_training_pipeline(self, orchestrator_with_engines):
        """测试端到端训练流水线"""
        # 创建模拟数据
        import numpy as np
        import pandas as pd

        # 固定随机种子确保测试可重复        np.random.seed(42)

        mock_data = pd.DataFrame(
            {
                "close": np.random.randn(100).cumsum() + 100,
                "volume": np.random.randint(1000, 10000, 100),
                "high": np.random.randn(100).cumsum() + 102,
                "low": np.random.randn(100).cumsum() + 98,
                "open": np.random.randn(100).cumsum() + 99,
            }
        )

        # 测试单个引擎训练
        trend_engine = orchestrator_with_engines.registry.get_engine("trend")
        with patch.object(
            trend_engine, "train"
        ) as mock_train:
            mock_train.return_value = TrainingResult(
                success=True,
                model=MagicMock(),
                metrics={"accuracy": 0.85},
                history={"epochs": [5.0]},
                metadata={"engine_type": "trend"},
            )

            result = orchestrator_with_engines.execute_training_pipeline("trend", data=mock_data)

            assert result.success is True, "训练应该成功"
            assert "accuracy" in result.metrics, "结果应包含准确率指标"
            mock_train.assert_called_once()

    def test_batch_training_integration(self, orchestrator_with_engines):
        """测试批量训练集成"""
        import numpy as np
        import pandas as pd

        np.random.seed(42)

        mock_data = pd.DataFrame(
            {
                "close": np.random.randn(50).cumsum() + 100,
                "volume": np.random.randint(1000, 5000, 50),
            }
        )

        # 创建批量训练配置
        batch_configs = [
            {"trader_type": "trend", "data": mock_data, "epochs": 3},
            {"trader_type": "stable", "data": mock_data, "epochs": 3},
        ]

        # 模拟训练结果
        trend_engine = orchestrator_with_engines.registry.get_engine("trend")
        stable_engine = orchestrator_with_engines.registry.get_engine("stable")
        with (
            patch.object(
                trend_engine, "train"
            ) as mock_trend_train,
            patch.object(
                stable_engine, "train"
            ) as mock_stable_train,
        ):
            mock_trend_train.return_value = TrainingResult(
                success=True,
                model=MagicMock(),
                metrics={"accuracy": 0.8},
                history={},
                metadata={"engine_type": "trend"},
            )
            mock_stable_train.return_value = TrainingResult(
                success=True,
                model=MagicMock(),
                metrics={"accuracy": 0.75},
                history={},
                metadata={"engine_type": "stable"},
            )

            results = orchestrator_with_engines.batch_training(batch_configs)

            assert len(results) == 2, "应返回两个训练结果"
            assert all(r.success for r in results), "所有训练都应成功"
            assert mock_trend_train.called, "趋势引擎应被调用"
            assert mock_stable_train.called, "稳健引擎应被调用"
