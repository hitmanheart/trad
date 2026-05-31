"""
文件路径：tests/unit/zservices/preflight/test_distribution_risk_fact_service.py
文件名：test_distribution_risk_fact_service.py
文件职责：验证 `distribution_risk_fact` 的 research-only 生成、watch_list 聚合与 structure-only 风险事实口径。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from zservices.preflight.distribution_risk_fact_service import (
    PRODUCER_VERSION,
    SCHEMA_VERSION,
    generate_distribution_risk_fact_report,
)


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _snapshot_payload(*, trade_date: str = "2026-05-29") -> dict[str, Any]:
    return {
        "schema_version": "distribution_risk_daily_snapshot_v1",
        "producer_version": "distribution_risk_daily_snapshot_service_v1",
        "generated_at": "2026-05-30T01:00:00Z",
        "status": "ready",
        "as_of_date": trade_date,
        "research_only": True,
        "formal_use_allowed": False,
        "usage_boundary": "research_only",
        "source_report": {
            "source_mode": "structure_intent_fullscope",
            "report_path": "runtime_data/tmp/structure_intent_fullscope/structure_intent_report_last.json",
            "report_generated_at": "2026-05-30T01:00:00Z",
            "report_run_id": "demo_run",
            "source_trade_date": trade_date,
        },
        "symbol_snapshot_map": {
            "688347.SH": {
                "as_of_date": trade_date,
                "ts_code": "688347.SH",
                "structure_distribution_risk_score": 76.0,
                "structure_distribution_risk_level": "high",
                "source_trade_date": trade_date,
                "producer_version": "distribution_risk_daily_snapshot_service_v1",
                "diagnostics": {
                    "source_mode": "structure_intent_fullscope",
                    "score_confidence": 0.74,
                    "label_confidence": 0.81,
                    "risk_flags": ["distribution_risk_warning"],
                    "context_tags": ["watch_list"],
                    "freshness_days": 0,
                },
            },
            "002407.SZ": {
                "as_of_date": trade_date,
                "ts_code": "002407.SZ",
                "structure_distribution_risk_score": 24.0,
                "structure_distribution_risk_level": "low",
                "source_trade_date": trade_date,
                "producer_version": "distribution_risk_daily_snapshot_service_v1",
                "diagnostics": {
                    "source_mode": "structure_intent_fullscope",
                    "score_confidence": 0.65,
                    "label_confidence": 0.61,
                    "risk_flags": [],
                    "context_tags": [],
                    "freshness_days": 1,
                },
            },
        },
    }


def test_generate_distribution_risk_fact_report_uses_explicit_watch_list(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    _write_json(runtime_root / "distribution_risk_daily_snapshot_last.json", _snapshot_payload())

    out = generate_distribution_risk_fact_report(
        input_root=runtime_root,
        output_root=runtime_root,
        watch_list_symbols=["688347.SH", "MISSING.SH"],
        write=True,
    )

    assert out["schema_version"] == SCHEMA_VERSION
    assert out["producer_version"] == PRODUCER_VERSION
    assert out["status"] == "ready"
    assert out["watch_list"]["mode"] == "explicit_watch_list"
    assert out["summary"]["fact_count"] == 1
    assert out["summary"]["missing_from_snapshot_count"] == 1
    assert out["missing_symbols"] == ["MISSING.SH"]
    fact = out["fact_map"]["688347.SH"]
    assert fact["risk_score"] == 76.0
    assert fact["risk_level"] == "high"
    assert fact["confidence_score"] == 0.74
    assert fact["confidence_level"] == "high"
    assert fact["source_dates"]["structure_trade_date"] == "2026-05-29"
    assert fact["usage_boundary"] == "research_only"
    assert (runtime_root / "distribution_risk_fact_last.json").exists()
    assert any((runtime_root / "distribution_risk_fact_history").glob("*.json"))


def test_generate_distribution_risk_fact_report_auto_merges_selection_and_account_symbols(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    _write_json(runtime_root / "distribution_risk_daily_snapshot_last.json", _snapshot_payload())
    _write_json(
        runtime_root / "stock_selection_history" / "2026-05-29_stock_selection_by_trader.json",
        {
            "as_of_date": "2026-05-29",
            "stock_selection_by_trader": {
                "stable": {"selected_symbols": ["688347.SH"]},
                "trend": {"selected_symbols": ["002407.SZ", "688347.SH"]},
            },
        },
    )
    _write_json(
        runtime_root / "accounting" / "account_snapshot_last.json",
        {
            "as_of_date": "2026-05-29",
            "positions": {
                "002407.SZ": {"shares": 100.0, "cost_price": 10.0},
                "000001.SZ": {"shares": 200.0, "cost_price": 12.0},
            },
        },
    )

    out = generate_distribution_risk_fact_report(
        input_root=runtime_root,
        output_root=runtime_root,
        as_of_date="2026-05-29",
        write=False,
    )

    assert out["watch_list"]["mode"] == "auto_candidate_plus_account"
    assert out["watch_list"]["resolved_count"] == 3
    assert out["summary"]["fact_count"] == 2
    assert out["summary"]["missing_from_snapshot_count"] == 1
    assert "688347.SH" in out["fact_map"]
    assert "002407.SZ" in out["fact_map"]
    assert out["missing_symbols"] == ["000001.SZ"]
    low_fact = out["fact_map"]["002407.SZ"]
    assert low_fact["risk_score"] == 24.0
    assert low_fact["confidence_score"] == 0.46
    assert low_fact["confidence_level"] == "medium"
    assert low_fact["data_freshness"] == 1


def test_generate_distribution_risk_fact_report_uses_snapshot_history_for_as_of_date(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    _write_json(
        runtime_root / "distribution_risk_daily_snapshot_history" / "2026-05-28__demo.json",
        _snapshot_payload(trade_date="2026-05-28"),
    )

    out = generate_distribution_risk_fact_report(
        input_root=runtime_root,
        output_root=runtime_root,
        as_of_date="2026-05-28",
        watch_list_symbols=["688347.SH"],
        write=False,
    )

    assert out["as_of_date"] == "2026-05-28"
    assert out["input_sources"]["distribution_risk_daily_snapshot"].endswith("2026-05-28__demo.json")
    assert out["fact_map"]["688347.SH"]["source_dates"]["structure_trade_date"] == "2026-05-28"


def test_generate_distribution_risk_fact_report_blends_dragon_tiger_and_market_confirmation(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    repo_root = tmp_path
    _write_json(runtime_root / "distribution_risk_daily_snapshot_last.json", _snapshot_payload())
    dragon_tiger_path = (
        repo_root
        / "trad_data"
        / "unified"
        / "raw"
        / "dragon_tiger"
        / "20260529_dragon_tiger.csv"
    )
    dragon_tiger_path.parent.mkdir(parents=True, exist_ok=True)
    dragon_tiger_path.write_text(
        "\n".join(
            [
                "trade_date,ts_code,name,close,pct_change,turnover_rate,amount,l_sell,l_buy,l_amount,net_amount,net_rate,amount_rate,float_values,reason",
                "2026-05-29,688347.SH,AAA,20.0,1.0,2.0,1000000,800000,100000,900000,700000,0.7,0.9,3000000,net_sell",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    _write_json(
        runtime_root / "market_breadth_daily_last.json",
        {
            "as_of_date": "2026-05-29",
            "breadth": 0.24,
            "health_state": "deteriorating",
            "market_state_crosscheck": {"signal": "RED"},
        },
    )
    _write_json(
        runtime_root / "sector_resonance_daily_last.json",
        {
            "as_of_date": "2026-05-29",
            "status": "ready",
            "latest": {
                "sector_heat_resonance_score": -0.3,
                "sector_breadth_ratio": 0.18,
                "sector_concentration_hhi": 0.01,
            },
        },
    )

    out = generate_distribution_risk_fact_report(
        input_root=runtime_root,
        output_root=runtime_root,
        as_of_date="2026-05-29",
        watch_list_symbols=["688347.SH"],
        write=False,
    )

    fact = out["fact_map"]["688347.SH"]
    assert fact["dragon_tiger_sell_pressure_score"] is not None
    assert fact["market_confirmation_score"] is not None
    assert fact["risk_score"] == 90.0
    assert fact["risk_level"] == "critical"
    assert fact["source_dates"]["dragon_tiger_trade_date"] == "2026-05-29"
    assert fact["source_dates"]["market_trade_date"] == "2026-05-29"
    assert fact["metadata"]["fact_mode"] == "multi_source_research_only"
    assert fact["metadata"]["dragon_tiger_present"] is True
