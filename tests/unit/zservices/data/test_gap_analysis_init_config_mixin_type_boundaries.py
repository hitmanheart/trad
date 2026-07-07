"""
文件路径：tests/unit/zservices/data/test_gap_analysis_init_config_mixin_type_boundaries.py
文件名：test_gap_analysis_init_config_mixin_type_boundaries.py
文件职责：验证 GapAnalysisInitConfigMixin 默认配置 payload 类型边界。
"""

from __future__ import annotations

from zservices.data.gap_analysis.mixins.init_config_mixin import GapAnalysisInitConfigMixin


def test_default_config_keeps_gap_analysis_sections() -> None:
    service = GapAnalysisInitConfigMixin.__new__(GapAnalysisInitConfigMixin)

    config = service._get_default_config()

    assert config["cache_ttl_seconds"] == 3600
    assert config["gate_thresholds"] == {
        "max_gaps_warn": 1000,
        "max_gaps_block": 5000,
        "max_time_warn_minutes": 60,
        "max_time_block_minutes": 180,
        "max_volume_warn_mb": 1024,
        "max_volume_block_mb": 5120,
        "max_symbol_gap_days_warn": 365,
        "max_symbol_gap_days_block": 1095,
    }
    assert config["estimation_params"] == {
        "base_time_per_symbol_seconds": 0.5,
        "base_volume_per_symbol_kb": 10,
        "complexity_multiplier": 1.2,
    }
    assert config["diagnosis"] == {
        "enable_detailed_analysis": True,
        "max_sample_gaps": 100,
    }
