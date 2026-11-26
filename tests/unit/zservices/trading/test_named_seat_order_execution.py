"""
文件路径：tests/unit/zservices/trading/test_named_seat_order_execution.py
文件名：test_named_seat_order_execution.py
文件职责：验证 named-seat 冻结市场事实、输入身份、F/A 账户隔离与 R RAW 投影语义。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from copy import deepcopy
from pathlib import Path

import pytest

from zservices.trading import named_seat_order_execution as execution

SYMBOL = "000001.SZ"
PLAN_DATE = "2026-01-05"
EXECUTION_DATE = "2026-01-06"


def test_quantity_contract_separates_current_and_historical_identity_shape() -> None:
    inputs = {
        "market_snapshot": _snapshot(), "parsed_orders": [],
        "plan_date": PLAN_DATE, "execution_date": EXECUTION_DATE,
        "commission": 0.001, "slippage": 0.0002,
    }
    current = execution._build_execution_input_identity(**inputs)
    historical = execution._build_execution_input_identity(**inputs, buy_quantity_contract_version="")
    assert current["buy_quantity_contract_version"] == execution.BUY_QUANTITY_CONTRACT_VERSION
    assert "buy_quantity_contract_version" not in historical
    assert current["digest"] != historical["digest"]
    assert current["execution_semantics"] == historical["execution_semantics"]
    assert current == execution._build_execution_input_identity(**inputs)
    with pytest.raises(ValueError, match="buy_quantity_contract_version_invalid"):
        execution._build_execution_input_identity(**inputs, buy_quantity_contract_version="unknown")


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


def test_actual_snapshot_builder_reloads_revised_sources_and_keeps_frozen_execution(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    import json

    import pandas as pd

    from share.utils import tradability_snapshot_loaders as loader
    from zservices.training.rl_training_runtime_tradability_helpers import get_tradability_snapshot_bundle

    raw_root = tmp_path / "raw"
    monkeypatch.setattr(loader, "_resolve_raw_root", lambda: str(raw_root))
    loader.clear_tradability_snapshot_loader_caches()
    limit = raw_root / "stock/stk_limit/daily/20260106_stk_limit.csv"
    suspend = raw_root / "stock/suspend/daily/20260106_suspend.csv"
    limit.parent.mkdir(parents=True)
    suspend.parent.mkdir(parents=True)

    class Market:
        def get_stock_data(self, *_args: object, **_kwargs: object) -> pd.DataFrame:
            return pd.DataFrame({"open": [10.0], "high": [10.2], "low": [9.8], "close": [10.1],
                "volume": [100000.0], "pre_close": [9.9]}, index=pd.to_datetime([EXECUTION_DATE]))

    monkeypatch.setattr(execution, "get_local_unified_data_manager", lambda: Market())
    limit.write_text(f"symbol,date,up_limit,down_limit\n{SYMBOL},{EXECUTION_DATE},10.89,8.91\n", encoding="utf8")
    suspend.write_text("symbol,date\n", encoding="utf8")
    frozen = execution.build_named_seat_execution_market_snapshot(
        symbols=[SYMBOL], plan_date=PLAN_DATE, execution_date=EXECUTION_DATE,
    )
    first = _execute(snapshot=frozen)
    assert len(first["fills"]) == 1
    old_env_cache: dict[str, dict[str, object]] = {}

    def training_bundle(cache: dict[str, dict[str, object]]) -> dict[str, object]:
        return get_tradability_snapshot_bundle(current_date=pd.Timestamp(EXECUTION_DATE),
            tradability_snapshot_cache=cache, load_suspend_snapshot_fn=loader.load_suspend_snapshot,
            load_stk_limit_snapshot_fn=loader.load_stk_limit_snapshot, diagnostic_exceptions=(OSError, ValueError))

    assert training_bundle(old_env_cache)["suspended"] == set()
    limit.write_text(f"symbol,date,up_limit,down_limit\n{SYMBOL},{EXECUTION_DATE},11.89,7.91\n", encoding="utf8")
    suspend.write_text(f"symbol,date\n{SYMBOL},{EXECUTION_DATE}\n", encoding="utf8")
    revised = execution.build_named_seat_execution_market_snapshot(
        symbols=[SYMBOL], plan_date=PLAN_DATE, execution_date=EXECUTION_DATE,
    )
    assert _require_dict(_require_dict(revised["limits"])[SYMBOL])["up_limit"] == 11.89
    assert revised["suspended_symbols"] == [SYMBOL]
    fresh_result = _execute(snapshot=revised)
    assert fresh_result["fills"] == []
    assert first["execution_input_identity"] != fresh_result["execution_input_identity"]
    # A running env owns its already-read daily facts; a new env gets the current file.
    assert training_bundle(old_env_cache)["suspended"] == set()
    assert training_bundle({})["suspended"] == {SYMBOL}
    saved = tmp_path / "frozen.json"
    saved.write_text(json.dumps(frozen), encoding="utf8")
    _forbid_default_market_reads(monkeypatch)
    assert _execute(snapshot=json.loads(saved.read_text(encoding="utf8"))) == first
    loader.clear_tradability_snapshot_loader_caches()


def test_frozen_execution_input_identity_is_stable_and_binds_each_market_component(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _forbid_default_market_reads(monkeypatch)
    base_snapshot = _snapshot()
    first_identity = _require_dict(_execute(snapshot=base_snapshot)["execution_input_identity"])
    repeated_identity = _require_dict(_execute(snapshot=deepcopy(base_snapshot))["execution_input_identity"])

    assert repeated_identity == first_identity
    assert first_identity["identity_scope"] == execution.NAMED_SEAT_EXECUTION_INPUT_IDENTITY_SCOPE
    assert first_identity["identity_scope"] == execution.NAMED_SEAT_EXECUTION_INPUT_IDENTITY_SCOPE_V2
    assert len(str(first_identity["digest"])) == 64
    assert len(str(first_identity["plan_set_digest"])) == 64
    assert len(str(first_identity.get("order_daily_digest") or "")) == 64

    v2_identity = _require_dict(
        execution._build_execution_input_identity(
            market_snapshot=base_snapshot,
            parsed_orders=[{"source_index": 0, "symbol": SYMBOL, "side": "buy", "quantity": 100, "price": 10}],
            plan_date=PLAN_DATE,
            execution_date=EXECUTION_DATE,
            commission=0.001,
            slippage=0.0002,
            identity_scope=execution.NAMED_SEAT_EXECUTION_INPUT_IDENTITY_SCOPE_V2,
        )
    )
    assert len(str(v2_identity.get("order_daily_digest") or "")) == 64

    legacy_identity = _require_dict(
        execution._build_execution_input_identity(
            market_snapshot=base_snapshot,
            parsed_orders=[{"source_index": 0, "symbol": SYMBOL, "side": "buy", "quantity": 100, "price": 10}],
            plan_date=PLAN_DATE,
            execution_date=EXECUTION_DATE,
            commission=0.001,
            slippage=0.0002,
            identity_scope=execution.NAMED_SEAT_EXECUTION_INPUT_IDENTITY_SCOPE_V1,
        )
    )
    assert "order_daily_digest" not in legacy_identity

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


def test_v2_identity_keeps_full_snapshot_and_order_projection_separate(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A shared frozen snapshot may contain symbols with no order."""
    _forbid_default_market_reads(monkeypatch)
    frozen = _snapshot()
    daily = _require_dict(frozen["daily_by_symbol"])
    daily["000002.SZ"] = {
        "symbol": "000002.SZ",
        "open": 20.0,
        "high": 20.2,
        "low": 19.8,
        "close": 20.1,
        "volume": 200000.0,
        "previous_close": 19.9,
    }

    identity = _require_dict(_execute(snapshot=frozen)["execution_input_identity"])
    assert identity["identity_scope"] == execution.NAMED_SEAT_EXECUTION_INPUT_IDENTITY_SCOPE_V2
    assert identity["daily_digest"] != identity["order_daily_digest"]
    normalised = execution._normalise_execution_market_snapshot(
        frozen,
        required_symbols=[SYMBOL],
        plan_date=PLAN_DATE,
        execution_date=EXECUTION_DATE,
    )
    assert identity["daily_digest"] == execution._canonical_sha256(
        _require_dict(normalised["daily_by_symbol"])
    )
    assert identity["order_daily_digest"] == execution._canonical_sha256(
        {SYMBOL: _require_dict(normalised["daily_by_symbol"])[SYMBOL]}
    )


