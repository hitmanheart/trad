"""
文件路径：tests/unit/zservices/preflight/test_distribution_t_track_plan_adjustment_service.py
文件名：test_distribution_t_track_plan_adjustment_service.py
文件职责：验证 `P2-T1` research-only 盘前修订的 fail-closed、baseline/default 边界与最小 target_position 调整语义。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from zservices.preflight.distribution_t_track_plan_adjustment_service import (
    PRODUCER_VERSION,
    SCHEMA_VERSION,
    generate_distribution_t_track_plan_adjustment,
)


def _require_mapping(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return value


def _require_strings(value: object) -> list[str]:
    assert isinstance(value, list)
    assert all(isinstance(item, str) for item in value)
    return value


def _require_int(value: object) -> int:
    assert isinstance(value, int)
    return value


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _baseline_plan() -> dict[str, Any]:
    return {
        "plan_metadata": {
            "as_of_date": "2026-05-30",
            "trader_type": "default",
            "generated_at": "2026-05-29T17:30:00+08:00",
            "generator_id": "demo:baseline",
            "plan_type": "official",
        },
        "trading_plan": {
            "orders": [
                {
                    "symbol": "002407.SZ",
                    "action": "buy",
                    "action_type": "buy",
                    "quantity": 100,
                    "price": 20.0,
                    "value": 2000.0,
                    "owner_trader": "trend",
                    "seat_id": "trend",
                    "policy_scope": "seat",
                },
                {
                    "symbol": "300001.SZ",
                    "action": "buy",
                    "action_type": "buy",
                    "quantity": 100,
                    "price": 10.0,
                    "value": 1000.0,
                    "owner_trader": "stable",
                    "seat_id": "stable",
                    "policy_scope": "seat",
                },
            ],
            "status": "success",
            "total_value": 3000.0,
            "source": "signal_converter",
        },
        "signals": [
            {
                "symbol": "688347.SH",
                "target_position": 0.5,
                "current_position": 0.5,
                "delta_target_position": 0.0,
                "local_intended_target_position_before_position_sizing": 0.5,
                "reasoning": "baseline held",
                "has_position": True,
                "owner_trader": "trend",
                "seat_id": "trend",
                "seat_action_mode": "held_keep",
                "current_symbol_position": {
                    "symbol": "688347.SH",
                    "owner_trader": "trend",
                    "seat_id": "trend",
                    "shares_total": 100.0,
                    "sellable_shares": 100.0,
                    "locked_shares_today": 0.0,
                    "avg_cost": 50.0,
                    "has_position": True,
                },
            },
            {
                "symbol": "002407.SZ",
                "target_position": 0.3,
                "current_position": 0.0,
                "delta_target_position": 0.3,
                "local_intended_target_position_before_position_sizing": 0.3,
                "reasoning": "baseline candidate",
                "has_position": False,
                "owner_trader": "trend",
                "seat_id": "trend",
                "seat_action_mode": "active_buy",
            },
            {
                "symbol": "300001.SZ",
                "target_position": 0.2,
                "current_position": 0.0,
                "delta_target_position": 0.2,
                "local_intended_target_position_before_position_sizing": 0.2,
                "reasoning": "baseline candidate 2",
                "has_position": False,
                "owner_trader": "stable",
                "seat_id": "stable",
                "seat_action_mode": "active_buy",
            },
        ],
        "diagnostics": {},
    }


def _baseline_plan_no_signals() -> dict[str, Any]:
    payload = _baseline_plan()
    payload["signals"] = []
    payload["trading_plan"] = {
        "orders": [],
        "status": "no_signals",
        "total_value": 0.0,
        "source": "signal_converter",
    }
    return payload


def _fact_payload() -> dict[str, Any]:
    return {
        "schema_version": "distribution_risk_fact_report_v1",
        "producer_version": "distribution_risk_fact_service_v1",
        "generated_at": "2026-05-30T00:30:00Z",
        "status": "ready",
        "as_of_date": "2026-05-29",
        "research_only": True,
        "formal_use_allowed": False,
        "usage_boundary": "research_only",
        "fact_map": {
            "688347.SH": {
                "schema_version": "distribution_risk_fact_v1",
                "as_of_date": "2026-05-29",
                "ts_code": "688347.SH",
                "risk_score": 78.0,
                "risk_level": "high",
                "confidence_score": 0.8,
                "confidence_level": "high",
                "structure_distribution_risk_score": 78.0,
                "dragon_tiger_sell_pressure_score": None,
                "market_confirmation_score": None,
                "hit_reasons": ["structure_distribution_risk_high"],
                "source_dates": {"structure_trade_date": "2026-05-29", "fact_generated_at": "2026-05-30T00:30:00Z"},
                "data_freshness": 0,
                "usage_boundary": "research_only",
                "metadata": {},
            },
            "002407.SZ": {
                "schema_version": "distribution_risk_fact_v1",
                "as_of_date": "2026-05-29",
                "ts_code": "002407.SZ",
                "risk_score": 92.0,
                "risk_level": "critical",
                "confidence_score": 0.9,
                "confidence_level": "high",
                "structure_distribution_risk_score": 92.0,
                "dragon_tiger_sell_pressure_score": None,
                "market_confirmation_score": None,
                "hit_reasons": ["structure_distribution_risk_critical"],
                "source_dates": {"structure_trade_date": "2026-05-29", "fact_generated_at": "2026-05-30T00:30:00Z"},
                "data_freshness": 0,
                "usage_boundary": "research_only",
                "metadata": {},
            },
        },
    }


def _write_calendar(repo_root: Path) -> None:
    _write_text(
        repo_root / "trad_data" / "unified" / "trading_calendar.csv",
        "cal_date,is_open\n20260529,1\n20260530,1\n",
    )


def _write_dragon_tiger_snapshot(repo_root: Path, *, trade_date: str = "20260529", rows: str = "") -> None:
    header = "trade_date,ts_code,name,close,pct_change,turnover_rate,amount,l_sell,l_buy,l_amount,net_amount,net_rate,amount_rate,float_values,reason\n"
    _write_text(
        repo_root / "trad_data" / "unified" / "raw" / "dragon_tiger" / f"{trade_date}_dragon_tiger.csv",
        header + rows,
    )


def test_generate_distribution_t_track_plan_adjustment_fail_closed_when_dragon_tiger_not_ready(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    repo_root = tmp_path
    plan_root = tmp_path / "reports" / "trader_plans"
    _write_calendar(repo_root)
    _write_json(runtime_root / "distribution_risk_fact_last.json", _fact_payload())
    _write_json(plan_root / "2026-05-30" / "trading_plan_baseline.json", _baseline_plan())

    out = generate_distribution_t_track_plan_adjustment(
        as_of_date="2026-05-30",
        runtime_root=runtime_root,
        plan_root=plan_root,
        repo_root=repo_root,
        write=True,
    )

    assert out["schema_version"] == SCHEMA_VERSION
    assert out["producer_version"] == PRODUCER_VERSION
    assert out["status"] == "failed_closed_to_baseline"
    adjustment = _require_mapping(out["distribution_plan_adjustment"])
    assert adjustment["adjustment_status"] == "failed_closed_to_baseline"
    assert adjustment["final_plan_path"] == ""
    assert str(adjustment["adopted_formal_plan_path"]).endswith("trading_plan_baseline.json")
    assert not (plan_root / "2026-05-30" / "trading_plan_final.json").exists()
    assert (runtime_root / "distribution_plan_adjustment_last.json").exists()


def test_generate_distribution_t_track_plan_adjustment_generates_research_final_and_keeps_default_on_baseline(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    repo_root = tmp_path
    plan_root = tmp_path / "reports" / "trader_plans"
    _write_calendar(repo_root)
    _write_dragon_tiger_snapshot(
        repo_root,
        rows="2026-05-29,002407.SZ,多氟多,20.0,1.0,2.0,1000000,800000,100000,900000,700000,0.7,0.9,3000000,net_sell\n",
    )
    _write_json(runtime_root / "distribution_risk_fact_last.json", _fact_payload())
    _write_json(plan_root / "2026-05-30" / "trading_plan_baseline.json", _baseline_plan())

    out = generate_distribution_t_track_plan_adjustment(
        as_of_date="2026-05-30",
        runtime_root=runtime_root,
        plan_root=plan_root,
        repo_root=repo_root,
        write=True,
    )

    assert out["status"] == "ready"
    adjustment = _require_mapping(out["distribution_plan_adjustment"])
    assert adjustment["adjustment_status"] == "final_generated_research_only"
    assert str(adjustment["adopted_formal_plan_path"]).endswith("trading_plan_baseline.json")
    preview_path = Path(str(adjustment["final_plan_path"]))
    assert preview_path == plan_root / "2026-05-30" / "distribution_t_track_preview.json"
    assert not (preview_path.parent / "trading_plan_final.json").exists()
    input_artifacts = _require_mapping(out["input_artifacts"])
    fact_snapshot_path = str(input_artifacts.get("distribution_risk_fact_snapshot") or "")
    assert "distribution_plan_adjustment_input_snapshots/distribution_risk_fact/2026-05-30__" in fact_snapshot_path
    assert "002407.SZ" in _require_strings(adjustment["blocked_symbols"])
    assert "688347.SH" in _require_strings(adjustment["adjusted_symbols"])
    assert (plan_root / "2026-05-30" / "trading_plan_baseline.json").exists()
    assert Path(fact_snapshot_path).exists()
    frozen_fact = json.loads(Path(fact_snapshot_path).read_text(encoding="utf-8"))
    assert frozen_fact["fact_map"]["002407.SZ"]["risk_level"] == "critical"
    metadata = _require_mapping(adjustment["metadata"])
    assert metadata["distribution_risk_fact_snapshot_path"] == fact_snapshot_path
    final_payload = json.loads(preview_path.read_text(encoding="utf-8"))
    final_signals = {row["symbol"]: row for row in final_payload["signals"]}
    assert final_signals["688347.SH"]["target_position"] == 0.425
    assert final_signals["002407.SZ"]["target_position"] == 0.0
    final_orders = final_payload["trading_plan"]["orders"]
    assert [row["symbol"] for row in final_orders] == ["300001.SZ"]


def test_generate_distribution_t_track_plan_adjustment_prefers_explicit_watch_list(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    repo_root = tmp_path
    plan_root = tmp_path / "reports" / "trader_plans"
    _write_calendar(repo_root)
    _write_dragon_tiger_snapshot(repo_root)
    _write_json(runtime_root / "distribution_risk_fact_last.json", _fact_payload())
    _write_json(plan_root / "2026-05-30" / "trading_plan_baseline.json", _baseline_plan())

    out = generate_distribution_t_track_plan_adjustment(
        as_of_date="2026-05-30",
        runtime_root=runtime_root,
        plan_root=plan_root,
        repo_root=repo_root,
        watch_list_symbols=["002407.SZ"],
        write=True,
    )

    adjustment = _require_mapping(out["distribution_plan_adjustment"])
    assert adjustment["blocked_symbols"] == ["002407.SZ"]
    assert adjustment["adjusted_symbols"] == ["002407.SZ"]
    preview_path = Path(str(adjustment["final_plan_path"]))
    final_payload = json.loads(preview_path.read_text(encoding="utf-8"))
    final_signals = {row["symbol"]: row for row in final_payload["signals"]}
    assert final_signals["688347.SH"]["target_position"] == 0.5
    assert final_signals["002407.SZ"]["target_position"] == 0.0


def test_generate_distribution_t_track_plan_adjustment_no_signals_day_stays_baseline_only(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    repo_root = tmp_path
    plan_root = tmp_path / "reports" / "trader_plans"
    _write_calendar(repo_root)
    _write_dragon_tiger_snapshot(repo_root)
    _write_json(plan_root / "2026-05-30" / "trading_plan_baseline.json", _baseline_plan_no_signals())

    out = generate_distribution_t_track_plan_adjustment(
        as_of_date="2026-05-30",
        runtime_root=runtime_root,
        plan_root=plan_root,
        repo_root=repo_root,
        write=True,
    )

    assert out["status"] == "baseline_only"
    adjustment = _require_mapping(out["distribution_plan_adjustment"])
    assert adjustment["adjustment_status"] == "baseline_only"
    assert adjustment["final_plan_path"] == ""


def test_generate_distribution_t_track_plan_adjustment_emits_no_adjustment_diagnostics(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    repo_root = tmp_path
    plan_root = tmp_path / "reports" / "trader_plans"
    _write_calendar(repo_root)
    _write_dragon_tiger_snapshot(repo_root)
    fact_payload = _fact_payload()
    fact_payload["fact_map"]["688347.SH"]["risk_level"] = "low"
    fact_payload["fact_map"]["688347.SH"]["risk_score"] = 20.0
    fact_payload["fact_map"]["002407.SZ"]["risk_level"] = "medium"
    fact_payload["fact_map"]["002407.SZ"]["risk_score"] = 40.0
    _write_json(runtime_root / "distribution_risk_fact_last.json", fact_payload)
    baseline = _baseline_plan()
    baseline["signals"][0]["target_position"] = 0.3
    baseline["signals"][1]["target_position"] = 0.0
    _write_json(plan_root / "2026-05-30" / "trading_plan_baseline.json", baseline)

    out = generate_distribution_t_track_plan_adjustment(
        as_of_date="2026-05-30",
        runtime_root=runtime_root,
        plan_root=plan_root,
        repo_root=repo_root,
        write=False,
    )

    adjustment = _require_mapping(out["distribution_plan_adjustment"])
    diff_summary = _require_mapping(adjustment["diff_summary"])
    diag = _require_mapping(diff_summary["no_adjustment_diagnostics"])
    assert out["status"] == "baseline_only"
    assert _require_int(diag["positive_target_signal_count"]) == 1
    assert _require_int(diag["positive_target_medium_count"]) == 0
    assert _require_int(diag["zero_target_medium_or_higher_count"]) == 1
    reason_codes = _require_strings(diag["reason_codes"])
    assert "no_positive_target_with_medium_or_higher_risk" in reason_codes
    assert "medium_or_higher_risk_only_on_zero_target_signals" in reason_codes


def test_generate_distribution_t_track_plan_adjustment_accepts_compact_dragon_tiger_trade_date(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    repo_root = tmp_path
    plan_root = tmp_path / "reports" / "trader_plans"
    _write_calendar(repo_root)
    _write_dragon_tiger_snapshot(
        repo_root,
        rows="20260529,002407.SZ,多氟多,20.0,1.0,2.0,1000000,800000,100000,900000,700000,0.7,0.9,3000000,net_sell\n",
    )
    _write_json(runtime_root / "distribution_risk_fact_last.json", _fact_payload())
    _write_json(plan_root / "2026-05-30" / "trading_plan_baseline.json", _baseline_plan())

    out = generate_distribution_t_track_plan_adjustment(
        as_of_date="2026-05-30",
        runtime_root=runtime_root,
        plan_root=plan_root,
        repo_root=repo_root,
        write=False,
    )

    assert out["status"] == "ready"
    dragon_tiger_readiness = _require_mapping(out["dragon_tiger_readiness"])
    assert dragon_tiger_readiness["ready"] is True
    assert dragon_tiger_readiness["file_max_trade_date"] == "2026-05-29"


@pytest.mark.parametrize(
    ("snapshot", "reason"),
    [
        ("trade_date,ts_code\n20260528,002407.SZ\n20260529,600036.SH\n", "dragon_tiger_snapshot_trade_date_mismatch"),
        ("trade_date,ts_code\n,002407.SZ\n20260529,600036.SH\n", "dragon_tiger_snapshot_trade_date_mismatch"),
        ("trade_date,name\n20260529,company\n", "dragon_tiger_snapshot_columns_missing"),
    ],
)
def test_t_track_keeps_baseline_when_dragon_tiger_file_identity_is_invalid(
    tmp_path: Path, snapshot: str, reason: str,
) -> None:
    runtime_root = tmp_path / "runtime_data"
    plan_root = tmp_path / "reports" / "trader_plans"
    _write_calendar(tmp_path)
    _write_text(tmp_path / "trad_data/unified/raw/dragon_tiger/20260529_dragon_tiger.csv", snapshot)
    _write_json(runtime_root / "distribution_risk_fact_last.json", _fact_payload())
    _write_json(plan_root / "2026-05-30" / "trading_plan_baseline.json", _baseline_plan())

    out = generate_distribution_t_track_plan_adjustment(
        as_of_date="2026-05-30", runtime_root=runtime_root, plan_root=plan_root,
        repo_root=tmp_path, write=False,
    )

    assert out["status"] == "failed_closed_to_baseline"
    dragon_tiger_readiness = _require_mapping(out["dragon_tiger_readiness"])
    assert dragon_tiger_readiness["ready"] is False
    assert dragon_tiger_readiness["reason"] == reason


def test_generate_distribution_t_track_plan_adjustment_supports_formal_candidate_boundary(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    repo_root = tmp_path
    plan_root = tmp_path / "reports" / "trader_plans"
    _write_calendar(repo_root)
    _write_dragon_tiger_snapshot(
        repo_root,
        rows="2026-05-29,002407.SZ,多氟多,20.0,1.0,2.0,1000000,800000,100000,900000,700000,0.7,0.9,3000000,net_sell\n",
    )
    _write_json(runtime_root / "distribution_risk_fact_last.json", _fact_payload())
    _write_json(plan_root / "2026-05-30" / "trading_plan_baseline.json", _baseline_plan())
    formal_path = plan_root / "2026-05-30" / "trading_plan_final.json"
    _write_json(formal_path, _baseline_plan())
    formal_bytes = formal_path.read_bytes()

    out = generate_distribution_t_track_plan_adjustment(
        as_of_date="2026-05-30",
        runtime_root=runtime_root,
        plan_root=plan_root,
        repo_root=repo_root,
        usage_boundary="formal_candidate",
        write=True,
    )

    assert out["research_only"] is False
    assert out["formal_use_allowed"] is False
    assert out["usage_boundary"] == "formal_candidate"
    adjustment = _require_mapping(out["distribution_plan_adjustment"])
    assert adjustment["usage_boundary"] == "formal_candidate"
    assert adjustment["adjustment_status"] == "final_generated_research_only"
    assert str(adjustment["adopted_formal_plan_path"]).endswith("trading_plan_baseline.json")
    preview_path = Path(str(adjustment["final_plan_path"]))
    assert preview_path != formal_path
    assert preview_path.is_file()
    assert formal_path.read_bytes() == formal_bytes
    baseline_payload = json.loads((plan_root / "2026-05-30" / "trading_plan_baseline.json").read_text(encoding="utf-8"))
    assert baseline_payload["signals"][1]["target_position"] == 0.3


def test_generate_distribution_t_track_plan_adjustment_prefers_explicit_fact_history_path(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    repo_root = tmp_path
    plan_root = tmp_path / "reports" / "trader_plans"
    _write_calendar(repo_root)
    _write_dragon_tiger_snapshot(
        repo_root,
        rows="2026-05-29,002407.SZ,多氟多,20.0,1.0,2.0,1000000,800000,100000,900000,700000,0.7,0.9,3000000,net_sell\n",
    )
    explicit_fact = _fact_payload()
    latest_fact = _fact_payload()
    latest_fact["fact_map"] = {}
    explicit_fact_path = runtime_root / "distribution_risk_fact_history" / "2026-05-29__older.json"
    _write_json(explicit_fact_path, explicit_fact)
    _write_json(runtime_root / "distribution_risk_fact_last.json", latest_fact)
    _write_json(plan_root / "2026-05-30" / "trading_plan_baseline.json", _baseline_plan())

    out = generate_distribution_t_track_plan_adjustment(
        as_of_date="2026-05-30",
        runtime_root=runtime_root,
        plan_root=plan_root,
        repo_root=repo_root,
        distribution_risk_fact_path=explicit_fact_path,
        write=False,
    )

    adjustment = _require_mapping(out["distribution_plan_adjustment"])
    assert out["status"] == "ready"
    input_sources = _require_mapping(out["input_sources"])
    metadata = _require_mapping(adjustment["metadata"])
    assert input_sources["distribution_risk_fact"] == explicit_fact_path.as_posix()
    assert metadata["distribution_risk_fact_path"] == explicit_fact_path.as_posix()
    assert "002407.SZ" in _require_strings(adjustment["blocked_symbols"])


def test_generate_distribution_t_track_plan_adjustment_formal_active_keeps_final_as_adopted_formal_plan(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    repo_root = tmp_path
    plan_root = tmp_path / "reports" / "trader_plans"
    _write_calendar(repo_root)
    _write_dragon_tiger_snapshot(
        repo_root,
        rows="2026-05-29,002407.SZ,多氟多,20.0,1.0,2.0,1000000,800000,100000,900000,700000,0.7,0.9,3000000,net_sell\n",
    )
    _write_json(runtime_root / "distribution_risk_fact_last.json", _fact_payload())
    _write_json(plan_root / "2026-05-30" / "trading_plan_baseline.json", _baseline_plan())

    out = generate_distribution_t_track_plan_adjustment(
        as_of_date="2026-05-30",
        runtime_root=runtime_root,
        plan_root=plan_root,
        repo_root=repo_root,
        usage_boundary="formal_active",
        write=True,
    )

    assert out["research_only"] is False
    assert out["formal_use_allowed"] is True
    assert out["usage_boundary"] == "formal_active"
    adjustment = _require_mapping(out["distribution_plan_adjustment"])
    assert adjustment["usage_boundary"] == "formal_active"
    assert adjustment["adjustment_status"] == "final_applied_formal"
    assert str(adjustment["adopted_formal_plan_path"]).endswith("trading_plan_final.json")
    final_payload = json.loads((plan_root / "2026-05-30" / "trading_plan_final.json").read_text(encoding="utf-8"))
    baseline_payload = json.loads((plan_root / "2026-05-30" / "trading_plan_baseline.json").read_text(encoding="utf-8"))
    assert final_payload != baseline_payload
    final_signals = {row["symbol"]: row for row in final_payload["signals"]}
    assert final_signals["688347.SH"]["target_position"] == 0.425
    assert final_signals["002407.SZ"]["target_position"] == 0.0
    baseline_signals = {row["symbol"]: row for row in baseline_payload["signals"]}
    assert baseline_signals["688347.SH"]["target_position"] == 0.5
    assert baseline_signals["002407.SZ"]["target_position"] == 0.3
