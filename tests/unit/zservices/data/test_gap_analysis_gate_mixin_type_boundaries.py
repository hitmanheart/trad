"""
文件路径：tests/unit/zservices/data/test_gap_analysis_gate_mixin_type_boundaries.py
文件名：test_gap_analysis_gate_mixin_type_boundaries.py
文件职责：验证 GapAnalysisGateMixin 的门控配置与诊断 payload 类型边界。
"""

from __future__ import annotations

import logging

from share.types import DataType as GapDataType
from zservices.data.gap_analysis.defaults import (
    _clone_default_estimation_params,
    _clone_default_gate_thresholds,
)
from zservices.data.gap_analysis.mixins.gate_mixin import GapAnalysisGateMixin
from zservices.data.gap_analysis.types import GateDecision, GapInfo


class _GateHarness(GapAnalysisGateMixin):
    def __init__(self) -> None:
        self.estimation_params = _clone_default_estimation_params()
        self.gate_thresholds = _clone_default_gate_thresholds()
        self.logger = logging.getLogger("tests.gap_analysis_gate_mixin")


def _gap(symbol: str = "000001.SZ", *, gap_days: int = 5, priority: str = "normal") -> GapInfo:
    return GapInfo(
        symbol=symbol,
        data_type=GapDataType.STOCK.value,
        start_date="2026-01-01",
        end_date="2026-01-05",
        gap_days=gap_days,
        priority=priority,
    )


def _dict_value(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    return value


def _list_value(value: object) -> list[object]:
    assert isinstance(value, list)
    return value


def test_estimate_download_requirements_uses_typed_category_params() -> None:
    harness = _GateHarness()

    estimated_minutes, estimated_volume = harness._estimate_download_requirements(
        [_gap(gap_days=10), _gap("000002.SZ", gap_days=20)],
        GapDataType.STOCK,
    )

    assert estimated_minutes == 1.0
    assert estimated_volume == 1


def test_make_gate_decision_covers_block_warn_and_pass() -> None:
    harness = _GateHarness()
    harness.gate_thresholds = {
        "max_gaps_warn": 2,
        "max_gaps_block": 4,
        "max_time_warn_minutes": 10,
        "max_time_block_minutes": 20,
        "max_volume_warn_mb": 100,
        "max_volume_block_mb": 200,
        "max_symbol_gap_days_warn": 30,
        "max_symbol_gap_days_block": 60,
    }

    block_decision, block_message = harness._make_gate_decision(
        [_gap("000001.SZ"), _gap("000002.SZ"), _gap("000003.SZ"), _gap("000004.SZ")],
        estimated_time=1.0,
        estimated_volume=1,
    )
    warn_decision, warn_message = harness._make_gate_decision(
        [_gap("000001.SZ"), _gap("000002.SZ")],
        estimated_time=1.0,
        estimated_volume=1,
    )
    pass_decision, pass_message = harness._make_gate_decision(
        [_gap("000001.SZ")],
        estimated_time=1.0,
        estimated_volume=1,
    )

    assert block_decision == GateDecision.BLOCK
    assert "缺口数量过多" in block_message
    assert warn_decision == GateDecision.WARN
    assert warn_message == "存在较多缺口,建议分批处理"
    assert pass_decision == GateDecision.PASS
    assert pass_message == "缺口分析通过,可以进行下载"


def test_generate_diagnosis_returns_success_payload_without_gaps() -> None:
    harness = _GateHarness()

    diagnosis = harness._generate_diagnosis(["000001.SZ"], [], GapDataType.STOCK, use_full_market=False)

    assert diagnosis["status"] == "success"
    assert diagnosis["message"] == "stock data is complete with no gaps"
    assert diagnosis["suggestions"] == []


def test_generate_diagnosis_counts_gap_priority_distribution() -> None:
    harness = _GateHarness()
    gaps = [_gap("000001.SZ", priority="critical")]
    gaps.extend(_gap(f"000{i:03d}.SZ", priority="high") for i in range(2, 13))

    diagnosis = harness._generate_diagnosis(["000001.SZ"], gaps, GapDataType.STOCK, use_full_market=False)

    distribution = _dict_value(diagnosis["gap_distribution"])
    suggestions = _list_value(diagnosis["suggestions"])
    assert diagnosis["status"] == "warning"
    assert distribution == {"critical": 1, "high": 11}
    assert "Critical gaps detected, handle immediately" in suggestions
    assert "High-priority gaps are numerous, consider staged downloads" in suggestions


def test_empty_symbol_pool_diagnosis_uses_request_mode_suggestions() -> None:
    harness = _GateHarness()

    explicit_pool_diagnosis = harness._diagnose_empty_stock_pool(GapDataType.STOCK, use_full_market=False)
    full_market_diagnosis = harness._diagnose_empty_stock_pool(GapDataType.STOCK, use_full_market=True)

    assert explicit_pool_diagnosis["status"] == "warning"
    assert explicit_pool_diagnosis["suggestions"] == ["Provide explicit symbol list"]
    assert full_market_diagnosis["suggestions"] == [
        "Check universe resolver configuration",
        "Verify data source connectivity",
    ]


def test_default_config_keeps_gate_and_estimation_sections() -> None:
    harness = _GateHarness()

    config = harness._get_default_config()

    assert config["cache_ttl_seconds"] == 3600
    assert "gate_thresholds" in config
    assert "estimation_params" in config
    assert "diagnosis" in config
