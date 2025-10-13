#!/usr/bin/env python3
"""
门控网络单元测试

测试门控网络的核心功能：
1. 网络初始化和配置
2. 前向传播和专家权重计�?3. 不同门控策略的行�?4. 训练和推理模式切�?5. 异常处理和边界条�?"""

from unittest.mock import Mock, patch

import pytest
import torch
import torch.nn as nn

from strategies.moe.gating_network import GatingNetwork, GatingStrategy, create_gating_network


class TestGatingNetwork:
    """门控网络测试�?""

    def setup_method(self):
        """测试前置设置"""
        self.input_dim = 10
        self.num_experts = 3
        self.hidden_dims = [64, 32]
        self.dropout_rate = 0.2
        
        # 创建测试数据
        self.test_features = torch.randn(32, self.input_dim)  # batch_size=32
        
        # Mock配置管理�?        self.mock_config_manager = Mock()
        self.mock_config_manager.get_config.return_value = {}

    def test_gating_network_initialization(self):
        """测试门控网络初始�?""
        # 测试基本初始�?        gating_net = GatingNetwork(
            input_dim=self.input_dim,
            num_experts=self.num_experts,
            hidden_dims=self.hidden_dims,
            dropout_rate=self.dropout_rate,
            config_manager=self.mock_config_manager
        )
        
        assert gating_net.input_dim == self.input_dim
        assert gating_net.num_experts == self.num_experts
        assert gating_net.hidden_dims == self.hidden_dims
        assert gating_net.dropout_rate == self.dropout_rate
        assert gating_net.gating_strategy == GatingStrategy.SOFTMAX
        
        # 验证网络层结�?        assert isinstance(gating_net.network, nn.Sequential)
        assert len(gating_net.network) > 0

    def test_gating_strategies(self):
        """测试不同门控策略"""
        strategies = [
            GatingStrategy.SOFTMAX,
            GatingStrategy.SPARSEMAX,
            GatingStrategy.TOP_K
        ]
        
        for strategy in strategies:
            gating_net = GatingNetwork(
                input_dim=self.input_dim,
                num_experts=self.num_experts,
                gating_strategy=strategy,
                config_manager=self.mock_config_manager
            )
            
            # 前向传播
            weights = gating_net(self.test_features)
            
            # 验证输出形状
            assert weights.shape == (32, self.num_experts)
            
            # 验证权重特�?            if strategy == GatingStrategy.SOFTMAX:
                # Softmax权重和应�?
                assert torch.allclose(weights.sum(dim=1), torch.ones(32), atol=1e-6)
            elif strategy == GatingStrategy.TOP_K:
                # Top-K应该有稀疏�?                assert (weights == 0).any()

    def test_forward_pass(self):
        """测试前向传播"""
        gating_net = GatingNetwork(
            input_dim=self.input_dim,
            num_experts=self.num_experts,
            config_manager=self.mock_config_manager
        )
        
        # 测试正常输入
        weights = gating_net(self.test_features)
        
        # 验证输出
        assert isinstance(weights, torch.Tensor)
        assert weights.shape == (32, self.num_experts)
        assert torch.all(weights >= 0)  # 权重非负
        assert torch.all(weights <= 1)  # 权重不超�?
        
        # 验证权重和为1（softmax特性）
        weight_sums = weights.sum(dim=1)
        assert torch.allclose(weight_sums, torch.ones(32), atol=1e-6)

    def test_training_mode_switch(self):
        """测试训练/推理模式切换"""
        gating_net = GatingNetwork(
            input_dim=self.input_dim,
            num_experts=self.num_experts,
            dropout_rate=0.5,  # 较高的dropout便于测试
            config_manager=self.mock_config_manager
        )
        
        # 训练模式
        gating_net.train()
        weights_train = gating_net(self.test_features)
        
        # 推理模式
        gating_net.eval()
        weights_eval = gating_net(self.test_features)
        
        # 由于dropout的存在，训练和推理模式的输出可能不同
        # 但形状应该相�?        assert weights_train.shape == weights_eval.shape

    def test_get_expert_weights(self):
        """测试获取专家权重"""
        gating_net = GatingNetwork(
            input_dim=self.input_dim,
            num_experts=self.num_experts,
            config_manager=self.mock_config_manager
        )
        
        weights = gating_net.get_expert_weights(self.test_features)
        
        # 验证返回格式
        assert isinstance(weights, dict)
        assert len(weights) == self.num_experts
        
        for expert_id, weight in weights.items():
            assert isinstance(expert_id, str)
            assert expert_id.startswith("expert_")
            assert isinstance(weight, torch.Tensor)
            assert weight.shape == (32,)  # batch_size

    def test_get_top_experts(self):
        """测试获取顶级专家"""
        gating_net = GatingNetwork(
            input_dim=self.input_dim,
            num_experts=self.num_experts,
            config_manager=self.mock_config_manager
        )
        
        # 测试获取top-2专家
        top_experts = gating_net.get_top_experts(self.test_features, k=2)
        
        # 验证返回格式
        assert isinstance(top_experts, list)
        assert len(top_experts) == 32  # batch_size
        
        for batch_experts in top_experts:
            assert isinstance(batch_experts, list)
            assert len(batch_experts) == 2  # top-k
            
            for expert_info in batch_experts:
                assert isinstance(expert_info, tuple)
                assert len(expert_info) == 2  # (expert_id, weight)
                expert_id, weight = expert_info
                assert isinstance(expert_id, str)
                assert isinstance(weight, float)

    def test_update_strategy(self):
        """测试动态更新门控策�?""
        gating_net = GatingNetwork(
            input_dim=self.input_dim,
            num_experts=self.num_experts,
            config_manager=self.mock_config_manager
        )
        
        # 初始策略
        assert gating_net.gating_strategy == GatingStrategy.SOFTMAX
        
        # 更新策略
        gating_net.update_strategy(GatingStrategy.TOP_K, k=2)
        assert gating_net.gating_strategy == GatingStrategy.TOP_K
        assert gating_net.top_k == 2
        
        # 测试更新后的行为
        weights = gating_net(self.test_features)
        
        # Top-K策略应该产生稀疏权�?        non_zero_count = (weights > 0).sum(dim=1)
        assert torch.all(non_zero_count <= 2)  # 最�?个非零权�?
    def test_config_loading(self):
        """测试配置加载"""
        # Mock配置数据
        mock_config = {
            "moe": {
                "gating_network": {
                    "architecture": {
                        "hidden_dims": [128, 64],
                        "dropout_rate": 0.3
                    },
                    "training": {
                        "gating_strategy": "top_k"
                    }
                }
            }
        }
        
        self.mock_config_manager.get_config.return_value = mock_config["moe"]
        
        gating_net = GatingNetwork(
            input_dim=self.input_dim,
            num_experts=self.num_experts,
            config_manager=self.mock_config_manager
        )
        
        # 验证配置是否正确加载
        # 注意：由于_load_config中的逻辑，这里主要测试不会抛出异�?        assert gating_net is not None

    def test_error_handling(self):
        """测试异常处理"""
        # 测试无效输入维度
        with pytest.raises((ValueError, RuntimeError)):
            gating_net = GatingNetwork(
                input_dim=0,  # 无效维度
                num_experts=self.num_experts,
                config_manager=self.mock_config_manager
            )
        
        # 测试无效专家数量
        with pytest.raises((ValueError, RuntimeError)):
            gating_net = GatingNetwork(
                input_dim=self.input_dim,
                num_experts=0,  # 无效专家数量
                config_manager=self.mock_config_manager
            )
        
        # 测试输入形状不匹�?        gating_net = GatingNetwork(
            input_dim=self.input_dim,
            num_experts=self.num_experts,
            config_manager=self.mock_config_manager
        )
        
        wrong_input = torch.randn(32, self.input_dim + 1)  # 错误的输入维�?        with pytest.raises(RuntimeError):
            gating_net(wrong_input)

    def test_device_compatibility(self):
        """测试设备兼容�?""
        gating_net = GatingNetwork(
            input_dim=self.input_dim,
            num_experts=self.num_experts,
            config_manager=self.mock_config_manager
        )
        
        # 测试CPU
        cpu_input = torch.randn(16, self.input_dim)
        cpu_output = gating_net(cpu_input)
        assert cpu_output.device == cpu_input.device
        
        # 如果有GPU，测试GPU兼容�?        if torch.cuda.is_available():
            gating_net = gating_net.cuda()
            gpu_input = cpu_input.cuda()
            gpu_output = gating_net(gpu_input)
            assert gpu_output.device == gpu_input.device

    def test_batch_size_flexibility(self):
        """测试不同批次大小的灵活�?""
        gating_net = GatingNetwork(
            input_dim=self.input_dim,
            num_experts=self.num_experts,
            config_manager=self.mock_config_manager
        )
        
        # 测试不同批次大小
        batch_sizes = [1, 8, 16, 64, 128]
        
        for batch_size in batch_sizes:
            test_input = torch.randn(batch_size, self.input_dim)
            output = gating_net(test_input)
            
            assert output.shape == (batch_size, self.num_experts)
            assert torch.allclose(output.sum(dim=1), torch.ones(batch_size), atol=1e-6)


class TestGatingNetworkFactory:
    """门控网络工厂函数测试"""

    def test_create_gating_network(self):
        """测试门控网络创建函数"""
        with patch('strategies.moe.gating_network.get_unified_config') as mock_get_config:
            mock_config = Mock()
            mock_get_config.return_value = mock_config
            
            gating_net = create_gating_network(
                input_dim=10,
                num_experts=3
            )
            
            assert isinstance(gating_net, GatingNetwork)
            assert gating_net.input_dim == 10
            assert gating_net.num_experts == 3

    def test_create_gating_network_with_config(self):
        """测试带配置的门控网络创建"""
        config = {
            "hidden_dims": [128, 64],
            "dropout_rate": 0.3,
            "gating_strategy": "top_k"
        }
        
        with patch('strategies.moe.gating_network.get_unified_config') as mock_get_config:
            mock_config = Mock()
            mock_get_config.return_value = mock_config
            
            gating_net = create_gating_network(
                input_dim=10,
                num_experts=3,
                **config
            )
            
            assert isinstance(gating_net, GatingNetwork)
            assert gating_net.hidden_dims == [128, 64]
            assert gating_net.dropout_rate == 0.3


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
