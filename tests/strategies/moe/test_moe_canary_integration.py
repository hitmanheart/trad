"""MoE灰度发布集成测试

验证MoECanaryPolicy与feature_flags.json配置的协同工作，
以及三阶段灰度发布流程和智能决策机制�?"""

import unittest
from unittest.mock import patch

import pandas as pd
import pytest

from zservices.governance.moe_canary_policy import MoECanaryPolicy


class TestMoECanaryIntegration:
    """MoE灰度发布集成测试"""
    
    @pytest.fixture
    def mock_feature_flags_config(self):
        """模拟feature_flags.json配置"""
        return {
            "moe_selector": {
                "canary_config": {
                    "stages": {
                        "alpha": {
                            "traffic_percentage": 5,
                            "duration_hours": 24,
                            "success_criteria": {
                                "min_accuracy": 0.75,
                                "max_response_time_ms": 500,
                                "max_error_rate": 0.05
                            }
                        },
                        "beta": {
                            "traffic_percentage": 20,
                            "duration_hours": 48,
                            "success_criteria": {
                                "min_accuracy": 0.78,
                                "max_response_time_ms": 400,
                                "max_error_rate": 0.03
                            }
                        },
                        "gamma": {
                            "traffic_percentage": 50,
                            "duration_hours": 72,
                            "success_criteria": {
                                "min_accuracy": 0.80,
                                "max_response_time_ms": 350,
                                "max_error_rate": 0.02
                            }
                        }
                    },
                    "decision_config": {
                        "min_sample_size": 100,
                        "min_evaluation_hours": 12,
                        "rollback_threshold": 0.15
                    },
                    "monitoring": {
                        "metrics": ["accuracy", "response_time", "error_rate", "expert_consensus"],
                        "alert_thresholds": {
                            "accuracy_drop": 0.1,
                            "response_time_spike": 2.0,
                            "error_rate_spike": 0.1
                        }
                    }
                }
            }
        }
    
    @pytest.fixture
    def canary_policy(self, mock_feature_flags_config):
        """创建MoE灰度策略实例"""
        with patch('zservices.governance.moe_canary_policy.get_feature_flag') as mock_get_flag:
            mock_get_flag.return_value = mock_feature_flags_config['moe_selector']['canary_config']
            return MoECanaryPolicy()
    
    @pytest.fixture
    def sample_champion_performance(self):
        """冠军策略性能数据"""
        return pd.DataFrame({
            'timestamp': pd.date_range('2024-01-01', periods=100, freq='H'),
            'accuracy': [0.75 + i * 0.001 for i in range(100)],
            'response_time_ms': [300 + i * 2 for i in range(100)],
            'error_rate': [0.02 - i * 0.0001 for i in range(100)],
            'selected_stocks': [['AAPL', 'GOOGL', 'MSFT'] for _ in range(100)]
        })
    
    @pytest.fixture
    def sample_challenger_performance(self):
        """MoE挑战者性能数据"""
        return pd.DataFrame({
            'timestamp': pd.date_range('2024-01-01', periods=100, freq='H'),
            'accuracy': [0.78 + i * 0.001 for i in range(100)],
            'response_time_ms': [280 + i * 1.5 for i in range(100)],
            'error_rate': [0.015 - i * 0.00005 for i in range(100)],
            'selected_stocks': [['AAPL', 'GOOGL', 'MSFT', 'TSLA'] for _ in range(100)]
        })
    
    def test_canary_policy_initialization(self, canary_policy):
        """测试灰度策略初始�?""
        assert canary_policy is not None
        assert len(canary_policy.stages) == 3
        assert 'alpha' in canary_policy.stages
        assert 'beta' in canary_policy.stages
        assert 'gamma' in canary_policy.stages
        
        # 验证阶段配置
        alpha_config = canary_policy.stages['alpha']
        assert alpha_config['traffic_percentage'] == 5
        assert alpha_config['success_criteria']['min_accuracy'] == 0.75
    
    def test_stage_promotion_logic(self, canary_policy):
        """测试阶段推进逻辑"""
        # Alpha阶段成功指标
        alpha_metrics = {
            'sample_size': 150,
            'accuracy': 0.76,
            'response_time_ms': 450,
            'error_rate': 0.04
        }
        
        # 应该推进到Beta阶段
        assert canary_policy.should_promote_stage('alpha', alpha_metrics) is True
        
        # Beta阶段失败指标
        beta_metrics = {
            'sample_size': 200,
            'accuracy': 0.70,  # 低于要求�?.78
            'response_time_ms': 350,
            'error_rate': 0.02
        }
        
        # 不应该推进到Gamma阶段
        assert canary_policy.should_promote_stage('beta', beta_metrics) is False
    
    def test_moe_coordinator_with_canary(self, canary_policy, sample_champion_performance, sample_challenger_performance):
        """测试MoE协调器与灰度发布的集�?""
        # 测试评估逻辑
        evaluation = canary_policy.evaluate(
            champion_performance=sample_champion_performance,
            challenger_performance=sample_challenger_performance
        )
        
        # 验证评估结果
        assert 'stock_selection_accuracy' in evaluation
        assert 'system_response_time' in evaluation
        assert 'expert_consensus_score' in evaluation
        assert 'error_rate' in evaluation
        assert 'overall_score' in evaluation
        
        # 验证决策逻辑
        decision = canary_policy.decide(evaluation)
        assert decision in ['PROMOTE', 'ROLLBACK', 'MAINTAIN']
    
    def test_traffic_routing_by_trace_id(self, canary_policy):
        """测试基于trace_id的流量路�?""
        # 测试不同trace_id的路由结�?        test_cases = [
            ("trace-001", "alpha"),
            ("trace-002", "beta"),
            ("trace-003", "gamma"),
        ]
        
        for trace_id, stage in test_cases:
            should_route = canary_policy.should_route_to_canary(trace_id, stage)
            
            # 验证路由逻辑（基于哈希的一致性路由）
            hash_value = hash(trace_id) % 100
            stage_config = canary_policy.stages[stage]
            expected_route = hash_value < stage_config['traffic_percentage']
            
            assert should_route == expected_route
    
    def test_metrics_aggregation_for_decision(self, canary_policy):
        """测试指标聚合用于决策"""
        # 模拟一系列指标数据
        test_metrics = {
            'sample_size': 200,
            'accuracy': 0.85,
            'response_time_ms': 200,
            'error_rate': 0.01
        }
        
        # 测试推进决策
        should_promote = canary_policy.should_promote_stage('alpha', test_metrics)
        assert isinstance(should_promote, bool)
        
        # 测试回滚决策
        should_rollback = canary_policy.should_rollback('alpha', test_metrics)
        assert isinstance(should_rollback, bool)
    
    def test_auto_rollback_on_failure(self, canary_policy):
        """测试失败时的自动回滚"""
        # 模拟严重失败的指�?        failure_metrics = {
            'accuracy': 0.45,      # 远低于阈�?            'response_time_ms': 1000,  # 远超阈�?            'error_rate': 0.15,    # 远超阈�?            'sample_size': 200
        }
        
        # 测试各阶段的回滚决策
        for stage in ["alpha", "beta", "gamma"]:
            should_rollback = canary_policy.should_rollback(stage, failure_metrics)
            assert should_rollback, f"Stage {stage} should trigger rollback"
    
    def test_insufficient_sample_size_handling(self, canary_policy):
        """测试样本量不足的处理"""
        # 样本量不足的指标
        insufficient_metrics = {
            'accuracy': 0.90,      # 很好的准确率
            'response_time_ms': 150,   # 很好的响应时�?            'error_rate': 0.01,    # 很低的错误率
            'sample_size': 50      # 但样本量不足
        }
        
        # 样本量不足时不应该推�?        should_promote = canary_policy.should_promote_stage("alpha", insufficient_metrics)
        assert should_promote is False
        
        # 也不应该回滚（除非有明确的失败信号）
        should_rollback = canary_policy.should_rollback("alpha", insufficient_metrics)
        assert should_rollback is False
    
    def test_config_hot_reload(self, canary_policy):
        """测试配置热更�?""
        # 获取初始配置
        initial_config = canary_policy.config.copy()
        
        # 模拟配置更新
        new_config = initial_config.copy()
        new_config['stages']['alpha']['traffic_percentage'] = 10  # �?%增加�?0%
        
        # 测试配置重载
        with patch('zservices.governance.moe_canary_policy.get_feature_flag', return_value=new_config):
            canary_policy.reload_config()
            
        # 验证配置已更�?        assert canary_policy.stages['alpha']['traffic_percentage'] == 10


if __name__ == "__main__":
    unittest.main()
