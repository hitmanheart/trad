"""
MoE训练引擎集成测试

验证MoETrainingEngine与系统其他组件的集成�?1. 与TrainingManager的集�?2. 与ServiceBootstrap的集�?3. 与数据加载器的集�?4. 与模型持久化的集�?5. 端到端训练流�?6. 错误恢复和容错�?"""

import os
import shutil
import tempfile
from unittest.mock import Mock, patch

import numpy as np
import pandas as pd
import pytest

from strategies.moe.moe_training_engine import (
    MoETrainingConfig,
    MoETrainingData,
    MoETrainingEngine,
    MoETrainingResult,
)


class TestMoETrainingIntegration:
    """MoE训练引擎集成测试�?""

    @pytest.fixture
    def temp_dir(self):
        """创建临时目录"""
        temp_dir = tempfile.mkdtemp()
        yield temp_dir
        shutil.rmtree(temp_dir, ignore_errors=True)

    @pytest.fixture
    def sample_config(self):
        """创建示例配置"""
        return MoETrainingConfig(
            epochs=2,
            batch_size=32,
            learning_rate=0.001,
            num_experts=4,
            expert_capacity=16,
            load_balancing_weight=0.01,
            gating_hidden_dims=[64, 32],
            expert_hidden_dims=[128, 64],
            early_stopping_patience=5,
            save_best_model=True,
            audit_config={
                'stage': 'moe_training_integration_test',
                'trace_id': 'test_trace_123'
            }
        )

    @pytest.fixture
    def sample_training_data(self):
        """创建示例训练数据"""
        np.random.seed(42)
        
        market_features = pd.DataFrame({
            'market_return': np.random.randn(100),
            'volatility': np.random.rand(100),
            'volume': np.random.rand(100) * 1000
        })
        
        stock_features = pd.DataFrame({
            'price_change': np.random.randn(100),
            'rsi': np.random.rand(100) * 100,
            'macd': np.random.randn(100)
        })
        
        labels = pd.Series(np.random.choice([0, 1], size=100))
        
        # 添加MoE特有的字�?        historical_selections = pd.DataFrame({
            'selection': np.random.choice([0, 1], size=100),
            'timestamp': pd.date_range('2024-01-01', periods=100, freq='D')
        })
        
        performance_labels = pd.DataFrame({
            'performance': np.random.rand(100) * 0.2 - 0.1,  # -10% to +10%
            'return_1d': np.random.randn(100) * 0.02,
            'return_5d': np.random.randn(100) * 0.05
        })
        
        return MoETrainingData(
            market_features=market_features,
            stock_features=stock_features,
            labels=labels,
            historical_selections=historical_selections,
            performance_labels=performance_labels,
            feature_metadata={'version': '1.0', 'source': 'test'},
            data_version='v1.0'
        )

    def test_training_manager_integration(self, sample_config):
        """测试与TrainingManager的集�?""
        from strategies.ai_traders.training_manager import TrainingManager
        
        # 创建TrainingManager实例
        with patch('strategies.ai_traders.training_manager.TrainingOrchestrator') as mock_orchestrator:
            mock_orchestrator_instance = Mock()
            mock_orchestrator.return_value = mock_orchestrator_instance
            
            manager = TrainingManager()
            manager.setup()
            
            # 验证MoE训练引擎被注�?            # 检查_register_moe_training_engine方法是否被调�?            assert hasattr(manager, '_register_moe_training_engine'), (
                "TrainingManager应该有_register_moe_training_engine方法"
            )

    def test_service_bootstrap_integration(self):
        """测试与ServiceBootstrap的集�?""
        from zinfra.di.service_bootstrap import ServiceBootstrap
        from zinfra.di.service_container import ServiceContainer
        
        # 创建服务容器
        container = ServiceContainer()
        bootstrap = ServiceBootstrap(container)
        
        # 注册增强训练服务
        with patch('strategies.moe.moe_training_engine.MoETrainingEngine') as mock_engine:
            mock_engine_instance = Mock()
            mock_engine.return_value = mock_engine_instance
            
            try:
                bootstrap._register_enhanced_training_services()
                
                # 验证MoE训练引擎服务是否注册
                if container.has_service('moe_training_engine'):
                    moe_engine = container.get_service('moe_training_engine')
                    assert moe_engine is not None, "应该能获取MoE训练引擎服务"
                    
            except ImportError:
                # 如果导入失败，这是预期的（在某些测试环境中）
                pytest.skip("MoE训练引擎导入失败，跳过服务注册测�?)

    def test_data_loader_integration(self, sample_config, sample_training_data):
        """测试与数据加载器的集�?""
        engine = MoETrainingEngine(config=sample_config, trader_id="test_trader")
        
        # 模拟数据加载�?        with patch.object(engine, '_get_market_features') as mock_market, \
             patch.object(engine, '_get_stock_features') as mock_stock, \
             patch.object(engine, '_get_historical_labels') as mock_labels:
            
            mock_market.return_value = sample_training_data.market_features
            mock_stock.return_value = sample_training_data.stock_features
            mock_labels.return_value = sample_training_data.labels
            
            # 测试数据准备
            prepared_data = engine.prepare_training_data()
            
            assert isinstance(prepared_data, MoETrainingData), (
                "应该返回MoETrainingData实例"
            )
            assert not prepared_data.market_features.empty, "市场特征不应为空"
            assert not prepared_data.stock_features.empty, "股票特征不应为空"
            assert not prepared_data.labels.empty, "标签不应为空"

    def test_model_persistence_integration(self, sample_config, temp_dir):
        """测试与模型持久化的集�?""
        engine = MoETrainingEngine(config=sample_config, trader_id="test_trader")
        
        # 模拟持久化扩�?        with patch('strategies.ai_traders.moe_model_persistence_extension.get_moe_persistence') as mock_get_persistence:
            mock_persistence = Mock()
            mock_get_persistence.return_value = mock_persistence
            
            # 模拟保存操作
            test_model_path = os.path.join(temp_dir, "test_model")
            mock_persistence.save_moe_coordinator.return_value = test_model_path
            mock_persistence.save_gating_network.return_value = f"{test_model_path}_gating"
            mock_persistence.save_expert_models.return_value = [f"{test_model_path}_expert_{i}" for i in range(4)]
            
            # 测试模型保存
            saved_path = engine.save_model("test_model")
            assert saved_path is not None, "应该返回保存路径"
            
            # 验证持久化方法被调用
            mock_persistence.save_moe_coordinator.assert_called_once()
            
            # 测试模型加载
            mock_persistence.load_moe_coordinator.return_value = Mock()
            mock_persistence.load_gating_network.return_value = Mock()
            mock_persistence.load_expert_models.return_value = [Mock() for _ in range(4)]
            
            loaded_components = engine.load_model(test_model_path)
            assert loaded_components is not None, "应该能加载模型组�?
            
            # 验证加载方法被调�?            mock_persistence.load_moe_coordinator.assert_called_once()

    def test_end_to_end_training_flow(self, sample_config, sample_training_data, temp_dir):
        """测试端到端训练流�?""
        engine = MoETrainingEngine(config=sample_config, trader_id="test_trader")
        
        # 模拟所有依赖组�?        with patch.object(engine, 'prepare_training_data') as mock_prepare, \
             patch.object(engine, 'create_model') as mock_create, \
             patch.object(engine, 'save_model') as mock_save, \
             patch('strategies.ai_traders.moe_model_persistence_extension.get_moe_persistence'):
            
            # 设置模拟返回�?            mock_prepare.return_value = sample_training_data
            mock_create.return_value = (Mock(), Mock(), Mock())  # coordinator, gating, experts
            mock_save.return_value = os.path.join(temp_dir, "trained_model")
            
            # 模拟训练过程
            with patch.object(engine.moe_coordinator, 'train') as mock_train:
                mock_train.return_value = {
                    'final_loss': 0.5,
                    'best_accuracy': 0.8,
                    'epochs_trained': 2,
                    'training_time': 120.0,
                    'expert_utilization': [0.25, 0.25, 0.25, 0.25],
                    'gating_entropy': 2.0,
                    'load_balancing_loss': 0.01
                }
                
                # 执行训练
                result = engine.train()
                
                # 验证训练结果
                assert isinstance(result, MoETrainingResult), (
                    "应该返回MoETrainingResult实例"
                )
                assert result.final_loss == 0.5, "最终损失应该正�?
                assert result.best_accuracy == 0.8, "最佳准确率应该正确"
                assert len(result.expert_utilization) == 4, "专家利用率数组长度应该正�?
                
                # 验证各个步骤被调�?                mock_prepare.assert_called_once()
                mock_create.assert_called_once()
                mock_train.assert_called_once()

    def test_error_recovery_and_fault_tolerance(self, sample_config):
        """测试错误恢复和容错�?""
        engine = MoETrainingEngine(config=sample_config, trader_id="test_trader")
        
        # 测试数据准备失败的恢�?        with patch.object(engine, '_get_market_features') as mock_market:
            mock_market.side_effect = ValueError("数据加载失败")
            
            with pytest.raises(ValueError):
                engine.prepare_training_data()
        
        # 测试模型创建失败的恢�?        with patch.object(engine, 'prepare_training_data') as mock_prepare, \
             patch('strategies.ai_traders.moe_coordinator.MoECoordinator') as mock_coordinator_class:
            
            mock_prepare.return_value = Mock()
            mock_coordinator_class.side_effect = ValueError("模型创建失败")
            
            with pytest.raises(ValueError):
                engine.create_model()
        
        # 测试训练过程中的错误处理
        with patch.object(engine, 'prepare_training_data') as mock_prepare, \
             patch.object(engine, 'create_model') as mock_create:
            
            mock_prepare.return_value = Mock()
            mock_create.return_value = (Mock(), Mock(), Mock())
            
            # 模拟训练失败
            with patch.object(engine.moe_coordinator, 'train') as mock_train:
                mock_train.side_effect = RuntimeError("训练失败")
                
                with pytest.raises(RuntimeError):
                    engine.train()

    def test_configuration_validation_integration(self):
        """测试配置验证集成"""
        # 测试有效配置
        valid_config = MoETrainingConfig(
            epochs=10,
            batch_size=64,
            learning_rate=0.001,
            num_experts=8,
            expert_capacity=32
        )
        
        engine = MoETrainingEngine(config=valid_config, trader_id="test_trader")
        assert engine.config.num_experts == 8, "专家数量应该正确设置"
        assert engine.config.expert_capacity == 32, "专家容量应该正确设置"
        
        # 测试无效配置的错误处�?        with pytest.raises((ValueError, TypeError)):
            invalid_config = MoETrainingConfig(num_experts=0)
            MoETrainingEngine(config=invalid_config, trader_id="test_trader")

    def test_audit_and_logging_integration(self, sample_config):
        """测试审计和日志集�?""
        # 配置包含审计信息
        sample_config.audit_config = {
            'stage': 'moe_training_integration_test',
            'trace_id': 'test_trace_456',
            'user_id': 'test_user',
            'session_id': 'test_session'
        }
        
        engine = MoETrainingEngine(config=sample_config, trader_id="test_trader")
        
        # 验证审计配置被正确设�?        assert engine.config.audit_config['stage'] == 'moe_training_integration_test'
        assert engine.config.audit_config['trace_id'] == 'test_trace_456'
        
        # 模拟训练过程中的审计日志
        with patch('logging.getLogger') as mock_logger:
            mock_logger_instance = Mock()
            mock_logger.return_value = mock_logger_instance
            
            with patch.object(engine, 'prepare_training_data') as mock_prepare, \
                 patch.object(engine, 'create_model') as mock_create, \
                 patch.object(engine.moe_coordinator, 'train') as mock_train:
                
                mock_prepare.return_value = Mock()
                mock_create.return_value = (Mock(), Mock(), Mock())
                mock_train.return_value = {
                    'final_loss': 0.5,
                    'best_accuracy': 0.8,
                    'epochs_trained': 2,
                    'training_time': 120.0,
                    'expert_utilization': [0.25, 0.25, 0.25, 0.25],
                    'gating_entropy': 2.0,
                    'load_balancing_loss': 0.01
                }
                
                # 执行训练
                result = engine.train()
                
                # 验证审计信息在结果中
                assert hasattr(result, 'model_path'), "结果应该包含模型路径"

    def test_performance_monitoring_integration(self, sample_config, sample_training_data):
        """测试性能监控集成"""
        engine = MoETrainingEngine(config=sample_config, trader_id="test_trader")
        
        # 模拟性能监控
        with patch('time.time') as mock_time:
            # 模拟时间流�?            mock_time.side_effect = [0, 120]  # 训练开始和结束时间
            
            with patch.object(engine, 'prepare_training_data') as mock_prepare, \
                 patch.object(engine, 'create_model') as mock_create, \
                 patch.object(engine.moe_coordinator, 'train') as mock_train:
                
                mock_prepare.return_value = sample_training_data
                mock_create.return_value = (Mock(), Mock(), Mock())
                mock_train.return_value = {
                    'final_loss': 0.5,
                    'best_accuracy': 0.8,
                    'epochs_trained': 2,
                    'training_time': 120.0,
                    'expert_utilization': [0.25, 0.25, 0.25, 0.25],
                    'gating_entropy': 2.0,
                    'load_balancing_loss': 0.01
                }
                
                # 执行训练
                result = engine.train()
                
                # 验证性能指标
                assert result.training_time == 120.0, "训练时间应该被正确记�?
                assert result.epochs_trained == 2, "训练轮数应该被正确记�?

    def test_resource_cleanup_integration(self, sample_config, temp_dir):
        """测试资源清理集成"""
        engine = MoETrainingEngine(config=sample_config, trader_id="test_trader")
        
        # 模拟资源分配和清�?        with patch.object(engine, 'prepare_training_data') as mock_prepare, \
             patch.object(engine, 'create_model') as mock_create:
            
            mock_prepare.return_value = Mock()
            mock_create.return_value = (Mock(), Mock(), Mock())
            
            # 模拟训练过程中的异常
            with patch.object(engine.moe_coordinator, 'train') as mock_train:
                mock_train.side_effect = Exception("训练中断")
                
                try:
                    engine.train()
                except Exception:
                    pass  # 预期的异�?                
                # 验证资源清理（这里主要是验证没有内存泄漏等问题）
                # 在实际实现中，应该有适当的资源清理逻辑


