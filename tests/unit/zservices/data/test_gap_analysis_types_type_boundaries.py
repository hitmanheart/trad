"""
文件路径：tests/unit/zservices/data/test_gap_analysis_types_type_boundaries.py
文件名：test_gap_analysis_types_type_boundaries.py
主要功能/职责：验证 gap analysis 领域模型 to_dict 的 JSON-like 类型边界。
"""

from __future__ import annotations

from zservices.data.gap_analysis.types import GateDecision, GapAnalysisResult, GapInfo


def test_gap_analysis_result_to_dict_keeps_public_shape() -> None:
    result = GapAnalysisResult(
        data_type="stock",
        total_symbols=1,
        total_gaps=1,
        gaps=[
            GapInfo(
                symbol="000001.SZ",
                data_type="stock",
                start_date="2026-07-01",
                end_date="2026-07-03",
                gap_days=3,
                priority="high",
                metadata={"source": "unit"},
            )
        ],
        estimated_time_minutes=1.5,
        estimated_volume_mb=12,
        gate_decision=GateDecision.WARN,
        gate_message="missing data",
        diagnosis={"reason": "gap"},
        trace_id="trace-1",
        analysis_timestamp="2026-07-07T00:00:00",
        cache_hit=True,
    )

    payload = result.to_dict()

    assert payload["gate_decision"] == "warn"
    assert payload["diagnosis"] == {"reason": "gap"}
    assert payload["cache_hit"] is True
    assert payload["gaps"] == [
        {
            "symbol": "000001.SZ",
            "date_range": {"start": "2026-07-01", "end": "2026-07-03"},
            "gap_days": 3,
            "priority": "high",
            "metadata": {"source": "unit"},
        }
    ]
