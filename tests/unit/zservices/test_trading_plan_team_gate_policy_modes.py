"""
文件路径：tests/unit/zservices/test_trading_plan_team_gate_policy_modes.py
文件名：test_trading_plan_team_gate_policy_modes.py
文件职责：
- 为 fix-xuangu-3 Phase A 的 team_gate / MarketEnv 权重策略提供回归测试（A5）。
- 重点验证：
  - 权重计算的归一化与边界条件（全亏损/全缺失/单 trader 有数据）不崩溃且可解释；
  - MarketEnv 权重策略的 off/shadow/apply 三种模式语义：
    - off：不读取/不应用（只记录 diagnostics）
    - shadow：读取并记录"将如何调整"，但不改写最终权重（不改变业务语义）
    - apply：在门禁通过时应用；否则自然退化 multiplier=1.0
- 验证"shadow 不改变 default/team 的 signals"（只增加 diagnostics），避免脑裂/静默降级。
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from pathlib import Path

import pytest

from zservices.trading.named_seat_order_execution import NAMED_SEAT_EXECUTION_SEMANTICS


def _require_mapping(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return value


def _write_json(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _make_offline_eval_payload(*, window_end: str, results: Mapping[str, object]) -> dict[str, object]:
    return {
        "schema_id": "unit_test_offline_eval_fixture_not_research_or_production",
        "run_id": "offline_eval_unit_test",
        "generated_at": "2026-02-15T00:00:00Z",
        "window_end": str(window_end),
        "facts_only": False,
        "test_fixture": {
            "is_test_fixture": True,
            "scope": "unit_test_only",
            "not_research_evidence": True,
            "not_production_evidence": True,
            "cleanup_policy": "pytest_tmp_path_auto_removed_after_test",
        },
        "inputs": {
            "evidence_mode": "unit_test_fixture",
            "plan_root": "pytest_tmp_path_unit_test_only",
        },
        "results": dict(results),
    }


def _make_ok_metrics(*, total_return: float, max_drawdown: float) -> dict[str, object]:
    return {"success": True, "total_return": float(total_return), "max_drawdown": float(max_drawdown)}


def _make_effective_25d_row(*, total_return: float, max_drawdown: float) -> dict[str, object]:
    return {
        "candidate": {
            "metrics": _make_ok_metrics(
                total_return=total_return,
                max_drawdown=max_drawdown,
            )
        },
        "baselines": {},
        "universe_drop_ratio": 0.0,
        "plan_coverage_ratio": 1.0,
        "effective_25d_evidence": {
            "status": "ok",
            "days_total": 25,
            "days_with_valid_decision": 25,
            "valid_decision_ratio": 1.0,
        },
    }


def test_weight_smoothing_resets_from_equal_when_previous_ssot_lost_a_seat(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import trading_plan_generation_service as service

    monkeypatch.chdir(tmp_path)
    report_path = tmp_path / "offline_eval.json"
    traders = ["stable", "trend", "opportunistic", "explorer"]
    _write_json(
        report_path,
        _make_offline_eval_payload(
            window_end="2026-07-28",
            results={
                f"{trader}__25": _make_effective_25d_row(
                    total_return=0.04 if trader == "opportunistic" else 0.0,
                    max_drawdown=-0.01,
                )
                for trader in traders
            },
        ),
    )
    _write_json(
        tmp_path / "runtime_data/trading_plan_arbitration_weights_last.json",
        {
            "mode": "offline_eval_applied",
            "execution_semantics": NAMED_SEAT_EXECUTION_SEMANTICS,
            "window_end": "2026-07-27",
            "weights": {
                "stable": 0.33,
                "trend": 0.33,
                "explorer": 0.34,
            },
            "meta": {
                "report_path": "old.json",
                "trader_types": ["stable", "trend", "explorer"],
                "evidence_source": "production_fair25d",
            },
        },
    )
    cfg = service.TradingPlanGenerationConfig(
        enable_offline_eval_weights=True,
        offline_eval_report_path=str(report_path),
        offline_eval_horizon=25,
        offline_eval_max_staleness_trading_days=3650,
        offline_eval_min_evidence_quality=0.0,
        offline_eval_min_data_quality=0.0,
        offline_eval_min_plan_coverage=0.0,
        offline_eval_max_low_quality_traders=0,
        offline_eval_weight_ema_alpha=0.2,
        offline_eval_weight_max_delta_per_update=0.1,
    )

    weights, diag = service.load_trader_weights_from_offline_eval(
        cfg=cfg,
        trader_types=traders,
        as_of_date="2026-07-29",
    )

    assert str(diag.get("smoothing_reset_reason") or "") == "previous_weight_trader_set_mismatch"
    assert set(weights) == set(traders)
    assert all(0.20 < weight < 0.30 for weight in weights.values())
    assert abs(sum(weights.values()) - 1.0) < 1e-12


def test_same_fair25d_evidence_updates_weight_ssot_only_once(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import trading_plan_generation_service as service

    monkeypatch.chdir(tmp_path)
    report_path = tmp_path / "offline_eval.json"
    traders = ["stable", "trend", "opportunistic", "explorer"]
    _write_json(
        report_path,
        _make_offline_eval_payload(
            window_end="2026-07-28",
            results={
                f"{trader}__25": _make_effective_25d_row(
                    total_return=0.03 if trader == "explorer" else 0.0,
                    max_drawdown=-0.01,
                )
                for trader in traders
            },
        ),
    )
    cfg = service.TradingPlanGenerationConfig(
        enable_offline_eval_weights=True,
        offline_eval_report_path=str(report_path),
        offline_eval_horizon=25,
        offline_eval_max_staleness_trading_days=3650,
        offline_eval_min_evidence_quality=0.0,
        offline_eval_min_data_quality=0.0,
        offline_eval_min_plan_coverage=0.0,
        offline_eval_max_low_quality_traders=0,
        offline_eval_weight_ema_alpha=0.2,
        offline_eval_weight_max_delta_per_update=0.1,
    )

    first_weights, first_diag = service.load_trader_weights_from_offline_eval(
        cfg=cfg,
        trader_types=traders,
        as_of_date="2026-07-29",
    )
    first_history = list((tmp_path / "runtime_data/trading_plan_arbitration_weights_history").glob("*.json"))
    second_weights, second_diag = service.load_trader_weights_from_offline_eval(
        cfg=cfg,
        trader_types=traders,
        as_of_date="2026-07-30",
    )
    second_history = list((tmp_path / "runtime_data/trading_plan_arbitration_weights_history").glob("*.json"))

    assert not bool(first_diag.get("idempotent_weight_reuse"))
    assert bool(second_diag.get("idempotent_weight_reuse"))
    assert first_weights == second_weights
    assert len(first_history) == 1
    assert len(second_history) == 1


def test_research_fair25d_requires_effective_evidence_for_every_trader() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_arbitration_weights as weights,
    )

    results: dict[str, object] = {
        "stable__25": {"effective_25d_evidence": {"status": "ok"}},
        "explorer__25": {"effective_25d_evidence": {"status": "insufficient"}},
    }

    assert not weights._has_effective_fair25d_evidence(
        results=results,
        trader_types=["stable", "explorer"],
    )
    results["explorer__25"] = {"effective_25d_evidence": {"status": "ok"}}
    assert weights._has_effective_fair25d_evidence(
        results=results,
        trader_types=["stable", "explorer"],
    )


def test_research_fair25d_resume_requires_persisted_rolling_account_history(tmp_path: Path) -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_arbitration_weights as weights,
    )

    history_dir = tmp_path / "rolling" / "account_snapshot_history"
    for day_index in range(25):
        _write_json(
            history_dir / f"2026-02-{day_index + 1:02d}_account_snapshot.json",
            {"status": "ok", "as_of_date": f"2026-02-{day_index + 1:02d}"},
        )

    assert weights.has_required_rolling_account_evidence(
        rolling_account={"status": "ok", "account_snapshot_root": str(history_dir.parent)},
        required_execution_days=24,
    )

    (history_dir / "2026-02-25_account_snapshot.json").unlink()
    assert not weights.has_required_rolling_account_evidence(
        rolling_account={"status": "ok", "account_snapshot_root": str(history_dir.parent)},
        required_execution_days=24,
    )


def _write_valid_research_fair25d_plan_root(
    *,
    root: Path,
    traders: list[str],
    invalid_plan: bool = False,
) -> None:
    for day_index in range(25):
        day = root / f"2026-01-{day_index + 1:02d}"
        for trader in traders:
            payload: dict[str, object] = {
                "plan_metadata": {
                    "as_of_date": day.name,
                    "trader_type": trader,
                    "generator_id": "unit_test",
                },
                "trading_plan": {"status": "success", "orders": []},
                "signals": [],
            }
            if invalid_plan and day_index == 0 and trader == traders[0]:
                payload = {"plan_metadata": {}, "trading_plan": {}, "signals": []}
            _write_json(day / f"trading_plan_{trader}.json", payload)


def _write_point_in_time_snapshot_root(*, root: Path, as_of_date: str) -> None:
    """Write the minimum valid selector snapshot provenance for a fair25d fixture."""
    _write_json(
        root / f"{as_of_date}_stock_selection_by_trader.json",
        {
            "as_of_date": as_of_date,
            "candidate_pool_time_alignment": {
                "status": "ok",
                "policy_version": "candidate_pool_point_in_time_v1",
                "as_of_date": as_of_date,
                "stock_pool_source": "historical_stock_pool_v1_replay_adapter",
                "universe_source": "stock_pool_as_of_symbols",
            },
        },
    )


def _make_policy_payload(
    *,
    env_key: str,
    multipliers: dict[str, float],
    sample_count: int = 999,
) -> dict[str, object]:
    # Historical MarketEnv policy payload kept for retired no-op compatibility tests.
    traders_meta = {str(k): {"sample_count": int(sample_count)} for k in multipliers.keys()}
    return {
        "status": "ok",
        "generated_at": "2026-02-15T00:00:00Z",
        "window_end_latest": "2026-02-14",
        "policy": {
            "by_environment": {
                str(env_key): {
                    "multipliers": {str(k): float(v) for k, v in multipliers.items()},
                    "traders": traders_meta,
                }
            }
        },
    }


def test_unit_offline_eval_fixture_is_marked_not_research_or_production(tmp_path: Path) -> None:
    offline_path = tmp_path / "offline_eval.json"
    offline = _make_offline_eval_payload(window_end="2026-02-14", results={})
    _write_json(offline_path, offline)

    persisted = json.loads(offline_path.read_text(encoding="utf-8"))
    marker = persisted.get("test_fixture") or {}
    assert persisted.get("schema_id") == "unit_test_offline_eval_fixture_not_research_or_production"
    assert persisted.get("facts_only") is False
    assert marker.get("is_test_fixture") is True
    assert marker.get("not_research_evidence") is True
    assert marker.get("not_production_evidence") is True
    assert marker.get("cleanup_policy") == "pytest_tmp_path_auto_removed_after_test"
    assert str(persisted.get("run_id")) == "offline_eval_unit_test"
    assert str(offline_path).startswith(str(tmp_path))


def test_offline_eval_reward_prefers_higher_return_and_lower_drawdown(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Reward composition sanity: delta_return up, delta_drawdown down => higher weight."""
    from zservices.trading import trading_plan_generation_service as m

    monkeypatch.chdir(tmp_path)

    offline_path = tmp_path / "offline_eval.json"
    offline = _make_offline_eval_payload(
        window_end="2026-02-14",
        results={
            "stable__60": {
                "candidate": {"metrics": _make_ok_metrics(total_return=0.20, max_drawdown=-0.10)},
                "baselines": {"equal_weight": {"metrics": _make_ok_metrics(total_return=0.00, max_drawdown=-0.20)}},
                "universe_drop_ratio": 0.0,
                "plan_coverage_ratio": 1.0,
            },
            "trend__60": {
                "candidate": {"metrics": _make_ok_metrics(total_return=0.00, max_drawdown=-0.20)},
                "baselines": {"equal_weight": {"metrics": _make_ok_metrics(total_return=0.00, max_drawdown=-0.20)}},
                "universe_drop_ratio": 0.0,
                "plan_coverage_ratio": 1.0,
            },
        },
    )
    for key, row in _require_mapping(offline["results"]).items():
        if not str(key).endswith("__25"):
            continue
        typed_row = _require_mapping(row)
        _require_mapping(typed_row["candidate"])["replay_mode"] = "formal_current_order_based_v1"
        _require_mapping(typed_row["effective_25d_evidence"]).update(
            {
                "days_total": 25,
                "days_with_any_signal": 20,
                "effective_signal_ratio": 0.80,
                "plan_coverage_ratio": 1.0,
            }
        )
    _write_json(offline_path, offline)

    cfg = m.TradingPlanGenerationConfig(
        enable_offline_eval_weights=True,
        offline_eval_report_path=str(offline_path),
        offline_eval_horizon=60,
        offline_eval_max_staleness_trading_days=3650,
        offline_eval_carry_forward_max_staleness_trading_days=3650,
        offline_eval_min_evidence_quality=0.0,
        offline_eval_min_data_quality=0.0,
        offline_eval_min_plan_coverage=0.0,
        offline_eval_max_low_quality_traders=999,
        offline_eval_weight_ema_alpha=1.0,
        offline_eval_weight_max_delta_per_update=1.0,
        market_env_weight_policy_mode="off",
        enable_local_market_data_preflight=False,
    )

    weights, diag = m.load_trader_weights_from_offline_eval(  # noqa: SLF001
        cfg=cfg,
        trader_types=["stable", "trend"],
        as_of_date="2026-02-14",
        market_env_trader_suggestions=None,
    )

    assert abs(sum(weights.values()) - 1.0) < 1e-12
    assert float(weights["stable"]) > float(weights["trend"])
    diag_mapping = _require_mapping(diag)
    me = _require_mapping(diag_mapping["market_env_bias"])
    assert str(me.get("mode") or "") == "off"


