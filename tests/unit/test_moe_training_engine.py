"""
MoE训练引擎单元测试

测试MoETrainingEngine的核心功能：
1. 引擎初始化和配置验证
2. 模型创建和组件集�?3. 训练数据准备和处�?4. 训练流程和状态管�?5. 模型持久化和加载
6. 异常处理和错误恢�?"""

import unittest
from unittest.mock import Mock, patch

import numpy as np
import pandas as pd

from strategies.moe.moe_training_engine import (
    MoETrainingConfig,
    MoETrainingData,
    MoETrainingEngine,
    MoETrainingResult,
)


class TestMoETrainingEngine(unittest.TestCase):
    """MoE训练引擎单元测试�?""

    def setUp(self):
        """测试前置设置"""
        self.config = MoETrainingConfig(
            # 基础训练配置
            epochs=10,
            batch_size=32,
            learning_rate=0.001,
            validation_split=0.2,
            early_stopping_patience=5,
            
            # MoE特有配置
            num_experts=4,
            expert_capacity=16,
            load_balancing_weight=0.01,
            router_z_loss_weight=0.001,
            
            # 门控网络配置
            gating_hidden_dims=[64, 32],
            gating_dropout=0.1,
            
            # 专家模型配置
            expert_hidden_dims=[128, 64, 32],
            expert_dropout=0.2,
            
            # 学习率调�?            lr_scheduler_type="cosine",
            lr_warmup_steps=100,
            
            # 损失权重
            prediction_loss_weight=1.0,
            auxiliary_loss_weight=0.1,
            
            # 正则�?            weight_decay=0.01,
            gradient_clip_norm=1.0,
            
            # 早停和保�?            save_best_model=True,
            model_save_path="test_models/moe",
            
            # 审计配置
            stage="test_moe_training",
            enable_audit=True
        )
        
        self.trader_id = "test_moe_trader"
        self.engine = MoETrainingEngine(config=self.config, trader_id=self.trader_id)

    def test_initialization(self):
        """测试引擎初始�?""
        # 验证基本属�?        self.assertEqual(self.engine.config, self.config)
        self.assertEqual(self.engine.trader_id, self.trader_id)
        
        # 验证组件初始�?        self.assertIsNotNone(self.engine.gating_network)
        self.assertIsNotNone(self.engine.expert_models)
        self.assertIsNotNone(self.engine.moe_coordinator)
        
        # 验证专家模型数量
        self.assertEqual(len(self.engine.expert_models), self.config.num_experts)

    def test_config_validation(self):
        """测试配置验证"""
        # 测试有效配置
        valid_config = MoETrainingConfig(
            epochs=50,
            batch_size=64,
            num_experts=8,
            expert_capacity=32
        )
        engine = MoETrainingEngine(config=valid_config, trader_id="test")
        self.assertIsNotNone(engine)
        
        # 测试无效配置 - 专家数量�?
        with self.assertRaises(ValueError):
            invalid_config = MoETrainingConfig(
                epochs=50,
                batch_size=64,
                num_experts=0,
                expert_capacity=32
            )
            MoETrainingEngine(config=invalid_config, trader_id="test")

    @patch.object(MoETrainingEngine, '_get_stock_features')
    @patch.object(MoETrainingEngine, '_get_market_features')
    def test_prepare_training_data(self, mock_market_features, mock_stock_features):
        """测试训练数据准备"""
        # 模拟数据
        mock_market_features.return_value = pd.DataFrame({
            'market_return': np.random.randn(100),
            'volatility': np.random.rand(100),
            'volume': np.random.rand(100) * 1000000
        })
        
        mock_stock_features.return_value = pd.DataFrame({
            'symbol': ['000001.SZ'] * 100,
            'return': np.random.randn(100),
            'volume': np.random.rand(100) * 1000000,
            'pe_ratio': np.random.rand(100) * 50
        })
        
        # 准备训练数据
        training_data = self.engine.prepare_training_data()
        
        # 验证数据结构
        self.assertIsInstance(training_data, MoETrainingData)
        self.assertIsNotNone(training_data.market_features)
        self.assertIsNotNone(training_data.stock_features)
        self.assertIsNotNone(training_data.labels)
        
        # 验证数据形状
        self.assertGreater(len(training_data.market_features), 0)
        self.assertGreater(len(training_data.stock_features), 0)

    @patch('strategies.moe.moe_training_engine.MoECoordinator')
    def test_create_model(self, mock_coordinator_class):
        """测试模型创建"""
        # 模拟MoE协调�?        mock_coordinator = Mock()
        mock_coordinator_class.return_value = mock_coordinator
        
        # 创建模型
        model = self.engine.create_model()
        
        # 验证模型创建
        self.assertIsNotNone(model)
        mock_coordinator_class.assert_called_once()

    @patch('strategies.moe.moe_training_engine.MoETrainingEngine.prepare_training_data')
    @patch('strategies.moe.moe_training_engine.MoETrainingEngine.create_model')
    def test_train_basic_flow(self, mock_create_model, mock_prepare_data):
        """测试基本训练流程"""
        # 模拟训练数据 - 增加更多行数据以避免维度问题
        mock_training_data = MoETrainingData(
            market_features=pd.DataFrame({
                'feature1': [1, 2, 3, 4, 5, 6, 7, 8, 9, 10],
                'feature2': [1.1, 2.1, 3.1, 4.1, 5.1, 6.1, 7.1, 8.1, 9.1, 10.1]
            }),
            stock_features=pd.DataFrame({
                'feature3': [4, 5, 6, 7, 8, 9, 10, 11, 12, 13],
                'feature4': [4.1, 5.1, 6.1, 7.1, 8.1, 9.1, 10.1, 11.1, 12.1, 13.1]
            }),
            labels=pd.Series([0, 1, 0, 1, 0, 1, 0, 1, 0, 1])
        )
        mock_prepare_data.return_value = mock_training_data
        
        # 模拟模型
        mock_model = Mock()
        mock_model.train.return_value = {
            'loss': 0.5,
            'accuracy': 0.8,
            'epochs_trained': 10
        }
        mock_create_model.return_value = mock_model
        
        # 执行训练
        mock_training_df = pd.DataFrame({'feature': [1, 2, 3], 'target': [0, 1, 0]})
        result = self.engine.train(training_data=mock_training_df)
        
        # 验证训练结果
        self.assertIsInstance(result, MoETrainingResult)
        self.assertIsNotNone(result.model_path)
        self.assertGreater(result.final_loss, 0)
        self.assertGreater(result.best_accuracy, 0)

    def test_save_model_integration(self):
        """测试模型保存集成"""
        # 保存模型
        model_path = self.engine.save_model("test_model")
        
        # 验证保存结果
        self.assertEqual(model_path, "test_model")

    def test_load_model_integration(self):
        """测试模型加载集成"""
        # 加载模型
        success = self.engine.load_model("test_model_path")
        
        # 验证加载结果
        self.assertTrue(success)

    def test_error_handling(self):
        """测试错误处理"""
        # 测试训练数据准备失败
        with patch.object(self.engine, '_get_market_features') as mock_market:
            mock_market.side_effect = ValueError("数据获取失败")
            
            with self.assertRaises(ValueError):
                self.engine.prepare_training_data()
        
        # 测试无效输入的异常处�?        # 由于train方法有异常捕获，我们测试一个会导致内部错误的情�?        with patch.object(self.engine, '_prepare_data_loaders') as mock_prepare:
            mock_prepare.side_effect = ValueError("数据加载失败")
            
            mock_training_df = pd.DataFrame({'feature': [1, 2, 3], 'target': [0, 1, 0]})
            result = self.engine.train(training_data=mock_training_df)
            
            # 验证返回的是失败结果
            self.assertFalse(result.success)
            self.assertIn("数据加载失败", result.error_message)

    def test_config_properties(self):
        """测试配置属性访�?""
        # 验证MoE特有配置
        self.assertEqual(self.engine.config.num_experts, 4)
        self.assertEqual(self.engine.config.expert_capacity, 16)
        self.assertEqual(self.engine.config.load_balancing_weight, 0.01)
        
        # 验证门控网络配置
        self.assertEqual(self.engine.config.gating_hidden_dims, [64, 32])
        self.assertEqual(self.engine.config.gating_dropout, 0.1)
        
        # 验证专家模型配置
        self.assertEqual(self.engine.config.expert_hidden_dims, [128, 64, 32])
        self.assertEqual(self.engine.config.expert_dropout, 0.2)

    def test_training_state_management(self):
        """测试训练状态管�?""
        # 初始状�?        self.assertFalse(hasattr(self.engine, '_is_training'))
        
        # 模拟训练过程中的状�?        with patch.object(self.engine, 'prepare_training_data') as mock_prepare:
            with patch.object(self.engine, 'create_model') as mock_create:
                mock_prepare.return_value = Mock()
                mock_model = Mock()
                mock_model.train.return_value = {'loss': 0.5}
                mock_create.return_value = mock_model
                
                # 执行训练
                mock_training_df = pd.DataFrame({'feature': [1, 2, 3], 'target': [0, 1, 0]})
                result = self.engine.train(training_data=mock_training_df)
                
                # 验证训练完成
                self.assertIsInstance(result, MoETrainingResult)

    def tearDown(self):
        """测试后置清理"""
        # 清理测试数据
        pass


