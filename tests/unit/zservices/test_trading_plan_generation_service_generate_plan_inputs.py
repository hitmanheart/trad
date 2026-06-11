"""
文件路径：tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py
文件名：test_trading_plan_generation_service_generate_plan_inputs.py
文件职责：验证 trading_plan_generation_service_generate_plan_inputs 中 seat_state_snapshot 相关纯 helper 的口径保持不变。
"""

from __future__ import annotations

import json
from pathlib import Path


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def test_extract_plan_input_seat_state_snapshot_prefers_target_then_default() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate_plan_inputs as mod,
    )

    payload = {
        "stable": {"portfolio_context": {"seat_state_snapshot": {"as_of_date": "2026-01-08", "stable": True}}},
        "default": {"portfolio_context": {"seat_state_snapshot": {"as_of_date": "2026-01-07", "default": True}}},
    }

    assert mod._extract_plan_input_seat_state_snapshot(payload, "stable") == {
        "as_of_date": "2026-01-08",
        "stable": True,
    }
    assert mod._extract_plan_input_seat_state_snapshot(payload, "opportunistic") == {
        "as_of_date": "2026-01-07",
        "default": True,
    }


def test_build_order_builder_seat_state_snapshot_wraps_enriched_snapshot(tmp_path: Path, monkeypatch) -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate_plan_inputs as mod,
    )

    captured = {}

    def _fake_with_plan_input_seat_state_snapshot(**kwargs):  # noqa: ANN003
        captured.update(kwargs)
        return {
            "default": {
                "portfolio_context": {
                    "seat_state_snapshot": {
                        "as_of_date": kwargs["as_of_date"],
                        "trader_type": kwargs["trader_type"],
                    }
                }
            }
        }

    monkeypatch.setattr(mod, "with_plan_input_seat_state_snapshot", _fake_with_plan_input_seat_state_snapshot)

    out = mod._build_order_builder_seat_state_snapshot(
        plan_inputs_payload={"default": {}},
        as_of_date="2026-01-08",
        trader_type="stable",
        account_config={"seat_ledger": {"path": str(tmp_path / "ledger.json")}},
        diagnostics={"team_seat_budget": {}},
        load_json=lambda _path: {},
    )

    assert captured["trader_type"] == "stable"
    assert out == {"as_of_date": "2026-01-08", "trader_type": "stable"}


def test_build_generation_payload_for_target_merges_default_and_trader_payload() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate_plan_inputs as mod,
    )

    payload = mod._build_generation_payload_for_target(
        plan_inputs_payload={
            "default": {
                "candidate_pool": {"source": "default", "limit": 10},
                "portfolio_context": {"cash": 100.0, "foo": "default"},
                "shared": "default",
            },
            "stable": {
                "candidate_pool": {"limit": 5, "trader_only": True},
                "portfolio_context": {"foo": "stable"},
                "shared": "stable",
            },
        },
        trader_type="stable",
    )

    assert payload["candidate_pool"] == {"limit": 5, "trader_only": True}
    assert payload["portfolio_context"] == {"foo": "stable"}
    assert payload["shared"] == "stable"


def test_prepare_payload_snapshot_context_applies_manual_and_auto_exclusions() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate_plan_inputs as mod,
    )

    captured_exclusions: list[set[str]] = []

    def _filter(snapshot, *, excluded_symbols):  # noqa: ANN001, ANN202
        captured_exclusions.append(set(excluded_symbols))
        return dict(snapshot)

    out = mod._prepare_payload_snapshot_context(
        payload={"candidate_pool": {"excluded_reason": "manual_block"}},
        snapshot_auto_exclusions_cache={},
        as_of_date="2026-01-08",
        cfg=type("Cfg", (), {"enable_local_market_data_preflight": True})(),
        data_manager=None,
        extract_excluded_symbols_from_plan_inputs_payload=lambda _payload: {"000001.SZ"},
        extract_stock_selection_snapshot_path=lambda _payload: "runtime_data/test_snapshot.json",
        try_load_json=lambda _path: {"universe_exclusions": {"status": "ok"}},
        filter_stock_selection_snapshot_excluding_symbols=_filter,
        compute_auto_exclusions_for_snapshot=lambda **kwargs: ({"000002.SZ"}, {"status": "ok", "excluded_total": 1}),
    )

    assert out["excluded_symbols"] == {"000001.SZ", "000002.SZ"}
    assert captured_exclusions == [{"000001.SZ"}, {"000001.SZ", "000002.SZ"}]
    assert out["excluded_info"]["reason"] == "manual_block"
    assert out["excluded_info"]["auto_exclusions"]["count"] == 1
    assert out["snapshot_universe_exclusions"] == {"status": "ok"}


