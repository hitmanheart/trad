"""
文件路径：tests/unit/zui/test_trading_plan_page_view_models.py
文件名：test_trading_plan_page_view_models.py
文件职责：保护 TradingPlan UI view model 只读派生展示字段，不反向改写正式计划。
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from copy import deepcopy
from pathlib import Path
from typing import TypeGuard

import pytest

from zui.pages.trading_plan_page import (
    _build_signal_confidence_view,
    _build_trader_raw_plan_compare_view,
    _classify_confidence,
    _format_confidence,
    _humanize_trader_label,
    _normalize_confidence,
    _resolve_plan_stock_selection_snapshot,
)


def _is_json_dict(value: object) -> TypeGuard[dict[str, object]]:
    return isinstance(value, dict) and all(isinstance(key, str) for key in value)


def _json_object(parent: Mapping[str, object], key: str) -> dict[str, object]:
    value = parent[key]
    assert _is_json_dict(value)
    return value


def _json_rows(parent: Mapping[str, object], key: str) -> list[dict[str, object]]:
    value = parent[key]
    assert isinstance(value, list) and all(_is_json_dict(item) for item in value)
    return value


@pytest.mark.parametrize(
    ("value", "expected_level", "expected_text"),
    [
        (0.4381613956, "low", "0.438"),
        (0.499999, "low", "0.500"),
        (0.50, "medium", "0.500"),
        (0.699999, "medium", "0.700"),
        (0.70, "high", "0.700"),
    ],
)
def test_signal_confidence_display_boundaries(value: float, expected_level: str, expected_text: str) -> None:
    assert _normalize_confidence(value) == value
    assert _classify_confidence(value) == expected_level
    assert _format_confidence(value) == expected_text


@pytest.mark.parametrize(
    "value",
    [None, float("nan"), float("inf"), -0.01, 1.01, "not-a-number", True, {}, []],
)
def test_signal_confidence_invalid_values_are_unknown(value: object) -> None:
    assert _normalize_confidence(value) is None
    assert _classify_confidence(value) == "unknown"
    assert _format_confidence(value) == "未知"


def test_signal_confidence_fallback_only_applies_when_confidence_field_is_absent() -> None:
    fallback = _build_signal_confidence_view({"signal_strength": 0.61})
    assert fallback["confidence"] == 0.61
    assert fallback["confidence_source"] == "signal_strength_fallback"
    assert fallback["confidence_level"] == "medium"

    for invalid in (None, "bad", float("nan"), 1.2):
        unknown = _build_signal_confidence_view({"confidence": invalid, "signal_strength": 0.95})
        assert unknown["confidence"] is None
        assert unknown["confidence_source"] == "unknown"
        assert unknown["confidence_level"] == "unknown"


def test_trader_raw_plan_compare_view_is_readonly_and_does_not_write_back() -> None:
    full_plan: dict[str, object] = {
        "portfolio": {
            "total_value": 100000.0,
            "available_cash": 70000.0,
            "position_value": 30000.0,
        },
        "signals": [
            {
                "symbol": "AAA.SZ",
                "owner_trader": "stable",
                "source_traders": ["stable", "trend"],
                "local_intended_target_position_before_position_sizing": 0.12,
                "policy_original_target_position": 0.10,
                "target_position": 0.05,
                "override_reason": "trading_policy_target_gross_exposure_cap",
            }
        ],
        "trading_plan": {
            "orders": [{"symbol": "AAA.SZ", "action": "buy", "value": 5000.0}],
            "total_value": 5000.0,
        },
    }
    before = deepcopy(full_plan)

    view = _build_trader_raw_plan_compare_view(full_plan)

    assert full_plan == before
    assert view["available"] is True
    raw_layer = _json_object(view, "raw_layer")
    assert raw_layer["title"] == "席位原始层"
    rows = _json_rows(raw_layer, "rows")
    raw_row = rows[0]
    assert raw_row["raw_target_position"] == 0.12
    assert raw_row["formal_target_position"] == 0.05
    assert raw_row["owner_trader_human"] == "稳健席位"
    assert raw_row["source_traders_human"] == "稳健席位、趋势席位"
    assert raw_row["override_reason_human"] == "账户总仓位超过正式上限后，系统按总暴露硬上限裁剪了目标仓位"
    signals = _json_rows(full_plan, "signals")
    assert "raw_target_position" not in signals[0]
    assert "formal_target_position" not in signals[0]


def test_trader_raw_plan_compare_view_humanizes_unknown_reason_by_fallback_code() -> None:
    view = _build_trader_raw_plan_compare_view(
        {
            "portfolio": {"total_value": 100000.0, "available_cash": 90000.0},
            "signals": [
                {
                    "symbol": "BBB.SZ",
                    "owner_trader": "unknown_custom",
                    "source_traders": ["unknown_custom"],
                    "local_intended_target_position_before_position_sizing": 0.10,
                    "target_position": 0.10,
                    "override_reason": "custom_reason_code",
                }
            ],
            "trading_plan": {"orders": []},
        }
    )

    raw_layer = _json_object(view, "raw_layer")
    raw_row = _json_rows(raw_layer, "rows")[0]
    assert raw_row["owner_trader_human"] == "unknown_custom"
    assert raw_row["source_traders_human"] == "unknown_custom"
    assert raw_row["override_reason_human"] == "custom_reason_code"


def test_humanize_trader_label_uses_business_chinese_names() -> None:
    assert _humanize_trader_label("stable") == "稳健席位"
    assert _humanize_trader_label("trend") == "趋势席位"
    assert _humanize_trader_label("opportunistic") == "机会席位"
    assert _humanize_trader_label("explorer") == "探索席位"
    assert _humanize_trader_label("custom_trader") == "custom_trader"


def test_plan_candidate_snapshot_prefers_plan_metadata_date_and_flags_directory_mismatch() -> None:
    resolved = _resolve_plan_stock_selection_snapshot(
        {
            "date": "2026-07-14",
            "source_as_of_date": "2026-07-14",
            "plan_metadata": {"as_of_date": "2026-07-13"},
        }
    )

    assert resolved == {
        "as_of_date": "2026-07-13",
        "directory_as_of_date": "2026-07-14",
        "plan_metadata_as_of_date": "2026-07-13",
        "has_date_mismatch": True,
    }


def test_plan_candidate_snapshot_uses_directory_date_without_plan_metadata() -> None:
    resolved = _resolve_plan_stock_selection_snapshot({"date": "2026-07-14"})

    assert resolved == {
        "as_of_date": "2026-07-14",
        "directory_as_of_date": "2026-07-14",
        "plan_metadata_as_of_date": "",
        "has_date_mismatch": False,
    }


def test_current_holdings_readout_uses_aggregate_position_and_all_seats(tmp_path: Path, monkeypatch) -> None:
    from zui.pages.trading_plan_page_modules.trading_plan_page_workflow_readouts import (
        _load_current_holdings_readout,
    )

    monkeypatch.chdir(tmp_path)
    snapshot_path = tmp_path / "runtime_data" / "accounting" / "account_snapshot_last.json"
    snapshot_path.parent.mkdir(parents=True)
    snapshot = {
        "status": "ok",
        "as_of_date": "2026-08-12",
        "positions": {
            "AAA.SZ": {
                "shares": 300.0,
                "sellable_shares": 200.0,
                "cost_price": 11.0,
                "seat_holdings": [
                    {"seat_id": "stable", "shares_total": 100.0},
                    {"seat_id": "trend", "shares_total": 200.0},
                ],
            }
        },
    }
    snapshot_path.write_text(json.dumps(snapshot), encoding="utf-8")
    monkeypatch.setattr(
        "zui.pages.trading_plan_page_modules.trading_plan_page_workflow_readouts._load_validated_formal_snapshot",
        lambda: (snapshot, ""),
    )

    readout = _load_current_holdings_readout()

    assert readout["rows"] == [
        {
            "symbol": "AAA.SZ",
            "name": "",
            "shares": 300.0,
            "sellable_shares": 200.0,
            "avg_cost": 11.0,
            "owner_traders": ["stable", "trend"],
            "owner_traders_text": "stable、trend",
        }
    ]


def test_current_epoch_formal_fills_readout_excludes_paper_and_old_epochs(tmp_path: Path, monkeypatch) -> None:
    from zui.pages.trading_plan_page_modules.trading_plan_page_workflow_readouts import (
        _load_current_epoch_formal_fills_readout,
    )

    monkeypatch.chdir(tmp_path)
    accounting_dir = tmp_path / "runtime_data" / "accounting"
    accounting_dir.mkdir(parents=True)
    (accounting_dir / "account_epoch.json").write_text('{"epoch_id":"current"}', encoding="utf-8")
    snapshot = {
        "status": "ok",
        "as_of_date": "2026-08-12",
        "positions": {},
        "cash": 200000.0,
        "current_portfolio_value": 200000.0,
    }
    (accounting_dir / "account_snapshot_last.json").write_text(json.dumps(snapshot), encoding="utf-8")
    monkeypatch.setattr(
        "zui.pages.trading_plan_page_modules.trading_plan_page_workflow_readouts._load_validated_formal_snapshot",
        lambda: (snapshot, ""),
    )
    events = [
        {
            "event_id": "current-fill",
            "type": "fill",
            "event_time": "2026-08-12T09:30:00+08:00",
            "payload": {
                "source_scope": "official_team_plan",
                "source_epoch_id": "current",
                "source_execution_date": "2026-08-12",
                "source_plan_path": "reports/trader_plans/2026-08-11/trading_plan_final.json",
                "source_plan_sha256": "current-hash",
                "symbol": "AAA.SZ",
                "side": "buy",
                "quantity": 100,
                "price": 10,
                "fees_total": 1,
                "owner_trader": "stable",
                "seat_id": "stable",
                "source_plan_date": "2026-08-11",
            },
        },
        {
            "event_id": "prior-day-fill",
            "type": "fill",
            "event_time": "2026-08-11T09:30:00+08:00",
            "payload": {
                "source_scope": "official_team_plan",
                "source_epoch_id": "current",
                "source_execution_date": "2026-08-11",
                "source_plan_path": "reports/trader_plans/2026-08-10/trading_plan_final.json",
                "source_plan_sha256": "prior-hash",
                "symbol": "PRIOR.SZ",
                "side": "buy",
                "quantity": 100,
                "price": 9,
                "fees_total": 1,
                "owner_trader": "stable",
                "seat_id": "stable",
                "source_plan_date": "2026-08-10",
            },
        },
        {
            "event_id": "paper-fill",
            "type": "fill",
            "event_time": "2026-08-12T09:30:00+08:00",
            "payload": {
                "source_scope": "paper",
                "source_epoch_id": "current",
                "source_execution_date": "2026-08-12",
                "symbol": "PAPER.SZ",
                "side": "buy",
                "quantity": 100,
                "price": 10,
                "fees_total": 1,
            },
        },
        {
            "event_id": "old-fill",
            "type": "fill",
            "event_time": "2026-08-12T09:30:00+08:00",
            "payload": {
                "source_scope": "official_team_plan",
                "source_epoch_id": "old",
                "source_execution_date": "2026-08-12",
                "source_plan_date": "2026-08-11",
                "source_plan_path": "reports/trader_plans/2026-08-11/trading_plan_final.json",
                "source_plan_sha256": "old-hash",
                "symbol": "OLD.SZ",
                "side": "buy",
                "quantity": 100,
                "price": 10,
                "fees_total": 1,
                "owner_trader": "stable",
                "seat_id": "stable",
            },
        },
    ]
    (accounting_dir / "account_events.jsonl").write_text("\n".join(json.dumps(event) for event in events) + "\n", encoding="utf-8")

    readout = _load_current_epoch_formal_fills_readout()

    assert readout["epoch_id"] == "current"
    assert readout["status"] == "ok"
    assert readout["execution_date"] == "2026-08-12"
    assert readout["rows"] == [
        {"execution_date": "2026-08-12", "symbol": "AAA.SZ", "side": "buy", "quantity": 100.0, "price": 10.0, "fees_total": 1.0, "owner_trader": "stable", "plan_date": "2026-08-11"}
    ]


def test_formal_fills_readout_fails_closed_on_corrupt_ledger(tmp_path: Path, monkeypatch) -> None:
    from zui.pages.trading_plan_page_modules.trading_plan_page_workflow_readouts import (
        _load_current_epoch_formal_fills_readout,
    )

    monkeypatch.chdir(tmp_path)
    accounting_dir = tmp_path / "runtime_data" / "accounting"
    accounting_dir.mkdir(parents=True)
    (accounting_dir / "account_epoch.json").write_text('{"epoch_id":"current"}', encoding="utf-8")
    (accounting_dir / "account_events.jsonl").write_text("{broken\n", encoding="utf-8")
    monkeypatch.setattr(
        "zui.pages.trading_plan_page_modules.trading_plan_page_workflow_readouts._load_validated_formal_snapshot",
        lambda: ({"status": "ok", "as_of_date": "2026-08-12"}, ""),
    )

    readout = _load_current_epoch_formal_fills_readout()

    assert readout["status"] == "error"
    assert readout["rows"] == []
    assert str(readout["error"]).startswith("account_ledger_unreadable:")


def test_account_readouts_fail_closed_when_snapshot_or_epoch_is_unavailable(tmp_path: Path, monkeypatch) -> None:
    from zui.pages.trading_plan_page_modules.trading_plan_page_workflow_readouts import (
        _load_account_snapshot_summary_readout,
        _load_current_epoch_formal_fills_readout,
        _load_current_holdings_readout,
    )

    monkeypatch.chdir(tmp_path)
    accounting_dir = tmp_path / "runtime_data" / "accounting"
    accounting_dir.mkdir(parents=True)
    (accounting_dir / "account_epoch.json").write_text("{}", encoding="utf-8")
    unavailable_snapshot = {
        "status": "no_data",
        "as_of_date": "",
        "positions": {"STALE.SZ": {"shares": 100.0}},
        "cash": 1.0,
        "current_portfolio_value": 1000.0,
    }
    monkeypatch.setattr(
        "zui.pages.trading_plan_page_modules.trading_plan_page_workflow_readouts._load_validated_formal_snapshot",
        lambda: (unavailable_snapshot, "account_snapshot_status_not_ok:no_data"),
    )

    holdings = _load_current_holdings_readout()
    summary = _load_account_snapshot_summary_readout()
    fills = _load_current_epoch_formal_fills_readout()

    assert holdings["status"] == "no_data"
    assert holdings["rows"] == []
    assert holdings["row_count"] == 0
    assert summary["status"] == "no_data"
    assert summary["position_count"] == 0
    assert fills["status"] == "unavailable"
    assert fills["rows"] == []
    assert fills["error"] == "account_snapshot_status_not_ok:no_data"


def test_formal_fills_readout_rejects_missing_epoch_and_invalid_snapshot_day(tmp_path: Path, monkeypatch) -> None:
    from zui.pages.trading_plan_page_modules.trading_plan_page_workflow_readouts import (
        _load_current_epoch_formal_fills_readout,
    )

    monkeypatch.chdir(tmp_path)
    accounting_dir = tmp_path / "runtime_data" / "accounting"
    accounting_dir.mkdir(parents=True)
    (accounting_dir / "account_epoch.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(
        "zui.pages.trading_plan_page_modules.trading_plan_page_workflow_readouts._load_validated_formal_snapshot",
        lambda: ({"status": "ok", "as_of_date": "not-a-day"}, ""),
    )

    readout = _load_current_epoch_formal_fills_readout()

    assert readout["status"] == "stale"
    assert readout["rows"] == []
    assert readout["error"] == "account_epoch_id_missing"


def test_holdings_readout_rejects_real_ledger_ahead_of_snapshot(tmp_path: Path, monkeypatch) -> None:
    from zservices.accounting.account_ledger import AccountLedger
    from zui.pages.trading_plan_page_modules.trading_plan_page_workflow_readouts import (
        _load_current_holdings_readout,
    )

    monkeypatch.chdir(tmp_path)
    accounting_dir = tmp_path / "runtime_data" / "accounting"
    accounting_dir.mkdir(parents=True)
    (accounting_dir / "account_epoch.json").write_text(
        json.dumps(
            {
                "epoch_id": "epoch-current",
                "reset_at": "2026-08-12",
                "initial_capital": 200000.0,
            }
        ),
        encoding="utf-8",
    )
    AccountLedger().append_event(
        {
            "event_id": "cash-event",
            "event_time": "2026-08-12T10:00:00+08:00",
            "type": "deposit",
            "payload": {"amount": 1000.0},
        }
    )
    (accounting_dir / "account_snapshot_last.json").write_text(
        json.dumps(
            {
                "status": "ok",
                "as_of_date": "2026-08-12",
                "epoch_id": "epoch-current",
                "source_event_count": 0,
                "source_events_sha256": "stale",
                "positions": {"STALE.SZ": {"shares": 100.0}},
            }
        ),
        encoding="utf-8",
    )

    readout = _load_current_holdings_readout()

    assert readout["status"] == "stale"
    assert readout["rows"] == []
    assert readout["row_count"] == 0
    assert readout["provenance_failure"] == "account_snapshot_source_event_count_mismatch"
