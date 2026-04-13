"""
文件路径：tests/unit/zservices/test_trading_plan_generation_reentry_governance.py
文件名：test_trading_plan_generation_reentry_governance.py
文件职责：验证 risk_capped 场景下的最小恢复治理分层，确保系统只在证据足够时恢复买入。
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from zservices.trading.trading_plan_generation_service_modules import (
    trading_plan_generation_service_generate as mod,
)


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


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


def test_reentry_governance_keeps_sell_only_when_recovery_evidence_is_weak(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    _write_json(
        tmp_path / "runtime_data" / "accounting" / "account_snapshot_history" / "2026-01-07_account_snapshot.json",
        {"current_portfolio_value": 82.0},
    )
    out = mod._apply_reentry_governance_to_risk_hard_limits(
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
    )
    permissions = out.get("trade_permissions") or {}
    assert out.get("status") == "risk_capped"
    assert float(out.get("effective_position_limit") or 0.0) == 0.0
    assert permissions.get("allow_new_buy") is False
    assert permissions.get("allow_reduce_sell") is True
    assert permissions.get("permission_mode") == "sell_only"
    reentry = ((out.get("evidence") or {}).get("reentry_governance") or {})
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
    out = mod._apply_reentry_governance_to_risk_hard_limits(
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
    )
    permissions = out.get("trade_permissions") or {}
    assert permissions.get("allow_new_buy") is True
    assert permissions.get("permission_mode") == "capped_reentry_l1"
    assert float(out.get("effective_position_limit") or 0.0) == 0.025
    reentry = ((out.get("evidence") or {}).get("reentry_governance") or {})
    assert reentry.get("stage") == "l1"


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
    out = mod._apply_reentry_governance_to_risk_hard_limits(
        as_of_date="2026-01-08",
        cfg=SimpleNamespace(max_position_size=0.1),
        base_risk_hard_limits=_base_risk_capped(),
        market_env_evidence={
            "status": "success",
            "risk_level": "low",
            "environment": "neutral",
            "trend_direction": "upward",
            "confidence": 0.5,
            "trend_strength": 0.12,
        },
        account_config={"risk_inputs": {"current_portfolio_value": 80.0}},
        snapshot=_sector_snapshot(nonnull=10, turnover=10, nonzero=8),
        trader_type="stable",
    )
    permissions = out.get("trade_permissions") or {}
    assert permissions.get("allow_new_buy") is True
    assert permissions.get("permission_mode") == "capped_reentry_l2"
    assert float(out.get("effective_position_limit") or 0.0) == 0.05
    reentry = ((out.get("evidence") or {}).get("reentry_governance") or {})
    assert reentry.get("stage") == "l2"


def test_reentry_governance_skips_non_risk_capped_status() -> None:
    out = mod._apply_reentry_governance_to_risk_hard_limits(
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
    )
    permissions = out.get("trade_permissions") or {}
    assert out.get("status") == "risk_blocked"
    assert permissions.get("permission_mode") == "sell_only"