def test_prepare_payload_snapshot_context_raises_preflight_error_with_detail() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate_plan_inputs as mod,
    )

    try:
        mod._prepare_payload_snapshot_context(
            payload={},
            snapshot_auto_exclusions_cache={},
            as_of_date="2026-01-08",
            cfg=type("Cfg", (), {"enable_local_market_data_preflight": True})(),
            data_manager=None,
            extract_excluded_symbols_from_plan_inputs_payload=lambda _payload: set(),
            extract_stock_selection_snapshot_path=lambda _payload: "runtime_data/test_snapshot.json",
            try_load_json=lambda _path: {"universe_exclusions": {}},
            filter_stock_selection_snapshot_excluding_symbols=lambda snapshot, **kwargs: snapshot,
            compute_auto_exclusions_for_snapshot=lambda **kwargs: (
                set(),
                {"status": "error", "reason": "missing_local_data", "preflight_error": {"error": "000001.SZ missing"}},
            ),
        )
    except RuntimeError as exc:
        assert str(exc) == "local_market_data_preflight_failed: missing_local_data: 000001.SZ missing"
    else:
        raise AssertionError("expected RuntimeError")


def test_maybe_preseed_plan_inputs_with_preview_seat_state_snapshot_returns_existing_snapshot(tmp_path: Path) -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate_plan_inputs as mod,
    )

    plan_inputs = {
        "default": {
            "portfolio_context": {
                "seat_state_snapshot": {"as_of_date": "2026-01-08", "default": True}
            }
        }
    }

    out = mod._maybe_preseed_plan_inputs_with_preview_seat_state_snapshot(
        plan_inputs_payload=plan_inputs,
        as_of_date="2026-01-08",
        trader_type="stable",
        trader_types=["stable"],
        snapshot={"stock_selection_by_trader": {"stable": {}}},
        account_config={"seat_ledger": {"path": str(tmp_path / "ledger.json")}},
        cfg=None,
        risk_hard_limits={},
        load_json=lambda _path: {},
    )

    assert out == plan_inputs


def test_build_default_order_builder_plan_inputs_with_live_team_budget_adds_snapshot(tmp_path: Path, monkeypatch) -> None:
    import zservices.trading.team_account_exposure_service as exposure_mod
    import zservices.trading.team_seat_budget_snapshot_service as budget_mod
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate_plan_inputs as mod,
    )

    monkeypatch.setattr(
        exposure_mod,
        "build_team_account_exposure_snapshot",
        lambda **kwargs: {"status": "ok", "kwargs": kwargs},
    )
    monkeypatch.setattr(
        budget_mod,
        "build_team_seat_budget_snapshot",
        lambda **kwargs: {"status": "ok", "kwargs": kwargs, "seats": {"stable": {}}},
    )
    ledger_path = tmp_path / "ledger.json"
    _write_json(
        ledger_path,
        {
            "schema_version": 1,
            "seats": {
                "stable": {
                    "deployable_cash": 1000.0,
                    "reserved_cash": 0.0,
                    "positions": {},
                }
            },
        },
    )

    out = mod._build_default_order_builder_plan_inputs_with_live_team_budget(
        plan_inputs_payload={"default": {}},
        as_of_date="2026-01-08",
        trader_types=["stable"],
        signals={"000001.SZ": {"signal_action": "buy"}},
        account_config={"seat_ledger": {"path": str(ledger_path)}},
        cfg=None,
        risk_hard_limits={},
        load_json=lambda path: json.loads(Path(path).read_text(encoding="utf-8")),
    )

    snapshot = (((out or {}).get("default") or {}).get("portfolio_context") or {}).get("seat_state_snapshot")
    assert isinstance(snapshot, dict)
    assert snapshot["as_of_date"] == "2026-01-08"


def test_build_local_market_data_preflight_team_diagnostics_returns_trimmed_payload() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate_plan_inputs as mod,
    )

    out = mod._build_local_market_data_preflight_team_diagnostics(
        {
            "status": "ok",
            "reason": "ready",
            "as_of_date": "2026-01-08",
            "candidate_symbols_checked": 8,
            "excluded_total": 2,
            "excluded_behind": 1,
            "excluded_insufficient_history": 1,
            "excluded_not_tradable_as_of": 0,
            "excluded_preview": ["000001.SZ", "000002.SZ", "000003.SZ"],
            "preflight": {
                "status": "ok",
                "checked": 8,
                "cache_hit": True,
                "ignored_field": "x",
            },
            "preflight_error": {
                "status": "error",
                "reason": "missing_data",
                "error": "details",
                "unexpected": "drop",
            },
        }
    )

    assert out["local_market_data_preflight"]["excluded"]["preview"] == ["000001.SZ", "000002.SZ", "000003.SZ"]
    assert out["local_market_data_preflight"]["preflight"] == {"status": "ok", "checked": 8, "cache_hit": True}
    assert out["local_market_data_preflight"]["preflight_error"] == {
        "status": "error",
        "reason": "missing_data",
        "error": "details",
    }


