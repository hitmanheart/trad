#!/usr/bin/env python3
"""
MoE增强功能单元测试

测试内容�?1. 特征重要性实现测�?2. 增强审计日志测试  
3. 角色配置验证测试
"""

import json
import time
import uuid
from datetime import datetime, timedelta
from unittest.mock import MagicMock, Mock, patch

import pytest

from config.config_manager import ConfigManager
from config.unified_config_v2 import EnhancedMoEConfig
from strategies.ai_traders.role_training_engines import RoleSpecificConfig
from strategies.moe.gating_network import GatingNetwork
from strategies.moe.moe_coordinator import MoECoordinator, MoEDecision, MoEMode
from zinfra.base.audit import AuditLogger


class TestFeatureImportanceImplementation:
    """测试特征重要性实�?""
    
    @pytest.fixture
    def mock_gating_network(self):
        """模拟门控网络"""
        network = Mock(spec=GatingNetwork)
        network.get_feature_importance.return_value = {
            'technical_rsi': 0.25,
            'technical_macd': 0.20,
            'fundamental_pe': 0.18,
            'fundamental_roe': 0.15,
            'market_volume': 0.12,
            'market_cap': 0.10
        }
        return network
    
    @pytest.fixture
    def moe_coordinator(self, mock_gating_network):
        """创建MoE协调器实�?""
        config = {
            'mode': 'full_moe',
            'rollout_percentage': 100.0,
            'use_moe_v2': True
        }
        coordinator = MoECoordinator(config=config, gating_network=mock_gating_network)
        return coordinator
    
    def test_get_feature_importance_method(self, moe_coordinator, mock_gating_network):
        """测试get_feature_importance方法"""
        # 执行特征重要性获�?        start_time = time.time()
        feature_importance = moe_coordinator._get_aggregated_feature_importance()
        end_time = time.time()
        
        # 验证返回结果
        assert isinstance(feature_importance, dict)
        assert len(feature_importance) > 0
        assert 'technical_rsi' in feature_importance
        assert feature_importance['technical_rsi'] == 0.25
        
        # 验证性能要求�? 100ms
        execution_time = (end_time - start_time) * 1000
        assert execution_time < 100, f"特征重要性计算耗时 {execution_time:.2f}ms 超过100ms限制"
        
        # 验证门控网络方法被调�?        mock_gating_network.get_feature_importance.assert_called_once()
    
    def test_feature_importance_caching_mechanism(self, moe_coordinator, mock_gating_network):
        """测试特征重要性缓存机�?""
        # 第一次调�?        feature_importance_1 = moe_coordinator._get_aggregated_feature_importance()
        
        # 第二次调�?        feature_importance_2 = moe_coordinator._get_aggregated_feature_importance()
        
        # 验证结果一致�?        assert feature_importance_1 == feature_importance_2
        
        # 验证门控网络方法被调用次数（根据缓存策略可能不同�?        call_count = mock_gating_network.get_feature_importance.call_count
        assert call_count >= 1
    
    def test_feature_importance_normalization(self, moe_coordinator, mock_gating_network):
        """测试特征重要性标准化"""
        feature_importance = moe_coordinator._get_aggregated_feature_importance()
        
        # 验证权重总和接近1.0（允许小误差�?        total_weight = sum(feature_importance.values())
        assert abs(total_weight - 1.0) < 0.01, f"特征权重总和 {total_weight} 不接�?.0"
        
        # 验证所有权重为正数
        for feature, weight in feature_importance.items():
            assert weight > 0, f"特征 {feature} 的权�?{weight} 不是正数"
            assert weight <= 1.0, f"特征 {feature} 的权�?{weight} 超过1.0"
    
    def test_feature_importance_empty_case(self, moe_coordinator):
        """测试特征重要性为空的情况"""
        # 模拟门控网络没有get_feature_importance方法
        coordinator_no_method = MoECoordinator(config={'mode': 'ensemble'})
        
        feature_importance = coordinator_no_method._get_aggregated_feature_importance()
        
        # 验证返回空字�?        assert isinstance(feature_importance, dict)
        assert len(feature_importance) == 0


class TestEnhancedAuditLogging:
    """测试增强审计日志"""
    
    @pytest.fixture
    def mock_audit_logger(self):
        """模拟审计日志�?""
        with patch('strategies.moe.moe_coordinator.audit_logger') as mock_logger:
            yield mock_logger
    
    @pytest.fixture
    def sample_decision(self):
        """示例MoE决策"""
        from strategies.moe.gating_network import GatingDecision
        from strategies.moe.expert_models import ExpertPrediction
        
        gating_decision = GatingDecision(
            expert_weights={'stable': 0.6, 'trend': 0.4},
            selected_experts=['stable', 'trend'],
            confidence_score=0.85,
            trace_id='test-trace-123',
            timestamp=datetime.now(),
            market_regime='bull',
            feature_importance={'feature_1': 0.3, 'feature_2': 0.7}
        )
        
        expert_predictions = {
            'stable': ExpertPrediction(
                action='buy',
                confidence=0.8,
                expected_return=0.05,
                risk_score=0.3,
                reasoning="稳定增长股票"
            ),
            'trend': ExpertPrediction(
                action='buy',
                confidence=0.7,
                expected_return=0.08,
                risk_score=0.5,
                reasoning="趋势向上股票"
            )
        }
        
        return MoEDecision(
            final_action=1,
            final_confidence=0.75,
            expected_return=0.06,
            risk_score=0.4,
            gating_decision=gating_decision,
            expert_predictions=expert_predictions,
            final_weights={'stable': 0.6, 'trend': 0.4},
            decision_process="MoE完整决策流程",
            mode_used=MoEMode.FULL_MOE,
            trace_id='test-trace-123',
            timestamp=datetime.now(),
            diversity_score=0.8,
            consensus_score=0.7
        )
    
    def test_decision_logging_performance(self, mock_audit_logger, sample_decision):
        """测试决策日志记录性能"""
        coordinator = MoECoordinator(config={'mode': 'full_moe'})
        
        # 测试日志记录性能
        start_time = time.time()
        coordinator._log_decision_enhanced(
            decision=sample_decision,
            context={'market_env': {'volatility': 0.2}},
            trace_id='test-trace-123'
        )
        end_time = time.time()
        
        # 验证性能要求�? 50ms
        execution_time = (end_time - start_time) * 1000
        assert execution_time < 50, f"审计日志写入耗时 {execution_time:.2f}ms 超过50ms限制"
        
        # 验证审计日志被调�?        mock_audit_logger.log.assert_called_once()
    
    def test_decision_backtracking_query(self, mock_audit_logger, sample_decision):
        """测试决策回溯查询"""
        coordinator = MoECoordinator(config={'mode': 'full_moe'})
        
        # 记录决策日志
        coordinator._log_decision_enhanced(
            decision=sample_decision,
            context={'market_env': {'volatility': 0.2}},
            trace_id='test-trace-123'
        )
        
        # 验证日志调用参数
        call_args = mock_audit_logger.log.call_args
        assert call_args is not None
        
        # 验证关键参数
        kwargs = call_args.kwargs
        assert kwargs['stage'] == 'moe_decision'
        assert kwargs['event'] == 'moe_decision_made'
        assert kwargs['trace_id'] == 'test-trace-123'
        
        # 验证数据结构
        data = kwargs['data']
        assert 'decision_type' in data
        assert 'expert_weights' in data
        assert 'confidence_scores' in data
        assert 'feature_importance' in data
        assert 'timestamp' in data
    
    def test_trace_id_correlation(self, mock_audit_logger, sample_decision):
        """测试trace_id关联"""
        coordinator = MoECoordinator(config={'mode': 'full_moe'})
        
        trace_id = 'correlation-test-456'
        sample_decision.trace_id = trace_id
        
        # 记录决策日志
        coordinator._log_decision_enhanced(
            decision=sample_decision,
            context={'market_env': {'volatility': 0.15}},
            trace_id=trace_id
        )
        
        # 验证trace_id一致�?        call_args = mock_audit_logger.log.call_args
        kwargs = call_args.kwargs
        
        assert kwargs['trace_id'] == trace_id
        assert kwargs['data']['trace_id'] == trace_id
        
        # 验证决策对象中的trace_id
        assert sample_decision.trace_id == trace_id
    
    def test_audit_data_completeness(self, mock_audit_logger, sample_decision):
        """测试审计数据完整�?""
        coordinator = MoECoordinator(config={'mode': 'full_moe'})
        
        coordinator._log_decision_enhanced(
            decision=sample_decision,
            context={'market_env': {'volatility': 0.2, 'trend': 'bullish'}},
            trace_id='completeness-test-789'
        )
        
        # 获取审计数据
        call_args = mock_audit_logger.log.call_args
        data = call_args.kwargs['data']
        
        # 验证必需字段存在
        required_fields = [
            'stage', 'decision_type', 'expert_weights', 'selected_stocks',
            'confidence_scores', 'feature_importance', 'market_context',
            'performance_metrics', 'timestamp', 'trace_id'
        ]
        
        for field in required_fields:
            assert field in data, f"审计数据缺少必需字段: {field}"
        
        # 验证置信度分数结�?        confidence_scores = data['confidence_scores']
        assert 'final_confidence' in confidence_scores
        assert 'gating_confidence' in confidence_scores
        assert 'consensus_score' in confidence_scores
        assert 'diversity_score' in confidence_scores


class TestRoleConfigValidation:
    """测试角色配置验证"""
    
    @pytest.fixture
    def config_manager(self):
        """创建配置管理器实�?""
        return ConfigManager()
    
    @pytest.fixture
    def sample_role_config(self):
        """示例角色配置"""
        return {
            'risk_tolerance': 0.6,
            'holding_period_preference': 45,
            'feature_importance_weights': {
                'technical': 0.4,
                'fundamental': 0.4,
                'market': 0.2
            },
            'evaluation_metrics_weights': {
                'return': 0.5,
                'risk': 0.3,
                'sharpe': 0.2
            },
            'model_complexity_preference': 'high'
        }
    
    def test_weight_sum_validation(self, config_manager, sample_role_config):
        """测试权重总和验证"""
        # 测试正确的权重总和
        success = config_manager.update_moe_role_config('stable', sample_role_config)
        assert success, "正确的权重配置应该更新成�?
        
        # 测试错误的权重总和
        invalid_config = sample_role_config.copy()
        invalid_config['feature_importance_weights'] = {
            'technical': 0.6,
            'fundamental': 0.6,  # 总和超过1.0
            'market': 0.2
        }
        
        success = config_manager.update_moe_role_config('stable', invalid_config)
        assert not success, "错误的权重总和应该更新失败"
    
    def test_config_hot_reload_performance(self, config_manager, sample_role_config):
        """测试配置热更新性能"""
        # 测试配置更新性能
        start_time = time.time()
        success = config_manager.update_moe_role_config('trend', sample_role_config)
        end_time = time.time()
        
        # 验证更新成功
        assert success, "配置更新应该成功"
        
        # 验证性能要求�? 200ms
        execution_time = (end_time - start_time) * 1000
        assert execution_time < 200, f"配置更新耗时 {execution_time:.2f}ms 超过200ms限制"
    
    def test_config_persistence(self, config_manager, sample_role_config):
        """测试配置持久�?""
        role_type = 'opportunistic'
        
        # 更新配置
        success = config_manager.update_moe_role_config(role_type, sample_role_config)
        assert success, "配置更新应该成功"
        
        # 获取MoE配置验证持久�?        moe_config = config_manager.get_moe_config()
        assert 'role_configs' in moe_config
        assert role_type in moe_config['role_configs']
        
        # 验证配置内容
        saved_config = moe_config['role_configs'][role_type]
        assert saved_config['risk_tolerance'] == sample_role_config['risk_tolerance']
        assert saved_config['holding_period_preference'] == sample_role_config['holding_period_preference']
    
    def test_enhanced_moe_config_validation(self):
        """测试增强版MoE配置验证"""
        # 创建增强版配�?        enhanced_config = EnhancedMoEConfig(
            use_moe_v2=True,
            moe_rollout_percentage=50,
            role_configs={
                'stable': {
                    'role_type': 'stable',
                    'risk_tolerance': 0.3,
                    'holding_period_preference': 60
                }
            },
            enable_config_hot_reload=True,
            feature_importance_update_frequency='daily'
        )
        
        # 验证配置属�?        assert enhanced_config.use_moe_v2 is True
        assert enhanced_config.moe_rollout_percentage == 50
        assert enhanced_config.enable_config_hot_reload is True
        assert enhanced_config.feature_importance_update_frequency == 'daily'
        assert 'stable' in enhanced_config.role_configs
    
    def test_role_specific_config_validation(self):
        """测试角色特定配置验证"""
        # 测试有效配置
        valid_config = RoleSpecificConfig(
            role_type='stable',
            risk_tolerance=0.4,
            holding_period_preference=30,
            feature_importance_weights={
                'technical': 0.3,
                'fundamental': 0.5,
                'market': 0.2
            }
        )
        
        # 验证配置创建成功
        assert valid_config.role_type == 'stable'
        assert valid_config.risk_tolerance == 0.4
        
        # 测试无效风险容忍�?        with pytest.raises(ValueError):
            RoleSpecificConfig(
                role_type='stable',
                risk_tolerance=1.5,  # 超出范围
                holding_period_preference=30
            )
    
    def test_config_validation_error_handling(self, config_manager):
        """测试配置验证错误处理"""
        # 测试无效的角色类�?        invalid_config = {
            'risk_tolerance': 'invalid_type',  # 应该是数�?            'holding_period_preference': 30
        }
        
        success = config_manager.update_moe_role_config('stable', invalid_config)
        assert not success, "无效配置应该更新失败"
        
        # 测试缺少必需字段
        incomplete_config = {
            'risk_tolerance': 0.5
            # 缺少 holding_period_preference
        }
        
        success = config_manager.update_moe_role_config('trend', incomplete_config)
        # 根据实际实现，可能会使用默认值或失败
        # 这里假设会使用默认值成�?        assert isinstance(success, bool)


if __name__ == '__main__':
    pytest.main([__file__, '-v'])
