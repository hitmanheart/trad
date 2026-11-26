"""
文件路径：tests/unit/zservices/trading/test_ai_trading_decision_fra_account_fixture.py
文件名：test_ai_trading_decision_fra_account_fixture.py
文件职责：用两日 F/R/A fixture 验证轨道分叉后 RL RAW 读取各自隔离账户状态。
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

import zservices.preflight.ai_trading_decision_forward_evaluation_service as forward_evaluation
import zservices.preflight.ai_trading_decision_shadow_service as shadow_service
import zservices.trading.production_aligned_replay_account_timeline as account_timeline
from zservices.accounting.account_ledger import AccountLedger, AccountLedgerPaths
from zservices.accounting.account_snapshot_service import (
    AccountSnapshotPaths,
    AccountSnapshotService,
)
from zservices.preflight.ai_trading_decision_request_service import (
    build_ai_trading_decision_account_input,
)
from zservices.trading.production_aligned_replay_account_timeline import (
    _resolve_research_plan_reference,
    _validate_research_fill_provenance,
    append_prior_plan_fills_and_build_next_account_config,
    build_account_config_from_rolling_snapshot,
    carry_forward_research_account_snapshot,
    prepare_rolling_research_account,
)
from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_trader_rl_serving import (
    build_trader_signals_from_rl_serving,
)

TRACKS = ("F", "R", "A")
TRACK_SYMBOLS = {
    "F": "000001.SZ",
    "R": "000002.SZ",
    "A": "000003.SZ",
}
TRACK_QUANTITIES = {"F": 100, "R": 200, "A": 300}


def test_research_fill_provenance_is_required_before_ledger_write() -> None:
    valid = {
        "source_scope": "research_track_plan",
        "source_epoch_id": "research_A_epoch",
        "source_plan_date": "2026-01-05",
        "source_execution_date": "2026-01-06",
        "source_plan_path": "ai_trading/runtime/plans/A/validated/2026-01-05/trading_plan_stable.json",
        "source_plan_sha256": "a" * 64,
    }
    _validate_research_fill_provenance(
        fill=valid,
        research_identity={"epoch_id": "research_A_epoch"},
        prior_snapshot_date="2026-01-05",
        execution_date="2026-01-06",
    )
    missing = dict(valid)
    missing["source_plan_path"] = ""
    with pytest.raises(ValueError, match="provenance_missing"):
        _validate_research_fill_provenance(
            fill=missing,
            research_identity={"epoch_id": "research_A_epoch"},
            prior_snapshot_date="2026-01-05",
            execution_date="2026-01-06",
        )


@pytest.mark.parametrize(
    ("source_scope", "expected_reason"),
    [
        ("", "account_fill_research_provenance_missing"),
        ("official_team_plan", "account_fill_research_scope_invalid"),
    ],
)
def test_research_snapshot_provenance_rejects_direct_ledger_fill(
    tmp_path: Path,
    source_scope: str,
    expected_reason: str,
) -> None:
    """Direct ledger writes cannot bypass the research provenance boundary."""
    seed_root = tmp_path / "seed"
    _write_seed(seed_root)
    account_root = tmp_path / "accounts" / "R"
    prepare_rolling_research_account(
        seed_account_root=seed_root,
        output_root=account_root,
        first_day="2026-01-05",
        lane_id="R",
    )
    seed_snapshot_path = (
        account_root
        / "account_snapshot_history"
        / "2026-01-05_account_snapshot.json"
    )
    snapshot = json.loads(seed_snapshot_path.read_text(encoding="utf-8"))
    assert snapshot["evidence"]["source"] == (
        f"ssot({(account_root / 'account_events.jsonl').as_posix()})"
    )
    assert snapshot["evidence"]["research_only"] is True
    assert snapshot["evidence"]["lane_id"] == "R"
    epoch_id = str(snapshot["epoch_id"])
    payload: dict[str, object] = {
        "symbol": "000001.SZ",
        "side": "buy",
        "quantity": 100.0,
        "price": 10.0,
        "owner_trader": "stable",
        "seat_id": "stable",
        "policy_scope": "seat",
        "source_scope": source_scope,
        "source_epoch_id": epoch_id,
        "source_plan_date": "2026-01-05",
        "source_execution_date": "2026-01-06",
        "source_plan_path": "plans/R/2026-01-05/trading_plan_stable.json",
        "source_plan_sha256": "a" * 64,
    }
    if not source_scope:
        for key in (
            "source_epoch_id",
            "source_plan_date",
            "source_execution_date",
            "source_plan_path",
            "source_plan_sha256",
        ):
            payload.pop(key)
    AccountLedger(paths=AccountLedgerPaths(base_dir=account_root)).append_event(
        {
            "event_id": "direct-ledger-fill",
            "event_time": "2026-01-06T09:30:00+08:00",
            "type": "fill",
            "payload": payload,
        }
    )
    snapshot["as_of_date"] = "2026-01-06"
    assert account_timeline.validate_rolling_research_account_snapshot_provenance(
        account_root=account_root,
        snapshot=snapshot,
        as_of_date="2026-01-06",
        lane_id="R",
    ) == expected_reason


@pytest.mark.parametrize(
    "source",
    [
        "ssot(runtime_data/accounting/account_events.jsonl)",
        "max_position_size_offline_compare.research_initial_cash",
        "",
    ],
)
def test_research_snapshot_provenance_requires_own_account_ledger_source(
    tmp_path: Path,
    source: str,
) -> None:
    """A research snapshot cannot claim the formal ledger as its owner."""
    seed_root = tmp_path / "seed"
    _write_seed(seed_root)
    account_root = tmp_path / "accounts" / "A"
    prepare_rolling_research_account(
        seed_account_root=seed_root,
        output_root=account_root,
        first_day="2026-01-05",
        lane_id="A",
    )
    snapshot_path = (
        account_root / "account_snapshot_history" / "2026-01-05_account_snapshot.json"
    )
    snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
    snapshot["evidence"]["source"] = source
    assert account_timeline.validate_rolling_research_account_snapshot_provenance(
        account_root=account_root,
        snapshot=snapshot,
        as_of_date="2026-01-05",
        lane_id="A",
    ) == "account_snapshot_source_mismatch"


def test_research_snapshot_provenance_accepts_project_relative_ledger_source(
    tmp_path: Path,
) -> None:
    """Host-relative and Docker-absolute forms identify the same lane ledger."""
    seed_root = tmp_path / "seed"
    _write_seed(seed_root)
    account_root = tmp_path / "ai_trading" / "runtime" / "accounts" / "A"
    prepare_rolling_research_account(
        seed_account_root=seed_root,
        output_root=account_root,
        first_day="2026-01-05",
        lane_id="A",
    )
    snapshot_path = (
        account_root / "account_snapshot_history" / "2026-01-05_account_snapshot.json"
    )
    snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
    snapshot["evidence"]["source"] = (
        "ssot(ai_trading/runtime/accounts/A/account_events.jsonl)"
    )
    assert account_timeline.validate_rolling_research_account_snapshot_provenance(
        account_root=account_root,
        snapshot=snapshot,
        as_of_date="2026-01-05",
        lane_id="A",
    ) is None


@pytest.mark.parametrize(
    ("plan_state", "expected_reason"),
    [
        ("missing", "account_fill_research_plan_missing"),
        ("mismatch", "account_fill_research_plan_hash_mismatch"),
        ("cross_lane", "account_fill_research_plan_path_invalid"),
    ],
)
@pytest.mark.parametrize("canonical_replay", [False, True])
def test_research_snapshot_provenance_rejects_unverifiable_plan_reference(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    plan_state: str,
    expected_reason: str,
    canonical_replay: bool,
) -> None:
    seed_root = tmp_path / "seed"
    _write_seed(seed_root)
    lane_id = "R" if canonical_replay else "A"
    account_root = (
        tmp_path / "generated" / "run" / "research_accounting"
        if canonical_replay else tmp_path / "accounts" / "A"
    )
    prepare_rolling_research_account(
        seed_account_root=seed_root,
        output_root=account_root,
        first_day="2026-01-05",
        lane_id=lane_id,
    )
    plan_root = account_root.parent if canonical_replay else tmp_path / "plans" / "A"
    plan_path = plan_root / "2026-01-01" / "trading_plan_stable.json"
    plan_path.parent.mkdir(parents=True)
    plan_path.write_text('{"plan": "stable"}\n', encoding="utf-8")
    payload = {
        "symbol": "000001.SZ",
        "side": "buy",
        "quantity": 100.0,
        "price": 10.0,
        "source_scope": "research_track_plan",
        "source_epoch_id": json.loads(
            (account_root / "account_epoch.json").read_text(encoding="utf-8")
        )["epoch_id"],
        "source_plan_date": "2026-01-01",
        "source_execution_date": "2026-01-06",
        "source_plan_path": plan_path.as_posix(),
        "source_plan_sha256": "a" * 64,
    }
    if plan_state == "missing":
        payload["source_plan_path"] = (plan_root / "2026-01-01" / "gone.json").as_posix()
    elif plan_state == "cross_lane":
        foreign_root = tmp_path / "generated" / "other-run" if canonical_replay else tmp_path / "plans" / "R"
        foreign = foreign_root / "2026-01-01" / plan_path.name
        foreign.parent.mkdir(parents=True)
        foreign.write_bytes(plan_path.read_bytes())
        payload["source_plan_path"] = foreign.as_posix()
    AccountLedger(paths=AccountLedgerPaths(base_dir=account_root)).append_event(
        {
            "event_id": "research-fill",
            "event_time": "2026-01-06T09:30:00+08:00",
            "type": "fill",
            "payload": payload,
        }
    )
    snapshot = json.loads(
        (
            account_root
            / "account_snapshot_history"
            / "2026-01-05_account_snapshot.json"
        ).read_text(encoding="utf-8")
    )
    snapshot["as_of_date"] = "2026-01-06"
    monkeypatch.setattr(
        AccountSnapshotService,
        "validate_snapshot_provenance",
        lambda self, **kwargs: None,
    )
    assert account_timeline.validate_rolling_research_account_snapshot_provenance(
        account_root=account_root,
        snapshot=snapshot,
        as_of_date="2026-01-06",
        lane_id=lane_id,
    ) == expected_reason


def test_canonical_replay_account_accepts_only_its_dated_plan_root(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plan_root = tmp_path / "runtime_data" / "production_aligned_replay_generated_plans" / "run"
    account_root = plan_root / "research_accounting"
    plan_path = plan_root / "2026-01-05" / "trading_plan_stable.json"
    plan_path.parent.mkdir(parents=True)
    plan_path.write_text("{}\n", encoding="utf-8")

    resolved, error = _resolve_research_plan_reference(
        account_root=account_root,
        lane_id="R",
        source_plan_path=plan_path.as_posix(),
    )
    assert error is None
    assert resolved == plan_path.resolve()
    monkeypatch.chdir(tmp_path)
    for reference in (
        plan_path.relative_to(tmp_path).as_posix(),
        plan_path.relative_to(plan_root).as_posix(),
    ):
        assert _resolve_research_plan_reference(
            account_root=account_root, lane_id="F", source_plan_path=reference,
        ) == (plan_path.resolve(), None)

    sibling_path = (
        tmp_path
        / "runtime_data"
        / "production_aligned_replay_generated_plans"
        / "other-run"
        / "2026-01-05"
        / "trading_plan_stable.json"
    )
    sibling_path.parent.mkdir(parents=True)
    sibling_path.write_text("{}\n", encoding="utf-8")
    resolved, error = _resolve_research_plan_reference(
        account_root=account_root,
        lane_id="R",
        source_plan_path=sibling_path.as_posix(),
    )
    assert resolved is None
    assert error == "account_fill_research_plan_path_invalid"

    linked = plan_root / "2026-01-06" / plan_path.name
    linked.parent.mkdir()
    linked.symlink_to(sibling_path)
    assert _resolve_research_plan_reference(
        account_root=account_root, lane_id="R", source_plan_path=linked.as_posix(),
    ) == (None, "account_fill_research_plan_path_invalid")
    for relative in (
        "plans/R/2026-01-05/trading_plan_stable.json",
        "research_accounting/trading_plan_stable.json",
        "2026-01-05/account_snapshot_last.json",
        "2026-02-31/trading_plan_stable.json",
    ):
        invalid = plan_root / relative
        invalid.parent.mkdir(parents=True, exist_ok=True)
        invalid.write_text("{}\n", encoding="utf-8")
        assert _resolve_research_plan_reference(
            account_root=account_root, lane_id="R", source_plan_path=invalid.as_posix(),
        ) == (None, "account_fill_research_plan_path_invalid")

    resolved, error = _resolve_research_plan_reference(
        account_root=account_root,
        lane_id="A",
        source_plan_path=plan_path.as_posix(),
    )
    assert resolved is None
    assert error == "account_fill_research_plan_path_invalid"


def _dict(value: object) -> dict[str, object]:
    assert isinstance(value, Mapping)
    return dict(value)


def _number(value: object) -> float:
    assert isinstance(value, (int, float, str))
    return float(value)


def _empty_seats() -> dict[str, object]:
    return {
        trader: {
            "cash": 50000.0,
            "reserved_cash": 0.0,
            "deployable_cash": 50000.0,
            "positions": {},
            "purchase_lots": [],
        }
        for trader in ("stable", "trend", "opportunistic", "explorer")
    }


def test_architecture_migration_requires_formal_snapshot_provenance(tmp_path: Path) -> None:
    seed_root = tmp_path / "seed"
    _write_seed(seed_root)
    account_root = tmp_path / "accounts" / "A"
    with pytest.raises(ValueError, match="snapshot_seed_requires_formal_provenance"):
        prepare_rolling_research_account(
            seed_account_root=seed_root, output_root=account_root,
            first_day="2026-01-05", lane_id="A", copy_event_prefix=False,
        )
    assert not account_root.exists()


def _snapshot_seed_fixture(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    *, account_root: Path | None = None,
) -> tuple[Path, AccountSnapshotService]:
    class Prices:
        def get_stock_data(self, *args: object, **kwargs: object) -> pd.DataFrame:
            return pd.DataFrame(
                {"close": [10.0, 10.0]},
                index=pd.to_datetime(["2026-01-05", "2026-01-06"]),
            )

    monkeypatch.setattr(
        "zinfra.persistence.unified_data_manager.get_local_unified_data_manager",
        lambda: Prices(),
    )
    formal = tmp_path / "formal"
    formal.mkdir()
    (formal / "account_epoch.json").write_text(json.dumps({
        "schema_version": 1, "epoch_id": "formal_seed",
        "reset_at": "2026-01-02", "initial_capital": 200000.0,
    }), encoding="utf-8")
    ledger = AccountLedger(paths=AccountLedgerPaths(base_dir=formal))
    ledger.append_event({
        "event_id": "formal_seed_buy", "type": "fill",
        "event_time": "2026-01-05T09:30:00+08:00",
        "payload": {
            "symbol": "000001.SZ", "side": "buy", "quantity": 100.0,
            "price": 10.0, "fees_total": 1.0, "owner_trader": "stable",
            "seat_id": "stable", "policy_scope": "seat",
        },
    })
    formal_service = AccountSnapshotService(
        ledger=ledger, snapshot_paths=AccountSnapshotPaths(base_dir=formal),
    )
    assert formal_service.try_build_account_config(as_of_date="2026-01-05") is not None
    root = account_root if account_root is not None else tmp_path / "research/accounts/A"
    prepare_rolling_research_account(
        seed_account_root=formal, output_root=root, first_day="2026-01-05",
        lane_id="A", copy_event_prefix=False,
    )
    return root, AccountSnapshotService(
        ledger=AccountLedger(paths=AccountLedgerPaths(base_dir=root)),
        snapshot_paths=AccountSnapshotPaths(base_dir=root),
        seat_ids=("A",), aggregate_to_seat_id="A",
    )


def test_snapshot_seed_survives_next_day_and_sell_without_copying_fills(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    root, reducer = _snapshot_seed_fixture(tmp_path, monkeypatch)
    assert (root / "account_events.jsonl").read_text(encoding="utf-8") == ""
    seed_snapshot = json.loads(
        (root / "account_snapshot_history" / "2026-01-05_account_snapshot.json").read_text(
            encoding="utf-8"
        )
    )
    assert account_timeline.validate_rolling_research_account_snapshot_provenance(
        account_root=root,
        snapshot=seed_snapshot,
        as_of_date="2026-01-05",
        lane_id="A",
    ) is None
    day_one = reducer._try_build_snapshot(as_of_date="2026-01-05")
    day_two = reducer._try_build_snapshot(as_of_date="2026-01-06")
    day_one_payload = _dict(day_one)
    day_two_payload = _dict(day_two)
    for snapshot in (day_one_payload, day_two_payload):
        assert snapshot["status"] == "ok"
        assert snapshot["cash"] == pytest.approx(198999.0)
        assert snapshot["current_portfolio_value"] == pytest.approx(199999.0)
        assert _dict(snapshot["positions"])["000001.SZ"]
        assert _dict(_dict(snapshot["positions"])["000001.SZ"])["shares"] == 100.0
    day_one_positions = _dict(day_one_payload["positions"])
    day_two_positions = _dict(day_two_payload["positions"])
    assert _dict(day_one_positions["000001.SZ"])["sellable_shares"] == 0.0
    assert _dict(day_one_positions["000001.SZ"])["locked_shares_today"] == 100.0
    assert _dict(day_two_positions["000001.SZ"])["sellable_shares"] == 100.0
    reducer.ledger.append_event({
        "event_id": "a_sell_seed_lot", "type": "fill",
        "event_time": "2026-01-06T09:30:00+08:00",
        "payload": {
            "symbol": "000001.SZ", "side": "sell", "quantity": 100.0,
            "price": 10.0, "fees_total": 1.0, "owner_trader": "A",
            "seat_id": "A", "policy_scope": "global",
        },
    })
    sold = reducer._try_build_snapshot(as_of_date="2026-01-06")
    assert sold["status"] == "ok"
    assert sold["cash"] == pytest.approx(199998.0)
    assert sold["positions"] == {}
    assert sold["source_event_count"] == 1
    assert reducer._try_build_snapshot(as_of_date="2026-01-06") == sold


@pytest.mark.parametrize("initial_market", ["empty", "prior_only"])
@pytest.mark.parametrize("advance_mode", ["carry", "validated_hold"])
def test_a_carry_forward_waits_for_same_day_market_then_revalues_without_fills(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    initial_market: str,
    advance_mode: str,
) -> None:
    root, _ = _snapshot_seed_fixture(tmp_path, monkeypatch)
    prior_path = root / "account_snapshot_history/2026-01-05_account_snapshot.json"
    current_path = root / "account_snapshot_history/2026-01-06_account_snapshot.json"
    last_path = root / "account_snapshot_last.json"
    ledger_path = root / "account_events.jsonl"
    prior_bytes = prior_path.read_bytes()
    last_bytes = last_path.read_bytes() if last_path.exists() else None
    ledger_bytes = ledger_path.read_bytes()
    before = json.loads(prior_bytes)
    plan_root = tmp_path / "plans/A/validated/2026-01-05/request"
    plan_root.mkdir(parents=True)
    (plan_root / "trading_plan_final.json").write_text(
        json.dumps({
            "plan_metadata": {"cost_model": {"commission": 0.00012, "slippage": 0.0002}},
            "trading_plan": {"status": "no_orders", "orders": []},
        }),
        encoding="utf-8",
    )

    def advance() -> tuple[dict[str, object], dict[str, object]]:
        if advance_mode == "carry":
            return carry_forward_research_account_snapshot(
                account_root=root, prior_snapshot_date="2026-01-05",
                execution_date="2026-01-06", lane_id="A",
            )
        return append_prior_plan_fills_and_build_next_account_config(
            account_root=root, prior_plan_day_root=plan_root,
            prior_snapshot_date="2026-01-05", execution_date="2026-01-06",
            trader_types=[], lane_id="A",
        )

    frame = pd.DataFrame(
        {
            "open": [10.0], "high": [10.0], "low": [10.0],
            "close": [10.0], "volume": [100000.0], "pre_close": [10.0],
        },
        index=pd.to_datetime(["2026-01-05"]),
    )
    if initial_market == "empty":
        frame = frame.iloc[:0]

    class LocalMarket:
        def get_stock_data(self, *args: object, **kwargs: object) -> pd.DataFrame:
            return frame.copy()

    market = LocalMarket()
    monkeypatch.setattr(
        "zinfra.persistence.unified_data_manager.get_local_unified_data_manager",
        lambda: market,
    )
    monkeypatch.setattr(
        "zservices.trading.named_seat_order_execution.get_local_unified_data_manager",
        lambda: market,
    )
    monkeypatch.setattr(
        "zservices.trading.named_seat_order_execution.load_suspend_snapshot",
        lambda _day: {},
    )
    monkeypatch.setattr(
        "zservices.trading.named_seat_order_execution.load_stk_limit_snapshot",
        lambda _day: {},
    )
    with pytest.raises(ValueError):
        advance()
    assert not current_path.exists()
    assert prior_path.read_bytes() == prior_bytes
    assert (last_path.read_bytes() if last_path.exists() else None) == last_bytes
    assert ledger_path.read_bytes() == ledger_bytes

    frame = pd.DataFrame(
        {
            "open": [10.0, 11.0], "high": [10.0, 12.0], "low": [10.0, 11.0],
            "close": [10.0, 12.0], "volume": [100000.0, 100000.0],
            "pre_close": [10.0, 10.0],
        },
        index=pd.to_datetime(["2026-01-05", "2026-01-06"]),
    )
    config, execution = advance()
    snapshot = json.loads(current_path.read_text(encoding="utf-8"))
    assert snapshot["status"] == "ok"
    assert snapshot["cash"] == before["cash"]
    assert snapshot["positions"]["000001.SZ"]["shares"] == 100.0
    assert snapshot["positions"]["000001.SZ"]["market_price"] == 12.0
    assert snapshot["current_portfolio_value"] == pytest.approx(before["cash"] + 1200.0)
    assert config["total_value"] == snapshot["current_portfolio_value"]
    assert execution["appended_fill_count"] == 0
    if advance_mode == "carry":
        assert execution["plan_consumed"] is False
    assert ledger_path.read_bytes() == ledger_bytes
    assert prior_path.read_bytes() == prior_bytes
    assert not (root.parent.parent / "execution_market_snapshots").exists()


def test_a_partial_adjustment_waits_for_unchanged_holding_price_before_any_fill(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading.named_seat_order_execution import (
        build_named_seat_execution_market_snapshot,
    )
    from zui.pages.trading_plan_page import _load_ai_account_readout

    root, _ = _snapshot_seed_fixture(
        tmp_path, monkeypatch, account_root=tmp_path / "ai_trading/runtime/accounts/A",
    )
    monkeypatch.chdir(tmp_path)
    ledger_path = root / "account_events.jsonl"
    ledger_bytes = ledger_path.read_bytes()
    current_path = root / "account_snapshot_history/2026-01-06_account_snapshot.json"
    holding_ready = False

    class LocalMarket:
        def get_stock_data(self, symbol: str, **kwargs: object) -> pd.DataFrame:
            dates = ["2026-01-05", "2026-01-06"]
            closes = [10.0, 12.0] if symbol == "000001.SZ" else [10.0, 10.0]
            frame = pd.DataFrame(
                {"open": [10.0, 10.0], "high": closes, "low": [10.0, 10.0],
                 "close": closes, "volume": [100000.0, 100000.0],
                 "pre_close": [10.0, 10.0]},
                index=pd.to_datetime(dates),
            )
            return frame if symbol != "000001.SZ" or holding_ready else frame.iloc[:1]

    market = LocalMarket()
    monkeypatch.setattr(
        "zinfra.persistence.unified_data_manager.get_local_unified_data_manager",
        lambda: market,
    )
    monkeypatch.setattr(
        "zservices.trading.named_seat_order_execution.get_local_unified_data_manager",
        lambda: market,
    )
    monkeypatch.setattr(
        "zservices.trading.named_seat_order_execution.load_suspend_snapshot",
        lambda _day: {},
    )
    monkeypatch.setattr(
        "zservices.trading.named_seat_order_execution.load_stk_limit_snapshot",
        lambda _day: {},
    )
    frozen_market = build_named_seat_execution_market_snapshot(
        symbols=["000002.SZ"], plan_date="2026-01-05", execution_date="2026-01-06",
    )
    frozen_market_bytes = json.dumps(frozen_market, sort_keys=True)
    plan_root = root.parents[1] / "plans/A/validated/2026-01-05/request"
    plan_root.mkdir(parents=True)
    (plan_root / "trading_plan_final.json").write_text(
        json.dumps({
            "plan_metadata": {"cost_model": {"commission": 0.00012, "slippage": 0.0}},
            "trading_plan": {"status": "success", "orders": [{
                "symbol": "000002.SZ", "side": "buy", "quantity": 100.0, "price": 10.0,
            }]},
        }),
        encoding="utf-8",
    )

    def advance() -> tuple[dict[str, object], dict[str, object]]:
        return append_prior_plan_fills_and_build_next_account_config(
            account_root=root, prior_plan_day_root=plan_root,
            prior_snapshot_date="2026-01-05", execution_date="2026-01-06",
            trader_types=[], lane_id="A", execution_market_snapshot=frozen_market,
        )

    with pytest.raises(ValueError):
        advance()
    assert ledger_path.read_bytes() == ledger_bytes
    assert not current_path.exists()
    pending = _load_ai_account_readout(requested_as_of_date="2026-01-06")
    assert pending["status"] == "history_missing"
    assert pending["rows"] == []
    assert "cash" not in pending

    holding_ready = True
    assert json.dumps(frozen_market, sort_keys=True) == frozen_market_bytes
    frozen_market = build_named_seat_execution_market_snapshot(
        symbols=["000001.SZ", "000002.SZ"], plan_date="2026-01-05", execution_date="2026-01-06",
    )
    frozen_market_bytes = json.dumps(frozen_market, sort_keys=True)
    config, execution = advance()
    positions = _dict(config["positions"])
    assert _dict(positions["000001.SZ"])["shares"] == 100.0
    assert _dict(positions["000001.SZ"])["market_price"] == 12.0
    assert _dict(positions["000002.SZ"])["shares"] == 100.0
    assert _dict(positions["000002.SZ"])["market_price"] == 10.0
    assert execution["appended_fill_count"] == 1
    events = AccountLedger(paths=AccountLedgerPaths(base_dir=root)).load_events()
    assert len(events) == 1
    fill = _dict(events[0]["payload"])
    assert fill["symbol"] == "000002.SZ"
    assert config["cash"] == pytest.approx(198999.0 - 1000.0 - _number(fill["fees_total"]))
    assert config["total_value"] == pytest.approx(_number(config["cash"]) + 2200.0)
    assert json.dumps(frozen_market, sort_keys=True) == frozen_market_bytes

    snapshot = json.loads(current_path.read_text(encoding="utf-8"))
    readout = _load_ai_account_readout(requested_as_of_date="2026-01-06")
    assert readout["status"] == "ok"
    assert readout["as_of_date"] == "2026-01-06"
    assert readout["epoch_id"] == snapshot["epoch_id"]
    assert readout["cash"] == pytest.approx(_number(config["cash"]))
    assert readout["current_portfolio_value"] == pytest.approx(_number(config["total_value"]))
    raw_rows = readout["rows"]
    assert isinstance(raw_rows, list)
    rows = {row["symbol"]: row for item in raw_rows if (row := _dict(item))}
    assert rows["000001.SZ"]["sellable_shares"] == 100.0
    assert rows["000002.SZ"]["shares"] == 100.0
    assert rows["000002.SZ"]["sellable_shares"] == 0.0

    completed_ledger = ledger_path.read_bytes()
    retried_config, retried_execution = advance()
    assert retried_execution["appended_fill_count"] == 0
    assert ledger_path.read_bytes() == completed_ledger
    assert len(AccountLedger(paths=AccountLedgerPaths(base_dir=root)).load_events()) == 1
    assert retried_config["cash"] == config["cash"]
    assert retried_config["total_value"] == config["total_value"]
    assert _load_ai_account_readout(requested_as_of_date="2026-01-06")["rows"] == readout["rows"]


def test_a_carry_forward_accepts_prior_close_only_for_confirmed_suspension(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root, _ = _snapshot_seed_fixture(tmp_path, monkeypatch)
    ledger_path = root / "account_events.jsonl"
    ledger_bytes = ledger_path.read_bytes()

    class LocalMarket:
        def get_stock_data(self, *args: object, **kwargs: object) -> pd.DataFrame:
            return pd.DataFrame(
                {"open": [10.0], "high": [10.0], "low": [10.0],
                 "close": [10.0], "volume": [100000.0], "pre_close": [10.0]},
                index=pd.to_datetime(["2026-01-05"]),
            )

    market = LocalMarket()
    monkeypatch.setattr(
        "zinfra.persistence.unified_data_manager.get_local_unified_data_manager",
        lambda: market,
    )
    monkeypatch.setattr(
        "zservices.trading.named_seat_order_execution.get_local_unified_data_manager",
        lambda: market,
    )
    monkeypatch.setattr(
        "zservices.trading.named_seat_order_execution.load_suspend_snapshot",
        lambda day: {"000001.SZ": {}} if day == "20260106" else {},
    )
    monkeypatch.setattr(
        "zservices.trading.named_seat_order_execution.load_stk_limit_snapshot",
        lambda _day: {},
    )
    config, execution = carry_forward_research_account_snapshot(
        account_root=root, prior_snapshot_date="2026-01-05",
        execution_date="2026-01-06", lane_id="A",
    )
    assert config["total_value"] == pytest.approx(199999.0)
    positions = _dict(config["positions"])
    assert _dict(positions["000001.SZ"])["market_price"] == 10.0
    assert execution["appended_fill_count"] == 0
    assert ledger_path.read_bytes() == ledger_bytes


def test_empty_a_carry_forward_does_not_require_market_data(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seed_root = tmp_path / "seed"
    _write_seed(seed_root)
    root = tmp_path / "accounts/A"
    prepare_rolling_research_account(
        seed_account_root=seed_root, output_root=root,
        first_day="2026-01-05", lane_id="A",
    )
    ledger_path = root / "account_events.jsonl"
    ledger_bytes = ledger_path.read_bytes()
    monkeypatch.setattr(
        "zinfra.persistence.unified_data_manager.get_local_unified_data_manager",
        lambda: pytest.fail("empty account must not require valuation prices"),
    )
    monkeypatch.setattr(
        "zservices.trading.named_seat_order_execution.get_local_unified_data_manager",
        lambda: pytest.fail("empty account must not require execution market data"),
    )
    config, execution = carry_forward_research_account_snapshot(
        account_root=root, prior_snapshot_date="2026-01-05",
        execution_date="2026-01-06", lane_id="A",
    )
    assert config["cash"] == 200000.0
    assert config["positions"] == {}
    assert config["total_value"] == 200000.0
    assert execution["appended_fill_count"] == 0
    assert ledger_path.read_bytes() == ledger_bytes


def test_old_zero_event_position_snapshot_is_not_a_valid_seed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    root, reducer = _snapshot_seed_fixture(tmp_path, monkeypatch)
    snapshot = reducer._try_build_snapshot(as_of_date="2026-01-05")
    path = root / "account_epoch.json"
    epoch = json.loads(path.read_text(encoding="utf-8"))
    epoch.pop("initial_state")
    epoch.pop("seed_mode")
    path.write_text(json.dumps(epoch), encoding="utf-8")
    assert reducer.validate_snapshot_provenance(
        snapshot=snapshot, as_of_date="2026-01-05", require_provenance=True,
    ) == "account_snapshot_initial_state_missing"


@pytest.mark.parametrize("failure", ["digest", "missing_lots", "formal"])
def test_snapshot_seed_rejects_corrupt_or_formal_seed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str,
) -> None:
    root, reducer = _snapshot_seed_fixture(tmp_path, monkeypatch)
    path = root / "account_epoch.json"
    epoch = json.loads(path.read_text(encoding="utf-8"))
    if failure == "digest":
        epoch["initial_state_digest"] = "bad"
    elif failure == "missing_lots":
        epoch["initial_state"]["seats"]["stable"]["positions"]["000001.SZ"]["purchase_lots"] = []
        epoch["initial_state_digest"] = account_timeline._digest_payload(epoch["initial_state"])
    else:
        epoch["research_only"] = False
    path.write_text(json.dumps(epoch), encoding="utf-8")
    snapshot = reducer._try_build_snapshot(as_of_date="2026-01-06")
    assert snapshot["status"] == "error"
    reasons = snapshot.get("reasons")
    assert isinstance(reasons, list)
    assert any("account_snapshot_seed" in str(reason) for reason in reasons)
    assert reducer.ledger.load_events() == []


def _write_seed(seed_root: Path) -> None:
    history = seed_root / "account_snapshot_history"
    history.mkdir(parents=True)
    history.joinpath("2026-01-05_account_snapshot.json").write_text(
        json.dumps(
            {
                "as_of_date": "2026-01-05",
                "timezone": "Asia/Shanghai",
                "status": "ok",
                "cash": 200000.0,
                "current_portfolio_value": 200000.0,
                "peak_portfolio_value": 200000.0,
                "day_start_portfolio_value": 200000.0,
                "intraday_peak_portfolio_value": 200000.0,
                "positions": {},
                "seat_cash_by_id": {
                    trader: 50000.0
                    for trader in ("stable", "trend", "opportunistic", "explorer")
                },
                "seat_reserved_cash_by_id": {
                    trader: 0.0
                    for trader in ("stable", "trend", "opportunistic", "explorer")
                },
                "seat_deployable_cash_by_id": {
                    trader: 50000.0
                    for trader in ("stable", "trend", "opportunistic", "explorer")
                },
                "seats": _empty_seats(),
                "evidence": {
                    "source": "max_position_size_offline_compare.research_initial_cash",
                    "research_only": True,
                    "not_governed_safe": True,
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )


@pytest.mark.parametrize("case", ["a_final_without_orders", "a_legacy_without_orders", "f_without_orders"])
def test_plan_order_adaptation_preserves_fallback_and_cost_boundaries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, case: str,
) -> None:
    lane = "F" if case == "f_without_orders" else "A"
    seed_root = tmp_path / "seed"
    account_root = tmp_path / "account" / lane
    _write_seed(seed_root)
    prepare_rolling_research_account(
        seed_account_root=seed_root, output_root=account_root,
        first_day="2026-01-05", lane_id=lane,
    )
    before = {p.relative_to(account_root): p.read_bytes() for p in account_root.rglob("*") if p.is_file()}
    plan_root = tmp_path / "plans"
    plan_root.mkdir()
    cost = {"commission": 0.0001, "slippage": 0.0002}
    legacy = {
        "plan_metadata": {"cost_model": cost},
        "trading_plan": {"orders": [None, {"symbol": "000003.SZ", "owner_trader": "trend", "seat_id": "stable"}]},
    }
    (plan_root / "trading_plan_stable.json").write_text(json.dumps(legacy), encoding="utf-8")
    (plan_root / "trading_plan_trend.json").write_text(json.dumps({"trading_plan": {}}), encoding="utf-8")
    final = {"plan_metadata": {"cost_model": cost}, "trading_plan": {}} if case == "a_final_without_orders" else {}
    (plan_root / "trading_plan_final.json").write_text(json.dumps(final), encoding="utf-8")
    observed: list[dict[str, object]] = []

    class ExecutionObserved(RuntimeError):
        pass

    def capture_execution(**kwargs: object) -> dict[str, object]:
        rows = kwargs["orders"]
        assert isinstance(rows, list)
        observed.extend(_dict(row) for row in rows)
        raise ExecutionObserved()

    monkeypatch.setattr(account_timeline, "execute_named_seat_orders_at_open", capture_execution)
    expected = ValueError if lane == "F" else ExecutionObserved
    with pytest.raises(expected):
        append_prior_plan_fills_and_build_next_account_config(
            account_root=account_root, prior_plan_day_root=plan_root,
            prior_snapshot_date="2026-01-05", execution_date="2026-01-06",
            trader_types=["default", "stable", "trend"], lane_id=lane,
        )
    if case == "a_legacy_without_orders":
        assert len(observed) == 1
        assert observed[0]["owner_trader"] == observed[0]["seat_id"] == "A"
        assert observed[0]["source_plan_path"] == (plan_root / "trading_plan_stable.json").as_posix()
        assert len(str(observed[0]["source_plan_sha256"])) == 64
    else:
        assert observed == []
    assert before == {p.relative_to(account_root): p.read_bytes() for p in account_root.rglob("*") if p.is_file()}


def _write_track_plan(*, root: Path, track: str) -> Path:
    plan_day_root = root / track / "2026-01-05"
    plan_day_root.mkdir(parents=True)
    plan_day_root.joinpath("trading_plan_stable.json").write_text(
        json.dumps(
            {
                "plan_metadata": {
                    "cost_model": {
                        "model_id": "cn_a_stock_v0",
                        "commission": 0.0001,
                        "slippage": 0.0002,
                    }
                },
                "trading_plan": {
                    "orders": [
                        {
                            "symbol": TRACK_SYMBOLS[track],
                            "action": "buy",
                            "quantity": TRACK_QUANTITIES[track],
                            "price": 10.0,
                            "seat_id": "stable",
                            "owner_trader": "stable",
                        }
                    ]
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return plan_day_root


@pytest.mark.parametrize(
    "invalid_cost_model",
    [
        None,
        {},
        {"slippage": 0.0002},
        {"commission": 0.0001},
        {"commission": "bad", "slippage": 0.0002},
        {"commission": -1.0, "slippage": 0.0002},
        {"commission": float("nan"), "slippage": 0.0002},
        {"commission": float("inf"), "slippage": 0.0002},
        {"commission": True, "slippage": 0.0002},
        {"commission": 0.0001, "slippage": "bad"},
        {"commission": 0.0001, "slippage": -1.0},
        {"commission": 0.0001, "slippage": float("nan")},
        {"commission": 0.0001, "slippage": float("inf")},
        {"commission": 0.0001, "slippage": False},
    ],
)
def test_a_execution_uses_unified_final_when_seat_views_have_no_orders(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    invalid_cost_model: object,
) -> None:
    class _DataManager:
        def get_stock_data(self, *args: object, **kwargs: object) -> pd.DataFrame:
            return pd.DataFrame(
                {
                    "open": [10.0, 10.0],
                    "high": [10.2, 10.2],
                    "low": [9.8, 9.8],
                    "close": [10.0, 10.0],
                    "volume": [100000.0, 100000.0],
                    "pre_close": [10.0, 10.0],
                },
                index=pd.to_datetime(["2026-01-05", "2026-01-06"]),
            )

    monkeypatch.setattr(
        "zinfra.persistence.unified_data_manager.get_local_unified_data_manager",
        lambda: _DataManager(),
    )
    seed_root = tmp_path / "seed"
    account_root = tmp_path / "accounts" / "A"
    plan_root = tmp_path / "plans" / "A" / "2026-01-05"
    _write_seed(seed_root)
    prepare_rolling_research_account(
        seed_account_root=seed_root,
        output_root=account_root,
        first_day="2026-01-05",
        lane_id="A",
    )
    cost_model = {
        "model_id": "cn_a_stock_v0",
        "commission": 0.0001,
        "slippage": 0.0002,
    }
    plan_root.mkdir(parents=True)
    for trader in ("stable", "trend", "opportunistic", "explorer"):
        plan_root.joinpath(f"trading_plan_{trader}.json").write_text(
            json.dumps(
                {
                    "plan_metadata": {"cost_model": cost_model},
                    "trading_plan": {"orders": []},
                }
            ),
            encoding="utf-8",
        )
    final_path = plan_root / "trading_plan_final.json"
    final_path.write_text(
        json.dumps(
            {
                "plan_metadata": {"cost_model": cost_model},
                "trading_plan": {
                    "orders": [
                        {
                            "symbol": "000003.SZ",
                            "action": "buy",
                            "quantity": 300,
                            "price": 10.0,
                            "seat_id": "A",
                            "owner_trader": "A",
                        }
                    ]
                },
            }
        ),
        encoding="utf-8",
    )

    valid_plan_bytes = final_path.read_bytes()
    invalid_plan = json.loads(valid_plan_bytes)
    invalid_plan["plan_metadata"]["cost_model"] = invalid_cost_model
    final_path.write_text(json.dumps(invalid_plan), encoding="utf-8")
    account_before = {
        path.relative_to(account_root): path.read_bytes()
        for path in account_root.rglob("*")
        if path.is_file()
    }

    def _unexpected_execution(**kwargs: object) -> dict[str, object]:
        pytest.fail("Invalid plan costs reached the executor")

    with monkeypatch.context() as patch:
        patch.setattr(account_timeline, "execute_named_seat_orders_at_open", _unexpected_execution)
        with pytest.raises(ValueError, match="rolling_research_account_plan_cost_model"):
            append_prior_plan_fills_and_build_next_account_config(
                account_root=account_root,
                prior_plan_day_root=plan_root,
                prior_snapshot_date="2026-01-05",
                execution_date="2026-01-06",
                trader_types=["stable", "trend", "opportunistic", "explorer"],
                lane_id="A",
            )
    assert {
        path.relative_to(account_root): path.read_bytes()
        for path in account_root.rglob("*")
        if path.is_file()
    } == account_before
    final_path.write_bytes(valid_plan_bytes)

    _, execution = append_prior_plan_fills_and_build_next_account_config(
        account_root=account_root,
        prior_plan_day_root=plan_root,
        prior_snapshot_date="2026-01-05",
        execution_date="2026-01-06",
        trader_types=["stable", "trend", "opportunistic", "explorer"],
        lane_id="A",
        execution_market_snapshot={
            "schema_version": "named_seat_execution_market_snapshot_v1",
            "plan_date": "2026-01-05",
            "execution_date": "2026-01-06",
            "daily_by_symbol": {
                "000003.SZ": {
                    "symbol": "000003.SZ",
                    "open": 10.0,
                    "high": 10.2,
                    "low": 9.8,
                    "close": 10.0,
                    "volume": 100000.0,
                    "previous_close": 10.0,
                }
            },
            "limits": {"000003.SZ": {"up_limit": 11.0, "down_limit": 9.0}},
            "suspended_symbols": [],
            "calendar": {"trading_days": ["2026-01-05", "2026-01-06"]},
        },
    )

    assert execution["appended_fill_count"] == 1
    fills = [
        event
        for event in AccountLedger(
            paths=AccountLedgerPaths(base_dir=account_root)
        ).load_events()
        if event.get("type") == "fill"
    ]
    assert len(fills) == 1
    payload = _dict(fills[0]["payload"])
    assert payload["seat_id"] == "A"
    assert payload["owner_trader"] == "A"
    assert payload["policy_scope"] == "global"
    assert payload["source_plan_path"] == final_path.as_posix()


@pytest.mark.parametrize("invalid_payload", [{}, {"plan_metadata": {}}, {"plan_metadata": {"cost_model": {"commission": -1, "slippage": 0.0002}}}])
def test_plan_cost_model_rejects_invalid_member_even_with_valid_plan(
    invalid_payload: dict[str, object],
) -> None:
    valid: dict[str, object] = {"plan_metadata": {"cost_model": {"commission": 0.0001, "slippage": 0.0002}}}
    for payloads in ([valid, invalid_payload], [invalid_payload, valid]):
        with pytest.raises(ValueError, match="rolling_research_account_plan_cost_model"):
            account_timeline._resolve_plan_cost_model(payloads)


def test_plan_cost_model_requires_explicit_consistent_costs() -> None:
    with pytest.raises(ValueError, match="rolling_research_account_plan_cost_model"):
        account_timeline._resolve_plan_cost_model([])
    zero = {"plan_metadata": {"cost_model": {"commission": 0, "slippage": 0}}}
    assert account_timeline._resolve_plan_cost_model([zero, zero]) == (0.0, 0.0)
    numeric_strings = {"plan_metadata": {"cost_model": {"commission": "0.0001", "slippage": "0.0002"}}}
    assert account_timeline._resolve_plan_cost_model([numeric_strings]) == (0.0001, 0.0002)
    with pytest.raises(ValueError, match="rolling_research_account_plan_cost_model_mismatch"):
        account_timeline._resolve_plan_cost_model([zero, numeric_strings])


@pytest.mark.parametrize("canonical_replay", [False, True])
def test_two_day_fra_fixture_reads_each_tracks_own_account_for_second_day_raw(
    tmp_path: Path,
    monkeypatch,
    canonical_replay: bool,
) -> None:
    class _DataManager:
        def get_stock_data(self, *args: object, **kwargs: object) -> pd.DataFrame:
            return pd.DataFrame(
                {
                    "open": [10.0, 10.0],
                    "high": [10.2, 10.2],
                    "low": [9.8, 9.8],
                    "close": [10.0, 10.0],
                    "volume": [100000.0, 100000.0],
                    "pre_close": [10.0, 10.0],
                },
                index=pd.to_datetime(["2026-01-05", "2026-01-06"]),
            )

    monkeypatch.setattr(
        "zinfra.persistence.unified_data_manager.get_local_unified_data_manager",
        lambda: _DataManager(),
    )
    monkeypatch.setattr(
        "zservices.trading.named_seat_order_execution.get_local_unified_data_manager",
        lambda: _DataManager(),
    )
    monkeypatch.setattr(
        "zservices.trading.named_seat_order_execution.load_stk_limit_snapshot",
        lambda _day: {
            symbol: {"up_limit": 11.0, "down_limit": 9.0}
            for symbol in TRACK_SYMBOLS.values()
        },
    )
    monkeypatch.setattr(
        "zservices.trading.named_seat_order_execution.load_suspend_snapshot",
        lambda _day: set(),
    )

    seed_root = tmp_path / "seed"
    _write_seed(seed_root)
    account_configs: dict[str, dict[str, object]] = {}
    execution_summaries: dict[str, dict[str, object]] = {}
    account_roots: dict[str, Path] = {}
    plan_roots: dict[str, Path] = {}
    for track in TRACKS:
        use_flat_layout = canonical_replay and track in {"F", "R"}
        account_root = (
            tmp_path / "generated" / track / "research_accounting"
            if use_flat_layout
            else tmp_path / "accounts" / track
        )
        account_roots[track] = account_root
        prepare_rolling_research_account(
            seed_account_root=seed_root,
            output_root=account_root,
            first_day="2026-01-05",
            lane_id=track,
        )
        plan_day_root = _write_track_plan(
            root=tmp_path / ("generated" if use_flat_layout else "plans"),
            track=track,
        )
        plan_roots[track] = plan_day_root
        foreign_plan_root = tmp_path / "foreign" / track / "2026-01-05"
        foreign_plan_root.mkdir(parents=True)
        for plan_file in plan_day_root.glob("*.json"):
            (foreign_plan_root / plan_file.name).write_bytes(plan_file.read_bytes())
        account_before = {
            path.relative_to(account_root): path.read_bytes()
            for path in account_root.rglob("*") if path.is_file()
        }
        with pytest.raises(ValueError, match="fill_plan_path_invalid"):
            append_prior_plan_fills_and_build_next_account_config(
                account_root=account_root, prior_plan_day_root=foreign_plan_root,
                prior_snapshot_date="2026-01-05", execution_date="2026-01-06",
                trader_types=["stable"], lane_id=track,
            )
        assert {
            path.relative_to(account_root): path.read_bytes()
            for path in account_root.rglob("*") if path.is_file()
        } == account_before
        account_config, summary = append_prior_plan_fills_and_build_next_account_config(
            account_root=account_root,
            prior_plan_day_root=plan_day_root,
            prior_snapshot_date="2026-01-05",
            execution_date="2026-01-06",
            trader_types=["stable"],
            lane_id=track,
        )
        account_configs[track] = account_config
        execution_summaries[track] = summary
        # The writer's result must be consumable through the public reader,
        # not just through its own in-memory return value.
        ledger_path = account_root / "account_events.jsonl"
        ledger_before = ledger_path.read_bytes()
        first_read = build_account_config_from_rolling_snapshot(
            account_root=account_root, as_of_date="2026-01-06", lane_id=track,
        )
        second_read = build_account_config_from_rolling_snapshot(
            account_root=account_root, as_of_date="2026-01-06", lane_id=track,
        )
        assert first_read == second_read
        assert first_read["cash"] == account_config["cash"]
        assert first_read["positions"] == account_config["positions"]
        _, retried = append_prior_plan_fills_and_build_next_account_config(
            account_root=account_root, prior_plan_day_root=plan_day_root,
            prior_snapshot_date="2026-01-05", execution_date="2026-01-06",
            trader_types=["stable"], lane_id=track,
        )
        assert retried["appended_fill_count"] == 0
        assert ledger_path.read_bytes() == ledger_before

    assert all(summary["appended_fill_count"] == 1 for summary in execution_summaries.values())
    for track in TRACKS:
        events = AccountLedger(
            paths=AccountLedgerPaths(base_dir=account_roots[track])
        ).load_events()
        fills = [event for event in events if event.get("type") == "fill"]
        assert len(fills) == 1
        payload = _dict(fills[0]["payload"])
        assert payload["source_scope"] == "research_track_plan"
        assert payload["source_epoch_id"]
        assert payload["source_plan_date"] == "2026-01-05"
        assert payload["source_execution_date"] == "2026-01-06"
        assert payload["source_plan_path"] == (
            plan_roots[track] / "trading_plan_stable.json"
        ).as_posix()
        assert len(str(payload["source_plan_sha256"])) == 64
    observed_positions: dict[str, set[str]] = {}
    for track, account_config in account_configs.items():
        seats = _dict(account_config["seats"])
        seat_id = "A" if track == "A" else "stable"
        stable = _dict(seats[seat_id])
        positions = _dict(stable["positions"])
        observed_positions[track] = set(positions)
        assert account_config["source"] == f"ssot({account_roots[track].as_posix()})"
        assert str(account_config["research_root"]).replace("\\", "/") == (
            account_roots[track]
        ).as_posix()
    assert observed_positions == {
        "F": {TRACK_SYMBOLS["F"]},
        "R": {TRACK_SYMBOLS["R"]},
        "A": {TRACK_SYMBOLS["A"]},
    }

    captured_inputs: dict[str, dict[str, object]] = {}

    def _predict_rows(**kwargs: object) -> dict[str, object]:
        portfolio_context = _dict(kwargs.get("portfolio_context"))
        seat_state = _dict(portfolio_context.get("seat_state_snapshot"))
        track = str(seat_state.get("track_id") or "")
        owned = _dict(kwargs.get("owned_symbol_positions"))
        captured_inputs[track] = {
            "portfolio_context": portfolio_context,
            "owned_symbol_positions": owned,
        }
        symbol = next(iter(owned))
        return {
            "rows": [
                {
                    "symbol": symbol,
                    "target_position": 0.20,
                    "rl_target_position_seat_local": 0.20,
                    "rl_current_position_seat_local": 0.10,
                    "seat_to_account_position_scale": 0.25,
                    "action_hint": "hold",
                    "has_position": True,
                    "confidence": 0.60,
                    "effective_selection_score": 0.70,
                }
            ],
            "diagnostics": {
                "active_symbols": [symbol],
                "artifact_id": "fixture",
                "rl_artifact_id": "fixture",
            },
        }

    monkeypatch.setattr(
        "zservices.trading.trading_plan_generation_service_modules."
        "trading_plan_generation_service_trader_rl_serving.predict_trader_rl_target_rows",
        _predict_rows,
    )
    raw_symbols: dict[str, set[str]] = {}
    for track, account_config in account_configs.items():
        seats = _dict(account_config["seats"])
        seat_id = "A" if track == "A" else "stable"
        stable = _dict(seats[seat_id])
        owned_positions = _dict(stable["positions"])
        signals, _ = build_trader_signals_from_rl_serving(
            trader_type="stable",
            as_of_date="2026-01-06",
            cfg=SimpleNamespace(
                max_orders_per_trader=8,
                trader_rl_serving_registry_path="fixture_registry_not_read.json",
            ),
            ranked_symbols=list(owned_positions),
            selection_scores_raw={},
            effective_scores={symbol: 0.7 for symbol in owned_positions},
            symbol_to_df={},
            portfolio_context={
                "seat_state_snapshot": {
                    "track_id": track,
                    "seats": {"stable": stable},
                }
            },
            owned_symbol_positions={
                symbol: _dict(position)
                for symbol, position in owned_positions.items()
            },
        )
        raw_symbols[track] = set(signals)

    assert set(captured_inputs) == set(TRACKS)
    assert raw_symbols == observed_positions
    for track in TRACKS:
        captured_owned = _dict(captured_inputs[track]["owned_symbol_positions"])
        assert set(captured_owned) == observed_positions[track]
        assert all(
            symbol not in captured_owned
            for other_track, symbols in observed_positions.items()
            if other_track != track
            for symbol in symbols
        )


def test_nonempty_formal_seed_keeps_holdings_and_uses_research_provenance(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _DataManager:
        def get_stock_data(self, *args: object, **kwargs: object) -> pd.DataFrame:
            _ = (args, kwargs)
            return pd.DataFrame(
                {
                    "open": [10.0, 10.0],
                    "high": [10.2, 10.2],
                    "low": [9.8, 9.8],
                    "close": [10.0, 10.0],
                    "volume": [100000.0, 100000.0],
                    "pre_close": [10.0, 10.0],
                },
                index=pd.to_datetime(["2026-01-05", "2026-01-06"]),
            )

    monkeypatch.setattr(
        "zinfra.persistence.unified_data_manager.get_local_unified_data_manager",
        lambda: _DataManager(),
    )
    monkeypatch.setattr(
        "zservices.trading.named_seat_order_execution.get_local_unified_data_manager",
        lambda: _DataManager(),
    )

    seed_root = tmp_path / "runtime_data" / "accounting"
    seed_root.mkdir(parents=True)
    formal_epoch_id = "formal_seed_20260105"
    seed_root.joinpath("account_epoch.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "epoch_id": formal_epoch_id,
                "reset_at": "2026-01-05T00:00:00+08:00",
                "initial_capital": 200000.0,
            }
        ),
        encoding="utf-8",
    )
    source_ledger = AccountLedger(paths=AccountLedgerPaths(base_dir=seed_root))
    source_ledger.append_event(
        {
            "event_id": "formal-seed-fill",
            "event_time": "2026-01-05T09:30:00+08:00",
            "type": "fill",
            "payload": {
                "symbol": "000001.SZ",
                "side": "buy",
                "quantity": 100.0,
                "price": 10.0,
                "fees_total": 0.0,
                "owner_trader": "stable",
                "seat_id": "stable",
                "policy_scope": "seat",
                "source_scope": "official_team_plan",
                "source_epoch_id": formal_epoch_id,
                "source_plan_date": "2026-01-02",
                "source_execution_date": "2026-01-05",
                "source_plan_path": "reports/trader_plans/2026-01-02/trading_plan_final.json",
                "source_plan_sha256": "a" * 64,
            },
        }
    )
    source_ledger.append_event(
        {
            "event_id": "formal-seed-receipt",
            "event_time": "2026-01-05T09:31:00+08:00",
            "type": "execution_receipt",
            "payload": {
                "source_scope": "official_team_plan",
                "source_epoch_id": formal_epoch_id,
                "source_plan_date": "2026-01-02",
                "source_execution_date": "2026-01-05",
                "source_plan_path": "reports/trader_plans/2026-01-02/trading_plan_final.json",
                "source_plan_sha256": "a" * 64,
                "execution_semantics": "named_seat_t1_open_paper_venue_v1",
                "order_count": 1,
                "fill_count": 1,
                "rejected_count": 0,
            },
        }
    )
    source_service = AccountSnapshotService(
        ledger=source_ledger,
        snapshot_paths=AccountSnapshotPaths(base_dir=seed_root),
        timezone="Asia/Shanghai",
    )
    assert source_service.try_build_account_config(as_of_date="2026-01-05") is not None

    account_root = tmp_path / "research" / "accounts" / "A"
    prepare_rolling_research_account(
        seed_account_root=seed_root,
        output_root=account_root,
        first_day="2026-01-05",
        lane_id="A",
    )
    seed_snapshot_path = (
        account_root
        / "account_snapshot_history"
        / "2026-01-05_account_snapshot.json"
    )
    account_inputs, identity, blockers = build_ai_trading_decision_account_input(
        project_root=tmp_path,
        a_track_account_root=account_root,
        a_track_account_snapshot_path=seed_snapshot_path,
        as_of_date="2026-01-05",
    )
    assert blockers == []
    assert identity["lane_id"] == "A"
    raw_stable_positions = _dict(account_inputs["stable"])["positions"]
    assert isinstance(raw_stable_positions, list)
    stable_positions = _dict(raw_stable_positions[0])
    assert stable_positions["symbol"] == "000001.SZ"
    cloned_events = AccountLedger(
        paths=AccountLedgerPaths(base_dir=account_root)
    ).load_events()
    assert len(cloned_events) == 2
    assert all(
        _dict(event["payload"])["source_scope"] == "official_team_plan"
        for event in cloned_events
    )
    # Seed events retain the formal epoch that produced them.  The research
    # epoch is carried by the account identity and is only used for fills
    # generated after the seed boundary; rewriting seed provenance would make
    # a formal event appear to originate in the research lane.
    assert all(
        _dict(event["payload"])["source_epoch_id"] == formal_epoch_id
        for event in cloned_events
    )

    empty_plan_root = tmp_path / "plans" / "2026-01-05"
    empty_plan_root.mkdir(parents=True)
    with pytest.raises(ValueError, match="rolling_research_account_plan_cost_model_missing"):
        append_prior_plan_fills_and_build_next_account_config(
            account_root=account_root,
            prior_plan_day_root=empty_plan_root,
            prior_snapshot_date="2026-01-05",
            execution_date="2026-01-06",
            trader_types=[],
            lane_id="A",
        )
    # An explicit no-order plan still freezes costs; a missing plan cannot
    # substitute current defaults when exercising the execution writer.
    empty_plan_root.joinpath("trading_plan_final.json").write_text(
        json.dumps({
            "plan_metadata": {"cost_model": {"commission": 0.00012, "slippage": 0.0002}},
            "trading_plan": {"orders": []},
        }),
        encoding="utf-8",
    )
    next_config, execution = append_prior_plan_fills_and_build_next_account_config(
        account_root=account_root,
        prior_plan_day_root=empty_plan_root,
        prior_snapshot_date="2026-01-05",
        execution_date="2026-01-06",
        trader_types=[],
        lane_id="A",
    )
    assert execution["appended_fill_count"] == 0
    assert str(next_config["research_root"]).replace("\\", "/") == account_root.as_posix()
    next_positions = _dict(_dict(_dict(next_config["seats"])["A"])["positions"])
    assert set(next_positions) == {"000001.SZ"}
    next_snapshot_path = (
        account_root
        / "account_snapshot_history"
        / "2026-01-06_account_snapshot.json"
    )
    _, next_identity, next_blockers = build_ai_trading_decision_account_input(
        project_root=tmp_path,
        a_track_account_root=account_root,
        a_track_account_snapshot_path=next_snapshot_path,
        as_of_date="2026-01-06",
    )
    assert next_blockers == []
    assert next_identity["epoch_id"] == identity["epoch_id"]


def test_research_account_root_cannot_be_shared_across_lanes(tmp_path: Path) -> None:
    seed_root = tmp_path / "seed"
    account_root = tmp_path / "accounts" / "shared"
    _write_seed(seed_root)
    prepare_rolling_research_account(
        seed_account_root=seed_root,
        output_root=account_root,
        first_day="2026-01-05",
        lane_id="F",
    )

    with pytest.raises(ValueError, match="rolling_research_account_output_root_incompatible"):
        prepare_rolling_research_account(
            seed_account_root=seed_root,
            output_root=account_root,
            first_day="2026-01-05",
            lane_id="R",
        )
    with pytest.raises(ValueError, match="rolling_research_account_identity_mismatch"):
        build_account_config_from_rolling_snapshot(
            account_root=account_root,
            as_of_date="2026-01-05",
            lane_id="A",
        )
    with pytest.raises(ValueError, match="rolling_research_account_identity_mismatch"):
        append_prior_plan_fills_and_build_next_account_config(
            account_root=account_root,
            prior_plan_day_root=tmp_path / "unused",
            prior_snapshot_date="2026-01-05",
            execution_date="2026-01-06",
            trader_types=["stable"],
            lane_id="R",
        )


def test_research_account_resume_rejects_changed_seed_state_with_same_value(
    tmp_path: Path,
) -> None:
    seed_root = tmp_path / "seed"
    account_root = tmp_path / "accounts" / "R"
    _write_seed(seed_root)
    prepare_rolling_research_account(
        seed_account_root=seed_root,
        output_root=account_root,
        first_day="2026-01-05",
        lane_id="R",
    )
    seed_path = seed_root / "account_snapshot_history" / "2026-01-05_account_snapshot.json"
    changed_seed = json.loads(seed_path.read_text(encoding="utf-8"))
    changed_seed["positions"] = {
        "000001.SZ": {"shares": 100.0, "cost_price": 10.0}
    }
    changed_seed["seats"]["stable"]["positions"] = {
        "000001.SZ": {"shares_total": 100.0, "cost_price": 10.0}
    }
    seed_path.write_text(json.dumps(changed_seed, ensure_ascii=False), encoding="utf-8")

    with pytest.raises(ValueError, match="rolling_research_account_output_root_incompatible"):
        prepare_rolling_research_account(
            seed_account_root=seed_root,
            output_root=account_root,
            first_day="2026-01-05",
            lane_id="R",
        )


def test_research_account_rejects_legacy_v1_identity(tmp_path: Path) -> None:
    account_root = tmp_path / "legacy"
    _write_seed(account_root)
    (account_root / "account_epoch.json").write_text(
        json.dumps(
            {
                "epoch_id": "research_formal_current_20260105",
                "source": "production_aligned_replay.rolling_research_initial_seed_v1",
                "research_only": True,
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="rolling_research_account_identity_mismatch"):
        build_account_config_from_rolling_snapshot(
            account_root=account_root,
            as_of_date="2026-01-05",
            lane_id="F",
        )


@pytest.mark.parametrize("relative_root", ["accounting", "accounting/research_child"])
def test_research_account_public_entries_reject_formal_accounting_tree(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    relative_root: str,
) -> None:
    formal_root = tmp_path / "runtime_data" / "accounting"
    formal_root.mkdir(parents=True)
    monkeypatch.setattr(account_timeline, "FORMAL_ACCOUNTING_ROOT", formal_root)
    account_root = tmp_path / "runtime_data" / relative_root

    with pytest.raises(ValueError, match="rolling_research_account_formal_root_forbidden"):
        prepare_rolling_research_account(
            seed_account_root=tmp_path / "unused_seed",
            output_root=account_root,
            first_day="2026-01-05",
            lane_id="F",
        )
    with pytest.raises(ValueError, match="rolling_research_account_formal_root_forbidden"):
        build_account_config_from_rolling_snapshot(
            account_root=account_root,
            as_of_date="2026-01-05",
            lane_id="F",
        )
    with pytest.raises(ValueError, match="rolling_research_account_formal_root_forbidden"):
        append_prior_plan_fills_and_build_next_account_config(
            account_root=account_root,
            prior_plan_day_root=tmp_path / "unused_plan",
            prior_snapshot_date="2026-01-05",
            execution_date="2026-01-06",
            trader_types=["stable"],
            lane_id="F",
        )
    with pytest.raises(ValueError, match="rolling_research_account_formal_root_forbidden"):
        carry_forward_research_account_snapshot(
            account_root=account_root,
            prior_snapshot_date="2026-01-05",
            execution_date="2026-01-06",
            lane_id="F",
        )


def test_research_account_rejects_symlink_into_formal_accounting_tree(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    formal_root = tmp_path / "runtime_data" / "accounting"
    formal_root.mkdir(parents=True)
    monkeypatch.setattr(account_timeline, "FORMAL_ACCOUNTING_ROOT", formal_root)
    linked_root = tmp_path / "research_link"
    try:
        linked_root.symlink_to(formal_root, target_is_directory=True)
    except OSError:
        pytest.skip("directory symlink is unavailable")

    with pytest.raises(ValueError, match="rolling_research_account_formal_root_forbidden"):
        prepare_rolling_research_account(
            seed_account_root=tmp_path / "unused_seed",
            output_root=linked_root,
            first_day="2026-01-05",
            lane_id="A",
        )


def _prepare_a_receipt_case(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, quantities: tuple[int, ...],
    suspended: tuple[str, ...] = (),
) -> tuple[Path, Path, dict[str, object]]:
    class _DataManager:
        def get_stock_data(self, *args: object, **kwargs: object) -> pd.DataFrame:
            return pd.DataFrame(
                {"open": [10.0, 10.0], "high": [10.2, 10.2], "low": [9.8, 9.8],
                 "close": [10.0, 10.0], "volume": [100000.0, 100000.0],
                 "pre_close": [10.0, 10.0]},
                index=pd.to_datetime(["2026-01-05", "2026-01-06"]),
            )

    monkeypatch.setattr(
        "zinfra.persistence.unified_data_manager.get_local_unified_data_manager",
        lambda: _DataManager(),
    )
    seed_root = tmp_path / "seed"
    account_root = tmp_path / "accounts" / "A"
    plan_root = tmp_path / "plans" / "A" / "2026-01-05"
    _write_seed(seed_root)
    prepare_rolling_research_account(
        seed_account_root=seed_root, output_root=account_root,
        first_day="2026-01-05", lane_id="A",
    )
    symbols = [f"00000{index + 1}.SZ" for index in range(len(quantities))]
    plan_root.mkdir(parents=True)
    (plan_root / "trading_plan_final.json").write_text(json.dumps({
        "execution_allowed": True,
        "plan_metadata": {"as_of_date": "2026-01-05", "cost_model": {
            "model_id": "cn_a_stock_v0", "commission": 0.0001, "slippage": 0.0002,
        }},
        "trading_plan": {"orders": [
            {"symbol": symbol, "action": "buy", "quantity": quantity,
             "price": 10.0, "owner_trader": "A", "seat_id": "A"}
            for symbol, quantity in zip(symbols, quantities, strict=True)
        ]},
    }), encoding="utf-8")
    market: dict[str, object] = {
        "schema_version": "named_seat_execution_market_snapshot_v1",
        "plan_date": "2026-01-05", "execution_date": "2026-01-06",
        "daily_by_symbol": {
            symbol: {"symbol": symbol, "open": 10.0, "high": 10.2, "low": 9.8,
                     "close": 10.0, "volume": 100000.0, "previous_close": 10.0}
            for symbol in symbols
        },
        "limits": {symbol: {"up_limit": 11.0, "down_limit": 9.0} for symbol in symbols},
        "suspended_symbols": list(suspended),
        "calendar": {"trading_days": ["2026-01-05", "2026-01-06"]},
    }
    return account_root, plan_root, market


def _advance_a_receipt_case(
    account_root: Path, plan_root: Path, market: Mapping[str, object],
) -> tuple[dict[str, object], dict[str, object]]:
    return append_prior_plan_fills_and_build_next_account_config(
        account_root=account_root, prior_plan_day_root=plan_root,
        prior_snapshot_date="2026-01-05", execution_date="2026-01-06",
        trader_types=[], lane_id="A", execution_market_snapshot=market,
    )


@pytest.mark.parametrize("snapshot_failure", [False, True])
def test_unified_a_frozen_close_drives_snapshot_and_receipt_recovery(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, snapshot_failure: bool,
) -> None:
    account_root, plan_root, market = _prepare_a_receipt_case(
        tmp_path, monkeypatch, quantities=(100,),
    )
    daily = _dict(market["daily_by_symbol"])
    daily["000001.SZ"] = {**_dict(daily["000001.SZ"]), "close": 11.0, "high": 11.0}
    market["daily_by_symbol"] = daily

    class ForbiddenLiveMarket:
        def get_stock_data(self, *args: object, **kwargs: object) -> pd.DataFrame:
            pytest.fail("Explicit frozen A valuation must not reread mutable prices")

    monkeypatch.setattr(
        "zinfra.persistence.unified_data_manager.get_local_unified_data_manager",
        lambda: ForbiddenLiveMarket(),
    )
    if snapshot_failure:
        with monkeypatch.context() as patch:
            patch.setattr(AccountSnapshotService, "try_build_account_config", lambda *args, **kwargs: None)
            with pytest.raises(ValueError, match="next_snapshot_not_ready"):
                _advance_a_receipt_case(account_root, plan_root, market)
        monkeypatch.setattr(account_timeline, "execute_named_seat_orders_at_open",
                            lambda **kwargs: pytest.fail("Receipt recovery must not reexecute"))
    config, summary = _advance_a_receipt_case(account_root, plan_root, market)
    snapshot = json.loads((account_root / "account_snapshot_history/2026-01-06_account_snapshot.json").read_text(encoding="utf-8"))
    assert snapshot["evidence"]["prices_used"] == {"000001.SZ": 11.0}
    assert snapshot["positions"]["000001.SZ"]["market_price"] == 11.0
    assert snapshot["current_portfolio_value"] == pytest.approx(snapshot["cash"] + 1100.0)
    assert config["total_value"] == pytest.approx(200099.7)
    assert summary["appended_fill_count"] == (0 if snapshot_failure else 1)
    before = _account_file_bytes(account_root)
    monkeypatch.setattr(account_timeline, "execute_named_seat_orders_at_open",
                        lambda **kwargs: pytest.fail("Completed receipt must not reexecute"))
    _, repeated = _advance_a_receipt_case(account_root, plan_root, market)
    assert repeated["appended_fill_count"] == 0
    assert _account_file_bytes(account_root) == before


@pytest.mark.parametrize("invalid_input", ["changed", "missing"])
def test_unified_a_receipt_recovery_requires_original_frozen_market(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, invalid_input: str,
) -> None:
    account_root, plan_root, market = _prepare_a_receipt_case(
        tmp_path, monkeypatch, quantities=(100,),
    )
    with monkeypatch.context() as patch:
        patch.setattr(AccountSnapshotService, "try_build_account_config", lambda *args, **kwargs: None)
        with pytest.raises(ValueError, match="next_snapshot_not_ready"):
            _advance_a_receipt_case(account_root, plan_root, market)
    before = _account_file_bytes(account_root)
    monkeypatch.setattr(account_timeline, "execute_named_seat_orders_at_open",
                        lambda **kwargs: pytest.fail("Mismatched receipt input must not execute"))
    monkeypatch.setattr(account_timeline, "_require_holding_market_for_day",
                        lambda **kwargs: pytest.fail("Mismatched receipt input must not read live"))
    if invalid_input == "changed":
        daily = _dict(market["daily_by_symbol"])
        daily["000001.SZ"] = {**_dict(daily["000001.SZ"]), "close": 11.0, "high": 11.0}
        market["daily_by_symbol"] = daily
    with pytest.raises(ValueError, match="(snapshot|market|identity)"):
        append_prior_plan_fills_and_build_next_account_config(
            account_root=account_root, prior_plan_day_root=plan_root,
            prior_snapshot_date="2026-01-05", execution_date="2026-01-06",
            trader_types=[], lane_id="A",
            execution_market_snapshot=None if invalid_input == "missing" else market,
        )
    assert _account_file_bytes(account_root) == before


@pytest.mark.parametrize("invalid_holding", ["missing", "suspended_without_bar"])
def test_unified_a_frozen_holding_coverage_fails_before_any_append(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, invalid_holding: str,
) -> None:
    account_root, plan_root, market = _prepare_a_receipt_case(
        tmp_path, monkeypatch, quantities=(100,),
    )
    _advance_a_receipt_case(account_root, plan_root, market)
    next_plan_root = plan_root.parent / "2026-01-06"
    next_plan_root.mkdir()
    plan = json.loads((plan_root / "trading_plan_final.json").read_text(encoding="utf-8"))
    plan["plan_metadata"]["as_of_date"] = "2026-01-06"
    plan["trading_plan"]["orders"][0]["symbol"] = "000002.SZ"
    (next_plan_root / "trading_plan_final.json").write_text(json.dumps(plan), encoding="utf-8")
    row = {**_dict(_dict(market["daily_by_symbol"])["000001.SZ"]), "symbol": "000002.SZ"}
    next_market = {**market, "plan_date": "2026-01-06", "execution_date": "2026-01-07",
                   "calendar": {"trading_days": ["2026-01-06", "2026-01-07"]},
                   "daily_by_symbol": {"000002.SZ": row},
                   "limits": {"000002.SZ": {"up_limit": 11.0, "down_limit": 9.0}}}
    if invalid_holding == "suspended_without_bar":
        next_market["daily_by_symbol"]["000001.SZ"] = {
            "symbol": "000001.SZ", "open": 1.0, "high": 1.0, "low": 1.0,
            "close": 1.0, "previous_close": 1.0, "volume": 0.0, "suspended_without_bar": True,
        }
        next_market["suspended_symbols"] = ["000001.SZ"]
    before = _account_file_bytes(account_root)
    with pytest.raises(ValueError, match="(coverage_missing|frozen_valuation_price_unavailable)"):
        append_prior_plan_fills_and_build_next_account_config(
            account_root=account_root, prior_plan_day_root=next_plan_root,
            prior_snapshot_date="2026-01-06", execution_date="2026-01-07",
            trader_types=[], lane_id="A", execution_market_snapshot=next_market,
        )
    assert _account_file_bytes(account_root) == before
    assert not (account_root / "account_snapshot_history/2026-01-07_account_snapshot.json").exists()


def _account_file_bytes(account_root: Path) -> dict[Path, bytes]:
    return {path.relative_to(account_root): path.read_bytes()
            for path in account_root.rglob("*") if path.is_file()}


def _a_receipt_forward_evidence(
    account_root: Path, plan_root: Path, monkeypatch: pytest.MonkeyPatch,
) -> tuple[dict[str, object], bool]:
    monkeypatch.setattr(
        forward_evaluation, "validate_ai_execution_selection_open_timing", lambda **kwargs: None,
    )
    return forward_evaluation._a_execution_evidence(
        account_root=account_root, selected_root=plan_root,
        plan_day="2026-01-05", outcome_day="2026-01-06",
        research_root=account_root.parent.parent,
        selection={"selection_source": "validated", "execution_allowed": True},
    )


@pytest.mark.parametrize(
    ("quantities", "suspended", "fill_count", "rejected_count", "partial_count"),
    [
        ((), (), 0, 0, 0),
        ((100,), ("000001.SZ",), 0, 1, 0),
        ((100,), (), 1, 0, 0),
        ((30000,), (), 1, 0, 1),
        ((100, 100), ("000002.SZ",), 1, 1, 0),
    ],
)
def test_unified_a_receipt_real_execution_is_durable_and_repeatable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, quantities: tuple[int, ...],
    suspended: tuple[str, ...], fill_count: int, rejected_count: int, partial_count: int,
) -> None:
    account_root, plan_root, market = _prepare_a_receipt_case(
        tmp_path, monkeypatch, quantities=quantities, suspended=suspended,
    )
    config, summary = _advance_a_receipt_case(account_root, plan_root, market)
    ledger = AccountLedger(paths=AccountLedgerPaths(base_dir=account_root))
    events = ledger.load_events()
    receipts = [event for event in events if event["type"] == "execution_receipt"]
    fills = [event for event in events if event["type"] == "fill"]
    assert len(receipts) == 1
    assert len(fills) == fill_count
    receipt = _dict(receipts[0]["payload"])
    assert receipt["order_count"] == len(quantities)
    assert receipt["fill_count"] == fill_count
    assert receipt["rejected_count"] == rejected_count
    assert receipt["partial_fill_count"] == partial_count
    assert receipt["source_scope"] == "research_track_plan"
    assert receipt["execution_scope"] == "unified_a_account"
    assert summary["appended_fill_count"] == fill_count
    assert summary["rejected_order_count"] == rejected_count
    assert summary["partial_fill_count"] == partial_count
    evidence, allowed = _a_receipt_forward_evidence(account_root, plan_root, monkeypatch)
    assert allowed is True
    assert evidence["status"] == "execution_receipt_observed"
    assert evidence["valid"] is True
    if partial_count:
        filled_quantity = _number(_dict(fills[0]["payload"])["quantity"])
        assert 0 < filled_quantity < quantities[0]
        assert filled_quantity % 100 == 0
        assert _number(config["cash"]) >= 0
    snapshot = json.loads((account_root / "account_snapshot_history"
                           / "2026-01-06_account_snapshot.json").read_text(encoding="utf-8"))
    assert account_timeline.validate_rolling_research_account_snapshot_provenance(
        account_root=account_root, snapshot=snapshot, as_of_date="2026-01-06", lane_id="A",
    ) is None
    before = _account_file_bytes(account_root)
    monkeypatch.setattr(
        account_timeline, "execute_named_seat_orders_at_open",
        lambda **kwargs: pytest.fail("Completed A receipt must not execute again"),
    )
    monkeypatch.setattr(
        account_timeline, "_require_holding_market_for_day",
        lambda **kwargs: pytest.fail("Completed A receipt must not reread holding prices"),
    )
    _, repeated = _advance_a_receipt_case(account_root, plan_root, market)
    assert repeated["appended_fill_count"] == 0
    assert repeated["rejected_order_count"] == rejected_count
    assert repeated["partial_fill_count"] == partial_count
    assert _account_file_bytes(account_root) == before


@pytest.mark.parametrize("suspended", [(), ("000001.SZ",)])
@pytest.mark.parametrize("legacy_quantity", [False, True])
def test_unified_a_receipt_recovers_snapshot_failure_without_reexecution(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, suspended: tuple[str, ...],
    legacy_quantity: bool,
) -> None:
    account_root, plan_root, market = _prepare_a_receipt_case(
        tmp_path, monkeypatch, quantities=(100,), suspended=suspended,
    )
    with monkeypatch.context() as patch:
        patch.setattr(AccountSnapshotService, "try_build_account_config", lambda *args, **kwargs: None)
        with pytest.raises(ValueError, match="next_snapshot_not_ready"):
            _advance_a_receipt_case(account_root, plan_root, market)
    events_path = account_root / "account_events.jsonl"
    if legacy_quantity:
        import hashlib
        events = [json.loads(line) for line in events_path.read_text().splitlines()]
        receipt = next(event["payload"] for event in events if event["type"] == "execution_receipt")
        identity = receipt["execution_input_identity"]
        identity.pop("digest")
        identity.pop("buy_quantity_contract_version")
        identity["digest"] = hashlib.sha256(json.dumps(
            identity, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False,
        ).encode()).hexdigest()
        for event in events:
            if event["type"] == "fill":
                event["payload"]["execution_input_digest"] = identity["digest"]
        events_path.write_text("".join(json.dumps(event) + "\n" for event in events))
    ledger_bytes = events_path.read_bytes()
    assert sum(event["type"] == "execution_receipt" for event in
               AccountLedger(paths=AccountLedgerPaths(base_dir=account_root)).load_events()) == 1
    assert not (account_root / "account_snapshot_history" / "2026-01-06_account_snapshot.json").exists()
    monkeypatch.setattr(
        account_timeline, "execute_named_seat_orders_at_open",
        lambda **kwargs: pytest.fail("Durable A receipt must restore snapshot without execution"),
    )
    _, summary = _advance_a_receipt_case(account_root, plan_root, market)
    assert summary["appended_fill_count"] == 0
    assert summary["rejected_order_count"] == len(suspended)
    assert events_path.read_bytes() == ledger_bytes
    assert (account_root / "account_snapshot_history" / "2026-01-06_account_snapshot.json").exists()


def test_unified_a_fill_prefix_without_receipt_fails_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    account_root, plan_root, market = _prepare_a_receipt_case(
        tmp_path, monkeypatch, quantities=(100,),
    )
    original_append = AccountLedger.append_events_atomically

    def persist_only_first_fill(self: AccountLedger, events: object) -> int:
        assert isinstance(events, list)
        assert events[0]["type"] == "fill"
        original_append(self, [events[0]])
        raise RuntimeError("injected_after_fill_prefix")

    with monkeypatch.context() as patch:
        patch.setattr(AccountLedger, "append_events_atomically", persist_only_first_fill)
        with pytest.raises(RuntimeError, match="injected_after_fill_prefix"):
            _advance_a_receipt_case(account_root, plan_root, market)
    before = _account_file_bytes(account_root)
    monkeypatch.setattr(
        account_timeline, "execute_named_seat_orders_at_open",
        lambda **kwargs: pytest.fail("Incomplete A slot must not execute again"),
    )
    with pytest.raises(ValueError, match="incomplete_slot"):
        _advance_a_receipt_case(account_root, plan_root, market)
    assert _account_file_bytes(account_root) == before


def test_unified_a_final_drift_during_execution_does_not_write_account(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    account_root, plan_root, market = _prepare_a_receipt_case(
        tmp_path, monkeypatch, quantities=(100,),
    )
    original_execute = account_timeline.execute_named_seat_orders_at_open
    before = _account_file_bytes(account_root)

    def execute_then_change_final(**kwargs: object) -> dict[str, object]:
        result = original_execute(**kwargs)
        final_path = plan_root / "trading_plan_final.json"
        plan = json.loads(final_path.read_text(encoding="utf-8"))
        plan["trading_plan"]["orders"] = []
        final_path.write_text(json.dumps(plan), encoding="utf-8")
        return result

    monkeypatch.setattr(account_timeline, "execute_named_seat_orders_at_open", execute_then_change_final)
    with pytest.raises(ValueError, match="(hash|changed|drift|identity)"):
        _advance_a_receipt_case(account_root, plan_root, market)
    assert _account_file_bytes(account_root) == before


@pytest.mark.parametrize("invalid_field", [
    "epoch", "hash", "count", "input_digest", "missing", "date", "path",
    "schema", "required_digest", "plan_set",
])
def test_unified_a_generated_receipt_forward_evidence_rejects_tampering(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, invalid_field: str,
) -> None:
    account_root, plan_root, market = _prepare_a_receipt_case(
        tmp_path, monkeypatch, quantities=(100,), suspended=("000001.SZ",),
    )
    _advance_a_receipt_case(account_root, plan_root, market)
    events_path = account_root / "account_events.jsonl"
    events = [json.loads(line) for line in events_path.read_text(encoding="utf-8").splitlines()]
    receipt = next(event for event in events if event["type"] == "execution_receipt")
    if invalid_field == "epoch":
        receipt["payload"]["source_epoch_id"] = "foreign-epoch"
    elif invalid_field == "hash":
        receipt["payload"]["source_plan_sha256"] = "b" * 64
    elif invalid_field == "count":
        receipt["payload"]["rejected_count"] = 0
    elif invalid_field == "input_digest":
        receipt["payload"]["execution_input_identity"]["digest"] = "c" * 64
    elif invalid_field == "date":
        receipt["payload"]["source_execution_date"] = "2026-01-07"
    elif invalid_field == "path":
        receipt["payload"]["source_plan_path"] = (plan_root / "trading_plan_stable.json").as_posix()
    elif invalid_field in {"schema", "required_digest", "plan_set"}:
        identity = receipt["payload"]["execution_input_identity"]
        identity.pop("digest")
        if invalid_field == "schema":
            identity["market_snapshot_schema_version"] = "old_schema"
        elif invalid_field == "required_digest":
            identity.pop("daily_digest")
        else:
            identity["plan_set_digest"] = "d" * 64
        identity["digest"] = account_timeline._digest_payload(identity)
    else:
        events.remove(receipt)
    events_path.write_text("".join(json.dumps(event) + "\n" for event in events), encoding="utf-8")
    before = _account_file_bytes(account_root)
    evidence, allowed = _a_receipt_forward_evidence(account_root, plan_root, monkeypatch)
    assert allowed is True
    assert evidence["valid"] is False
    assert evidence["status"] == (
        "missing_corresponding_fill" if invalid_field == "missing" else "invalid_execution_receipt"
    )
    assert _account_file_bytes(account_root) == before


@pytest.mark.parametrize("malformed_order", [None, {"quantity": 0}, {"action": "invalid"}])
def test_unified_a_malformed_final_order_does_not_write_account(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, malformed_order: object,
) -> None:
    account_root, plan_root, market = _prepare_a_receipt_case(
        tmp_path, monkeypatch, quantities=(100,),
    )
    final_path = plan_root / "trading_plan_final.json"
    plan = json.loads(final_path.read_text(encoding="utf-8"))
    if isinstance(malformed_order, dict):
        plan["trading_plan"]["orders"][0].update(malformed_order)
    else:
        plan["trading_plan"]["orders"] = [malformed_order]
    final_path.write_text(json.dumps(plan), encoding="utf-8")
    before = _account_file_bytes(account_root)
    monkeypatch.setattr(
        account_timeline, "execute_named_seat_orders_at_open",
        lambda **kwargs: pytest.fail("Malformed final must fail before execution"),
    )
    with pytest.raises(ValueError, match="order"):
        _advance_a_receipt_case(account_root, plan_root, market)
    assert _account_file_bytes(account_root) == before


@pytest.mark.parametrize("execution_allowed", [False, None])
def test_unified_a_receipt_does_not_override_nonexecutable_selection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, execution_allowed: object,
) -> None:
    account_root, plan_root, market = _prepare_a_receipt_case(
        tmp_path, monkeypatch, quantities=(100,), suspended=("000001.SZ",),
    )
    _advance_a_receipt_case(account_root, plan_root, market)
    selection: dict[str, object] = {"selection_source": "validated"}
    if execution_allowed is not None:
        selection["execution_allowed"] = execution_allowed
    monkeypatch.setattr(
        forward_evaluation, "validate_ai_execution_selection_open_timing", lambda **kwargs: None,
    )
    before = _account_file_bytes(account_root)
    evidence, allowed = forward_evaluation._a_execution_evidence(
        account_root=account_root, selected_root=plan_root,
        plan_day="2026-01-05", outcome_day="2026-01-06",
        research_root=tmp_path, selection=selection,
    )
    assert allowed is False
    assert evidence["status"] == "not_required_execution_not_allowed"
    assert _account_file_bytes(account_root) == before


def test_unified_a_matched_fill_cannot_mask_invalid_receipt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    account_root, plan_root, market = _prepare_a_receipt_case(
        tmp_path, monkeypatch, quantities=(100,),
    )
    _advance_a_receipt_case(account_root, plan_root, market)
    events_path = account_root / "account_events.jsonl"
    events = [json.loads(line) for line in events_path.read_text(encoding="utf-8").splitlines()]
    next(event for event in events if event["type"] == "execution_receipt")["payload"]["fill_count"] = 0
    events_path.write_text("".join(json.dumps(event) + "\n" for event in events), encoding="utf-8")
    before = _account_file_bytes(account_root)
    evidence, allowed = _a_receipt_forward_evidence(account_root, plan_root, monkeypatch)
    assert allowed is True
    assert evidence["matched_fill_count"] == 1
    assert evidence["status"] == "invalid_execution_receipt"
    assert evidence["valid"] is False
    assert _account_file_bytes(account_root) == before


def test_unified_a_shadow_recovers_snapshot_written_before_enrichment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    account_root, plan_root, market = _prepare_a_receipt_case(
        tmp_path, monkeypatch, quantities=(100,), suspended=("000001.SZ",),
    )
    selection_path = tmp_path / "execution_selections" / "A" / "2026-01-06.json"
    selection_path.parent.mkdir(parents=True)
    selection_path.write_text(json.dumps({
        "selection_source": "validated", "execution_allowed": True,
    }), encoding="utf-8")
    monkeypatch.setattr(shadow_service, "_load_sealed_selection_plan_root", lambda **kwargs: plan_root)
    monkeypatch.setattr(shadow_service, "_ensure_selection_for_account_advance", lambda **kwargs: None)

    def advance_shadow() -> tuple[dict[str, object], dict[str, object]]:
        return shadow_service._ensure_lane_account_for_day(
            project_root=tmp_path, research_root=tmp_path, seed_account_root=tmp_path / "seed",
            lane_id="A", as_of_date="2026-01-06", previous_as_of_date="2026-01-05",
            execution_market_snapshot=market,
        )

    def fail_enrichment(**kwargs: object) -> None:
        raise RuntimeError("injected_before_snapshot_enrichment")

    with monkeypatch.context() as patch:
        patch.setattr(account_timeline, "_write_research_snapshot_once", fail_enrichment)
        with pytest.raises(RuntimeError, match="injected_before_snapshot_enrichment"):
            advance_shadow()
    snapshot_path = account_root / "account_snapshot_history" / "2026-01-06_account_snapshot.json"
    assert snapshot_path.is_file()
    ledger_bytes = (account_root / "account_events.jsonl").read_bytes()
    monkeypatch.setattr(
        account_timeline, "execute_named_seat_orders_at_open",
        lambda **kwargs: pytest.fail("A shadow retry must recover persisted receipt"),
    )
    _, recovered = advance_shadow()
    assert _dict(recovered["execution"])["appended_fill_count"] == 0
    assert _dict(recovered["execution"])["rejected_order_count"] == 1
    assert (account_root / "account_events.jsonl").read_bytes() == ledger_bytes
    before = _account_file_bytes(account_root)
    _, repeated = advance_shadow()
    assert repeated["status"] == "already_advanced"
    assert _dict(repeated["execution"])["rejected_order_count"] == 1
    assert _account_file_bytes(account_root) == before


@pytest.mark.parametrize("quantities", [(), (100,)])
def test_a_retry_after_latest_publish_interruption(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, quantities: tuple[int, ...],
) -> None:
    account, plan, market = _prepare_a_receipt_case(tmp_path, monkeypatch, quantities=quantities)
    last = account / "account_snapshot_last.json"
    history = account / "account_snapshot_history/2026-01-06_account_snapshot.json"
    ledger = account / "account_events.jsonl"
    before_last = last.read_bytes() if last.is_file() else None
    replace = Path.replace

    def fail_last(source: Path, target: Path) -> Path:
        if target.resolve() == last.resolve():
            raise OSError("latest publication interrupted")
        return replace(source, target)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "replace", fail_last)
        with pytest.raises(OSError, match="latest publication interrupted"):
            _advance_a_receipt_case(account, plan, market)
    assert (last.read_bytes() if last.is_file() else None) == before_last
    assert history.is_file()
    before_ledger = ledger.read_bytes()
    receipt = account_timeline.load_unified_a_execution_receipt(
        account_root=account, plan_root=plan, plan_date="2026-01-05", execution_date="2026-01-06"
    )
    assert receipt is not None and receipt["fill_count"] == len(quantities)

    # Retry uses the same outer account reader, then the lane resolver. The sealed
    # selection is provided by the fixture, with the original plan and real ledger.
    build_account_config_from_rolling_snapshot(account_root=account, as_of_date="2026-01-06", lane_id="A")
    selection = shadow_service._selection_path(research_root=tmp_path, execution_date="2026-01-06")
    selection.parent.mkdir(parents=True)
    selection.write_text(json.dumps({"selection_source": "validated", "execution_allowed": True}))
    monkeypatch.setattr(shadow_service, "_load_sealed_selection_plan_root", lambda **kwargs: plan)
    monkeypatch.setattr(shadow_service, "_ensure_selection_for_account_advance", lambda **kwargs: None)
    monkeypatch.setattr(
        account_timeline, "execute_named_seat_orders_at_open",
        lambda **kwargs: pytest.fail("Completed receipt must not be matched again"),
    )
    args = {
        "project_root": tmp_path,
        "research_root": tmp_path,
        "seed_account_root": tmp_path / "seed",
        "lane_id": "A",
        "as_of_date": "2026-01-06",
        "previous_as_of_date": "2026-01-05",
        "execution_market_snapshot": market,
    }
    config, step = shadow_service._ensure_lane_account_for_day(**args)
    assert step["status"] == "advanced"
    assert step["execution"]["appended_fill_count"] == 0
    assert config["as_of_date"] == json.loads(last.read_bytes())["as_of_date"] == "2026-01-06"
    assert ledger.read_bytes() == before_ledger
    snapshots = _account_file_bytes(account)
    _, repeated = shadow_service._ensure_lane_account_for_day(**args)
    assert repeated["status"] == "already_advanced"
    assert _account_file_bytes(account) == snapshots