def test_attach_risk_context_to_plan_diagnostics_adds_permissions_and_block_flag() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
    )

    out = gen._attach_risk_context_to_plan_diagnostics(
        plan_diagnostics={"status": "ok"},
        risk_hard_limits={
            "status": "risk_blocked",
            "trade_permissions": {
                "allow_new_buy": False,
                "allow_reduce_sell": False,
                "allow_hold": True,
                "permission_mode": "halted",
            },
        },
    )

    assert out["risk_hard_limits"]["status"] == "risk_blocked"
    assert out["risk_trade_permissions"]["permission_mode"] == "halted"
    assert out["risk_hard_limits_blocked_all_orders"] is True


def test_attach_apply_mode_diagnostics_adds_bucket_source_and_degradation() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
    )

    out = gen._attach_apply_mode_diagnostics(
        plan_diagnostics={"status": "ok"},
        bucket="position_sizing",
        diag={
            "apply_mode_requested": "enforce",
            "apply_mode_effective": "shadow",
            "reason": "not_ready",
        },
        degradation_prefix="position_sizing",
        active_source_path="runtime_data/tmp/example.json",
    )

    assert out["position_sizing"]["reason"] == "not_ready"
    assert out["position_sizing_active_source"]["path"] == "runtime_data/tmp/example.json"
    assert out["degradation_events"] == ["position_sizing:not_ready"]


def test_build_trading_plan_result_and_success_result_keep_shell_contract() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
    )

    cfg = type("Cfg", (), {"total_value_default": 12345.0})()
    blocked = gen._build_trading_plan_result(
        cfg_effective=cfg,
        status="risk_blocked",
        reason="risk_hard_limits:risk_blocked",
    )
    success = gen._build_success_trading_plan_result(
        orders=[{"symbol": "000001.SZ", "value": 1000.0}, {"symbol": "000002.SZ", "value": 2500.0}],
        source="signal_converter",
    )

    assert blocked["trading_plan"] == {
        "orders": [],
        "total_value": 12345.0,
        "status": "risk_blocked",
        "reason": "risk_hard_limits:risk_blocked",
    }
    assert blocked["exec_diag"] == {"status": "skipped", "reason": "risk_blocked"}
    assert success["trading_plan"] == {
        "orders": [
            {"symbol": "000001.SZ", "value": 1000.0},
            {"symbol": "000002.SZ", "value": 2500.0},
        ],
        "total_value": 3500.0,
        "status": "success",
        "source": "signal_converter",
    }


def test_load_market_env_plan_metadata_prefers_pointer_values(tmp_path: Path, monkeypatch) -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_market_env as mod,
    )

    monkeypatch.chdir(tmp_path)
    _write_json(
        tmp_path / "runtime_data" / "market_env_daily_facts_last.json",
        {
            "status": "ready",
            "generated_at_utc": "2026-01-08T00:00:00+00:00",
            "model_feature_profile": "index_core_v5",
            "model_version_id": "market_env_v5",
        },
    )

    out = mod._load_market_env_plan_metadata(
        market_env_evidence={
            "as_of_date": "2026-01-08",
            "model_version": "stale_v1",
            "cache_diag": {"feature_profile": "stale_profile", "model_version_id": "stale_v2"},
        }
    )

    assert out["status"] == "ready"
    assert out["feature_profile"] == "index_core_v5"
    assert out["model_version"] == "market_env_v5"
    assert out["pointer_generated_at"] == "2026-01-08T00:00:00+00:00"


def test_risk_trade_permissions_fills_defaults_from_status() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_effective_limits as mod,
    )

    out = mod._risk_trade_permissions({"status": "risk_blocked", "trade_permissions": {}})

    assert out["allow_new_buy"] is False
    assert out["allow_reduce_sell"] is True
    assert out["allow_hold"] is True
    assert out["permission_mode"] == "sell_only"


def test_risk_blocks_all_order_building_uses_permissions() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_effective_limits as mod,
    )

    assert mod._risk_blocks_all_order_building(
        {
            "status": "risk_blocked",
            "trade_permissions": {
                "allow_new_buy": False,
                "allow_reduce_sell": False,
                "allow_hold": True,
                "permission_mode": "halted",
            },
        }
    ) is True
