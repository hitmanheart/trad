"""
文件路径：tests/unit/zservices/trading/test_named_seat_order_execution.py
文件名：test_named_seat_order_execution.py
文件职责：验证 named-seat 冻结市场事实、输入身份和 F/R/A 账户隔离语义。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from copy import deepcopy

import pytest

from zservices.trading import named_seat_order_execution as execution

SYMBOL = "000001.SZ"
PLAN_DATE = "2026-01-05"
EXECUTION_DATE = "2026-01-06"


def _require_dict(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    return value


def _require_float(value: object) -> float:
    assert isinstance(value, (int, float))
    assert not isinstance(value, bool)
    return float(value)


def _snapshot() -> dict[str, object]:
    return {
        "schema_version": execution.NAMED_SEAT_EXECUTION_MARKET_SNAPSHOT_SCHEMA_VERSION,
        "plan_date": PLAN_DATE,
        "execution_date": EXECUTION_DATE,
        "daily_by_symbol": {
            SYMBOL: {
                "symbol": SYMBOL,
                "open": 10.0,
                "high": 10.2,
                "low": 9.8,
                "close": 10.1,
                "volume": 100000.0,
                "previous_close": 9.9,
            }
        },
        "limits": {SYMBOL: {"up_limit": 10.89, "down_limit": 8.91}},
        "suspended_symbols": [],
        "calendar": {"trading_days": [PLAN_DATE, EXECUTION_DATE]},
    }


def _orders() -> list[dict[str, object]]:
    return [
        {
            "symbol": SYMBOL,
            "action": "buy",
            "quantity": 100.0,
            "price": 9.9,
            "owner_trader": "stable",
            "seat_id": "stable",
        }
    ]


def _execute(
    *,
    snapshot: Mapping[str, object] | None = None,
    provider: execution.NamedSeatExecutionMarketSnapshotProvider | None = None,
    cash: float = 50000.0,
) -> dict[str, object]:
    return execution.execute_named_seat_orders_at_open(
        prior_snapshot={
            "as_of_date": PLAN_DATE,
            "seat_cash_by_id": {"stable": cash},
            "positions": {},
        },
        orders=_orders(),
        plan_date=PLAN_DATE,
        execution_date=EXECUTION_DATE,
        commission=0.00012,
        slippage=0.0002,
        execution_market_snapshot=snapshot,
        execution_market_snapshot_provider=provider,
    )


def _forbid_default_market_reads(monkeypatch: pytest.MonkeyPatch) -> None:
    def _unexpected(*_args: object, **_kwargs: object) -> object:
        raise AssertionError("explicit frozen snapshot must bypass default market readers")

    monkeypatch.setattr(execution, "get_local_unified_data_manager", _unexpected)
    monkeypatch.setattr(execution, "load_stk_limit_snapshot", _unexpected)
    monkeypatch.setattr(execution, "load_suspend_snapshot", _unexpected)


def test_frozen_execution_input_identity_is_stable_and_binds_each_market_component(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _forbid_default_market_reads(monkeypatch)
    base_snapshot = _snapshot()
    first_identity = _require_dict(_execute(snapshot=base_snapshot)["execution_input_identity"])
    repeated_identity = _require_dict(_execute(snapshot=deepcopy(base_snapshot))["execution_input_identity"])

    assert repeated_identity == first_identity
    assert first_identity["identity_scope"] == execution.NAMED_SEAT_EXECUTION_INPUT_IDENTITY_SCOPE
    assert len(str(first_identity["digest"])) == 64
    assert len(str(first_identity["plan_set_digest"])) == 64

    variants: dict[str, dict[str, object]] = {}
    daily_variant = deepcopy(base_snapshot)
    _require_dict(_require_dict(daily_variant["daily_by_symbol"])[SYMBOL])["open"] = 10.01
    variants["daily_digest"] = daily_variant

    limit_variant = deepcopy(base_snapshot)
    _require_dict(_require_dict(limit_variant["limits"])[SYMBOL])["up_limit"] = 10.90
    variants["limit_digest"] = limit_variant

    suspend_variant = deepcopy(base_snapshot)
    suspend_variant["suspended_symbols"] = [SYMBOL]
    variants["suspend_digest"] = suspend_variant

    calendar_variant = deepcopy(base_snapshot)
    calendar_variant["calendar"] = {"trading_days": [PLAN_DATE, EXECUTION_DATE, "2026-01-07"]}
    variants["calendar_digest"] = calendar_variant

    for component_key, variant in variants.items():
        variant_identity = _require_dict(_execute(snapshot=variant)["execution_input_identity"])
        assert variant_identity[component_key] != first_identity[component_key]
        assert variant_identity["digest"] != first_identity["digest"]


def test_provider_and_direct_snapshot_have_the_same_identity(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _forbid_default_market_reads(monkeypatch)
    frozen = _snapshot()
    provider_calls: list[tuple[list[str], str, str]] = []

    def _provider(*, symbols: Sequence[str], plan_date: str, execution_date: str) -> Mapping[str, object]:
        provider_calls.append((list(symbols), plan_date, execution_date))
        return frozen

    direct_identity = _require_dict(_execute(snapshot=frozen)["execution_input_identity"])
    provider_identity = _require_dict(_execute(provider=_provider)["execution_input_identity"])

    assert provider_calls == [([SYMBOL], PLAN_DATE, EXECUTION_DATE)]
    assert provider_identity == direct_identity


def test_shared_frozen_execution_identity_excludes_each_tracks_prior_account(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _forbid_default_market_reads(monkeypatch)
    frozen = _snapshot()
    results = {track: _execute(snapshot=frozen, cash=cash) for track, cash in {"F": 50000.0, "R": 40000.0, "A": 30000.0}.items()}

    identities = {str(_require_dict(result["execution_input_identity"])["digest"]) for result in results.values()}
    ending_cash = {track: _require_float(_require_dict(_require_dict(result["account_state"])["seat_cash_by_id"])["stable"]) for track, result in results.items()}

    assert len(identities) == 1
    assert len(set(ending_cash.values())) == 3
    assert ending_cash["F"] > ending_cash["R"] > ending_cash["A"]


def test_explicit_snapshot_requires_every_order_symbol(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _forbid_default_market_reads(monkeypatch)
    frozen = _snapshot()
    frozen["daily_by_symbol"] = {}

    with pytest.raises(
        ValueError,
        match=r"named_seat_execution_market_snapshot_symbol_coverage_missing:000001\.SZ",
    ):
        _execute(snapshot=frozen)
