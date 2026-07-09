"""Unified mapper object contract tests."""

# 文件路径：tests/unit/zcore/mapping/test_unified_mapper_object_contract.py
# 文件名：test_unified_mapper_object_contract.py
# 文件职责：验证统一映射入口类型边界收窄后仍保持市场状态薄适配与健康读板契约。

from __future__ import annotations

import json
from pathlib import Path
from typing import get_type_hints

from zcore.mapping.config_manager import JsonDict, MappingConfigManager
from zcore.mapping.data_field_mapper import DataFieldMapper, MappingValidationResult
from zcore.mapping.threshold_mapper import ThresholdMapper, ThresholdValidationResult
from zcore.mapping.unified_mapper import BatchMarketStateRequest, UnifiedMapper


def _write_mapping_config(tmp_path: Path) -> Path:
    config_dir = tmp_path / "mapping"
    config_dir.mkdir()
    payload: JsonDict = {
        "data_sources": {
            "akshare": {"日期": "date", "收盘": "close"},
            "tushare": {"trade_date": "date"},
        },
        "tushare_special": {
            "minute_extra": {"vol": "volume"},
            "financial": {"roe": "roe"},
        },
        "market_state": {"A股": {"bull": "bull_market"}},
        "thresholds": {
            "default": {
                "mapping_rules": {
                    "buy_threshold": {
                        "type": "linear",
                        "base": 0.1,
                        "coefficients": {"volatility": 0.5},
                    }
                },
                "constraints": {
                    "buy_threshold": {"min": 0.0, "max": 1.0, "precision": 3}
                },
            }
        },
    }
    (config_dir / "mapping_config.json").write_text(
        json.dumps(payload, ensure_ascii=False),
        encoding="utf-8",
    )
    return config_dir


def test_unified_mapper_thin_format_adapters_keep_state_semantics() -> None:
    mapper = UnifiedMapper()

    unified = mapper.to_unified_format(
        {
            "market_state": "trend_up",
            "confidence": "0.75",
            "state_probabilities": {"trend_up": "0.8", "neutral": 0.2},
            "timestamp": "2026-01-01T09:30:00",
        }
    )
    news = mapper.to_news_format(unified)

    assert unified["market_state"] == "trending_up"
    assert unified["confidence"] == 0.75
    assert unified["state_probabilities"] == {"trend_up": 0.8, "neutral": 0.2}
    assert unified["original_market_state"] == "trend_up"
    assert news["market_state"] == "trending"
    assert news["timestamp"] == "2026-01-01T09:30:00"


def test_unified_mapper_batch_market_states_accepts_mapping_payload() -> None:
    mapper = UnifiedMapper()
    states: list[BatchMarketStateRequest] = [
        {"state": {"state": "OPEN"}, "market": "A股"},
        {"state": "unknown_state", "market": "A股"},
    ]

    mapped = mapper.batch_map_market_states(states)

    assert len(mapped) == 2
    assert all(isinstance(item, str) for item in mapped)


def test_unified_mapper_readout_payloads_are_json_like() -> None:
    mapper = UnifiedMapper()

    stats = mapper.get_mapping_statistics()
    health = mapper.health_check()
    data_sources = stats["data_sources"]
    markets = stats["markets"]

    assert isinstance(data_sources, list)
    assert isinstance(markets, list)
    assert stats["supported_data_sources"] == len(data_sources)
    assert stats["supported_markets"] == len(markets)
    assert health["status"] in {"healthy", "unhealthy"}
    assert isinstance(health["components"], dict)


def test_mapping_config_manager_normalizes_json_config_boundaries(tmp_path: Path) -> None:
    manager = MappingConfigManager(config_dir=_write_mapping_config(tmp_path))

    assert manager.get_data_source_mapping("akshare") == {"日期": "date", "收盘": "close"}
    assert manager.get_supported_sources() == ["akshare", "tushare"]

    manager.update_config("data_source", {"demo": {"raw": "normalized"}})

    assert manager.get_data_source_mapping("demo") == {"raw": "normalized"}


def test_data_field_mapper_validation_result_keeps_typed_payload(tmp_path: Path) -> None:
    manager = MappingConfigManager(config_dir=_write_mapping_config(tmp_path))
    mapper = DataFieldMapper(config_manager=manager)

    result = mapper.validate_mapping("akshare", ["日期", "未知"])

    assert result["source"] == "akshare"
    assert result["mapped_count"] == 1
    assert result["unmapped_fields"] == ["未知"]
    assert result["mapped_fields"] == [{"source_field": "日期", "target_field": "date"}]
    assert result["mapping_coverage"] == 0.5


def test_mapping_public_annotations_use_json_like_contracts() -> None:
    config_hints = get_type_hints(MappingConfigManager.get_config)
    update_hints = get_type_hints(MappingConfigManager.update_config)
    validation_hints = get_type_hints(DataFieldMapper.validate_mapping)
    threshold_validation_hints = get_type_hints(ThresholdMapper.validate_thresholds)

    assert config_hints["return"] == JsonDict
    assert update_hints["config_data"].__origin__.__name__ == "Mapping"
    assert validation_hints["return"] is MappingValidationResult
    assert threshold_validation_hints["return"] is ThresholdValidationResult


def test_threshold_mapper_linear_rule_and_validation_keep_semantics(tmp_path: Path) -> None:
    manager = MappingConfigManager(config_dir=_write_mapping_config(tmp_path))
    mapper = ThresholdMapper(config_manager=manager)

    thresholds = mapper.map_environment_to_threshold({"volatility": 0.2})
    validation = mapper.validate_thresholds({"buy_threshold": 1.2}, "default")

    assert thresholds == {"buy_threshold": 0.2}
    assert validation["valid"] is False
    assert validation["violations"] == ["buy_threshold 值 1.2 大于最大值 1.0"]
    assert validation["warnings"] == []