def test_offline_eval_team_gate_weights_use_fair25d_only(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Money-impacting Team Gate weights must ignore non-preferred diagnostic horizons."""
    from zservices.trading import trading_plan_generation_service as m

    monkeypatch.chdir(tmp_path)

    offline_path = tmp_path / "offline_eval.json"
    offline = _make_offline_eval_payload(
        window_end="2026-02-14",
        results={
            "stable__25": {
                "candidate": {"metrics": _make_ok_metrics(total_return=0.20, max_drawdown=-0.10)},
                "baselines": {"equal_weight": {"metrics": _make_ok_metrics(total_return=0.00, max_drawdown=-0.10)}},
                "universe_drop_ratio": 0.0,
                "plan_coverage_ratio": 1.0,
                "effective_25d_evidence": {"status": "ok"},
            },
            "trend__25": {
                "candidate": {"metrics": _make_ok_metrics(total_return=0.00, max_drawdown=-0.10)},
                "baselines": {"equal_weight": {"metrics": _make_ok_metrics(total_return=0.00, max_drawdown=-0.10)}},
                "universe_drop_ratio": 0.0,
                "plan_coverage_ratio": 1.0,
                "effective_25d_evidence": {"status": "ok"},
            },
            "stable__60": {
                "candidate": {"metrics": _make_ok_metrics(total_return=-0.20, max_drawdown=-0.30)},
                "baselines": {"equal_weight": {"metrics": _make_ok_metrics(total_return=0.00, max_drawdown=-0.10)}},
                "universe_drop_ratio": 0.0,
                "plan_coverage_ratio": 1.0,
            },
            "trend__60": {
                "candidate": {"metrics": _make_ok_metrics(total_return=0.40, max_drawdown=-0.05)},
                "baselines": {"equal_weight": {"metrics": _make_ok_metrics(total_return=0.00, max_drawdown=-0.10)}},
                "universe_drop_ratio": 0.0,
                "plan_coverage_ratio": 1.0,
            },
        },
    )
    for trader in ["stable", "trend"]:
        row = _require_mapping(_require_mapping(offline["results"])[f"{trader}__25"])
        candidate = _require_mapping(row["candidate"])
        candidate["replay_mode"] = "formal_current_order_based_v1"
        candidate["execution_semantics"] = NAMED_SEAT_EXECUTION_SEMANTICS
        _require_mapping(row["effective_25d_evidence"]).update(
            {
                "days_total": 25,
                "days_with_any_signal": 20,
                "effective_signal_ratio": 0.80,
                "plan_coverage_ratio": 1.0,
            }
        )
    _write_json(offline_path, offline)

    cfg = m.TradingPlanGenerationConfig(
        enable_offline_eval_weights=True,
        offline_eval_report_path=str(offline_path),
        offline_eval_horizon=25,
        offline_eval_max_staleness_trading_days=3650,
        offline_eval_carry_forward_max_staleness_trading_days=3650,
        offline_eval_min_evidence_quality=0.0,
        offline_eval_min_data_quality=0.0,
        offline_eval_min_plan_coverage=0.0,
        offline_eval_max_low_quality_traders=999,
        offline_eval_weight_ema_alpha=1.0,
        offline_eval_weight_max_delta_per_update=1.0,
        market_env_weight_policy_mode="off",
        enable_local_market_data_preflight=False,
    )

    weights, diag = m.load_trader_weights_from_offline_eval(  # noqa: SLF001
        cfg=cfg,
        trader_types=["stable", "trend"],
        as_of_date="2026-02-14",
        market_env_trader_suggestions=None,
    )

    assert abs(sum(weights.values()) - 1.0) < 1e-12
    assert float(weights["stable"]) > float(weights["trend"])
    diag_mapping = _require_mapping(diag)
    assert diag_mapping["horizons_to_try"] == [25]
    assert diag_mapping["horizon_weights"] == {25: 1.0}
    assert str(diag_mapping["weight_horizon_mode"]) == "preferred_horizon_only"
    raw = _require_mapping(diag_mapping["raw"])
    stable = _require_mapping(raw["stable"])
    trend = _require_mapping(raw["trend"])
    stable_per_horizon = _require_mapping(stable["per_horizon"])
    trend_per_horizon = _require_mapping(trend["per_horizon"])
    assert list(stable_per_horizon.keys()) == ["25"]
    assert list(trend_per_horizon.keys()) == ["25"]


def test_research_equal_seat_weights_ignore_offline_eval_allocation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Fair25d model evaluation fixes capital conditions instead of redistributing them."""
    from zservices.trading import trading_plan_generation_service as m

    monkeypatch.chdir(tmp_path)
    cfg = m.TradingPlanGenerationConfig(
        enable_offline_eval_weights=True,
        offline_eval_report_path=str(tmp_path / "missing_offline_eval.json"),
        evaluation_seat_allocation_mode="equal_seat",
        enable_local_market_data_preflight=False,
    )

    weights, diag = m.load_trader_weights_from_offline_eval(  # noqa: SLF001
        cfg=cfg,
        trader_types=["stable", "trend", "opportunistic", "explorer"],
        as_of_date="2026-02-14",
        market_env_trader_suggestions=None,
    )

    assert weights == {
        "stable": 0.25,
        "trend": 0.25,
        "opportunistic": 0.25,
        "explorer": 0.25,
    }
    diag_mapping = _require_mapping(diag)
    assert diag_mapping["mode"] == "research_equal_seat"
    assert diag_mapping["evaluation_seat_allocation_mode"] == "equal_seat"
    assert diag_mapping["persisted"] is False


def test_offline_eval_weights_all_equal_when_metrics_identical(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Boundary: all traders identical => equal weights (within tolerance)."""
    from zservices.trading import trading_plan_generation_service as m

    monkeypatch.chdir(tmp_path)

    offline_path = tmp_path / "offline_eval.json"
    offline = _make_offline_eval_payload(
        window_end="2026-02-14",
        results={
            "stable__60": {
                "candidate": {"metrics": _make_ok_metrics(total_return=0.05, max_drawdown=-0.10)},
                "baselines": {"equal_weight": {"metrics": _make_ok_metrics(total_return=0.05, max_drawdown=-0.10)}},
                "universe_drop_ratio": 0.0,
                "plan_coverage_ratio": 1.0,
            },
            "trend__60": {
                "candidate": {"metrics": _make_ok_metrics(total_return=0.05, max_drawdown=-0.10)},
                "baselines": {"equal_weight": {"metrics": _make_ok_metrics(total_return=0.05, max_drawdown=-0.10)}},
                "universe_drop_ratio": 0.0,
                "plan_coverage_ratio": 1.0,
            },
        },
    )
    _write_json(offline_path, offline)

    cfg = m.TradingPlanGenerationConfig(
        enable_offline_eval_weights=True,
        offline_eval_report_path=str(offline_path),
        offline_eval_horizon=60,
        offline_eval_max_staleness_trading_days=3650,
        offline_eval_carry_forward_max_staleness_trading_days=3650,
        offline_eval_min_evidence_quality=0.0,
        offline_eval_min_data_quality=0.0,
        offline_eval_min_plan_coverage=0.0,
        offline_eval_max_low_quality_traders=999,
        offline_eval_weight_ema_alpha=1.0,
        offline_eval_weight_max_delta_per_update=1.0,
        enable_local_market_data_preflight=False,
    )

    weights, _diag = m.load_trader_weights_from_offline_eval(  # noqa: SLF001
        cfg=cfg,
        trader_types=["stable", "trend"],
        as_of_date="2026-02-14",
        market_env_trader_suggestions=None,
    )

    assert abs(sum(weights.values()) - 1.0) < 1e-12
    assert abs(float(weights["stable"]) - 0.5) < 1e-9
    assert abs(float(weights["trend"]) - 0.5) < 1e-9


def test_offline_eval_single_trader_data_is_handled(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Boundary: only one trader has evidence => still normalized + deterministic (no crash)."""
    from zservices.trading import trading_plan_generation_service as m

    monkeypatch.chdir(tmp_path)

    offline_path = tmp_path / "offline_eval.json"
    offline = _make_offline_eval_payload(
        window_end="2026-02-14",
        results={
            "stable__60": {
                "candidate": {"metrics": _make_ok_metrics(total_return=0.10, max_drawdown=-0.10)},
                "baselines": {"equal_weight": {"metrics": _make_ok_metrics(total_return=0.00, max_drawdown=-0.10)}},
                "universe_drop_ratio": 0.0,
                "plan_coverage_ratio": 1.0,
            }
        },
    )
    _write_json(offline_path, offline)

    cfg = m.TradingPlanGenerationConfig(
        enable_offline_eval_weights=True,
        offline_eval_report_path=str(offline_path),
        offline_eval_horizon=60,
        offline_eval_max_staleness_trading_days=3650,
        offline_eval_carry_forward_max_staleness_trading_days=3650,
        offline_eval_min_evidence_quality=0.0,
        offline_eval_min_data_quality=0.0,
        offline_eval_min_plan_coverage=0.0,
        offline_eval_max_low_quality_traders=999,
        offline_eval_weight_ema_alpha=1.0,
        offline_eval_weight_max_delta_per_update=1.0,
        enable_local_market_data_preflight=False,
    )

    weights, diag = m.load_trader_weights_from_offline_eval(  # noqa: SLF001
        cfg=cfg,
        trader_types=["stable", "trend"],
        as_of_date="2026-02-14",
        market_env_trader_suggestions=None,
    )

    assert abs(sum(weights.values()) - 1.0) < 1e-12
    assert float(weights["stable"]) > 0.90
    assert float(weights["trend"]) > 0.0
    # Diagnostics should be explicit about missing trader keys (facts-only).
    mt = (diag or {}).get("missing_trader_keys")
    if isinstance(mt, list):
        assert "trend" in [str(x) for x in mt]


def test_low_quality_offline_eval_uses_equal_weight_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Low coverage should use simple equal-weight fallback, not stale carry-forward weights."""
    from zservices.trading import trading_plan_generation_service as m

    monkeypatch.chdir(tmp_path)

    offline_path = tmp_path / "offline_eval_low_coverage.json"
    offline = _make_offline_eval_payload(
        window_end="2026-02-14",
        results={
            "stable__60": {
                "candidate": {"metrics": _make_ok_metrics(total_return=0.10, max_drawdown=-0.10)},
                "baselines": {"equal_weight": {"metrics": _make_ok_metrics(total_return=0.00, max_drawdown=-0.10)}},
                "universe_drop_ratio": 0.0,
                "plan_coverage_ratio": 0.10,
            },
            "trend__60": {
                "candidate": {"metrics": _make_ok_metrics(total_return=0.02, max_drawdown=-0.10)},
                "baselines": {"equal_weight": {"metrics": _make_ok_metrics(total_return=0.00, max_drawdown=-0.10)}},
                "universe_drop_ratio": 0.0,
                "plan_coverage_ratio": 0.10,
            },
            "opportunistic__60": {
                "candidate": {"metrics": _make_ok_metrics(total_return=0.05, max_drawdown=-0.10)},
                "baselines": {"equal_weight": {"metrics": _make_ok_metrics(total_return=0.00, max_drawdown=-0.10)}},
                "universe_drop_ratio": 0.0,
                "plan_coverage_ratio": 0.10,
            },
            "explorer__60": {
                "candidate": {"metrics": _make_ok_metrics(total_return=0.01, max_drawdown=-0.10)},
                "baselines": {"equal_weight": {"metrics": _make_ok_metrics(total_return=0.00, max_drawdown=-0.10)}},
                "universe_drop_ratio": 0.0,
                "plan_coverage_ratio": 0.10,
            },
        },
    )
    _write_json(offline_path, offline)
    weights_last_path = tmp_path / "runtime_data" / "trading_plan_arbitration_weights_last.json"
    _write_json(
        weights_last_path,
        {
            "generated_at": "2026-02-14T00:00:00Z",
            "window_end": "2026-02-14",
            "mode": "offline_eval_applied",
            "weights": {"stable": 1.0},
        },
    )

    cfg = m.TradingPlanGenerationConfig(
        enable_offline_eval_weights=True,
        offline_eval_report_path=str(offline_path),
        arbitration_weights_last_path_override=str(weights_last_path),
        offline_eval_horizon=60,
        offline_eval_max_staleness_trading_days=3650,
        offline_eval_carry_forward_max_staleness_trading_days=3650,
        offline_eval_min_evidence_quality=0.0,
        offline_eval_min_data_quality=0.0,
        offline_eval_min_plan_coverage=0.90,
        offline_eval_max_low_quality_traders=1,
        enable_local_market_data_preflight=False,
    )

    weights, diag = m.load_trader_weights_from_offline_eval(  # noqa: SLF001
        cfg=cfg,
        trader_types=["stable", "trend", "opportunistic", "explorer"],
        as_of_date="2026-02-14",
        market_env_trader_suggestions=None,
    )

    diag_mapping = _require_mapping(diag)
    assert str(diag_mapping["reason"]) == "offline_eval_quality_insufficient"
    assert str(diag_mapping["mode"]) == "equal_weight_fallback"
    assert weights == {
        "stable": 0.25,
        "trend": 0.25,
        "opportunistic": 0.25,
        "explorer": 0.25,
    }
    fallback = _require_mapping(diag_mapping["fallback"])
    assert fallback.get("applied") is True
    assert fallback.get("type") == "equal_weight"
    assert "carry_forward" not in diag_mapping


def test_fair25d_missing_effective_evidence_blocks_applied_weights(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """25d reports without effective evidence must not become money-facing weights."""
    from zservices.trading import trading_plan_generation_service as m

    monkeypatch.chdir(tmp_path)

    offline_path = tmp_path / "offline_eval_missing_effective_25d.json"
    results = {}
    for trader in ["stable", "trend", "opportunistic", "explorer"]:
        results[f"{trader}__25"] = {
            "candidate": {"metrics": _make_ok_metrics(total_return=0.20, max_drawdown=-0.10)},
            "baselines": {"equal_weight": {"metrics": _make_ok_metrics(total_return=0.00, max_drawdown=-0.10)}},
            "universe_drop_ratio": 0.0,
            "plan_coverage_ratio": 1.0,
        }
    for trader in ["stable", "trend", "opportunistic"]:
        candidate = _require_mapping(_require_mapping(results[f"{trader}__25"]).get("candidate"))
        candidate["replay_mode"] = "formal_current_order_based_v1"
        _require_mapping(results[f"{trader}__25"])["effective_25d_evidence"] = {
            "status": "ok",
            "days_total": 25,
            "days_with_any_signal": 25,
            "effective_signal_ratio": 1.0,
            "plan_coverage_ratio": 1.0,
        }
    _write_json(
        offline_path,
        _make_offline_eval_payload(window_end="2026-02-14", results=results),
    )
    weights_last_path = tmp_path / "runtime_data" / "trading_plan_arbitration_weights_last.json"
    _write_json(
        weights_last_path,
        {
            "generated_at": "2026-02-14T00:00:00Z",
            "as_of_date": "2026-02-14",
            "window_end": "2026-02-14",
            "mode": "offline_eval_applied",
            "weights": {"stable": 1.0},
        },
    )

    cfg = m.TradingPlanGenerationConfig(
        enable_offline_eval_weights=True,
        offline_eval_report_path=str(offline_path),
        arbitration_weights_last_path_override=str(weights_last_path),
        offline_eval_horizon=25,
        offline_eval_max_staleness_trading_days=3650,
        offline_eval_carry_forward_max_staleness_trading_days=3650,
        offline_eval_min_evidence_quality=0.90,
        offline_eval_min_data_quality=0.0,
        offline_eval_min_plan_coverage=0.0,
        # Historical compatibility must not allow one insufficient fair25d seat
        # to become an artificial near-zero production weight.
        offline_eval_max_low_quality_traders=999,
        enable_local_market_data_preflight=False,
    )

    weights, diag = m.load_trader_weights_from_offline_eval(  # noqa: SLF001
        cfg=cfg,
        trader_types=["stable", "trend", "opportunistic", "explorer"],
        as_of_date="2026-02-14",
        market_env_trader_suggestions=None,
    )

    assert str((diag or {}).get("reason") or "") == "offline_eval_quality_insufficient"
    assert str((diag or {}).get("mode") or "") == "equal_weight_fallback"
    assert weights == {
        "stable": 0.25,
        "trend": 0.25,
        "opportunistic": 0.25,
        "explorer": 0.25,
    }
    persisted = json.loads(weights_last_path.read_text(encoding="utf-8"))
    assert persisted["mode"] == "offline_eval_evidence_insufficient_equal_fallback"
    assert persisted["weights"] == weights
    assert persisted["meta"]["blocked"] is True


def test_fair25d_production_insufficient_uses_research_current_incumbents_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Production fair25d is preferred, but insufficient evidence can use research fair25d."""
    from zservices.trading import trading_plan_generation_service as m
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_arbitration_weights as weights_module,
    )

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        weights_module,
        "_current_research_fair25d_request_fingerprint",
        lambda **_kwargs: "current-fingerprint",
    )

    production_path = tmp_path / "production_offline_eval_missing_effective_25d.json"
    production_results = {}
    for trader in ["stable", "trend", "opportunistic", "explorer"]:
        production_results[f"{trader}__25"] = {
            "candidate": {"metrics": _make_ok_metrics(total_return=0.20, max_drawdown=-0.10)},
            "baselines": {"equal_weight": {"metrics": _make_ok_metrics(total_return=0.00, max_drawdown=-0.10)}},
            "universe_drop_ratio": 0.0,
            "plan_coverage_ratio": 1.0,
        }
    _write_json(
        production_path,
        _make_offline_eval_payload(window_end="2026-02-14", results=production_results),
    )

    research_results = {
        "stable__25": {
            "candidate": {"metrics": _make_ok_metrics(total_return=0.08, max_drawdown=-0.04)},
            "baselines": {"equal_weight": {"metrics": _make_ok_metrics(total_return=0.00, max_drawdown=-0.04)}},
            "universe_drop_ratio": 0.0,
            "plan_coverage_ratio": 1.0,
            "effective_25d_evidence": {"status": "ok"},
        },
        "trend__25": {
            "candidate": {"metrics": _make_ok_metrics(total_return=0.05, max_drawdown=-0.04)},
            "baselines": {"equal_weight": {"metrics": _make_ok_metrics(total_return=0.00, max_drawdown=-0.04)}},
            "universe_drop_ratio": 0.0,
            "plan_coverage_ratio": 1.0,
            "effective_25d_evidence": {"status": "ok"},
        },
        "opportunistic__25": {
            "candidate": {"metrics": _make_ok_metrics(total_return=0.30, max_drawdown=-0.04)},
            "baselines": {"equal_weight": {"metrics": _make_ok_metrics(total_return=0.00, max_drawdown=-0.04)}},
            "universe_drop_ratio": 0.0,
            "plan_coverage_ratio": 1.0,
            "effective_25d_evidence": {"status": "ok"},
        },
        "explorer__25": {
            "candidate": {"metrics": _make_ok_metrics(total_return=0.22, max_drawdown=-0.04)},
            "baselines": {"equal_weight": {"metrics": _make_ok_metrics(total_return=0.00, max_drawdown=-0.04)}},
            "universe_drop_ratio": 0.0,
            "plan_coverage_ratio": 1.0,
            "effective_25d_evidence": {"status": "ok"},
        },
    }
    for row in research_results.values():
        candidate = _require_mapping(row.get("candidate"))
        candidate["replay_mode"] = "formal_current_order_based_v1"
        candidate["execution_semantics"] = NAMED_SEAT_EXECUTION_SEMANTICS
        _require_mapping(row.get("effective_25d_evidence")).update(
            {
                "days_total": 25,
                "days_with_any_signal": 20,
                "effective_signal_ratio": 0.80,
                "plan_coverage_ratio": 1.0,
            }
        )
    research_offline_path = (
        tmp_path
        / "runtime_data"
        / "trading_plan_offline_eval_history"
        / "2026-02-14_research_trading_plan_offline_eval.json"
    )
    _write_json(
        research_offline_path,
        _make_offline_eval_payload(window_end="2026-02-14", results=research_results),
    )
    research_plan_root = tmp_path / "runtime_data" / "research_plans"
    _write_valid_research_fair25d_plan_root(
        root=research_plan_root,
        traders=["stable", "trend", "opportunistic", "explorer"],
    )
    research_snapshot_root = (
        tmp_path / "runtime_data" / "research_current_selector_snapshots" / "unit_test" / "trace"
    )
    _write_point_in_time_snapshot_root(root=research_snapshot_root, as_of_date="2026-02-14")
    replay_last_path = (
        tmp_path
        / "runtime_data"
        / "production_aligned_replay_last__research_current_incumbents_fair25d_20260214_200kacct.json"
    )
    _write_json(
        replay_last_path,
        {
            "status": "ok",
            "results": {
                "effective_plan_root": str(research_plan_root.as_posix()),
                "fairness_window_qualification": {
                    "status": "ok",
                    "can_be_used_for_replace_decision": True,
                },
                "current_incumbents_plan_alignment": {
                    "status": "ok",
                    "can_be_used_for_replace_decision": True,
                },
                "backfill": {
                    "rolling_research_account": {
                        "status": "ok",
                        "account_snapshot_root": "runtime_data/research_accounts/formal_current_fair25/cash_200000_test/rolling",
                        "execution_day_count": 24,
                    }
                },
                "offline_eval_replay": {
                    "items": [
                        {
                            "window_end": "2026-02-14",
                            "status": "ok",
                            "artifacts": {"research_snapshot": str(research_offline_path.as_posix())},
                        }
                    ]
                }
            },
        },
    )
    runtime_path = (
        tmp_path
        / "runtime_data"
        / "production_aligned_replay_runtime__research_current_incumbents_fair25d_20260214_200kacct.json"
    )
    _write_json(
        runtime_path,
        {
            "status": "ok",
            "phase": "finished",
            "request_fingerprint": "current-fingerprint",
            "alignment_mode": "formal-current",
            "request": {
                "end_date": "2026-02-14",
                "horizons": [25],
                "replay_mode": "rebuild_all_with_current_incumbents",
                "window_sampling": "latest_only",
                "alignment_mode": "formal-current",
                "evaluation_seat_allocation_mode": "equal_seat",
                "account_snapshot_root": "runtime_data/research_accounts/formal_current_fair25/cash_200000_test",
                "snapshot_root": str(research_snapshot_root.relative_to(tmp_path).as_posix()),
            },
            "report_last_path": str(replay_last_path.as_posix()),
        },
    )
    weights_last_path = tmp_path / "runtime_data" / "trading_plan_arbitration_weights_last.json"

    cfg = m.TradingPlanGenerationConfig(
        enable_offline_eval_weights=True,
        offline_eval_report_path=str(production_path),
        arbitration_weights_last_path_override=str(weights_last_path),
        offline_eval_horizon=25,
        offline_eval_max_staleness_trading_days=3650,
        offline_eval_carry_forward_max_staleness_trading_days=3650,
        offline_eval_min_evidence_quality=0.90,
        offline_eval_min_data_quality=0.0,
        offline_eval_min_plan_coverage=0.0,
        offline_eval_max_low_quality_traders=0,
        offline_eval_weight_ema_alpha=1.0,
        offline_eval_weight_max_delta_per_update=1.0,
        enable_local_market_data_preflight=False,
    )

    weights, diag = m.load_trader_weights_from_offline_eval(  # noqa: SLF001
        cfg=cfg,
        trader_types=["stable", "trend", "opportunistic", "explorer"],
        as_of_date="2026-02-14",
        market_env_trader_suggestions=None,
    )

    diag_mapping = _require_mapping(diag)
    assert str(diag_mapping["mode"]) == "offline_eval_applied"
    assert str(diag_mapping["evidence_source"]) == "research_current_incumbents_fair25d"
    primary_production_fair25d = _require_mapping(diag_mapping["primary_production_fair25d"])
    assert str(primary_production_fair25d["status"]) == "insufficient"
    assert float(weights["opportunistic"]) > float(weights["explorer"]) > float(weights["stable"]) > float(weights["trend"])
    persisted = json.loads(weights_last_path.read_text(encoding="utf-8"))
    assert persisted["mode"] == "offline_eval_applied"
    assert persisted["execution_semantics"] == NAMED_SEAT_EXECUTION_SEMANTICS
    assert persisted["meta"]["evidence_source"] == "research_current_incumbents_fair25d"
    assert persisted["meta"]["source_meta"]["offline_eval_report_path"] == str(research_offline_path.as_posix())
    assert persisted["meta"]["source_meta"]["request_fingerprint"] == "current-fingerprint"

    newer_runtime_path = (
        tmp_path
        / "runtime_data"
        / "production_aligned_replay_runtime__research_current_incumbents_fair25d_20260214_stable_promoted.json"
    )
    newer_payload = json.loads(runtime_path.read_text(encoding="utf-8"))
    newer_payload["request_fingerprint"] = "current-fingerprint"
    _write_json(newer_runtime_path, newer_payload)
    newer_mtime = newer_runtime_path.stat().st_mtime + 60.0
    os.utime(newer_runtime_path, (newer_mtime, newer_mtime))

    weights_last_path.unlink()
    weights, diag = m.load_trader_weights_from_offline_eval(  # noqa: SLF001
        cfg=cfg,
        trader_types=["stable", "trend", "opportunistic", "explorer"],
        as_of_date="2026-02-14",
        market_env_trader_suggestions=None,
    )

    assert str(_require_mapping(diag)["evidence_source"]) == "research_current_incumbents_fair25d"
    persisted = json.loads(weights_last_path.read_text(encoding="utf-8"))
    assert persisted["meta"]["source_meta"]["runtime_path"] == str(newer_runtime_path.relative_to(tmp_path).as_posix())
    assert float(weights["opportunistic"]) > float(weights["explorer"])

    for candidate_path in (runtime_path, newer_runtime_path):
        candidate_payload = json.loads(candidate_path.read_text(encoding="utf-8"))
        candidate_payload["request_fingerprint"] = "stale-fingerprint"
        _write_json(candidate_path, candidate_payload)
    weights_last_path.unlink()
    weights, diag = m.load_trader_weights_from_offline_eval(  # noqa: SLF001
        cfg=cfg,
        trader_types=["stable", "trend", "opportunistic", "explorer"],
        as_of_date="2026-02-14",
        market_env_trader_suggestions=None,
    )

    assert weights == {"stable": 0.25, "trend": 0.25, "opportunistic": 0.25, "explorer": 0.25}
    fallback_attempt = _require_mapping(_require_mapping(diag)["research_fair25d_fallback_attempt"])
    assert fallback_attempt["reason"] == "research_fair25d_current_incumbents_fingerprint_mismatch"


