"""
文件路径：tests/unit/zservices/test_raw_intent_preservation.py
文件名：test_raw_intent_preservation.py
文件职责：
- 保护 downstream / light formal 收口后的 raw-intent preservation 约束；
- 用高层回归测试钉死 TradingPolicy / PositionSizing / RebalanceScheduler
  不得把 raw 的正式策略表达 silently 重写成另一套"第二策略脑"。
"""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import pytest


def _require_mapping(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return {key: item for key, item in value.items() if isinstance(key, str)}


def _require_float(value: object) -> float:
    assert isinstance(value, str | int | float)
    return float(value)


def _require_text_values(value: object) -> list[str]:
    assert isinstance(value, list)
    assert all(isinstance(item, str) for item in value)
    return [item for item in value if isinstance(item, str)]


def _write_index_daily(path: Path, closes: list[float], *, start_day: str = "2026-01-01") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["symbol,date,close,open,high,low,pre_close,change,pct_chg,volume,amount"]
    cur = date.fromisoformat(start_day)
    for i, close in enumerate(closes, start=1):
        d = cur + timedelta(days=i - 1)
        close_value = float(close) * 30.0
        lines.append(
            f"399006.SZ,{d.isoformat()},{close_value:.4f},{close_value:.4f},{close_value:.4f},"
            f"{close_value:.4f},{close_value:.4f},0,0,1,1"
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_trading_policy_keeps_all_raw_buy_symbols_positive_under_normal_day_gross_cap() -> None:
    from zservices.trading.trading_policy_service import apply_trading_policy

    class _Cfg:
        max_position_size = 0.9
        target_gross_exposure = 0.5

    adjusted, diag = apply_trading_policy(
        as_of_date="2026-05-08",
        cfg=_Cfg(),
        signals={
            "AAA": {"target_position": 0.30, "policy_entry_score": 0.95},
            "BBB": {"target_position": 0.30, "policy_entry_score": 0.40},
            "CCC": {"target_position": 0.30, "policy_entry_score": 0.10},
        },
        market_env_evidence={"risk_level": "low"},
        market_regime_evidence={
            "position_cap_4_state_read": {
                "bucket_4_state": "normal",
                "used_for_behavior": True,
            }
        },
        portfolio={"cash": 100000.0, "total_value": 100000.0, "positions": {}},
        shares_by_symbol={},
        policy_config_override={
            "schema_version": 1,
            "policy_version": "test_policy",
            "turnover_definition": "daily_turnover = trade_value / nav",
            "risk_level_defaults": {
                "low": {
                    "target_cash_ratio": 0.0,
                    "max_daily_turnover_buy": 1.0,
                    "max_daily_turnover_sell": 1.0,
                    "entry_delta_score": 0.0,
                }
            },
            "idle_cash_deployment": {
                "enabled": False,
                "min_cash_ratio_above_target": 0.0,
                "deployment_fraction": 1.0,
                "max_daily_turnover_buy_cap": 1.0,
                "min_cash_buffer_ratio": 0.0,
                "max_daily_turnover_buy_cap_by_risk": {"low": 1.0},
                "max_gross_exposure_by_risk": {"low": 1.0},
            },
        },
    )

    budgets = _require_mapping(diag["budgets"])
    strategy = _require_mapping(budgets["gross_exposure_cap_strategy"])
    assert strategy.get("mode") == "proportional_buy_delta_compress"
    assert set(adjusted.keys()) == {"AAA", "BBB", "CCC"}
    assert abs(sum(_require_float(_require_mapping(adjusted[sym])["target_position"]) for sym in adjusted) - 0.5) < 1e-9
    for sym in ("AAA", "BBB", "CCC"):
        adjusted_row = _require_mapping(adjusted[sym])
        assert _require_float(adjusted_row["target_position"]) > 0.0
        assert str(adjusted_row.get("override_reason") or "") == "trading_policy_target_gross_exposure_cap"


def test_trading_policy_turnover_buy_budget_cap_is_diagnostics_only_and_keeps_raw_targets() -> None:
    from zservices.trading.trading_policy_service import apply_trading_policy

    class _Cfg:
        max_position_size = 0.9
        target_gross_exposure = 1.0

    adjusted, diag = apply_trading_policy(
        as_of_date="2026-05-08",
        cfg=_Cfg(),
        signals={
            "AAA": {"target_position": 0.20, "policy_entry_score": 0.95},
            "BBB": {"target_position": 0.20, "policy_entry_score": 0.60},
            "CCC": {"target_position": 0.20, "policy_entry_score": 0.30},
        },
        market_env_evidence={"risk_level": "low"},
        market_regime_evidence={
            "position_cap_4_state_read": {
                "bucket_4_state": "normal",
                "used_for_behavior": True,
            }
        },
        portfolio={
            "cash": 100000.0,
            "total_value": 100000.0,
            "positions": {},
            "market_data": {
                "AAA": {"close": 10.0, "last_price": 10.0},
                "BBB": {"close": 10.0, "last_price": 10.0},
                "CCC": {"close": 10.0, "last_price": 10.0},
            },
        },
        shares_by_symbol={},
        policy_config_override={
            "schema_version": 1,
            "policy_version": "test_policy",
            "turnover_definition": "daily_turnover = trade_value / nav",
            "risk_level_defaults": {
                "low": {
                    "target_cash_ratio": 0.0,
                    "max_daily_turnover_buy": 0.30,
                    "max_daily_turnover_sell": 1.0,
                    "entry_delta_score": 0.0,
                }
            },
            "idle_cash_deployment": {
                "enabled": False,
                "min_cash_ratio_above_target": 0.0,
                "deployment_fraction": 1.0,
                "max_daily_turnover_buy_cap": 0.30,
                "min_cash_buffer_ratio": 0.0,
                "max_daily_turnover_buy_cap_by_risk": {"low": 0.30},
                "max_gross_exposure_by_risk": {"low": 1.0},
            },
        },
    )

    effects = _require_mapping(diag["effects"])
    turnover = _require_mapping(effects["turnover_estimated"])
    capped_symbols = effects.get("turnover_buy_budget_capped_symbols") or []

    assert set(adjusted.keys()) == {"AAA", "BBB", "CCC"}
    assert capped_symbols == ["AAA", "BBB", "CCC"]
    assert abs(_require_float(turnover["buy_raw"]) - 0.60) < 1e-9
    assert abs(_require_float(turnover["buy"]) - 0.30) < 1e-9
    boundary = _require_mapping(_require_mapping(diag["budgets"])["turnover_buy_budget_behavior_boundary"])
    assert boundary.get("status") == "diagnostic_only"
    assert boundary.get("used_for_behavior") is False
    for sym in ("AAA", "BBB", "CCC"):
        adjusted_row = _require_mapping(adjusted[sym])
        assert abs(_require_float(adjusted_row["target_position"]) - 0.20) < 1e-9
        assert str(adjusted_row.get("override_reason") or "") == ""


def test_position_sizing_formal_default_market_regime_mode_must_not_amplify_raw_target_from_shadow_candidate(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig
    from zservices.trading.trading_plan_generation_service_modules import trading_plan_generation_service_position_sizing as m

    monkeypatch.setattr(m, "INDEX_DAILY_DIR", tmp_path)
    _write_index_daily(tmp_path / "399006.SZ_daily.csv", [100 + i for i in range(70)])

    out, diag = m._apply_position_sizing_to_signals(
        as_of_date="2026-03-12",
        cfg=TradingPlanGenerationConfig(max_position_size=0.30),
        signals={
            "AAA": {
                "target_position": 0.12,
                "local_intended_target_position_before_position_sizing": 0.12,
                "learning_intent_independent_producer_shadow_sample": {
                    "contract_id": "learning_intent_independent_producer_shadow_v1",
                    "candidate_sample_complete": True,
                    "candidate_outputs": {
                        "local_intended_target_position_before_position_sizing": 0.22,
                        "local_urgency_before_rebalance_scheduler": 0.70,
                        "local_action_intent_before_h3_team_gate_orders": "increase",
                    },
                },
            }
        },
        vol_evidence=None,
        mode_requested="market_regime_position_overlay_v1",
        apply_mode_requested="enforce",
    )

    formal_boundary = _require_mapping(diag["formal_boundary"])
    row = _require_mapping(_require_mapping(diag["per_symbol"])["AAA"])
    assert diag.get("mode_effective") == "market_regime_position_overlay_v1"
    assert formal_boundary.get("target_owner_effective") == "upstream_target_position"
    assert formal_boundary.get("behavior_scope_effective") == "cap_shrink_fail_closed_only"
    assert formal_boundary.get("no_amplify_above_baseline") is True
    assert abs(_require_float(_require_mapping(out["AAA"])["target_position"]) - 0.12) < 1e-9
    assert abs(_require_float(row["final_target_position"]) - 0.12) < 1e-9
    assert "candidate_target_raise_retired_formal_behavior" not in _require_text_values(row["reasons"])


def test_rebalance_scheduler_static_formal_path_only_changes_today_schedule_not_upstream_target_owner() -> None:
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_rebalance_scheduler import (
        _apply_rebalance_scheduler_static_urgency_v1,
    )

    out, diag = _apply_rebalance_scheduler_static_urgency_v1(
        as_of_date="2026-03-02",
        signals={
            "AAA": {
                "target_position": 0.10,
                "policy_entry_score": 0.8,
                "team_score": 1.0,
            }
        },
        current_position_by_symbol={"AAA": 0.00},
        mode_requested="static_urgency_v1",
        apply_mode_requested="enforce",
        max_trade_fraction_per_day=0.5,
    )

    row = _require_mapping(_require_mapping(diag["per_symbol"])["AAA"])
    assert diag.get("mode_effective") == "static_urgency_v1"
    assert diag.get("apply_mode_effective") == "enforce"
    assert row.get("target_position_source") == "upstream_final_target_position"
    assert row.get("local_urgency_source") == "static_urgency_v1_baseline"
    assert abs(_require_float(row["final_target_position"]) - 0.10) < 1e-9
    assert abs(_require_float(row["scheduled_target_today"]) - 0.04) < 1e-9
    assert abs(_require_float(_require_mapping(out["AAA"])["target_position"]) - 0.04) < 1e-9


def test_rebalance_scheduler_successor_enforce_must_only_change_today_schedule_not_final_target_owner() -> None:
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_rebalance_scheduler import (
        apply_rebalance_scheduler,
    )

    signals = {
        "AAA": {
            "target_position": 0.16,
            "local_intended_target_position_before_position_sizing": 0.16,
            "local_urgency_before_rebalance_scheduler": 0.8,
            "policy_entry_score": 0.1,
            "team_score": 1.0,
            "learning_intent_independent_producer_shadow_sample": {
                "status": "independent_producer_shadow_sample_not_released",
                "contract_id": "learning_intent_independent_producer_shadow_v1",
                "candidate_sample_complete": True,
                "candidate_outputs": {
                    "local_intended_target_position_before_position_sizing": 0.28,
                    "local_urgency_before_rebalance_scheduler": 0.64,
                    "local_action_intent_before_h3_team_gate_orders": "increase",
                },
            },
        },
    }

    out, diag = apply_rebalance_scheduler(
        as_of_date="2026-03-02",
        signals=signals,
        current_position_by_symbol={"AAA": 0.00},
        mode_requested="learning_intent_successor_v1",
        apply_mode_requested="enforce",
        candidate_behavior_allowed=True,
        max_trade_fraction_per_day=0.5,
    )

    row = _require_mapping(_require_mapping(diag["per_symbol"])["AAA"])
    assert diag.get("status") == "success"
    assert diag.get("mode_effective") == "learning_intent_successor_v1"
    assert row.get("target_position_source") == "upstream_final_target_position"
    assert abs(_require_float(row["final_target_position"]) - 0.16) < 1e-9
    assert abs(_require_float(row["learning_intent_successor_target_position"]) - 0.28) < 1e-9
    assert abs(_require_float(row["scheduled_target_today"]) - 0.0512) < 1e-9
    adjusted_row = _require_mapping(out["AAA"])
    assert abs(_require_float(adjusted_row["target_position"]) - 0.0512) < 1e-9
    assert abs(_require_float(adjusted_row["target_position"]) - _require_float(row["final_target_position"])) > 1e-9
