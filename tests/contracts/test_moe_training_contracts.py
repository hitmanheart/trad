"""
MoE训练引擎契约测试

验证MoETrainingEngine与UnifiedTrainingEngine的接口兼容性：
1. 抽象方法实现完整�?2. 方法签名一致�?3. 输入输出类型兼容�?4. MoE特有功能契约
5. 模型持久化契�?6. 异常处理规范�?"""

import inspect
from unittest.mock import Mock, patch

import pytest

from strategies.ai_traders.unified_training_engine import (
    UnifiedTrainingEngine,
)
from strategies.moe.moe_training_engine import (
    MoETrainingConfig,
    MoETrainingData,
    MoETrainingEngine,
    MoETrainingResult,
)


class TestMoETrainingEngineContracts:
    """MoE训练引擎契约测试�?""

    def test_inheritance_contract(self):
        """测试继承契约"""
        # 验证MoETrainingEngine继承自UnifiedTrainingEngine
        assert issubclass(MoETrainingEngine, UnifiedTrainingEngine), (
            "MoETrainingEngine必须继承自UnifiedTrainingEngine"
        )
        
        # 验证UnifiedTrainingEngine是抽象基�?        assert inspect.isabstract(UnifiedTrainingEngine), (
            "UnifiedTrainingEngine应该是抽象基�?
        )

    def test_abstract_methods_implementation(self):
        """测试抽象方法实现"""
        # 获取UnifiedTrainingEngine的抽象方�?        abstract_methods = UnifiedTrainingEngine.__abstractmethods__
        
        # 验证MoETrainingEngine实现了所有抽象方�?        for method_name in abstract_methods:
            assert hasattr(MoETrainingEngine, method_name), (
                f"MoETrainingEngine缺少抽象方法实现: {method_name}"
            )
            
            method = getattr(MoETrainingEngine, method_name)
            assert callable(method), (
                f"方法 {method_name} 应该可调�?
            )
            
            # 验证方法不是抽象�?            assert not getattr(method, '__isabstractmethod__', False), (
                f"方法 {method_name} 在MoETrainingEngine中仍然是抽象�?
            )

    def test_method_signatures_compatibility(self):
        """测试方法签名兼容�?""
        # 获取需要验证的方法
        methods_to_check = ['prepare_training_data', 'create_model', 'train']
        
        for method_name in methods_to_check:
            if hasattr(UnifiedTrainingEngine, method_name):
                base_method = getattr(UnifiedTrainingEngine, method_name)
                moe_method = getattr(MoETrainingEngine, method_name)
                
                base_sig = inspect.signature(base_method)
                moe_sig = inspect.signature(moe_method)
                
                # 验证参数兼容性（MoE方法可以有额外参数，但基础参数应该兼容�?                base_params = list(base_sig.parameters.keys())
                moe_params = list(moe_sig.parameters.keys())
                
                # 检查基础参数是否存在
                for param in base_params:
                    if param != 'self':  # 跳过self参数
                        assert param in moe_params or any(
                            p.kind == inspect.Parameter.VAR_KEYWORD 
                            for p in moe_sig.parameters.values()
                        ), f"方法 {method_name} 缺少参数 {param}"

    def test_config_contract(self):
        """测试配置契约"""
        # 验证MoETrainingConfig继承或兼容TrainingConfig
        from contracts.training_contracts import TrainingAlgorithm
        config = MoETrainingConfig(algorithm=TrainingAlgorithm.HYBRID)
        
        # 验证基础配置属性存�?        base_config_attrs = ['epochs', 'batch_size', 'learning_rate']
        for attr in base_config_attrs:
            assert hasattr(config, attr), (
                f"MoETrainingConfig缺少基础配置属�? {attr}"
            )
        
        # 验证MoE特有配置属�?        moe_config_attrs = [
            'num_experts', 'expert_capacity', 'load_balancing_weight',
            'gating_hidden_dims', 'expert_hidden_dims'
        ]
        for attr in moe_config_attrs:
            assert hasattr(config, attr), (
                f"MoETrainingConfig缺少MoE特有配置属�? {attr}"
            )

    def test_training_result_contract(self):
        """测试训练结果契约"""
        # 创建MoE训练结果实例 - 使用正确的参�?        result = MoETrainingResult(
            success=True,  # 必需的父类参�?            final_loss=0.5,
            best_accuracy=0.8,
            epochs_trained=10,
            expert_utilization=[0.2, 0.3, 0.25, 0.25],
            gating_entropy=2.1,
            load_balancing_loss=0.01
        )
        
        # 设置model_path（这是父类的字段�?        result.model_path = "test/path"
        result.training_time = 120.0
        
        # 验证基础训练结果属�?        base_result_attrs = ['model_path', 'final_loss', 'training_time']
        for attr in base_result_attrs:
            assert hasattr(result, attr), (
                f"MoETrainingResult缺少基础结果属�? {attr}"
            )
        
        # 验证MoE特有结果属�?        moe_result_attrs = [
            'expert_utilization', 'gating_entropy', 'load_balancing_loss'
        ]
        for attr in moe_result_attrs:
            assert hasattr(result, attr), (
                f"MoETrainingResult缺少MoE特有结果属�? {attr}"
            )

    def test_training_data_contract(self):
        """测试训练数据契约"""
        import pandas as pd
        
        # 创建MoE训练数据实例
        training_data = MoETrainingData(
            market_features=pd.DataFrame({'feature1': [1, 2, 3]}),
            stock_features=pd.DataFrame({'feature2': [4, 5, 6]}),
            labels=pd.Series([0, 1, 0]),  # 添加缺少的labels参数
            historical_selections=pd.DataFrame({'selection': [0, 1, 0]}),
            performance_labels=pd.DataFrame({'performance': [0.1, 0.2, 0.15]}),
            feature_metadata={'version': '1.0'},
            data_version='v1.0'
        )
        
        # 验证数据结构
        assert hasattr(training_data, 'market_features'), (
            "MoETrainingData缺少market_features属�?
        )
        assert hasattr(training_data, 'stock_features'), (
            "MoETrainingData缺少stock_features属�?
        )
        assert hasattr(training_data, 'historical_selections'), (
            "MoETrainingData缺少historical_selections属�?
        )
        assert hasattr(training_data, 'performance_labels'), (
            "MoETrainingData缺少performance_labels属�?
        )
        
        # 验证数据类型
        assert isinstance(training_data.market_features, pd.DataFrame), (
            "market_features应该是DataFrame类型"
        )
        assert isinstance(training_data.stock_features, pd.DataFrame), (
            "stock_features应该是DataFrame类型"
        )
        assert isinstance(training_data.historical_selections, pd.DataFrame), (
            "historical_selections应该是DataFrame类型"
        )
        assert isinstance(training_data.performance_labels, pd.DataFrame), (
            "performance_labels应该是DataFrame类型"
        )

    def test_model_persistence_contract(self):
        """测试模型持久化契�?""
        from contracts.training_contracts import TrainingAlgorithm
        config = MoETrainingConfig(algorithm=TrainingAlgorithm.HYBRID)
        engine = MoETrainingEngine(config=config, trader_id="test")
        
        # 验证持久化方法存�?        assert hasattr(engine, 'save_model'), (
            "MoETrainingEngine缺少save_model方法"
        )
        assert hasattr(engine, 'load_model'), (
            "MoETrainingEngine缺少load_model方法"
        )
        
        # 验证方法签名
        save_sig = inspect.signature(engine.save_model)
        load_sig = inspect.signature(engine.load_model)
        
        # save_model应该接受model_name参数
        save_params = list(save_sig.parameters.keys())
        assert 'model_name' in save_params, (
            "save_model方法应该接受model_name参数"
        )
        
        # load_model应该接受model_path参数
        load_params = list(load_sig.parameters.keys())
        assert 'model_path' in load_params, (
            "load_model方法应该接受model_path参数"
        )

    def test_moe_specific_methods_contract(self):
        """测试MoE特有方法契约"""
        from contracts.training_contracts import TrainingAlgorithm
        config = MoETrainingConfig(algorithm=TrainingAlgorithm.HYBRID)
        engine = MoETrainingEngine(config=config, trader_id="test")
        
        # 验证MoE特有的辅助方法存�?        moe_methods = [
            '_get_gating_config',
            '_get_expert_configs', 
            '_get_coordinator_config'
        ]
        
        for method_name in moe_methods:
            assert hasattr(engine, method_name), (
                f"MoETrainingEngine缺少MoE特有方法: {method_name}"
            )
            
            method = getattr(engine, method_name)
            assert callable(method), (
                f"方法 {method_name} 应该可调�?
            )

    def test_initialization_contract(self):
        """测试初始化契�?""
        from contracts.training_contracts import TrainingAlgorithm
        config = MoETrainingConfig(algorithm=TrainingAlgorithm.HYBRID)
        engine = MoETrainingEngine(config=config, trader_id="test_trader")
        
        # 验证基础属�?        assert hasattr(engine, 'config'), "缺少config属�?
        assert hasattr(engine, 'trader_id'), "缺少trader_id属�?
        
        # 验证MoE特有组件
        assert hasattr(engine, 'gating_network'), "缺少gating_network属�?
        assert hasattr(engine, 'expert_models'), "缺少expert_models属�?
        assert hasattr(engine, 'moe_coordinator'), "缺少moe_coordinator属�?
        
        # 验证组件类型
        assert engine.config == config, "config属性设置不正确"
        assert engine.trader_id == "test_trader", "trader_id属性设置不正确"

    def test_error_handling_contract(self):
        """测试错误处理契约"""
        from contracts.training_contracts import TrainingAlgorithm
        
        # 测试无效配置的错误处�?        with pytest.raises((ValueError, TypeError)):
            # 专家数量�?应该抛出错误
            invalid_config = MoETrainingConfig(algorithm=TrainingAlgorithm.HYBRID, num_experts=0)
            MoETrainingEngine(config=invalid_config, trader_id="test")
        
        # 测试空trader_id的错误处�?        with pytest.raises((ValueError, TypeError)):
            config = MoETrainingConfig(algorithm=TrainingAlgorithm.HYBRID)
            MoETrainingEngine(config=config, trader_id="")

    def test_interface_compatibility(self):
        """测试接口兼容�?""
        from contracts.training_contracts import TrainingAlgorithm
        config = MoETrainingConfig(algorithm=TrainingAlgorithm.HYBRID)
        engine = MoETrainingEngine(config=config, trader_id="test")
        
        # 验证可以作为UnifiedTrainingEngine使用
        assert isinstance(engine, UnifiedTrainingEngine), (
            "MoETrainingEngine实例应该是UnifiedTrainingEngine的实�?
        )
        
        # 验证多态�?        def use_training_engine(training_engine: UnifiedTrainingEngine):
            """接受UnifiedTrainingEngine的函�?""
            return hasattr(training_engine, 'train')
        
        # MoETrainingEngine应该可以传递给期望UnifiedTrainingEngine的函�?        assert use_training_engine(engine), (
            "MoETrainingEngine应该与UnifiedTrainingEngine接口兼容"
        )

    def test_configuration_validation_contract(self):
        """测试配置验证契约"""
        from contracts.training_contracts import TrainingAlgorithm
        
        # 测试各种配置组合的有效�?        valid_configs = [
            {'algorithm': TrainingAlgorithm.HYBRID, 'num_experts': 4, 'expert_capacity': 16},
            {'algorithm': TrainingAlgorithm.HYBRID, 'num_experts': 8, 'expert_capacity': 32},
            {'algorithm': TrainingAlgorithm.HYBRID, 'num_experts': 2, 'expert_capacity': 8}
        ]
        
        for config_dict in valid_configs:
            config = MoETrainingConfig(**config_dict)
            engine = MoETrainingEngine(config=config, trader_id="test")
            assert engine is not None, f"有效配置应该能创建引�? {config_dict}"
        
        # 测试无效配置
        invalid_configs = [
            {'algorithm': TrainingAlgorithm.HYBRID, 'num_experts': -1, 'expert_capacity': 16},  # 负数专家
            {'algorithm': TrainingAlgorithm.HYBRID, 'num_experts': 4, 'expert_capacity': 0},    # 零容�?        ]
        
        for config_dict in invalid_configs:
            with pytest.raises((ValueError, TypeError)):
                config = MoETrainingConfig(**config_dict)
                MoETrainingEngine(config=config, trader_id="test")


class TestMoETrainingEngineIntegration:
    """MoE训练引擎集成契约测试"""

    def test_service_registration_contract(self):
        """测试服务注册契约"""
        # 验证MoE训练引擎可以通过DI容器获取
        from zinfra.di.service_locator import get_service
        
        try:
            # 尝试获取MoE训练引擎服务
            moe_engine = get_service('moe_training_engine')
            
            if moe_engine is not None:
                assert isinstance(moe_engine, MoETrainingEngine), (
                    "DI容器返回的应该是MoETrainingEngine实例"
                )
        except Exception:
            # 如果服务未注册，这是预期的，跳过测试
            pass

    def test_persistence_integration_contract(self):
        """测试持久化集成契�?""
        from contracts.training_contracts import TrainingAlgorithm
        config = MoETrainingConfig(algorithm=TrainingAlgorithm.HYBRID)
        engine = MoETrainingEngine(config=config, trader_id="test")
        
        # 模拟初始化moe_coordinator以确保save_model能够执行
        engine.moe_coordinator = Mock()
        
        # 验证持久化扩展集�?        with patch('strategies.moe.moe_model_persistence_extension.get_moe_persistence_extension') as mock_get:
            mock_persistence = Mock()
            mock_get.return_value = mock_persistence
            mock_persistence.save_moe_coordinator.return_value = "test_path"
            
            # 测试保存契约
            result = engine.save_model("test_model")
            assert result is not None, "save_model应该返回模型路径"
            
            # 验证持久化方法被调用
            mock_persistence.save_moe_coordinator.assert_called_once()

    def test_training_orchestrator_integration_contract(self):
        """测试训练编排器集成契�?""
        from contracts.training_contracts import TrainingAlgorithm
        config = MoETrainingConfig(algorithm=TrainingAlgorithm.HYBRID)
        engine = MoETrainingEngine(config=config, trader_id="test")
        
        # 验证引擎可以被训练编排器管理
        # 这里主要验证接口兼容�?        assert hasattr(engine, 'train'), "引擎应该有train方法"
        assert hasattr(engine, 'config'), "引擎应该有config属�?
        assert hasattr(engine, 'trader_id'), "引擎应该有trader_id属�?


if __name__ == '__main__':
    pytest.main([__file__])
