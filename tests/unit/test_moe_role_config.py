#!/usr/bin/env python3
"""MoE role configuration tests."""

import tempfile
from pathlib import Path

import pytest

from config.unified_config_v2 import config_manager as unified_config_manager
from config.unified_config_v2 import reload_config
from config.unified_config_v2 import EnhancedMoEConfig, MoEConfig
from strategies.ai_traders.role_training_engines import RoleSpecificConfig, RoleType


class TestRoleSpecificConfig:
    """Test RoleSpecificConfig class."""

    def test_default_feature_importance_weights(self):
        """Test default feature importance weights."""
        config = RoleSpecificConfig(
            role_type=RoleType.STABLE, risk_tolerance=0.3, holding_period_preference="medium"
        )

        # Verify default weights exist
        assert config.feature_importance_weights is not None
        assert isinstance(config.feature_importance_weights, dict)

        # Verify total weight is 1.0
        total_weight = sum(config.feature_importance_weights.values())
        assert abs(total_weight - 1.0) < 0.01

    def test_feature_weights_validation_success(self):
        """Test feature weights validation success."""
        valid_weights = {
            "rsi": 0.2,
            "macd": 0.2,
            "ma_trend": 0.2,
            "pe_ratio": 0.2,
            "volatility": 0.2,
        }

        config = RoleSpecificConfig(
            role_type=RoleType.TREND,
            risk_tolerance=0.5,
            holding_period_preference="medium",
            feature_importance_weights=valid_weights,
        )

        # Should not raise exception
        assert config.feature_importance_weights == valid_weights

    def test_feature_weights_validation_failure(self):
        """Test feature weights validation failure."""
        invalid_weights = {
            "rsi": 0.5,
            "macd": 0.3,
            "ma_trend": 0.3,  # Total 1.1, exceeds 1.0
        }

        with pytest.raises(ValueError, match="Feature weights sum must be 1.0"):
            RoleSpecificConfig(
                role_type=RoleType.OPPORTUNISTIC,
                risk_tolerance=0.7,
                holding_period_preference="short",
                feature_importance_weights=invalid_weights,
            )

    def test_risk_tolerance_validation_success(self):
        """Test risk tolerance validation success."""
        config = RoleSpecificConfig(
            role_type=RoleType.STABLE, risk_tolerance=0.5, holding_period_preference="long"
        )

        assert config.risk_tolerance == 0.5

    def test_risk_tolerance_validation_failure(self):
        """Test risk tolerance validation failure."""
        with pytest.raises(ValueError, match="Risk tolerance must be between 0 and 1"):
            RoleSpecificConfig(
                role_type=RoleType.STABLE,
                risk_tolerance=1.5,  # Out of range
                holding_period_preference="long",
            )

    def test_empty_feature_weights_allowed(self):
        """Test empty feature weights allowed."""
        config = RoleSpecificConfig(
            role_type=RoleType.STABLE,
            risk_tolerance=0.3,
            holding_period_preference="long",
            feature_importance_weights={},
        )

        # Empty weights should not trigger validation error
        assert config.feature_importance_weights == {}


class TestEnhancedMoEConfig:
    """Test EnhancedMoEConfig class."""

    def test_enhanced_moe_config_creation(self):
        """Test enhanced MoE config creation."""
        config = EnhancedMoEConfig()

        # Verify inheritance from MoEConfig
        assert isinstance(config, MoEConfig)

        # Verify new fields
        assert hasattr(config, "role_configs")
        assert hasattr(config, "enable_config_hot_reload")
        assert hasattr(config, "config_update_interval")
        assert hasattr(config, "feature_importance_update_frequency")

    def test_enhanced_moe_config_defaults(self):
        """Test enhanced MoE config defaults."""
        config = EnhancedMoEConfig()

        assert config.role_configs == {}
        assert config.enable_config_hot_reload is True
        assert config.config_update_interval == 300
        assert config.feature_importance_update_frequency == "daily"

    def test_enhanced_moe_config_with_role_configs(self):
        """Test enhanced MoE config with role configs."""
        role_config_dict = {
            "role_type": "stable",
            "risk_tolerance": 0.3,
            "holding_period_preference": "long",
        }

        config = EnhancedMoEConfig(role_configs={"stable": role_config_dict})

        assert "stable" in config.role_configs
        assert config.role_configs["stable"] == role_config_dict


class TestConfigManagerMoEIntegration:
    """Test ConfigManager MoE integration functionality."""

    def setup_method(self):
        """Test setup."""
        # Create temporary config dir and main config.json
        self.temp_dir = tempfile.mkdtemp()
        self.config_dir = Path(self.temp_dir)
        self.config_file = self.config_dir / "config.json"

        # Initial config
        self.initial_config = {"moe": {"use_moe_v2": True, "role_configs": {}}}

        with open(self.config_file, "w", encoding="utf-8") as f:
            import json

            json.dump(self.initial_config, f)

        # Point unified config manager to the temp directory for this test.
        self._mp = pytest.MonkeyPatch()
        self._mp.setenv("TRAD_CONFIG_DIR", str(self.config_dir))
        reload_config()

    def teardown_method(self):
        if getattr(self, "_mp", None) is not None:
            self._mp.undo()

    def test_get_moe_config(self):
        """Test get MoE config."""
        moe_config = unified_config_manager.get_config("moe", {})

        assert moe_config is not None
        assert moe_config["use_moe_v2"] is True
        assert "role_configs" in moe_config

    def test_update_moe_role_config_new_role(self):
        """Test update new role config."""
        config_updates = {"risk_tolerance": 0.4, "holding_period_preference": "medium"}

        result = unified_config_manager.update_moe_role_config("stable", config_updates)

        assert result is True

        # Verify config updated
        moe_config = unified_config_manager.get_config("moe", {})
        assert "stable" in moe_config["role_configs"]

        stable_config = moe_config["role_configs"]["stable"]
        assert stable_config["risk_tolerance"] == 0.4
        assert stable_config["holding_period_preference"] == "medium"

    def test_update_moe_role_config_existing_role(self):
        """Test update existing role config."""
        # First create a role config
        unified_config_manager.update_moe_role_config(
            "trend", {"risk_tolerance": 0.6, "holding_period_preference": "short"}
        )

        # Update the role config
        config_updates = {"risk_tolerance": 0.8, "holding_period_preference": "medium"}

        result = unified_config_manager.update_moe_role_config("trend", config_updates)

        assert result is True

        # Verify config updated
        moe_config = unified_config_manager.get_config("moe", {})
        assert "trend" in moe_config["role_configs"]

        trend_config = moe_config["role_configs"]["trend"]
        assert trend_config["risk_tolerance"] == 0.8
        assert trend_config["holding_period_preference"] == "medium"
