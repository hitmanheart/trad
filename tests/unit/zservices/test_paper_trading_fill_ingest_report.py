"""
文件路径：tests/unit/zservices/test_paper_trading_fill_ingest_report.py
文件名：test_paper_trading_fill_ingest_report.py
文件职责：验证 paper trading 报告始终只读，不会把回放成交写入正式账户账本。
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import NoReturn

import pytest


@pytest.fixture(autouse=True)
def _paper_report_market_data(monkeypatch: pytest.MonkeyPatch) -> None:
    import pandas as pd

    import zservices.trading.trading_plan_offline_evaluation_service as report_service

    class _DataManager:
        def get_stock_data(self, symbol: str, *args: object, **kwargs: object) -> pd.DataFrame:
            _ = symbol, args, kwargs
            return pd.DataFrame(
                {
                    "open": [10.0],
                    "high": [10.5],
                    "low": [9.5],
                    "close": [10.0],
                    "volume": [100000.0],
                    "pre_close": [10.0],
                },
                index=pd.to_datetime(["2025-01-03"]),
            )

    monkeypatch.setattr(
        "zservices.trading.named_seat_order_execution.get_local_unified_data_manager",
        lambda: _DataManager(),
    )
    monkeypatch.setattr(
        "zservices.trading.named_seat_order_execution.load_stk_limit_snapshot",
        lambda _day: {},
    )
    monkeypatch.setattr(
        "zservices.trading.named_seat_order_execution.load_suspend_snapshot",
        lambda _day: set(),
    )
    # Official replay values held positions at each evaluation day.  Keep the
    # fixture explicit so tests exercise the production completeness check.
    monkeypatch.setattr(
        report_service,
        "_load_close_price_map_for_symbol",
        lambda **_kwargs: {
            "2025-01-02": 10.0,
            "2025-01-03": 10.0,
        },
    )

from zservices.accounting.account_ledger import AccountLedger, AccountLedgerPaths
from zservices.trading.trading_plan_offline_evaluation_service import generate_paper_trading_last_report


def _dict_value(payload: object, key: str) -> dict[str, object]:
    if not isinstance(payload, dict):
        return {}
    value = payload.get(key)
    if not isinstance(value, dict):
        return {}
    if not all(isinstance(item_key, str) for item_key in value):
        return {}
    return value


def _dict_rows(value: object) -> list[dict[str, object]]:
    assert isinstance(value, list)
    return [_dict_value({"row": row}, "row") for row in value]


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


class _DummyResult:
    def __init__(self) -> None:
        self.start_date = "2025-01-02"
        self.end_date = "2025-01-03"
        self.portfolio_history = [
            {
                "date": "2025-01-03",
                "cash": 98999.88,
                "portfolio_value": 99999.88,
                "positions": {"AAA": 100.0},
            }
        ]
        self.trade_history = [
            {
                "asset_id": "AAA",
                "executed_quantity": 100.0,
                "executed_price": 10.0,
                "execution_time": "2025-01-02T09:30:00",
                "fees": 0.12,
                "action": "buy",
            }
        ]
        self.metadata = {
            "engine_facts": {
                "order_history": [
                    {
                        "asset_id": "AAA",
                        "status": "FILLED",
                        "side": "buy",
                        "executed_quantity": 100.0,
                        "executed_price": 10.0,
                        "fee": 0.12,
                        "timestamp": "2025-01-02T09:30:00",
                        "tags": {},
                    }
                ],
                "daily_returns": [0.0],
                "start_date": "2025-01-02",
                "end_date": "2025-01-03",
            }
        }


@contextmanager
def _noop_offline_env(reason: str, enabled: bool = True) -> Iterator[None]:
    _ = (reason, enabled)
    yield


def test_generate_paper_trading_last_report_skips_account_ledger_write_by_default(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.trading.trading_plan_offline_evaluation_service as svc
    from config import unified_config_v2 as cfg_mod
    from zinfra.utils import offline_mode as offline_mode_mod

    monkeypatch.chdir(tmp_path)

    plan_root = tmp_path / "reports" / "trader_plans"
    (plan_root / "2025-01-02").mkdir(parents=True, exist_ok=True)
    (plan_root / "2025-01-03").mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(svc, "_list_plan_days", lambda _root: [date(2025, 1, 2), date(2025, 1, 3)])
    monkeypatch.setattr(svc, "get_calendar_service", lambda: _DummyCalendarService(["2025-01-02", "2025-01-03"]))
    monkeypatch.setattr(
        svc,
        "_resolve_cost_model_for_report",
        lambda **_kw: SimpleNamespace(commission=0.0001, slippage=0.0002, source="test"),
    )
    monkeypatch.setattr(cfg_mod, "get_backtest_config", lambda: SimpleNamespace(initial_capital=100000.0))
    monkeypatch.setattr(svc, "UnifiedTrainingEvaluator", lambda: object())
    monkeypatch.setattr(svc, "_plan_path_for", lambda **kw: Path(kw["plan_root"]) / kw["as_of"].isoformat() / "trading_plan_final.json")
    monkeypatch.setattr(
        svc,
        "_try_read_json_dict",
        lambda _p: {
            "trading_plan": {
                "orders": [
                    {
                        "symbol": "AAA",
                        "action": "buy",
                        "quantity": 100,
                        "price": 10.0,
                        "transaction_cost_estimate": 0.12,
                        "owner_trader": "stable",
                        "seat_id": "stable",
                        "policy_scope": "seat",
                    }
                ]
            },
            "signals": [
                {
                    "symbol": "AAA",
                    "target_position": 0.1,
                    "owner_trader": "stable",
                    "seat_id": "stable",
                }
            ]
        },
    )
    monkeypatch.setattr(svc, "_filter_universe_for_calendar_alignment", lambda **_kw: (["AAA"], []))
    monkeypatch.setattr(svc, "_run_backtest_via_unified", lambda *args, **kwargs: _DummyResult())
    monkeypatch.setattr(svc, "compute_basic_metrics", lambda _res: {"success": True})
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
        write=True,
    )

    accounting = _dict_value(out, "accounting")
    ingest = _dict_value(accounting, "paper_fill_ingest")
    assert ingest.get("status") == "skipped"
    assert ingest.get("reason") == "paper_report_is_read_only"
    source = _dict_value(accounting, "paper_fill_source")
    assert source.get("source_scope") == "evidence_only_plan"
    assert source.get("account_ledger_write") is False

    ledger = AccountLedger(paths=AccountLedgerPaths(base_dir=tmp_path / "runtime_data" / "accounting"))
    assert ledger.load_events() == []


def test_generate_paper_trading_last_report_never_writes_formal_account_ledger(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.trading.trading_plan_offline_evaluation_service as svc
    from config import unified_config_v2 as cfg_mod
    from zinfra.utils import offline_mode as offline_mode_mod

    monkeypatch.chdir(tmp_path)

    plan_root = tmp_path / "reports" / "trader_plans"
    (plan_root / "2025-01-02").mkdir(parents=True, exist_ok=True)
    (plan_root / "2025-01-03").mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(svc, "_list_plan_days", lambda _root: [date(2025, 1, 2), date(2025, 1, 3)])
    monkeypatch.setattr(svc, "get_calendar_service", lambda: _DummyCalendarService(["2025-01-02", "2025-01-03"]))
    monkeypatch.setattr(
        svc,
        "_resolve_cost_model_for_report",
        lambda **_kw: SimpleNamespace(commission=0.0001, slippage=0.0002, source="test"),
    )
    monkeypatch.setattr(cfg_mod, "get_backtest_config", lambda: SimpleNamespace(initial_capital=100000.0))
    monkeypatch.setattr(svc, "UnifiedTrainingEvaluator", lambda: object())
    monkeypatch.setattr(svc, "_plan_path_for", lambda **kw: Path(kw["plan_root"]) / kw["as_of"].isoformat() / "trading_plan_default.json")
    monkeypatch.setattr(
        svc,
        "_try_read_json_dict",
        lambda _p: {
            "trading_plan": {
                "orders": [
                    {
                        "symbol": "AAA",
                        "action": "buy",
                        "quantity": 100,
                        "price": 10.0,
                        "transaction_cost_estimate": 0.12,
                        "owner_trader": "stable",
                        "seat_id": "stable",
                        "policy_scope": "seat",
                    }
                ]
            },
            "signals": [
                {
                    "symbol": "AAA",
                    "target_position": 0.1,
                    "owner_trader": "stable",
                    "seat_id": "stable",
                }
            ]
        },
    )
    monkeypatch.setattr(svc, "_filter_universe_for_calendar_alignment", lambda **_kw: (["AAA"], []))
    monkeypatch.setattr(svc, "_run_backtest_via_unified", lambda *args, **kwargs: _DummyResult())
    monkeypatch.setattr(svc, "compute_basic_metrics", lambda _res: {"success": True})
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
        write=True,
    )

    accounting = _dict_value(out, "accounting")
    ingest = _dict_value(accounting, "paper_fill_ingest")
    assert ingest.get("status") == "skipped"
    assert ingest.get("reason") == "paper_report_is_read_only"
    source = _dict_value(accounting, "paper_fill_source")
    assert source.get("account_ledger_write") is False

    ledger = AccountLedger(paths=AccountLedgerPaths(base_dir=tmp_path / "runtime_data" / "accounting"))
    events = ledger.load_events()
    assert events == []


def test_generate_paper_trading_last_report_official_replay_ingest_uses_replay_trade_history(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.trading.trading_plan_offline_evaluation_service as svc
    from config import unified_config_v2 as cfg_mod
    from zinfra.utils import offline_mode as offline_mode_mod

    monkeypatch.chdir(tmp_path)

    plan_root = tmp_path / "reports" / "trader_plans"
    (plan_root / "2025-01-02").mkdir(parents=True, exist_ok=True)
    (plan_root / "2025-01-03").mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(svc, "_list_plan_days", lambda _root: [date(2025, 1, 2), date(2025, 1, 3)])
    monkeypatch.setattr(svc, "get_calendar_service", lambda: _DummyCalendarService(["2025-01-02", "2025-01-03"]))
    monkeypatch.setattr(
        svc,
        "_resolve_cost_model_for_report",
        lambda **_kw: SimpleNamespace(commission=0.0001, slippage=0.0002, source="test"),
    )
    monkeypatch.setattr(cfg_mod, "get_backtest_config", lambda: SimpleNamespace(initial_capital=100000.0))
    monkeypatch.setattr(svc, "UnifiedTrainingEvaluator", lambda: object())
    monkeypatch.setattr(svc, "_plan_path_for", lambda **kw: Path(kw["plan_root"]) / kw["as_of"].isoformat() / "trading_plan_final.json")

    def _fake_read(_p: Path) -> dict[str, object]:
        name = Path(_p).parent.name
        if name == "2025-01-02":
            return {
                "trading_plan": {
                    "orders": [
                        {
                            "symbol": "AAA",
                            "action": "buy",
                            "quantity": 100,
                            "price": 10.0,
                            "transaction_cost_estimate": 0.12,
                            "owner_trader": "stable",
                            "seat_id": "stable",
                            "policy_scope": "seat",
                        }
                    ]
                },
                "signals": [
                    {
                        "symbol": "AAA",
                        "target_position": 0.5,
                        "owner_trader": "stable",
                        "seat_id": "stable",
                        "policy_scope": "seat",
                    },
                    {
                        "symbol": "BBB",
                        "target_position": 0.5,
                        "owner_trader": "stable",
                        "seat_id": "stable",
                        "policy_scope": "seat",
                    },
                ],
            }
        return {"trading_plan": {"orders": []}, "signals": []}

    monkeypatch.setattr(svc, "_try_read_json_dict", _fake_read)
    monkeypatch.setattr(svc, "_filter_universe_for_calendar_alignment", lambda **_kw: (["AAA", "BBB"], []))
    monkeypatch.setattr(svc, "compute_basic_metrics", lambda _res: {"success": True})
    monkeypatch.setattr(svc, "_compute_periodic_return_summaries_from_portfolio_history", lambda _ph: {"facts_only": True})
    monkeypatch.setattr(svc, "_extract_execution_diagnostics", lambda **_kw: {"facts_only": True, "hints": []})
    monkeypatch.setattr(svc, "_build_plan_fs_diagnostics", lambda **_kw: {"facts_only": True, "counts": {}})
    monkeypatch.setattr(svc, "_build_trader_plan_export_history_diagnostics", lambda **_kw: {"facts_only": True})
    monkeypatch.setattr(offline_mode_mod, "enforce_offline_env", _noop_offline_env)

    class _DummyResult:
        def __init__(self) -> None:
            self.start_date = "2025-01-02"
            self.end_date = "2025-01-03"
            self.portfolio_history = [
                {
                    "date": "2025-01-03",
                    "cash": 50000.0,
                    "portfolio_value": 100000.0,
                    "positions": {"AAA": 500.0, "BBB": 500.0},
                }
            ]
            self.trade_history = [
                {
                    "asset_id": "AAA",
                    "executed_quantity": 500.0,
                    "executed_price": 10.0,
                    "execution_time": "2025-01-03T09:30:00",
                    "fees": 0.5,
                    "action": "buy",
                },
                {
                    "asset_id": "BBB",
                    "executed_quantity": 500.0,
                    "executed_price": 10.0,
                    "execution_time": "2025-01-03T09:30:00",
                    "fees": 0.5,
                    "action": "buy",
                },
            ]
            self.metadata = {"engine_facts": {"order_history": [], "daily_returns": [0.0]}}

    monkeypatch.setattr(svc, "_run_backtest_via_unified", lambda *args, **kwargs: _DummyResult())

    out = generate_paper_trading_last_report(
        plan_root=str(plan_root),
        trader_type="default",
        window_end="2025-01-03",
        horizon=2,
        retention_days=3,
        write=True,
    )

    accounting = _dict_value(out, "accounting")
    ingest = _dict_value(accounting, "paper_fill_ingest")
    assert ingest.get("status") == "skipped"
    assert ingest.get("reason") == "paper_report_is_read_only"
    ledger = AccountLedger(paths=AccountLedgerPaths(base_dir=tmp_path / "runtime_data" / "accounting"))
    events = ledger.load_events()
    assert events == []


def test_generate_paper_trading_last_report_official_replay_ingest_respects_executed_sell_quantity(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.trading.trading_plan_offline_evaluation_service as svc
    from config import unified_config_v2 as cfg_mod
    from zinfra.utils import offline_mode as offline_mode_mod

    monkeypatch.chdir(tmp_path)

    plan_root = tmp_path / "reports" / "trader_plans"
    (plan_root / "2025-01-02").mkdir(parents=True, exist_ok=True)
    (plan_root / "2025-01-03").mkdir(parents=True, exist_ok=True)
    (tmp_path / "runtime_data" / "accounting").mkdir(parents=True, exist_ok=True)
    (tmp_path / "runtime_data" / "accounting" / "account_epoch.json").write_text(
        '{"schema_version":1,"epoch_id":"epoch_demo","reset_at":"2025-01-02","initial_capital":200000.0}',
        encoding="utf-8",
    )

    monkeypatch.setattr(svc, "_list_plan_days", lambda _root: [date(2025, 1, 2), date(2025, 1, 3)])
    monkeypatch.setattr(svc, "get_calendar_service", lambda: _DummyCalendarService(["2025-01-02", "2025-01-03"]))
    monkeypatch.setattr(
        svc,
        "_resolve_cost_model_for_report",
        lambda **_kw: SimpleNamespace(commission=0.0001, slippage=0.0002, source="test"),
    )
    monkeypatch.setattr(cfg_mod, "get_backtest_config", lambda: SimpleNamespace(initial_capital=200000.0))
    monkeypatch.setattr(svc, "UnifiedTrainingEvaluator", lambda: object())
    monkeypatch.setattr(
        svc,
        "_plan_path_for",
        lambda **kw: Path(kw["plan_root"]) / kw["as_of"].isoformat() / "trading_plan_final.json",
    )

    def _fake_read(_p: Path) -> dict[str, object]:
        name = Path(_p).parent.name
        if name == "2025-01-02":
            return {
                "trading_plan": {
                    "orders": [
                        {
                            "symbol": "AAA",
                            "action": "buy",
                            "quantity": 100,
                            "price": 10.0,
                            "transaction_cost_estimate": 0.12,
                            "owner_trader": "stable",
                            "seat_id": "stable",
                            "policy_scope": "seat",
                        }
                    ]
                },
                "signals": [{"symbol": "AAA", "target_position": 0.1, "owner_trader": "stable", "seat_id": "stable"}],
            }
        return {
            "trading_plan": {
                "orders": [
                    {
                        "symbol": "AAA",
                        "action": "sell",
                        "quantity": 500,
                        "price": 11.0,
                        "transaction_cost_estimate": 0.55,
                        "owner_trader": "stable",
                        "seat_id": "stable",
                        "policy_scope": "seat",
                    }
                ]
            },
            "signals": [{"symbol": "AAA", "target_position": 0.0, "owner_trader": "stable", "seat_id": "stable"}],
        }

    monkeypatch.setattr(svc, "_try_read_json_dict", _fake_read)
    monkeypatch.setattr(svc, "_filter_universe_for_calendar_alignment", lambda **_kw: (["AAA"], []))
    monkeypatch.setattr(svc, "compute_basic_metrics", lambda _res: {"success": True})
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
        write=True,
    )

    accounting = _dict_value(out, "accounting")
    ingest = _dict_value(accounting, "paper_fill_ingest")
    assert ingest.get("status") == "skipped"
    assert ingest.get("reason") == "paper_report_is_read_only"
    ledger = AccountLedger(paths=AccountLedgerPaths(base_dir=tmp_path / "runtime_data" / "accounting"))
    events = ledger.load_events()
    assert events == []


def test_generate_paper_trading_last_report_skips_non_official_plan_ingest(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.trading.trading_plan_offline_evaluation_service as svc
    from config import unified_config_v2 as cfg_mod
    from zinfra.utils import offline_mode as offline_mode_mod

    monkeypatch.chdir(tmp_path)

    plan_root = tmp_path / "runtime_data" / "compare" / "plans_apply"
    (plan_root / "2025-01-02").mkdir(parents=True, exist_ok=True)
    (plan_root / "2025-01-03").mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(svc, "_list_plan_days", lambda _root: [date(2025, 1, 2), date(2025, 1, 3)])
    monkeypatch.setattr(svc, "get_calendar_service", lambda: _DummyCalendarService(["2025-01-02", "2025-01-03"]))
    monkeypatch.setattr(
        svc,
        "_resolve_cost_model_for_report",
        lambda **_kw: SimpleNamespace(commission=0.0001, slippage=0.0002, source="test"),
    )
    monkeypatch.setattr(cfg_mod, "get_backtest_config", lambda: SimpleNamespace(initial_capital=100000.0))
    monkeypatch.setattr(svc, "UnifiedTrainingEvaluator", lambda: object())
    monkeypatch.setattr(svc, "_plan_path_for", lambda **kw: Path(kw["plan_root"]) / kw["as_of"].isoformat() / "trading_plan_final.json")
    monkeypatch.setattr(
        svc,
        "_try_read_json_dict",
        lambda _p: {"signals": [{"symbol": "AAA", "target_position": 0.1, "owner_trader": "stable", "seat_id": "stable"}]},
    )
    monkeypatch.setattr(svc, "_filter_universe_for_calendar_alignment", lambda **_kw: (["AAA"], []))
    monkeypatch.setattr(svc, "_run_backtest_via_unified", lambda *args, **kwargs: _DummyResult())
    monkeypatch.setattr(svc, "compute_basic_metrics", lambda _res: {"success": True})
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
        write=True,
    )

    accounting = _dict_value(out, "accounting")
    source = _dict_value(accounting, "paper_fill_source")
    ingest = _dict_value(accounting, "paper_fill_ingest")
    assert source.get("source_scope") == "evidence_only_plan"
    assert source.get("account_ledger_write") is False
    assert ingest.get("status") == "skipped"
    assert ingest.get("reason") == "paper_report_is_read_only"

    ledger = AccountLedger(paths=AccountLedgerPaths(base_dir=tmp_path / "runtime_data" / "accounting"))
    assert ledger.load_events() == []


def test_generate_paper_trading_last_report_cold_starts_account_when_epoch_reset_window_has_one_day(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.trading.trading_plan_offline_evaluation_service as svc
    from config import unified_config_v2 as cfg_mod

    monkeypatch.chdir(tmp_path)

    plan_root = tmp_path / "reports" / "trader_plans"
    (plan_root / "2026-04-17").mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(svc, "_list_plan_days", lambda _root: [date(2026, 4, 17)])
    monkeypatch.setattr(svc, "get_calendar_service", lambda: _DummyCalendarService(["2026-04-17"]))
    monkeypatch.setattr(
        svc,
        "_resolve_cost_model_for_report",
        lambda **_kw: SimpleNamespace(commission=0.0001, slippage=0.0002, source="test"),
    )
    monkeypatch.setattr(cfg_mod, "get_backtest_config", lambda: SimpleNamespace(initial_capital=100000.0))
    monkeypatch.setattr(svc, "UnifiedTrainingEvaluator", lambda: object())
    monkeypatch.setattr(
        svc,
        "_load_account_epoch",
        lambda: {
            "epoch_id": "trading_reset_20260419_091327",
            "reset_day": "2026-04-17",
            "initial_capital": 100000.0,
        },
    )
    monkeypatch.setattr(svc, "_resolve_epoch_reset_day", lambda epoch: str(epoch.get("reset_day") or ""))
    monkeypatch.setattr(
        svc,
        "_plan_path_for",
        lambda **kw: Path(kw["plan_root"]) / kw["as_of"].isoformat() / "trading_plan_final.json",
    )
    monkeypatch.setattr(
        svc,
        "_try_read_json_dict",
        lambda _p: {
            "signals": [
                {"symbol": "AAA", "target_position": 0.1, "owner_trader": "stable", "seat_id": "stable"},
                {"symbol": "BBB", "target_position": 0.1, "owner_trader": "explorer", "seat_id": "explorer"},
            ]
        },
    )

    def _fail_if_backtest_called(*_args: object, **_kwargs: object) -> NoReturn:
        raise AssertionError("single-day reset window must not call replay backtest")

    monkeypatch.setattr(svc, "_run_backtest_via_unified", _fail_if_backtest_called)

    out = generate_paper_trading_last_report(
        plan_root=str(plan_root),
        trader_type="default",
        window_end="2026-04-17",
        horizon=60,
        retention_days=3,
        write=True,
    )

    assert out["status"] == "ok"
    assert out["purpose"] == "paper_replay_epoch_cold_start"
    assert out["reasons"] == []
    assert out["window_start"] == "2026-04-17"
    assert out["window_end"] == "2026-04-17"
    epoch = _dict_value(out, "epoch")
    assert epoch["epoch_id"] == "trading_reset_20260419_091327"
    assert out["plan_days_expected"] == 1
    assert out["plan_days_present"] == 1
    assert out["plan_coverage_ratio"] == 1.0
    assert out["universe_size"] == 2
    result = _dict_value(out, "result")
    metrics = _dict_value(result, "metrics")
    assert metrics["reason"] == "new_formal_epoch_initial_state"
    assert result["account_source"] == "account_epoch_initial_state"
    assert result["replay_available"] is False
    assert result["portfolio_history"] == [
        {
            "date": "2026-04-17",
            "cash": 100000.0,
            "portfolio_value": 100000.0,
            "positions": {},
        }
    ]
    assert (tmp_path / "runtime_data" / "paper_trading_last.json").exists()
