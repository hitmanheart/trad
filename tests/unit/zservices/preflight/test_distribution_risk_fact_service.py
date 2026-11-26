"""
文件路径：tests/unit/zservices/preflight/test_distribution_risk_fact_service.py
文件名：test_distribution_risk_fact_service.py
文件职责：验证 `distribution_risk_fact` 的 research-only 生成、watch_list 聚合与 structure-only 风险事实口径。
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import date, timedelta
from pathlib import Path
from typing import Any, TypeGuard, get_type_hints

import pytest

from zservices.preflight.distribution_risk_fact_service import (
    PRODUCER_VERSION,
    SCHEMA_VERSION,
    DistributionRiskFactReport,
    generate_distribution_risk_fact_report,
)


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _is_json_dict(value: object) -> TypeGuard[dict[str, object]]:
    return isinstance(value, dict) and all(isinstance(key, str) for key in value)


def _json_object(parent: Mapping[str, object], key: str) -> dict[str, object]:
    value = parent[key]
    assert _is_json_dict(value)
    return value


def _json_string_list(parent: Mapping[str, object], key: str) -> list[str]:
    value = parent[key]
    assert isinstance(value, list) and all(isinstance(item, str) for item in value)
    return value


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


def _write_index_minute_30m_csv(root: Path, symbol: str, *, trade_date: str = "2026-05-28") -> None:
    root.mkdir(parents=True, exist_ok=True)
    closes = [100.0, 99.0, 98.5, 97.5, 96.5, 95.5, 94.5, 93.5]
    slots = ["09:30", "10:00", "10:30", "11:00", "13:00", "13:30", "14:00", "14:30"]
    lines = ["ts_code,trade_time,close,open,high,low,vol,amount"]
    for idx, close in enumerate(closes):
        open_price = close + 0.5 if idx == 0 else closes[idx - 1]
        high = max(open_price, close) + 0.8
        low = min(open_price, close) - 0.8
        lines.append(
            f"{symbol},{trade_date} {slots[idx]}:00,{close},{open_price},{high},{low},1,1000"
        )
    (root / f"{symbol}_minute_30m.csv").write_text("\n".join(lines), encoding="utf-8")


def _write_index_csv(root: Path, symbol: str, closes: list[float], *, start: date = date(2026, 1, 1)) -> None:
    root.mkdir(parents=True, exist_ok=True)
    lines = ["symbol,date,close,open,high,low,pre_close,change,pct_chg,volume,amount"]
    for idx, close in enumerate(closes):
        day = start + timedelta(days=idx)
        lines.append(f"{symbol},{day.isoformat()},{close},{close},{close},{close},{close},0,0,1,1.0")
    (root / f"{symbol}_daily.csv").write_text("\n".join(lines), encoding="utf-8")


def test_distribution_risk_fact_report_public_return_contract_is_typed() -> None:
    assert get_type_hints(generate_distribution_risk_fact_report)["return"] is DistributionRiskFactReport


def _write_index_minute_30m_multiday_csv(root: Path, symbol: str, *, trade_dates: list[str]) -> None:
    root.mkdir(parents=True, exist_ok=True)
    closes = [100.0, 99.0, 98.0, 97.0, 96.0, 95.0, 94.0, 93.0]
    slots = ["09:30", "10:00", "10:30", "11:00", "13:00", "13:30", "14:00", "14:30"]
    lines = ["ts_code,trade_time,close,open,high,low,vol,amount"]
    for trade_date in trade_dates:
        for idx, close in enumerate(closes):
            open_price = close + 0.5 if idx == 0 else closes[idx - 1]
            high = max(open_price, close) + 0.8
            low = min(open_price, close) - 0.8
            lines.append(
                f"{symbol},{trade_date} {slots[idx]}:00,{close},{open_price},{high},{low},1,1000"
            )
    (root / f"{symbol}_minute_30m.csv").write_text("\n".join(lines), encoding="utf-8")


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
    snapshot_path = out["input_sources"]["distribution_risk_daily_snapshot"]
    assert isinstance(snapshot_path, str) and snapshot_path.endswith("2026-05-28__demo.json")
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
        runtime_root / "market_breadth_daily_history" / "2026-05-29_sample_market_breadth_daily.json",
        {
            "as_of_date": "2026-05-29",
            "breadth": 0.24,
            "health_state": "deteriorating",
            "market_state_crosscheck": {"signal": "RED"},
        },
    )
    _write_json(
        runtime_root / "sector_resonance_daily_history" / "2026-05-29_sector_resonance_daily.json",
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


@pytest.mark.parametrize("as_of_date", ["2026-05-29", None])
def test_distribution_risk_fact_rejects_cross_date_market_inputs(tmp_path: Path, as_of_date: str | None) -> None:
    runtime_root = tmp_path / "runtime_data"
    _write_json(runtime_root / "distribution_risk_daily_snapshot_last.json", _snapshot_payload())
    _write_json(
        runtime_root / "market_breadth_daily_last.json",
        {"as_of_date": "2026-06-01", "breadth": 0.24, "health_state": "deteriorating"},
    )
    _write_json(
        runtime_root / "sector_resonance_daily_history" / "2026-05-29_sector_resonance_daily.json",
        {
            "as_of_date": "2026-05-29",
            "source_trade_date": "2026-05-28",
            "latest": {"sector_heat_resonance_score": -0.3, "sector_breadth_ratio": 0.18},
        },
    )

    report = generate_distribution_risk_fact_report(
        input_root=runtime_root,
        as_of_date=as_of_date,
        watch_list_symbols=["688347.SH"],
        write=False,
    )

    assert report["status"] == "ready"
    assert report["as_of_date"] == "2026-05-29"
    assert report["input_sources"]["market_breadth_daily"] is None
    assert report["input_sources"]["sector_resonance_daily"] is None
    assert report["fact_map"]["688347.SH"]["market_confirmation_score"] is None


def test_generate_distribution_risk_fact_report_retires_intraday_confirmation_from_index_minute_30m(
    tmp_path: Path,
) -> None:
    runtime_root = tmp_path / "runtime_data"
    repo_root = tmp_path
    _write_json(runtime_root / "distribution_risk_daily_snapshot_last.json", _snapshot_payload())
    minute_root = repo_root / "trad_data" / "unified" / "raw" / "index" / "minute_30m"
    for symbol in ("000300.SH", "000905.SH", "000852.SH", "399006.SZ"):
        _write_index_minute_30m_csv(minute_root, symbol)

    out = generate_distribution_risk_fact_report(
        input_root=runtime_root,
        output_root=runtime_root,
        as_of_date="2026-05-29",
        watch_list_symbols=["688347.SH"],
        write=False,
    )

    fact = out["fact_map"]["688347.SH"]
    assert fact["market_intraday_confirmation_score"] is None
    assert fact["metadata"]["market_intraday_confirmation_state"] == "retired"
    fact_metadata = _json_object(fact, "metadata")
    assert "market_intraday_confirmation:confirmed_risk_off" not in _json_string_list(fact_metadata, "hit_reasons")
    assert fact["source_dates"]["market_intraday_confirmation_trade_date"] == "2026-05-29"


def test_generate_distribution_risk_fact_report_adds_l2_second_stage_candidate_evidence(
    tmp_path: Path,
) -> None:
    runtime_root = tmp_path / "runtime_data"
    repo_root = tmp_path
    _write_json(runtime_root / "distribution_risk_daily_snapshot_last.json", _snapshot_payload(trade_date="2026-04-15"))
    _write_json(
        runtime_root / "distribution_risk_fact_history" / "2026-04-14__demo.json",
        {
            "schema_version": "distribution_risk_fact_report_v1",
            "producer_version": "distribution_risk_fact_service_v1",
            "generated_at": "2026-04-14T12:00:00Z",
            "status": "ready",
            "as_of_date": "2026-04-14",
            "fact_map": {
                "688347.SH": {
                    "metadata": {"relative_isolation_check": "confirmed"},
                }
            },
        },
    )
    _write_json(
        runtime_root / "distribution_risk_fact_history" / "2026-04-15__demo.json",
        {
            "schema_version": "distribution_risk_fact_report_v1",
            "producer_version": "distribution_risk_fact_service_v1",
            "generated_at": "2026-04-15T12:00:00Z",
            "status": "ready",
            "as_of_date": "2026-04-15",
            "fact_map": {
                "688347.SH": {
                    "metadata": {"relative_isolation_check": "isolated"},
                }
            },
        },
    )
    daily_root = repo_root / "trad_data" / "unified" / "raw" / "index" / "daily"
    minute_root = repo_root / "trad_data" / "unified" / "raw" / "index" / "minute_30m"
    closes = [2000.0 + idx * 10.0 for idx in range(120)]
    for symbol in ("000300.SH", "000905.SH", "000852.SH", "399006.SZ"):
        _write_index_csv(daily_root, symbol, closes)
        _write_index_minute_30m_multiday_csv(minute_root, symbol, trade_dates=["2026-04-13", "2026-04-14"])

    out = generate_distribution_risk_fact_report(
        input_root=runtime_root,
        output_root=runtime_root,
        as_of_date="2026-04-15",
        watch_list_symbols=["688347.SH"],
        write=False,
    )

    evidence = out["l2_second_stage_candidate_evidence"]
    assert evidence["status"] == "retired"
    assert evidence["review_status"] == "retired"
    assert evidence["history_day_count"] == 0
    coverage = _json_object(evidence, "coverage")
    false_positive_proxy = _json_object(evidence, "false_positive_proxy")
    assert coverage["index_ready_rate_mean"] is None
    assert false_positive_proxy["proxy_definition"] == "retired_idx_mins_permission_unavailable"
    assert evidence["usage_boundary"] == "retired/no_future_use"
