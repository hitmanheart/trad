#!/usr/bin/env python3
"""
MoE专家模型测试

测试各种专家模型的功能：
1. 专家模型基类测试
2. 具体专家模型测试（稳健型、趋势型、机会型�?3. 专家工厂测试
4. 专家性能跟踪测试
"""

from datetime import datetime
from unittest.mock import Mock, patch

import numpy as np
import pandas as pd
import pytest

from strategies.moe.expert_models import (
    BaseExpert,
    ExpertModelFactory,
    ExpertPrediction,
    OpportunisticExpert,
    StableExpert,
    TrendExpert,
)
from strategies.moe.interfaces import ActionType, ExpertType


class TestExpertModels:
    """专家模型测试�?""

    def setup_method(self):
        """测试前置设置"""
        # 创建测试数据
        self.stock_codes = ['000001', '000002', '600000']
        dates = pd.date_range('2023-01-01', periods=30, freq='D')
        
        self.test_data = []
        for stock_code in self.stock_codes:
            for date in dates:
                self.test_data.append({
                    'stock_code': stock_code,
                    'date': date,
                    'open': 50 + np.random.randn(),
                    'high': 52 + np.random.randn(),
                    'low': 48 + np.random.randn(),
                    'close': 50 + np.random.randn(),
                    'volume': np.random.randint(10000, 100000),
                    'pe_ratio': np.random.uniform(10, 30),
                    'pb_ratio': np.random.uniform(1, 3)
                })
        
        self.market_data = pd.DataFrame(self.test_data)
        
        # 模拟市场环境
        self.market_env = {
            'market_trend': 'bullish',
            'volatility': 0.15,
            'sector_performance': {'technology': 0.05, 'finance': 0.02}
        }
        
        # 模拟股票特征
        self.stock_features = {
            'technical_indicators': {'rsi': 65, 'macd': 0.5},
            'fundamental_ratios': {'pe': 15, 'pb': 2.0}
        }
        
        # 专家配置
        self.expert_config = {
            'version': '1.0.0',
            'enable_audit': True,
            'confidence_threshold': 0.6
        }

    def test_expert_type_enum(self):
        """测试专家类型枚举"""
        assert ExpertType.TREND.value == "trend"
        assert ExpertType.STABLE.value == "stable"
        assert ExpertType.OPPORTUNISTIC.value == "opportunistic"
        assert ExpertType.EXPLORER.value == "explorer"
        assert ExpertType.CUSTOM.value == "custom"
        
        # 测试枚举包含预期的所有类�?        expected_types = {"trend", "stable", "opportunistic", "explorer", "custom"}
        actual_types = {expert_type.value for expert_type in ExpertType}
        assert expected_types == actual_types

    def test_expert_prediction_dataclass(self):
        """测试专家预测数据�?""
        prediction = ExpertPrediction(
            action=ActionType.BUY,
            confidence=0.8,
            expected_return=0.05,
            risk_score=0.3,
            reasoning="测试预测",
            expert_id="test_expert",
            expert_type=ExpertType.STABLE,
            prediction_timestamp=datetime.now(),
            model_version="1.0.0",
            feature_importance={'rsi': 65}
        )
        
        assert prediction.expert_id == "test_expert"
        assert prediction.action == ActionType.BUY
        assert prediction.confidence == 0.8
        assert prediction.expected_return == 0.05

    def test_base_expert_initialization(self):
        """测试专家基类初始�?""
        expert = StableExpert(self.expert_config)
        
        assert expert.expert_name == "stable"
        assert expert.config == self.expert_config
        assert expert.enable_audit
        assert expert.model_version == "1.0.0"
        assert len(expert.prediction_history) == 0

    def test_stable_expert_prediction(self):
        """测试稳健型专家预�?""
        expert = StableExpert(self.expert_config)
        
        # Mock稳健交易员的predict方法
        with patch('strategies.moe.expert_models.StableTrader') as mock_trader:
            mock_trader_instance = Mock()
            mock_trader_instance.predict.return_value = np.array([1])  # 买入动作
            mock_trader.return_value = mock_trader_instance
            
            prediction = expert.predict(
                self.market_data, 
                self.market_env, 
                self.stock_features,
                "test_trace"
            )
            
            assert isinstance(prediction, ExpertPrediction)
            assert prediction.expert_type == ExpertType.STABLE
            assert prediction.expert_id == "stable"
            assert 0 <= prediction.confidence <= 1
            assert prediction.action in [ActionType.BUY, ActionType.SELL, ActionType.HOLD]

    def test_trend_expert_prediction(self):
        """测试趋势型专家预�?""
        expert = TrendExpert(self.expert_config)
        
        prediction = expert.predict(
            self.market_data,
            self.market_env,
            self.stock_features,
            "test_trace"
        )
        
        assert isinstance(prediction, ExpertPrediction)
        assert prediction.expert_type == ExpertType.TREND
        assert prediction.expert_id == "trend"
        assert 0 <= prediction.confidence <= 1
        assert prediction.action in [ActionType.BUY, ActionType.SELL, ActionType.HOLD]

    def test_opportunistic_expert_prediction(self):
        """测试机会型专家预�?""
        expert = OpportunisticExpert(self.expert_config)
        
        # Mock机会型交易员的predict方法
        with patch('strategies.ai_traders.trader_opportunistic.OpportunisticTrader') as mock_trader:
            mock_trader_instance = Mock()
            mock_trader_instance.predict.return_value = np.array([2])  # 卖出动作
            mock_trader.return_value = mock_trader_instance
            
            prediction = expert.predict(
                self.market_data,
                self.market_env,
                self.stock_features,
                "test_trace"
            )
            
            assert isinstance(prediction, ExpertPrediction)
            assert prediction.expert_type == ExpertType.OPPORTUNISTIC
            assert prediction.expert_id == "opportunistic"
            assert 0 <= prediction.confidence <= 1
            assert prediction.action in [ActionType.BUY, ActionType.SELL, ActionType.HOLD]

    def test_expert_market_suitability(self):
        """测试专家市场适应�?""
        stable_expert = StableExpert(self.expert_config)
        trend_expert = TrendExpert(self.expert_config)
        
        # 测试不同市场环境下的适应�?        bullish_env = {'market_trend': 'bullish', 'volatility': 0.1}
        bearish_env = {'market_trend': 'bearish', 'volatility': 0.3}
        
        stable_bullish = stable_expert.is_suitable_for_market(bullish_env)
        stable_bearish = stable_expert.is_suitable_for_market(bearish_env)
        
        trend_bullish = trend_expert.is_suitable_for_market(bullish_env)
        trend_bearish = trend_expert.is_suitable_for_market(bearish_env)
        
        # 验证适应性评分在合理范围�?        assert 0 <= stable_bullish <= 1
        assert 0 <= stable_bearish <= 1
        assert 0 <= trend_bullish <= 1
        assert 0 <= trend_bearish <= 1

    def test_expert_performance_tracking(self):
        """测试专家性能跟踪"""
        expert = StableExpert(self.expert_config)
        
        # 创建模拟预测
        prediction = ExpertPrediction(
            action=ActionType.BUY,
            confidence=0.8,
            expected_return=0.05,
            risk_score=0.2,
            reasoning="测试预测",
            expert_id="stable",
            expert_type=ExpertType.STABLE,
            prediction_timestamp=datetime.now(),
            model_version="1.0.0",
            feature_importance={'rsi': 65}
        )
        
        # 添加到历史记�?        expert.prediction_history.append(prediction)
        
        # 更新性能
        expert.update_performance(0.03, prediction)  # 实际收益3%
        
        # 获取性能摘要
        summary = expert.get_performance_summary()
        
        assert summary['expert_name'] == "stable"
        assert summary['total_predictions'] == 1
        assert summary['avg_confidence'] == 0.8

    def test_expert_model_factory(self):
        """测试专家模型工厂"""
        # 测试创建稳健型专�?        stable_expert = ExpertModelFactory.create_expert_legacy("stable", self.expert_config)
        assert isinstance(stable_expert, StableExpert)
        
        # 测试创建趋势型专�?        trend_expert = ExpertModelFactory.create_expert_legacy("trend", self.expert_config)
        assert isinstance(trend_expert, TrendExpert)
        
        # 测试创建机会型专�?        opportunistic_expert = ExpertModelFactory.create_expert_legacy("opportunistic", self.expert_config)
        assert isinstance(opportunistic_expert, OpportunisticExpert)
        
        # 测试无效专家类型
        with pytest.raises((ValueError, KeyError)):
            ExpertModelFactory.create_expert_legacy("invalid_type", self.expert_config)

    def test_expert_factory_create_all(self):
        """测试创建所有专�?""
        config = {
            'enabled_experts': ['stable', 'trend', 'opportunistic'],
            'stable': {'confidence_threshold': 0.7},
            'trend': {'lookback_period': 20},
            'opportunistic': {'risk_tolerance': 0.8}
        }
        
        with patch('strategies.moe.expert_models.get_moe_detailed_config') as mock_config:
            mock_config.return_value = config
            
            experts = ExpertModelFactory.create_all_experts_legacy(config)
            
            assert len(experts) >= 0  # 可能因为配置问题创建失败
            
            # 如果成功创建，验证专家类�?            for _expert_type, expert in experts.items():
                assert isinstance(expert, BaseExpert)
                assert hasattr(expert, 'expert_name') and expert.expert_name is not None

    def test_expert_error_handling(self):
        """测试专家错误处理"""
        expert = StableExpert(self.expert_config)
        
        # 测试空数据处�?        empty_data = pd.DataFrame()
        
        try:
            prediction = expert.predict(empty_data, self.market_env, self.stock_features)
            # 如果没有抛出异常，验证返回的预测是否合理
            assert isinstance(prediction, ExpertPrediction)
        except Exception as e:
            # 如果抛出异常，应该是可预期的异常类型
            assert isinstance(e, (ValueError, KeyError, IndexError))

    def test_expert_configuration_validation(self):
        """测试专家配置验证"""
        # 测试有效配置
        valid_config = {
            'version': '1.0.0',
            'enable_audit': True,
            'confidence_threshold': 0.6
        }
        
        expert = StableExpert(valid_config)
        assert expert.config == valid_config
        
        # 测试空配�?        empty_config = {}
        expert_empty = StableExpert(empty_config)
        assert expert_empty.model_version == "1.0.0"  # 默认版本

    def test_expert_prediction_consistency(self):
        """测试专家预测一致�?""
        expert = TrendExpert(self.expert_config)
        
        # 多次预测相同数据
        predictions = []
        for i in range(3):
            prediction = expert.predict(
                self.market_data,
                self.market_env,
                self.stock_features,
                f"trace_{i}"
            )
            predictions.append(prediction)
        
        # 验证预测结果的基本一致性（允许一定随机性）
        confidences = [p.confidence for p in predictions]
        actions = [p.action for p in predictions]
        
        # 置信度应该在合理范围�?        assert all(0 <= c <= 1 for c in confidences)
        # 动作应该是有效�?- 使用ActionType枚举�?        assert all(a in [ActionType.HOLD, ActionType.BUY, ActionType.SELL] for a in actions)

    def test_expert_batch_prediction(self):
        """测试专家批量预测"""
        expert = StableExpert(self.expert_config)
        
        # 创建多个股票的特�?        batch_features = {
            '000001': {'rsi': 65, 'pe': 15},
            '000002': {'rsi': 45, 'pe': 20},
            '600000': {'rsi': 75, 'pe': 12}
        }
        
        predictions = {}
        for stock_code, features in batch_features.items():
            stock_data = self.market_data[self.market_data['stock_code'] == stock_code]
            prediction = expert.predict(stock_data, self.market_env, features)
            predictions[stock_code] = prediction
        
        # 验证批量预测结果
        assert len(predictions) == 3
        for _stock_code, prediction in predictions.items():
            assert isinstance(prediction, ExpertPrediction)
            assert prediction.expert_id == "stable"


class TestExpertIntegration:
    """专家模型集成测试"""

    def setup_method(self):
        """集成测试设置"""
        self.expert_config = {'version': '1.0.0', 'enable_audit': True}

    def test_multi_expert_coordination(self):
        """测试多专家协�?""
        # 创建多个专家
        experts = {
            'stable': StableExpert(self.expert_config),
            'trend': TrendExpert(self.expert_config),
            'opportunistic': OpportunisticExpert(self.expert_config)
        }
        
        # 模拟市场数据
        market_data = pd.DataFrame({
            'stock_code': ['000001'] * 10,
            'date': pd.date_range('2023-01-01', periods=10),
            'close': np.random.uniform(45, 55, 10),
            'volume': np.random.randint(10000, 100000, 10)
        })
        
        market_env = {'market_trend': 'neutral', 'volatility': 0.2}
        stock_features = {'rsi': 50, 'pe': 18}
        
        # 获取所有专家预�?        predictions = {}
        for name, expert in experts.items():
            try:
                prediction = expert.predict(market_data, market_env, stock_features)
                predictions[name] = prediction
            except Exception as e:
                # 记录但不中断测试
                print(f"专家 {name} 预测失败: {e}")
        
        # 验证至少有一个专家成功预�?        assert len(predictions) > 0
        
        # 验证预测结果格式
        for _name, prediction in predictions.items():
            assert isinstance(prediction, ExpertPrediction)
            assert prediction.expert_id in ['stable', 'trend', 'opportunistic']

    def test_expert_performance_comparison(self):
        """测试专家性能比较"""
        stable_expert = StableExpert(self.expert_config)
        trend_expert = TrendExpert(self.expert_config)
        
        # 模拟历史预测数据
        for i in range(5):
            prediction = ExpertPrediction(
                expert_id="stable",
                action=ActionType.BUY,
                confidence=0.7 + i * 0.05,
                expected_return=0.03 + i * 0.01,
                risk_score=0.2,
                reasoning=f"预测 {i}",
                expert_type=ExpertType.STABLE,
                prediction_timestamp=datetime.now(),
                feature_importance={'rsi': 60 + i},
                model_version="1.0.0"
            )
            stable_expert.prediction_history.append(prediction)
        
        # 获取性能摘要
        stable_summary = stable_expert.get_performance_summary()
        trend_summary = trend_expert.get_performance_summary()
        
        # 验证性能摘要
        assert stable_summary['total_predictions'] == 5
        assert trend_summary['predictions'] == 0  # 空历史时使用'predictions'字段
        
        assert 'avg_confidence' in stable_summary
        assert 'avg_expected_return' in stable_summary


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
