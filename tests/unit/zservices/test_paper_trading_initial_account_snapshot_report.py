"""
文件路径：tests/unit/zservices/test_paper_trading_initial_account_snapshot_report.py
文件名：test_paper_trading_initial_account_snapshot_report.py
文件职责：验证 paper trading 报告生成支持显式传入初始账户快照，并把该种子透传给回放引擎。
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import NoReturn

import pytest

from zservices.trading.trading_plan_offline_evaluation_service import generate_paper_trading_last_report


def _require_mapping(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return value


class _DummyCalendarResult:
    def __init__(self, trading_days: list[str]) -> None:
        self.trading_days = list(trading_days)
        self.source = SimpleNamespace(value="dummy")
        self.cache_hit = True
        self.error_message = None


class _DummyCalendarService:
    def __init__(self, trading_days: list[str]) -> None:
        self._trading_days = list(trading_days)

    def get_trading_days(self, start_date: str, end_date: str) -> _DummyCalendarResult:
        _ = (start_date, end_date)
        return _DummyCalendarResult(self._trading_days)


@contextmanager
def _noop_offline_env(reason: str, enabled: bool = True) -> Iterator[None]:
    _ = (reason, enabled)
    yield


def _write_json(path: Path, payload: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _official_orders_payload(
    *,
    symbol: str = "AAA",
    side: str = "buy",
    quantity: int = 100,
    price: float = 10.0,
) -> dict[str, object]:
    target_position = 0.1 if side == "buy" else 0.0
    return {
        "trading_plan": {
            "orders": [
                {
                    "symbol": symbol,
                    "action": side,
                    "quantity": quantity,
                    "price": price,
                    "transaction_cost_estimate": 0.12,
                    "owner_trader": "stable",
                    "seat_id": "stable",
                    "policy_scope": "seat",
                }
            ]
        },
        "signals": [{"symbol": symbol, "target_position": target_position}],
    }


def _fake_official_order_replay(**kwargs: object) -> dict[str, object]:
    days = [str(day) for day in kwargs.get("days", [])]
    initial_capital = float(kwargs.get("initial_capital") or 0.0)
    return {
        "status": "ok",
        "portfolio_history": [
            {
                "date": day,
                "portfolio_value": initial_capital,
                "cash": initial_capital,
                "positions": {},
            }
            for day in days
        ],
        "trade_history": [],
        "order_history": [],
        "daily_returns": [0.0 for _ in days[1:]],
        "blocked_order_count": 0,
        "blocked_orders": [],
    }


def test_generate_paper_trading_last_report_forwards_initial_account_snapshot(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.trading.trading_plan_offline_evaluation_service as svc
    from config import unified_config_v2 as cfg_mod
    from zinfra.utils import offline_mode as offline_mode_mod

    monkeypatch.chdir(tmp_path)

    plan_root = tmp_path / "sandbox" / "paper_replay_plans"
    _write_json(
        plan_root / "2025-01-02" / "trading_plan_default.json",
        {"signals": [{"symbol": "AAA", "target_position": 0.1}]},
    )
    _write_json(
        plan_root / "2025-01-03" / "trading_plan_default.json",
        {"signals": [{"symbol": "AAA", "target_position": 0.0}]},
    )
    snapshot_path = tmp_path / "sandbox" / "2025-01-02_account_snapshot.json"
    _write_json(
        snapshot_path,
        {
            "as_of_date": "2025-01-02",
            "status": "ok",
            "cash": 60000.0,
            "current_portfolio_value": 70000.0,
            "positions": {
                "AAA": {
                    "shares": 1000.0,
                    "cost_price": 10.0,
                    "seat_holdings": [
                        {
                            "purchase_lots": [
                                {
                                    "buy_date": "2025-01-02",
                                    "quantity": 1000.0,
                                    "cost_price": 10.0,
                                }
                            ]
                        }
                    ],
                }
            },
        },
    )

    monkeypatch.setattr(svc, "_list_plan_days", lambda _root: [date(2025, 1, 2), date(2025, 1, 3)])
    monkeypatch.setattr(svc, "get_calendar_service", lambda: _DummyCalendarService(["2025-01-02", "2025-01-03"]))
    monkeypatch.setattr(
        svc,
        "_resolve_cost_model_for_report",
        lambda **_kw: SimpleNamespace(commission=0.0001, slippage=0.0002, source="test"),
    )
    monkeypatch.setattr(cfg_mod, "get_backtest_config", lambda: SimpleNamespace(initial_capital=100000.0))
    monkeypatch.setattr(svc, "UnifiedTrainingEvaluator", lambda: object())
    monkeypatch.setattr(
        svc,
        "_plan_path_for",
        lambda **kw: Path(kw["plan_root"]) / kw["as_of"].isoformat() / "trading_plan_default.json",
    )
    monkeypatch.setattr(
        svc,
        "_try_read_json_dict",
        lambda p: json.loads(Path(p).read_text(encoding="utf-8")) if Path(p).exists() else None,
    )
    monkeypatch.setattr(svc, "compute_basic_metrics", lambda _res: {"success": True, "final_value": 70100.0})
    monkeypatch.setattr(svc, "_compute_periodic_return_summaries_from_portfolio_history", lambda _ph: {"facts_only": True})
    monkeypatch.setattr(svc, "_extract_execution_diagnostics", lambda **_kw: {"facts_only": True, "hints": []})
    monkeypatch.setattr(svc, "_build_plan_fs_diagnostics", lambda **_kw: {"facts_only": True, "counts": {}})
    monkeypatch.setattr(svc, "_build_trader_plan_export_history_diagnostics", lambda **_kw: {"facts_only": True})
    monkeypatch.setattr(offline_mode_mod, "enforce_offline_env", _noop_offline_env)

    captured: dict[str, object] = {}

    class _DummyResult:
        portfolio_history = [
            {"date": "2025-01-02", "portfolio_value": 70000.0, "cash": 60000.0, "positions": {"AAA": 1000.0}},
            {"date": "2025-01-03", "portfolio_value": 70100.0, "cash": 70100.0, "positions": {}},
        ]
        trade_history: list[dict[str, object]] = []
        metadata = {"engine_facts": {"order_history": [], "daily_returns": [0.0, 0.001]}}

    def _fake_run_backtest_via_unified(*_args: object, config: object, **_kwargs: object) -> _DummyResult:
        esc = _require_mapping(getattr(config, "evaluator_specific_config", {}))
        captured["initial_account_snapshot"] = esc.get("initial_account_snapshot")
        captured["universe"] = esc.get("universe")
        return _DummyResult()

    monkeypatch.setattr(svc, "_run_backtest_via_unified", _fake_run_backtest_via_unified)

    out = generate_paper_trading_last_report(
        plan_root=str(plan_root),
        trader_type="default",
        window_end="2025-01-03",
        horizon=2,
        retention_days=3,
        initial_account_snapshot_path=str(snapshot_path),
        write=False,
    )

    seed = captured.get("initial_account_snapshot")
    assert isinstance(seed, dict)
    assert float(seed.get("cash") or 0.0) == 60000.0
    universe = captured.get("universe")
    assert isinstance(universe, list)
    assert "AAA" in universe
    inputs = _require_mapping(out["inputs"])
    assert inputs["initial_account_snapshot_loaded"] is True
    assert inputs["initial_account_snapshot_position_symbols"] == ["AAA"]
    assert float(inputs["initial_capital"]) == 70000.0


def test_generate_paper_trading_last_report_does_not_forward_empty_initial_account_snapshot(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.trading.trading_plan_offline_evaluation_service as svc
    from config import unified_config_v2 as cfg_mod
    from zinfra.utils import offline_mode as offline_mode_mod

    monkeypatch.chdir(tmp_path)

    plan_root = tmp_path / "sandbox" / "paper_replay_plans"
    _write_json(
        plan_root / "2025-01-02" / "trading_plan_default.json",
        _official_orders_payload(symbol="AAA", side="buy", quantity=100, price=10.0),
    )
    _write_json(
        plan_root / "2025-01-03" / "trading_plan_default.json",
        {"trading_plan": {"orders": []}, "signals": [{"symbol": "AAA", "target_position": 0.0}]},
    )

    monkeypatch.setattr(svc, "_list_plan_days", lambda _root: [date(2025, 1, 2), date(2025, 1, 3)])
    monkeypatch.setattr(svc, "get_calendar_service", lambda: _DummyCalendarService(["2025-01-02", "2025-01-03"]))
    monkeypatch.setattr(
        svc,
        "_resolve_cost_model_for_report",
        lambda **_kw: SimpleNamespace(commission=0.0001, slippage=0.0002, source="test"),
    )
    monkeypatch.setattr(cfg_mod, "get_backtest_config", lambda: SimpleNamespace(initial_capital=100000.0))
    monkeypatch.setattr(svc, "UnifiedTrainingEvaluator", lambda: object())
    monkeypatch.setattr(
        svc,
        "_plan_path_for",
        lambda **kw: Path(kw["plan_root"]) / kw["as_of"].isoformat() / "trading_plan_default.json",
    )
    monkeypatch.setattr(
        svc,
        "_try_read_json_dict",
        lambda p: json.loads(Path(p).read_text(encoding="utf-8")) if Path(p).exists() else None,
    )
    monkeypatch.setattr(svc, "compute_basic_metrics", lambda _res: {"success": True, "final_value": 100000.0})
    monkeypatch.setattr(svc, "_compute_periodic_return_summaries_from_portfolio_history", lambda _ph: {"facts_only": True})
    monkeypatch.setattr(svc, "_extract_execution_diagnostics", lambda **_kw: {"facts_only": True, "hints": []})
    monkeypatch.setattr(svc, "_build_plan_fs_diagnostics", lambda **_kw: {"facts_only": True, "counts": {}})
    monkeypatch.setattr(svc, "_build_trader_plan_export_history_diagnostics", lambda **_kw: {"facts_only": True})
    monkeypatch.setattr(offline_mode_mod, "enforce_offline_env", _noop_offline_env)
    captured: dict[str, object] = {}

    class _DummyResult:
        portfolio_history = [
            {"date": "2025-01-02", "portfolio_value": 100000.0, "cash": 100000.0, "positions": {}},
            {"date": "2025-01-03", "portfolio_value": 100000.0, "cash": 100000.0, "positions": {}},
        ]
        trade_history: list[dict[str, object]] = []
        metadata = {"engine_facts": {"order_history": [], "daily_returns": [0.0, 0.0]}}

    def _fake_run_backtest_via_unified(*_args: object, config: object, **_kwargs: object) -> _DummyResult:
        esc = _require_mapping(getattr(config, "evaluator_specific_config", {}))
        captured["initial_account_snapshot"] = esc.get("initial_account_snapshot")
        return _DummyResult()

    monkeypatch.setattr(svc, "_run_backtest_via_unified", _fake_run_backtest_via_unified)

    out = generate_paper_trading_last_report(
        plan_root=str(plan_root),
        trader_type="default",
        window_end="2025-01-03",
        horizon=2,
        retention_days=3,
        write=False,
    )

    assert out["status"] == "ok"
    assert captured.get("initial_account_snapshot") is None
    inputs = _require_mapping(out["inputs"])
    assert inputs.get("initial_account_snapshot_loaded") is None


def test_generate_paper_trading_last_report_ignores_suspicious_zero_initial_account_snapshot(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.trading.trading_plan_offline_evaluation_service as svc
    from config import unified_config_v2 as cfg_mod
    from zinfra.utils import offline_mode as offline_mode_mod

    monkeypatch.chdir(tmp_path)

    plan_root = tmp_path / "sandbox" / "paper_replay_plans"
    _write_json(
        plan_root / "2025-01-02" / "trading_plan_default.json",
        _official_orders_payload(symbol="AAA", side="buy", quantity=100, price=10.0),
    )
    _write_json(
        plan_root / "2025-01-03" / "trading_plan_default.json",
        {"trading_plan": {"orders": []}, "signals": [{"symbol": "AAA", "target_position": 0.0}]},
    )

    monkeypatch.setattr(svc, "_list_plan_days", lambda _root: [date(2025, 1, 2), date(2025, 1, 3)])
    monkeypatch.setattr(svc, "get_calendar_service", lambda: _DummyCalendarService(["2025-01-02", "2025-01-03"]))
    monkeypatch.setattr(
        svc,
        "_resolve_cost_model_for_report",
        lambda **_kw: SimpleNamespace(commission=0.0001, slippage=0.0002, source="test"),
    )
    monkeypatch.setattr(cfg_mod, "get_backtest_config", lambda: SimpleNamespace(initial_capital=100000.0))
    monkeypatch.setattr(svc, "UnifiedTrainingEvaluator", lambda: object())
    monkeypatch.setattr(
        svc,
        "_plan_path_for",
        lambda **kw: Path(kw["plan_root"]) / kw["as_of"].isoformat() / "trading_plan_default.json",
    )
    monkeypatch.setattr(
        svc,
        "_try_read_json_dict",
        lambda p: json.loads(Path(p).read_text(encoding="utf-8")) if Path(p).exists() else None,
    )
    monkeypatch.setattr(svc, "compute_basic_metrics", lambda _res: {"success": True, "final_value": 100000.0})
    monkeypatch.setattr(svc, "_compute_periodic_return_summaries_from_portfolio_history", lambda _ph: {"facts_only": True})
    monkeypatch.setattr(svc, "_extract_execution_diagnostics", lambda **_kw: {"facts_only": True, "hints": []})
    monkeypatch.setattr(svc, "_build_plan_fs_diagnostics", lambda **_kw: {"facts_only": True, "counts": {}})
    monkeypatch.setattr(svc, "_build_trader_plan_export_history_diagnostics", lambda **_kw: {"facts_only": True})
    monkeypatch.setattr(svc, "_load_account_epoch", lambda: {"initial_capital": 100000.0})
    monkeypatch.setattr(offline_mode_mod, "enforce_offline_env", _noop_offline_env)
    captured: dict[str, object] = {}

    class _DummyResult:
        portfolio_history = [
            {"date": "2025-01-02", "portfolio_value": 100000.0, "cash": 100000.0, "positions": {}},
            {"date": "2025-01-03", "portfolio_value": 100000.0, "cash": 100000.0, "positions": {}},
        ]
        trade_history: list[dict[str, object]] = []
        metadata = {"engine_facts": {"order_history": [], "daily_returns": [0.0, 0.0]}}

    def _fake_run_backtest_via_unified(*_args: object, config: object, **_kwargs: object) -> _DummyResult:
        esc = _require_mapping(getattr(config, "evaluator_specific_config", {}))
        captured["initial_account_snapshot"] = esc.get("initial_account_snapshot")
        return _DummyResult()

    monkeypatch.setattr(svc, "_run_backtest_via_unified", _fake_run_backtest_via_unified)

    out = generate_paper_trading_last_report(
        plan_root=str(plan_root),
        trader_type="default",
        window_end="2025-01-03",
        horizon=2,
        retention_days=3,
        initial_account_snapshot={
            "as_of_date": "2025-01-02",
            "status": "ok",
            "cash": 0.0,
            "current_portfolio_value": 0.0,
            "positions": {},
            "evidence": {"seat_holdings_symbols": ["AAA"]},
        },
        write=False,
    )

    assert out["status"] == "ok"
    assert captured.get("initial_account_snapshot") is None
    inputs = _require_mapping(out["inputs"])
    assert inputs.get("initial_account_snapshot_ignored") is True
    assert inputs.get("initial_account_snapshot_ignored_reason") == (
        "zero_seed_conflicts_with_seat_holdings_evidence"
    )


def test_generate_paper_trading_last_report_official_team_replay_forbids_external_initial_snapshot(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.trading.trading_plan_offline_evaluation_service as svc
    from config import unified_config_v2 as cfg_mod
    from zinfra.utils import offline_mode as offline_mode_mod

    monkeypatch.chdir(tmp_path)

    plan_root = tmp_path / "reports" / "trader_plans"
    _write_json(
        plan_root / "2025-01-02" / "trading_plan_default.json",
        _official_orders_payload(symbol="AAA", side="buy", quantity=100, price=10.0),
    )
    _write_json(
        plan_root / "2025-01-03" / "trading_plan_default.json",
        {"trading_plan": {"orders": []}, "signals": [{"symbol": "AAA", "target_position": 0.0}]},
    )

    monkeypatch.setattr(svc, "_list_plan_days", lambda _root: [date(2025, 1, 2), date(2025, 1, 3)])
    monkeypatch.setattr(svc, "get_calendar_service", lambda: _DummyCalendarService(["2025-01-02", "2025-01-03"]))
    monkeypatch.setattr(
        svc,
        "_resolve_cost_model_for_report",
        lambda **_kw: SimpleNamespace(commission=0.0001, slippage=0.0002, source="test"),
    )
    monkeypatch.setattr(cfg_mod, "get_backtest_config", lambda: SimpleNamespace(initial_capital=100000.0))
    monkeypatch.setattr(svc, "UnifiedTrainingEvaluator", lambda: object())
    monkeypatch.setattr(svc, "_build_official_order_based_paper_replay", _fake_official_order_replay)
    monkeypatch.setattr(
        svc,
        "_plan_path_for",
        lambda **kw: Path(kw["plan_root"]) / kw["as_of"].isoformat() / "trading_plan_default.json",
    )
    monkeypatch.setattr(
        svc,
        "_try_read_json_dict",
        lambda p: json.loads(Path(p).read_text(encoding="utf-8")) if Path(p).exists() else None,
    )
    monkeypatch.setattr(svc, "compute_basic_metrics", lambda _res: {"success": True, "final_value": 100000.0})
    monkeypatch.setattr(svc, "_compute_periodic_return_summaries_from_portfolio_history", lambda _ph: {"facts_only": True})
    monkeypatch.setattr(svc, "_extract_execution_diagnostics", lambda **_kw: {"facts_only": True, "hints": []})
    monkeypatch.setattr(svc, "_build_plan_fs_diagnostics", lambda **_kw: {"facts_only": True, "counts": {}})
    monkeypatch.setattr(svc, "_build_trader_plan_export_history_diagnostics", lambda **_kw: {"facts_only": True})
    monkeypatch.setattr(offline_mode_mod, "enforce_offline_env", _noop_offline_env)

    out = generate_paper_trading_last_report(
        plan_root=str(plan_root),
        trader_type="default",
        window_end="2025-01-03",
        horizon=2,
        retention_days=3,
        initial_account_snapshot={
            "as_of_date": "2025-01-02",
            "status": "ok",
            "cash": 60000.0,
            "current_portfolio_value": 70000.0,
            "positions": {"AAA": {"shares": 1000.0, "cost_price": 10.0}},
        },
        write=False,
    )

    result = _require_mapping(out["result"])
    inputs = _require_mapping(out["inputs"])
    assert result["replay_mode"] == "official_order_based_v1"
    assert inputs.get("initial_account_snapshot_ignored") is True
    assert inputs.get("initial_account_snapshot_ignored_reason") == (
        "official_team_paper_replay_forbids_external_initial_snapshot"
    )


def test_generate_paper_trading_last_report_forwards_market_data_min_bars(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.trading.trading_plan_offline_evaluation_service as svc
    from config import unified_config_v2 as cfg_mod
    from zinfra.utils import offline_mode as offline_mode_mod

    monkeypatch.chdir(tmp_path)

    plan_root = tmp_path / "sandbox" / "paper_replay_plans"
    _write_json(
        plan_root / "2025-01-02" / "trading_plan_default.json",
        {"signals": [{"symbol": "AAA", "target_position": 0.5}, {"symbol": "BBB", "target_position": 0.5}]},
    )
    _write_json(
        plan_root / "2025-01-03" / "trading_plan_default.json",
        {"signals": [{"symbol": "AAA", "target_position": 0.0}, {"symbol": "BBB", "target_position": 0.0}]},
    )

    monkeypatch.setattr(svc, "_list_plan_days", lambda _root: [date(2025, 1, 2), date(2025, 1, 3)])
    monkeypatch.setattr(svc, "get_calendar_service", lambda: _DummyCalendarService(["2025-01-02", "2025-01-03"]))
    monkeypatch.setattr(
        svc,
        "_resolve_cost_model_for_report",
        lambda **_kw: SimpleNamespace(commission=0.0001, slippage=0.0002, source="test"),
    )
    monkeypatch.setattr(cfg_mod, "get_backtest_config", lambda: SimpleNamespace(initial_capital=100000.0))
    monkeypatch.setattr(svc, "UnifiedTrainingEvaluator", lambda: object())
    monkeypatch.setattr(
        svc,
        "_plan_path_for",
        lambda **kw: Path(kw["plan_root"]) / kw["as_of"].isoformat() / "trading_plan_default.json",
    )
    monkeypatch.setattr(
        svc,
        "_try_read_json_dict",
        lambda p: json.loads(Path(p).read_text(encoding="utf-8")) if Path(p).exists() else None,
    )
    monkeypatch.setattr(svc, "compute_basic_metrics", lambda _res: {"success": True, "final_value": 100500.0})
    monkeypatch.setattr(svc, "_compute_periodic_return_summaries_from_portfolio_history", lambda _ph: {"facts_only": True})
    monkeypatch.setattr(svc, "_extract_execution_diagnostics", lambda **_kw: {"facts_only": True, "hints": []})
    monkeypatch.setattr(svc, "_build_plan_fs_diagnostics", lambda **_kw: {"facts_only": True, "counts": {}})
    monkeypatch.setattr(svc, "_build_trader_plan_export_history_diagnostics", lambda **_kw: {"facts_only": True})
    monkeypatch.setattr(offline_mode_mod, "enforce_offline_env", _noop_offline_env)

    captured: dict[str, object] = {}

    class _DummyResult:
        portfolio_history = [
            {"date": "2025-01-02", "portfolio_value": 100000.0, "cash": 100000.0, "positions": {}},
            {"date": "2025-01-03", "portfolio_value": 100500.0, "cash": 100500.0, "positions": {}},
        ]
        trade_history: list[dict[str, object]] = []
        metadata = {"engine_facts": {"order_history": [], "daily_returns": [0.0, 0.005]}}

    def _fake_run_backtest_via_unified(*_args: object, config: object, **_kwargs: object) -> _DummyResult:
        esc = _require_mapping(getattr(config, "evaluator_specific_config", {}))
        captured["market_data_min_bars"] = esc.get("market_data_min_bars")
        return _DummyResult()

    monkeypatch.setattr(svc, "_run_backtest_via_unified", _fake_run_backtest_via_unified)

    out = generate_paper_trading_last_report(
        plan_root=str(plan_root),
        trader_type="default",
        window_end="2025-01-03",
        horizon=2,
        retention_days=3,
        market_data_min_bars=2,
        write=False,
    )

    assert captured.get("market_data_min_bars") == 2
    inputs = _require_mapping(out["inputs"])
    assert inputs["market_data_min_bars"] == 2


def test_generate_paper_trading_last_report_uses_available_plan_days_without_rescanning(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.trading.trading_plan_offline_evaluation_service as svc
    from config import unified_config_v2 as cfg_mod
    from zinfra.utils import offline_mode as offline_mode_mod

    monkeypatch.chdir(tmp_path)

    plan_root = tmp_path / "sandbox" / "paper_replay_plans"
    _write_json(
        plan_root / "2025-01-02" / "trading_plan_default.json",
        {"signals": [{"symbol": "AAA", "target_position": 1.0}]},
    )
    _write_json(
        plan_root / "2025-01-03" / "trading_plan_default.json",
        {"signals": [{"symbol": "AAA", "target_position": 0.0}]},
    )

    def _fail_list_plan_days(_root: object) -> NoReturn:
        raise AssertionError("should_not_rescan_plan_root_when_available_plan_days_is_provided")

    monkeypatch.setattr(svc, "_list_plan_days", _fail_list_plan_days)
    monkeypatch.setattr(svc, "get_calendar_service", lambda: _DummyCalendarService(["2025-01-02", "2025-01-03"]))
    monkeypatch.setattr(
        svc,
        "_resolve_cost_model_for_report",
        lambda **_kw: SimpleNamespace(commission=0.0001, slippage=0.0002, source="test"),
    )
    monkeypatch.setattr(cfg_mod, "get_backtest_config", lambda: SimpleNamespace(initial_capital=100000.0))
    monkeypatch.setattr(svc, "UnifiedTrainingEvaluator", lambda: object())
    monkeypatch.setattr(
        svc,
        "_plan_path_for",
        lambda **kw: Path(kw["plan_root"]) / kw["as_of"].isoformat() / "trading_plan_default.json",
    )
    monkeypatch.setattr(
        svc,
        "_try_read_json_dict",
        lambda p: json.loads(Path(p).read_text(encoding="utf-8")) if Path(p).exists() else None,
    )
    monkeypatch.setattr(svc, "compute_basic_metrics", lambda _res: {"success": True, "final_value": 100500.0})
    monkeypatch.setattr(svc, "_compute_periodic_return_summaries_from_portfolio_history", lambda _ph: {"facts_only": True})
    monkeypatch.setattr(svc, "_extract_execution_diagnostics", lambda **_kw: {"facts_only": True, "hints": []})
    monkeypatch.setattr(svc, "_build_plan_fs_diagnostics", lambda **_kw: {"facts_only": True, "counts": {}})
    monkeypatch.setattr(svc, "_build_trader_plan_export_history_diagnostics", lambda **_kw: {"facts_only": True})
    monkeypatch.setattr(offline_mode_mod, "enforce_offline_env", _noop_offline_env)

    class _DummyResult:
        portfolio_history = [
            {"date": "2025-01-02", "portfolio_value": 100000.0, "cash": 100000.0, "positions": {}},
            {"date": "2025-01-03", "portfolio_value": 100500.0, "cash": 100500.0, "positions": {}},
        ]
        trade_history: list[dict[str, object]] = []
        metadata = {"engine_facts": {"order_history": [], "daily_returns": [0.0, 0.005]}}

    monkeypatch.setattr(svc, "_run_backtest_via_unified", lambda *_args, **_kwargs: _DummyResult())

    out = generate_paper_trading_last_report(
        plan_root=str(plan_root),
        trader_type="default",
        window_end="2025-01-03",
        horizon=2,
        retention_days=3,
        available_plan_days=["2025-01-02", "2025-01-03"],
        write=False,
    )

    assert out["status"] == "ok"
    inputs = _require_mapping(out["inputs"])
    assert str(inputs["plan_root"]).endswith("sandbox/paper_replay_plans")


def test_generate_paper_trading_last_report_long_horizon_uses_plan_window_for_calendar_start(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.trading.trading_plan_offline_evaluation_service as svc
    from config import unified_config_v2 as cfg_mod
    from zinfra.utils import offline_mode as offline_mode_mod

    monkeypatch.chdir(tmp_path)

    first_day = date(2024, 6, 3)
    trading_days = [(first_day + timedelta(days=i)).isoformat() for i in range(484)]
    plan_days = [date.fromisoformat(day) for day in trading_days]
    plan_day_set = set(trading_days)

    class _CapturingCalendarService(_DummyCalendarService):
        def __init__(self, trading_days: list[str]) -> None:
            super().__init__(trading_days)
            self.calls: list[tuple[str, str]] = []

        def get_trading_days(self, start_date: str, end_date: str) -> _DummyCalendarResult:
            self.calls.append((str(start_date), str(end_date)))
            filtered = [day for day in self._trading_days if str(start_date) <= day <= str(end_date)]
            return _DummyCalendarResult(filtered)

    cal = _CapturingCalendarService(trading_days)
    monkeypatch.setattr(svc, "_list_plan_days", lambda _root: list(plan_days))
    monkeypatch.setattr(svc, "get_calendar_service", lambda: cal)
    monkeypatch.setattr(
        svc,
        "_resolve_cost_model_for_report",
        lambda **_kw: SimpleNamespace(commission=0.0001, slippage=0.0002, source="test"),
    )
    monkeypatch.setattr(cfg_mod, "get_backtest_config", lambda: SimpleNamespace(initial_capital=100000.0))
    monkeypatch.setattr(svc, "UnifiedTrainingEvaluator", lambda: object())
    monkeypatch.setattr(svc, "_build_official_order_based_paper_replay", _fake_official_order_replay)
    monkeypatch.setattr(
        svc,
        "_plan_path_for",
        lambda **kw: Path(kw["plan_root"]) / kw["as_of"].isoformat() / "trading_plan_default.json",
    )
    monkeypatch.setattr(
        svc,
        "_try_read_json_dict",
        lambda p: _official_orders_payload(symbol="AAA", side="buy", quantity=100, price=10.0)
        if Path(p).parent.name in plan_day_set
        else None,
    )
    monkeypatch.setattr(svc, "compute_basic_metrics", lambda _res: {"success": True, "final_value": 101000.0})
    monkeypatch.setattr(svc, "_compute_periodic_return_summaries_from_portfolio_history", lambda _ph: {"facts_only": True})
    monkeypatch.setattr(svc, "_extract_execution_diagnostics", lambda **_kw: {"facts_only": True, "hints": []})
    monkeypatch.setattr(svc, "_build_plan_fs_diagnostics", lambda **_kw: {"facts_only": True, "counts": {}})
    monkeypatch.setattr(svc, "_build_trader_plan_export_history_diagnostics", lambda **_kw: {"facts_only": True})
    monkeypatch.setattr(offline_mode_mod, "enforce_offline_env", _noop_offline_env)

    out = generate_paper_trading_last_report(
        plan_root=str(tmp_path / "reports" / "trader_plans"),
        trader_type="default",
        window_end=trading_days[-1],
        horizon=484,
        retention_days=3,
        apply_epoch_reset=False,
        write=False,
    )

    assert cal.calls == [(trading_days[0], trading_days[-1])]
    inputs = _require_mapping(out["inputs"])
    result = _require_mapping(out["result"])
    assert inputs["calendar_start_guess_source"] == "plan_window_start"
    assert out["window_start"] == trading_days[0]
    assert inputs["window_mode"] == "calendar_trading_days"
    assert result["replay_mode"] == "official_order_based_v1"


def test_generate_paper_trading_last_report_lightweight_skips_heavy_diagnostics(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.trading.trading_plan_offline_evaluation_service as svc
    from config import unified_config_v2 as cfg_mod
    from zinfra.utils import offline_mode as offline_mode_mod

    monkeypatch.chdir(tmp_path)

    plan_root = tmp_path / "reports" / "trader_plans"
    _write_json(
        plan_root / "2025-01-02" / "trading_plan_final.json",
        _official_orders_payload(symbol="AAA", side="buy", quantity=100, price=10.0),
    )
    _write_json(
        plan_root / "2025-01-03" / "trading_plan_final.json",
        {"trading_plan": {"orders": []}, "signals": [{"symbol": "AAA", "target_position": 0.0}]},
    )

    monkeypatch.setattr(svc, "_list_plan_days", lambda _root: [date(2025, 1, 2), date(2025, 1, 3)])
    monkeypatch.setattr(svc, "get_calendar_service", lambda: _DummyCalendarService(["2025-01-02", "2025-01-03"]))
    monkeypatch.setattr(
        svc,
        "_resolve_cost_model_for_report",
        lambda **_kw: SimpleNamespace(commission=0.0001, slippage=0.0002, source="test"),
    )
    monkeypatch.setattr(cfg_mod, "get_backtest_config", lambda: SimpleNamespace(initial_capital=100000.0))
    monkeypatch.setattr(svc, "UnifiedTrainingEvaluator", lambda: object())
    monkeypatch.setattr(svc, "_build_official_order_based_paper_replay", _fake_official_order_replay)
    monkeypatch.setattr(
        svc,
        "_plan_path_for",
        lambda **kw: Path(kw["plan_root"]) / kw["as_of"].isoformat() / "trading_plan_final.json",
    )
    monkeypatch.setattr(
        svc,
        "_try_read_json_dict",
        lambda p: json.loads(Path(p).read_text(encoding="utf-8")) if Path(p).exists() else None,
    )
    monkeypatch.setattr(svc, "compute_basic_metrics", lambda _res: {"success": True, "final_value": 101500.0})
    monkeypatch.setattr(
        svc,
        "_extract_execution_diagnostics",
        lambda **_kw: {
            "cash_utilization": {"avg_invested_ratio": 0.5, "avg_cash_ratio": 0.5},
            "hints": [],
        },
    )
    monkeypatch.setattr(offline_mode_mod, "enforce_offline_env", _noop_offline_env)
    monkeypatch.setattr(
        svc,
        "_build_plan_fs_diagnostics",
        lambda **_kw: (_ for _ in ()).throw(AssertionError("fs diagnostics should be skipped in lightweight mode")),
    )
    monkeypatch.setattr(
        svc,
        "_build_trader_plan_export_history_diagnostics",
        lambda **_kw: (_ for _ in ()).throw(AssertionError("history diagnostics should be skipped in lightweight mode")),
    )
    out = generate_paper_trading_last_report(
        plan_root=str(plan_root),
        trader_type="default",
        window_end="2025-01-03",
        horizon=2,
        retention_days=3,
        lightweight=True,
        write=False,
    )

    assert out["status"] == "ok"
    result = _require_mapping(out["result"])
    execution_diagnostics = _require_mapping(result["execution_diagnostics"])
    cash_utilization = _require_mapping(execution_diagnostics["cash_utilization"])
    assert result["replay_mode"] == "official_order_based_v1"
    assert cash_utilization["avg_invested_ratio"] == 0.5
    assert "metrics_periodic" not in result
    assert out.get("accounting") is None