def test_identity_interpretation_classifies_v1_full_and_order_projection() -> None:
    snapshot = _snapshot()
    snapshot["daily_by_symbol"] = {
        **_require_dict(snapshot["daily_by_symbol"]),
        "000002.SZ": {
            "symbol": "000002.SZ", "open": 20.0, "high": 20.2,
            "low": 19.8, "close": 20.1, "volume": 200000.0,
            "previous_close": 19.9,
        },
    }
    identity = execution._build_execution_input_identity(
        market_snapshot=snapshot,
        parsed_orders=[{"symbol": SYMBOL, "side": "buy", "quantity": 100, "price": 10}],
        plan_date=PLAN_DATE,
        execution_date=EXECUTION_DATE,
        commission=0.001,
        slippage=0.0002,
        identity_scope=execution.NAMED_SEAT_EXECUTION_INPUT_IDENTITY_SCOPE_V1,
    )
    full = execution.interpret_execution_input_identity(
        identity,
        expected_plan_date=PLAN_DATE,
        expected_execution_date=EXECUTION_DATE,
        market_snapshot=snapshot,
        ordered_symbols=[SYMBOL],
    )
    assert full["status"] == "ok"
    assert full["daily_scope"] == "full"

    projection = dict(identity)
    projection["daily_digest"] = execution._canonical_sha256(
        {SYMBOL: _require_dict(snapshot["daily_by_symbol"])[SYMBOL]}
    )
    projection_body = dict(projection)
    projection_body.pop("digest")
    projection["digest"] = execution._canonical_sha256(projection_body)
    projected = execution.interpret_execution_input_identity(
        projection,
        market_snapshot=snapshot,
        ordered_symbols=[SYMBOL],
    )
    assert projected["status"] == "ok"
    assert projected["daily_scope"] == "order_projection"

    current_identity = execution._build_execution_input_identity(
        market_snapshot=snapshot,
        parsed_orders=[{"symbol": SYMBOL, "side": "buy", "quantity": 100, "price": 10}],
        plan_date=PLAN_DATE,
        execution_date=EXECUTION_DATE,
        commission=0.001,
        slippage=0.0002,
    )
    current = execution.interpret_execution_input_identity(
        current_identity,
        market_snapshot=snapshot,
        ordered_symbols=[SYMBOL],
    )
    assert current["status"] == "ok"
    assert current["daily_scope"] == "full"


