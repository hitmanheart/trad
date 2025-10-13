#!/usr/bin/env python3
"""
MoE角色配置完善功能单元测试

测试内容�?1. RoleSpecificConfig 默认值和验证
2. EnhancedMoEConfig 角色配置管理
3. ConfigManager update_moe_role_config 方法

Author: AI Assistant
Date: 2024-12-19
"""

import pytest
import tempfile
from pathlib import Path
from unittest.mock import patch, MagicMock

from strategies.ai_traders.role_training_engines import RoleSpecificConfig
from config.unified_config_v2 import EnhancedMoEConfig, MoEConfig
from config.config_manager import ConfigManager


class TestRoleSpecificConfig:
    """测试 RoleSpecificConfig �?""

    def test_default_feature_importance_weights(self):
        """测试默认特征重要性权�?""
        config = RoleSpecificConfig(
            role_type="stable",
            risk_tolerance=0.3,
            holding_period_preference=60
        )
        
        # 验证默认权重存在
        assert config.feature_importance_weights is not None
        assert isinstance(config.feature_importance_weights, dict)
        
        # 验证权重总和�?.0
        total_weight = sum(config.feature_importance_weights.values())
        assert abs(total_weight - 1.0) < 0.01

    def test_feature_weights_validation_success(self):
        """测试特征权重验证成功"""
        valid_weights = {
            'rsi': 0.2,
            'macd': 0.2,
            'ma_trend': 0.2,
            'pe_ratio': 0.2,
            'volatility': 0.2
        }
        
        config = RoleSpecificConfig(
            role_type="trend",
            risk_tolerance=0.5,
            holding_period_preference=30,
            feature_importance_weights=valid_weights
        )
        
        # 不应抛出异常
        assert config.feature_importance_weights == valid_weights

    def test_feature_weights_validation_failure(self):
        """测试特征权重验证失败"""
        invalid_weights = {
            'rsi': 0.5,
            'macd': 0.3,
            'ma_trend': 0.3  # 总和�?.1，超�?.0
        }
        
        with pytest.raises(ValueError, match="特征权重总和必须�?.0"):
            RoleSpecificConfig(
                role_type="opportunistic",
                risk_tolerance=0.7,
                holding_period_preference=15,
                feature_importance_weights=invalid_weights
            )

    def test_risk_tolerance_validation_success(self):
        """测试风险容忍度验证成�?""
        config = RoleSpecificConfig(
            role_type="stable",
            risk_tolerance=0.5,
            holding_period_preference=60
        )
        
        assert config.risk_tolerance == 0.5

    def test_risk_tolerance_validation_failure(self):
        """测试风险容忍度验证失�?""
        with pytest.raises(ValueError, match="风险容忍度必须在0-1范围�?):
            RoleSpecificConfig(
                role_type="stable",
                risk_tolerance=1.5,  # 超出范围
                holding_period_preference=60
            )

    def test_empty_feature_weights_allowed(self):
        """测试允许空的特征权重"""
        config = RoleSpecificConfig(
            role_type="stable",
            risk_tolerance=0.3,
            holding_period_preference=60,
            feature_importance_weights={}
        )
        
        # 空权重不应触发验证错�?        assert config.feature_importance_weights == {}


class TestEnhancedMoEConfig:
    """测试 EnhancedMoEConfig �?""

    def test_enhanced_moe_config_creation(self):
        """测试增强版MoE配置创建"""
        config = EnhancedMoEConfig()
        
        # 验证继承自MoEConfig
        assert isinstance(config, MoEConfig)
        
        # 验证新增字段
        assert hasattr(config, 'role_configs')
        assert hasattr(config, 'enable_config_hot_reload')
        assert hasattr(config, 'config_update_interval')
        assert hasattr(config, 'feature_importance_update_frequency')

    def test_enhanced_moe_config_defaults(self):
        """测试增强版MoE配置默认�?""
        config = EnhancedMoEConfig()
        
        assert config.role_configs == {}
        assert config.enable_config_hot_reload is True
        assert config.config_update_interval == 300
        assert config.feature_importance_update_frequency == "daily"

    def test_enhanced_moe_config_with_role_configs(self):
        """测试带角色配置的增强版MoE配置"""
        role_config_dict = {
            "role_type": "stable",
            "risk_tolerance": 0.3,
            "holding_period_preference": 60
        }
        
        config = EnhancedMoEConfig(
            role_configs={"stable": role_config_dict}
        )
        
        assert "stable" in config.role_configs
        assert config.role_configs["stable"] == role_config_dict


class TestConfigManagerMoEIntegration:
    """测试 ConfigManager �?MoE 集成功能"""

    def setup_method(self):
        """测试前设�?""
        # 创建临时配置文件
        self.temp_dir = tempfile.mkdtemp()
        self.config_file = Path(self.temp_dir) / "test_config.json"
        
        # 初始配置
        self.initial_config = {
            "moe": {
                "use_moe_v2": True,
                "role_configs": {}
            }
        }
        
        with open(self.config_file, 'w', encoding='utf-8') as f:
            import json
            json.dump(self.initial_config, f)

    def test_get_moe_config(self):
        """测试获取MoE配置"""
        config_manager = ConfigManager(self.config_file)
        moe_config = config_manager.get_moe_config()
        
        assert moe_config is not None
        assert moe_config["use_moe_v2"] is True
        assert "role_configs" in moe_config

    def test_update_moe_role_config_new_role(self):
        """测试更新新角色配�?""
        config_manager = ConfigManager(self.config_file)
        
        config_updates = {
            "risk_tolerance": 0.4,
            "holding_period_preference": 45
        }
        
        result = config_manager.update_moe_role_config("stable", config_updates)
        
        assert result is True
        
        # 验证配置已更�?        moe_config = config_manager.get_moe_config()
        assert "stable" in moe_config["role_configs"]
        
        stable_config = moe_config["role_configs"]["stable"]
        assert stable_config["risk_tolerance"] == 0.4
        assert stable_config["holding_period_preference"] == 45

    def test_update_moe_role_config_existing_role(self):
        """测试更新现有角色配置"""
        config_manager = ConfigManager(self.config_file)
        
        # 先创建一个角色配�?        config_manager.update_moe_role_config("trend", {
            "risk_tolerance": 0.6,
            "holding_period_preference": 20
        })
        
        # 再更新该角色配置
        config_updates = {
            "risk_tolerance": 0.7,
            "feature_importance_weights": {
                "rsi": 0.3,
                "macd": 0.3,
                "volatility": 0.4
            }
        }
        
        result = config_manager.update_moe_role_config("trend", config_updates)
        
        assert result is True
        
        # 验证配置已更�?        moe_config = config_manager.get_moe_config()
        trend_config = moe_config["role_configs"]["trend"]
        assert trend_config["risk_tolerance"] == 0.7
        assert trend_config["feature_importance_weights"]["rsi"] == 0.3

    def test_update_moe_role_config_validation_failure(self):
        """测试配置验证失败"""
        config_manager = ConfigManager(self.config_file)
        
        # 提供无效的风险容忍度
        config_updates = {
            "risk_tolerance": 1.5  # 超出范围
        }
        
        result = config_manager.update_moe_role_config("invalid", config_updates)
        
        assert result is False

    def test_update_moe_role_config_invalid_weights(self):
        """测试无效特征权重"""
        config_manager = ConfigManager(self.config_file)
        
        # 提供权重总和不为1的特征权�?        config_updates = {
            "feature_importance_weights": {
                "rsi": 0.5,
                "macd": 0.6  # 总和�?.1
            }
        }
        
        result = config_manager.update_moe_role_config("invalid_weights", config_updates)
        
        assert result is False

    @patch('config.config_manager.logger')
    def test_update_moe_role_config_exception_handling(self, mock_logger):
        """测试异常处理"""
        config_manager = ConfigManager(self.config_file)
        
        # 模拟保存失败
        with patch.object(config_manager, 'save', side_effect=Exception("保存失败")):
            result = config_manager.update_moe_role_config("test", {"risk_tolerance": 0.5})
            
            assert result is False
            mock_logger.error.assert_called()

    def test_unknown_config_key_warning(self):
        """测试未知配置键警�?""
        config_manager = ConfigManager(self.config_file)
        
        with patch('config.config_manager.logger') as mock_logger:
            config_updates = {
                "unknown_key": "unknown_value"
            }
            
            config_manager.update_moe_role_config("test", config_updates)
            
            # 验证警告日志被调�?            mock_logger.warning.assert_called_with("未知的配置项: unknown_key")

    def teardown_method(self):
        """测试后清�?""
        import shutil
        shutil.rmtree(self.temp_dir, ignore_errors=True)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
