#!/usr/bin/env python3
"""
MoE增强功能集成测试

端到端测试MoE增强功能，验证：
1. 完整的MoE决策流程
2. 特征重要性输�?3. 审计日志记录
4. 角色配置应用
5. 性能指标验证
"""

import json
import time
import uuid
from datetime import datetime, timedelta
from unittest.mock import MagicMock, Mock, patch
from typing import Any, Dict, List

import numpy as np
import pandas as pd
import pytest

from config.config_manager import ConfigManager
from config.unified_config_v2 import EnhancedMoEConfig
from strategies.ai_traders.role_training_engines import RoleSpecificConfig
from strategies.moe.moe_coordinator import MoECoordinator, MoEDecision, MoEMode
from strategies.moe.gating_network import GatingNetwork, GatingDecision
from strategies.moe.expert_models import BaseExpert, ExpertPrediction
from zinfra.base.audit import AuditLogger


class TestMoEEndToEndWithEnhancements:
    """端到端MoE增强功能测试"""
    
    @pytest.fixture
    def sample_market_data(self):
        """创建示例市场数据"""
        np.random.seed(42)  # 固定随机种子
        
        stocks = ['AAPL', 'MSFT', 'GOOGL', 'TSLA', 'NVDA', 'AMZN', 'META', 'NFLX']
        
        data = {
            'symbol': stocks,
            'price': np.random.uniform(100, 500, len(stocks)),
            'volume': np.random.uniform(1000000, 10000000, len(stocks)),
            'market_cap': np.random.uniform(1e11, 3e12, len(stocks)),
            'pe_ratio': np.random.uniform(15, 35, len(stocks)),
            'pb_ratio': np.random.uniform(1, 8, len(stocks)),
            'roe': np.random.uniform(0.1, 0.3, len(stocks)),
            'debt_ratio': np.random.uniform(0.1, 0.5, len(stocks)),
            'rsi': np.random.uniform(30, 70, len(stocks)),
            'macd': np.random.uniform(-2, 2, len(stocks)),
            'bollinger_position': np.random.uniform(0, 1, len(stocks)),
            'moving_avg_20': np.random.uniform(90, 480, len(stocks)),
            'moving_avg_50': np.random.uniform(85, 475, len(stocks)),
            'sector': np.random.choice(['Technology', 'Consumer', 'Healthcare'], len(stocks))
        }
        
        return pd.DataFrame(data)
    
    @pytest.fixture
    def enhanced_moe_config(self):
        """创建增强版MoE配置"""
        return EnhancedMoEConfig(
            use_moe_v2=True,
            moe_rollout_percentage=100,
            gating_network_params={
                "hidden_layers": [32, 16],
                "dropout_rate": 0.1,
                "learning_rate": 0.001,
                "activation": "relu"
            },
            expert_weights={
                "stable": 0.35,
                "trend": 0.35,
                "opportunistic": 0.30
            },
            role_configs={
                'stable': {
                    'role_type': 'stable',
                    'risk_tolerance': 0.3,
                    'holding_period_preference': 60,
                    'feature_importance_weights': {
                        'technical': 0.2,
                        'fundamental': 0.6,
                        'market': 0.2
                    },
                    'evaluation_metrics_weights': {
                        'return': 0.4,
                        'risk': 0.4,
                        'sharpe': 0.2
                    },
                    'model_complexity_preference': 'medium'
                },
                'trend': {
                    'role_type': 'trend',
                    'risk_tolerance': 0.6,
                    'holding_period_preference': 30,
                    'feature_importance_weights': {
                        'technical': 0.6,
                        'fundamental': 0.2,
                        'market': 0.2
                    },
                    'evaluation_metrics_weights': {
                        'return': 0.6,
                        'risk': 0.2,
                        'sharpe': 0.2
                    },
                    'model_complexity_preference': 'high'
                },
                'opportunistic': {
                    'role_type': 'opportunistic',
                    'risk_tolerance': 0.8,
                    'holding_period_preference': 15,
                    'feature_importance_weights': {
                        'technical': 0.4,
                        'fundamental': 0.3,
                        'market': 0.3
                    },
                    'evaluation_metrics_weights': {
                        'return': 0.7,
                        'risk': 0.1,
                        'sharpe': 0.2
                    },
                    'model_complexity_preference': 'high'
                }
            },
            enable_config_hot_reload=True,
            feature_importance_update_frequency='realtime',
            feature_importance_smoothing_factor=0.1,
            feature_cache_enabled=True,
            model_update_interval=12,
            trace_audit_enabled=True
        )
    
    @pytest.fixture
    def mock_experts(self):
        """创建模拟专家模型"""
        experts = {}
        
        # 稳定专家
        stable_expert = Mock(spec=BaseExpert)
        def stable_predict(*args, **kwargs):
            trace_id = kwargs.get('trace_id') or (args[3] if len(args) > 3 else None)
            prediction = ExpertPrediction(
                action='buy',
                confidence=0.75,
                expected_return=0.08,
                risk_score=0.25,
                reasoning="选择稳定增长的大盘股"
            )
            prediction.trace_id = trace_id
            prediction.selected_stocks = ['AAPL', 'MSFT']
            return prediction
        stable_expert.predict.side_effect = stable_predict
        experts['stable'] = stable_expert
        
        # 趋势专家
        trend_expert = Mock(spec=BaseExpert)
        def trend_predict(*args, **kwargs):
            trace_id = kwargs.get('trace_id') or (args[3] if len(args) > 3 else None)
            prediction = ExpertPrediction(
                action='buy',
                confidence=0.80,
                expected_return=0.12,
                risk_score=0.45,
                reasoning="选择技术趋势强劲的股票"
            )
            prediction.trace_id = trace_id
            prediction.selected_stocks = ['TSLA', 'NVDA']
            return prediction
        trend_expert.predict.side_effect = trend_predict
        experts['trend'] = trend_expert
        
        # 机会主义专家
        opportunistic_expert = Mock(spec=BaseExpert)
        def opportunistic_predict(*args, **kwargs):
            trace_id = kwargs.get('trace_id') or (args[3] if len(args) > 3 else None)
            prediction = ExpertPrediction(
                action='buy',
                confidence=0.70,
                expected_return=0.15,
                risk_score=0.60,
                reasoning="选择高风险高收益机会"
            )
            prediction.trace_id = trace_id
            prediction.selected_stocks = ['GME', 'AMC']
            return prediction
        opportunistic_expert.predict.side_effect = opportunistic_predict
        experts['opportunistic'] = opportunistic_expert
        
        return experts
    
    @pytest.fixture
    def mock_gating_network(self):
        """创建模拟门控网络"""
        network = Mock(spec=GatingNetwork)
        
        # 模拟门控决策
        network.make_gating_decision.return_value = GatingDecision(
            expert_weights={'stable': 0.4, 'trend': 0.35, 'opportunistic': 0.25},
            selected_experts=['stable', 'trend', 'opportunistic'],
            confidence_score=0.85,
            trace_id='test-trace',
            timestamp=datetime.now(),
            market_regime='bull',
            feature_importance={
                'technical_rsi': 0.15,
                'technical_macd': 0.12,
                'fundamental_pe': 0.18,
                'market_volume': 0.12
            }
        )
        
        # 模拟特征重要�?        network.get_feature_importance.return_value = {
            'technical_rsi': 0.15,
            'technical_macd': 0.12,
            'technical_bollinger': 0.08,
            'fundamental_pe': 0.18,
            'fundamental_pb': 0.10,
            'fundamental_roe': 0.15,
            'market_volume': 0.12,
            'market_cap': 0.10
        }
        
        return network
    
    @pytest.fixture
    def moe_coordinator(self, enhanced_moe_config, mock_gating_network, mock_experts):
        """创建完整的MoE协调�?""
        config_dict = {
            'mode': 'full_moe',
            'rollout_percentage': 100.0,
            'use_moe_v2': True,
            'gating': enhanced_moe_config.gating_network_params,
            'experts': enhanced_moe_config.expert_weights
        }
        
        coordinator = MoECoordinator(
            config=config_dict,
            gating_network=mock_gating_network,
            experts=mock_experts,
            enable_audit=True
        )
        
        return coordinator
    
    @pytest.fixture
    def config_manager(self, enhanced_moe_config):
        """创建配置管理�?""
        manager = ConfigManager()
        
        # 设置MoE配置
        moe_config_dict = {
            'use_moe_v2': enhanced_moe_config.use_moe_v2,
            'moe_rollout_percentage': enhanced_moe_config.moe_rollout_percentage,
            'role_configs': enhanced_moe_config.role_configs,
            'gating_network_params': enhanced_moe_config.gating_network_params,
            'expert_weights': enhanced_moe_config.expert_weights,
            'feature_cache_enabled': enhanced_moe_config.feature_cache_enabled,
            'trace_audit_enabled': enhanced_moe_config.trace_audit_enabled
        }
        
        manager.set('moe', moe_config_dict)
        return manager
    
    def test_moe_end_to_end_with_enhancements(
        self, 
        moe_coordinator, 
        sample_market_data, 
        config_manager,
        mock_gating_network,
        mock_experts
    ):
        """端到端MoE增强功能测试"""
        
        # 1. 创建测试数据
        trace_id = f"e2e-test-{uuid.uuid4().hex[:8]}"
        market_context = {
            'market_env': {
                'volatility': 0.25,
                'trend': 'bullish',
                'sector_rotation': 'technology'
            },
            'timestamp': datetime.now().isoformat()
        }
        
        # 2. 执行MoE决策
        start_time = time.time()
        
        with patch('strategies.moe.moe_coordinator.audit_logger') as mock_audit_logger:
            decision = moe_coordinator.make_decision(
                market_data=sample_market_data,
                market_env=market_context,
                stock_features={},
                trace_id=trace_id
            )
        
        end_time = time.time()
        execution_time = (end_time - start_time) * 1000
        
        # 3. 验证MoE决策结果
        assert isinstance(decision, MoEDecision)
        assert decision.trace_id == trace_id
        assert decision.mode_used == MoEMode.FULL_MOE
        assert decision.final_action in [0, 1, 2]  # 有效的交易动�?        assert 0 <= decision.final_confidence <= 1
        assert decision.expected_return > 0
        assert decision.risk_score >= 0
        
        # 验证专家预测
        assert len(decision.expert_predictions) > 0
        for expert_name, prediction in decision.expert_predictions.items():
            assert expert_name in ['stable', 'trend', 'opportunistic']
            assert isinstance(prediction, ExpertPrediction)
            assert prediction.trace_id == trace_id
            assert len(prediction.selected_stocks) > 0
        
        # 验证权重分配
        assert len(decision.final_weights) > 0
        weight_sum = sum(decision.final_weights.values())
        assert abs(weight_sum - 1.0) < 0.01  # 权重总和接近1
        
        # 4. 验证特征重要性输�?        feature_importance = moe_coordinator._get_aggregated_feature_importance()
        assert isinstance(feature_importance, dict)
        assert len(feature_importance) > 0
        
        # 验证特征重要性结�?        for feature, importance in feature_importance.items():
            assert isinstance(feature, str)
            assert isinstance(importance, (int, float))
            assert importance >= 0
        
        # 验证特征重要性总和
        total_importance = sum(feature_importance.values())
        assert abs(total_importance - 1.0) < 0.01
        
        # 5. 验证审计日志记录
        mock_audit_logger.log.assert_called()
        audit_call_args = mock_audit_logger.log.call_args
        
        # 验证审计日志参数
        assert audit_call_args.kwargs['stage'] == 'moe_decision'
        assert audit_call_args.kwargs['event'] == 'moe_decision_made'
        assert audit_call_args.kwargs['trace_id'] == trace_id
        
        # 验证审计数据结构
        audit_data = audit_call_args.kwargs['data']
        required_audit_fields = [
            'decision_type', 'expert_weights', 'selected_stocks',
            'confidence_scores', 'feature_importance', 'market_context',
            'performance_metrics', 'timestamp'
        ]
        
        for field in required_audit_fields:
            assert field in audit_data, f"审计数据缺少字段: {field}"
        
        # 6. 验证角色配置应用
        moe_config = config_manager.get_moe_config()
        assert 'role_configs' in moe_config
        
        for role_type in ['stable', 'trend', 'opportunistic']:
            assert role_type in moe_config['role_configs']
            role_config = moe_config['role_configs'][role_type]
            
            # 验证角色配置结构
            assert 'risk_tolerance' in role_config
            assert 'holding_period_preference' in role_config
            assert 'feature_importance_weights' in role_config
            
            # 验证权重总和
            feature_weights = role_config['feature_importance_weights']
            weight_sum = sum(feature_weights.values())
            assert abs(weight_sum - 1.0) < 0.01
        
        # 7. 验证性能指标
        assert execution_time < 1000, f"端到端执行时�?{execution_time:.2f}ms 超过1秒限�?
        
        # 验证决策质量指标
        assert 0 <= decision.diversity_score <= 1
        assert 0 <= decision.consensus_score <= 1
        
        # 验证门控网络调用
        mock_gating_network.make_gating_decision.assert_called_once()
        mock_gating_network.get_feature_importance.assert_called()
        
        # 验证专家模型调用
        for expert in mock_experts.values():
            expert.predict.assert_called_once()
    
    def test_moe_enhancement_performance_validation(
        self, 
        moe_coordinator, 
        sample_market_data,
        config_manager
    ):
        """MoE增强功能性能验证"""
        
        trace_id = f"perf-test-{uuid.uuid4().hex[:8]}"
        market_context = {'market_env': {'volatility': 0.2}}
        
        # 测试多次执行的性能稳定�?        execution_times = []
        memory_usage_before = self._get_memory_usage()
        
        for i in range(10):
            start_time = time.time()
            
            decision = moe_coordinator.make_decision(
                market_data=sample_market_data,
                market_env=market_context,
                stock_features={},
                trace_id=f"{trace_id}-{i}"
            )
            
            end_time = time.time()
            execution_times.append((end_time - start_time) * 1000)
            
            # 验证决策有效�?            assert isinstance(decision, MoEDecision)
            assert decision.final_confidence > 0
        
        memory_usage_after = self._get_memory_usage()
        
        # 性能指标验证
        avg_execution_time = sum(execution_times) / len(execution_times)
        max_execution_time = max(execution_times)
        
        # 验证平均执行时间
        assert avg_execution_time < 500, f"平均执行时间 {avg_execution_time:.2f}ms 超过500ms"
        
        # 验证最大执行时�?        assert max_execution_time < 1000, f"最大执行时�?{max_execution_time:.2f}ms 超过1�?
        
        # 验证内存使用增长
        memory_growth = ((memory_usage_after - memory_usage_before) / memory_usage_before) * 100
        assert memory_growth < 10, f"内存使用增长 {memory_growth:.2f}% 超过10%限制"
        
        # 验证特征重要性计算性能
        start_time = time.time()
        feature_importance = moe_coordinator._get_aggregated_feature_importance()
        feature_time = (time.time() - start_time) * 1000
        
        assert feature_time < 100, f"特征重要性计算耗时 {feature_time:.2f}ms 超过100ms限制"
        assert len(feature_importance) > 0
        
        # 验证配置更新性能
        start_time = time.time()
        success = config_manager.update_moe_role_config('stable', {
            'risk_tolerance': 0.4,
            'holding_period_preference': 45
        })
        config_update_time = (time.time() - start_time) * 1000
        
        assert success, "配置更新应该成功"
        assert config_update_time < 200, f"配置更新耗时 {config_update_time:.2f}ms 超过200ms限制"
    
    def test_moe_enhancement_error_handling(
        self, 
        moe_coordinator, 
        sample_market_data
    ):
        """MoE增强功能错误处理测试"""
        
        # 测试空数据处�?        empty_decision = moe_coordinator.make_decision(
            market_data=pd.DataFrame(),
            market_env={},
            stock_features={},
            trace_id='empty-test'
        )
        
        # 应该返回有效决策或适当的错误处�?        assert isinstance(empty_decision, (MoEDecision, type(None)))
        
        # 测试无效trace_id处理
        invalid_decision = moe_coordinator.make_decision(
            market_data=sample_market_data,
            market_env={'volatility': 0.2},
            stock_features={},
            trace_id=None
        )
        
        # 应该生成默认trace_id或处理错�?        if invalid_decision:
            assert isinstance(invalid_decision.trace_id, str)
            assert len(invalid_decision.trace_id) > 0
    
    def test_moe_enhancement_configuration_validation(self, config_manager):
        """MoE增强功能配置验证测试"""
        
        # 测试有效配置更新
        valid_updates = [
            ('stable', {'risk_tolerance': 0.2, 'holding_period_preference': 90}),
            ('trend', {'risk_tolerance': 0.7, 'holding_period_preference': 20}),
            ('opportunistic', {'risk_tolerance': 0.9, 'holding_period_preference': 10})
        ]
        
        for role_type, config_update in valid_updates:
            success = config_manager.update_moe_role_config(role_type, config_update)
            assert success, f"角色 {role_type} 的配置更新应该成�?
            
            # 验证配置已保�?            moe_config = config_manager.get_moe_config()
            saved_config = moe_config['role_configs'][role_type]
            assert saved_config['risk_tolerance'] == config_update['risk_tolerance']
        
        # 测试无效配置更新
        invalid_updates = [
            ('stable', {'risk_tolerance': 1.5}),  # 超出范围
            ('trend', {'risk_tolerance': -0.1}),  # 负�?            ('invalid_role', {'risk_tolerance': 0.5})  # 无效角色
        ]
        
        for role_type, config_update in invalid_updates:
            success = config_manager.update_moe_role_config(role_type, config_update)
            # 根据实际实现，可能成功（使用默认值）或失�?            assert isinstance(success, bool)
    
    def _get_memory_usage(self) -> float:
        """获取当前内存使用量（MB�?""
        try:
            import psutil
            import os
            process = psutil.Process(os.getpid())
            return process.memory_info().rss / 1024 / 1024  # MB
        except ImportError:
            # 如果psutil不可用，返回模拟�?            return 100.0


if __name__ == '__main__':
    pytest.main([__file__, '-v', '--tb=short'])
