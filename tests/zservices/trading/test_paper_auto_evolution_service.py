# tests/zservices/trading/test_paper_auto_evolution_service.py

from __future__ import annotations

import json
from pathlib import Path

import pytest


def _write_json(path: Path, payload: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _minimal_tuning_report(*, window_end: str, portfolio_days: int) -> dict[str, object]:
    # Keep the shape aligned with runtime_data/trading_policy_tuning_last.json.
    baseline = {
        "status": "ok",
        "candidate": {"cash_shift": 0.0, "turnover_scale": 1.0, "entry_delta_shift": 0.0},
        "score": 0.020,
        "turnover_ratio": 1.00,
        "metrics_basic": {"success": True, "max_drawdown": -0.02},
        "execution_diagnostics": {"portfolio_days": int(portfolio_days)},
        "facts_only": True,
    }
    best = {
        "status": "ok",
        "candidate": {"cash_shift": 0.0, "turnover_scale": 0.8, "entry_delta_shift": 0.0},
        "score": 0.023,  # +15% vs baseline
        "turnover_ratio": 0.80,
        "metrics_basic": {"success": True, "max_drawdown": -0.018},
        "execution_diagnostics": {"portfolio_days": int(portfolio_days)},
        "facts_only": True,
    }
    return {
        "run_id": "stub",
        "generated_at": "2026-01-01T00:00:00Z",
        "status": "ok",
        "window_end": str(window_end),
        "best": dict(best),
        "results": [dict(baseline), dict(best)],
        "facts_only": True,
    }


def _as_object_dict(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        return {}
    return {key: item for key, item in value.items() if isinstance(key, str)}


def test_paper_auto_evolution_applies_when_gates_pass(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)

    # Static configs (git-tracked in real repo; temp in test).
    _write_json(
        Path("config/system/trading_policy_config.json"),
        {
            "schema_version": 1,
            "policy_version": "tp_policy_v1",
            "turnover_definition": "daily_turnover = trade_value / nav",
            "risk_level_defaults": {
                "low": {"target_cash_ratio": 0.10, "max_daily_turnover_buy": 0.20, "max_daily_turnover_sell": 0.25, "entry_delta_score": 0.05},
                "medium": {"target_cash_ratio": 0.20, "max_daily_turnover_buy": 0.15, "max_daily_turnover_sell": 0.20, "entry_delta_score": 0.07},
                "high": {"target_cash_ratio": 0.35, "max_daily_turnover_buy": 0.10, "max_daily_turnover_sell": 0.15, "entry_delta_score": 0.10},
            },
            "take_profit_ladder": [{"profit_pct": 0.15, "sell_fraction": 0.3333333333}],
        },
    )
    _write_json(
        Path("config/system/paper_auto_evolution_config.json"),
        {
            "schema_version": 1,
            "enabled": True,
            "min_portfolio_days": 20,
            "early_days_threshold": 60,
            "min_rel_improve": 0.05,
            "min_rel_improve_early": 0.10,
            "max_turnover_ratio_rel": 1.15,
            "max_drawdown_worsen_abs": 0.002,
            "apply_trading_policy": True,
        },
    )

    _write_json(
        Path("runtime_data/trading_policy_tuning_last.json"),
        _minimal_tuning_report(window_end="2026-01-31", portfolio_days=58),
    )

    # Step-2 强流程：需要人工 ack 才允许落地 paper_active。
    _write_json(
        Path("runtime_data/manual_review_ack.json"),
        {
            "version": 1,
            "ack": {
                "paper_auto_evolution:2026-01-31": {"ack_at": "2026-02-03T00:00:00+00:00", "note": "ok"},
            },
        },
    )

    from zservices.trading.paper_auto_evolution_service import (
        ACTIVE_POLICY_PATH,
        STATE_LAST_PATH,
        maybe_apply_paper_auto_evolution,
    )

    out = maybe_apply_paper_auto_evolution(write=True)
    assert out.get("status") == "applied"
    assert ACTIVE_POLICY_PATH.exists()
    assert STATE_LAST_PATH.exists()

    active = json.loads(ACTIVE_POLICY_PATH.read_text(encoding="utf-8"))
    assert isinstance(active, dict)
    assert "risk_level_defaults" in active
    assert str(active.get("policy_version") or "").endswith("_paper_auto_2026-01-31")


def test_paper_auto_evolution_requires_manual_ack(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """无 ack 时应进入 pending_review，且不写入 paper_active/trading_policy_config.json。"""

    monkeypatch.chdir(tmp_path)
    _write_json(Path("config/system/paper_auto_evolution_config.json"), {"enabled": True})
    _write_json(
        Path("runtime_data/trading_policy_tuning_last.json"),
        _minimal_tuning_report(window_end="2026-02-14", portfolio_days=58),
    )

    from zservices.trading.paper_auto_evolution_service import (
        ACTIVE_POLICY_PATH,
        maybe_apply_paper_auto_evolution,
    )

    out = maybe_apply_paper_auto_evolution(write=True)
    assert out.get("status") == "pending_review"
    decision = _as_object_dict(out.get("decision"))
    assert decision.get("reason") == "awaiting_manual_ack"
    assert ACTIVE_POLICY_PATH.exists() is False


def test_paper_auto_evolution_skips_if_already_applied_for_same_window_end(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)

    _write_json(Path("config/system/paper_auto_evolution_config.json"), {"enabled": True})
    _write_json(
        Path("runtime_data/trading_policy_tuning_last.json"),
        _minimal_tuning_report(window_end="2026-02-07", portfolio_days=58),
    )

    # Pre-existing applied state for the same window_end.
    _write_json(
        Path("runtime_data/paper_active/paper_auto_evolution_last.json"),
        {"window_end": "2026-02-07", "decision": {"apply": True}},
    )

    from zservices.trading.paper_auto_evolution_service import maybe_apply_paper_auto_evolution

    out = maybe_apply_paper_auto_evolution(write=True)
    assert out.get("status") == "skipped"
    decision = _as_object_dict(out.get("decision"))
    assert decision.get("reason") == "already_applied_for_window_end"


def test_paper_auto_evolution_ignores_historical_raw_snapshot_gaps_when_current_window_end_gap_repair_is_clean(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)

    _write_json(
        Path("config/system/trading_policy_config.json"),
        {
            "schema_version": 1,
            "policy_version": "tp_policy_v1",
            "risk_level_defaults": {"low": {"target_cash_ratio": 0.1}},
        },
    )
    _write_json(Path("config/system/paper_auto_evolution_config.json"), {"enabled": True})
    _write_json(
        Path("runtime_data/trading_policy_tuning_last.json"),
        _minimal_tuning_report(window_end="2026-02-14", portfolio_days=58),
    )
    _write_json(
        Path("runtime_data/manual_review_ack.json"),
        {"version": 1, "ack": {"paper_auto_evolution:2026-02-14": {"ack_at": "2026-02-15T00:00:00+00:00"}}},
    )
    _write_json(
        Path("runtime_data/raw_snapshot_coverage_last.json"),
        {
            "status": "success",
            "generated_at": "2026-02-15T00:00:00+00:00",
            "summary": {"missing_required_total": 794},
        },
    )
    _write_json(
        Path("runtime_data/required_open_day_snapshot_gap_repair_last.json"),
        {
            "status": "success",
            "generated_at": "2026-02-15T00:00:01+00:00",
            "end_date": "2026-02-14",
            "end_day": "20260214",
            "missing_required_end_day_keys": [],
        },
    )

    from zservices.trading.paper_auto_evolution_service import maybe_apply_paper_auto_evolution

    out = maybe_apply_paper_auto_evolution(write=True)
    assert out.get("status") == "applied"
    decision = _as_object_dict(out.get("decision"))
    assert decision.get("apply") is True


def test_paper_auto_evolution_skips_when_current_window_evidence_is_stale(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    _write_json(Path("config/system/paper_auto_evolution_config.json"), {"enabled": True})
    _write_json(
        Path("runtime_data/trading_policy_tuning_last.json"),
        _minimal_tuning_report(window_end="2026-02-14", portfolio_days=58),
    )
    _write_json(
        Path("runtime_data/raw_snapshot_coverage_last.json"),
        {"status": "success", "summary": {"missing_required_total": 794}},
    )
    _write_json(
        Path("runtime_data/required_open_day_snapshot_gap_repair_last.json"),
        {
            "status": "success",
            "end_day": "20260213",
            "missing_required_end_day_keys": ["ths_industry_moneyflow_snapshot"],
        },
    )

    from zservices.trading.paper_auto_evolution_service import maybe_apply_paper_auto_evolution

    out = maybe_apply_paper_auto_evolution(write=False)

    assert out["status"] == "skipped"
    decision = _as_object_dict(out["decision"])
    assert decision["reason"] == "raw_snapshot_current_window_evidence_stale"
