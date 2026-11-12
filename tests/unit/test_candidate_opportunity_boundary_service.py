"""
文件路径：tests/unit/test_candidate_opportunity_boundary_service.py
文件名：test_candidate_opportunity_boundary_service.py
文件职责：保护候选机会边界的成熟数据与费用读取边界。
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

import pytest

import zservices.preflight.candidate_opportunity_boundary_service as boundary_service
from zservices.preflight.candidate_opportunity_boundary_service import (
    _advance_fixed_hold_signals,
    _evaluation_failure,
    _hindsight_net_returns,
    _Limits,
    _reachable_rl_serving_symbols,
    _resolve_limits,
    _rl_positive_target_symbols,
    _round_trip_cost_rate,
    current_fair25d_opportunity_boundary_bundle_path,
    generate_candidate_opportunity_boundary_report,
    generate_current_fair25d_opportunity_boundary_bundle,
)


def _write_json(path: Path, payload: dict[str, object]) -> None:
    if path.name.startswith("trading_plan_"):
        diagnostics = payload.setdefault("diagnostics", {})
        assert isinstance(diagnostics, dict)
        trader = diagnostics.setdefault("trader", {})
        assert isinstance(trader, dict)
        trader.setdefault(
            "rl_serving_summary",
            {
                "status": "ready",
                "seat_symbol_count": 1,
                "active_symbols": ["S1"],
                "projection": {"status": "ready"},
            },
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def _write_market_day(
    raw_daily_dir: Path,
    day: str,
    csv_text: str,
    *,
    factors: dict[str, float] | None = None,
) -> None:
    daily_path = raw_daily_dir / f"{day}_stock_daily.csv"
    daily_path.parent.mkdir(parents=True, exist_ok=True)
    daily_path.write_text(csv_text, encoding="utf-8")
    symbols = [line.split(",", 1)[0] for line in csv_text.strip().splitlines()[1:]]
    factor_path = raw_daily_dir.parent.parent / "adj_factor" / "daily" / f"{day}_adj_factor.csv"
    factor_path.parent.mkdir(parents=True, exist_ok=True)
    factor_rows = ["symbol,date,adj_factor"]
    factor_rows.extend(f"{symbol},{day},{float((factors or {}).get(symbol, 1.0))}" for symbol in symbols)
    factor_path.write_text("\n".join(factor_rows) + "\n", encoding="utf-8")


def test_hindsight_returns_use_adjusted_prices_for_oracle_ranking() -> None:
    returns = dict(
        _hindsight_net_returns(
            symbols=["SPLIT", "REAL_GAIN"],
            entry_prices={"SPLIT": 10.0, "REAL_GAIN": 10.0},
            exit_prices={"SPLIT": 20.0, "REAL_GAIN": 11.0},
            entry_adj_factors={"SPLIT": 2.0, "REAL_GAIN": 1.0},
            exit_adj_factors={"SPLIT": 1.0, "REAL_GAIN": 1.0},
            round_trip_cost_rate=0.0,
        )
    )

    assert returns["SPLIT"] == pytest.approx(0.0)
    assert returns["REAL_GAIN"] == pytest.approx(0.1)


def test_opportunity_boundary_fails_closed_when_symbol_adjustment_is_missing(
    tmp_path: Path,
) -> None:
    raw_daily_dir = tmp_path / "unified" / "raw" / "stock" / "stock_daily" / "daily"
    for day in ("20260102", "20260105", "20260106"):
        _write_market_day(raw_daily_dir, day, "symbol,open\nS1,10\nS2,10\n")
    missing_factor_path = tmp_path / "unified" / "raw" / "stock" / "adj_factor" / "daily" / "20260105_adj_factor.csv"
    missing_factor_path.write_text(
        "symbol,date,adj_factor\nS1,20260105,1.0\n",
        encoding="utf-8",
    )
    snapshot_root = tmp_path / "frozen_selector_snapshots"
    _write_json(
        snapshot_root / "2026-01-02_stock_selection_by_trader.json",
        {"stock_selection_by_trader": {"trend": {"selected_symbols": ["S1", "S2"]}}},
    )
    plan_root = tmp_path / "plans"
    _write_json(
        plan_root / "2026-01-02" / "trading_plan_trend.json",
        {
            "plan_metadata": {"cost_model": {"commission": 0.00012, "slippage": 0.0002}},
            "signals": [{"symbol": "S1", "target_position": 0.1}],
        },
    )

    report = generate_candidate_opportunity_boundary_report(
        plan_root=plan_root,
        runtime_root=tmp_path / "runtime_data",
        unified_root=tmp_path / "unified",
        output_root=tmp_path / "research",
        trader_type="trend",
        signal_window_start="2026-01-02",
        signal_window_end="2026-01-02",
        data_cutoff_date="2026-01-06",
        holding_days=1,
        min_signal_days=1,
        candidate_snapshot_root=snapshot_root,
    )

    assert report["status"] == "insufficient_adjustment_alignment"
    coverage = report["coverage"]
    assert isinstance(coverage, dict)
    assert coverage["missing_adjustment_days"] == ["2026-01-02"]
    assert coverage["missing_adjustment_symbols_by_day"] == {"2026-01-02": ["S2"]}
    assert not (tmp_path / "research").exists()


def test_opportunity_boundary_ignores_market_days_after_explicit_data_cutoff(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    raw_daily_dir = tmp_path / "unified" / "raw" / "stock" / "stock_daily" / "daily"
    for day in ("20260102", "20260105", "20260106"):
        _write_market_day(raw_daily_dir, day, "symbol,open\nS1,10\n")
    future_daily_path = raw_daily_dir / "20260107_stock_daily.csv"
    future_daily_path.write_text("symbol,open\nS1,11\n", encoding="utf-8")

    snapshot_root = tmp_path / "frozen_selector_snapshots"
    plan_root = tmp_path / "plans"
    for day in ("2026-01-02", "2026-01-05"):
        _write_json(
            snapshot_root / f"{day}_stock_selection_by_trader.json",
            {"stock_selection_by_trader": {"trend": {"selected_symbols": ["S1"]}}},
        )
        _write_json(
            plan_root / day / "trading_plan_trend.json",
            {
                "plan_metadata": {
                    "cost_model": {"commission": 0.00012, "slippage": 0.0002}
                },
                "signals": [{"symbol": "S1", "target_position": 0.1}],
            },
        )

    monkeypatch.setattr(
        boundary_service,
        "generate_trading_plan_offline_evaluation_report",
        lambda **_kwargs: {
            "results": {
                "trend__2": {
                    "candidate": {
                        "metrics": {"total_return": 0.01, "trade_count": 1},
                        "execution_diagnostics": {
                            "success": True,
                            "cash_utilization": {"avg_invested_ratio": 0.1},
                        },
                    }
                }
            }
        },
    )

    report = generate_candidate_opportunity_boundary_report(
        plan_root=plan_root,
        runtime_root=tmp_path / "runtime_data",
        unified_root=tmp_path / "unified",
        output_root=tmp_path / "research",
        trader_type="trend",
        signal_window_start="2026-01-02",
        signal_window_end="2026-01-05",
        data_cutoff_date="2026-01-06",
        holding_days=1,
        min_signal_days=1,
        candidate_snapshot_root=snapshot_root,
    )

    assert report["status"] == "ready"
    config = report["config"]
    assert isinstance(config, dict)
    assert config["data_cutoff_date"] == "2026-01-06"
    coverage = report["coverage"]
    assert isinstance(coverage, dict)
    assert coverage["signal_days_eligible"] == 1
    assert coverage["not_mature_days"] == ["2026-01-05"]
    assert coverage["missing_adjustment_days"] == []
    persisted = json.loads(
        (
            tmp_path
            / "research"
            / "trend_20260102_20260105_h1"
            / "summary.json"
        ).read_text(encoding="utf-8")
    )
    assert persisted["config"]["data_cutoff_date"] == "2026-01-06"


def test_round_trip_cost_rate_reads_formal_plan_metadata() -> None:
    assert _round_trip_cost_rate({"plan_metadata": {"cost_model": {"commission": 0.0001, "slippage": 0.0003}}}) == pytest.approx(0.0008)


def test_evaluation_failure_requires_successful_offline_evaluation() -> None:
    assert (
        _evaluation_failure(
            {
                "execution_diagnostics": {
                    "success": False,
                    "reason": "composition_root_missing",
                }
            }
        )
        == "composition_root_missing"
    )
    assert _evaluation_failure({"execution_diagnostics": {"success": True}}) == ""


def test_metrics_reads_preserved_metrics_and_execution_trade_count_after_25d_gate() -> None:
    report = {
        "results": {
            "trend__25": {
                "candidate": {
                    "metrics": {
                        "success": False,
                        "reason": "insufficient_effective_25d_evidence",
                    },
                    "raw_metrics_before_effective_25d_gate": {
                        "success": True,
                        "total_return": 0.12,
                        "max_drawdown": -0.03,
                        "sharpe_ratio": 1.4,
                    },
                    "execution_diagnostics": {
                        "success": True,
                        "trade_count": 7,
                    },
                }
            }
        }
    }

    metrics = boundary_service._metrics(report, "trend", 25)

    assert metrics["success"] is True
    assert metrics["metrics_source"] == "candidate.raw_metrics_before_effective_25d_gate"
    assert metrics["total_return"] == pytest.approx(0.12)
    assert metrics["max_drawdown"] == pytest.approx(-0.03)
    assert metrics["sharpe_ratio"] == pytest.approx(1.4)
    assert metrics["trade_count"] == 7
    assert _evaluation_failure(metrics) == ""


def test_metrics_missing_required_nodes_fails_closed() -> None:
    metrics = boundary_service._metrics(
        {"results": {"trend__25": {"candidate": {"execution_diagnostics": {"success": True}}}}},
        "trend",
        25,
    )

    assert metrics["metrics_source"] == "missing"
    assert _evaluation_failure(metrics) == "offline_evaluation_metrics_missing"


def test_opportunity_boundary_uses_only_frozen_rl_reachable_slots() -> None:
    assert _reachable_rl_serving_symbols(
        {
            "diagnostics": {
                "trader": {
                    "rl_serving_summary": {
                        "status": "ready",
                        "seat_symbol_count": 2,
                        "active_symbols": ["S1", "S2", "S3"],
                        "projection": {"status": "ready"},
                    }
                }
            }
        }
    ) == ["S1", "S2"]
    assert _reachable_rl_serving_symbols({"diagnostics": {"trader": {}}}) == []


def test_fixed_hold_control_uses_actual_positive_formal_symbols_with_shared_limits() -> None:
    entries = _rl_positive_target_symbols(
        {
            "signals": [
                {"symbol": "S1", "target_position": 0.2},
                {"symbol": "S2", "target_position": 0.4},
                {"symbol": "S1", "target_position": 0.3},
                {"symbol": "S3", "target_position": 0.4},
                {"symbol": "S4", "target_position": 0.0},
            ]
        }
    )
    assert entries == ["S2", "S3", "S1"]
    active, signals, accepted = _advance_fixed_hold_signals(
        active=[],
        entries=entries,
        limits=_Limits(
            max_orders=2,
            max_position=0.3,
            target_gross_exposure=0.9,
        ),
        current_index=10,
        holding_days=20,
    )
    assert active == [(30, "S2", pytest.approx(0.0225)), (30, "S3", pytest.approx(0.0225))]
    assert signals == [
        {"symbol": "S2", "target_position": pytest.approx(0.0225)},
        {"symbol": "S3", "target_position": pytest.approx(0.0225)},
    ]
    assert accepted == ["S2", "S3"]


def test_fixed_hold_skips_one_lot_unaffordable_symbol_and_uses_next_candidate() -> None:
    active, signals, accepted = _advance_fixed_hold_signals(
        active=[],
        entries=["EXPENSIVE", "EXECUTABLE"],
        limits=_Limits(
            max_orders=1,
            max_position=0.075,
            target_gross_exposure=0.225,
        ),
        current_index=10,
        holding_days=10,
        entry_prices={"EXPENSIVE": 200.0, "EXECUTABLE": 100.0},
        initial_capital=200000.0,
    )

    assert accepted == ["EXECUTABLE"]
    assert len(active) == 1
    assert active[0][1] == "EXECUTABLE"
    assert active[0][2] == pytest.approx(0.05)
    assert signals == [{"symbol": "EXECUTABLE", "target_position": pytest.approx(0.05)}]


def test_fixed_hold_one_lot_sizing_still_respects_total_gross_limit() -> None:
    active, signals, accepted = _advance_fixed_hold_signals(
        active=[],
        entries=["S1", "S2", "S3"],
        limits=_Limits(
            max_orders=3,
            max_position=0.075,
            target_gross_exposure=0.10,
        ),
        current_index=10,
        holding_days=10,
        entry_prices={"S1": 120.0, "S2": 80.0, "S3": 20.0},
        initial_capital=200000.0,
    )

    assert accepted == ["S1", "S2"]
    assert sum(float(row["target_position"]) for row in signals) == pytest.approx(0.10)
    assert all(float(row["target_position"]) <= 0.075 for row in signals)
    assert len(active) == 2


@pytest.mark.parametrize(("symbol", "expected_weight"), [("688001.SH", 0.32), ("000001.SZ", 0.16)])
def test_fixed_hold_uses_market_minimum_buy_quantity(symbol: str, expected_weight: float) -> None:
    _active, signals, accepted = _advance_fixed_hold_signals(
        active=[], entries=[symbol], limits=_Limits(max_orders=1, max_position=0.4, target_gross_exposure=0.8),
        current_index=0, holding_days=10, entry_prices={symbol: 80.0}, initial_capital=50000.0,
    )
    assert accepted == [symbol]
    assert signals == [{"symbol": symbol, "target_position": pytest.approx(expected_weight)}]


def test_fixed_hold_star_cap_rejection_preserves_order_slot_for_next_candidate() -> None:
    _active, signals, accepted = _advance_fixed_hold_signals(
        active=[], entries=["688001.SH", "000001.SZ", "000002.SZ"],
        limits=_Limits(max_orders=1, max_position=0.4, target_gross_exposure=0.8),
        current_index=0, holding_days=10,
        entry_prices={"688001.SH": 150.0, "000001.SZ": 80.0, "000002.SZ": 10.0}, initial_capital=50000.0,
    )
    assert accepted == ["000001.SZ"]
    assert signals == [{"symbol": "000001.SZ", "target_position": pytest.approx(0.16)}]


def test_fixed_hold_star_minimum_respects_remaining_gross_exposure() -> None:
    active, signals, accepted = _advance_fixed_hold_signals(
        active=[(5, "000002.SZ", 0.1)], entries=["688001.SH", "000001.SZ"],
        limits=_Limits(max_orders=2, max_position=0.4, target_gross_exposure=0.4),
        current_index=0, holding_days=10,
        entry_prices={"688001.SH": 80.0, "000001.SZ": 80.0}, initial_capital=50000.0,
    )
    assert accepted == ["000001.SZ"]
    assert sum(weight for _expiry, _symbol, weight in active) == pytest.approx(0.26)
    assert {row["symbol"] for row in signals} == {"000001.SZ", "000002.SZ"}


def test_fixed_hold_star_target_executes_in_real_offline_engine() -> None:
    import pandas as pd

    from backtest.engine.real_daily_backtest import RealDailyBacktestEngine
    from share.contracts.evaluation_contracts import EvaluationConfig
    from share.contracts.evaluation_enums import EvaluationMode, EvaluatorType

    symbol = "688001.SH"
    _active, signals, _accepted = _advance_fixed_hold_signals(
        active=[], entries=[symbol], limits=_Limits(max_orders=1, max_position=0.4, target_gross_exposure=0.8),
        current_index=0, holding_days=10, entry_prices={symbol: 80.0}, initial_capital=50000.0,
    )

    class FixedTargetStrategy:
        def generate_signals(self, *_args: object, **_kwargs: object) -> list[dict[str, object]]:
            return signals

    market = pd.DataFrame({
        "date": pd.to_datetime(["2026-01-05", "2026-01-06"]),
        "open": [80.0, 80.0], "high": [81.0, 81.0], "low": [79.0, 79.0],
        "close": [80.0, 80.0], "volume": [10000, 10000],
    })
    result = RealDailyBacktestEngine().run_backtest(
        EvaluationConfig(
            evaluator_type=EvaluatorType.BACKTEST, evaluation_mode=EvaluationMode.BACKTEST,
            symbol=symbol, initial_capital=50000.0, commission=0.00012, slippage=0.0,
        ),
        strategy_instance=FixedTargetStrategy(), market_data=market,
    )
    trades = result.get("trade_history")
    assert isinstance(trades, list)
    assert len(trades) == 1
    assert trades[0]["executed_quantity"] == pytest.approx(200)
    assert "2026-01-06T09:30:00" in str(trades[0]["timestamp"])


def test_opportunity_boundary_normalizes_limits_to_independent_seat_account() -> None:
    limits = _resolve_limits(
        {
            "diagnostics": {
                "generation_limits": {
                    "inputs": {"max_position_size": 0.30},
                    "derived": {
                        "max_orders_per_trader_effective": 3,
                        "target_gross_exposure_effective": 0.90,
                    },
                }
            },
            "signals": [{"seat_to_account_position_scale": 0.25}],
        }
    )

    assert limits.max_orders == 3
    assert limits.max_position == pytest.approx(0.30)
    assert limits.target_gross_exposure == pytest.approx(0.90)


def test_opportunity_boundary_does_not_require_frozen_seat_account_scale() -> None:
    limits = _resolve_limits(
        {
            "diagnostics": {
                "generation_limits": {
                    "inputs": {"max_position_size": 0.30},
                    "derived": {
                        "max_orders_per_trader_effective": 3,
                        "target_gross_exposure_effective": 0.90,
                    },
                }
            },
            "signals": [],
        }
    )

    assert limits.max_position == pytest.approx(0.30)
    assert limits.target_gross_exposure == pytest.approx(0.90)


def test_opportunity_boundary_uses_safe_standard_limits_when_plan_limits_are_missing() -> None:
    limits = _resolve_limits({"signals": []})

    assert limits.max_orders == 3
    assert limits.max_position == pytest.approx(0.30)
    assert limits.target_gross_exposure == pytest.approx(0.90)


def test_opportunity_boundary_reports_not_mature_without_writing_research_plans(tmp_path: Path) -> None:
    raw_daily_dir = tmp_path / "unified" / "raw" / "stock" / "stock_daily" / "daily"
    for day in ("20260102", "20260105", "20260106"):
        _write_market_day(raw_daily_dir, day, "symbol,open\nS1,10\n")
    runtime_root = tmp_path / "runtime_data"
    _write_json(
        runtime_root / "candidate_history" / "2026-01-02_candidate_symbols_by_trader.json",
        {"candidate_scores_by_trader": {"trend": [{"symbol": "S1", "score": 1.0}]}},
    )
    plan_root = tmp_path / "plans"
    _write_json(
        plan_root / "2026-01-02" / "trading_plan_trend.json",
        {
            "plan_metadata": {"cost_model": {"commission": 0.00012, "slippage": 0.0002}},
            "signals": [{"seat_to_account_position_scale": 0.25}],
        },
    )
    output_root = tmp_path / "research"

    report = generate_candidate_opportunity_boundary_report(
        plan_root=plan_root,
        runtime_root=runtime_root,
        unified_root=tmp_path / "unified",
        output_root=output_root,
        trader_type="trend",
        signal_window_start="2026-01-02",
        signal_window_end="2026-01-02",
        data_cutoff_date="2026-01-06",
        holding_days=5,
        min_signal_days=1,
    )

    assert report["status"] == "insufficient_mature_signal_days"
    coverage = report["coverage"]
    assert isinstance(coverage, dict)
    assert coverage["signal_days_eligible"] == 0
    assert coverage["not_mature_days"] == ["2026-01-02"]
    assert not output_root.exists()


def test_opportunity_boundary_accepts_frozen_selector_snapshot_without_legacy_history(tmp_path: Path) -> None:
    raw_daily_dir = tmp_path / "unified" / "raw" / "stock" / "stock_daily" / "daily"
    for day in ("20260102", "20260105", "20260106"):
        _write_market_day(raw_daily_dir, day, "symbol,open\nS1,10\n")
    snapshot_root = tmp_path / "frozen_selector_snapshots"
    _write_json(
        snapshot_root / "2026-01-02_stock_selection_by_trader.json",
        {
            "stock_selector_version_id": "selector_current_test",
            "stock_selection_by_trader": {"trend": {"selected_symbols": ["S1"]}},
        },
    )
    plan_root = tmp_path / "plans"
    _write_json(
        plan_root / "2026-01-02" / "trading_plan_trend.json",
        {
            "plan_metadata": {"cost_model": {"commission": 0.00012, "slippage": 0.0002}},
            "signals": [{"seat_to_account_position_scale": 0.25}],
        },
    )

    report = generate_candidate_opportunity_boundary_report(
        plan_root=plan_root,
        runtime_root=tmp_path / "runtime_data",
        unified_root=tmp_path / "unified",
        output_root=tmp_path / "research",
        trader_type="trend",
        signal_window_start="2026-01-02",
        signal_window_end="2026-01-02",
        data_cutoff_date="2026-01-06",
        holding_days=5,
        min_signal_days=1,
        candidate_snapshot_root=snapshot_root,
    )

    assert report["status"] == "insufficient_mature_signal_days"
    coverage = report["coverage"]
    assert isinstance(coverage, dict)
    assert coverage["missing_candidate_days"] == []
    assert coverage["not_mature_days"] == ["2026-01-02"]
    inputs = report["inputs"]
    assert isinstance(inputs, dict)
    assert inputs["candidate_source_kind"] == "frozen_selector_and_formal_rl_serving_projection"
    assert inputs["selector_candidate_symbol_semantics"] == "stock_selection_by_trader.<trader>.selected_symbols"
    assert inputs["rl_reachable_symbol_semantics"] == "diagnostics.trader.rl_serving_summary.active_symbols"


def test_opportunity_boundary_separates_selector_pool_from_frozen_rl_slots(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    raw_daily_dir = tmp_path / "unified" / "raw" / "stock" / "stock_daily" / "daily"
    for day, s1, s2 in (("20260102", 10, 10), ("20260105", 10, 10), ("20260106", 12, 15)):
        _write_market_day(raw_daily_dir, day, f"symbol,open\nS1,{s1}\nS2,{s2}\n")
    snapshot_root = tmp_path / "frozen_selector_snapshots"
    _write_json(
        snapshot_root / "2026-01-02_stock_selection_by_trader.json",
        {"stock_selection_by_trader": {"trend": {"selected_symbols": ["S1", "S2"]}}},
    )
    plan_root = tmp_path / "plans"
    _write_json(
        plan_root / "2026-01-02" / "trading_plan_trend.json",
        {
            "plan_metadata": {"cost_model": {"commission": 0.00012, "slippage": 0.0002}},
            "signals": [
                {
                    "symbol": "S2",
                    "target_position": 0.1,
                    "seat_to_account_position_scale": 0.25,
                }
            ],
        },
    )

    def fake_offline_eval(**_kwargs: object) -> dict[str, object]:
        return {
            "results": {
                "trend__2": {
                    "candidate": {
                        "metrics": {"total_return": 0.01, "trade_count": 1},
                        "execution_diagnostics": {"success": True, "cash_utilization": {"avg_invested_ratio": 0.1}},
                    }
                }
            }
        }

    monkeypatch.setattr(boundary_service, "generate_trading_plan_offline_evaluation_report", fake_offline_eval)
    report = generate_candidate_opportunity_boundary_report(
        plan_root=plan_root,
        runtime_root=tmp_path / "runtime_data",
        unified_root=tmp_path / "unified",
        output_root=tmp_path / "research",
        trader_type="trend",
        signal_window_start="2026-01-02",
        signal_window_end="2026-01-02",
        data_cutoff_date="2026-01-06",
        holding_days=1,
        min_signal_days=1,
        candidate_snapshot_root=snapshot_root,
    )

    assert report["status"] == "ready"
    assert report["schema_version"] == "candidate_opportunity_boundary_v3_1"
    run_root = tmp_path / "research" / "trend_20260102_20260102_h1"
    selector_oracle = json.loads((run_root / "selector_oracle_plans" / "2026-01-02" / "trading_plan_trend.json").read_text(encoding="utf-8"))
    rl_reachable_oracle = json.loads((run_root / "rl_reachable_oracle_plans" / "2026-01-02" / "trading_plan_trend.json").read_text(encoding="utf-8"))
    rl_selected_fixed = json.loads((run_root / "rl_selected_fixed_hold" / "2026-01-02" / "trading_plan_trend.json").read_text(encoding="utf-8"))
    assert selector_oracle["signals"] == [
        {"symbol": "S1", "target_position": pytest.approx(0.30)},
        {"symbol": "S2", "target_position": pytest.approx(0.30)},
    ]
    assert rl_reachable_oracle["signals"] == [{"symbol": "S1", "target_position": pytest.approx(0.30)}]
    assert rl_selected_fixed["signals"] == [{"symbol": "S2", "target_position": pytest.approx(0.30)}]


def test_opportunity_boundary_does_not_emit_pseudo_formal_dynamic_clone(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    raw_daily_dir = tmp_path / "unified" / "raw" / "stock" / "stock_daily" / "daily"
    for day in ("20260102", "20260105", "20260106"):
        _write_market_day(raw_daily_dir, day, "symbol,open\nS1,10\n")

    runtime_root = tmp_path / "runtime_data"
    _write_json(
        runtime_root / "candidate_history" / "2026-01-02_candidate_symbols_by_trader.json",
        {"candidate_scores_by_trader": {"trend": [{"symbol": "S1", "score": 1.0}]}},
    )
    plan_root = tmp_path / "plans"
    for day, target in (("2026-01-02", 0.1), ("2026-01-05", 0.2)):
        _write_json(
            plan_root / day / "trading_plan_trend.json",
            {
                "plan_metadata": {"cost_model": {"commission": 0.00012, "slippage": 0.0002}},
                "diagnostics": {
                    "generation_limits": {
                        "inputs": {"max_position_size": 0.3},
                        "derived": {
                            "max_orders_per_trader_effective": 3,
                            "target_gross_exposure_effective": 0.9,
                        },
                    }
                },
                "signals": [{"symbol": "S1", "target_position": target, "seat_to_account_position_scale": 0.25}],
            },
        )

    def fake_offline_eval(**_kwargs: object) -> dict[str, object]:
        return {
            "results": {
                "trend__2": {
                    "candidate": {
                        "metrics": {"total_return": 0.01, "trade_count": 1},
                        "execution_diagnostics": {"success": True, "cash_utilization": {"avg_invested_ratio": 0.1}},
                    }
                }
            }
        }

    monkeypatch.setattr(boundary_service, "generate_trading_plan_offline_evaluation_report", fake_offline_eval)
    report = generate_candidate_opportunity_boundary_report(
        plan_root=plan_root,
        runtime_root=runtime_root,
        unified_root=tmp_path / "unified",
        output_root=tmp_path / "research",
        trader_type="trend",
        signal_window_start="2026-01-02",
        signal_window_end="2026-01-02",
        data_cutoff_date="2026-01-06",
        holding_days=1,
        min_signal_days=1,
    )

    result = report["result"]
    assert isinstance(result, dict)
    assert "formal_signal_clone" not in result
    assert "formal_signal_clone_root" not in result
    semantics = result["capture_rate_semantics"]
    assert isinstance(semantics, dict)
    assert semantics["projection_capture_rate"] == ("rl_reachable_boundary_div_selector_boundary;hindsight_opportunity_coverage_only_not_projection_quality")
    downstream = result["downstream_dynamic_attribution"]
    assert isinstance(downstream, dict)
    assert downstream["status"] == "not_evaluated_by_opportunity_boundary"
    assert not (tmp_path / "research" / "trend_20260102_20260102_h1" / "formal_signal_clone").exists()


def test_opportunity_boundary_keeps_low_deployment_capture_as_weak_evidence(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    raw_daily_dir = tmp_path / "unified" / "raw" / "stock" / "stock_daily" / "daily"
    for day in ("20260102", "20260105", "20260106"):
        _write_market_day(raw_daily_dir, day, "symbol,open\nS1,10\n")

    runtime_root = tmp_path / "runtime_data"
    _write_json(
        runtime_root / "candidate_history" / "2026-01-02_candidate_symbols_by_trader.json",
        {"candidate_scores_by_trader": {"stable": [{"symbol": "S1", "score": 1.0}]}},
    )
    plan_root = tmp_path / "plans"
    _write_json(
        plan_root / "2026-01-02" / "trading_plan_stable.json",
        {
            "plan_metadata": {"cost_model": {"commission": 0.00012, "slippage": 0.0002}},
            "diagnostics": {
                "generation_limits": {
                    "inputs": {"max_position_size": 0.3},
                    "derived": {
                        "max_orders_per_trader_effective": 3,
                        "target_gross_exposure_effective": 0.9,
                    },
                }
            },
            "signals": [{"symbol": "S1", "target_position": 0.1, "seat_to_account_position_scale": 0.25}],
        },
    )

    def fake_offline_eval(**kwargs: object) -> dict[str, object]:
        plan_root_arg = str(kwargs["plan_root"])
        total_return = 0.10 if plan_root_arg.endswith("oracle_plans") else 0.01
        return {
            "results": {
                "stable__2": {
                    "candidate": {
                        "metrics": {"total_return": total_return, "trade_count": 1},
                        "execution_diagnostics": {
                            "success": True,
                            "cash_utilization": {"avg_invested_ratio": 0.0294},
                        },
                    }
                }
            }
        }

    monkeypatch.setattr(boundary_service, "generate_trading_plan_offline_evaluation_report", fake_offline_eval)
    report = generate_candidate_opportunity_boundary_report(
        plan_root=plan_root,
        runtime_root=runtime_root,
        unified_root=tmp_path / "unified",
        output_root=tmp_path / "research",
        trader_type="stable",
        signal_window_start="2026-01-02",
        signal_window_end="2026-01-02",
        data_cutoff_date="2026-01-06",
        holding_days=1,
        min_signal_days=1,
    )

    result = report["result"]
    assert isinstance(result, dict)
    assert result["projection_capture_status"] == "ready"
    assert result["rl_selection_capture_status"] == "ready"
    assert result["capture_confidence"] == "low_deployment"
    assert result["projection_capture_rate"] == pytest.approx(1.0)
    assert result["rl_selection_capture_rate"] == pytest.approx(0.1)
    assert result["total_capture_rate"] == pytest.approx(0.1)


def test_opportunity_boundary_still_rejects_capture_without_fixed_hold_trades(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    raw_daily_dir = tmp_path / "unified" / "raw" / "stock" / "stock_daily" / "daily"
    for day in ("20260102", "20260105", "20260106"):
        _write_market_day(raw_daily_dir, day, "symbol,open\nS1,10\n")

    runtime_root = tmp_path / "runtime_data"
    _write_json(
        runtime_root / "candidate_history" / "2026-01-02_candidate_symbols_by_trader.json",
        {"candidate_scores_by_trader": {"stable": [{"symbol": "S1", "score": 1.0}]}},
    )
    plan_root = tmp_path / "plans"
    _write_json(
        plan_root / "2026-01-02" / "trading_plan_stable.json",
        {
            "plan_metadata": {"cost_model": {"commission": 0.00012, "slippage": 0.0002}},
            "signals": [{"seat_to_account_position_scale": 0.25}],
        },
    )

    def fake_offline_eval(**kwargs: object) -> dict[str, object]:
        plan_root_arg = str(kwargs["plan_root"])
        total_return = 0.10 if plan_root_arg.endswith("oracle_plans") else 0.01
        return {
            "results": {
                "stable__2": {
                    "candidate": {
                        "metrics": {"total_return": total_return, "trade_count": 0},
                        "execution_diagnostics": {
                            "success": True,
                            "cash_utilization": {"avg_invested_ratio": 0.0},
                        },
                    }
                }
            }
        }

    monkeypatch.setattr(boundary_service, "generate_trading_plan_offline_evaluation_report", fake_offline_eval)
    report = generate_candidate_opportunity_boundary_report(
        plan_root=plan_root,
        runtime_root=runtime_root,
        unified_root=tmp_path / "unified",
        output_root=tmp_path / "research",
        trader_type="stable",
        signal_window_start="2026-01-02",
        signal_window_end="2026-01-02",
        data_cutoff_date="2026-01-06",
        holding_days=1,
        min_signal_days=1,
    )

    result = report["result"]
    assert isinstance(result, dict)
    assert result["projection_capture_status"] == "ready"
    assert result["rl_selection_capture_status"] == "insufficient_selected_fixed_hold_deployment"
    assert result["rl_selection_capture_rate"] is None


def test_current_fair25d_bundle_is_colocated_and_uses_all_four_traders(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    plan_root = tmp_path / "generated_plans" / "abc123"
    plan_root.mkdir(parents=True)
    snapshot_root = tmp_path / "selector_snapshots" / "batch"
    snapshot_root.mkdir(parents=True)
    label_versions = {
        "stable": "label_v7_industry_neutral_quality_guard_v2_h12",
        "trend": "label_v7_industry_neutral_trend_retention_v2_h10",
        "opportunistic": "label_v7_industry_neutral_asymmetric_offense_v2_h5",
        "explorer": "label_v7_industry_neutral_explorer_repair_horizon_confirmation_v1_h5",
    }
    calendar_day = date(2026, 6, 23)
    available_days: list[str] = []
    while len(available_days) < 26:
        if calendar_day.weekday() < 5:
            available_days.append(calendar_day.isoformat())
        calendar_day += timedelta(days=1)
    for snapshot_day in available_days[:-1]:
        _write_json(
            snapshot_root / f"{snapshot_day}_stock_selection_by_trader.json",
            {
                "stock_selection_by_trader": {
                    trader: {"diagnostics": {"label_version": label_version}}
                    for trader, label_version in label_versions.items()
                }
            },
        )
    report_path = tmp_path / "fair_root" / "offline_eval_reports" / "fair25d.json"
    trader_evidence = {
        trader: {
            "stock_selection_snapshot_path": (
                snapshot_root / f"{available_days[-2]}_stock_selection_by_trader.json"
            ).as_posix()
        }
        for trader in ("stable", "trend", "opportunistic", "explorer")
    }
    results = {
        f"{trader}__25": {
            "window_start": available_days[1],
            "window_end": available_days[-1],
        }
        for trader in ("stable", "trend", "opportunistic", "explorer")
    }
    _write_json(
        report_path,
        {
            "inputs": {
                "alignment_mode": "formal-current",
                "plan_root": plan_root.as_posix(),
                "trader_evidence_window_end": trader_evidence,
                "available_days": available_days,
            },
            "config": {"initial_capital": 200000.0, "horizons": [25]},
            "results": results,
        },
    )
    called: list[str] = []
    minimum_signal_days: list[int] = []
    holding_days_by_call: list[int] = []
    signal_windows: list[tuple[str, str]] = []
    data_cutoffs: list[str] = []

    def fake_boundary(**kwargs: object) -> dict[str, object]:
        trader = str(kwargs["trader_type"])
        called.append(trader)
        minimum_signal_days.append(int(kwargs["min_signal_days"]))
        holding_days_by_call.append(int(kwargs["holding_days"]))
        signal_windows.append(
            (str(kwargs["signal_window_start"]), str(kwargs["signal_window_end"]))
        )
        data_cutoffs.append(str(kwargs["data_cutoff_date"]))
        return {
            "status": "ready",
            "coverage": {"signal_days_eligible": 19, "signal_days_total": 25},
            "result": {
                "selector_opportunity_boundary": {
                    "total_return": 0.08,
                    "max_drawdown": -0.015,
                    "execution_diagnostics": {"cash_utilization": {"avg_invested_ratio": 0.18}},
                },
                "rl_reachable_opportunity_boundary": {
                    "total_return": 0.04,
                    "max_drawdown": -0.01,
                    "execution_diagnostics": {"cash_utilization": {"avg_invested_ratio": 0.12}},
                },
                "rl_selected_fixed_hold": {
                    "total_return": 0.01,
                    "max_drawdown": -0.02,
                },
                "projection_capture_rate": 0.5,
                "rl_selection_capture_rate": 0.25,
                "total_capture_rate": 0.125,
            },
        }

    monkeypatch.setattr(
        boundary_service,
        "generate_candidate_opportunity_boundary_report",
        fake_boundary,
    )
    bundle = generate_current_fair25d_opportunity_boundary_bundle(
        offline_eval_report_path=report_path,
        runtime_root=tmp_path / "runtime",
        unified_root=tmp_path / "unified",
    )

    assert bundle["status"] == "ready"
    assert called == ["stable", "trend", "opportunistic", "explorer"]
    assert holding_days_by_call == [12, 10, 5, 5]
    assert minimum_signal_days == [13, 15, 20, 20]
    assert signal_windows == [(available_days[0], available_days[-2])] * 4
    assert data_cutoffs == [available_days[-1]] * 4
    expected_path = current_fair25d_opportunity_boundary_bundle_path(report_path)
    assert bundle["artifact_path"] == expected_path.as_posix()
    persisted = json.loads(expected_path.read_text(encoding="utf-8"))
    assert persisted["schema_version"] == "current_fair25d_opportunity_boundary_bundle_v8"
    assert persisted["source"]["request_fingerprint"] == "abc123"
    assert persisted["source"]["source_fair25d_initial_capital"] == pytest.approx(200000.0)
    assert persisted["source"]["opportunity_standard_seat_initial_capital"] == pytest.approx(50000.0)
    assert persisted["window"]["opportunity_holding_days_by_trader"] == {
        "stable": 12,
        "trend": 10,
        "opportunistic": 5,
        "explorer": 5,
    }
    assert persisted["source"]["selector_label_version_by_trader"] == label_versions
    assert persisted["source"]["selector_snapshot_count"] == 25
    assert persisted["window"] == {
        "signal_window_start": available_days[0],
        "signal_window_end": available_days[-2],
        "execution_window_start": available_days[1],
        "execution_window_end": available_days[-1],
        "fair25d_horizon": 25,
        "opportunity_holding_days_by_trader": {
            "stable": 12,
            "trend": 10,
            "opportunistic": 5,
            "explorer": 5,
        },
    }
    assert persisted["by_trader"]["trend"]["holding_days"] == 10
    assert persisted["by_trader"]["trend"]["required_mature_signal_days"] == 15
    assert persisted["by_trader"]["trend"]["mature_signal_days"] == 19
    assert persisted["by_trader"]["trend"]["selector_opportunity_boundary_total_return"] == pytest.approx(0.08)
    assert persisted["by_trader"]["trend"]["rl_reachable_opportunity_boundary_total_return"] == pytest.approx(0.04)
    assert persisted["by_trader"]["trend"]["selector_opportunity_boundary_average_invested_ratio"] == pytest.approx(0.18)
    assert persisted["by_trader"]["trend"]["rl_reachable_opportunity_boundary_average_invested_ratio"] == pytest.approx(0.12)


def test_current_fair25d_opportunity_bundle_uses_resolved_payload_without_reopening(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    report_path = tmp_path / "validated-report.json"
    payload = {
        "inputs": {"alignment_mode": "formal-current", "plan_root": "missing-plan-root"},
        "config": {"initial_capital": 200000, "horizons": [25]},
    }

    def reject_read(_path: Path) -> dict[str, object]:
        raise AssertionError("resolved payload should be consumed without reopening the report")

    monkeypatch.setattr(boundary_service, "_read_json", reject_read)
    with pytest.raises(ValueError, match="fair25d_plan_root_missing"):
        boundary_service.generate_current_fair25d_opportunity_boundary_bundle(
            offline_eval_report_path=report_path,
            offline_eval_payload=payload,
            runtime_root=tmp_path / "runtime",
            unified_root=tmp_path / "unified",
        )
