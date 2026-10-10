"""
文件路径：tests/unit/zservices/test_trading_plan_generation_reentry_governance.py
文件名：test_trading_plan_generation_reentry_governance.py
文件职责：验证 risk_capped 场景下的最小恢复治理分层，确保系统只在证据足够时恢复买入。
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from zservices.trading.trading_plan_generation_service_modules import (
    trading_plan_generation_service_generate as mod,
)


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _dict_or_empty(value: object) -> dict:
    if not value:
        return {}
    assert isinstance(value, dict)
    return value


def _require_dict(value: object) -> dict:
    assert isinstance(value, dict)
    return value


def _base_risk_capped() -> dict:
    return {
        "status": "risk_capped",
        "reasons": ["peak_drawdown_breached:0.150000>=0.100000"],
        "max_position_size": 0.05,
        "effective_position_limit": 0.05,
        "risk_score": 0.6,
        "trade_permissions": {
            "allow_new_buy": True,
            "allow_reduce_sell": True,
            "allow_hold": True,
            "permission_mode": "capped_reentry",
        },
        "evidence": {
            "peak_drawdown": 0.15,
            "daily_drawdown": 0.0,
            "daily_loss": 0.0,
            "thresholds": {
                "max_peak_drawdown": 0.10,
            },
        },
    }


def _sector_snapshot(*, nonnull: int, turnover: int, nonzero: int, selection_count: int = 10) -> dict:
    return {
        "stock_selection_by_trader": {
            "stable": {
                "selection_count": selection_count,
                "diagnostics": {
                    "sector_features": {
                        "sector_pct_nonnull": nonnull,
                        "sector_turnover_nonnull": turnover,
                        "sector_count_nonzero": nonzero,
                    }
                },
            }
        }
    }


def test_replay_without_market_env_evidence_keeps_risk_capped_account_waiting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading.production_aligned_replay_service import build_replay_plan_generation_config

    monkeypatch.chdir(tmp_path)
    replay_config = build_replay_plan_generation_config(generated_plan_root=tmp_path / "plans")
    monkeypatch.setattr(mod, "_load_recent_account_recovery_evidence", lambda **_kwargs: {"tier": "strong"})
    monkeypatch.setattr(mod, "_load_sector_reentry_evidence_from_snapshot", lambda **_kwargs: {"tier": "strong"})

    out = _require_dict(mod._apply_reentry_governance_to_risk_hard_limits(
        as_of_date="2026-01-08",
        cfg=SimpleNamespace(max_position_size=0.1),
        base_risk_hard_limits=_base_risk_capped(),
        market_env_evidence=replay_config.market_env_evidence_override,
        account_config={},
        snapshot={},
        trader_type="stable",
    ))

    permissions = _dict_or_empty(out.get("trade_permissions"))
    reentry = _dict_or_empty(_dict_or_empty(out.get("evidence")).get("reentry_governance"))
    assert permissions["allow_new_buy"] is False
    assert permissions["allow_reduce_sell"] is True
    assert reentry["stage"] == "wait"
    assert _dict_or_empty(reentry.get("market_recovery"))["status"] == "missing"


def test_reentry_governance_keeps_sell_only_when_recovery_evidence_is_weak(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    _write_json(
        tmp_path / "runtime_data" / "accounting" / "account_snapshot_history" / "2026-01-07_account_snapshot.json",
        {"current_portfolio_value": 82.0},
    )
    out = _require_dict(mod._apply_reentry_governance_to_risk_hard_limits(
        as_of_date="2026-01-08",
        cfg=SimpleNamespace(max_position_size=0.1),
        base_risk_hard_limits=_base_risk_capped(),
        market_env_evidence={
            "status": "success",
            "risk_level": "high",
            "environment": "trend_down",
            "trend_direction": "downward",
            "confidence": 0.6,
            "trend_strength": 0.3,
        },
        account_config={"risk_inputs": {"current_portfolio_value": 80.0}},
        snapshot=_sector_snapshot(nonnull=10, turnover=10, nonzero=8),
        trader_type="stable",
    ))
    permissions = _dict_or_empty(out.get("trade_permissions"))
    assert out.get("status") == "risk_capped"
    assert float(out.get("effective_position_limit") or 0.0) == 0.0
    assert permissions.get("allow_new_buy") is False
    assert permissions.get("allow_reduce_sell") is True
    assert permissions.get("permission_mode") == "sell_only"
    evidence = _dict_or_empty(out.get("evidence"))
    reentry = _dict_or_empty(evidence.get("reentry_governance"))
    assert reentry.get("stage") == "wait"


def test_reentry_governance_enters_l1_when_account_and_market_stop_worsening(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    _write_json(
        tmp_path / "runtime_data" / "accounting" / "account_snapshot_history" / "2026-01-06_account_snapshot.json",
        {"current_portfolio_value": 78.0},
    )
    _write_json(
        tmp_path / "runtime_data" / "accounting" / "account_snapshot_history" / "2026-01-07_account_snapshot.json",
        {"current_portfolio_value": 79.0},
    )
    out = _require_dict(mod._apply_reentry_governance_to_risk_hard_limits(
        as_of_date="2026-01-08",
        cfg=SimpleNamespace(max_position_size=0.1),
        base_risk_hard_limits=_base_risk_capped(),
        market_env_evidence={
            "status": "success",
            "risk_level": "medium",
            "environment": "neutral",
            "trend_direction": "sideways",
            "confidence": 0.3,
            "trend_strength": 0.05,
        },
        account_config={"risk_inputs": {"current_portfolio_value": 80.0}},
        snapshot=_sector_snapshot(nonnull=3, turnover=3, nonzero=2),
        trader_type="stable",
    ))
    permissions = _dict_or_empty(out.get("trade_permissions"))
    assert permissions.get("allow_new_buy") is True
    assert permissions.get("permission_mode") == "capped_reentry_l1"
    assert float(out.get("effective_position_limit") or 0.0) == 0.05
    evidence = _dict_or_empty(out.get("evidence"))
    reentry = _dict_or_empty(evidence.get("reentry_governance"))
    assert reentry.get("stage") == "l1"
    assert float(reentry.get("l1_probe_position_limit") or 0.0) == 0.05


def test_reentry_governance_enters_l2_when_market_account_and_sector_are_stronger(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    _write_json(
        tmp_path / "runtime_data" / "accounting" / "account_snapshot_history" / "2026-01-05_account_snapshot.json",
        {"current_portfolio_value": 76.0},
    )
    _write_json(
        tmp_path / "runtime_data" / "accounting" / "account_snapshot_history" / "2026-01-06_account_snapshot.json",
        {"current_portfolio_value": 78.0},
    )
    _write_json(
        tmp_path / "runtime_data" / "accounting" / "account_snapshot_history" / "2026-01-07_account_snapshot.json",
        {"current_portfolio_value": 79.5},
    )
    out = _require_dict(mod._apply_reentry_governance_to_risk_hard_limits(
        as_of_date="2026-01-08",
        cfg=SimpleNamespace(max_position_size=0.1),
        base_risk_hard_limits=_base_risk_capped(),
        market_env_evidence={
            "status": "success",
            "risk_level": "low",
            "environment": "neutral",
            "trend_direction": "upward",
            "confidence": 0.8,
            "trend_strength": 0.12,
        },
        account_config={"risk_inputs": {"current_portfolio_value": 80.0}},
        snapshot=_sector_snapshot(nonnull=10, turnover=10, nonzero=8),
        trader_type="stable",
    ))
    permissions = _dict_or_empty(out.get("trade_permissions"))
    assert permissions.get("allow_new_buy") is True
    assert permissions.get("permission_mode") == "capped_reentry_l2"
    assert float(out.get("effective_position_limit") or 0.0) == 0.05
    evidence = _dict_or_empty(out.get("evidence"))
    reentry = _dict_or_empty(evidence.get("reentry_governance"))
    assert reentry.get("stage") == "l2"


def test_reentry_governance_skips_non_risk_capped_status() -> None:
    out = _require_dict(mod._apply_reentry_governance_to_risk_hard_limits(
        as_of_date="2026-01-08",
        cfg=SimpleNamespace(max_position_size=0.1),
        base_risk_hard_limits={
            "status": "risk_blocked",
            "effective_position_limit": 0.0,
            "trade_permissions": {
                "allow_new_buy": False,
                "allow_reduce_sell": True,
                "allow_hold": True,
                "permission_mode": "sell_only",
            },
        },
        market_env_evidence={"status": "success"},
        account_config={"risk_inputs": {"current_portfolio_value": 80.0}},
        snapshot=None,
        trader_type="stable",
    ))
    permissions = _dict_or_empty(out.get("trade_permissions"))
    assert out.get("status") == "risk_blocked"
    assert permissions.get("permission_mode") == "sell_only"


def test_reentry_governance_allows_l1_probe_when_account_has_been_flat_for_days(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    for d in ["2026-01-05", "2026-01-06", "2026-01-07", "2026-01-08"]:
        _write_json(
            tmp_path / "runtime_data" / "accounting" / "account_snapshot_history" / f"{d}_account_snapshot.json",
            {"current_portfolio_value": 80.0, "positions": {}},
        )
    out = _require_dict(mod._apply_reentry_governance_to_risk_hard_limits(
        as_of_date="2026-01-08",
        cfg=SimpleNamespace(max_position_size=0.1),
        base_risk_hard_limits=_base_risk_capped(),
        market_env_evidence={
            "status": "success",
            "risk_level": "medium",
            "environment": "neutral",
            "trend_direction": "sideways",
            "confidence": 0.2,
            "trend_strength": 0.01,
        },
        account_config={"risk_inputs": {"current_portfolio_value": 80.0}},
        snapshot=_sector_snapshot(nonnull=10, turnover=10, nonzero=8),
        trader_type="stable",
    ))
    permissions = _dict_or_empty(out.get("trade_permissions"))
    evidence = _dict_or_empty(out.get("evidence"))
    reentry = _dict_or_empty(evidence.get("reentry_governance"))
    assert permissions.get("allow_new_buy") is True
    assert permissions.get("permission_mode") == "capped_reentry_l1"
    assert float(out.get("effective_position_limit") or 0.0) == 0.05
    assert float(reentry.get("l1_probe_position_limit") or 0.0) == 0.05
    account_recovery = _dict_or_empty(reentry.get("account_recovery"))
    assert account_recovery.get("reason") == "account_flat_after_derisking_ready_for_probe"
    assert bool(account_recovery.get("empty_account_probe_ready")) is True


def test_reentry_governance_low_confidence_trend_down_does_not_force_wait(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    _write_json(
        tmp_path / "runtime_data" / "accounting" / "account_snapshot_history" / "2026-01-06_account_snapshot.json",
        {"current_portfolio_value": 78.0, "positions": {"600000.SH": 100}},
    )
    _write_json(
        tmp_path / "runtime_data" / "accounting" / "account_snapshot_history" / "2026-01-07_account_snapshot.json",
        {"current_portfolio_value": 79.0, "positions": {"600000.SH": 100}},
    )
    out = _require_dict(mod._apply_reentry_governance_to_risk_hard_limits(
        as_of_date="2026-01-08",
        cfg=SimpleNamespace(max_position_size=0.1),
        base_risk_hard_limits=_base_risk_capped(),
        market_env_evidence={
            "status": "success",
            "risk_level": "medium",
            "environment": "trend_down",
            "trend_direction": "sideways",
            "confidence": 0.28,
            "trend_strength": 0.02,
        },
        account_config={"risk_inputs": {"current_portfolio_value": 80.0}},
        snapshot=_sector_snapshot(nonnull=10, turnover=10, nonzero=8),
        trader_type="stable",
    ))
    permissions = _dict_or_empty(out.get("trade_permissions"))
    evidence = _dict_or_empty(out.get("evidence"))
    reentry = _dict_or_empty(evidence.get("reentry_governance"))
    market_recovery = _dict_or_empty(reentry.get("market_recovery"))
    assert permissions.get("allow_new_buy") is True
    assert permissions.get("permission_mode") == "capped_reentry_l1"
    assert market_recovery.get("tier") == "healing"
    assert market_recovery.get("reason") == "market_env_low_confidence_noop"
    market_env_behavior_gate = _dict_or_empty(market_recovery.get("market_env_behavior_gate"))
    assert market_env_behavior_gate.get("allowed") is False


def test_reentry_governance_softens_just_over_2x_peak_drawdown_when_stable(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    _write_json(
        tmp_path / "runtime_data" / "accounting" / "account_snapshot_history" / "2026-01-06_account_snapshot.json",
        {"current_portfolio_value": 79.8, "positions": {"600000.SH": 100}},
    )
    _write_json(
        tmp_path / "runtime_data" / "accounting" / "account_snapshot_history" / "2026-01-07_account_snapshot.json",
        {"current_portfolio_value": 79.9, "positions": {"600000.SH": 100}},
    )
    base = _base_risk_capped()
    base["evidence"]["peak_drawdown"] = 0.205
    out = _require_dict(mod._apply_reentry_governance_to_risk_hard_limits(
        as_of_date="2026-01-08",
        cfg=SimpleNamespace(max_position_size=0.1),
        base_risk_hard_limits=base,
        market_env_evidence={
            "status": "success",
            "risk_level": "medium",
            "environment": "neutral",
            "trend_direction": "sideways",
            "confidence": 0.3,
            "trend_strength": 0.02,
        },
        account_config={"risk_inputs": {"current_portfolio_value": 79.9}},
        snapshot=_sector_snapshot(nonnull=10, turnover=10, nonzero=8),
        trader_type="stable",
    ))
    permissions = _dict_or_empty(out.get("trade_permissions"))
    evidence = _dict_or_empty(out.get("evidence"))
    reentry = _dict_or_empty(evidence.get("reentry_governance"))
    account_recovery = _dict_or_empty(reentry.get("account_recovery"))
    assert permissions.get("allow_new_buy") is True
    assert permissions.get("permission_mode") == "capped_reentry_l1"
    assert account_recovery.get("tier") == "healing"
    assert account_recovery.get("reason") == "deep_drawdown_but_stabilizing"


def test_account_recovery_evidence_uses_shared_helper_and_preserves_rebound_payload(tmp_path, monkeypatch) -> None:
    from zservices.trading import trading_plan_generation_shared as shared

    assert mod._load_recent_account_recovery_evidence is shared.load_recent_account_recovery_evidence

    monkeypatch.chdir(tmp_path)
    _write_json(
        tmp_path / "runtime_data" / "accounting" / "account_snapshot_history" / "2026-01-06_account_snapshot.json",
        {"current_portfolio_value": 76.0, "positions": {"600000.SH": 100}},
    )
    _write_json(
        tmp_path / "runtime_data" / "accounting" / "account_snapshot_history" / "2026-01-07_account_snapshot.json",
        {"current_portfolio_value": 79.0, "positions": {"600000.SH": 100, "000001.SZ": 200}},
    )

    out = mod._load_recent_account_recovery_evidence(
        as_of_date="2026-01-08",
        account_config={"risk_inputs": {"current_portfolio_value": 80.0, "positions_symbol_count": 3}},
        base_risk_hard_limits=_base_risk_capped(),
    )

    assert out["status"] == "success"
    assert out["tier"] == "strong"
    assert out["reason"] == "account_rebounded_from_recent_low"
    assert out["rows_used"] == 3
    assert out["latest_as_of_date"] == "2026-01-08"
    assert out["current_portfolio_value"] == 80.0
    assert out["recent_low_portfolio_value"] == 76.0
    assert out["positions_symbol_count"] == 3
    sources = out["sources"]
    assert isinstance(sources, list)
    assert sources[-1] == "account_config.risk_inputs"


def test_account_recovery_evidence_uses_explicit_isolated_history_without_formal_fallback(tmp_path, monkeypatch) -> None:
    from zservices.trading import trading_plan_generation_shared as shared

    monkeypatch.chdir(tmp_path)
    formal_history = tmp_path / "runtime_data" / "accounting" / "account_snapshot_history"
    isolated_history = tmp_path / "research" / "account_snapshot_history"
    _write_json(
        formal_history / "2026-01-07_account_snapshot.json",
        {"current_portfolio_value": 120.0, "positions": {"FORMAL.SZ": 100}},
    )
    _write_json(
        isolated_history / "2026-01-06_account_snapshot.json",
        {"current_portfolio_value": 76.0, "positions": {"RESEARCH.SZ": 100}},
    )
    _write_json(
        isolated_history / "2026-01-07_account_snapshot.json",
        {"current_portfolio_value": 79.0, "positions": {"RESEARCH.SZ": 100}},
    )

    out = shared.load_recent_account_recovery_evidence(
        as_of_date="2026-01-08",
        account_config={
            "risk_inputs": {"current_portfolio_value": 80.0, "positions_symbol_count": 1},
            "account_recovery_evidence_history_dir": str(isolated_history),
        },
        base_risk_hard_limits=_base_risk_capped(),
    )

    assert out["status"] == "success"
    assert out["recent_low_portfolio_value"] == 76.0
    sources = out["sources"]
    assert isinstance(sources, list)
    assert all("runtime_data/accounting" not in str(source).replace("\\", "/") for source in sources)
    assert any("research/account_snapshot_history" in str(source).replace("\\", "/") for source in sources)


def test_sector_reentry_evidence_uses_shared_helper_and_preserves_default_aggregation() -> None:
    from zservices.trading import trading_plan_generation_shared as shared

    assert mod._load_sector_reentry_evidence_from_snapshot is shared.load_sector_reentry_evidence_from_snapshot

    snapshot = {
        "stock_selection_by_trader": {
            "stable": {
                "selection_count": 10,
                "diagnostics": {
                    "sector_features": {
                        "sector_pct_nonnull": 10,
                        "sector_turnover_nonnull": 10,
                        "sector_count_nonzero": 8,
                    }
                },
            },
            "trend": {
                "selection_count": 10,
                "diagnostics": {
                    "sector_features": {
                        "sector_pct_nonnull": 8,
                        "sector_turnover_nonnull": 8,
                        "sector_count_nonzero": 4,
                    }
                },
            },
        }
    }

    out = mod._load_sector_reentry_evidence_from_snapshot(snapshot=snapshot, trader_type="default")

    assert out["status"] == "success"
    assert out["tier"] == "strong"
    assert out["reason"] == "sector_features_well_covered"
    assert out["coverage_ratio"] == 0.9
    assert out["turnover_ratio"] == 0.9
    nonzero_ratio = out["nonzero_ratio"]
    assert isinstance(nonzero_ratio, (int, float))
    assert abs(nonzero_ratio - 0.6) < 1e-12
    assert out["traders_checked"] == ["stable", "trend", "opportunistic", "explorer"]


def test_market_recovery_evidence_uses_shared_helper_and_preserves_thresholds() -> None:
    from zservices.trading import trading_plan_generation_shared as shared

    assert mod._evaluate_market_recovery_evidence is shared.evaluate_market_recovery_evidence

    out = mod._evaluate_market_recovery_evidence(
        market_env_evidence={
            "status": "success",
            "risk_level": "low",
            "environment": "trend_up",
            "trend_direction": "up",
            "confidence": 0.72,
            "trend_strength": 0.08,
        }
    )

    assert out["status"] == "success"
    assert out["tier"] == "strong"
    assert out["reason"] == "market_recovery_confirmed"
    assert out["hard_risk_off_thresholds"] == {
        "env_confidence_floor": 0.65,
        "env_trend_strength_floor": 0.03,
        "trend_confidence_floor": 0.65,
        "trend_trend_strength_floor": 0.10,
    }