def test_identity_interpretation_rejects_v2_order_digest_drift() -> None:
    snapshot = _snapshot()
    identity = execution._build_execution_input_identity(
        market_snapshot=snapshot,
        parsed_orders=[{"symbol": SYMBOL, "side": "buy", "quantity": 100, "price": 10}],
        plan_date=PLAN_DATE,
        execution_date=EXECUTION_DATE,
        commission=0.001,
        slippage=0.0002,
    )
    identity["order_daily_digest"] = "0" * 64
    identity_body = dict(identity)
    identity_body.pop("digest")
    identity["digest"] = execution._canonical_sha256(identity_body)
    result = execution.interpret_execution_input_identity(
        identity, market_snapshot=snapshot, ordered_symbols=[SYMBOL]
    )
    assert result == {
        "status": "invalid",
        "reason": "identity_order_daily_digest_mismatch",
        "scope": execution.NAMED_SEAT_EXECUTION_INPUT_IDENTITY_SCOPE_V2,
    }


def test_identity_interpretation_rejects_v2_full_daily_digest_drift() -> None:
    snapshot = _snapshot()
    snapshot["daily_by_symbol"] = {
        **_require_dict(snapshot["daily_by_symbol"]),
        "000002.SZ": {
            "symbol": "000002.SZ", "open": 20.0, "high": 20.2,
            "low": 19.8, "close": 20.1, "volume": 200000.0,
            "previous_close": 19.9,
        },
    }
    identity = execution._build_execution_input_identity(
        market_snapshot=snapshot,
        parsed_orders=[{"symbol": SYMBOL, "side": "buy", "quantity": 100, "price": 10}],
        plan_date=PLAN_DATE,
        execution_date=EXECUTION_DATE,
        commission=0.001,
        slippage=0.0002,
    )
    identity["daily_digest"] = "0" * 64
    identity_body = dict(identity)
    identity_body.pop("digest")
    identity["digest"] = execution._canonical_sha256(identity_body)

    result = execution.interpret_execution_input_identity(
        identity, market_snapshot=snapshot, ordered_symbols=[SYMBOL]
    )

    assert result == {
        "status": "invalid",
        "reason": "identity_daily_digest_mismatch",
        "scope": execution.NAMED_SEAT_EXECUTION_INPUT_IDENTITY_SCOPE_V2,
    }


