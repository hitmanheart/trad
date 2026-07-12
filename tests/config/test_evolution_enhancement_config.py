#!/usr/bin/env python3
"""进化增强配置单元测试"""

import sys
from pathlib import Path

from config.unified_config_v2 import (
    UnifiedConfigManagerV2,
    _unified_config_manager,
    get_evolution_enhancement_config,
)

# 添加项目根目录到路径
project_root = Path(__file__).parent.parent.parent
sys.path.insert(0, str(project_root))


def _require_object(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return {key: item for key, item in value.items() if isinstance(key, str)}


class TestEvolutionEnhancementConfig:
    """进化增强配置测试类"""

    def test_evolution_enhancement_config_loading(self) -> None:
        """测试进化增强配置加载"""
        config_manager = UnifiedConfigManagerV2()

        # 测试配置加载
        config = config_manager.get_evolution_enhancement_config()
        assert isinstance(config, dict)

        # 测试必需的配置节
        expected_sections = ["visualization", "zoned_evolution", "parameter_optimization"]
        for section in expected_sections:
            assert section in config, f"缺少配置节: {section}"

    def test_visualization_config(self) -> None:
        """测试可视化配置"""
        viz_config = get_evolution_enhancement_config("visualization")

        assert isinstance(viz_config, dict)
        assert "enabled" in viz_config
        assert isinstance(viz_config["enabled"], bool)

        if "chart_config" in viz_config:
            chart_config = _require_object(viz_config["chart_config"])
            assert "default_height" in chart_config
            assert isinstance(chart_config["default_height"], int)

    def test_zoned_evolution_config(self) -> None:
        """测试分区进化配置"""
        zoned_config = get_evolution_enhancement_config("zoned_evolution")

        assert isinstance(zoned_config, dict)
        assert "enabled" in zoned_config
        assert isinstance(zoned_config["enabled"], bool)

        if "market_environment" in zoned_config:
            market_env = _require_object(zoned_config["market_environment"])
            assert "bull_market_threshold" in market_env
            assert "bear_market_threshold" in market_env
            assert isinstance(market_env["bull_market_threshold"], (int, float))
            assert isinstance(market_env["bear_market_threshold"], (int, float))

    def test_parameter_optimization_config(self) -> None:
        """测试参数优化配置"""
        param_config = get_evolution_enhancement_config("parameter_optimization")

        assert isinstance(param_config, dict)
        assert "enabled" in param_config
        assert isinstance(param_config["enabled"], bool)

        # 参数优化默认应该是关闭的
        assert param_config["enabled"] is False

        if "default_config" in param_config:
            default_config = _require_object(param_config["default_config"])
            assert "population_size" in default_config
            assert "generations" in default_config
            assert isinstance(default_config["population_size"], int)
            assert isinstance(default_config["generations"], int)

    def test_config_validation(self) -> None:
        """测试配置验证"""
        is_valid = _unified_config_manager.validate_evolution_enhancement_config()
        assert is_valid is True

    def test_nonexistent_section(self) -> None:
        """测试不存在的配置节"""
        config = get_evolution_enhancement_config("nonexistent_section")
        assert config == {}

    def test_config_structure_integrity(self) -> None:
        """测试配置结构完整性"""
        full_config = get_evolution_enhancement_config()

        # 验证配置不为空
        assert full_config is not None
        assert len(full_config) > 0

        # 验证每个节都有enabled字段
        for section_name, section_config in full_config.items():
            if isinstance(section_config, dict):
                section = _require_object(section_config)
                assert "enabled" in section, f"配置节{section_name} 缺少 enabled 字段"
                assert isinstance(section["enabled"], bool), (
                    f"配置节{section_name} 的enabled 字段不是布尔类型"
                )

    def test_config_manager_direct_construction_is_independent(self) -> None:
        """直接构造配置管理器不再隐式共享同一对象。"""
        manager1 = UnifiedConfigManagerV2()
        manager2 = UnifiedConfigManagerV2()

        assert manager1 is not manager2
        assert manager1.get_evolution_enhancement_config() == manager2.get_evolution_enhancement_config()

    def test_config_reload(self) -> None:
        """测试配置重新加载"""
        # 获取初始配置
        initial_config = get_evolution_enhancement_config()

        # 重新加载配置
        _unified_config_manager.reload_config()

        # 获取重新加载后的配置
        reloaded_config = get_evolution_enhancement_config()

        # 配置应该保持一致
        assert initial_config == reloaded_config