class TestMoETrainingConfig(unittest.TestCase):
    """MoE训练配置测试�?""

    def test_default_config(self):
        """测试默认配置"""
        config = MoETrainingConfig()
        
        # 验证默认�?        self.assertEqual(config.epochs, 100)
        self.assertEqual(config.batch_size, 256)
        self.assertEqual(config.num_experts, 8)
        self.assertEqual(config.expert_capacity, 32)

    def test_config_validation(self):
        """测试配置验证"""
        # 测试有效配置
        config = MoETrainingConfig(
            epochs=50,
            num_experts=4,
            expert_capacity=16
        )
        self.assertEqual(config.epochs, 50)
        self.assertEqual(config.num_experts, 4)

    def test_config_serialization(self):
        """测试配置序列�?""
        config = MoETrainingConfig(
            epochs=50,
            num_experts=4,
            gating_hidden_dims=[128, 64]
        )
        
        # 验证配置可以转换为字�?        config_dict = config.__dict__
        self.assertIn('epochs', config_dict)
        self.assertIn('num_experts', config_dict)
        self.assertIn('gating_hidden_dims', config_dict)


class TestMoETrainingData(unittest.TestCase):
    """MoE训练数据测试�?""

    def test_data_structure(self):
        """测试数据结构"""
        market_features = pd.DataFrame({'feature1': [1, 2, 3]})
        stock_features = pd.DataFrame({'feature2': [4, 5, 6]})
        labels = pd.Series([0, 1, 0])
        
        training_data = MoETrainingData(
            market_features=market_features,
            stock_features=stock_features,
            labels=labels
        )
        
        # 验证数据结构
        self.assertIsInstance(training_data.market_features, pd.DataFrame)
        self.assertIsInstance(training_data.stock_features, pd.DataFrame)
        self.assertIsInstance(training_data.labels, pd.Series)
        
        # 验证数据内容
        pd.testing.assert_frame_equal(training_data.market_features, market_features)
        pd.testing.assert_frame_equal(training_data.stock_features, stock_features)
        pd.testing.assert_series_equal(training_data.labels, labels)


if __name__ == '__main__':
    unittest.main()
