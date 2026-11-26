from __future__ import annotations

import json
from collections.abc import Generator
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from zservices.trading.calendar_service import clear_configured_calendar_service_for_tests


@pytest.fixture(autouse=True)
def _clear_calendar_facade_between_cases() -> Generator[None, None, None]:
    """离线评估测试不继承其他测试留下的 calendar compatibility provider。"""
    clear_configured_calendar_service_for_tests()
    yield
    clear_configured_calendar_service_for_tests()


def _write_json(path: Path, obj: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _require_json_dict(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    result: dict[str, object] = {}
    for key, item in value.items():
        assert isinstance(key, str)
        result[key] = item
    return result


def _require_json_rows(value: object) -> list[dict[str, object]]:
    assert isinstance(value, list)
    return [_require_json_dict(item) for item in value]


def _require_object_list(value: object) -> list[object]:
    assert isinstance(value, list)
    return value


def _require_json_path(value: object, *keys: str) -> dict[str, object]:
    current = _require_json_dict(value)
    for key in keys:
        current = _require_json_dict(current[key])
    return current


def _require_float(value: object) -> float:
    assert isinstance(value, (int, float))
    assert not isinstance(value, bool)
    return float(value)


def test_official_order_replay_matches_named_seat_t1_open_execution(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import pandas as pd

    from zservices.trading import trading_plan_offline_evaluation_service as svc
    from zservices.trading.named_seat_order_execution import execute_named_seat_orders_at_open

    class _DataManager:
        def get_stock_data(self, *args: object, **kwargs: object) -> pd.DataFrame:
            return pd.DataFrame(
                {
                    "open": [11.0],
                    "high": [11.2],
                    "low": [10.8],
                    "close": [11.0],
                    "volume": [100000.0],
                    "pre_close": [10.0],
                },
                index=pd.to_datetime(["2026-01-06"]),
            )

    monkeypatch.setattr(
        "zservices.trading.named_seat_order_execution.get_local_unified_data_manager",
        lambda: _DataManager(),
    )
    monkeypatch.setattr(
        "zservices.trading.named_seat_order_execution.load_stk_limit_snapshot",
        lambda _day: {"000001.SZ": {"up_limit": 12.0, "down_limit": 8.0}},
    )
    monkeypatch.setattr(
        "zservices.trading.named_seat_order_execution.load_suspend_snapshot",
        lambda _day: set(),
    )
    monkeypatch.setattr(
        svc,
        "_load_close_price_map_for_symbol",
        lambda **_kwargs: {"2026-01-05": 10.0, "2026-01-06": 11.0},
    )
    orders = [
        {
            "symbol": "000001.SZ",
            "action": "buy",
            "quantity": 100.0,
            "price": 10.0,
            "owner_trader": "stable",
            "seat_id": "stable",
        }
    ]
    prior_snapshot = {
        "as_of_date": "2026-01-05",
        "seat_cash_by_id": {
            "stable": 50000.0,
            "trend": 50000.0,
            "opportunistic": 50000.0,
            "explorer": 50000.0,
        },
        "positions": {},
    }
    shared = execute_named_seat_orders_at_open(
        prior_snapshot=prior_snapshot,
        orders=orders,
        plan_date="2026-01-05",
        execution_date="2026-01-06",
        commission=0.00012,
        slippage=0.0002,
    )
    def run_offline_replay() -> dict[str, object]:
        return svc._build_official_order_based_paper_replay(
            execution_meta_by_date={
                "2026-01-06": {"plan_day": "2026-01-05", "orders": orders}
            },
            days=["2026-01-05", "2026-01-06"],
            initial_capital=200000.0,
            commission=0.00012,
            slippage=0.0002,
            evaluation_seat_id="stable",
        )

    offline = run_offline_replay()

    shared_fill = _require_json_rows(shared["fills"])[0]
    offline_trade = _require_json_rows(offline["trade_history"])[0]
    assert float(shared_fill["planned_price"]) == 10.0
    assert float(shared_fill["price"]) == pytest.approx(11.0022)
    assert float(offline_trade["executed_price"]) == pytest.approx(float(shared_fill["price"]))
    assert float(offline_trade["executed_quantity"]) == float(shared_fill["quantity"])
    assert float(offline_trade["fees"]) == pytest.approx(float(shared_fill["fees_total"]))
    diagnostics = svc._extract_execution_diagnostics(result=offline, signals_by_date={}, window_end="2026-01-06")
    cost = _require_json_dict(diagnostics["cost"])
    assert cost["slippage_cost_abs"] == pytest.approx(0.22)
    assert cost["fees_total"] == pytest.approx(float(shared_fill["fees_total"]))

    missing_fee_fill = dict(shared_fill)
    del missing_fee_fill["fees_total"]
    with monkeypatch.context() as patched:
        patched.setattr(svc, "execute_named_seat_orders_at_open", lambda **_kwargs: {**shared, "fills": [missing_fee_fill]})
        missing_fee_replay = run_offline_replay()
    missing_fee_cost = _require_json_dict(svc._extract_execution_diagnostics(
        result=missing_fee_replay, signals_by_date={}, window_end="2026-01-06",
    )["cost"])
    assert missing_fee_cost["fees_total"] is None
    assert missing_fee_cost["slippage_cost_abs"] == cost["slippage_cost_abs"]

    zero_fee = svc._extract_execution_diagnostics(
        result={**offline, "trade_history": [{**offline_trade, "fees": 0.0, "fee": 9.0}]},
        signals_by_date={},
        window_end="2026-01-06",
    )
    assert _require_json_dict(zero_fee["cost"])["fees_total"] == 0.0

    incomplete_trade = dict(offline_trade)
    incomplete_trade.pop("slippage")
    incomplete = svc._extract_execution_diagnostics(
        result={**offline, "trade_history": [offline_trade, incomplete_trade]},
        signals_by_date={},
        window_end="2026-01-06",
    )
    assert _require_json_dict(incomplete["cost"])["slippage_cost_abs"] is None

    zero_slippage = svc._extract_execution_diagnostics(
        result={**offline, "trade_history": [{**offline_trade, "slippage": 0.0}]},
        signals_by_date={},
        window_end="2026-01-06",
    )
    assert _require_json_dict(zero_slippage["cost"])["slippage_cost_abs"] == 0.0
    assert offline["capital_scope"] == "named_seat"
    assert offline["evaluation_seat_id"] == "stable"
    assert offline["evaluation_initial_capital"] == pytest.approx(50000.0)
    assert all(
        float(row["portfolio_value"]) < 60000.0
        for row in _require_json_rows(offline["portfolio_history"])
    )


@pytest.mark.parametrize("seat", ["stable", ""])
@pytest.mark.parametrize("fault", ["none", "empty", "missing_day", "missing_symbol", "old_date", "old_schema", "nan", "bool", "suspended_held", "suspended_unheld", "raw_suspended_held", "raw_suspension_unconfirmed", "missing_plan_day"])
def test_frozen_order_score_keeps_fills_and_held_values_on_same_input(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, seat: str, fault: str,
) -> None:
    import copy

    import pandas as pd

    from zservices.trading import named_seat_order_execution as execution, trading_plan_offline_evaluation_service as svc

    class LocalMarket:
        def get_stock_data(self, *_args: object, **_kwargs: object) -> pd.DataFrame:
            return pd.DataFrame({"open": [10.0, 10.3], "high": [10.5, 10.5], "low": [9.5, 10.0],
                "close": [10.2, 10.4], "volume": [100000.0, 100000.0], "pre_close": [10.0, 10.2]},
                index=pd.to_datetime(["2026-01-06", "2026-01-07"]))

    monkeypatch.setattr(execution, "get_local_unified_data_manager", lambda: LocalMarket())
    monkeypatch.setattr(execution, "load_stk_limit_snapshot", lambda _day: {})
    monkeypatch.setattr(execution, "load_suspend_snapshot", lambda _day: set())
    frozen = {day: execution.build_named_seat_execution_market_snapshot(
        symbols=["000001.SZ"], plan_date=plan, execution_date=day,
    ) for plan, day in [("2026-01-05", "2026-01-06"), ("2026-01-06", "2026-01-07")]}

    def forbidden_live_read(*_args: object, **_kwargs: object) -> object:
        raise AssertionError("explicit frozen scoring cannot read mutable market inputs")

    monkeypatch.setattr(execution, "get_local_unified_data_manager", forbidden_live_read)
    monkeypatch.setattr(execution, "load_suspend_snapshot", forbidden_live_read)
    monkeypatch.setattr(execution, "load_stk_limit_snapshot", forbidden_live_read)
    monkeypatch.setattr(svc, "_load_close_price_map_for_symbol", forbidden_live_read)
    monkeypatch.setattr(svc, "load_suspend_snapshot", forbidden_live_read)
    market = _require_json_dict(frozen["2026-01-07"])
    daily = _require_json_dict(market["daily_by_symbol"])
    price = _require_json_dict(daily["000001.SZ"])
    if fault == "empty":
        frozen.clear()
    elif fault == "missing_day":
        frozen.pop("2026-01-07")
    elif fault == "missing_symbol":
        daily.clear()
    elif fault == "old_date":
        market["execution_date"] = "2026-01-06"
    elif fault == "old_schema":
        market["schema_version"] = "retired"
    elif fault in {"nan", "bool"}:
        price["close"] = float("nan") if fault == "nan" else True
    elif fault in {"suspended_held", "raw_suspended_held", "raw_suspension_unconfirmed"}:
        price.update({"suspended_without_bar": True, "close": 1.0, "volume": 0.0})
        if fault != "raw_suspension_unconfirmed":
            market["suspended_symbols"] = ["000001.SZ"]
    elif fault == "suspended_unheld":
        daily["000002.SZ"] = {**price, "symbol": "000002.SZ", "suspended_without_bar": True, "close": 1.0}
        market["suspended_symbols"] = ["000002.SZ"]
    if fault != "missing_symbol":
        daily["000001.SZ"] = price
    market["daily_by_symbol"] = daily
    if "2026-01-07" in frozen:
        frozen["2026-01-07"] = market
    orders = [{"symbol": "000001.SZ", "side": "buy", "quantity": 100.0, "price": 10.0,
        "seat_id": "stable", "owner_trader": "stable"}]
    metadata = {"2026-01-06": {"plan_day": "2026-01-05", "orders": orders},
        "2026-01-07": {"plan_day": "" if fault == "missing_plan_day" else "2026-01-06", "orders": []}}
    if fault.startswith("raw_"):
        metadata["2026-01-07"]["orders"] = [{**orders[0], "side": "sell"}]
    before = copy.deepcopy(frozen)

    def score() -> dict[str, object]:
        return svc._build_official_order_based_paper_replay(
            execution_meta_by_date=metadata, days=["2026-01-06", "2026-01-07"], initial_capital=200000.0,
            commission=0.00012, slippage=0.0002, evaluation_seat_id=seat,
            required_preroll_plan_day="2026-01-05", frozen_execution_market_snapshots=frozen,
            allow_frozen_suspension_valuation=fault.startswith("raw_"),
        )

    if fault not in {"none", "suspended_unheld", "raw_suspended_held"}:
        reason = "suspension_unconfirmed" if fault == "raw_suspension_unconfirmed" else None
        with pytest.raises(ValueError, match=reason):
            score()
        assert frozen == before
        return
    replay = score()
    assert replay == score()
    assert frozen == before
    assert replay["status"] == "ok"
    trade = _require_json_rows(replay["trade_history"])[0]
    assert trade["executed_price"] == pytest.approx(10.002)
    portfolio = _require_json_rows(replay["portfolio_history"])
    seed = 50000.0 if seat else 200000.0
    assert portfolio[0]["portfolio_value"] == pytest.approx(seed + 19.68)
    assert portfolio[1]["portfolio_value"] == pytest.approx(seed + (19.68 if fault == "raw_suspended_held" else 39.68))
    if fault == "raw_suspended_held":
        assert len(_require_json_rows(replay["trade_history"])) == 1
        assert len(_require_json_rows(replay["blocked_orders"])) == 1
    assert portfolio[1]["positions"] == {"000001.SZ": 100.0}
    if seat or fault not in {"none", "raw_suspended_held"}:
        return
    # Exercise the public report wrapper, real scorer, metric consumer and saved trajectory.
    from share.contracts.evaluation_contracts import EvaluationResult
    from share.contracts.unified_evaluator_schema import PerformanceMetrics

    def cash_baseline_only(*_args: object, config: Any, strategy_instance: Any, **_kwargs: object) -> EvaluationResult:
        assert strategy_instance.name == "CashBaseline"
        return EvaluationResult(evaluator_type=config.evaluator_type, evaluation_mode=config.evaluation_mode,
            success=True, performance_metrics=PerformanceMetrics(total_return=0.0),
            portfolio_history=[{"portfolio_value": 200000.0}, {"portfolio_value": 200000.0}],
            metadata={"engine_facts": {"daily_returns": [0.0, 0.0], "order_history": []}})

    monkeypatch.setattr(svc, "get_calendar_service", lambda: (_ for _ in ()).throw(RuntimeError("isolated calendar")))
    monkeypatch.setattr(svc, "_filter_universe_for_calendar_alignment", lambda **kwargs: (kwargs["universe"], []))
    monkeypatch.setattr(svc, "_run_backtest_via_unified", cash_baseline_only)
    plans = tmp_path / "plans"
    _write_json(plans / "research_accounting" / "account_snapshot_history" / "2026-01-05_account_snapshot.json", {
        "status": "ok", "as_of_date": "2026-01-05", "cash": 200000.0,
        "current_portfolio_value": 200000.0, "positions": {},
        "seats": {name: {"cash": 50000.0, "positions": {}}
            for name in ("stable", "trend", "opportunistic", "explorer")},
    })
    for day in ("2026-01-05", "2026-01-06", "2026-01-07"):
        _write_json(plans / day / "trading_plan_stable.json", {
            "signals": [{"symbol": "000001.SZ", "target_position": 0.02}],
            "trading_plan": {"orders": orders if day == "2026-01-05" else []},
        })
    def configured_zero_cost() -> svc.ResolvedCostModel:
        return svc.ResolvedCostModel(0.0, 0.0, "current_default", "fixture")

    monkeypatch.setattr(svc, "_get_ssot_default_cost_model", configured_zero_cost)
    unfrozen_report = svc.generate_trading_plan_offline_evaluation_report(
        plan_root=str(plans), window_end="2026-01-07", trader_types=["stable"], horizons=[2],
        index_symbol=None, write=False, evidence_mode="production_aligned_replay",
        alignment_mode="formal-current", evaluation_target_source="policy_raw_seat_local",
        frozen_execution_market_snapshots=frozen,
    )
    baseline_metrics = _require_json_path(unfrozen_report, "results", "stable__2", "candidate", "metrics")
    expected_value_gain = 20.0 if fault == "raw_suspended_held" else 40.0
    assert baseline_metrics["total_return"] == pytest.approx(expected_value_gain / 50000.0)
    report = svc.generate_trading_plan_offline_evaluation_report(
        plan_root=str(plans), window_end="2026-01-07", trader_types=["stable"], horizons=[2],
        index_symbol=None, write=True,
        frozen_execution_cost_model=svc.ResolvedCostModel(0.00012, 0.0002, "frozen_fixture", "frozen_replay_request"),
        evidence_mode="production_aligned_replay", alignment_mode="formal-current",
        evaluation_target_source="policy_raw_seat_local", frozen_execution_market_snapshots=frozen,
        trajectory_output_dir=str(tmp_path / "trajectory"),
    )
    candidate = _require_json_path(report, "results", "stable__2", "candidate")
    assert _require_json_dict(candidate["metrics"])["total_return"] == pytest.approx((expected_value_gain - 0.32) / 50000.0)
    artifact = _require_json_dict(candidate["trajectory_artifact"])
    trajectory = json.loads(Path(str(artifact["path"])).read_text(encoding="utf-8"))
    assert trajectory["portfolio_history"][-1]["portfolio_value"] == pytest.approx(50000.0 + expected_value_gain - 0.32)
    assert trajectory["trade_history"][0]["executed_price"] == pytest.approx(10.002)
    assert trajectory["trade_history"][0]["fees"] == pytest.approx(0.12)
    assert _require_json_dict(report["config"])["cost_model_id"] == "frozen_fixture"
    rejected = svc.generate_trading_plan_offline_evaluation_report(
        plan_root=str(plans), window_end="2026-01-07", trader_types=["stable"], horizons=[2],
        commission=0.00012, slippage=0.0002, index_symbol=None, write=True,
        evidence_mode="production_aligned_replay", alignment_mode="formal-current",
        evaluation_target_source="policy_raw_seat_local", frozen_execution_market_snapshots={},
        trajectory_output_dir=str(tmp_path / "failed_trajectory"),
    )
    failed_candidate = _require_json_path(rejected, "results", "stable__2", "candidate")
    assert _require_json_dict(failed_candidate["metrics"])["success"] is False
    assert "trajectory_artifact" not in failed_candidate
    assert not (tmp_path / "failed_trajectory" / "stable__2__candidate.json").exists()


@pytest.mark.parametrize("seat", ["stable", "trend", ""])
@pytest.mark.parametrize("other_suspended", [False, True])
def test_frozen_no_order_valuation_respects_shared_symbol_seat_ownership(
    seat: str, other_suspended: bool, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import trading_plan_offline_evaluation_service as svc
    from zservices.trading.named_seat_order_execution import NAMED_SEAT_EXECUTION_MARKET_SNAPSHOT_SCHEMA_VERSION

    positions = {"000001.SZ": {"shares": 300.0, "seat_holdings": [
        {"seat_id": "stable", "shares_total": 100.0}, {"seat_id": "trend", "shares_total": 200.0}]},
        "000002.SZ": {"shares": 50.0, "seat_holdings": [{"seat_id": "trend", "shares_total": 50.0}]}}
    seed = {"status": "ok", "as_of_date": "2026-01-05", "positions": positions,
        "cash": 196500.0, "current_portfolio_value": 200000.0, "seats": {
        "stable": {"cash": 49000.0, "positions": {"000001.SZ": {"shares_total": 100.0, "market_value": 1000.0}}},
        "trend": {"cash": 47500.0, "positions": {"000001.SZ": {"shares_total": 200.0, "market_value": 2000.0}, "000002.SZ": {"shares_total": 50.0, "market_value": 500.0}}},
        "opportunistic": {"cash": 50000.0, "positions": {}}, "explorer": {"cash": 50000.0, "positions": {}}}}
    daily = {symbol: {"symbol": symbol, "open": 10.0, "high": 10.5, "low": 9.5, "close": 10.2,
        "volume": 100000.0, "previous_close": 10.0, "suspended_without_bar": False} for symbol in positions}
    if other_suspended:
        daily["000002.SZ"].update({"close": 1.0, "suspended_without_bar": True})
    market = {"schema_version": NAMED_SEAT_EXECUTION_MARKET_SNAPSHOT_SCHEMA_VERSION, "plan_date": "2026-01-05",
        "execution_date": "2026-01-06", "daily_by_symbol": daily, "limits": {},
        "suspended_symbols": ["000002.SZ"] if other_suspended else [],
        "calendar": {"trading_days": ["2026-01-05", "2026-01-06"]}}
    monkeypatch.setattr(svc, "_load_close_price_map_for_symbol", lambda **_kwargs: pytest.fail("no live valuation"))
    kwargs = {"execution_meta_by_date": {"2026-01-06": {"plan_day": "2026-01-05", "orders": []}},
        "days": ["2026-01-06"], "initial_capital": 200000.0, "commission": 0.00012, "slippage": 0.0002,
        "evaluation_seat_id": seat, "initial_account_snapshot": seed, "frozen_execution_market_snapshots": {"2026-01-06": market}}
    if other_suspended and seat != "stable":
        with pytest.raises(ValueError, match="frozen_valuation_price_unavailable:000002.SZ"):
            svc._build_official_order_based_paper_replay(**kwargs)
    else:
        replay = svc._build_official_order_based_paper_replay(**kwargs)
        expected_value = {"stable": 50020.0, "trend": 50050.0, "": 200070.0}[seat]
        assert _require_json_rows(replay["portfolio_history"])[0]["portfolio_value"] == pytest.approx(expected_value)
        if not seat:
            monkeypatch.setattr(svc, "_load_close_price_map_for_symbol", lambda **_kwargs: {"2026-01-06": 10.2})
            original = svc._build_official_order_based_paper_replay(**{**kwargs, "frozen_execution_market_snapshots": None})
            assert original["portfolio_history"] == replay["portfolio_history"]


@pytest.mark.parametrize("fault", ["none", "cash_only", "missing_cash", "missing_equity", "missing_seat",
    "extra_seat", "missing_seat_cash", "cash_mismatch", "equity_mismatch", "nan", "inf", "bool",
    "negative", "missing_market_value", "invalid_market_value", "not_ready", "missing_positions",
    "empty_positions", "holding_quantity_mismatch", "aggregate_quantity_mismatch", "extra_position",
    "empty_snapshot", "old_date", "missing_date", "unknown_owner", "zero_quantity", "missing_seat_positions"])
def test_team_snapshot_seed_conserves_cash_and_equity_and_reaches_report(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, fault: str,
) -> None:
    import copy

    from zservices.trading import trading_plan_offline_evaluation_service as svc

    position = {"shares": 100.0, "market_value": 1000.0, "sellable_shares": 100.0,
        "seat_holdings": [{"seat_id": "stable", "owner_trader": "stable", "shares_total": 100.0,
            "sellable_shares": 100.0, "avg_cost": 10.0,
            "purchase_lots": [{"quantity": 100.0, "cost_price": 10.0, "buy_date": "2026-01-02"}]}]}
    seats = {seat: {"cash": 40000.0, "positions": {}} for seat in ("stable", "trend", "opportunistic", "explorer")}
    seats["stable"] = {"cash": 39000.0, "positions": {"000001.SZ": position}}
    seed: dict[str, Any] = {"schema_version": 2, "status": "ok", "as_of_date": "2026-01-05",
        "cash": 159000.0, "current_portfolio_value": 160000.0,
        "seats": seats, "positions": {"000001.SZ": position}}
    if fault == "cash_only":
        seed["positions"] = {}
        seats["stable"] = {"cash": 40000.0, "positions": {}}
        seed["cash"] = 160000.0
    elif fault == "missing_cash":
        seed.pop("cash")
    elif fault == "missing_equity":
        seed.pop("current_portfolio_value")
    elif fault == "missing_seat":
        seats.pop("trend")
    elif fault == "extra_seat":
        seats["legacy_unassigned"] = {"cash": 0.0, "positions": {}}
    elif fault == "missing_seat_cash":
        seats["trend"].pop("cash")
    elif fault == "cash_mismatch":
        seed["cash"] = 160000.0
    elif fault == "equity_mismatch":
        seed["current_portfolio_value"] = 200000.0
    elif fault in {"nan", "inf", "bool", "negative"}:
        seats["trend"]["cash"] = {"nan": float("nan"), "inf": float("inf"), "bool": True, "negative": -1.0}[fault]
    elif fault == "missing_market_value":
        position.pop("market_value")
    elif fault == "invalid_market_value":
        position["market_value"] = float("nan")
    elif fault == "not_ready":
        seed["status"] = "unavailable"
    elif fault == "missing_positions":
        seed.pop("positions")
    elif fault == "empty_positions":
        seed["positions"] = {}
    elif fault == "holding_quantity_mismatch":
        seed["positions"] = {"000001.SZ": {**position, "shares": 200.0,
            "seat_holdings": [{"seat_id": "stable", "shares_total": 200.0}]}}
    elif fault == "aggregate_quantity_mismatch":
        seed["positions"] = {"000001.SZ": {**position, "shares": 200.0}}
    elif fault == "extra_position":
        seed["positions"] = {**seed["positions"], "000002.SZ": position}
    elif fault == "empty_snapshot":
        seed = {}
    elif fault == "old_date":
        seed["as_of_date"] = "2026-01-02"
    elif fault == "missing_date":
        seed.pop("as_of_date")
    elif fault == "unknown_owner":
        seed["positions"] = {"000001.SZ": {**position,
            "seat_holdings": [{"seat_id": "legacy_unassigned", "shares_total": 100.0}]}}
    elif fault == "zero_quantity":
        position["shares"] = 0.0
    elif fault == "missing_seat_positions":
        seats["trend"].pop("positions")
    before = copy.deepcopy(seed)
    monkeypatch.setattr(svc, "_load_close_price_map_for_symbol", lambda **_kwargs: {"2026-01-06": 10.2, "2026-01-07": 10.4})
    kwargs = {"execution_meta_by_date": {"2026-01-06": {"plan_day": "2026-01-05", "orders": []},
        "2026-01-07": {"plan_day": "2026-01-06", "orders": []}}, "days": ["2026-01-06", "2026-01-07"],
        "initial_capital": 200000.0, "commission": 0.00012, "slippage": 0.0002,
        "initial_account_snapshot": seed, "required_preroll_plan_day": "2026-01-05"}
    if fault not in {"none", "cash_only"}:
        with pytest.raises(ValueError, match="official_order_replay_initial_snapshot"):
            svc._build_official_order_based_paper_replay(**kwargs)
        return
    replay = svc._build_official_order_based_paper_replay(**kwargs)
    assert replay == svc._build_official_order_based_paper_replay(**kwargs)
    assert seed == before
    assert replay["evaluation_initial_capital"] == 160000.0
    holdings = fault != "cash_only"
    portfolio = _require_json_rows(replay["portfolio_history"])
    assert portfolio[0]["cash"] == pytest.approx(159000.0 if holdings else 160000.0)
    assert portfolio[-1]["portfolio_value"] == pytest.approx(160040.0 if holdings else 160000.0)
    if not holdings:
        return

    # Reuse the actual report reader, order scorer, metric consumer and JSON trajectory.
    from share.contracts.evaluation_contracts import EvaluationResult
    from share.contracts.unified_evaluator_schema import PerformanceMetrics

    def cash_only_baseline(*_args: object, config: Any, strategy_instance: Any, **_kwargs: object) -> EvaluationResult:
        assert strategy_instance.name == "CashBaseline"
        return EvaluationResult(evaluator_type=config.evaluator_type, evaluation_mode=config.evaluation_mode,
            success=True, performance_metrics=PerformanceMetrics(total_return=0.0),
            portfolio_history=[{"portfolio_value": 200000.0}, {"portfolio_value": 200000.0}],
            metadata={"engine_facts": {"daily_returns": [0.0, 0.0], "order_history": []}})

    monkeypatch.setattr(svc, "get_calendar_service", lambda: (_ for _ in ()).throw(RuntimeError("isolated calendar")))
    monkeypatch.setattr(svc, "_filter_universe_for_calendar_alignment", lambda **kwargs: (kwargs["universe"], []))
    monkeypatch.setattr(svc, "_run_backtest_via_unified", cash_only_baseline)
    plans = tmp_path / "plans"
    snapshot_path = plans / "research_accounting" / "account_snapshot_history" / "2026-01-05_account_snapshot.json"
    _write_json(snapshot_path, seed)
    for day in ("2026-01-05", "2026-01-06", "2026-01-07"):
        _write_json(plans / day / "trading_plan_default.json", {
            "signals": [{"symbol": "000001.SZ", "target_position": 0.02}], "trading_plan": {"orders": []},
        })
    report_args = {"plan_root": str(plans), "window_end": "2026-01-07", "trader_types": ["default"],
        "horizons": [2], "initial_capital": 200000.0, "index_symbol": None, "write": True,
        "evidence_mode": "production_aligned_replay", "alignment_mode": "formal-current",
        "evaluation_target_source": "formal_current", "trajectory_output_dir": str(tmp_path / "trajectory")}
    report = svc.generate_trading_plan_offline_evaluation_report(**report_args)
    candidate = _require_json_path(report, "results", "default__2", "candidate")
    assert candidate["evaluation_initial_capital"] == 160000.0
    assert _require_json_dict(candidate["metrics"])["total_return"] == pytest.approx(40.0 / 160000.0)
    artifact = _require_json_dict(candidate["trajectory_artifact"])
    trajectory = json.loads(Path(str(artifact["path"])).read_text(encoding="utf-8"))
    assert trajectory["initial_capital"] == 160000.0
    assert trajectory["portfolio_history"][-1]["portfolio_value"] == pytest.approx(160040.0)
    seed["cash"] = 200000.0
    _write_json(snapshot_path, seed)
    failed_report = svc.generate_trading_plan_offline_evaluation_report(
        **{**report_args, "trajectory_output_dir": str(tmp_path / "failed_trajectory")})
    failed_candidate = _require_json_path(failed_report, "results", "default__2", "candidate")
    assert _require_json_dict(failed_candidate["metrics"])["success"] is False
    assert "trajectory_artifact" not in failed_candidate


@pytest.mark.parametrize("fault", ["none", "missing", "bad_json", "empty", "old_date", "no_root", "frozen_no_root"])
def test_report_requires_existing_research_account_seed_and_recovers_after_failure(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, fault: str,
) -> None:
    from share.contracts.evaluation_contracts import EvaluationResult
    from share.contracts.unified_evaluator_schema import PerformanceMetrics
    from zservices.trading import trading_plan_offline_evaluation_service as svc
    from zservices.trading.named_seat_order_execution import NAMED_SEAT_EXECUTION_MARKET_SNAPSHOT_SCHEMA_VERSION

    def cash_baseline_only(*_args: object, config: Any, strategy_instance: Any, **_kwargs: object) -> EvaluationResult:
        assert strategy_instance.name == "CashBaseline"
        return EvaluationResult(evaluator_type=config.evaluator_type, evaluation_mode=config.evaluation_mode,
            success=True, performance_metrics=PerformanceMetrics(total_return=0.0),
            portfolio_history=[{"portfolio_value": 200000.0}, {"portfolio_value": 200000.0}],
            metadata={"engine_facts": {"daily_returns": [0.0, 0.0], "order_history": []}})

    monkeypatch.setattr(svc, "get_calendar_service", lambda: (_ for _ in ()).throw(RuntimeError("isolated calendar")))
    monkeypatch.setattr(svc, "_filter_universe_for_calendar_alignment", lambda **kwargs: (kwargs["universe"], []))
    monkeypatch.setattr(svc, "_run_backtest_via_unified", cash_baseline_only)
    monkeypatch.setattr(svc, "_load_close_price_map_for_symbol", lambda **_kwargs: {"2026-01-06": 10.2, "2026-01-07": 10.4})
    plans = tmp_path / "plans"
    for day in ("2026-01-05", "2026-01-06", "2026-01-07"):
        _write_json(plans / day / "trading_plan_default.json", {
            "signals": [{"symbol": "000001.SZ", "target_position": 0.02}], "trading_plan": {"orders": []},
        })
    position = {"shares": 100.0, "market_value": 1000.0,
        "seat_holdings": [{"seat_id": "stable", "shares_total": 100.0}]}
    seats: dict[str, Any] = {seat: {"cash": 40000.0, "positions": {}}
        for seat in ("stable", "trend", "opportunistic", "explorer")}
    seats["stable"] = {"cash": 39000.0, "positions": {"000001.SZ": position}}
    seed = {"status": "ok", "as_of_date": "2026-01-05", "cash": 159000.0,
        "current_portfolio_value": 160000.0, "seats": seats, "positions": {"000001.SZ": position}}
    snapshot_path = plans / "research_accounting" / "account_snapshot_history" / "2026-01-05_account_snapshot.json"
    if fault not in {"no_root", "frozen_no_root"}:
        snapshot_path.parent.mkdir(parents=True)
        if fault == "bad_json":
            snapshot_path.write_text("{broken", encoding="utf-8")
        elif fault == "empty":
            _write_json(snapshot_path, {})
        elif fault == "old_date":
            _write_json(snapshot_path, {**seed, "as_of_date": "2026-01-02"})
        elif fault != "missing":
            _write_json(snapshot_path, seed)
    frozen: dict[str, dict[str, object]] | None = None
    if fault == "frozen_no_root":
        frozen = {day: {"schema_version": NAMED_SEAT_EXECUTION_MARKET_SNAPSHOT_SCHEMA_VERSION,
            "plan_date": plan, "execution_date": day, "limits": {}, "suspended_symbols": [],
            "calendar": {"trading_days": [plan, day]}, "daily_by_symbol": {"000001.SZ": {
                "symbol": "000001.SZ", "open": 10.0, "high": 10.5, "low": 9.5,
                "close": close, "volume": 100000.0, "previous_close": 10.0,
                "suspended_without_bar": False}}}
            for plan, day, close in [("2026-01-05", "2026-01-06", 10.2), ("2026-01-06", "2026-01-07", 10.4)]}

    def report(attempt: str) -> dict[str, object]:
        return svc.generate_trading_plan_offline_evaluation_report(
            plan_root=str(plans), window_end="2026-01-07", trader_types=["default"], horizons=[2],
            initial_capital=200000.0, index_symbol=None, write=True,
            evidence_mode="production_aligned_replay", alignment_mode="formal-current",
            evaluation_target_source="policy_raw_seat_local" if frozen is not None else "formal_current",
            frozen_execution_market_snapshots=frozen, trajectory_output_dir=str(tmp_path / attempt),
        )

    if fault not in {"none", "no_root"}:
        for attempt in ("failed_first", "failed_retry"):
            failed = _require_json_path(report(attempt), "results", "default__2", "candidate")
            assert _require_json_dict(failed["metrics"])["success"] is False
            assert "trajectory_artifact" not in failed
            assert not (tmp_path / attempt / "default__2__candidate.json").exists()
        _write_json(snapshot_path, seed)
    candidate = _require_json_path(report("recovered"), "results", "default__2", "candidate")
    assert _require_json_dict(candidate["metrics"])["success"] is True
    has_holdings = fault != "no_root"
    assert candidate["initial_account_snapshot_used"] is has_holdings
    assert candidate["evaluation_initial_capital"] == (160000.0 if has_holdings else 200000.0)
    artifact = _require_json_dict(candidate["trajectory_artifact"])
    trajectory = _require_json_dict(json.loads(Path(str(artifact["path"])).read_text(encoding="utf-8")))
    assert _require_json_rows(trajectory["portfolio_history"])[-1]["portfolio_value"] == pytest.approx(
        160040.0 if has_holdings else 200000.0)


@pytest.mark.parametrize("fault", ["missing_target", "missing_positions", "empty_positions", "wrong_quantity"])
def test_single_seat_snapshot_cannot_restore_inconsistent_holdings(fault: str) -> None:
    from zservices.trading import trading_plan_offline_evaluation_service as svc

    seed = {"seats": {"stable": {"cash": 49000.0,
        "positions": {"000001.SZ": {"shares_total": 100.0, "market_value": 1000.0}}}},
        "positions": {"000001.SZ": {"shares": 100.0,
            "seat_holdings": [{"seat_id": "stable", "shares_total": 100.0}]}}}
    if fault == "missing_target":
        seed["seats"] = {"trend": {"cash": 50000.0, "positions": {}}}
    elif fault == "missing_positions":
        seed.pop("positions")
    elif fault == "empty_positions":
        seed["positions"] = {}
    else:
        seed["positions"]["000001.SZ"]["shares"] = 200.0
    with pytest.raises(ValueError, match="official_order_replay_initial_snapshot"):
        svc._build_official_order_based_paper_replay(
            execution_meta_by_date={}, days=[], initial_capital=200000.0, commission=0.00012,
            slippage=0.0002, evaluation_seat_id="stable", initial_account_snapshot=seed,
        )


@pytest.mark.parametrize(("evidence", "alignment", "target"), [
    (None, "formal-current", "policy_raw_seat_local"),
    ("production_aligned_replay", None, "policy_raw_seat_local"),
    ("production_aligned_replay", "historical-production", "policy_raw_seat_local"),
])
def test_explicit_frozen_report_rejects_modes_that_would_ignore_input(evidence, alignment, target):
    from zservices.trading import trading_plan_offline_evaluation_service as svc

    with pytest.raises(ValueError, match="frozen_execution_market_requires_policy_raw_order_replay"):
        svc.generate_trading_plan_offline_evaluation_report(
            plan_root="nonexistent_isolated_root", evidence_mode=evidence, alignment_mode=alignment,
            evaluation_target_source=target, frozen_execution_market_snapshots={}, write=False,
        )


def test_explicit_frozen_report_allows_formal_current_order_replay(monkeypatch: pytest.MonkeyPatch):
    from zservices.trading import trading_plan_offline_evaluation_service as svc

    # The formal-current lane must pass the frozen-snapshot contract guard;
    # the synthetic root then fails for the expected missing-plan reason.
    with pytest.raises(RuntimeError, match="No plan day directories found"):
        svc.generate_trading_plan_offline_evaluation_report(
            plan_root="nonexistent_isolated_root",
            evidence_mode="production_aligned_replay",
            alignment_mode="formal-current",
            evaluation_target_source="formal_current",
            frozen_execution_market_snapshots={},
            write=False,
        )


@pytest.mark.parametrize("evaluation_seat_id", ["stable", ""])
def test_official_order_replay_uses_rolling_snapshot_for_initial_holdings(
    monkeypatch: pytest.MonkeyPatch, evaluation_seat_id: str,
) -> None:
    import pandas as pd

    from zservices.trading import trading_plan_offline_evaluation_service as svc

    class _DataManager:
        def get_stock_data(self, *args: object, **kwargs: object) -> pd.DataFrame:
            return pd.DataFrame(
                {
                    "open": [11.0],
                    "high": [11.2],
                    "low": [10.8],
                    "close": [11.0],
                    "volume": [100000.0],
                    "pre_close": [10.0],
                },
                index=pd.to_datetime(["2026-01-06"]),
            )

    monkeypatch.setattr(
        "zservices.trading.named_seat_order_execution.get_local_unified_data_manager",
        lambda: _DataManager(),
    )
    monkeypatch.setattr(
        "zservices.trading.named_seat_order_execution.load_stk_limit_snapshot",
        lambda _day: {"000001.SZ": {"up_limit": 12.0, "down_limit": 8.0}},
    )
    monkeypatch.setattr(
        "zservices.trading.named_seat_order_execution.load_suspend_snapshot",
        lambda _day: set(),
    )
    monkeypatch.setattr(
        svc,
        "_load_close_price_map_for_symbol",
        lambda **_kwargs: {"2026-01-06": 11.0},
    )
    position = {
        "shares": 100.0,
        "cost_price": 10.0,
        "sellable_shares": 100.0,
        "locked_shares_today": 0.0,
        "seat_holdings": [
            {
                "owner_trader": "stable",
                "seat_id": "stable",
                "shares_total": 100.0,
                "sellable_shares": 100.0,
                "locked_shares_today": 0.0,
                "avg_cost": 10.0,
                "purchase_lots": [
                    {
                        "owner_trader": "stable",
                        "seat_id": "stable",
                        "quantity": 100.0,
                        "cost_price": 10.0,
                        "buy_date": "2026-01-04",
                    }
                ],
                "market_value": 1000.0,
            }
        ],
        "market_price": 10.0,
        "market_value": 1000.0,
    }
    initial_snapshot = {
        "status": "ok",
        "as_of_date": "2026-01-05",
        "seats": {
            "stable": {"cash": 49000.0, "positions": {"000001.SZ": position}},
        },
        "positions": {"000001.SZ": position},
    }
    if not evaluation_seat_id:
        initial_snapshot["seats"].update({seat: {"cash": 50000.0, "positions": {}}
            for seat in ("trend", "opportunistic", "explorer")})
        initial_snapshot.update({"cash": 199000.0, "current_portfolio_value": 200000.0})

    replay = svc._build_official_order_based_paper_replay(
        execution_meta_by_date={
            "2026-01-06": {
                "plan_day": "2026-01-05",
                "orders": [
                    {
                        "symbol": "000001.SZ",
                        "action": "sell",
                        "quantity": 100.0,
                        "price": 10.0,
                        "owner_trader": "stable",
                        "seat_id": "stable",
                    }
                ],
            }
        },
        days=["2026-01-06"],
        initial_capital=200000.0,
        commission=0.00012,
        slippage=0.0002,
        evaluation_seat_id=evaluation_seat_id,
        required_preroll_plan_day="2026-01-05",
        initial_account_snapshot=initial_snapshot,
    )

    assert replay["status"] == "ok"
    assert replay["blocked_order_count"] == 0
    assert len(_require_json_rows(replay["trade_history"])) == 1
    assert replay["initial_account_snapshot_used"] is True
    assert replay["initial_account_snapshot_as_of_date"] == "2026-01-05"
    seed_value = 50000.0 if evaluation_seat_id else 200000.0
    assert replay["evaluation_initial_capital"] == pytest.approx(seed_value)
    trade = _require_json_rows(replay["trade_history"])[0]
    proceeds = float(trade["executed_quantity"]) * float(trade["executed_price"]) - float(trade["fees"])
    final = _require_json_rows(replay["portfolio_history"])[0]
    assert final["cash"] == pytest.approx(seed_value - 1000.0 + proceeds)
    assert final["portfolio_value"] == final["cash"]
    assert final["positions"] == {}


def test_official_order_replay_rejects_missing_close_while_position_is_held(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import trading_plan_offline_evaluation_service as svc

    def _fake_execute_named_seat_orders_at_open(**_kwargs: object) -> dict[str, object]:
        return {
            "account_state": {
                "as_of_date": "2026-01-02",
                "seat_cash_by_id": {
                    "stable": 49000.0,
                    "trend": 50000.0,
                    "opportunistic": 50000.0,
                    "explorer": 50000.0,
                },
                "positions": {
                    "301234.SZ": {
                        "shares": 100.0,
                        "cost_price": 10.0,
                        "seat_holdings": [
                            {
                                "seat_id": "stable",
                                "owner_trader": "stable",
                                "shares_total": 100.0,
                            }
                        ],
                    }
                },
            },
            "fills": [],
            "orders": [],
        }

    monkeypatch.setattr(svc, "execute_named_seat_orders_at_open", _fake_execute_named_seat_orders_at_open)
    monkeypatch.setattr(
        svc,
        "_load_close_price_map_for_symbol",
        lambda **_kwargs: {"2026-01-02": 10.0},
    )
    monkeypatch.setattr(svc, "load_suspend_snapshot", lambda _day: set())

    with pytest.raises(
        ValueError,
        match="official_order_replay_held_close_missing:301234.SZ:2026-01-03",
    ):
        svc._build_official_order_based_paper_replay(
            execution_meta_by_date={
                "2026-01-02": {
                    "plan_day": "2026-01-01",
                    "orders": [
                        {
                            "symbol": "301234.SZ",
                            "action": "buy",
                            "quantity": 100.0,
                            "owner_trader": "stable",
                            "seat_id": "stable",
                        }
                    ],
                }
            },
            days=["2026-01-01", "2026-01-02", "2026-01-03"],
            initial_capital=200000.0,
            commission=0.00012,
            slippage=0.0002,
            evaluation_seat_id="stable",
        )


def test_official_order_replay_values_formally_suspended_held_position_at_latest_prior_close(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import trading_plan_offline_evaluation_service as svc

    def _fake_execute_named_seat_orders_at_open(**_kwargs: object) -> dict[str, object]:
        return {
            "account_state": {
                "as_of_date": "2026-01-02",
                "seat_cash_by_id": {
                    "stable": 49000.0,
                    "trend": 50000.0,
                    "opportunistic": 50000.0,
                    "explorer": 50000.0,
                },
                "positions": {
                    "301234.SZ": {
                        "shares": 100.0,
                        "cost_price": 10.0,
                        "seat_holdings": [
                            {
                                "seat_id": "stable",
                                "owner_trader": "stable",
                                "shares_total": 100.0,
                            }
                        ],
                    }
                },
            },
            "fills": [],
            "orders": [],
        }

    monkeypatch.setattr(svc, "execute_named_seat_orders_at_open", _fake_execute_named_seat_orders_at_open)
    monkeypatch.setattr(
        svc,
        "_load_close_price_map_for_symbol",
        lambda **_kwargs: {"2026-01-02": 10.0, "2026-01-05": 12.0},
    )
    monkeypatch.setattr(
        svc,
        "load_suspend_snapshot",
        lambda day: {"301234.SZ"}
        if day in {"20260103", "20260104", "20260105"}
        else set(),
    )

    replay = svc._build_official_order_based_paper_replay(
        execution_meta_by_date={
            "2026-01-02": {
                "plan_day": "2026-01-01",
                "orders": [
                    {
                        "symbol": "301234.SZ",
                        "action": "buy",
                        "quantity": 100.0,
                        "owner_trader": "stable",
                        "seat_id": "stable",
                    }
                ],
            }
        },
        days=["2026-01-01", "2026-01-02", "2026-01-03", "2026-01-04", "2026-01-05"],
        initial_capital=200000.0,
        commission=0.00012,
        slippage=0.0002,
        evaluation_seat_id="stable",
    )

    history = _require_json_rows(replay["portfolio_history"])
    assert replay["status"] == "ok"
    assert [float(row["portfolio_value"]) for row in history] == pytest.approx(
        [50000.0, 50000.0, 50000.0, 50000.0, 50200.0]
    )


def test_official_order_replay_rejects_suspended_missing_close_without_prior_valid_close(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import trading_plan_offline_evaluation_service as svc

    def _fake_execute_named_seat_orders_at_open(**_kwargs: object) -> dict[str, object]:
        return {
            "account_state": {
                "seat_cash_by_id": {
                    "stable": 49000.0,
                    "trend": 50000.0,
                    "opportunistic": 50000.0,
                    "explorer": 50000.0,
                },
                "positions": {
                    "301234.SZ": {
                        "shares": 100.0,
                        "seat_holdings": [
                            {
                                "seat_id": "stable",
                                "owner_trader": "stable",
                                "shares_total": 100.0,
                            }
                        ],
                    }
                },
            },
            "fills": [],
            "orders": [],
        }

    monkeypatch.setattr(svc, "execute_named_seat_orders_at_open", _fake_execute_named_seat_orders_at_open)
    monkeypatch.setattr(
        svc,
        "_load_close_price_map_for_symbol",
        lambda **_kwargs: {"2026-01-04": 12.0},
    )
    monkeypatch.setattr(svc, "load_suspend_snapshot", lambda day: {"301234.SZ"})

    with pytest.raises(
        ValueError,
        match="official_order_replay_held_close_missing:301234.SZ:2026-01-03",
    ):
        svc._build_official_order_based_paper_replay(
            execution_meta_by_date={
                "2026-01-03": {
                    "plan_day": "2026-01-02",
                    "orders": [
                        {
                            "symbol": "301234.SZ",
                            "action": "buy",
                            "quantity": 100.0,
                            "owner_trader": "stable",
                            "seat_id": "stable",
                        }
                    ],
                }
            },
            days=["2026-01-03", "2026-01-04"],
            initial_capital=200000.0,
            commission=0.00012,
            slippage=0.0002,
            evaluation_seat_id="stable",
        )


def test_named_seat_execution_records_suspended_missing_bar_as_rejected_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import pandas as pd

    from zservices.trading.named_seat_order_execution import execute_named_seat_orders_at_open

    class _DataManager:
        def get_stock_data(self, *args: object, **kwargs: object) -> pd.DataFrame:
            return pd.DataFrame(
                {
                    "open": [30.0],
                    "high": [31.0],
                    "low": [29.0],
                    "close": [30.0],
                    "volume": [100000.0],
                    "pre_close": [29.0],
                },
                index=pd.to_datetime(["2026-01-05"]),
            )

    monkeypatch.setattr(
        "zservices.trading.named_seat_order_execution.get_local_unified_data_manager",
        lambda: _DataManager(),
    )
    monkeypatch.setattr(
        "zservices.trading.named_seat_order_execution.load_stk_limit_snapshot",
        lambda _day: {"603580.SH": {"up_limit": 33.0, "down_limit": 27.0}},
    )
    monkeypatch.setattr(
        "zservices.trading.named_seat_order_execution.load_suspend_snapshot",
        lambda _day: {"603580.SH"},
    )

    result = execute_named_seat_orders_at_open(
        prior_snapshot={
            "as_of_date": "2026-01-05",
            "seat_cash_by_id": {"opportunistic": 50000.0},
            "positions": {},
        },
        orders=[
            {
                "symbol": "603580.SH",
                "action": "buy",
                "quantity": 100.0,
                "price": 30.0,
                "owner_trader": "opportunistic",
                "seat_id": "opportunistic",
            }
        ],
        plan_date="2026-01-05",
        execution_date="2026-01-06",
        commission=0.00012,
        slippage=0.0002,
    )

    orders = _require_json_rows(result["orders"])
    assert result["fills"] == []
    assert len(orders) == 1
    assert orders[0]["status"] == "REJECTED"
    assert orders[0]["tags"]["rejection_reason"] == "Stock is suspended"
    assert result["account_state"]["seat_cash_by_id"]["opportunistic"] == pytest.approx(50000.0)


def test_governed_plan_path_for_default_reads_governed_final(tmp_path: Path) -> None:
    from zservices.trading import trading_plan_offline_evaluation_service as svc

    plan_root = tmp_path / "plans"
    day_dir = plan_root / "2026-01-02"
    day_dir.mkdir(parents=True, exist_ok=True)
    _write_json(day_dir / "trading_plan_governed_final.json", {"kind": "governed_final"})

    resolved = svc._governed_plan_path_for(
        plan_root=plan_root,
        as_of=datetime.fromisoformat("2026-01-02T00:00:00").date(),
        trader_type="default",
    )

    assert resolved.name == "trading_plan_governed_final.json"


def test_replay_signals_with_trading_policy_strategy_skips_policy_when_day_has_no_raw_signals(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import trading_policy_service as policy_mod
    from zservices.trading.trading_plan_offline_evaluation_service import ReplaySignalsWithTradingPolicyStrategy

    def _unexpected_apply_trading_policy(**kwargs):  # noqa: ANN001
        raise AssertionError("TradingPolicy must not run when replay day has no raw signals")

    monkeypatch.setattr(policy_mod, "apply_trading_policy", _unexpected_apply_trading_policy)

    strategy = ReplaySignalsWithTradingPolicyStrategy(
        signals_by_date={"2026-01-02": []},
        market_env_by_date={},
        policy_cfg_override={},
        name="TradingPolicyReplayNoSignals",
        max_position_size=0.3,
        target_gross_exposure=1.0,
    )

    out = strategy.generate_signals(
        datetime.fromisoformat("2026-01-02T00:00:00"),
        market_snapshot={},
        market_data=None,
        portfolio_snapshot={"cash": 100000.0, "total_value": 100000.0, "positions": {}},
    )

    assert out == []


def test_trading_plan_offline_eval_report_smoke(monkeypatch, tmp_path: Path) -> None:
    from zservices.trading import trading_plan_offline_evaluation_service as svc
    from zservices.trading.offline_eval_history_source_policy import stamp_offline_eval_artifact_identity

    # Make the calendar fail to force directory-day fallback.
    monkeypatch.setattr(svc, "get_calendar_service", lambda: (_ for _ in ()).throw(RuntimeError("no cal")))

    def _fake_run_backtest_via_unified(*_a, config, strategy_instance, **_kw):  # noqa: ANN001
        from share.contracts.evaluation_contracts import EvaluationResult
        from share.contracts.unified_evaluator_schema import PerformanceMetrics

        name = getattr(strategy_instance, "name", "")
        if name == "CashBaseline":
            values = [100_000.0, 100_000.0]
        elif name == "EqualWeightBaseline":
            values = [100_000.0, 110_000.0]
        elif name == "TradingPlanSignalsGoverned":
            values = [100_000.0, 115_000.0]
        else:
            values = [100_000.0, 120_000.0]

        total_return = (values[-1] / values[0]) - 1.0 if values and values[0] > 0 else 0.0
        return EvaluationResult(
            evaluator_type=config.evaluator_type,
            evaluation_mode=config.evaluation_mode,
            symbol=str(config.symbol or ""),
            start_date=str(config.start_date or ""),
            end_date=str(config.end_date or ""),
            success=True,
            performance_metrics=PerformanceMetrics(total_return=float(total_return)),
            portfolio_history=[{"portfolio_value": float(v)} for v in values],
            trade_history=[],
            metadata={"engine_facts": {"daily_returns": [float(total_return)], "order_history": []}},
        )

    monkeypatch.setattr(svc, "_run_backtest_via_unified", _fake_run_backtest_via_unified)

    plan_root = tmp_path / "plans"
    _write_json(
        plan_root / "2026-01-02" / "trading_plan_stable.json",
        {"signals": [{"symbol": "000001.SZ", "target_position": 0.5}]},
    )
    _write_json(
        plan_root / "2026-01-02" / "trading_plan_governed_stable.json",
        {"signals": [{"symbol": "000001.SZ", "target_position": 0.4}]},
    )
    # Create a later day directory without trader plan file (missing day is tolerated and recorded),
    # but with a default plan carrying cost_model metadata (SSOT) to verify cost model reuse.
    _write_json(
        plan_root / "2026-01-03" / "trading_plan_default.json",
        {"plan_metadata": {"cost_model": {"commission": 0.001, "slippage": 0.002}}},
    )
    monkeypatch.chdir(tmp_path)
    index_path = tmp_path / "trad_data/unified/raw/index/daily/000300.SH_daily.csv"
    index_path.parent.mkdir(parents=True)
    index_path.write_text(
        "date,open,high,low,close,volume\n2026-01-02,100,100,100,100,1000\n2026-01-03,99,99,99,99,1000\n",
        encoding="utf-8",
    )

    report = svc.generate_trading_plan_offline_evaluation_report(
        plan_root=str(plan_root),
        trader_types=["stable"],
        horizons=[2],
        equal_weight=svc.EqualWeightConfig(enabled=True),
        write=False,
    )

    assert report["window_end"] == "2026-01-03"
    config = _require_json_dict(report["config"])
    execution_snapshot = _require_json_dict(config["execution_snapshot"])
    assert config["commission"] == pytest.approx(0.001)
    assert config["slippage"] == pytest.approx(0.002)
    assert config["cost_model_id"] == "unavailable"
    assert config["cost_model_source"] == "plan_metadata.cost_model_without_id"
    assert execution_snapshot["engine"] == "real_daily_backtest"
    assert _require_json_path(execution_snapshot, "venue", "config", "fee", "params")["fee_rate"] == pytest.approx(
        0.001
    )
    key = "stable__2"
    results = _require_json_dict(report["results"])
    assert key in results
    row = _require_json_dict(results[key])
    assert row["missing_days"] == ["2026-01-03"]

    cand = _require_json_path(row, "candidate", "metrics")
    assert cand["success"] is True
    assert cand["total_return"] == pytest.approx(0.2)
    diag = _require_json_path(row, "candidate", "execution_diagnostics")
    assert diag["facts_only"] is True
    assert diag["trade_count"] == 0
    assert _require_json_dict(diag["signals_last_day"])["nonzero_count"] == 0

    gov = _require_json_path(row, "candidate_governed", "metrics")
    assert gov["success"] is True
    assert gov["total_return"] == pytest.approx(0.15)

    eq = _require_json_path(row, "baselines", "equal_weight", "metrics")
    assert eq["success"] is True
    assert eq["total_return"] == pytest.approx(0.1)

    stamped = stamp_offline_eval_artifact_identity(
        report,
        evaluation_target_source="policy_raw_seat_local",
        runtime_channel="research_short_window",
        alignment_mode="formal-current",
    )
    index_metrics = _require_json_path(stamped, "results", key, "baselines", "index", "metrics")
    assert index_metrics["success"] is True
    assert index_metrics["total_return"] == pytest.approx(-0.01)
    assert index_metrics["max_drawdown"] == pytest.approx(-0.01)
    assert index_metrics["volatility"] is None
    assert index_metrics["sharpe_ratio"] is None


def test_trading_plan_offline_eval_writes_candidate_trajectory_only_when_report_writes(
    monkeypatch, tmp_path: Path
) -> None:
    from share.contracts.evaluation_contracts import EvaluationResult
    from share.contracts.unified_evaluator_schema import PerformanceMetrics
    from zservices.trading import trading_plan_offline_evaluation_service as svc

    monkeypatch.setattr(svc, "get_calendar_service", lambda: (_ for _ in ()).throw(RuntimeError("no cal")))
    def _fake_run_backtest_via_unified(*_a, config, **_kw):  # noqa: ANN001
        return EvaluationResult(
            evaluator_type=config.evaluator_type,
            evaluation_mode=config.evaluation_mode,
            symbol=str(config.symbol or ""),
            start_date=str(config.start_date or ""),
            end_date=str(config.end_date or ""),
            success=True,
            performance_metrics=PerformanceMetrics(total_return=0.03),
            portfolio_history=[
                {"date": "2026-01-02", "portfolio_value": 100_000.0},
                {"date": "2026-01-03", "portfolio_value": 103_000.0},
            ],
            trade_history=[{"date": "2026-01-02", "symbol": "000001.SZ", "quantity": 100.0}],
            metadata={
                "engine_facts": {
                    "daily_returns": [0.0, 0.03],
                    "order_history": [{"date": "2026-01-02", "symbol": "000001.SZ"}],
                }
            },
        )

    monkeypatch.setattr(svc, "_run_backtest_via_unified", _fake_run_backtest_via_unified)
    plan_root = tmp_path / "plans"
    for day in ["2026-01-02", "2026-01-03"]:
        _write_json(
            plan_root / day / "trading_plan_stable.json",
            {"signals": [{"symbol": "000001.SZ", "target_position": 0.5}]},
        )

    trajectory_dir = tmp_path / "formal_reference_eval" / "trajectories" / "challenger"
    report = svc.generate_trading_plan_offline_evaluation_report(
        plan_root=str(plan_root),
        trader_types=["stable"],
        horizons=[2],
        index_symbol=None,
        write=True,
        write_last=False,
        write_history=False,
        cleanup_history=False,
        trajectory_output_dir=str(trajectory_dir),
    )

    artifact = _require_json_path(report["results"], "stable__2", "candidate", "trajectory_artifact")
    assert artifact["status"] == "written"
    trajectory_path = Path(str(artifact["path"]))
    assert trajectory_path == trajectory_dir / "stable__2__candidate.json"
    payload = json.loads(trajectory_path.read_text(encoding="utf-8"))
    assert payload["trader_type"] == "stable"
    assert payload["horizon"] == 2
    assert payload["lane"] == "candidate"
    assert len(payload["portfolio_history"]) == 2
    assert len(payload["trade_history"]) == 1
    assert len(payload["order_history"]) == 1


@pytest.mark.parametrize(
    ("evaluation_target_source", "expected_replay_mode"),
    [
        ("formal_current", "formal_current_order_based_v1"),
        ("policy_raw_seat_local", "policy_raw_order_based_v1"),
        ("policy_raw_seat_local_after_budget", "policy_raw_order_based_v1"),
    ],
)
def test_production_aligned_candidate_replays_orders_with_target_specific_semantics(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    evaluation_target_source: str,
    expected_replay_mode: str,
) -> None:
    from share.contracts.evaluation_contracts import EvaluationResult
    from share.contracts.unified_evaluator_schema import PerformanceMetrics
    from zservices.trading import trading_plan_offline_evaluation_service as svc

    monkeypatch.setattr(svc, "get_calendar_service", lambda: (_ for _ in ()).throw(RuntimeError("no cal")))
    monkeypatch.setattr(svc, "_filter_universe_for_calendar_alignment", lambda **kwargs: (kwargs["universe"], []))
    captured: dict[str, object] = {}
    evaluator_capitals: dict[str, float] = {}
    evaluator_start_dates: dict[str, str] = {}
    evaluator_signals: dict[str, dict[str, list[dict[str, object]]]] = {}

    def _fake_order_replay(**kwargs: object) -> dict[str, object]:
        captured.update(kwargs)
        return {
            "status": "ok",
            "portfolio_history": [
                {"date": "2026-01-02", "portfolio_value": 55_000.0, "cash": 55_000.0, "positions": {}},
                {"date": "2026-01-03", "portfolio_value": 55_000.0, "cash": 55_000.0, "positions": {}},
            ],
            "trade_history": [],
            "order_history": [],
            "daily_returns": [0.1, 0.0],
            "blocked_order_count": 0,
            "blocked_orders": [],
            "capital_scope": "named_seat",
            "buy_quantity_contract_version": svc.BUY_QUANTITY_CONTRACT_VERSION,
            "evaluation_seat_id": "stable",
            "evaluation_initial_capital": 50000.0,
        }

    def _fake_run_backtest_via_unified(*_a: object, config: Any, strategy_instance: Any, **_kw: object) -> EvaluationResult:
        strategy_name = str(getattr(strategy_instance, "name", ""))
        evaluator_capitals[strategy_name] = float(config.initial_capital)
        evaluator_start_dates[strategy_name] = str(config.start_date)
        evaluator_signals[strategy_name] = dict(getattr(strategy_instance, "_signals_by_date", {}))
        assert getattr(strategy_instance, "name", "") != "TradingPlanSignals"
        return EvaluationResult(
            evaluator_type=config.evaluator_type,
            evaluation_mode=config.evaluation_mode,
            symbol=str(config.symbol or ""),
            start_date=str(config.start_date or ""),
            end_date=str(config.end_date or ""),
            success=True,
            performance_metrics=PerformanceMetrics(total_return=0.0),
            portfolio_history=[{"portfolio_value": 200_000.0}, {"portfolio_value": 200_000.0}],
            trade_history=[],
            metadata={"engine_facts": {"daily_returns": [0.0], "order_history": []}},
        )

    monkeypatch.setattr(svc, "_build_official_order_based_paper_replay", _fake_order_replay)
    monkeypatch.setattr(svc, "_run_backtest_via_unified", _fake_run_backtest_via_unified)
    plan_root = tmp_path / "production_aligned_generated_plans"
    for day in ["2026-01-01", "2026-01-02", "2026-01-03"]:
        signals = [{"symbol": "000001.SZ", "target_position": 1.0}]
        if day != "2026-01-01":
            signals.append({"symbol": "000002.SZ", "target_position": 0.5})
        _write_json(
            plan_root / day / "trading_plan_stable.json",
            {
                "signals": signals,
                "trading_plan": {"orders": []},
            },
        )

    trajectory_dir = tmp_path / "formal_reference_eval" / "trajectories" / "challenger"
    report = svc.generate_trading_plan_offline_evaluation_report(
        plan_root=str(plan_root),
        trader_types=["stable"],
        horizons=[2],
        equal_weight=svc.EqualWeightConfig(
            enabled=True,
            target_gross_exposure=0.9,
            max_position_size=0.1,
        ),
        index_symbol=None,
        write=True,
        write_last=False,
        write_history=False,
        cleanup_history=False,
        evidence_mode="production_aligned_replay",
        alignment_mode="formal-current",
        evaluation_target_source=evaluation_target_source,
        trajectory_output_dir=str(trajectory_dir),
    )

    candidate = _require_json_path(report["results"], "stable__2", "candidate")
    assert candidate["replay_mode"] == expected_replay_mode
    assert candidate["buy_quantity_contract_version"] == svc.BUY_QUANTITY_CONTRACT_VERSION
    assert _require_json_dict(candidate["raw"])["daily_returns"] == [0.1, 0.0]
    assert _require_json_dict(candidate["metrics"])["total_return"] == pytest.approx(0.1)
    assert _require_json_dict(candidate["metrics"])["max_drawdown"] == pytest.approx(0.0)
    execution_meta = _require_json_dict(captured["execution_meta_by_date"])
    assert _require_json_dict(execution_meta["2026-01-02"])["plan_day"] == "2026-01-01"
    assert _require_json_dict(execution_meta["2026-01-03"])["orders"] == []
    assert _require_json_dict(execution_meta["2026-01-03"])["plan_day"] == "2026-01-02"
    assert captured["required_preroll_plan_day"] == "2026-01-01"
    assert captured["evaluation_seat_id"] == "stable"
    assert candidate["capital_scope"] == "named_seat"
    assert candidate["evaluation_initial_capital"] == pytest.approx(50000.0)
    assert evaluator_capitals["CashBaseline"] == pytest.approx(200000.0)
    assert evaluator_capitals["EqualWeightBaseline"] == pytest.approx(50000.0)
    assert evaluator_start_dates["CashBaseline"] == "2026-01-02"
    assert evaluator_start_dates["EqualWeightBaseline"] == "2026-01-01"
    preroll_equal_weight = evaluator_signals["EqualWeightBaseline"]["2026-01-01"]
    assert {str(row["symbol"]) for row in preroll_equal_weight} == {"000001.SZ"}
    assert sum(float(row["target_position"]) for row in preroll_equal_weight) == pytest.approx(0.1)
    day_two_equal_weight = evaluator_signals["EqualWeightBaseline"]["2026-01-02"]
    assert {str(row["symbol"]) for row in day_two_equal_weight} == {
        "000001.SZ",
        "000002.SZ",
    }
    equal_weight = _require_json_path(report["results"], "stable__2", "baselines", "equal_weight")
    assert equal_weight["capital_scope"] == "named_seat"
    assert equal_weight["evaluation_initial_capital"] == pytest.approx(50000.0)
    assert equal_weight["replay_mode"] == "point_in_time_equal_weight_target_position_v1"
    assert equal_weight["universe_semantics"] == "point_in_time_daily_plan_signal_universe_v1"
    assert equal_weight["replay_preroll_date"] == "2026-01-01"
    trajectory_path = Path(str(_require_json_path(candidate, "trajectory_artifact")["path"]))
    trajectory = _require_json_dict(json.loads(trajectory_path.read_text(encoding="utf-8")))
    assert trajectory["replay_mode"] == expected_replay_mode
    assert trajectory["capital_scope"] == "named_seat"
    assert trajectory["initial_capital"] == pytest.approx(50000.0)


def test_production_aligned_order_replay_keeps_post_listing_orders_when_early_bars_are_missing(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from share.contracts.evaluation_contracts import EvaluationResult
    from share.contracts.unified_evaluator_schema import PerformanceMetrics
    from zservices.trading import trading_plan_offline_evaluation_service as svc

    monkeypatch.setattr(svc, "get_calendar_service", lambda: (_ for _ in ()).throw(RuntimeError("no cal")))
    monkeypatch.setattr(
        svc,
        "_filter_universe_for_calendar_alignment",
        lambda **kwargs: (
            [symbol for symbol in kwargs["universe"] if symbol != "301234.SZ"],
            [
                {
                    "symbol": "301234.SZ",
                    "reason": "market_data_missing_trading_days",
                    "missing_count": 1,
                    "missing_sample": ["2026-01-02"],
                }
            ],
        ),
    )
    captured: dict[str, object] = {}

    def _fake_order_replay(**kwargs: object) -> dict[str, object]:
        captured.update(kwargs)
        return {
            "status": "ok",
            "portfolio_history": [
                {"date": "2026-01-02", "portfolio_value": 50000.0, "cash": 50000.0, "positions": {}},
                {"date": "2026-01-03", "portfolio_value": 50000.0, "cash": 50000.0, "positions": {}},
                {
                    "date": "2026-01-04",
                    "portfolio_value": 51000.0,
                    "cash": 49000.0,
                    "positions": {"301234.SZ": 200.0},
                },
            ],
            "trade_history": [],
            "order_history": [],
            "daily_returns": [0.0, 0.0, 0.02],
            "blocked_order_count": 0,
            "blocked_orders": [],
            "capital_scope": "named_seat",
            "evaluation_seat_id": "opportunistic",
            "evaluation_initial_capital": 50000.0,
        }

    def _fake_run_backtest_via_unified(
        *_args: object,
        config: Any,
        **_kwargs: object,
    ) -> EvaluationResult:
        return EvaluationResult(
            evaluator_type=config.evaluator_type,
            evaluation_mode=config.evaluation_mode,
            symbol=str(config.symbol or ""),
            start_date=str(config.start_date or ""),
            end_date=str(config.end_date or ""),
            success=True,
            performance_metrics=PerformanceMetrics(total_return=0.0),
            portfolio_history=[{"portfolio_value": 200000.0}, {"portfolio_value": 200000.0}],
            trade_history=[],
            metadata={"engine_facts": {"daily_returns": [0.0], "order_history": []}},
        )

    monkeypatch.setattr(svc, "_build_official_order_based_paper_replay", _fake_order_replay)
    monkeypatch.setattr(svc, "_run_backtest_via_unified", _fake_run_backtest_via_unified)

    plan_root = tmp_path / "production_aligned_generated_plans"
    for day in ["2026-01-01", "2026-01-02", "2026-01-03", "2026-01-04"]:
        orders = (
            [
                {
                    "symbol": "301234.SZ",
                    "action": "buy",
                    "quantity": 200.0,
                    "price": 10.0,
                    "owner_trader": "opportunistic",
                    "seat_id": "opportunistic",
                }
            ]
            if day == "2026-01-03"
            else []
        )
        signals = [{"symbol": "000001.SZ", "target_position": 1.0}]
        if day >= "2026-01-03":
            signals = [
                {"symbol": "000001.SZ", "target_position": 0.5},
                {"symbol": "301234.SZ", "target_position": 0.5},
            ]
        _write_json(
            plan_root / day / "trading_plan_opportunistic.json",
            {
                "signals": signals,
                "trading_plan": {"orders": orders},
            },
        )

    report = svc.generate_trading_plan_offline_evaluation_report(
        plan_root=str(plan_root),
        trader_types=["opportunistic"],
        horizons=[3],
        index_symbol=None,
        write=False,
        evidence_mode="production_aligned_replay",
        alignment_mode="formal-current",
        evaluation_target_source="formal_current",
    )

    result = _require_json_path(report["results"], "opportunistic__3")
    assert result["universe"] == ["000001.SZ"]
    candidate = _require_json_dict(result["candidate"])
    assert _require_json_dict(candidate["metrics"])["success"] is True
    execution_meta = _require_json_dict(captured["execution_meta_by_date"])
    execution_day = _require_json_dict(execution_meta["2026-01-04"])
    kept_orders = _require_json_rows(execution_day["orders"])
    assert [row["symbol"] for row in kept_orders] == ["301234.SZ"]


def test_order_replay_rejects_missing_required_preroll() -> None:
    from zservices.trading import trading_plan_offline_evaluation_service as svc

    with pytest.raises(ValueError, match="order_replay_preroll_mismatch"):
        svc._build_official_order_based_paper_replay(
            execution_meta_by_date={
                "2026-01-03": {"plan_day": "2026-01-02", "orders": []}
            },
            days=["2026-01-02", "2026-01-03"],
            initial_capital=200000.0,
            commission=0.00012,
            slippage=0.0002,
            evaluation_seat_id="stable",
            required_preroll_plan_day="2026-01-01",
        )


def test_trading_plan_offline_eval_disables_equal_weight_by_default(
    monkeypatch, tmp_path: Path
) -> None:
    from zservices.trading import trading_plan_offline_evaluation_service as svc

    class _CalendarStub:
        def is_trading_day(self, day: str) -> bool:
            return True

        def get_trading_days(self, start_date: str, end_date: str) -> SimpleNamespace:
            del start_date
            return SimpleNamespace(
                trading_days=["2026-01-02"],
                start_date="2026-01-02",
                end_date=end_date,
                source=SimpleNamespace(value="unit_test"),
                cache_hit=False,
                error_message=None,
            )

    monkeypatch.setattr(svc, "get_calendar_service", lambda: _CalendarStub())
    monkeypatch.setattr(svc, "_filter_universe_for_calendar_alignment", lambda **kwargs: (kwargs["universe"], []))
    def _fake_run_backtest_via_unified(_ue: Any, *, config: Any, strategy_instance: Any):
        from share.contracts.evaluation_contracts import EvaluationResult
        from share.contracts.unified_evaluator_schema import PerformanceMetrics

        del strategy_instance
        return EvaluationResult(
            evaluator_type=config.evaluator_type,
            evaluation_mode=config.evaluation_mode,
            symbol=str(config.symbol or ""),
            start_date=str(config.start_date or ""),
            end_date=str(config.end_date or ""),
            success=True,
            performance_metrics=PerformanceMetrics(total_return=0.2),
            portfolio_history=[{"portfolio_value": 100_000.0}, {"portfolio_value": 120_000.0}],
            trade_history=[],
            metadata={"engine_facts": {"daily_returns": [0.2], "order_history": []}},
        )

    monkeypatch.setattr(svc, "_run_backtest_via_unified", _fake_run_backtest_via_unified)

    plan_root = tmp_path / "plans"
    _write_json(
        plan_root / "2026-01-02" / "trading_plan_stable.json",
        {"signals": [{"symbol": "000001.SZ", "target_position": 0.5}]},
    )

    report = svc.generate_trading_plan_offline_evaluation_report(
        plan_root=str(plan_root),
        trader_types=["stable"],
        horizons=[1],
        write=False,
        index_symbol=None,
    )

    row = _require_json_dict(_require_json_dict(report["results"])["stable__1"])
    eq = _require_json_path(row, "baselines", "equal_weight")
    assert eq["diagnostic_only"] is True
    eq_metrics = _require_json_dict(eq["metrics"])
    assert eq_metrics["success"] is False
    assert eq_metrics["reason"] == "equal_weight_diagnostic_disabled"


def test_trading_plan_offline_eval_report_keeps_daily_returns_without_rolling20(monkeypatch, tmp_path: Path) -> None:
    from zservices.trading import trading_plan_offline_evaluation_service as svc

    daily_returns = [0.01] * 24

    class _CalendarStub:
        def is_trading_day(self, day: str) -> bool:
            return True

        def get_trading_days(self, start_date: str, end_date: str) -> SimpleNamespace:
            start = datetime.fromisoformat(f"{start_date}T00:00:00").date()
            end = datetime.fromisoformat(f"{end_date}T00:00:00").date()
            out: list[str] = []
            cur = start
            while cur <= end:
                out.append(cur.isoformat())
                cur = cur.fromordinal(cur.toordinal() + 1)
            return SimpleNamespace(
                trading_days=out,
                source=SimpleNamespace(value="stub"),
                cache_hit=False,
                error_message=None,
            )

    monkeypatch.setattr(svc, "get_calendar_service", lambda: _CalendarStub())

    def _fake_run_backtest_via_unified(*_a, config, **_kw):  # noqa: ANN001
        from share.contracts.evaluation_contracts import EvaluationResult
        from share.contracts.unified_evaluator_schema import PerformanceMetrics

        total_return = (1.01**24) - 1.0
        return EvaluationResult(
            evaluator_type=config.evaluator_type,
            evaluation_mode=config.evaluation_mode,
            symbol=str(config.symbol or ""),
            start_date=str(config.start_date or ""),
            end_date=str(config.end_date or ""),
            success=True,
            performance_metrics=PerformanceMetrics(total_return=float(total_return)),
            portfolio_history=[{"portfolio_value": 100_000.0}, {"portfolio_value": 100_000.0 * (1.0 + total_return)}],
            trade_history=[],
            metadata={"engine_facts": {"daily_returns": list(daily_returns), "order_history": []}},
        )

    monkeypatch.setattr(svc, "_run_backtest_via_unified", _fake_run_backtest_via_unified)

    plan_root = tmp_path / "plans"
    for idx in range(25):
        day = f"2026-01-{idx + 1:02d}"
        _write_json(
            plan_root / day / "trading_plan_explorer.json",
            {"signals": [{"symbol": "000001.SZ", "target_position": 0.5}]},
        )

    report = svc.generate_trading_plan_offline_evaluation_report(
        plan_root=str(plan_root),
        trader_types=["explorer"],
        horizons=[25],
        write=False,
        index_symbol=None,
    )

    row = _require_json_path(report["results"], "explorer__25", "candidate")
    assert row["raw"]["daily_returns"] == daily_returns
    assert "rolling_20d_profitability_after_fee" not in row
    assert "rolling_20d_profitability_after_fee_p50" not in row


def test_trading_plan_offline_eval_blocks_25d_result_when_valid_decision_days_insufficient(
    monkeypatch,
    tmp_path: Path,
) -> None:
    from zservices.trading import trading_plan_offline_evaluation_service as svc

    class _CalendarStub:
        def is_trading_day(self, day: str) -> bool:
            return True

        def get_trading_days(self, start_date: str, end_date: str) -> SimpleNamespace:
            start = datetime.fromisoformat(f"{start_date}T00:00:00").date()
            end = datetime.fromisoformat(f"{end_date}T00:00:00").date()
            out: list[str] = []
            cur = start
            while cur <= end:
                out.append(cur.isoformat())
                cur = cur.fromordinal(cur.toordinal() + 1)
            return SimpleNamespace(
                trading_days=out,
                source=SimpleNamespace(value="stub"),
                cache_hit=False,
                error_message=None,
            )

    monkeypatch.setattr(svc, "get_calendar_service", lambda: _CalendarStub())

    def _fake_run_backtest_via_unified(*_a, config, **_kw):  # noqa: ANN001
        from share.contracts.evaluation_contracts import EvaluationResult
        from share.contracts.unified_evaluator_schema import PerformanceMetrics

        total_return = 0.42
        return EvaluationResult(
            evaluator_type=config.evaluator_type,
            evaluation_mode=config.evaluation_mode,
            symbol=str(config.symbol or ""),
            start_date=str(config.start_date or ""),
            end_date=str(config.end_date or ""),
            success=True,
            performance_metrics=PerformanceMetrics(total_return=float(total_return)),
            portfolio_history=[
                {"portfolio_value": 100_000.0},
                {"portfolio_value": 100_000.0 * (1.0 + total_return)},
            ],
            trade_history=[],
            metadata={"engine_facts": {"daily_returns": [0.01] * 24, "order_history": []}},
        )

    monkeypatch.setattr(svc, "_run_backtest_via_unified", _fake_run_backtest_via_unified)

    plan_root = tmp_path / "plans"
    for idx in range(25):
        day = f"2026-01-{idx + 1:02d}"
        signals = [{"symbol": "000001.SZ", "target_position": 0.5}] if idx < 10 else []
        _write_json(plan_root / day / "trading_plan_explorer.json", {"signals": signals})

    report = svc.generate_trading_plan_offline_evaluation_report(
        plan_root=str(plan_root),
        trader_types=["explorer"],
        horizons=[25],
        write=False,
        index_symbol=None,
    )

    row = _require_json_dict(_require_json_dict(report["results"])["explorer__25"])
    gate = _require_json_dict(row["effective_25d_evidence"])
    assert gate["status"] == "insufficient"
    assert gate["reason"] == "insufficient_effective_25d_evidence"
    assert gate["days_with_any_signal"] == 10
    assert row["plan_coverage_ratio"] == pytest.approx(1.0)
    candidate_metrics = _require_json_path(row, "candidate", "metrics")
    assert candidate_metrics["success"] is False
    assert candidate_metrics["reason"] == "insufficient_effective_25d_evidence"
    assert "total_return" not in candidate_metrics
    assert _require_json_path(row, "candidate", "raw_metrics_before_effective_25d_gate")["total_return"] == pytest.approx(0.42)


def test_trading_plan_offline_eval_counts_ready_all_hold_as_effective_decisions(
    monkeypatch,
    tmp_path: Path,
) -> None:
    from zservices.trading import trading_plan_offline_evaluation_service as svc

    class _CalendarStub:
        def is_trading_day(self, day: str) -> bool:
            return True

        def get_trading_days(self, start_date: str, end_date: str) -> SimpleNamespace:
            start = datetime.fromisoformat(f"{start_date}T00:00:00").date()
            end = datetime.fromisoformat(f"{end_date}T00:00:00").date()
            return SimpleNamespace(
                trading_days=[
                    (start.fromordinal(start.toordinal() + offset)).isoformat()
                    for offset in range((end - start).days + 1)
                ],
                source=SimpleNamespace(value="stub"),
                cache_hit=False,
                error_message=None,
            )

    monkeypatch.setattr(svc, "get_calendar_service", lambda: _CalendarStub())

    def _fake_run_backtest_via_unified(*_a, config, **_kw):  # noqa: ANN001
        from share.contracts.evaluation_contracts import EvaluationResult
        from share.contracts.unified_evaluator_schema import PerformanceMetrics

        return EvaluationResult(
            evaluator_type=config.evaluator_type,
            evaluation_mode=config.evaluation_mode,
            symbol=str(config.symbol or ""),
            start_date=str(config.start_date or ""),
            end_date=str(config.end_date or ""),
            success=True,
            performance_metrics=PerformanceMetrics(total_return=0.01),
            portfolio_history=[{"portfolio_value": 100_000.0}, {"portfolio_value": 101_000.0}],
            trade_history=[],
            metadata={"engine_facts": {"daily_returns": [0.01] * 24, "order_history": []}},
        )

    monkeypatch.setattr(svc, "_run_backtest_via_unified", _fake_run_backtest_via_unified)

    plan_root = tmp_path / "plans"
    _write_json(
        plan_root / "2026-02-28" / "trading_plan_explorer.json",
        {"signals": [], "trading_plan": {"orders": []}},
    )
    for idx in range(25):
        day = f"2026-03-{idx + 1:02d}"
        is_hold_day = idx >= 17
        _write_json(
            plan_root / day / "trading_plan_explorer.json",
            {
                "signals": []
                if is_hold_day
                else [{"symbol": "000001.SZ", "target_position": 0.5, "signal_action": "buy"}],
                "diagnostics": {
                    "trader": {
                        "rl_serving_summary": {
                            "status": "ready",
                            "projection": {"selected_ranked_symbol_count": 4},
                            "action_counts": {"hold": 4} if is_hold_day else {"buy": 4},
                        }
                    }
                },
            },
        )

    report = svc.generate_trading_plan_offline_evaluation_report(
        plan_root=str(plan_root),
        trader_types=["explorer"],
        horizons=[25],
        write=False,
        index_symbol=None,
        evidence_mode="production_aligned_replay",
        alignment_mode="formal-current",
    )

    row = _require_json_dict(_require_json_dict(report["results"])["explorer__25"])
    gate = _require_json_dict(row["effective_25d_evidence"])
    assert gate["status"] == "ok"
    assert gate["days_with_any_signal"] == 17
    assert gate["days_with_non_hold_action"] == 17
    assert gate["days_with_valid_decision"] == 25
    assert gate["valid_decision_ratio"] == pytest.approx(1.0)
    assert _require_json_path(row, "candidate", "metrics")["success"] is True


def test_effective_fair25d_gate_requires_explicit_valid_decision_evidence() -> None:
    from zservices.trading.trading_plan_offline_evaluation_service_modules.trading_plan_offline_evaluation_service_report_generators import (
        _build_effective_fair25d_evidence_gate,
    )

    gate = _build_effective_fair25d_evidence_gate(
        horizon=25,
        plan_coverage_ratio=1.0,
        candidate={
            "execution_diagnostics": {
                "signals_window": {
                    "days_total": 25,
                    "days_with_any_signal": 25,
                }
            }
        },
    )

    assert gate["status"] == "insufficient"
    assert gate["days_with_non_hold_action"] == 25
    assert gate["days_with_valid_decision"] == 0
    assert gate["valid_decision_ratio"] is None
    assert gate["valid_decision_evidence_present"] is False
    assert "valid_decision_evidence_missing_rebuild_required" in gate["reasons"]


def test_trading_plan_offline_eval_counts_explicit_exit_days_for_effective_25d_evidence(
    monkeypatch,
    tmp_path: Path,
) -> None:
    from zservices.trading import trading_plan_offline_evaluation_service as svc

    class _CalendarStub:
        def is_trading_day(self, day: str) -> bool:
            return True

        def get_trading_days(self, start_date: str, end_date: str) -> SimpleNamespace:
            start = datetime.fromisoformat(f"{start_date}T00:00:00").date()
            end = datetime.fromisoformat(f"{end_date}T00:00:00").date()
            return SimpleNamespace(
                trading_days=[
                    (start.fromordinal(start.toordinal() + offset)).isoformat()
                    for offset in range((end - start).days + 1)
                ],
                source=SimpleNamespace(value="stub"),
                cache_hit=False,
                error_message=None,
            )

    monkeypatch.setattr(svc, "get_calendar_service", lambda: _CalendarStub())

    def _fake_run_backtest_via_unified(*_a, config, **_kw):  # noqa: ANN001
        from share.contracts.evaluation_contracts import EvaluationResult
        from share.contracts.unified_evaluator_schema import PerformanceMetrics

        return EvaluationResult(
            evaluator_type=config.evaluator_type,
            evaluation_mode=config.evaluation_mode,
            symbol=str(config.symbol or ""),
            start_date=str(config.start_date or ""),
            end_date=str(config.end_date or ""),
            success=True,
            performance_metrics=PerformanceMetrics(total_return=0.01),
            portfolio_history=[{"portfolio_value": 100_000.0}, {"portfolio_value": 101_000.0}],
            trade_history=[],
            metadata={"engine_facts": {"daily_returns": [0.01] * 24, "order_history": []}},
        )

    monkeypatch.setattr(svc, "_run_backtest_via_unified", _fake_run_backtest_via_unified)

    plan_root = tmp_path / "plans"
    _write_json(
        plan_root / "2026-01-31" / "trading_plan_explorer.json",
        {"signals": [], "trading_plan": {"orders": []}},
    )
    for idx in range(25):
        day = f"2026-02-{idx + 1:02d}"
        if idx < 17:
            signals = [{"symbol": "000001.SZ", "target_position": 0.5, "signal_action": "buy"}]
            plan_payload = {"signals": signals}
        elif idx < 21:
            signals = [{"symbol": "000001.SZ", "target_position": 0.0, "signal_action": "hold"}]
            plan_payload = {
                "signals": signals,
                "trading_plan": {"orders": [{"symbol": "000001.SZ", "action": "sell"}]},
            }
        else:
            signals = []
            plan_payload = {"signals": signals}
        plan_payload["diagnostics"] = {
            "trader": {
                "rl_serving_summary": {
                    "status": "ready",
                    "action_counts": {"hold": 1},
                    "projection": {"selected_ranked_symbol_count": 1},
                }
            }
        }
        _write_json(plan_root / day / "trading_plan_explorer.json", plan_payload)

    report = svc.generate_trading_plan_offline_evaluation_report(
        plan_root=str(plan_root),
        trader_types=["explorer"],
        horizons=[25],
        write=False,
        index_symbol=None,
        evidence_mode="production_aligned_replay",
        alignment_mode="formal-current",
    )

    row = _require_json_dict(_require_json_dict(report["results"])["explorer__25"])
    gate = _require_json_dict(row["effective_25d_evidence"])
    assert gate["status"] == "ok"
    assert gate["days_with_valid_decision"] == 25
    assert gate["days_with_any_signal"] == 21
    assert _require_json_path(row, "candidate", "metrics")["success"] is True


def test_trading_plan_offline_eval_keeps_owner_handoff_as_non_order_diagnostic(monkeypatch, tmp_path: Path) -> None:
    from zservices.trading import trading_plan_offline_evaluation_service as svc

    monkeypatch.setattr(svc, "get_calendar_service", lambda: (_ for _ in ()).throw(RuntimeError("no cal")))

    def _fake_run_backtest_via_unified(*_a, config, **_kw):  # noqa: ANN001
        from share.contracts.evaluation_contracts import EvaluationResult
        from share.contracts.unified_evaluator_schema import PerformanceMetrics

        return EvaluationResult(
            evaluator_type=config.evaluator_type,
            evaluation_mode=config.evaluation_mode,
            symbol=str(config.symbol or ""),
            start_date=str(config.start_date or ""),
            end_date=str(config.end_date or ""),
            success=True,
            performance_metrics=PerformanceMetrics(total_return=0.01),
            portfolio_history=[{"portfolio_value": 100_000.0}, {"portfolio_value": 101_000.0}],
            trade_history=[],
            metadata={"engine_facts": {"daily_returns": [0.01], "order_history": []}},
        )

    monkeypatch.setattr(svc, "_run_backtest_via_unified", _fake_run_backtest_via_unified)

    plan_root = tmp_path / "plans"
    _write_json(
        plan_root / "2026-01-02" / "trading_plan_trend.json",
            {
                "signals": [
                    {
                        "symbol": "000001.SZ",
                        "target_position": 0.2,
                        "h3_held_main_decision": {"mode": "no_behavior_delta_owner_handoff"},
                    }
                ],
                "trading_plan": {
                    "orders": [
                        {
                        "symbol": "000001.SZ",
                        "action": "buy",
                    }
                ]
            },
            "diagnostics": {
                "executable_orders": {
                    "summary": {"reason_code": "buy_only", "order_count": 1},
                    "buy_order_count": 1,
                    "sell_order_count": 0,
                }
            },
        },
    )

    report = svc.generate_trading_plan_offline_evaluation_report(
        plan_root=str(plan_root),
        trader_types=["trend"],
        horizons=[1],
        write=False,
        index_symbol=None,
    )

    diag = _require_json_path(report["inputs"], "plan_diagnostics_window_end", "by_trader", "trend", "diagnostics")
    executable = _require_json_dict(diag["executable_orders"])
    assert _require_json_dict(executable["summary"])["order_count"] == 1
    assert "h3_order_attribution_summary" not in diag


def test_trading_plan_offline_eval_does_not_derive_order_attribution_from_owner_handoff(
    monkeypatch, tmp_path: Path
) -> None:
    from zservices.trading import trading_plan_offline_evaluation_service as svc

    monkeypatch.setattr(svc, "get_calendar_service", lambda: (_ for _ in ()).throw(RuntimeError("no cal")))

    def _fake_run_backtest_via_unified(*_a, config, **_kw):  # noqa: ANN001
        from share.contracts.evaluation_contracts import EvaluationResult
        from share.contracts.unified_evaluator_schema import PerformanceMetrics

        return EvaluationResult(
            evaluator_type=config.evaluator_type,
            evaluation_mode=config.evaluation_mode,
            symbol=str(config.symbol or ""),
            start_date=str(config.start_date or ""),
            end_date=str(config.end_date or ""),
            success=True,
            performance_metrics=PerformanceMetrics(total_return=0.0),
            portfolio_history=[{"portfolio_value": 100_000.0}],
            trade_history=[],
            metadata={"engine_facts": {"daily_returns": [0.0], "order_history": []}},
        )

    monkeypatch.setattr(svc, "_run_backtest_via_unified", _fake_run_backtest_via_unified)

    plan_root = tmp_path / "plans"
    _write_json(
        plan_root / "2026-01-02" / "trading_plan_default.json",
        {
            "signals": [
                {
                    "symbol": "000001.SZ",
                    "target_position": 0.2,
                    "h3_held_main_decision": {"mode": "no_behavior_delta_owner_handoff"},
                }
            ],
            "trading_plan": {"orders": [{"symbol": "000001.SZ", "action": "buy"}]},
            "diagnostics": {
                "executable_orders": {
                    "summary": {"reason_code": "buy_only", "order_count": 1},
                    "buy_order_count": 1,
                    "sell_order_count": 0,
                }
            },
        },
    )

    report = svc.generate_trading_plan_offline_evaluation_report(
        plan_root=str(plan_root),
        trader_types=["default"],
        horizons=[1],
        write=False,
        index_symbol=None,
    )

    diag = _require_json_path(report["inputs"], "plan_diagnostics_window_end", "by_trader", "default", "diagnostics")
    assert _require_json_dict(diag["executable_orders"])["buy_order_count"] == 1
    assert "h3_order_attribution_summary" not in diag


def test_trading_plan_offline_eval_keeps_order_change_attribution_summary(
    monkeypatch, tmp_path: Path
) -> None:
    from zservices.trading import trading_plan_offline_evaluation_service as svc

    monkeypatch.setattr(svc, "get_calendar_service", lambda: (_ for _ in ()).throw(RuntimeError("no cal")))

    def _fake_run_backtest_via_unified(*_a, config, **_kw):  # noqa: ANN001
        from share.contracts.evaluation_contracts import EvaluationResult
        from share.contracts.unified_evaluator_schema import PerformanceMetrics

        return EvaluationResult(
            evaluator_type=config.evaluator_type,
            evaluation_mode=config.evaluation_mode,
            symbol=str(config.symbol or ""),
            start_date=str(config.start_date or ""),
            end_date=str(config.end_date or ""),
            success=True,
            performance_metrics=PerformanceMetrics(total_return=0.0),
            portfolio_history=[{"portfolio_value": 100_000.0}],
            trade_history=[],
            metadata={"engine_facts": {"daily_returns": [0.0], "order_history": []}},
        )

    monkeypatch.setattr(svc, "_run_backtest_via_unified", _fake_run_backtest_via_unified)

    plan_root = tmp_path / "plans"
    _write_json(
        plan_root / "2026-01-02" / "trading_plan_trend.json",
        {
            "signals": [
                {
                    "symbol": "000001.SZ",
                    "target_position": 0.2,
                    "h3_held_main_decision": {"mode": "no_behavior_delta_owner_handoff"},
                }
            ],
            "trading_plan": {"orders": [{"symbol": "000001.SZ", "action": "buy"}]},
            "trade_gate": {
                "trade_enabled": True,
                "decision": "PASS",
                "reason": "gate_v0 emits decision facts only (no behavior change)",
                "gate_version_id": "gate_v0",
                "evidence": {
                    "as_of_date": "2026-01-02",
                    "trader_type": "trend",
                    "selected_count": 1,
                },
            },
            "diagnostics": {
                "executable_orders": {
                    "summary": {"reason_code": "buy_only", "order_count": 1},
                    "buy_order_count": 1,
                    "sell_order_count": 0,
                },
                "position_sizing_preview": {
                    "status": "success",
                    "reason": None,
                    "as_of_date": "2026-01-02",
                    "lookback_days": 30,
                    "min_return_obs": 20,
                    "symbol_count": 1,
                    "start_date": "2026-01-01",
                    "end_date": "2026-01-02",
                    "missing_count": 0,
                    "insufficient_count": 0,
                    "covered_count": 1,
                    "annualization": {"status": "success", "count": 252, "source": "calendar"},
                },
                "team_seat_budget": {
                    "status": "ok",
                    "reason": None,
                    "budget_version": "team_seat_budget_v1",
                    "mode": "preview",
                    "apply_mode_effective": "shadow",
                    "seats": {
                        "trend": {
                            "status": "active",
                            "constraints_applied": [],
                            "performance_evidence": {"status": "ok", "available_horizons": [20, 60], "horizons": {}},
                        }
                    },
                    "global_budget": {},
                    "performance_evidence": {"status": "ok", "window_end": "2026-01-02", "by_trader": {"trend": {"status": "ok"}}},
                    "evidence_source_summary": {"account_snapshot": {"status": "ok"}},
                    "change_reason_summary": {},
                },
            },
        },
    )

    report = svc.generate_trading_plan_offline_evaluation_report(
        plan_root=str(plan_root),
        trader_types=["trend"],
        horizons=[1],
        write=False,
        index_symbol=None,
    )

    diag = _require_json_path(report["inputs"], "plan_diagnostics_window_end", "by_trader", "trend", "diagnostics")
    summary = _require_json_dict(diag["order_change_attribution_summary"])
    assert summary["facts_only"] is True
    assert summary["source"] == "orders_and_diagnostics_facts_only"
    assert "h3_order_attribution_summary" not in summary
    assert _require_json_dict(summary["position_sizing_preview_summary"])["status"] == "success"
    assert _require_json_dict(summary["trade_gate_summary"])["gate_version_id"] == "gate_v0"
    budget_summary = _require_json_dict(summary["team_seat_budget_summary"])
    assert budget_summary["status"] == "ok"
    assert _require_json_dict(budget_summary["evidence_source_summary"])["account_snapshot_status"] == "ok"


def test_trading_plan_offline_eval_defaults_include_default_team(monkeypatch, tmp_path: Path) -> None:
    from zservices.trading import trading_plan_offline_evaluation_service as svc

    monkeypatch.setattr(svc, "get_calendar_service", lambda: (_ for _ in ()).throw(RuntimeError("no cal")))

    def _fake_run_backtest_via_unified(*_a, config, strategy_instance, **_kw):  # noqa: ANN001
        from share.contracts.evaluation_contracts import EvaluationResult
        from share.contracts.unified_evaluator_schema import PerformanceMetrics

        name = getattr(strategy_instance, "name", "")
        values = [100_000.0, 100_000.0]
        if name == "TradingPlanSignals":
            values = [100_000.0, 103_000.0]
        return EvaluationResult(
            evaluator_type=config.evaluator_type,
            evaluation_mode=config.evaluation_mode,
            symbol=str(config.symbol or ""),
            start_date=str(config.start_date or ""),
            end_date=str(config.end_date or ""),
            success=True,
            performance_metrics=PerformanceMetrics(total_return=(values[-1] / values[0]) - 1.0),
            portfolio_history=[{"portfolio_value": float(v)} for v in values],
            trade_history=[],
            metadata={"engine_facts": {"daily_returns": [0.03], "order_history": []}},
        )

    monkeypatch.setattr(svc, "_run_backtest_via_unified", _fake_run_backtest_via_unified)

    plan_root = tmp_path / "plans"
    _write_json(plan_root / "2026-01-02" / "trading_plan_default.json", {"signals": [{"symbol": "000001.SZ", "target_position": 0.4}]})
    _write_json(plan_root / "2026-01-02" / "trading_plan_stable.json", {"signals": [{"symbol": "000001.SZ", "target_position": 0.2}]})

    report = svc.generate_trading_plan_offline_evaluation_report(
        plan_root=str(plan_root),
        trader_types=None,
        horizons=[1],
        write=False,
        index_symbol=None,
    )

    config = _require_json_dict(report["config"])
    trader_types = _require_object_list(config["trader_types"])
    assert trader_types[0] == "default"
    assert "default__1" in _require_json_dict(report["results"])


def test_trading_plan_offline_eval_supports_window_end_and_rejects_retired_history_write(monkeypatch, tmp_path: Path) -> None:
    from zservices.trading import trading_plan_offline_evaluation_service as svc

    # Make the calendar fail to force directory-day fallback.
    monkeypatch.setattr(svc, "get_calendar_service", lambda: (_ for _ in ()).throw(RuntimeError("no cal")))

    def _fake_run_backtest_via_unified(*_a, config, strategy_instance, **_kw):  # noqa: ANN001
        from share.contracts.evaluation_contracts import EvaluationResult
        from share.contracts.unified_evaluator_schema import PerformanceMetrics

        _ = strategy_instance
        values = [100_000.0, 110_000.0]
        total_return = (values[-1] / values[0]) - 1.0
        return EvaluationResult(
            evaluator_type=config.evaluator_type,
            evaluation_mode=config.evaluation_mode,
            symbol=str(config.symbol or ""),
            start_date=str(config.start_date or ""),
            end_date=str(config.end_date or ""),
            success=True,
            performance_metrics=PerformanceMetrics(total_return=float(total_return)),
            portfolio_history=[{"portfolio_value": float(v)} for v in values],
            trade_history=[],
            metadata={"engine_facts": {"daily_returns": [float(total_return)], "order_history": []}},
        )

    monkeypatch.setattr(svc, "_run_backtest_via_unified", _fake_run_backtest_via_unified)

    plan_root = tmp_path / "plans"
    _write_json(
        plan_root / "2026-01-02" / "trading_plan_stable.json",
        {"signals": [{"symbol": "000001.SZ", "target_position": 0.5}]},
    )
    _write_json(
        plan_root / "2026-01-03" / "trading_plan_stable.json",
        {"signals": [{"symbol": "000001.SZ", "target_position": 0.4}]},
    )

    # When requesting an explicit window_end, the report must respect that exact plan day.
    rep = svc.generate_trading_plan_offline_evaluation_report(
        plan_root=str(plan_root),
        window_end="2026-01-02",
        trader_types=["stable"],
        horizons=[1],
        write=False,
        index_symbol=None,
    )
    assert rep["window_end"] == "2026-01-02"
    inputs = _require_json_dict(rep["inputs"])
    assert _require_json_dict(inputs["window_end_resolution"])["reason"] == "requested_day_exists"
    assert inputs["available_days"] == ["2026-01-02"]

    with pytest.raises(RuntimeError, match="requested window_end plan day missing"):
        svc.generate_trading_plan_offline_evaluation_report(
            plan_root=str(plan_root),
            window_end="2026-01-04",
            trader_types=["stable"],
            horizons=[1],
            write=False,
            index_symbol=None,
        )

    # Historical production-plan latest/history artifacts are physically retired.
    with pytest.raises(ValueError, match="legacy_offline_eval_artifact_write_retired"):
        svc.generate_trading_plan_offline_evaluation_report(
            plan_root=str(plan_root),
            window_end="2026-01-03",
            trader_types=["stable"],
            horizons=[1],
            write=True,
            write_last=False,
            write_history=True,
            cleanup_history=False,
            evidence_mode="backfill",
            index_symbol=None,
        )

    from zservices.trading.trading_plan_offline_evaluation_service_modules.trading_plan_offline_evaluation_service_report_generators import (
        generate_trading_plan_offline_evaluation_report as generate_internal_report,
    )

    with pytest.raises(ValueError, match="legacy_offline_eval_artifact_write_retired"):
        generate_internal_report(
            plan_root=str(plan_root),
            write=True,
            write_last=True,
            write_history=False,
        )


def test_offline_eval_metrics_prefer_performance_metrics_contract(monkeypatch, tmp_path: Path) -> None:
    """Convergence-2: evidence metrics must prefer PerformanceMetrics over re-derived portfolio returns."""
    from zservices.trading import trading_plan_offline_evaluation_service as svc

    # Make the calendar fail to force directory-day fallback.
    monkeypatch.setattr(svc, "get_calendar_service", lambda: (_ for _ in ()).throw(RuntimeError("no cal")))

    def _fake_run_backtest_via_unified(*_a, config, strategy_instance, **_kw):  # noqa: ANN001
        from share.contracts.evaluation_contracts import EvaluationResult
        from share.contracts.unified_evaluator_schema import PerformanceMetrics

        _ = (strategy_instance, _kw)
        # Portfolio implies +50% if re-derived, but contract says +1%.
        values = [100_000.0, 150_000.0]
        return EvaluationResult(
            evaluator_type=config.evaluator_type,
            evaluation_mode=config.evaluation_mode,
            symbol=str(config.symbol or ""),
            start_date=str(config.start_date or ""),
            end_date=str(config.end_date or ""),
            success=True,
            performance_metrics=PerformanceMetrics(total_return=0.01, total_trades=0),
            portfolio_history=[{"portfolio_value": float(v)} for v in values],
            trade_history=[],
            metadata={"engine_facts": {"daily_returns": [0.01], "order_history": []}},
        )

    monkeypatch.setattr(svc, "_run_backtest_via_unified", _fake_run_backtest_via_unified)

    plan_root = tmp_path / "plans"
    _write_json(
        plan_root / "2026-01-02" / "trading_plan_stable.json",
        {"signals": [{"symbol": "000001.SZ", "target_position": 0.5}]},
    )
    _write_json(
        plan_root / "2026-01-03" / "trading_plan_stable.json",
        {"signals": [{"symbol": "000001.SZ", "target_position": 0.4}]},
    )

    rep = svc.generate_trading_plan_offline_evaluation_report(
        plan_root=str(plan_root),
        trader_types=["stable"],
        horizons=[1],
        write=False,
        index_symbol=None,
    )
    row = _require_json_dict(_require_json_dict(rep["results"])["stable__1"])
    # Must reflect contract total_return=+1%, not re-derived +50%.
    assert abs(_require_float(_require_json_path(row, "candidate", "metrics")["total_return"]) - 0.01) < 1e-12


def test_trading_plan_offline_eval_report_includes_trend_held_add_experiment_when_present(monkeypatch, tmp_path: Path) -> None:
    import zservices.trading.trading_plan_offline_evaluation_service as svc

    monkeypatch.setattr(svc, "get_calendar_service", lambda: (_ for _ in ()).throw(RuntimeError("no cal")))

    def _fake_run_backtest_via_unified(ue, *, config, strategy_instance):
        from share.contracts.evaluation_contracts import EvaluationResult
        from share.contracts.unified_evaluator_schema import PerformanceMetrics

        name = getattr(strategy_instance, "name", "")
        if name == "TradingPlanSignalsTrendHeldAddExperiment":
            values = [100_000.0, 108_000.0]
        elif name == "EqualWeightBaseline":
            values = [100_000.0, 104_000.0]
        else:
            values = [100_000.0, 106_000.0]

        total_return = (values[-1] / values[0]) - 1.0 if values and values[0] > 0 else 0.0
        return EvaluationResult(
            evaluator_type=config.evaluator_type,
            evaluation_mode=config.evaluation_mode,
            symbol=str(config.symbol or ""),
            start_date=str(config.start_date or ""),
            end_date=str(config.end_date or ""),
            success=True,
            performance_metrics=PerformanceMetrics(total_return=float(total_return)),
            portfolio_history=[{"portfolio_value": float(v)} for v in values],
            trade_history=[],
            metadata={"engine_facts": {"daily_returns": [float(total_return)], "order_history": []}},
        )

    monkeypatch.setattr(svc, "_run_backtest_via_unified", _fake_run_backtest_via_unified)

    plan_root = tmp_path / "plans"
    for d in ["2026-01-02", "2026-01-03"]:
        _write_json(
            plan_root / d / "trading_plan_trend.json",
            {"signals": [{"symbol": "000001.SZ", "target_position": 0.5}]},
        )
        _write_json(
            plan_root / d / "trading_plan_held_add_experiment_trend.json",
            {
                "signals": [{"symbol": "000001.SZ", "target_position": 0.62}],
                "diagnostics": {
                    "held_add_experiment": {
                        "target_position_compare_preview": [
                            {
                                "symbol": "000001.SZ",
                                "baseline_action": "hold",
                                "experiment_action": "buy",
                                "baseline_target_position": 0.50,
                                "experiment_target_position": 0.62,
                                "delta_target_position": 0.12,
                            }
                        ]
                    }
                },
            },
        )

    report = svc.generate_trading_plan_offline_evaluation_report(
        plan_root=str(plan_root),
        trader_types=["trend"],
        horizons=[2],
        write=False,
        index_symbol=None,
    )

    row = _require_json_dict(_require_json_dict(report["results"])["trend__2"])
    assert row["held_add_experiment_days_present"] == 2
    assert row["held_add_experiment_coverage_ratio"] == pytest.approx(1.0)
    exp_metrics = _require_json_path(row, "candidate_held_add_experiment", "metrics")
    assert exp_metrics["success"] is True
    assert exp_metrics["total_return"] == pytest.approx(0.08)
    compare_preview = _require_json_dict(row["candidate_held_add_experiment"]).get("target_position_compare_preview")
    assert compare_preview == [{"symbol": "000001.SZ", "baseline_action": "hold", "experiment_action": "buy", "baseline_target_position": 0.50, "experiment_target_position": 0.62, "delta_target_position": 0.12}]


def test_trading_plan_offline_eval_report_includes_explorer_held_add_experiment_when_present(monkeypatch, tmp_path: Path) -> None:
    from zservices.trading import trading_plan_offline_evaluation_service as svc

    monkeypatch.setattr(svc, "get_calendar_service", lambda: (_ for _ in ()).throw(RuntimeError("no cal")))

    def _fake_run_backtest_via_unified(*_a, config, strategy_instance, **_kw):  # noqa: ANN001
        from share.contracts.evaluation_contracts import EvaluationResult
        from share.contracts.unified_evaluator_schema import PerformanceMetrics

        name = getattr(strategy_instance, "name", "")
        if name == "TradingPlanSignalsExplorerHeldAddExperiment":
            values = [100_000.0, 109_000.0]
        elif name == "EqualWeightBaseline":
            values = [100_000.0, 104_000.0]
        else:
            values = [100_000.0, 107_000.0]

        total_return = (values[-1] / values[0]) - 1.0 if values and values[0] > 0 else 0.0
        return EvaluationResult(
            evaluator_type=config.evaluator_type,
            evaluation_mode=config.evaluation_mode,
            symbol=str(config.symbol or ""),
            start_date=str(config.start_date or ""),
            end_date=str(config.end_date or ""),
            success=True,
            performance_metrics=PerformanceMetrics(total_return=float(total_return)),
            portfolio_history=[{"portfolio_value": float(v)} for v in values],
            trade_history=[],
            metadata={"engine_facts": {"daily_returns": [float(total_return)], "order_history": []}},
        )

    monkeypatch.setattr(svc, "_run_backtest_via_unified", _fake_run_backtest_via_unified)

    plan_root = tmp_path / "plans"
    for d in ["2026-01-02", "2026-01-03"]:
        _write_json(
            plan_root / d / "trading_plan_explorer.json",
            {"signals": [{"symbol": "000001.SZ", "target_position": 0.5}]},
        )
        _write_json(
            plan_root / d / "trading_plan_held_add_experiment_explorer.json",
            {
                "signals": [{"symbol": "000001.SZ", "target_position": 0.65}],
                "diagnostics": {
                    "held_add_experiment": {
                        "target_position_compare_preview": [
                            {
                                "symbol": "000001.SZ",
                                "baseline_action": "hold",
                                "experiment_action": "buy",
                                "baseline_target_position": 0.50,
                                "experiment_target_position": 0.65,
                                "delta_target_position": 0.15,
                            }
                        ]
                    }
                },
            },
        )

    report = svc.generate_trading_plan_offline_evaluation_report(
        plan_root=str(plan_root),
        trader_types=["explorer"],
        horizons=[2],
        write=False,
        index_symbol=None,
    )

    row = _require_json_dict(_require_json_dict(report["results"])["explorer__2"])
    assert row["held_add_experiment_days_present"] == 2
    assert row["held_add_experiment_coverage_ratio"] == pytest.approx(1.0)
    exp_metrics = _require_json_path(row, "candidate_held_add_experiment", "metrics")
    assert exp_metrics["success"] is True
    assert exp_metrics["total_return"] == pytest.approx(0.09)
    compare_preview = _require_json_dict(row["candidate_held_add_experiment"]).get("target_position_compare_preview")
    assert compare_preview == [{"symbol": "000001.SZ", "baseline_action": "hold", "experiment_action": "buy", "baseline_target_position": 0.50, "experiment_target_position": 0.65, "delta_target_position": 0.15}]