def test_execution_identity_covers_unordered_frozen_daily_facts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _forbid_default_market_reads(monkeypatch)
    base_snapshot = _snapshot()
    extra_symbol = "000002.SZ"
    base_snapshot["daily_by_symbol"] = {
        **_require_dict(base_snapshot["daily_by_symbol"]),
        extra_symbol: {
            "symbol": extra_symbol,
            "open": 20.0,
            "high": 20.2,
            "low": 19.8,
            "close": 20.1,
            "volume": 200000.0,
            "previous_close": 19.9,
        },
    }
    changed_extra = deepcopy(base_snapshot)
    _require_dict(_require_dict(changed_extra["daily_by_symbol"])[extra_symbol])["open"] = 20.01

    first_identity = _require_dict(_execute(snapshot=base_snapshot)["execution_input_identity"])
    changed_identity = _require_dict(_execute(snapshot=changed_extra)["execution_input_identity"])

    assert changed_identity["daily_digest"] != first_identity["daily_digest"]
    assert changed_identity["market_snapshot_digest"] != first_identity["market_snapshot_digest"]
    assert changed_identity["digest"] != first_identity["digest"]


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


def test_fill_preserves_research_order_provenance(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _forbid_default_market_reads(monkeypatch)
    orders = _orders()
    orders[0].update(
        {
            "source_scope": "research_track_plan",
            "source_epoch_id": "research_A_20260105",
            "source_plan_date": PLAN_DATE,
            "source_execution_date": EXECUTION_DATE,
            "source_plan_path": "ai_trading/runtime/plans/A/2026-01-05/trading_plan_stable.json",
            "source_plan_sha256": "b" * 64,
        }
    )
    result = execution.execute_named_seat_orders_at_open(
        prior_snapshot={
            "as_of_date": PLAN_DATE,
            "seat_cash_by_id": {"stable": 50000.0},
            "positions": {},
        },
        orders=orders,
        plan_date=PLAN_DATE,
        execution_date=EXECUTION_DATE,
        commission=0.00012,
        slippage=0.0002,
        execution_market_snapshot=_snapshot(),
    )
    fills = result["fills"]
    assert isinstance(fills, list) and len(fills) == 1
    fill = _require_dict(fills[0])
    for key, value in orders[0].items():
        if key.startswith("source_"):
            assert fill[key] == value


def test_research_execution_requires_all_provenance_fields(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A research order with a scope but missing identity fields is rejected."""
    _forbid_default_market_reads(monkeypatch)
    orders = _orders()
    orders[0]["source_scope"] = "research_track_plan"

    with pytest.raises(ValueError, match="research_order_provenance_missing"):
        execution.execute_named_seat_orders_at_open(
            prior_snapshot={
                "as_of_date": PLAN_DATE,
                "seat_cash_by_id": {"stable": 50000.0},
                "positions": {},
            },
            orders=orders,
            plan_date=PLAN_DATE,
            execution_date=EXECUTION_DATE,
            commission=0.00012,
            slippage=0.0002,
            execution_market_snapshot=_snapshot(),
            require_research_provenance=True,
        )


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


def test_first_day_no_price_limit_sentinel_is_accepted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _forbid_default_market_reads(monkeypatch)
    frozen = _snapshot()
    _require_dict(_require_dict(frozen["limits"])[SYMBOL]).update(
        {"up_limit": 99999.99, "down_limit": 0.0}
    )

    result = _execute(snapshot=frozen)
    fills = result["fills"]
    assert isinstance(fills, list)
    assert len(fills) == 1


def test_zero_down_limit_without_unlimited_upper_sentinel_is_rejected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _forbid_default_market_reads(monkeypatch)
    frozen = _snapshot()
    _require_dict(_require_dict(frozen["limits"])[SYMBOL])["down_limit"] = 0.0

    with pytest.raises(
        ValueError,
        match=r"named_seat_execution_market_snapshot_down_limit:000001\.SZ_invalid",
    ):
        _execute(snapshot=frozen)