def test_research_fair25d_plan_contract_rejects_invalid_canonical_plan(tmp_path: Path) -> None:
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_arbitration_weights import (
        validate_research_fair25d_plan_contracts,
    )

    plan_root = tmp_path / "plans"
    traders = ["stable", "trend", "opportunistic", "explorer"]
    _write_valid_research_fair25d_plan_root(root=plan_root, traders=traders, invalid_plan=True)

    result = validate_research_fair25d_plan_contracts(
        plan_root=plan_root,
        trader_types=traders,
        horizon=25,
        window_end="2026-02-14",
    )

    assert result["status"] == "rejected"
    assert result["reason"] == "research_plan_contract_invalid"
    assert result["expected_plan_count"] == 100
    assert result["invalid_plan_count"] == 1


def test_research_fair25d_plan_contract_accepts_historical_minimal_signal(tmp_path: Path) -> None:
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_arbitration_weights import (
        validate_research_fair25d_plan_contracts,
    )

    plan_root = tmp_path / "plans"
    traders = ["stable", "trend", "opportunistic", "explorer"]
    _write_valid_research_fair25d_plan_root(root=plan_root, traders=traders)
    plan_path = plan_root / "2026-01-01" / "trading_plan_stable.json"
    payload = _require_mapping(json.loads(plan_path.read_text(encoding="utf-8")))
    payload["signals"] = [{"symbol": "000001.SZ", "target_position": 0.2}]
    _write_json(plan_path, payload)

    result = validate_research_fair25d_plan_contracts(
        plan_root=plan_root,
        trader_types=traders,
        horizon=25,
        window_end="2026-02-14",
    )

    assert result["status"] == "ok"
    assert result["validated_plan_count"] == 100


