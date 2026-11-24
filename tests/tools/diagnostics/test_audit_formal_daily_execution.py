"""
文件路径：tests/tools/diagnostics/test_audit_formal_daily_execution.py
文件名：test_audit_formal_daily_execution.py
文件职责：验证正式逐日执行审计的费用与盘中待执行状态契约。
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from tools.diagnostics import audit_formal_daily_execution as audit_module
from tools.diagnostics.audit_formal_daily_execution import (
    _cost,
    _is_pending_market_data_error,
    _plan_proof,
)
from zservices.accounting.account_ledger import AccountLedgerPaths
from zservices.accounting.account_snapshot_service import AccountSnapshotPaths, AccountSnapshotService


@pytest.mark.parametrize(
    ("event_hashes", "expected_reason"),
    [
        ([], "no_execution_events"),
        ([""], "legacy_events_have_no_plan_hash"),
        (["matching"], "event_plan_hash_matches"),
        (["matching", "conflicting"], "event_plan_hash_differs"),
    ],
)
def test_plan_proof_requires_consistent_event_hashes(
    tmp_path: Path, event_hashes: list[str], expected_reason: str,
) -> None:
    plan_path = tmp_path / "trading_plan_final.json"
    plan_path.write_text("{}", encoding="utf-8")
    digest = hashlib.sha256(plan_path.read_bytes()).hexdigest()
    events = [
        {"payload": {"source_plan_sha256": digest if value == "matching" else value}}
        for value in event_hashes
    ]

    proof = _plan_proof(plan_path, events)

    assert proof["reason"] == expected_reason
    assert proof["repair_safe"] is (expected_reason == "event_plan_hash_matches")


@pytest.mark.parametrize("case", [
    "missing", "wrong_plan", "wrong_epoch", "wrong_count", "duplicate", "completed",
    "v1", "v2", "missing_scope", "unknown_scope", "mixed_scope", "missing_identity",
])
def test_zero_fills_require_exact_completion_receipt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, case: str,
) -> None:
    from zservices.trading import named_seat_order_execution as execution

    execution_date, plan_date = "2026-11-18", "2026-11-17"
    account_root = tmp_path / "account"
    history = account_root / "account_snapshot_history"
    history.mkdir(parents=True)
    (account_root / "account_epoch.json").write_text('{"epoch_id":"formal-epoch"}', encoding="utf-8")
    (history / f"{plan_date}_account_snapshot.json").write_text('{"status":"ok"}', encoding="utf-8")
    plan_path = tmp_path / "trading_plan_final.json"
    plan_path.write_text(json.dumps({
        "trading_plan": {"orders": []},
        "plan_metadata": {"cost_model": {"model_id": "cn_a_stock_v0", "commission": 0, "slippage": 0}},
    }), encoding="utf-8")
    plan_sha256 = hashlib.sha256(plan_path.read_bytes()).hexdigest()
    receipt = {
        "type": "execution_receipt",
        "event_time": f"{execution_date}T09:30:00+08:00",
        "payload": {
            "source_scope": "official_team_plan",
            "source_epoch_id": "another-epoch" if case == "wrong_epoch" else "formal-epoch",
            "source_plan_date": plan_date,
            "source_execution_date": execution_date,
            "source_plan_sha256": "wrong" if case == "wrong_plan" else plan_sha256,
            "order_count": 1 if case == "wrong_count" else 0,
            "fill_count": 0,
            "rejected_count": 0,
        },
    }
    market = {
        "schema_version": execution.NAMED_SEAT_EXECUTION_MARKET_SNAPSHOT_SCHEMA_VERSION,
        "plan_date": plan_date, "execution_date": execution_date,
        "daily_by_symbol": {}, "limits": {}, "suspended_symbols": [],
        "calendar": {"trading_days": [plan_date, execution_date]},
    }
    if case in {"v1", "v2", "missing_scope", "unknown_scope", "mixed_scope", "missing_identity"}:
        payload = receipt["payload"]
        assert isinstance(payload, dict)
        payload["execution_market_snapshot"] = market
        identity = execution.execute_named_seat_orders_at_open(
            prior_snapshot={"status": "ok"}, orders=[], plan_date=plan_date,
            execution_date=execution_date, commission=0, slippage=0,
            execution_market_snapshot=market,
        )["execution_input_identity"]
        assert isinstance(identity, dict)
        if case == "v1":
            identity = execution._build_execution_input_identity(
                market_snapshot=market, parsed_orders=[], plan_date=plan_date,
                execution_date=execution_date, commission=0, slippage=0,
                identity_scope=execution.NAMED_SEAT_EXECUTION_INPUT_IDENTITY_SCOPE_V1,
            )
        elif case == "missing_scope":
            identity.pop("identity_scope")
        elif case == "unknown_scope":
            identity["identity_scope"] = "unknown_identity_scope"
        elif case == "mixed_scope":
            identity["identity_scope"] = execution.NAMED_SEAT_EXECUTION_INPUT_IDENTITY_SCOPE_V1
            identity.pop("digest")
            identity["digest"] = execution._canonical_sha256(identity)
        if case != "missing_identity":
            payload["execution_input_identity"] = identity
    events = [] if case == "missing" else [receipt, receipt] if case == "duplicate" else [receipt]
    events_path = account_root / "account_events.jsonl"
    events_path.write_text("".join(json.dumps(row) + "\n" for row in events), encoding="utf-8")
    original_events = events_path.read_bytes()
    monkeypatch.setattr(audit_module, "get_calendar_service", lambda: SimpleNamespace(
        get_trading_days=lambda *_: SimpleNamespace(trading_days=[execution_date]),
    ))
    monkeypatch.setattr(audit_module, "_previous_day", lambda _: plan_date)
    monkeypatch.setattr(audit_module, "resolve_current_formal_team_plan_path", lambda _: plan_path)
    monkeypatch.setattr(execution, "build_named_seat_execution_market_snapshot", lambda **_: market)

    report = audit_module.audit(
        start_date=execution_date, end_date=execution_date, plan_root=tmp_path, account_root=account_root,
    )

    summary = report["summary"]
    assert isinstance(summary, dict)
    matched = case in {"completed", "v1", "v2"}
    assert summary["matched"] == int(matched)
    assert summary["unverifiable"] == int(not matched)
    assert summary["repair_eligible"] == 0
    if case in {"missing_scope", "unknown_scope", "mixed_scope", "missing_identity"}:
        daily = report["daily"]
        assert isinstance(daily, list) and len(daily) == 1
        assert daily[0]["difference_types"] == ["execution_receipt_identity_invalid"]
    assert events_path.read_bytes() == original_events


@pytest.mark.parametrize(
    ("receipt_issue", "fill_issue"),
    [
        (None, None),
        ("v1", None),
        ("v1_market", None),
        ("missing", None),
        ("event_date", None),
        ("market", None),
        ("order_count", None),
        ("fill_count", None),
        ("rejected_count", None),
        (None, "source_scope"),
        (None, "source_epoch_id"),
        (None, "source_plan_sha256"),
        (None, "execution_input_digest"),
        (None, "fees_total"),
        (None, "missing_fee"),
        (None, "zero_fee"),
        (None, "snapshot_cash"),
        (None, "event_date"),
    ],
)
def test_audit_replays_original_frozen_market_and_checks_receipt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, receipt_issue: str | None, fill_issue: str | None,
) -> None:
    from zservices.trading import named_seat_order_execution as execution

    execution_date, plan_date = "2026-11-18", "2026-11-17"
    symbol = "000001.SZ"
    order = {"symbol": symbol, "action": "buy", "quantity": 100, "price": 10, "seat_id": "stable"}
    rejected_sell = {**order, "action": "sell", "seat_id": "trend"}
    orders = [order, rejected_sell]
    market = {
        "schema_version": execution.NAMED_SEAT_EXECUTION_MARKET_SNAPSHOT_SCHEMA_VERSION,
        "plan_date": plan_date,
        "execution_date": execution_date,
        "daily_by_symbol": {symbol: {
            "symbol": symbol, "open": 10.0, "close": 10.1, "previous_close": 9.9,
            "high": 10.2, "low": 9.8, "volume": 100000.0,
        }},
        "limits": {symbol: {"up_limit": 10.89, "down_limit": 8.91}},
        "suspended_symbols": [],
        "calendar": {"trading_days": [plan_date, execution_date]},
    }
    (tmp_path / "account_epoch.json").write_text(
        json.dumps({"epoch_id": "formal-epoch", "reset_at": plan_date, "initial_capital": 200000}),
        encoding="utf-8",
    )
    snapshot_service = AccountSnapshotService(
        ledger_paths=AccountLedgerPaths(base_dir=tmp_path),
        snapshot_paths=AccountSnapshotPaths(base_dir=tmp_path),
        timezone="Asia/Shanghai",
    )
    snapshot = snapshot_service._try_build_snapshot(as_of_date=plan_date, valuation_prices_by_symbol={})
    commission = 0.0 if fill_issue in {"missing_fee", "zero_fee"} else 0.00012
    replay = execution.execute_named_seat_orders_at_open(
        prior_snapshot=snapshot, orders=orders, plan_date=plan_date, execution_date=execution_date,
        commission=commission, slippage=0.0002, execution_market_snapshot=market,
    )
    identity = replay["execution_input_identity"]
    assert isinstance(identity, dict)
    if receipt_issue in {"v1", "v1_market"}:
        identity = execution._build_execution_input_identity(
            market_snapshot=execution._normalise_execution_market_snapshot(
                market, required_symbols=[symbol], plan_date=plan_date, execution_date=execution_date,
            ),
            parsed_orders=execution._parse_execution_orders(orders),
            plan_date=plan_date, execution_date=execution_date, commission=commission,
            slippage=0.0002, buy_quantity_contract_version="",
            identity_scope=execution.NAMED_SEAT_EXECUTION_INPUT_IDENTITY_SCOPE_V1,
        )
    fills = replay["fills"]
    assert isinstance(fills, list) and len(fills) == 1 and isinstance(fills[0], dict)
    counts = {"order_count": 2, "fill_count": 1, "rejected_count": 1}
    if receipt_issue in {"market", "v1_market"}:
        market["daily_by_symbol"][symbol]["open"] = 10.15
    elif receipt_issue is not None and receipt_issue not in {"missing", "v1", "event_date"}:
        counts[receipt_issue] += 1

    history = tmp_path / "account_snapshot_history"
    history.mkdir()
    if fill_issue == "snapshot_cash":
        cash = snapshot["seat_cash_by_id"]
        assert isinstance(cash, dict)
        cash["stable"] = 50500.0
    (history / f"{plan_date}_account_snapshot.json").write_text(json.dumps(snapshot), encoding="utf-8")
    plan_path = tmp_path / "trading_plan_final.json"
    plan_path.write_text(json.dumps({
        "trading_plan": {"orders": orders},
        "plan_metadata": {"cost_model": {"model_id": "cn_a_stock_v0", "commission": commission, "slippage": 0.0002}},
    }), encoding="utf-8")
    slot = {
        "source_scope": "official_team_plan", "source_epoch_id": "formal-epoch",
        "source_plan_date": plan_date, "source_execution_date": execution_date,
        "source_plan_path": plan_path.as_posix(),
        "source_plan_sha256": hashlib.sha256(plan_path.read_bytes()).hexdigest(),
    }
    fill_payload = {**fills[0], **slot, "execution_input_digest": identity["digest"]}
    if fill_issue == "fees_total":
        fill_payload["fees_total"] = round(fills[0]["fees_total"] + 0.0001, 4)
    elif fill_issue == "missing_fee":
        assert fill_payload.pop("fees_total") == 0.0
    elif fill_issue == "zero_fee":
        assert fill_payload["fees_total"] == 0.0
    elif fill_issue is not None and fill_issue not in {"snapshot_cash", "event_date"}:
        fill_payload[fill_issue] = "unrelated_source_value"
    events = [
        {"type": "fill", "payload": fill_payload},
        {"type": "execution_receipt", "payload": {
            **slot, "execution_market_snapshot": market, "execution_input_identity": identity,
            "execution_semantics": execution.NAMED_SEAT_EXECUTION_SEMANTICS,
            **counts,
        }},
    ]
    if receipt_issue == "missing":
        events.pop()
    shifted_event = receipt_issue == "event_date" or fill_issue == "event_date"
    other_date = "2026-11-19"
    if shifted_event:
        event = events[-1] if receipt_issue == "event_date" else events[0]
        events.append({**event, "event_time": f"{other_date}T09:30:00+08:00"})
    events_path = tmp_path / "account_events.jsonl"
    events_path.write_text("".join(
        json.dumps({"event_time": f"{execution_date}T09:30:00+08:00", **event, "event_id": str(index)}) + "\n"
        for index, event in enumerate(events)
    ), encoding="utf-8")
    before = events_path.read_bytes()

    def live_market_unavailable(**_: object) -> None:
        pytest.fail("Frozen receipt audit must use the original execution market")

    monkeypatch.setattr(execution, "build_named_seat_execution_market_snapshot", live_market_unavailable)
    monkeypatch.setattr(audit_module, "get_calendar_service", lambda: SimpleNamespace(
        get_trading_days=lambda *_: SimpleNamespace(
            trading_days=[execution_date, other_date] if shifted_event else [execution_date],
        ),
    ))
    monkeypatch.setattr(audit_module, "_previous_day", lambda _: plan_date)
    monkeypatch.setattr(audit_module, "resolve_current_formal_team_plan_path", lambda _: plan_path)

    report = audit_module.audit(
        start_date=execution_date, end_date=other_date if shifted_event else execution_date,
        plan_root=tmp_path, account_root=tmp_path,
    )
    daily = report["daily"]
    assert isinstance(daily, list) and len(daily) == (2 if shifted_event else 1)
    if shifted_event:
        assert [row["execution_date"] for row in daily] == [execution_date, other_date]
        assert all(row["status"] == "unverifiable" and row["repair_eligible"] is False for row in daily)
        assert all(row["difference_types"] == ["execution_ledger_event_date_mismatch"] for row in daily)
        assert events_path.read_bytes() == before
        return
    row = daily[0]
    expected_status = "unverifiable"
    if receipt_issue is None or receipt_issue == "v1":
        if fill_issue in {None, "zero_fee"}:
            expected_status = "matched"
        elif fill_issue == "fees_total":
            expected_status = "mismatch"
    assert row["status"] == expected_status
    if expected_status == "matched" and receipt_issue is None:
        assert row["replayed_rejections"] == [{
            "order_id": f"named_seat_{execution_date}_trend_1_{symbol}_sell",
            "symbol": symbol,
            "seat_id": "trend",
            "side": "sell",
            "quantity": 100,
            "reason": "Insufficient position",
        }]
    else:
        assert "replayed_rejections" not in row
    if fill_issue == "snapshot_cash":
        assert row["difference_types"] == ["execution_prior_account_inputs_mismatch"]
    elif receipt_issue in {"market", "v1_market"}:
        assert row["difference_types"] == ["execution_receipt_market_identity_mismatch"]
    elif receipt_issue == "missing":
        assert row["difference_types"] == ["execution_receipt_frozen_input_unproven"]
    elif receipt_issue is not None and receipt_issue != "v1":
        assert row["difference_types"] == ["execution_receipt_count_mismatch"]
    elif fill_issue == "fees_total":
        assert row["difference_types"] == ["same_order_fee_drift"]
        assert row["exact_match_count"] == 0
    elif fill_issue == "missing_fee":
        assert row["difference_types"] == ["execution_fill_fee_invalid"]
    elif fill_issue not in {None, "zero_fee"}:
        assert row["difference_types"] == ["ledger_fill_identity_mismatch"]
    else:
        assert row["difference_types"] == []
    assert row["repair_eligible"] is False
    assert events_path.read_bytes() == before


def test_cost_requires_plan_bound_values_without_runtime_fallback() -> None:
    plan = {
        "plan_metadata": {
            "cost_model": {
                "model_id": "cn_a_stock_v0",
                "commission": 0.00012,
                "slippage": 0.0002,
            }
        }
    }
    assert _cost(plan) == (0.00012, 0.0002)


def test_pending_market_data_only_applies_to_current_or_future_execution_day(
    monkeypatch,
) -> None:
    class _FrozenDatetime:
        @classmethod
        def now(cls):
            from datetime import datetime, timezone

            return datetime(2026, 8, 13, 13, 0, tzinfo=timezone.utc)

    monkeypatch.setattr(
        "tools.diagnostics.audit_formal_daily_execution.datetime",
        _FrozenDatetime,
    )
    error = "named_seat_execution_open_missing:000651.SZ:2026-08-13"
    assert _is_pending_market_data_error(error=error, execution_date="2026-08-13") is True
    assert _is_pending_market_data_error(error=error, execution_date="2026-08-12") is False
