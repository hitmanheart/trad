"""
文件路径：tests/unit/zservices/preflight/test_distribution_r_track_observation_candidate_service.py
文件名：test_distribution_r_track_observation_candidate_service.py
文件职责：验证 `P2-R1` research-only RL observation 候选特征导出的最小输入、滚动聚合与边界约束。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from zservices.preflight.distribution_r_track_observation_candidate_service import (
    DEFAULT_OUTPUT_ROOT as DEFAULT_RESEARCH_OUTPUT_ROOT,
    PRODUCER_VERSION,
    SCHEMA_VERSION,
    generate_distribution_r_track_observation_candidate,
)


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _research_root_under(runtime_root: Path) -> Path:
    return runtime_root / DEFAULT_RESEARCH_OUTPUT_ROOT.relative_to("runtime_data")


def _selection_snapshot(as_of_date: str) -> dict[str, Any]:
    return {
        "as_of_date": as_of_date,
        "stock_selection_by_trader": {
            "stable": {"selected_symbols": ["AAA.SZ", "BBB.SZ"]},
            "trend": {"selected_symbols": ["BBB.SZ"]},
        },
    }


def _fact_payload(as_of_date: str, aaa_score: float, bbb_score: float) -> dict[str, Any]:
    return {
        "as_of_date": as_of_date,
        "fact_map": {
            "AAA.SZ": {
                "schema_version": "distribution_risk_fact_v1",
                "as_of_date": as_of_date,
                "ts_code": "AAA.SZ",
                "risk_score": aaa_score,
                "risk_level": "high" if aaa_score >= 60 else "medium",
                "confidence_score": 0.8,
                "confidence_level": "high",
                "structure_distribution_risk_score": aaa_score,
                "dragon_tiger_sell_pressure_score": None,
                "market_confirmation_score": None,
                "hit_reasons": ["structure_distribution_risk_high"],
                "source_dates": {"fact_generated_at": f"{as_of_date}T09:00:00+08:00"},
            },
            "BBB.SZ": {
                "schema_version": "distribution_risk_fact_v1",
                "as_of_date": as_of_date,
                "ts_code": "BBB.SZ",
                "risk_score": bbb_score,
                "risk_level": "low",
                "confidence_score": 0.4,
                "confidence_level": "medium",
                "structure_distribution_risk_score": bbb_score,
                "dragon_tiger_sell_pressure_score": None,
                "market_confirmation_score": None,
                "hit_reasons": [],
                "source_dates": {"fact_generated_at": f"{as_of_date}T09:00:00+08:00"},
            },
        },
    }


def test_generate_distribution_r_track_observation_candidate_builds_feature_rows_with_rolling_stats(
    tmp_path: Path,
) -> None:
    runtime_root = tmp_path / "runtime_data"
    as_of = "2026-05-28"
    _write_json(runtime_root / "stock_selection_history" / f"{as_of}_stock_selection_by_trader.json", _selection_snapshot(as_of))
    _write_json(runtime_root / "distribution_risk_fact_history" / "2026-05-26__demo.json", _fact_payload("2026-05-26", 45.0, 12.0))
    _write_json(runtime_root / "distribution_risk_fact_history" / "2026-05-27__demo.json", _fact_payload("2026-05-27", 65.0, 10.0))
    _write_json(runtime_root / "distribution_risk_fact_history" / "2026-05-28__demo.json", _fact_payload("2026-05-28", 85.0, 8.0))
    _write_json(runtime_root / "distribution_risk_fact_last.json", _fact_payload(as_of, 85.0, 8.0))

    out = generate_distribution_r_track_observation_candidate(
        runtime_root=runtime_root,
        output_root=_research_root_under(runtime_root),
        as_of_date=as_of,
        write=True,
    )

    assert out["schema_version"] == SCHEMA_VERSION
    assert out["producer_version"] == PRODUCER_VERSION
    assert out["status"] == "ready"
    assert out["track_id"] == "r_track"
    assert out["summary"]["row_count_total"] == 3
    assert out["summary"]["high_or_critical_row_count"] == 1
    assert out["ready_for_runtime_profile"] is False
    assert out["ready_for_training_run"] is False

    stable_rows = out["by_trader"]["stable"]["feature_rows"]
    aaa_row = next(row for row in stable_rows if row["symbol"] == "AAA.SZ")
    features = aaa_row["observation_candidate_features"]
    assert round(float(features["rolling_3d_distribution_risk_score_mean"] or 0.0), 4) == round((45.0 + 65.0 + 85.0) / 3.0, 4)
    assert float(features["rolling_3d_distribution_risk_score_max"] or 0.0) == 85.0
    assert int(features["rolling_3d_high_or_critical_days"] or 0) == 2
    assert aaa_row["rolling_window_trade_dates"] == ["2026-05-26", "2026-05-27", "2026-05-28"]
    assert (_research_root_under(runtime_root) / "distribution_r_track_observation_candidate_last.json").exists()
    assert any((_research_root_under(runtime_root) / "distribution_r_track_observation_candidate_history").glob("*.json"))


def test_generate_distribution_r_track_observation_candidate_respects_explicit_watch_list(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    as_of = "2026-05-28"
    _write_json(runtime_root / "stock_selection_history" / f"{as_of}_stock_selection_by_trader.json", _selection_snapshot(as_of))
    _write_json(runtime_root / "distribution_risk_fact_last.json", _fact_payload(as_of, 85.0, 8.0))

    out = generate_distribution_r_track_observation_candidate(
        runtime_root=runtime_root,
        output_root=_research_root_under(runtime_root),
        as_of_date=as_of,
        watch_list_symbols=["BBB.SZ"],
        write=False,
    )

    assert out["selection_scope"]["watch_list_mode"] == "explicit_watch_list"
    assert out["summary"]["row_count_total"] == 2
    assert out["summary"]["high_or_critical_row_count"] == 0
    assert out["by_trader"]["stable"]["selected_symbols"] == ["BBB.SZ"]
    assert out["by_trader"]["trend"]["selected_symbols"] == ["BBB.SZ"]
