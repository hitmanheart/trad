"""
文件路径：tests/e2e/test_formal_trading_critical_path_smoke.py
文件名：test_formal_trading_critical_path_smoke.py
文件职责：E2E smoke 覆盖正式交易关键链路的计划产物、执行诊断与账务快照最小闭环。
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from zservices.accounting.account_ledger import AccountLedger, AccountLedgerPaths
from zservices.accounting.account_snapshot_service import AccountSnapshotPaths, AccountSnapshotService
from zservices.trading.contracts.trading_plan_contracts import TradingPlanArtifact
from zservices.trading.trading_plan_generation_shared import (
    FORMAL_FINAL_PLAN_FILE,
    formal_team_plan_path,
    resolve_current_formal_team_plan_path,
    resolve_workflow_visible_formal_team_plan_path,
)
from zservices.trading.trading_plan_offline_evaluation_service import _extract_execution_diagnostics


def _mapping_or_empty(value: object) -> Mapping[str, object]:
    return value if isinstance(value, Mapping) else {}


def _float_or_zero(value: object) -> float:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    return 0.0


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _formal_signal(*, symbol: str = "000001.SZ", target_position: float = 0.2) -> dict[str, Any]:
    return {
        "symbol": symbol,
        "target_position": float(target_position),
        "owner_trader": "stable",
        "seat_id": "stable",
        "seat_action_mode": "active_buy",
        "seat_state_applied": True,
        "approved_buying_power": 20000.0,
        "cash_reserve_ratio_hint": 0.1,
    }


def _formal_plan_payload(*, as_of_date: str, orders: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    orders = list(orders or [])
    diagnostics = {
        "team_seat_budget": {
            "budget_version": "team_seat_budget_v1",
            "mode": "formal",
            "apply_mode_effective": "enforce",
            "inputs": {"as_of_date": as_of_date},
            "global_budget": {"target_gross_exposure": 0.8},
            "seats": {
                "stable": {
                    "status": "active",
                    "nav_target_ratio": 0.25,
                    "max_gross_exposure": 0.3,
                    "max_new_risk_this_cycle": 0.1,
                    "constraints_applied": [],
                }
            },
        },
        "team_account_exposure": {
            "exposure_version": "team_account_exposure_v1",
            "inputs": {"as_of_date": as_of_date},
            "same_symbol": {
                "multi_seat_symbol_count": 0,
                "shared_signal_symbol_count": 0,
                "by_symbol": {},
            },
            "industry_exposure": {},
            "theme_exposure": {},
            "summary": {"status": "ok"},
        },
        "rebalance_scheduler": {
            "apply_mode_requested": "enforce",
            "apply_mode_effective": "enforce",
            "status": "success",
            "reason": "ok",
            "per_symbol": {
                "000001.SZ": {
                    "current_position": 0.0,
                    "final_target_position": 0.2,
                    "target_position_source": "signal",
                    "local_urgency_before_rebalance_scheduler": 0.7,
                    "local_urgency_source": "e2e_smoke",
                    "desired_delta_position": 0.2,
                    "scheduled_delta_today": 0.2,
                    "scheduled_target_today": 0.2,
                    "blocked_reasons": [],
                    "notes": [],
                }
            },
        },
    }
    return {
        "plan_metadata": {
            "as_of_date": as_of_date,
            "trader_type": "default",
            "generator_id": "formal_trading_critical_path_smoke",
        },
        "trading_plan": {"status": "ok", "orders": orders, "total_value": 100000.0},
        "signals": [_formal_signal()],
        "diagnostics": diagnostics,
    }


def _write_formal_plan(plan_root: Path, *, as_of_date: str, orders: list[dict[str, Any]] | None = None) -> Path:
    path = plan_root / as_of_date / FORMAL_FINAL_PLAN_FILE
    _write_json(path, _formal_plan_payload(as_of_date=as_of_date, orders=orders))
    return path


@pytest.mark.e2e
def test_formal_trading_plan_artifact_resolves_and_passes_minimal_contract(tmp_path: Path) -> None:
    plan_path = _write_formal_plan(
        tmp_path / "plans",
        as_of_date="2026-07-03",
        orders=[
            {
                "symbol": "000001.SZ",
                "action": "buy",
                "quantity": 100,
                "price": 10.0,
                "fees": 1.0,
                "owner_trader": "stable",
                "seat_id": "stable",
                "policy_scope": "seat",
            }
        ],
    )

    assert formal_team_plan_path(plan_path.parent) == plan_path
    assert resolve_current_formal_team_plan_path(plan_path.parent) == plan_path
    assert resolve_workflow_visible_formal_team_plan_path(plan_path.parent) == plan_path

    payload = json.loads(plan_path.read_text(encoding="utf-8"))
    artifact = TradingPlanArtifact.from_dict(payload)

    assert artifact.validate_minimal() == []
    assert artifact.trading_plan["status"] == "ok"
    assert artifact.signals[0]["owner_trader"] == "stable"


@pytest.mark.e2e
def test_formal_trading_plan_e2e_blocks_baseline_only_as_current_plan(tmp_path: Path) -> None:
    plan_dir = tmp_path / "plans" / "2026-07-03"
    _write_json(plan_dir / "trading_plan_baseline.json", _formal_plan_payload(as_of_date="2026-07-03"))

    assert resolve_workflow_visible_formal_team_plan_path(plan_dir) is not None
    assert resolve_current_formal_team_plan_path(plan_dir) is None


@pytest.mark.e2e
def test_formal_trading_offline_execution_diagnostics_reads_plan_facts(tmp_path: Path) -> None:
    plan_root = tmp_path / "plans"
    _write_formal_plan(plan_root, as_of_date="2026-07-02")
    _write_formal_plan(
        plan_root,
        as_of_date="2026-07-03",
        orders=[
            {
                "symbol": "000001.SZ",
                "action": "buy",
                "quantity": 100,
                "price": 10.0,
                "fees": 1.0,
                "owner_trader": "stable",
                "seat_id": "stable",
                "policy_scope": "seat",
            }
        ],
    )
    signals_by_date: dict[str, list[dict[str, Any]]] = {}
    for plan_file in sorted(plan_root.glob(f"*/{FORMAL_FINAL_PLAN_FILE}")):
        payload = json.loads(plan_file.read_text(encoding="utf-8"))
        signals_by_date[plan_file.parent.name] = list(payload.get("signals") or [])

    diag = _extract_execution_diagnostics(
        result={
            "portfolio_history": [
                {"date": "2026-07-02", "portfolio_value": 100000.0, "cash": 100000.0, "positions": {}},
                {"date": "2026-07-03", "portfolio_value": 100500.0, "cash": 99000.0, "positions": {"000001.SZ": 100.0}},
            ],
            "trade_history": [
                {
                    "execution_time": "2026-07-03T09:30:00",
                    "action": "buy",
                    "executed_quantity": 100.0,
                    "executed_price": 10.0,
                    "fees": 1.0,
                }
            ],
            "order_history": [
                {
                    "status": "FILLED",
                    "executed_quantity": 100.0,
                    "fee": 1.0,
                    "slippage": 0.0,
                    "tags": {"owner_trader": "stable", "seat_id": "stable"},
                }
            ],
        },
        signals_by_date=signals_by_date,
        window_end="2026-07-03",
    )

    orders = _mapping_or_empty(diag.get("orders"))
    cash_utilization = _mapping_or_empty(diag.get("cash_utilization"))
    signals_window = _mapping_or_empty(diag.get("signals_window"))
    cost = _mapping_or_empty(diag.get("cost"))
    backtest_validity = _mapping_or_empty(diag.get("backtest_validity"))
    assert orders.get("filled") == 1
    assert cash_utilization.get("avg_cash_ratio") is not None
    assert signals_window.get("days_with_any_signal") == 2
    assert cost.get("buy_trades") == 1
    assert backtest_validity.get("manual_review_required") is False


@pytest.mark.e2e
def test_formal_trading_account_snapshot_rebuilds_from_same_execution_fact(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    accounting_dir = tmp_path / "runtime_data" / "accounting"
    ledger = AccountLedger(paths=AccountLedgerPaths(base_dir=accounting_dir))
    snapshot_paths = AccountSnapshotPaths(base_dir=accounting_dir)
    ledger.append_event(
        {
            "event_id": "deposit_1",
            "event_time": "2026-07-01T09:00:00",
            "type": "deposit",
            "payload": {"amount": 100000.0},
        }
    )
    ledger.append_event(
        {
            "event_id": "fill_1",
            "event_time": "2026-07-03T09:30:00",
            "type": "fill",
            "payload": {
                "symbol": "000001.SZ",
                "side": "buy",
                "quantity": 100.0,
                "price": 10.0,
                "fees_total": 1.0,
                "owner_trader": "stable",
                "seat_id": "stable",
            },
        }
    )

    class _DummyDM:
        def get_stock_data(
            self,
            symbol: str,
            start_date: str,
            end_date: str,
            with_indicators: bool = False,
        ) -> pd.DataFrame:
            _ = (symbol, start_date, end_date, with_indicators)
            return pd.DataFrame({"close": pd.Series([10.5], dtype="float64")})

    import zinfra.persistence.unified_data_manager as udm

    # Account valuation is a local-SSOT/PIT read; patch the local-only entrypoint
    # rather than the remote-capable default manager.
    monkeypatch.setattr(udm, "get_local_unified_data_manager", lambda: _DummyDM())

    account_config = AccountSnapshotService(
        ledger=ledger,
        snapshot_paths=snapshot_paths,
        timezone="Asia/Shanghai",
    ).try_build_account_config(as_of_date="2026-07-03")

    assert isinstance(account_config, dict)
    positions = _mapping_or_empty(account_config.get("positions"))
    position = _mapping_or_empty(positions.get("000001.SZ"))
    seats = _mapping_or_empty(account_config.get("seats"))
    stable = _mapping_or_empty(seats.get("stable"))
    stable_positions = _mapping_or_empty(stable.get("positions"))
    risk_inputs = _mapping_or_empty(account_config.get("risk_inputs"))
    assert position.get("shares") == 100.0
    assert "legacy_unassigned" not in seats
    assert list(stable_positions) == ["000001.SZ"]
    assert _float_or_zero(risk_inputs.get("current_portfolio_value")) > 100000.0
    snapshot = json.loads(snapshot_paths.snapshot_last_path.read_text(encoding="utf-8"))
    assert snapshot["status"] == "ok"
    assert snapshot["positions"]["000001.SZ"]["shares"] == 100.0
    assert snapshot["seats"]["stable"]["positions"]["000001.SZ"]["shares_total"] == 100.0