def test_research_fair25d_plan_contract_rejects_missing_seat_scale_for_weight_input(tmp_path: Path) -> None:
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_arbitration_weights import (
        validate_research_fair25d_plan_contracts,
    )

    plan_root = tmp_path / "plans"
    traders = ["stable", "trend", "opportunistic", "explorer"]
    _write_valid_research_fair25d_plan_root(root=plan_root, traders=traders)
    plan_path = plan_root / "2026-01-01" / "trading_plan_stable.json"
    payload = _require_mapping(json.loads(plan_path.read_text(encoding="utf-8")))
    payload["signals"] = [{"symbol": "000001.SZ", "target_position": 0.2}]
    _write_json(plan_path, payload)

    result = validate_research_fair25d_plan_contracts(
        plan_root=plan_root,
        trader_types=traders,
        horizon=25,
        window_end="2026-02-14",
        require_seat_position_scale=True,
    )

    assert result["status"] == "rejected"
    assert result["reason"] == "research_plan_contract_invalid"
    assert result["issue_counts"]["signals_missing:rl_target_position_seat_local:0"] == 1


def test_fair25d_research_fallback_rejects_static_seed_replay(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A complete-looking static research report must not affect capital allocation."""
    from zservices.trading import trading_plan_generation_service as m

    monkeypatch.chdir(tmp_path)
    research_results = {
        f"{trader}__25": {
            "candidate": {
                "metrics": _make_ok_metrics(total_return=0.20, max_drawdown=-0.04),
                "replay_mode": "signals_target_position_v1",
            },
            "plan_coverage_ratio": 1.0,
            "effective_25d_evidence": {"status": "ok"},
        }
        for trader in ["stable", "trend", "opportunistic", "explorer"]
    }
    research_path = tmp_path / "runtime_data" / "trading_plan_offline_eval_history" / "static_seed.json"
    _write_json(research_path, _make_offline_eval_payload(window_end="2026-02-14", results=research_results))
    replay_last_path = tmp_path / "runtime_data" / "production_aligned_replay_last__research_current_incumbents_fair25d_static.json"
    _write_json(
        replay_last_path,
        {
            "status": "ok",
            "results": {
                "backfill": {"rolling_research_account": {"status": "not_requested"}},
                "offline_eval_replay": {
                    "items": [{"window_end": "2026-02-14", "status": "ok", "artifacts": {"history": str(research_path)}}]
                },
            },
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "production_aligned_replay_runtime__research_current_incumbents_fair25d_static.json",
        {
            "status": "ok",
            "phase": "finished",
            "alignment_mode": "formal-current",
            "request": {"horizons": [25], "replay_mode": "rebuild_all_with_current_incumbents"},
            "report_last_path": str(replay_last_path),
        },
    )
    cfg = m.TradingPlanGenerationConfig(
        enable_offline_eval_weights=True,
        offline_eval_report_path=str(tmp_path / "missing_production_report.json"),
        arbitration_weights_last_path_override=str(tmp_path / "runtime_data" / "weights_last.json"),
        offline_eval_horizon=25,
        offline_eval_max_staleness_trading_days=3650,
        offline_eval_min_evidence_quality=0.90,
        offline_eval_min_data_quality=0.0,
        offline_eval_min_plan_coverage=0.0,
        offline_eval_max_low_quality_traders=0,
        offline_eval_weight_ema_alpha=1.0,
        offline_eval_weight_max_delta_per_update=1.0,
        enable_local_market_data_preflight=False,
    )

    weights, diag = m.load_trader_weights_from_offline_eval(
        cfg=cfg,
        trader_types=["stable", "trend", "opportunistic", "explorer"],
        as_of_date="2026-02-14",
    )

    assert weights == {"stable": 0.25, "trend": 0.25, "opportunistic": 0.25, "explorer": 0.25}
    assert str(_require_mapping(diag).get("mode") or "") == "equal_weight_fallback"
    fallback_attempt = _require_mapping(_require_mapping(diag).get("research_fair25d_fallback_attempt"))
    assert str(fallback_attempt.get("status") or "") == "unusable"


def test_market_env_weight_policy_shadow_does_not_change_generated_signals(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Integration-ish: shadow mode must not change fused signals vs off (only diagnostics differ)."""
    from zservices.trading import trading_plan_generation_service as m

    monkeypatch.chdir(tmp_path)

    # Offline-eval weights to make team signals deterministic + non-equal.
    offline_path = tmp_path / "offline_eval.json"
    offline = _make_offline_eval_payload(
        window_end="2026-02-14",
        results={
            "stable__60": {
                "candidate": {"metrics": _make_ok_metrics(total_return=0.10, max_drawdown=-0.10)},
                "baselines": {"equal_weight": {"metrics": _make_ok_metrics(total_return=0.00, max_drawdown=-0.10)}},
                "universe_drop_ratio": 0.0,
                "plan_coverage_ratio": 1.0,
            },
            "trend__60": {
                "candidate": {"metrics": _make_ok_metrics(total_return=0.02, max_drawdown=-0.10)},
                "baselines": {"equal_weight": {"metrics": _make_ok_metrics(total_return=0.00, max_drawdown=-0.10)}},
                "universe_drop_ratio": 0.0,
                "plan_coverage_ratio": 1.0,
            },
        },
    )
    _write_json(offline_path, offline)

    # MarketEnv calibrated policy SSOT.
    policy_path = tmp_path / "market_env_policy.json"
    _write_json(
        policy_path,
        _make_policy_payload(
            env_key="TREND_UP",
            multipliers={"stable": 0.8, "trend": 1.2},
            sample_count=999,
        ),
    )

    # Deterministic market_env evidence -> deterministic suggestions.
    monkeypatch.setattr(
        m,
        "try_get_market_env_evidence",
        lambda **_kwargs: {"status": "success", "risk_level": "normal", "confidence": 0.9, "environment": "TREND_UP"},
    )
    monkeypatch.setattr(
        m,
        "derive_market_env_trader_suggestions_from_evidence",
        lambda **_kwargs: {"status": "success", "environment": "TREND_UP", "confidence": 0.9, "mapping_version": "ut"},
    )

    # Deterministic per-trader signals; avoid UDM/OHLCV dependencies.
    def _fake_trader_signals(
        snapshot: object,
        *,
        trader_type: object,
        **_kwargs: object,
    ) -> tuple[dict[str, dict[str, float]], dict[str, object]]:
        syms = m.extract_candidate_symbols_from_stock_selection_snapshot(  # noqa: SLF001
            _require_mapping(snapshot),
            trader_type=str(trader_type),
        )
        out = {s: {"raw_strength": 1.0, "confidence": 0.9} for s in syms}
        return out, {"reason": "ok", "candidate_count": int(len(syms))}

    monkeypatch.setattr(m, "build_trader_signals_from_stock_selection_snapshot", _fake_trader_signals)

    snapshot = {
        "stock_selection_by_trader": {
            "stable": {"selected_symbols": ["000001.SZ"], "scores": [1.0]},
            "trend": {"selected_symbols": ["000002.SZ"], "scores": [1.0]},
        }
    }
    snap_path = tmp_path / "snapshot.json"
    _write_json(snap_path, snapshot)
    plan_inputs = {"default": {"candidate_pool": {"stock_selection_snapshot_paths": {"runtime_latest": str(snap_path)}}}}

    cfg_off = m.TradingPlanGenerationConfig(
        enable_offline_eval_weights=True,
        offline_eval_report_path=str(offline_path),
        offline_eval_horizon=60,
        offline_eval_max_staleness_trading_days=3650,
        offline_eval_carry_forward_max_staleness_trading_days=3650,
        offline_eval_min_evidence_quality=0.0,
        offline_eval_min_data_quality=0.0,
        offline_eval_min_plan_coverage=0.0,
        offline_eval_max_low_quality_traders=999,
        offline_eval_weight_ema_alpha=1.0,
        offline_eval_weight_max_delta_per_update=1.0,
        market_env_weight_policy_mode="off",
        market_env_weight_policy_path=str(policy_path),
        market_env_weight_policy_min_samples=1,
        market_env_weight_policy_clip=0.5,
        enable_local_market_data_preflight=False,
    )
    out_off = tmp_path / "plans_off"
    out_off.mkdir(parents=True, exist_ok=True)
    m.generate_trading_plan_for_date(
        as_of_date="2026-02-14",
        trader_types=None,
        account_config=None,
        output_dir=str(out_off),
        plan_inputs=plan_inputs,
        config=cfg_off,
        prefer_governed_output=False,
    )

    cfg_shadow = m.TradingPlanGenerationConfig(**{**cfg_off.__dict__, "market_env_weight_policy_mode": "shadow"})
    out_shadow = tmp_path / "plans_shadow"
    out_shadow.mkdir(parents=True, exist_ok=True)
    m.generate_trading_plan_for_date(
        as_of_date="2026-02-14",
        trader_types=None,
        account_config=None,
        output_dir=str(out_shadow),
        plan_inputs=plan_inputs,
        config=cfg_shadow,
        prefer_governed_output=False,
    )

    p_off = json.loads((out_off / "trading_plan_final.json").read_text(encoding="utf-8"))
    p_shadow = json.loads((out_shadow / "trading_plan_final.json").read_text(encoding="utf-8"))

    # Signals must be identical between off and shadow.
    assert (p_off.get("signals") or []) == (p_shadow.get("signals") or [])

    tg_off = ((p_off.get("diagnostics") or {}).get("team_gate") or {})
    tg_shadow = ((p_shadow.get("diagnostics") or {}).get("team_gate") or {})

    assert (tg_off.get("weights_by_trader") or {}) == (tg_shadow.get("weights_by_trader") or {})
    assert str((tg_off.get("market_env_bias") or {}).get("mode") or "") == "off"
    shadow_bias = tg_shadow.get("market_env_bias") or {}
    assert str(shadow_bias.get("mode") or "") == "off"
    assert str(shadow_bias.get("requested_mode") or "") == "shadow"
    assert str(shadow_bias.get("status") or "") == "retired"


def test_market_env_weight_policy_defaults_to_noop_even_when_policy_exists(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Formal default must stay fair25d/offline-eval only unless research explicitly opts in."""
    from zservices.trading import trading_plan_generation_service as m

    monkeypatch.chdir(tmp_path)

    offline_path = tmp_path / "offline_eval.json"
    offline = _make_offline_eval_payload(
        window_end="2026-02-14",
        results={
            "stable__60": {
                "candidate": {"metrics": _make_ok_metrics(total_return=0.10, max_drawdown=-0.10)},
                "baselines": {"equal_weight": {"metrics": _make_ok_metrics(total_return=0.00, max_drawdown=-0.10)}},
                "universe_drop_ratio": 0.0,
                "plan_coverage_ratio": 1.0,
            },
            "trend__60": {
                "candidate": {"metrics": _make_ok_metrics(total_return=0.02, max_drawdown=-0.10)},
                "baselines": {"equal_weight": {"metrics": _make_ok_metrics(total_return=0.00, max_drawdown=-0.10)}},
                "universe_drop_ratio": 0.0,
                "plan_coverage_ratio": 1.0,
            },
        },
    )
    _write_json(offline_path, offline)

    policy_path = tmp_path / "market_env_policy.json"
    _write_json(
        policy_path,
        _make_policy_payload(
            env_key="TREND_UP",
            multipliers={"stable": 0.75, "trend": 1.25},
            sample_count=999,
        ),
    )

    cfg_default = m.TradingPlanGenerationConfig(
        enable_offline_eval_weights=True,
        offline_eval_report_path=str(offline_path),
        offline_eval_horizon=60,
        offline_eval_max_staleness_trading_days=3650,
        offline_eval_carry_forward_max_staleness_trading_days=3650,
        offline_eval_min_evidence_quality=0.0,
        offline_eval_min_data_quality=0.0,
        offline_eval_min_plan_coverage=0.0,
        offline_eval_max_low_quality_traders=999,
        offline_eval_weight_ema_alpha=1.0,
        offline_eval_weight_max_delta_per_update=1.0,
        market_env_weight_policy_path=str(policy_path),
        market_env_weight_policy_min_samples=1,
        market_env_weight_policy_clip=0.5,
        market_env_weight_policy_max_window_end_lag_days=7,
        enable_local_market_data_preflight=False,
    )
    weights_default, diag_default = m.load_trader_weights_from_offline_eval(  # noqa: SLF001
        cfg=cfg_default,
        trader_types=["stable", "trend"],
        as_of_date="2026-02-14",
        market_env_trader_suggestions={"environment": "TREND_UP"},
    )

    cfg_apply = m.TradingPlanGenerationConfig(**{**cfg_default.__dict__, "market_env_weight_policy_mode": "apply"})
    weights_apply, _diag_apply = m.load_trader_weights_from_offline_eval(  # noqa: SLF001
        cfg=cfg_apply,
        trader_types=["stable", "trend"],
        as_of_date="2026-02-14",
        market_env_trader_suggestions={"environment": "TREND_UP"},
    )

    assert weights_default == weights_apply
    diag_mapping = _require_mapping(diag_default)
    assert "market_env_policy" not in str(diag_mapping["mode"])
    me = _require_mapping(diag_mapping["market_env_bias"])
    assert str(me.get("mode") or "") == "off"


def test_market_env_weight_policy_apply_is_retired_noop(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Explicit research apply is retired; Team Gate weights remain fair25d-only."""
    from zservices.trading import trading_plan_generation_service as m

    monkeypatch.chdir(tmp_path)

    offline_path = tmp_path / "offline_eval.json"
    offline = _make_offline_eval_payload(
        window_end="2026-02-14",
        results={
            "stable__60": {
                "candidate": {"metrics": _make_ok_metrics(total_return=0.10, max_drawdown=-0.10)},
                "baselines": {"equal_weight": {"metrics": _make_ok_metrics(total_return=0.00, max_drawdown=-0.10)}},
                "universe_drop_ratio": 0.0,
                "plan_coverage_ratio": 1.0,
            },
            "trend__60": {
                "candidate": {"metrics": _make_ok_metrics(total_return=0.02, max_drawdown=-0.10)},
                "baselines": {"equal_weight": {"metrics": _make_ok_metrics(total_return=0.00, max_drawdown=-0.10)}},
                "universe_drop_ratio": 0.0,
                "plan_coverage_ratio": 1.0,
            },
        },
    )
    _write_json(offline_path, offline)

    policy_path = tmp_path / "market_env_policy.json"
    _write_json(
        policy_path,
        _make_policy_payload(
            env_key="TREND_UP",
            multipliers={"stable": 0.75, "trend": 1.25},
            sample_count=999,
        ),
    )

    cfg_off = m.TradingPlanGenerationConfig(
        enable_offline_eval_weights=True,
        offline_eval_report_path=str(offline_path),
        offline_eval_horizon=60,
        offline_eval_max_staleness_trading_days=3650,
        offline_eval_carry_forward_max_staleness_trading_days=3650,
        offline_eval_min_evidence_quality=0.0,
        offline_eval_min_data_quality=0.0,
        offline_eval_min_plan_coverage=0.0,
        offline_eval_max_low_quality_traders=999,
        offline_eval_weight_ema_alpha=1.0,
        offline_eval_weight_max_delta_per_update=1.0,
        market_env_weight_policy_mode="off",
        market_env_weight_policy_path=str(policy_path),
        market_env_weight_policy_min_samples=1,
        market_env_weight_policy_clip=0.5,
        market_env_weight_policy_max_window_end_lag_days=7,
        enable_local_market_data_preflight=False,
    )
    weights_off, _diag_off = m.load_trader_weights_from_offline_eval(  # noqa: SLF001
        cfg=cfg_off,
        trader_types=["stable", "trend"],
        as_of_date="2026-02-14",
        market_env_trader_suggestions={"environment": "TREND_UP"},
    )

    cfg_apply = m.TradingPlanGenerationConfig(**{**cfg_off.__dict__, "market_env_weight_policy_mode": "apply"})
    weights_apply, diag_apply = m.load_trader_weights_from_offline_eval(  # noqa: SLF001
        cfg=cfg_apply,
        trader_types=["stable", "trend"],
        as_of_date="2026-02-14",
        market_env_trader_suggestions={"environment": "TREND_UP"},
    )

    assert abs(sum(weights_apply.values()) - 1.0) < 1e-12
    assert weights_apply == weights_off
    diag_mapping = _require_mapping(diag_apply)
    me = _require_mapping(diag_mapping["market_env_bias"])
    assert str(me.get("mode") or "") == "off"
    assert str(me.get("requested_mode") or "") == "apply"
    assert str(me.get("status") or "") == "retired"
    assert str(me.get("reason") or "") == "market_env_trader_weight_policy_retired_fair25d_only"


def test_market_env_weight_policy_apply_noops_when_market_env_low_confidence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Low-confidence MarketEnv must not alter Team Gate weights even when apply is configured."""
    from zservices.trading import trading_plan_generation_service as m

    monkeypatch.chdir(tmp_path)

    offline_path = tmp_path / "offline_eval.json"
    offline = _make_offline_eval_payload(
        window_end="2026-02-14",
        results={
            "stable__60": {
                "candidate": {"metrics": _make_ok_metrics(total_return=0.10, max_drawdown=-0.10)},
                "baselines": {"equal_weight": {"metrics": _make_ok_metrics(total_return=0.00, max_drawdown=-0.10)}},
                "universe_drop_ratio": 0.0,
                "plan_coverage_ratio": 1.0,
            },
            "trend__60": {
                "candidate": {"metrics": _make_ok_metrics(total_return=0.02, max_drawdown=-0.10)},
                "baselines": {"equal_weight": {"metrics": _make_ok_metrics(total_return=0.00, max_drawdown=-0.10)}},
                "universe_drop_ratio": 0.0,
                "plan_coverage_ratio": 1.0,
            },
        },
    )
    _write_json(offline_path, offline)

    policy_path = tmp_path / "market_env_policy.json"
    _write_json(
        policy_path,
        _make_policy_payload(
            env_key="TREND_UP",
            multipliers={"stable": 0.75, "trend": 1.25},
            sample_count=999,
        ),
    )

    cfg_off = m.TradingPlanGenerationConfig(
        enable_offline_eval_weights=True,
        offline_eval_report_path=str(offline_path),
        offline_eval_horizon=60,
        offline_eval_max_staleness_trading_days=3650,
        offline_eval_carry_forward_max_staleness_trading_days=3650,
        offline_eval_min_evidence_quality=0.0,
        offline_eval_min_data_quality=0.0,
        offline_eval_min_plan_coverage=0.0,
        offline_eval_max_low_quality_traders=999,
        offline_eval_weight_ema_alpha=1.0,
        offline_eval_weight_max_delta_per_update=1.0,
        market_env_weight_policy_mode="off",
        market_env_weight_policy_path=str(policy_path),
        market_env_weight_policy_min_samples=1,
        market_env_weight_policy_clip=0.5,
        market_env_weight_policy_max_window_end_lag_days=7,
        enable_local_market_data_preflight=False,
    )
    weights_off, _diag_off = m.load_trader_weights_from_offline_eval(  # noqa: SLF001
        cfg=cfg_off,
        trader_types=["stable", "trend"],
        as_of_date="2026-02-14",
        market_env_trader_suggestions={"environment": "TREND_UP", "confidence": 0.20},
    )

    cfg_apply = m.TradingPlanGenerationConfig(**{**cfg_off.__dict__, "market_env_weight_policy_mode": "apply"})
    weights_apply, diag_apply = m.load_trader_weights_from_offline_eval(  # noqa: SLF001
        cfg=cfg_apply,
        trader_types=["stable", "trend"],
        as_of_date="2026-02-14",
        market_env_trader_suggestions={"environment": "TREND_UP", "confidence": 0.20},
    )

    assert weights_apply == weights_off
    diag_mapping = _require_mapping(diag_apply)
    me = _require_mapping(diag_mapping["market_env_bias"])
    assert str(me.get("mode") or "") == "off"
    assert str(me.get("requested_mode") or "") == "apply"
    assert str(me.get("status") or "") == "retired"


def test_market_env_weight_policy_apply_noops_when_policy_is_stale(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """B1-3: apply mode must not apply stale evidence; it should behave like off (fail-safe)."""
    from zservices.trading import trading_plan_generation_service as m

    monkeypatch.chdir(tmp_path)

    offline_path = tmp_path / "offline_eval.json"
    offline = _make_offline_eval_payload(
        window_end="2026-02-14",
        results={
            "stable__60": {
                "candidate": {"metrics": _make_ok_metrics(total_return=0.10, max_drawdown=-0.10)},
                "baselines": {"equal_weight": {"metrics": _make_ok_metrics(total_return=0.00, max_drawdown=-0.10)}},
                "universe_drop_ratio": 0.0,
                "plan_coverage_ratio": 1.0,
            },
            "trend__60": {
                "candidate": {"metrics": _make_ok_metrics(total_return=0.02, max_drawdown=-0.10)},
                "baselines": {"equal_weight": {"metrics": _make_ok_metrics(total_return=0.00, max_drawdown=-0.10)}},
                "universe_drop_ratio": 0.0,
                "plan_coverage_ratio": 1.0,
            },
        },
    )
    _write_json(offline_path, offline)

    policy_path = tmp_path / "market_env_policy.json"
    stale = _make_policy_payload(env_key="TREND_UP", multipliers={"stable": 0.8, "trend": 1.2}, sample_count=999)
    stale["window_end_latest"] = "2025-01-01"  # stale vs as_of_date
    stale["generated_at"] = "2025-01-02T00:00:00Z"
    _write_json(policy_path, stale)

    monkeypatch.setattr(
        m,
        "try_get_market_env_evidence",
        lambda **_kwargs: {"status": "success", "risk_level": "normal", "confidence": 0.9, "environment": "TREND_UP"},
    )
    monkeypatch.setattr(
        m,
        "derive_market_env_trader_suggestions_from_evidence",
        lambda **_kwargs: {"status": "success", "environment": "TREND_UP", "confidence": 0.9, "mapping_version": "ut"},
    )

    def _fake_trader_signals(
        snapshot: object,
        *,
        trader_type: object,
        **_kwargs: object,
    ) -> tuple[dict[str, dict[str, float]], dict[str, object]]:
        syms = m.extract_candidate_symbols_from_stock_selection_snapshot(  # noqa: SLF001
            _require_mapping(snapshot),
            trader_type=str(trader_type),
        )
        out = {s: {"raw_strength": 1.0, "confidence": 0.9} for s in syms}
        return out, {"reason": "ok", "candidate_count": int(len(syms))}

    monkeypatch.setattr(m, "build_trader_signals_from_stock_selection_snapshot", _fake_trader_signals)

    snapshot = {
        "stock_selection_by_trader": {
            "stable": {"selected_symbols": ["000001.SZ"], "scores": [1.0]},
            "trend": {"selected_symbols": ["000002.SZ"], "scores": [1.0]},
        }
    }
    snap_path = tmp_path / "snapshot.json"
    _write_json(snap_path, snapshot)
    plan_inputs = {"default": {"candidate_pool": {"stock_selection_snapshot_paths": {"runtime_latest": str(snap_path)}}}}

    cfg_off = m.TradingPlanGenerationConfig(
        enable_offline_eval_weights=True,
        offline_eval_report_path=str(offline_path),
        offline_eval_horizon=60,
        offline_eval_max_staleness_trading_days=3650,
        offline_eval_carry_forward_max_staleness_trading_days=3650,
        offline_eval_min_evidence_quality=0.0,
        offline_eval_min_data_quality=0.0,
        offline_eval_min_plan_coverage=0.0,
        offline_eval_max_low_quality_traders=999,
        offline_eval_weight_ema_alpha=1.0,
        offline_eval_weight_max_delta_per_update=1.0,
        market_env_weight_policy_mode="off",
        market_env_weight_policy_path=str(policy_path),
        market_env_weight_policy_min_samples=1,
        market_env_weight_policy_clip=0.5,
        market_env_weight_policy_max_window_end_lag_days=7,
        enable_local_market_data_preflight=False,
    )
    out_off = tmp_path / "plans_off"
    out_off.mkdir(parents=True, exist_ok=True)
    m.generate_trading_plan_for_date(
        as_of_date="2026-02-14",
        trader_types=None,
        account_config=None,
        output_dir=str(out_off),
        plan_inputs=plan_inputs,
        config=cfg_off,
        prefer_governed_output=False,
    )

    cfg_apply = m.TradingPlanGenerationConfig(**{**cfg_off.__dict__, "market_env_weight_policy_mode": "apply"})
    out_apply = tmp_path / "plans_apply"
    out_apply.mkdir(parents=True, exist_ok=True)
    m.generate_trading_plan_for_date(
        as_of_date="2026-02-14",
        trader_types=None,
        account_config=None,
        output_dir=str(out_apply),
        plan_inputs=plan_inputs,
        config=cfg_apply,
        prefer_governed_output=False,
    )

    p_off = json.loads((out_off / "trading_plan_final.json").read_text(encoding="utf-8"))
    p_apply = json.loads((out_apply / "trading_plan_final.json").read_text(encoding="utf-8"))

    # Stale policy must not change the signals in apply mode (fail-safe).
    assert (p_off.get("signals") or []) == (p_apply.get("signals") or [])

    tg_apply = ((p_apply.get("diagnostics") or {}).get("team_gate") or {})
    me = (tg_apply.get("market_env_bias") or {})
    assert str(me.get("mode") or "") == "off"
    assert str(me.get("requested_mode") or "") == "apply"
    assert str(me.get("status") or "") == "retired"