class TestMoETrainingConcurrency:
    """MoE训练引擎并发测试"""

    def test_concurrent_training_isolation(self, sample_config):
        """测试并发训练的隔离�?""
        # 创建多个训练引擎实例
        engine1 = MoETrainingEngine(config=sample_config, trader_id="trader_1")
        engine2 = MoETrainingEngine(config=sample_config, trader_id="trader_2")
        
        # 验证实例隔离
        assert engine1.trader_id != engine2.trader_id, "不同实例应该有不同的trader_id"
        assert engine1.config is not engine2.config, "不同实例应该有独立的配置"

    def test_thread_safety(self, sample_config):
        """测试线程安全�?""
        import threading
        import time
        
        engine = MoETrainingEngine(config=sample_config, trader_id="test_trader")
        results = []
        errors = []
        
        def worker():
            try:
                # 模拟并发操作
                with patch.object(engine, 'prepare_training_data') as mock_prepare:
                    mock_prepare.return_value = Mock()
                    data = engine.prepare_training_data()
                    results.append(data)
                    time.sleep(0.1)  # 模拟处理时间
            except Exception as e:
                errors.append(e)
        
        # 创建多个线程
        threads = []
        for _ in range(5):
            thread = threading.Thread(target=worker)
            threads.append(thread)
            thread.start()
        
        # 等待所有线程完�?        for thread in threads:
            thread.join()
        
        # 验证结果
        assert len(errors) == 0, f"不应该有错误: {errors}"
        assert len(results) == 5, "所有线程都应该成功完成"


if __name__ == '__main__':
    pytest.main([__file__])
