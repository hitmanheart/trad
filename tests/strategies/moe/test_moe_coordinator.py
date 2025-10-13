"""
MoE协调器测试模�?
测试MoE协调器的核心功能�?- 初始化和配置
- 选股决策
- 专家集成
- 结果聚合
"""

from datetime import datetime
from unittest.mock import Mock, patch

import pytest
import torch

from strategies.moe.moe_coordinator import MoECoordinator, MoEDecision


class TestMoECoordinator:
    """MoE协调器测试类"""

    def setup_method(self):
        """测试前置设置"""
        # 基础配置
        self.coordinator_config = {
            'experts': {
                'trend': {'weight': 0.4, 'enabled': True},
                'value': {'weight': 0.3, 'enabled': True},
                'momentum': {'weight': 0.3, 'enabled': True}
            },
            'gating': {
                'type': 'neural',
                'hidden_dim': 64,
                'dropout': 0.1
            },
            'selection': {
                'max_stocks': 10,
                'min_score': 0.6
            }
        }

        # 测试数据
        self.stock_codes = ['000001', '000002', '600000', '600036', '000858']
        self.test_features = {
            'technical': torch.randn(len(self.stock_codes), 10),
            'fundamental': torch.randn(len(self.stock_codes), 8),
            'market': torch.randn(len(self.stock_codes), 5)
        }

    def test_moe_coordinator_initialization(self):
        """测试MoE协调器初始化"""
        with patch('strategies.moe.moe_coordinator.create_gating_network') as mock_create_gating, \
             patch('strategies.moe.moe_coordinator.create_expert_ensemble') as mock_create_experts:

            # 设置Mock返回�?            mock_gating_network = Mock()
            mock_create_gating.return_value = mock_gating_network

            mock_experts = {
                'trend': Mock(expert_type='trend'),
                'value': Mock(expert_type='value'),
                'momentum': Mock(expert_type='momentum')
            }
            mock_create_experts.return_value = mock_experts

            # 创建协调�?            coordinator = MoECoordinator(config=self.coordinator_config)

            # 验证初始�?            assert coordinator.config == self.coordinator_config
            assert coordinator.gating_network == mock_gating_network
            assert coordinator.experts == mock_experts
            assert len(coordinator.experts) == 3

    def test_select_stocks_basic(self):
        """测试基本选股功能"""
        with patch('strategies.moe.moe_coordinator.create_gating_network') as mock_create_gating, \
             patch('strategies.moe.moe_coordinator.create_expert_ensemble') as mock_create_experts:

            # 设置Mock门控网络
            mock_gating_network = Mock()
            mock_gating_network.compute_weights.return_value = torch.tensor([[0.4, 0.3, 0.3]] * len(self.stock_codes))
            mock_create_gating.return_value = mock_gating_network

            # Mock专家集合
            mock_experts = {
                'trend': Mock(expert_type='trend'),
                'value': Mock(expert_type='value'),
                'momentum': Mock(expert_type='momentum')
            }

            # 设置专家预测返回�?            for _i, (_expert_name, expert) in enumerate(mock_experts.items()):
                expert.predict.return_value = {
                    stock_code: {
                        'score': 0.7 + i * 0.1,
                        'confidence': 0.8,
                        'details': {}
                    } for stock_code in self.stock_codes
                }

            mock_create_experts.return_value = mock_experts

            # 创建协调器并执行选股
            coordinator = MoECoordinator(config=self.coordinator_config)
            result = coordinator.select_stocks(self.stock_codes, self.test_features)

            # 验证结果
            assert isinstance(result, MoEDecision)
            assert len(result.selected_stocks) <= 10  # max_selections
            assert all(stock in self.stock_codes for stock in result.selected_stocks)
            assert len(result.stock_scores) == len(self.stock_codes)
            assert result.trace_id is not None

    def test_expert_predictions_aggregation(self):
        """测试专家预测聚合"""
        with patch('strategies.moe.moe_coordinator.create_gating_network') as mock_create_gating, \
             patch('strategies.moe.moe_coordinator.create_expert_ensemble') as mock_create_experts:

            # 设置Mock门控网络
            mock_gating_network = Mock()
            mock_gating_network.compute_weights.return_value = torch.tensor([[0.4, 0.3, 0.3], [0.2, 0.5, 0.3]])
            mock_create_gating.return_value = mock_gating_network

            # 设置Mock专家集合
            mock_experts = {
                'trend': Mock(expert_type='trend'),
                'value': Mock(expert_type='value'),
                'momentum': Mock(expert_type='momentum')
            }

            # 设置不同的专家预�?            mock_experts['trend'].predict.return_value = {
                '000001': {'score': 0.8, 'confidence': 0.9},
                '000002': {'score': 0.6, 'confidence': 0.7}
            }
            mock_experts['value'].predict.return_value = {
                '000001': {'score': 0.7, 'confidence': 0.8},
                '000002': {'score': 0.9, 'confidence': 0.9}
            }
            mock_experts['momentum'].predict.return_value = {
                '000001': {'score': 0.6, 'confidence': 0.6},
                '000002': {'score': 0.7, 'confidence': 0.8}
            }

            mock_create_experts.return_value = mock_experts

            # 创建协调�?            coordinator = MoECoordinator(config=self.coordinator_config)

            # 测试聚合功能
            stock_codes = ['000001', '000002']
            result = coordinator.select_stocks(stock_codes, {
                'technical': torch.randn(2, 10),
                'fundamental': torch.randn(2, 8),
                'market': torch.randn(2, 5)
            })

            # 验证聚合结果
            assert isinstance(result, MoEDecision)
            assert len(result.stock_scores) == 2
            assert all(stock in result.stock_scores for stock in stock_codes)

    def test_error_handling(self):
        """测试错误处理"""
        with patch('strategies.moe.moe_coordinator.create_gating_network') as mock_create_gating:

            # 设置Mock抛出异常
            mock_create_gating.side_effect = Exception("Gating network error")

            # 验证异常处理
            with pytest.raises(Exception):
                MoECoordinator(config=self.coordinator_config)

    def test_empty_stock_list(self):
        """测试空股票列表处�?""
        with patch('strategies.moe.moe_coordinator.create_gating_network') as mock_create_gating, \
             patch('strategies.moe.moe_coordinator.create_expert_ensemble') as mock_create_experts:

            # 设置Mock
            mock_gating_network = Mock()
            mock_create_gating.return_value = mock_gating_network
            mock_create_experts.return_value = {}

            coordinator = MoECoordinator(config=self.coordinator_config)

            # 测试空列�?            result = coordinator.select_stocks([], {})

            # 验证结果
            assert isinstance(result, MoEDecision)
            assert len(result.selected_stocks) == 0
            assert len(result.stock_scores) == 0

    def test_configuration_validation(self):
        """测试配置验证"""
        # 测试无效配置
        invalid_config = {}

        with pytest.raises((KeyError, ValueError)):
            MoECoordinator(config=invalid_config)

    def test_trace_id_generation(self):
        """测试trace_id生成"""
        with patch('strategies.moe.moe_coordinator.create_gating_network') as mock_create_gating, \
             patch('strategies.moe.moe_coordinator.create_expert_ensemble') as mock_create_experts:

            # 设置Mock
            mock_gating_network = Mock()
            mock_create_gating.return_value = mock_gating_network

            mock_experts = {'trend': Mock(expert_type='trend')}
            mock_experts['trend'].predict.return_value = {
                '000001': {'score': 0.8, 'confidence': 0.9}
            }
            mock_create_experts.return_value = mock_experts

            coordinator = MoECoordinator(config=self.coordinator_config)

            # 执行多次选股，验证trace_id唯一�?            result1 = coordinator.select_stocks(['000001'], {'technical': torch.randn(1, 10)})
            result2 = coordinator.select_stocks(['000001'], {'technical': torch.randn(1, 10)})

            assert result1.trace_id != result2.trace_id
            assert result1.trace_id is not None
            assert result2.trace_id is not None


class TestMoEDecisionResult:
    """MoE决策结果测试�?""

    def test_moe_decision_creation(self):
        """测试MoE决策结果创建"""
        decision = MoEDecision(
            selected_stocks=['000001', '000002'],
            stock_scores={'000001': 0.8, '000002': 0.7},
            expert_predictions={
                'trend': {'000001': {'score': 0.8}},
                'value': {'000002': {'score': 0.7}}
            },
            gating_weights=torch.tensor([[0.4, 0.3, 0.3]]),
            trace_id='test-trace-123',
            timestamp=datetime.now()
        )

        # 验证属�?        assert len(decision.selected_stocks) == 2
        assert '000001' in decision.selected_stocks
        assert '000002' in decision.selected_stocks
        assert decision.stock_scores['000001'] == 0.8
        assert decision.trace_id == 'test-trace-123'
        assert decision.timestamp is not None

    def test_moe_decision_serialization(self):
        """测试MoE决策结果序列�?""
        decision = MoEDecision(
            selected_stocks=['000001'],
            stock_scores={'000001': 0.8},
            expert_predictions={'trend': {'000001': {'score': 0.8}}},
            gating_weights=torch.tensor([[0.4, 0.3, 0.3]]),
            trace_id='test-trace-456',
            timestamp=datetime.now()
        )

        # 测试转换为字�?        decision_dict = decision.to_dict()
        assert isinstance(decision_dict, dict)
        assert 'selected_stocks' in decision_dict
        assert 'trace_id' in decision_dict
        assert decision_dict['trace_id'] == 'test-trace-456'

    def test_expert_predictions_validation(self):
        """测试专家预测验证"""
        decision = MoEDecision(
            selected_stocks=['000001'],
            stock_scores={'000001': 0.8},
            expert_predictions={
                'trend': {'000001': {'score': 0.8, 'confidence': 0.9}},
                'value': {'000001': {'score': 0.7, 'confidence': 0.8}}
            },
            gating_weights=torch.tensor([[0.5, 0.5]]),
            trace_id='test-trace-789'
        )

        # 验证专家预测结构
        assert len(decision.expert_predictions) >= 1
        assert 'trend' in decision.expert_predictions
        assert '000001' in decision.expert_predictions['trend']
        assert 'score' in decision.expert_predictions['trend']['000001']
