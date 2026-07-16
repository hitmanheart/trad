"""
文件路径：tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py
文件名：test_trading_plan_generation_service_generate_plan_inputs.py
文件职责：验证 trading_plan_generation_service_generate_plan_inputs 中 seat_state_snapshot 相关纯 helper 的口径保持不变。
"""

from __future__ import annotations

import ast
import json
from collections.abc import Sequence
from pathlib import Path
from types import MappingProxyType
from typing import Any

import pytest

_GENERATE_TOP_LEVEL_FUNCTIONS = [
    "_signals_diag_tuple_or_raise",
    "_apply_reentry_governance_to_risk_hard_limits",
    "_get_shared_risk_manager",
    "_resolve_base_risk_hard_limits",
    "_try_build_policy_closes_by_symbol",
    "_resolve_per_name_cap_from_risk_hard_limits",
    "_resolve_market_regime_evidence_for_trading_policy",
    "_apply_trading_policy_to_canonical_default_team_signals",
    "_apply_position_sizing_and_exit_policy_to_canonical_default_team_signals",
    "_build_canonical_order_builder_plan_inputs",
    "generate_trading_plan_for_date",
]


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _object_dict(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    return {str(key): item for key, item in value.items()}


def _object_list(value: object) -> list[dict[str, object]]:
    assert isinstance(value, Sequence)
    return [dict(item) for item in value if isinstance(item, dict)]


def test_trading_plan_generation_generate_top_level_functions_stay_allowlisted() -> None:
    path = Path("zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate.py")
    tree = ast.parse(path.read_text(encoding="utf-8"))
    functions = [
        node.name
        for node in tree.body
        if isinstance(node, ast.FunctionDef)
    ]

    assert functions == _GENERATE_TOP_LEVEL_FUNCTIONS


def test_trading_plan_generation_generate_pause_boundary_documents_current_allowlist() -> None:
    path = Path("docs/tech_debt_governance.md")
    text = path.read_text(encoding="utf-8")
    section_marker = "### `generate.py` 剩余暂停区只读复核（2026-06-20，北京时间）"
    assert section_marker in text
    section = text.split(section_marker, 1)[1].split("\n### ", 1)[0]

    missing = [name for name in _GENERATE_TOP_LEVEL_FUNCTIONS if name not in section]
    assert not missing, "当前 _generate.py allowlist 函数必须在剩余暂停区说明中逐项归类: " + ", ".join(missing)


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


def test_build_order_builder_seat_state_snapshot_preserves_existing_live_snapshot(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate_plan_inputs as mod,
    )

    def _unexpected_snapshot_rebuild(**_kwargs: object) -> None:
        raise AssertionError("existing live snapshot must not be replaced by preview diagnostics")

    monkeypatch.setattr(mod, "with_plan_input_seat_state_snapshot", _unexpected_snapshot_rebuild)
    existing = {"as_of_date": "2026-07-14", "seats": {"opportunistic": {"assigned_signal_count": 4}}}

    out = mod._build_order_builder_seat_state_snapshot(
        plan_inputs_payload={"default": {"portfolio_context": {"seat_state_snapshot": existing}}},
        as_of_date="2026-07-14",
        trader_type="opportunistic",
        account_config={"seat_ledger": {"path": str(tmp_path / "ledger.json")}},
        diagnostics={"team_seat_budget": {"seats": {"opportunistic": {"owned_signal_count": 0}}}},
        load_json=lambda _path: {},
    )

    assert out == existing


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
    excluded_info = _object_dict(out["excluded_info"])
    auto_exclusions = _object_dict(excluded_info["auto_exclusions"])
    assert excluded_info["reason"] == "manual_block"
    assert auto_exclusions["count"] == 1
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


def test_build_order_builder_plan_inputs_with_live_team_budget_adds_snapshot(tmp_path: Path, monkeypatch) -> None:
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
    captured_budget: dict[str, object] = {}

    def _build_team_seat_budget_snapshot(**kwargs: object) -> dict[str, object]:
        captured_budget.update(kwargs)
        return {"status": "ok", "kwargs": kwargs, "seats": {"stable": {}}}

    monkeypatch.setattr(budget_mod, "build_team_seat_budget_snapshot", _build_team_seat_budget_snapshot)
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

    out = mod._build_order_builder_plan_inputs_with_live_team_budget(
        plan_inputs_payload={"default": {}},
        as_of_date="2026-01-08",
        trader_types=None,
        signals={"000001.SZ": {"signal_action": "buy"}},
        account_config={"seat_ledger": {"path": str(ledger_path)}},
        cfg=None,
        risk_hard_limits={},
        load_json=lambda path: json.loads(Path(path).read_text(encoding="utf-8")),
    )

    assert isinstance(out, dict)
    default_inputs = _object_dict(out.get("default"))
    portfolio_context = _object_dict(default_inputs.get("portfolio_context"))
    snapshot = _object_dict(portfolio_context.get("seat_state_snapshot"))
    assert snapshot["as_of_date"] == "2026-01-08"
    assert set(captured_budget["trader_types"]) == {"stable", "trend", "opportunistic", "explorer"}


def test_canonical_order_builder_refreshes_live_budget_for_per_trader_plan(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as generate_mod,
        trading_plan_generation_service_generate_plan_inputs as plan_inputs_mod,
    )

    captured: dict[str, object] = {}

    def _live_budget_builder(**kwargs: object) -> dict[str, object]:
        captured.update(kwargs)
        return {"default": {"portfolio_context": {"seat_state_snapshot": {"seats": {"trend": {}}}}}}

    monkeypatch.setattr(
        plan_inputs_mod,
        "_build_order_builder_plan_inputs_with_live_team_budget",
        _live_budget_builder,
    )

    out = generate_mod._build_canonical_order_builder_plan_inputs(
        trader_type="trend",
        plan_inputs_payload={"default": {"portfolio_context": {"seat_state_snapshot": {"preview": True}}}},
        as_of_date="2026-07-14",
        trader_types=["trend"],
        signals={"000001.SZ": {"signal_action": "buy"}},
        account_config={"total_value": 200000.0},
        cfg_effective=object(),
        risk_hard_limits={},
        load_json=lambda _path: {},
    )

    assert isinstance(out, dict)
    assert captured["trader_types"] is None
    assert captured["signals"] == {
        "000001.SZ": {"owner_trader": "trend", "seat_id": "trend", "signal_action": "buy"}
    }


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

    assert isinstance(out, dict)
    local_market_data_preflight = out.get("local_market_data_preflight")
    assert isinstance(local_market_data_preflight, dict)
    excluded = local_market_data_preflight.get("excluded")
    assert isinstance(excluded, dict)
    assert excluded["preview"] == ["000001.SZ", "000002.SZ", "000003.SZ"]
    assert local_market_data_preflight.get("preflight") == {"status": "ok", "checked": 8, "cache_hit": True}
    assert local_market_data_preflight.get("preflight_error") == {
        "status": "error",
        "reason": "missing_data",
        "error": "details",
    }


def test_attach_risk_context_to_plan_diagnostics_adds_permissions_and_block_flag() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
        trading_plan_generation_service_team_diagnostics as diag,
    )

    assert gen._attach_risk_context_to_plan_diagnostics is diag.attach_risk_context_to_plan_diagnostics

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

    assert isinstance(out, dict)
    risk_hard_limits = out.get("risk_hard_limits")
    risk_trade_permissions = out.get("risk_trade_permissions")
    assert isinstance(risk_hard_limits, dict)
    assert isinstance(risk_trade_permissions, dict)
    assert risk_hard_limits["status"] == "risk_blocked"
    assert risk_trade_permissions["permission_mode"] == "halted"
    assert out["risk_hard_limits_blocked_all_orders"] is True


def test_attach_apply_mode_diagnostics_adds_bucket_source_and_degradation() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
        trading_plan_generation_service_team_diagnostics as diag,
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

    position_sizing = out.get("position_sizing")
    position_sizing_active_source = out.get("position_sizing_active_source")
    assert isinstance(position_sizing, dict)
    assert isinstance(position_sizing_active_source, dict)
    assert position_sizing["reason"] == "not_ready"
    assert position_sizing_active_source["path"] == "runtime_data/tmp/example.json"
    assert out["degradation_events"] == ["position_sizing:not_ready"]
    assert gen._ensure_plan_diagnostics_dict is diag.ensure_plan_diagnostics_dict
    assert gen._attach_apply_mode_diagnostics is diag.attach_apply_mode_diagnostics


def test_attach_mainline_execution_diagnostics_keeps_facts_only_contract() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
        trading_plan_generation_service_team_diagnostics as diag,
    )

    out = gen._attach_mainline_execution_diagnostics(
        plan_diagnostics={"status": "ok"},
        seat_state_snapshot={"seats": {"stable": {}, "trend": {}}},
        enable_rebalance=True,
    )

    assert gen._attach_mainline_execution_diagnostics is diag.attach_mainline_execution_diagnostics
    assert out["mainline_behavior_pipeline"] == {
        "status": "active",
        "formal_plan_context": "default_team_canonical",
        "order_affecting_layers": [
            "team_gate",
            "trading_policy",
            "position_sizing",
            "exit_policy",
            "order_builder_seat_budget_constraint",
            "rebalance_scheduler",
        ],
        "seat_state_snapshot_consumed": True,
        "rebalance_scheduler_enabled": True,
    }
    assert out["execution_constraint_layer"]["status"] == "active"
    assert out["execution_constraint_layer"]["consumer"] == "order_builder"
    assert out["execution_constraint_layer"]["constraint_input"] == "seat_state_snapshot"
    assert out["execution_constraint_layer"]["seat_count"] == 2


def test_surface_rebalance_scheduler_diagnostics_keeps_degradation_contract() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
        trading_plan_generation_service_team_diagnostics as diag,
    )

    out = gen._surface_rebalance_scheduler_diagnostics(
        plan_diagnostics={"status": "ok"},
        exec_diag={
            "rebalance_scheduler": {
                "apply_mode_requested": "enforce",
                "apply_mode_effective": "shadow",
                "reason": "rebalance_guard_not_ready",
            }
        },
    )

    assert gen._surface_rebalance_scheduler_diagnostics is diag.surface_rebalance_scheduler_diagnostics
    assert out["rebalance_scheduler"]["reason"] == "rebalance_guard_not_ready"
    assert out["degradation_events"] == ["rebalance_scheduler:rebalance_guard_not_ready"]


def test_build_trading_plan_result_and_success_result_keep_shell_contract() -> None:
    from zservices.trading import trading_plan_generation_shared as shared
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
    assert gen._build_trading_plan_result is shared.build_trading_plan_result
    assert gen._build_success_trading_plan_result is shared.build_success_trading_plan_result


def test_is_canonical_default_team_plan_uses_shared_helper() -> None:
    from zservices.trading import trading_plan_generation_shared as shared
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
    )

    assert gen._is_canonical_default_team_plan is shared.is_canonical_default_team_plan
    assert gen._is_canonical_default_team_plan(None) is True
    assert gen._is_canonical_default_team_plan("default") is True
    assert gen._is_canonical_default_team_plan("stable") is False


def test_build_executable_orders_diagnostic_keeps_summary_contract() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
        trading_plan_generation_service_team_diagnostics as diag,
    )

    summary_calls: list[dict[str, object]] = []

    def _fake_summary(payload: dict[str, object]) -> dict[str, object]:
        summary_calls.append(dict(payload))
        return {"order_count": 2}

    out = gen._build_executable_orders_diagnostic(
        exec_diag={"status": "ok", "orders": [{"symbol": "000001.SZ"}, {"symbol": "000002.SZ"}]},
        build_executable_orders_summary=_fake_summary,
    )

    assert out["summary"] == {"order_count": 2}
    assert summary_calls == [{"status": "ok", "orders": [{"symbol": "000001.SZ"}, {"symbol": "000002.SZ"}]}]

    existing = gen._build_executable_orders_diagnostic(
        exec_diag={"status": "ok", "summary": {"order_count": 1}},
        build_executable_orders_summary=_fake_summary,
    )

    assert existing == {"status": "ok", "summary": {"order_count": 1}}
    assert len(summary_calls) == 1
    assert gen._build_executable_orders_diagnostic is diag.build_executable_orders_diagnostic


def test_build_executable_orders_diagnostic_falls_back_on_bad_exec_diag() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
    )

    out = gen._build_executable_orders_diagnostic(
        exec_diag=object(),
        build_executable_orders_summary=lambda payload: {"unused": payload},
    )

    assert out == {"status": "skipped", "reason": "exec_diag_error"}


def test_facade_facts_helpers_keep_json_like_contracts() -> None:
    from zservices.trading import trading_plan_generation_service as svc
    from zservices.trading.trade_gate_service import (
        TradeGateServiceFactory,
        configure_trade_gate_service_factory,
    )

    configure_trade_gate_service_factory(TradeGateServiceFactory())

    alloc, alloc_diag = svc.redistribute_target_positions(
        weights_by_symbol={"000001.SZ": 0.8, "000002.SZ": 0.2},
        target_exposure=0.8,
        max_position_size=0.5,
    )

    assert alloc == {
        "000001.SZ": pytest.approx(0.5),
        "000002.SZ": pytest.approx(0.3),
    }
    assert alloc_diag["facts_only"] is True
    assert alloc_diag["status"] == "success"
    assert alloc_diag["symbol_count"] == 2
    assert alloc_diag["total_exposure_after"] == pytest.approx(0.8)

    trade_gate = svc.build_trade_gate_fact(
        as_of_date="2026-01-02",
        trader_type="stable",
        selected_symbols=["000001.SZ", ""],
        signals_summary={"signal_count": 1},
        plan_summary={"status": "success"},
    )

    assert isinstance(trade_gate, dict)
    assert trade_gate["trade_enabled"] is True
    assert trade_gate["decision"] == "PASS"
    assert trade_gate["gate_version_id"] == "gate_v0"
    evidence = trade_gate["evidence"]
    assert isinstance(evidence, dict)
    assert evidence["selected_count"] == 1
    assert evidence["signals_summary"] == {"signal_count": 1}
    assert evidence["plan_summary"] == {"status": "success"}

    seat_enriched = svc.with_plan_input_seat_state_snapshot(
        plan_inputs=MappingProxyType({"stable": {"candidate_pool": {"symbols": ["000001.SZ"]}}}),
        as_of_date="2026-01-02",
        trader_type="stable",
        account_config=MappingProxyType({"seat_ledger": {"path": "runtime_data/seat_ledger_last.json"}}),
        diagnostics=MappingProxyType(
            {
                "team_seat_budget": {
                    "seats": {
                        "stable": {
                            "status": "active",
                            "deployable_cash": 1000.0,
                            "reserved_cash": 0.0,
                            "performance_evidence": {"status": "ok"},
                        }
                    }
                }
            }
        ),
        load_json=lambda _path: {
            "seats": {
                "stable": {
                    "deployable_cash": 900.0,
                    "reserved_cash": 0.0,
                    "positions": {},
                }
            }
        },
    )

    assert isinstance(seat_enriched, dict)
    default_inputs = _object_dict(seat_enriched.get("default"))
    portfolio_context = _object_dict(default_inputs.get("portfolio_context"))
    seat_snapshot = _object_dict(portfolio_context.get("seat_state_snapshot"))
    seats = _object_dict(seat_snapshot.get("seats"))
    stable = _object_dict(seats.get("stable"))
    assert stable["status"] == "active"

    weights, weights_diag = svc.load_trader_weights_from_offline_eval(
        cfg=svc.TradingPlanGenerationConfig(enable_offline_eval_weights=False),
        trader_types=["stable", "trend"],
        as_of_date="2026-01-02",
        market_env_trader_suggestions=MappingProxyType({"stable": {"suggested_weight": 0.7}}),
    )

    assert weights == {}
    assert weights_diag["enabled"] is False
    assert weights_diag["mode"] == "disabled"


def test_attach_base_plan_diagnostics_keeps_facts_only_contract() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
        trading_plan_generation_service_team_diagnostics as diag,
    )

    def _fake_attach_snapshot(**kwargs: object) -> dict[str, object]:
        out = _object_dict(kwargs["plan_diagnostics"])
        out["universe_exclusions"] = _object_dict(kwargs["snapshot_universe_exclusions"])
        return out

    out = gen._attach_base_plan_diagnostics(
        plan_diagnostics={"status": "ready"},
        snapshot_universe_exclusions={"stale": ["000001.SZ"]},
        portfolio_diag={"total_value": 1000.0},
        risk_hard_limits={"evidence": {"reentry_governance": {"status": "watch"}}},
        exec_diag={"status": "ok", "orders": [{"symbol": "000001.SZ"}]},
        attach_snapshot_universe_exclusions_to_plan_diagnostics=_fake_attach_snapshot,
        build_executable_orders_summary=lambda payload: {"order_count": len(payload.get("orders") or [])},
    )

    assert out["status"] == "ready"
    assert out["universe_exclusions"] == {"stale": ["000001.SZ"]}
    assert out["portfolio"] == {"total_value": 1000.0}
    assert out["risk_reentry_governance"] == {"status": "watch"}
    assert out["executable_orders"]["summary"] == {"order_count": 1}
    assert gen._attach_base_plan_diagnostics is diag.attach_base_plan_diagnostics


def test_attach_held_action_summary_diagnostics_mutates_dict_only() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
        trading_plan_generation_service_team_diagnostics as diag,
    )

    diagnostics: dict[str, object] = {"status": "ready"}

    gen._attach_held_action_summary_diagnostics(
        plan_diagnostics=diagnostics,
        held_action_same_direction_assist_summary={"enabled": True},
        held_action_h3_formal_owner_handoff_summary={"mode": "off"},
    )

    assert diagnostics["held_action_same_direction_assist"] == {"enabled": True}
    assert diagnostics["held_action_h3_formal_owner_handoff"] == {"mode": "off"}

    gen._attach_held_action_summary_diagnostics(
        plan_diagnostics=None,
        held_action_same_direction_assist_summary={"enabled": True},
        held_action_h3_formal_owner_handoff_summary={"mode": "off"},
    )
    assert gen._attach_held_action_summary_diagnostics is diag.attach_held_action_summary_diagnostics


def test_attach_seat_ownership_summary_diagnostic_keeps_existing_summary() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
        trading_plan_generation_service_team_diagnostics as diag,
    )

    calls: list[list[dict[str, object]]] = []

    def _fake_summary(signals_list: list[dict[str, object]]) -> dict[str, object]:
        calls.append(list(signals_list))
        return {"seat_count": 1}

    diagnostics: dict[str, object] = {}
    signals = [{"symbol": "000001.SZ"}]
    gen._attach_seat_ownership_summary_diagnostic(
        plan_diagnostics=diagnostics,
        signals_list=signals,
        build_seat_ownership_summary_from_signals_list=_fake_summary,
    )

    assert diagnostics["seat_ownership_summary"] == {"seat_count": 1}
    assert calls == [[{"symbol": "000001.SZ"}]]

    diagnostics_with_existing = {"seat_ownership_summary": {"seat_count": 9}}
    gen._attach_seat_ownership_summary_diagnostic(
        plan_diagnostics=diagnostics_with_existing,
        signals_list=signals,
        build_seat_ownership_summary_from_signals_list=_fake_summary,
    )

    assert diagnostics_with_existing["seat_ownership_summary"] == {"seat_count": 9}
    assert len(calls) == 1
    assert gen._attach_seat_ownership_summary_diagnostic is diag.attach_seat_ownership_summary_diagnostic


def test_attach_governed_artifact_facts_only_diagnostics_keeps_shell_contract() -> None:
    from types import SimpleNamespace

    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
        trading_plan_generation_service_team_diagnostics as diag,
    )

    calls: dict[str, object] = {}

    def _same_direction(*, signals_list: list[dict[str, object]], trader_type: str):
        calls["same_direction"] = {"signals": list(signals_list), "trader_type": trader_type}
        return [dict(row, same_direction=True) for row in signals_list], {"enabled": True}

    def _h3_handoff(*, signals_list: list[dict[str, object]], h3_formal_apply_mode: str):
        calls["h3_handoff"] = {"signals": list(signals_list), "mode": h3_formal_apply_mode}
        return [dict(row, h3=True) for row in signals_list], {"mode": h3_formal_apply_mode}

    def _seat_summary(signals_list: list[dict[str, object]]) -> dict[str, object]:
        calls["seat_summary"] = list(signals_list)
        return {"seat_count": len(signals_list)}

    out = gen._attach_governed_artifact_facts_only_diagnostics(
        plan_diagnostics={"status": "ready"},
        gov_signals={
            "000001.SZ": {"target_position": 0.1},
            "000002.SZ": {"target_position": 0.2},
        },
        gov_exec_diag={"status": "ready", "order_count": 2},
        trader_type="stable",
        cfg=SimpleNamespace(h3_formal_apply_mode="observe"),
        attach_held_action_same_direction_assist_to_signals=_same_direction,
        attach_held_action_h3_formal_owner_handoff_to_signals=_h3_handoff,
        build_seat_ownership_summary_from_signals_list=_seat_summary,
    )

    assert gen._attach_governed_artifact_facts_only_diagnostics is (
        diag.attach_governed_artifact_facts_only_diagnostics
    )
    assert [row["symbol"] for row in out["signals_list"]] == ["000001.SZ", "000002.SZ"]
    assert out["signals_list"][0]["same_direction"] is True
    assert out["signals_list"][0]["h3"] is True
    assert out["plan_diagnostics"]["status"] == "ready"
    assert out["plan_diagnostics"]["held_action_same_direction_assist"] == {"enabled": True}
    assert out["plan_diagnostics"]["held_action_h3_formal_owner_handoff"] == {"mode": "observe"}
    assert out["plan_diagnostics"]["seat_ownership_summary"] == {"seat_count": 2}
    assert out["plan_diagnostics"]["executable_orders"] == {"status": "ready", "order_count": 2}
    assert out["plan_diagnostics"]["governed"] is True
    assert calls["same_direction"] == {
        "signals": [
            {"symbol": "000001.SZ", "target_position": 0.1},
            {"symbol": "000002.SZ", "target_position": 0.2},
        ],
        "trader_type": "stable",
    }
    assert calls["h3_handoff"] == {
        "signals": [
            {"symbol": "000001.SZ", "target_position": 0.1, "same_direction": True},
            {"symbol": "000002.SZ", "target_position": 0.2, "same_direction": True},
        ],
        "mode": "observe",
    }


def test_attach_governed_artifact_facts_only_diagnostics_keeps_existing_seat_summary() -> None:
    from types import SimpleNamespace

    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
    )

    calls: list[object] = []

    def _same_direction(*, signals_list: list[dict[str, object]], trader_type: str):
        return list(signals_list), {}

    def _h3_handoff(*, signals_list: list[dict[str, object]], h3_formal_apply_mode: str):
        return list(signals_list), {}

    def _seat_summary(signals_list: list[dict[str, object]]) -> dict[str, object]:
        calls.append(list(signals_list))
        return {"seat_count": 1}

    out = gen._attach_governed_artifact_facts_only_diagnostics(
        plan_diagnostics={"seat_ownership_summary": {"seat_count": 9}},
        gov_signals={"000001.SZ": {"target_position": 0.1}},
        gov_exec_diag={"status": "ready"},
        trader_type=None,
        cfg=SimpleNamespace(h3_formal_apply_mode="off"),
        attach_held_action_same_direction_assist_to_signals=_same_direction,
        attach_held_action_h3_formal_owner_handoff_to_signals=_h3_handoff,
        build_seat_ownership_summary_from_signals_list=_seat_summary,
    )

    assert out["plan_diagnostics"]["seat_ownership_summary"] == {"seat_count": 9}
    assert calls == []


def test_build_team_account_exposure_error_diagnostic_keeps_contract() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
    )

    out = gen._build_team_account_exposure_error_diagnostic(ValueError("boom"))

    assert out == {
        "facts_only": True,
        "status": "error",
        "reason": "team_account_exposure_error:boom",
        "exposure_version": "team_account_exposure_v1",
        "inputs": {},
        "same_symbol": {},
        "industry_exposure": {},
        "theme_exposure": {},
        "summary": {},
    }


def test_build_team_seat_budget_error_diagnostic_keeps_contract() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
    )

    out = gen._build_team_seat_budget_error_diagnostic(RuntimeError("bad_budget"))

    assert out == {
        "facts_only": True,
        "status": "error",
        "reason": "team_seat_budget_error:bad_budget",
        "budget_version": "team_seat_budget_v1",
        "mode": "equal_weight_hard_limits_v1",
        "apply_mode_effective": "preview",
        "inputs": {},
        "global_budget": {},
        "seats": {},
    }


def test_attach_team_account_exposure_and_seat_budget_diagnostics_keeps_contract(monkeypatch) -> None:
    import zservices.trading.team_account_exposure_service as exposure_mod
    import zservices.trading.team_seat_budget_snapshot_service as budget_mod
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
        trading_plan_generation_service_team_diagnostics as diag,
    )

    calls: dict[str, Any] = {}

    def _fake_exposure(**kwargs: Any) -> dict[str, Any]:
        calls["exposure"] = dict(kwargs)
        return {
            "status": "success",
            "exposure_version": "team_account_exposure_v1",
            "summary": {"symbol_count": 1},
        }

    def _fake_budget(**kwargs: Any) -> dict[str, Any]:
        calls["budget"] = dict(kwargs)
        return {
            "status": "success",
            "budget_version": "team_seat_budget_v1",
            "trader_types": list(kwargs.get("trader_types") or []),
            "account_exposure": dict(kwargs.get("account_exposure") or {}),
        }

    monkeypatch.setattr(exposure_mod, "build_and_persist_team_account_exposure_snapshot", _fake_exposure)
    monkeypatch.setattr(budget_mod, "build_and_persist_team_seat_budget_snapshot", _fake_budget)

    diagnostics = {"per_trader": {"stable": {"before": True}, "data_manager": {"skip": True}}}
    signals = [{"symbol": "000001.SZ", "target_position": 0.1}]
    account_config: dict[str, object] = {"accounts": {"stable": {}}}
    cfg = object()

    gen._attach_team_account_exposure_and_seat_budget_diagnostics(
        plan_diagnostics=diagnostics,
        account_config=account_config,
        trader_type=None,
        as_of_date="2026-01-08",
        signals_list=signals,
        trader_types=["fallback"],
        cfg=cfg,
        risk_hard_limits={"status": "ok"},
    )

    assert gen._attach_team_account_exposure_and_seat_budget_diagnostics is (
        diag.attach_team_account_exposure_and_seat_budget_diagnostics
    )
    assert diagnostics["team_account_exposure"]["exposure_version"] == "team_account_exposure_v1"
    assert diagnostics["team_seat_budget"]["budget_version"] == "team_seat_budget_v1"
    assert diagnostics["team_seat_budget"]["trader_types"] == ["stable"]
    assert calls["exposure"] == {
        "as_of_date": "2026-01-08",
        "account_config": account_config,
        "signals_list": signals,
    }
    assert calls["budget"]["account_exposure"]["exposure_version"] == "team_account_exposure_v1"
    assert calls["budget"]["risk_hard_limits"] == {"status": "ok"}
    assert calls["budget"]["cfg"] is cfg


def test_build_market_env_error_diagnostics_keeps_contract() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
    )

    out = gen._build_market_env_error_diagnostics(exc=RuntimeError("market_down"), as_of_date="2026-01-02")

    assert out == {
        "market_env": {
            "status": "skipped",
            "reason": "market_env_evidence_error: market_down",
            "as_of_date": "2026-01-02",
        },
        "market_env_trader_suggestion": {
            "status": "skipped",
            "reason": "market_env_trader_suggestion_error: market_down",
            "as_of_date": "2026-01-02",
        },
        "risk_recommendations": {
            "status": "skipped",
            "reason": "risk_recommendations_error: market_down",
            "as_of_date": "2026-01-02",
        },
    }


def test_build_risk_recommendations_diagnostic_prefers_risk_hard_limits_thresholds() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
        trading_plan_generation_service_team_diagnostics as diag,
    )

    out = gen._build_risk_recommendations_diagnostic(
        risk_hard_limits={"evidence": {"thresholds": {"max_position_size": 0.2}}},
        market_env_cap_factor=0.5,
    )

    assert out["mode"] == "facts_only"
    assert out["market_env_cap_factor"] == 0.5
    assert out["base_thresholds_source"] == "risk_hard_limits"
    assert out["base_thresholds"] == {"max_position_size": 0.2}
    assert out["base_max_position_size"] == 0.2
    assert out["effective_max_position_size_after_cap"] == 0.1
    assert out["suggested_thresholds_after_cap"] == {"max_position_size": 0.1}
    assert out["note"] == "facts_only; canonical orders unchanged"
    assert gen._build_risk_recommendations_diagnostic is diag.build_risk_recommendations_diagnostic


def test_build_risk_recommendations_diagnostic_marks_missing_without_thresholds() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
    )

    out = gen._build_risk_recommendations_diagnostic(
        risk_hard_limits={},
        market_env_cap_factor=0.25,
    )

    assert out["base_thresholds_source"] == "missing"
    assert out["base_thresholds"] == {}
    assert out["base_max_position_size"] == 0.0
    assert out["effective_max_position_size_after_cap"] == 0.0
    assert out["suggested_thresholds_after_cap"] == {"max_position_size": 0.0}


def test_attach_generation_context_diagnostics_keeps_facts_only_contract() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
        trading_plan_generation_service_team_diagnostics as diag,
    )

    out = gen._attach_generation_context_diagnostics(
        plan_diagnostics={"status": "ready"},
        generation_limits_diag={"limit": 3},
        market_env_evidence={"regime": "normal"},
        market_env_trader_suggestions={"stable": {"bias": "hold"}},
        risk_hard_limits={"evidence": {"thresholds": {"max_position_size": 0.2}}},
        market_env_cap_factor=0.5,
        as_of_date="2026-01-02",
    )

    assert gen._attach_generation_context_diagnostics is diag.attach_generation_context_diagnostics
    assert out["status"] == "ready"
    assert out["generation_limits"] == {"limit": 3}
    assert out["market_env"] == {"regime": "normal"}
    assert out["market_env_trader_suggestion"] == {"stable": {"bias": "hold"}}
    assert out["risk_recommendations"]["mode"] == "facts_only"
    assert out["risk_recommendations"]["effective_max_position_size_after_cap"] == 0.1


def test_attach_generation_context_diagnostics_returns_error_buckets_on_bad_payload() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
    )

    class BadPayload:
        def __iter__(self):
            raise RuntimeError("limits_down")

    out = gen._attach_generation_context_diagnostics(
        plan_diagnostics={"status": "ready"},
        generation_limits_diag=BadPayload(),
        market_env_evidence={"regime": "normal"},
        market_env_trader_suggestions={"stable": {"bias": "hold"}},
        risk_hard_limits={},
        market_env_cap_factor=1.0,
        as_of_date="2026-01-02",
    )

    assert out["status"] == "ready"
    assert out["market_env"] == {
        "status": "skipped",
        "reason": "market_env_evidence_error: limits_down",
        "as_of_date": "2026-01-02",
    }
    assert out["market_env_trader_suggestion"]["reason"] == (
        "market_env_trader_suggestion_error: limits_down"
    )
    assert out["risk_recommendations"]["reason"] == "risk_recommendations_error: limits_down"


def test_build_data_freshness_error_diagnostic_keeps_contract() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
    )

    out = gen._build_data_freshness_error_diagnostic(
        exc=RuntimeError("local_data_down"),
        as_of_date="2026-01-02",
        symbol_count=3,
    )

    assert out == {
        "status": "skipped",
        "reason": "data_freshness_error: local_data_down",
        "as_of_date": "2026-01-02",
        "symbol_count": 3,
    }


def test_build_data_freshness_symbols_source_keeps_count_contract() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
    )

    out = gen._build_data_freshness_symbols_source(
        order_symbols=["000001.SZ", "000002.SZ"],
        signals={"000001.SZ": {}, "000003.SZ": {}},
        shares_by_symbol={"000004.SZ": 100},
        symbols_for_orders=["000001.SZ", "000005.SZ", "000005.SZ"],
        fresh_symbols=["000001.SZ", "000002.SZ", "000003.SZ", "000004.SZ", "000005.SZ"],
    )

    assert out == {
        "orders": 2,
        "signals": 2,
        "holdings": 1,
        "candidates": 3,
        "total_deduped": 5,
    }


def test_resolve_data_freshness_symbol_sets_uses_diagnostics_helper_and_preserves_order() -> None:
    from zservices.trading import trading_plan_generation_shared as shared
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
        trading_plan_generation_service_team_diagnostics as diag,
    )

    assert gen._resolve_data_freshness_symbol_sets is diag.resolve_data_freshness_symbol_sets

    out = gen._resolve_data_freshness_symbol_sets(
        trading_plan={
            "orders": [
                {"symbol": "000001.SZ"},
                {"symbol": ""},
                {"symbol": "000002.SZ"},
                {"symbol": "000001.SZ"},
            ]
        },
        signals={"000003.SZ": {}, "000001.SZ": {}},
        shares_by_symbol={"000004.SZ": 100, "000002.SZ": 200},
        symbols_for_orders=["000005.SZ", "000003.SZ", ""],
        dedup_keep_order_func=shared.dedup_keep_order,
    )

    assert out == {
        "order_symbols": ["000001.SZ", "000002.SZ"],
        "fresh_symbols": ["000001.SZ", "000002.SZ", "000003.SZ", "000004.SZ", "000005.SZ"],
    }


def test_attach_data_freshness_diagnostic_keeps_facts_only_contract() -> None:
    from zservices.trading import trading_plan_generation_shared as shared
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
        trading_plan_generation_service_team_diagnostics as diag,
    )

    calls: list[dict[str, object]] = []

    def fake_compute(**kwargs):
        calls.append(dict(kwargs))
        return {"status": "success", "symbol_count": len(kwargs["symbols"])}

    out = gen._attach_data_freshness_diagnostic(
        plan_diagnostics={"status": "ready"},
        trading_plan={"orders": [{"symbol": "000001.SZ"}, {"symbol": "000002.SZ"}]},
        signals={"000003.SZ": {}, "000001.SZ": {}},
        shares_by_symbol={"000004.SZ": 100},
        symbols_for_orders=["000005.SZ", "000003.SZ"],
        data_manager=object(),
        as_of_date="2026-01-02",
        lookback_days=20,
        dedup_keep_order_func=shared.dedup_keep_order,
        compute_local_ohlcv_freshness=fake_compute,
    )

    assert gen._attach_data_freshness_diagnostic is diag.attach_data_freshness_diagnostic
    assert out["status"] == "ready"
    assert calls[0]["symbols"] == [
        "000001.SZ",
        "000002.SZ",
        "000003.SZ",
        "000004.SZ",
        "000005.SZ",
    ]
    assert calls[0]["as_of_date"] == "2026-01-02"
    assert calls[0]["lookback_days"] == 20
    assert out["data_freshness"]["status"] == "success"
    assert out["data_freshness"]["symbol_count"] == 5
    assert out["data_freshness"]["symbols_source"] == {
        "orders": 2,
        "signals": 2,
        "holdings": 1,
        "candidates": 2,
        "total_deduped": 5,
    }


def test_attach_data_freshness_diagnostic_keeps_error_contract() -> None:
    from zservices.trading import trading_plan_generation_shared as shared
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
    )

    def fake_compute(**_kwargs):
        raise RuntimeError("local_data_down")

    out = gen._attach_data_freshness_diagnostic(
        plan_diagnostics={"status": "ready"},
        trading_plan={"orders": [{"symbol": "000001.SZ"}]},
        signals={"000002.SZ": {}},
        shares_by_symbol={},
        symbols_for_orders=[],
        data_manager=object(),
        as_of_date="2026-01-02",
        lookback_days=20,
        dedup_keep_order_func=shared.dedup_keep_order,
        compute_local_ohlcv_freshness=fake_compute,
    )

    assert out["status"] == "ready"
    assert out["data_freshness"] == {
        "status": "skipped",
        "reason": "data_freshness_error: local_data_down",
        "as_of_date": "2026-01-02",
        "symbol_count": 2,
    }


def test_build_position_sizing_preview_error_diagnostic_keeps_contract() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
    )

    out = gen._build_position_sizing_preview_error_diagnostic(
        exc=ValueError("vol_error"),
        as_of_date="2026-01-02",
    )

    assert out == {
        "status": "skipped",
        "reason": "position_sizing_preview_error: vol_error",
        "as_of_date": "2026-01-02",
    }


def test_attach_position_sizing_preview_diagnostic_keeps_facts_only_contract() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
        trading_plan_generation_service_team_diagnostics as diag,
    )

    calls: list[dict[str, object]] = []

    def fake_compute(**kwargs):
        calls.append(dict(kwargs))
        return {"status": "success", "symbol_count": len(kwargs["symbols"])}

    out = gen._attach_position_sizing_preview_diagnostic(
        plan_diagnostics={"status": "ready"},
        data_manager=object(),
        signals={"000001.SZ": {}, "000002.SZ": {}},
        as_of_date="2026-01-02",
        lookback_days=20,
        compute_local_volatility_evidence=fake_compute,
    )

    assert gen._attach_position_sizing_preview_diagnostic is diag.attach_position_sizing_preview_diagnostic
    assert out["status"] == "ready"
    assert calls[0]["symbols"] == ["000001.SZ", "000002.SZ"]
    assert calls[0]["as_of_date"] == "2026-01-02"
    assert calls[0]["lookback_days"] == 20
    assert out["position_sizing_preview"] == {"status": "success", "symbol_count": 2}


def test_attach_position_sizing_preview_diagnostic_keeps_existing_preview() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
    )

    def fail_if_called(**_kwargs):
        raise AssertionError("compute should not be called when preview already exists")

    out = gen._attach_position_sizing_preview_diagnostic(
        plan_diagnostics={"position_sizing_preview": {"status": "existing"}},
        data_manager=object(),
        signals={"000001.SZ": {}},
        as_of_date="2026-01-02",
        lookback_days=20,
        compute_local_volatility_evidence=fail_if_called,
    )

    assert out == {"position_sizing_preview": {"status": "existing"}}


def test_attach_position_sizing_preview_diagnostic_keeps_error_contract() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
    )

    def fake_compute(**_kwargs):
        raise RuntimeError("vol_down")

    out = gen._attach_position_sizing_preview_diagnostic(
        plan_diagnostics={"status": "ready"},
        data_manager=object(),
        signals={"000001.SZ": {}},
        as_of_date="2026-01-02",
        lookback_days=20,
        compute_local_volatility_evidence=fake_compute,
    )

    assert out["status"] == "ready"
    assert out["position_sizing_preview"] == {
        "status": "skipped",
        "reason": "position_sizing_preview_error: vol_down",
        "as_of_date": "2026-01-02",
    }


def test_resolve_per_trader_no_signal_reason_keeps_fallback_contract() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
        trading_plan_generation_service_team_diagnostics as diag,
    )

    assert gen._resolve_per_trader_no_signal_reason is diag.resolve_per_trader_no_signal_reason
    assert (
        gen._resolve_per_trader_no_signal_reason(
            symbols_for_orders=[],
            snapshot_path="",
            plan_diagnostics={},
        )
        == "no_candidates"
    )
    assert (
        gen._resolve_per_trader_no_signal_reason(
            symbols_for_orders=["000001.SZ"],
            snapshot_path="runtime_data/snapshot.json",
            plan_diagnostics={"trader": {"reason": "rl_error"}},
        )
        == "rl_error"
    )
    assert (
        gen._resolve_per_trader_no_signal_reason(
            symbols_for_orders=["000001.SZ"],
            snapshot_path="runtime_data/snapshot.json",
            plan_diagnostics={"reason": "missing_stock_selection_snapshot"},
        )
        == "missing_stock_selection_snapshot"
    )


def test_build_per_trader_fail_fast_diagnostics_keeps_shell_contract() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
        trading_plan_generation_service_team_diagnostics as diag,
    )

    assert gen._build_per_trader_fail_fast_diagnostics is diag.build_per_trader_fail_fast_diagnostics

    with_snapshot = gen._build_per_trader_fail_fast_diagnostics(
        has_snapshot=True,
        snapshot_path="runtime_data/snapshot.json",
        dm_reason="ok",
        trader_diag={"reason": "no_local_ohlcv"},
        excluded_info={"excluded": ["000001.SZ"]},
        snapshot_universe_exclusions={"stale": ["000002.SZ"]},
    )

    assert with_snapshot == {
        "data_manager": {"reason": "ok"},
        "trader": {"reason": "no_local_ohlcv"},
        "universe_exclusions": {"stale": ["000002.SZ"]},
        "candidate_pool_exclusions": {"excluded": ["000001.SZ"]},
        "fail_fast": True,
    }

    missing_snapshot = gen._build_per_trader_fail_fast_diagnostics(
        has_snapshot=False,
        snapshot_path="runtime_data/missing_snapshot.json",
        excluded_info={"excluded": ["000003.SZ"]},
    )

    assert missing_snapshot == {
        "reason": "missing_stock_selection_snapshot",
        "candidate_pool_exclusions": {"excluded": ["000003.SZ"]},
        "fail_fast": True,
    }

    missing_path = gen._build_per_trader_fail_fast_diagnostics(
        has_snapshot=False,
        snapshot_path="",
    )

    assert missing_path == {
        "reason": "missing_stock_selection_snapshot_path",
        "fail_fast": True,
    }


def test_attach_candidate_pool_exclusions_diagnostic_keeps_shell_contract() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
        trading_plan_generation_service_team_diagnostics as diag,
    )

    assert (
        gen._attach_candidate_pool_exclusions_diagnostic
        is diag.attach_candidate_pool_exclusions_diagnostic
    )

    created = gen._attach_candidate_pool_exclusions_diagnostic(
        plan_diagnostics=None,
        excluded_info={"excluded": ["000001.SZ"]},
    )
    assert created == {"candidate_pool_exclusions": {"excluded": ["000001.SZ"]}}

    existing = {"status": "ready"}
    out = gen._attach_candidate_pool_exclusions_diagnostic(
        plan_diagnostics=existing,
        excluded_info={"blocked": ["000002.SZ"]},
    )
    assert out is existing
    assert existing == {
        "status": "ready",
        "candidate_pool_exclusions": {"blocked": ["000002.SZ"]},
    }

    unchanged = {"status": "ready"}
    assert (
        gen._attach_candidate_pool_exclusions_diagnostic(
            plan_diagnostics=unchanged,
            excluded_info={},
        )
        is unchanged
    )
    assert unchanged == {"status": "ready"}


def test_attach_trade_gate_diagnostic_keeps_copy_contract() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
    )

    diagnostics = {"status": "ready"}
    trade_gate = {"gate_version_id": "gate_v0"}

    out = gen._attach_trade_gate_diagnostic(plan_diagnostics=diagnostics, trade_gate=trade_gate)

    assert out == {"status": "ready", "trade_gate": {"gate_version_id": "gate_v0"}}
    assert out is not diagnostics
    assert diagnostics == {"status": "ready"}
    assert gen._attach_trade_gate_diagnostic(plan_diagnostics=diagnostics, trade_gate=None) == diagnostics
    assert gen._attach_trade_gate_diagnostic(plan_diagnostics=None, trade_gate=trade_gate) is None


def test_team_signal_homogeneity_and_contribution_summary_keep_readout_contract() -> None:
    from zservices.trading import trading_plan_generation_service as svc

    homogeneity = svc.compute_team_signal_homogeneity(
        per_trader_signals={
            "stable": {
                "000001.SZ": {"raw_strength": 0.8},
                "000002.SZ": {"raw_strength": 0.5},
            },
            "trend": {
                "000001.SZ": {"raw_strength": 0.7},
                "000003.SZ": {"raw_strength": 0.6},
            },
        },
        ranked=[
            ("000001.SZ", 0.8, 2, 1.5),
            ("000002.SZ", 0.5, 1, 0.5),
            ("000003.SZ", 0.6, 1, 0.6),
        ],
        chosen=["000001.SZ", "000002.SZ"],
    )

    assert homogeneity["facts_only"] is True
    assert homogeneity["trader_count"] == 2
    assert homogeneity["symbol_count_by_trader"] == {"stable": 2, "trend": 2}
    assert homogeneity["pairwise_jaccard"] == [
        {
            "a": "stable",
            "b": "trend",
            "intersection": 1,
            "union": 3,
            "jaccard": 1.0 / 3.0,
        }
    ]
    assert homogeneity["max_pairwise_jaccard"] == homogeneity["pairwise_jaccard"][0]
    assert homogeneity["consensus_count_stats"] == {
        "scope": "chosen",
        "count": 2,
        "min": 1,
        "max": 2,
        "avg": 1.5,
    }

    contribution = svc.compute_team_contribution_summary(
        contribs={
            "000001.SZ": [("stable", 0.8, 0.6), ("trend", 0.7, 0.4)],
            "000002.SZ": [("stable", 0.5, 0.6)],
        },
        chosen=["000001.SZ", "000002.SZ"],
        weights_by_trader={"stable": 0.6, "trend": 0.4, "explorer": 0.0},
    )

    assert contribution["facts_only"] is True
    assert contribution["scope"] == "chosen_symbols"
    assert contribution["chosen_symbol_count"] == 2
    assert contribution["total_weighted_score"] == pytest.approx(1.06)
    contribution_rows = contribution["by_trader"]
    assert isinstance(contribution_rows, list)
    assert contribution_rows[0] == {
        "trader": "stable",
        "weight_used": 0.6,
        "contribution_score": pytest.approx(0.78),
        "contribution_pct": pytest.approx(0.7358490566037735),
        "symbol_count": 2,
    }
    assert contribution_rows[1] == {
        "trader": "trend",
        "weight_used": 0.4,
        "contribution_score": pytest.approx(0.28),
        "contribution_pct": pytest.approx(0.2641509433962264),
        "symbol_count": 1,
    }
    assert contribution_rows[2] == {
        "trader": "explorer",
        "weight_used": 0.0,
        "contribution_score": 0.0,
        "contribution_pct": 0.0,
        "symbol_count": 0,
    }

    assert svc.compute_team_contribution_summary(
        contribs={},
        chosen=[],
        weights_by_trader={"stable": 0.6},
    ) == {"facts_only": True, "reason": "no_chosen_symbols"}


def test_attach_post_plan_facts_only_diagnostics_keeps_shell_contract() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
        trading_plan_generation_service_team_diagnostics as diag,
    )

    cfg = type("Cfg", (), {"h3_formal_apply_mode": "off"})()

    def _same_direction(**kwargs: object) -> tuple[list[dict[str, object]], dict[str, object]]:
        rows = _object_list(kwargs["signals_list"])
        rows.append({"symbol": "000002.SZ", "held_action": "assist"})
        return rows, {"enabled": True}

    def _h3_handoff(**kwargs: object) -> tuple[list[dict[str, object]], dict[str, object]]:
        return _object_list(kwargs["signals_list"]), {"mode": kwargs["h3_formal_apply_mode"]}

    def _seat_summary(rows: list[dict[str, object]]) -> dict[str, object]:
        return {"seat_count": len(rows)}

    def _trade_gate(**kwargs: object) -> dict[str, object]:
        return {"gate_version_id": "gate_v0", "kwargs": dict(kwargs)}

    out = gen._attach_post_plan_facts_only_diagnostics(
        plan_diagnostics={"status": "ready"},
        signals={"000001.SZ": {"target_position": 0.1}},
        trading_plan={"orders": [{"symbol": "000001.SZ"}], "status": "success"},
        account_config=None,
        trader_type=None,
        as_of_date="2026-01-02",
        trader_types=["stable"],
        cfg=cfg,
        risk_hard_limits={"status": "ok", "evidence": {"thresholds": {"max_position_size": 0.2}}},
        generation_limits_diag={"status": "ready"},
        market_env_evidence={"bucket": "normal"},
        market_env_trader_suggestions={"stable": {"cap_factor": 1.0}},
        market_env_cap_factor=0.8,
        shares_by_symbol={"000003.SZ": 100},
        symbols_for_orders=["000004.SZ"],
        data_manager=object(),
        lookback_days=20,
        attach_held_action_same_direction_assist_to_signals=_same_direction,
        attach_held_action_h3_formal_owner_handoff_to_signals=_h3_handoff,
        build_seat_ownership_summary_from_signals_list=_seat_summary,
        build_trade_gate_fact=_trade_gate,
        build_signals_summary=lambda signals: {"symbol_count": len(signals)},
        build_plan_summary=lambda plan: {"status": plan.get("status")},
        dedup_keep_order_func=lambda rows: list(dict.fromkeys(rows)),
        compute_local_ohlcv_freshness=lambda **kwargs: {"status": "success", "symbols": kwargs["symbols"]},
        compute_local_volatility_evidence=lambda **kwargs: {
            "status": "success",
            "symbol_count": len(kwargs["symbols"]),
        },
    )

    assert gen._attach_post_plan_facts_only_diagnostics is diag.attach_post_plan_facts_only_diagnostics
    assert out["signals_list"] == [
        {"symbol": "000001.SZ", "target_position": 0.1},
        {"symbol": "000002.SZ", "held_action": "assist"},
    ]
    diagnostics = out["plan_diagnostics"]
    assert diagnostics["held_action_same_direction_assist"] == {"enabled": True}
    assert diagnostics["held_action_h3_formal_owner_handoff"] == {"mode": "off"}
    assert diagnostics["seat_ownership_summary"] == {"seat_count": 2}
    assert diagnostics["trade_gate"]["gate_version_id"] == "gate_v0"
    assert diagnostics["generation_limits"] == {"status": "ready"}
    assert diagnostics["risk_recommendations"]["effective_max_position_size_after_cap"] == 0.16000000000000003
    assert diagnostics["data_freshness"]["status"] == "success"
    assert diagnostics["position_sizing_preview"] == {"status": "success", "symbol_count": 1}
    assert out["trade_gate"]["kwargs"]["selected_symbols"] == ["000001.SZ"]


def test_build_official_full_plan_keeps_shell_contract() -> None:
    from zservices.trading import trading_plan_generation_shared as shared
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
    )

    cfg = type(
        "Cfg",
        (),
        {
            "commission": 0.001,
            "slippage": 0.001,
            "cost_model_id": "test_cost",
        },
    )()
    validation_calls: list[dict[str, object]] = []

    def _fake_evidence(**kwargs: object) -> dict[str, object]:
        return {"status": "ok", "kwargs": dict(kwargs)}

    def _fake_to_jsonable(value: object) -> object:
        return value

    def _fake_attach(payload: dict[str, object]) -> None:
        validation_calls.append(payload)

    out = gen._build_official_full_plan(
        as_of_date="2026-01-02",
        trader_type_label="default",
        cfg=cfg,
        generated_at="2026-01-02T00:00:00Z",
        market_env_metadata={"status": "ready"},
        stock_selection_metadata={"snapshot_path": "runtime_data/x.json"},
        rl_runtime_metadata={"status": "ready"},
        trading_plan={"orders": [], "status": "no_signals"},
        signals_list=[{"symbol": "000001.SZ", "target_position": 0.1}],
        plan_inputs_effective={"default": {"x": 1}},
        plan_diagnostics={"status": "ready"},
        trade_gate={"gate_version_id": "gate_v0"},
        governance={"cap_factor": 0.8},
        build_trader_evidence_snapshot=_fake_evidence,
        to_jsonable_func=_fake_to_jsonable,
        attach_contract_validation_func=_fake_attach,
    )

    out_payload = _object_dict(out)
    plan_metadata = _object_dict(out_payload.get("plan_metadata"))
    trader_evidence = _object_dict(out_payload.get("trader_evidence"))
    assert plan_metadata["as_of_date"] == "2026-01-02"
    assert plan_metadata["trader_type"] == "default"
    assert plan_metadata["plan_type"] == "official"
    assert gen._build_plan_metadata is shared.build_plan_metadata
    assert out_payload["trading_plan"] == {"orders": [], "status": "no_signals"}
    assert out_payload["signals"] == [{"symbol": "000001.SZ", "target_position": 0.1}]
    assert out_payload["trade_gate"] == {"gate_version_id": "gate_v0"}
    assert out_payload["diagnostics"] == {"status": "ready"}
    assert out_payload["plan_inputs"] == {"default": {"x": 1}}
    assert trader_evidence["status"] == "ok"
    assert validation_calls == [out]
    assert gen._build_official_full_plan is shared.build_official_full_plan


def test_plan_metadata_loaders_keep_shared_shell_contract() -> None:
    from zservices.trading import trading_plan_generation_shared as shared
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
    )

    assert gen._find_stock_selector_registry_entry is shared.find_stock_selector_registry_entry
    assert gen._load_plan_artifact_metadata is shared.load_plan_artifact_metadata
    assert gen._load_stock_selection_plan_metadata is shared.load_stock_selection_plan_metadata
    assert gen._load_rl_runtime_plan_metadata is shared.load_rl_runtime_plan_metadata

    calls: dict[str, dict] = {}

    def _load_market_env_plan_metadata(**kwargs):  # noqa: ANN003
        calls["market_env"] = dict(kwargs)
        return {"market_env_status": "ready"}

    def _load_stock_selection_plan_metadata(**kwargs):  # noqa: ANN003
        calls["stock_selection"] = dict(kwargs)
        return {"stock_selection_status": "ready"}

    def _load_rl_runtime_plan_metadata(**kwargs):  # noqa: ANN003
        calls["rl_runtime"] = dict(kwargs)
        return {"rl_runtime_status": "ready"}

    snapshot = {"snapshot_id": "snap_1"}
    out = gen._load_plan_artifact_metadata(
        market_env_evidence={"regime": "risk_on"},
        snapshot=snapshot,
        snapshot_path="runtime_data/snapshot.json",
        trader_type_label="stable",
        load_market_env_plan_metadata=_load_market_env_plan_metadata,
        load_stock_selection_plan_metadata=_load_stock_selection_plan_metadata,
        load_rl_runtime_plan_metadata=_load_rl_runtime_plan_metadata,
    )

    assert out == {
        "market_env_metadata": {"market_env_status": "ready"},
        "stock_selection_metadata": {"stock_selection_status": "ready"},
        "rl_runtime_metadata": {"rl_runtime_status": "ready"},
    }
    assert calls["market_env"] == {"market_env_evidence": {"regime": "risk_on"}}
    assert calls["stock_selection"] == {
        "snapshot": snapshot,
        "snapshot_path": "runtime_data/snapshot.json",
    }
    assert calls["rl_runtime"] == {"trader_type": "stable"}


def test_generate_module_lazy_import_helpers_keep_shared_shell_contract() -> None:
    from zservices.trading import trading_plan_generation_shared as shared
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
    )

    assert gen._plan_inputs is shared.plan_inputs_module
    assert gen._plan_inputs_helper is shared.plan_inputs_helper
    assert gen._effective_limits is shared.effective_limits_module
    assert gen._market_env is shared.market_env_module
    assert gen._position_sizing is shared.position_sizing_module
    assert gen._plan_inputs().__name__.endswith("trading_plan_generation_service_generate_plan_inputs")
    assert gen._effective_limits().__name__.endswith("trading_plan_generation_service_effective_limits")


def test_resolve_plan_generation_targets_keeps_default_and_dedup_contract() -> None:
    from zservices.trading import trading_plan_generation_shared as shared
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
    )

    assert gen._resolve_plan_generation_targets is shared.resolve_plan_generation_targets
    assert gen._resolve_plan_generation_targets(None) == [None]
    assert gen._resolve_plan_generation_targets([]) == [None]
    assert gen._resolve_plan_generation_targets(["default", "", "stable", "stable", "trend"]) == [
        None,
        "stable",
        "trend",
    ]


def test_resolve_plan_output_paths_keeps_formal_and_trader_artifact_contract(tmp_path: Path) -> None:
    from zservices.trading import trading_plan_generation_shared as shared
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
    )

    output_dir = tmp_path.as_posix()

    default_paths = gen._resolve_plan_output_paths(output_dir, None)
    assert default_paths == {
        "canonical_path": (tmp_path / "trading_plan_final.json").as_posix(),
        "governed_path": (tmp_path / "trading_plan_governed_final.json").as_posix(),
        "formal_baseline_path": (tmp_path / "trading_plan_baseline.json").as_posix(),
    }

    stable_paths = gen._resolve_plan_output_paths(output_dir, "stable")
    assert stable_paths == {
        "canonical_path": (tmp_path / "trading_plan_stable.json").as_posix(),
        "governed_path": (tmp_path / "trading_plan_governed_stable.json").as_posix(),
        "formal_baseline_path": "",
    }
    assert gen._resolve_plan_output_paths is shared.resolve_plan_output_paths


def test_build_plan_artifact_context_uses_shared_helper_and_preserves_paths(tmp_path: Path) -> None:
    from zservices.trading import trading_plan_generation_shared as shared
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
    )

    out = gen._build_plan_artifact_context(
        output_dir=tmp_path.as_posix(),
        trader_type=None,
        utc_now_func=lambda: "2026-06-20T01:50:00Z",
    )

    assert gen._build_plan_artifact_context is shared.build_plan_artifact_context
    assert out == {
        "generated_at": "2026-06-20T01:50:00Z",
        "trader_type_label": "default",
        "plan_output_paths": {
            "canonical_path": (tmp_path / "trading_plan_final.json").as_posix(),
            "governed_path": (tmp_path / "trading_plan_governed_final.json").as_posix(),
            "formal_baseline_path": (tmp_path / "trading_plan_baseline.json").as_posix(),
        },
        "canonical_path": (tmp_path / "trading_plan_final.json").as_posix(),
        "governed_path": (tmp_path / "trading_plan_governed_final.json").as_posix(),
        "formal_baseline_path": (tmp_path / "trading_plan_baseline.json").as_posix(),
    }

    stable = gen._build_plan_artifact_context(
        output_dir=tmp_path.as_posix(),
        trader_type="stable",
        utc_now_func=lambda: "2026-06-20T01:51:00Z",
    )
    assert stable["generated_at"] == "2026-06-20T01:51:00Z"
    assert stable["trader_type_label"] == "stable"
    assert stable["canonical_path"] == (tmp_path / "trading_plan_stable.json").as_posix()
    assert stable["governed_path"] == (tmp_path / "trading_plan_governed_stable.json").as_posix()
    assert stable["formal_baseline_path"] == ""


def test_build_plan_artifact_runtime_context_uses_shared_helper_and_preserves_metadata(tmp_path: Path) -> None:
    from zservices.trading import trading_plan_generation_shared as shared
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
    )

    def load_market_env_plan_metadata(**kwargs):  # noqa: ANN003
        assert kwargs["market_env_evidence"] == {"status": "ready"}
        return {"market_env_status": "ready"}

    def load_stock_selection_plan_metadata(**kwargs):  # noqa: ANN003
        assert kwargs["snapshot"] == {"symbols": ["000001.SZ"]}
        assert kwargs["snapshot_path"] == "runtime_data/snapshot.json"
        return {"stock_selection_status": "ready"}

    def load_rl_runtime_plan_metadata(**kwargs):  # noqa: ANN003
        assert kwargs["trader_type"] == "stable"
        return {"rl_runtime_status": "ready"}

    out = gen._build_plan_artifact_runtime_context(
        output_dir=tmp_path.as_posix(),
        trader_type="stable",
        utc_now_func=lambda: "2026-06-20T01:52:00Z",
        market_env_evidence={"status": "ready"},
        snapshot={"symbols": ["000001.SZ"]},
        snapshot_path="runtime_data/snapshot.json",
        load_market_env_plan_metadata=load_market_env_plan_metadata,
        load_stock_selection_plan_metadata=load_stock_selection_plan_metadata,
        load_rl_runtime_plan_metadata=load_rl_runtime_plan_metadata,
    )

    assert gen._build_plan_artifact_runtime_context is shared.build_plan_artifact_runtime_context
    assert out["generated_at"] == "2026-06-20T01:52:00Z"
    assert out["trader_type_label"] == "stable"
    assert out["canonical_path"] == (tmp_path / "trading_plan_stable.json").as_posix()
    assert out["governed_path"] == (tmp_path / "trading_plan_governed_stable.json").as_posix()
    assert out["formal_baseline_path"] == ""
    assert out["market_env_metadata"] == {"market_env_status": "ready"}
    assert out["stock_selection_metadata"] == {"stock_selection_status": "ready"}
    assert out["rl_runtime_metadata"] == {"rl_runtime_status": "ready"}


def test_unpack_plan_artifact_runtime_context_uses_shared_helper_and_coerces_fields() -> None:
    from zservices.trading import trading_plan_generation_shared as shared
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
    )

    out = gen._unpack_plan_artifact_runtime_context(
        {
            "generated_at": 123,
            "trader_type_label": "default",
            "market_env_metadata": {"status": "ready"},
            "stock_selection_metadata": None,
            "rl_runtime_metadata": {"version": "v1"},
            "canonical_path": Path("reports/trader_plans/2026-06-20/trading_plan_final.json"),
            "governed_path": "reports/trader_plans/2026-06-20/trading_plan_governed.json",
            "formal_baseline_path": "",
        }
    )

    assert gen._unpack_plan_artifact_runtime_context is shared.unpack_plan_artifact_runtime_context
    assert out["generated_at"] == "123"
    assert out["trader_type_label"] == "default"
    assert out["market_env_metadata"] == {"status": "ready"}
    assert out["stock_selection_metadata"] == {}
    assert out["rl_runtime_metadata"] == {"version": "v1"}
    assert out["canonical_path"] == "reports/trader_plans/2026-06-20/trading_plan_final.json"
    assert out["governed_path"] == "reports/trader_plans/2026-06-20/trading_plan_governed.json"
    assert out["formal_baseline_path"] == ""


def test_build_plan_artifact_runtime_fields_uses_shared_helper_and_matches_context_unpack(
    tmp_path: Path,
) -> None:
    from zservices.trading import trading_plan_generation_shared as shared
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
    )

    def load_market_env_plan_metadata(**kwargs):  # noqa: ANN003
        assert kwargs["market_env_evidence"] == {"status": "ready"}
        return {"market_env_status": "ready"}

    def load_stock_selection_plan_metadata(**kwargs):  # noqa: ANN003
        assert kwargs["snapshot"] == {"symbols": ["000001.SZ"]}
        assert kwargs["snapshot_path"] == "runtime_data/snapshot.json"
        return {"stock_selection_status": "ready"}

    def load_rl_runtime_plan_metadata(**kwargs):  # noqa: ANN003
        assert kwargs["trader_type"] == "stable"
        return {"rl_runtime_status": "ready"}

    output_dir = tmp_path.as_posix()
    trader_type = "stable"

    def utc_now_func() -> str:
        return "2026-06-20T01:53:00Z"

    market_env_evidence = {"status": "ready"}
    snapshot = {"symbols": ["000001.SZ"]}
    snapshot_path = "runtime_data/snapshot.json"

    out = gen._build_plan_artifact_runtime_fields(
        output_dir=output_dir,
        trader_type=trader_type,
        utc_now_func=utc_now_func,
        market_env_evidence=market_env_evidence,
        snapshot=snapshot,
        snapshot_path=snapshot_path,
        load_market_env_plan_metadata=load_market_env_plan_metadata,
        load_stock_selection_plan_metadata=load_stock_selection_plan_metadata,
        load_rl_runtime_plan_metadata=load_rl_runtime_plan_metadata,
    )
    expected = shared.unpack_plan_artifact_runtime_context(
        shared.build_plan_artifact_runtime_context(
            output_dir=output_dir,
            trader_type=trader_type,
            utc_now_func=utc_now_func,
            market_env_evidence=market_env_evidence,
            snapshot=snapshot,
            snapshot_path=snapshot_path,
            load_market_env_plan_metadata=load_market_env_plan_metadata,
            load_stock_selection_plan_metadata=load_stock_selection_plan_metadata,
            load_rl_runtime_plan_metadata=load_rl_runtime_plan_metadata,
        )
    )

    assert gen._build_plan_artifact_runtime_fields is shared.build_plan_artifact_runtime_fields
    assert out == expected
    assert out["generated_at"] == "2026-06-20T01:53:00Z"
    assert out["canonical_path"] == (tmp_path / "trading_plan_stable.json").as_posix()
    assert out["market_env_metadata"] == {"market_env_status": "ready"}
    assert out["stock_selection_metadata"] == {"stock_selection_status": "ready"}
    assert out["rl_runtime_metadata"] == {"rl_runtime_status": "ready"}


def test_build_held_add_experiment_compare_preview_keeps_order_and_limit() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
        trading_plan_generation_service_held_action_helpers as held_helpers,
    )

    baseline_signals = [
        {"symbol": "000001.SZ", "target_position": 0.1, "seat_action_mode": "held_reduce"},
        {"symbol": "000002.SZ", "target_position": "bad", "action": "buy"},
        {"symbol": "000003.SZ", "target_position": 0.3, "seat_action_mode": "limited_buy"},
    ]
    experiment_signals = [
        {"symbol": "000002.SZ", "target_position": 0.25, "seat_action_mode": "active_buy"},
        {"symbol": "000004.SZ", "target_position": 0.4, "seat_action_mode": "held_exit"},
        {"symbol": "000005.SZ", "target_position": 0.5},
        {"symbol": "000006.SZ", "target_position": 0.6},
        {"symbol": "000007.SZ", "target_position": 0.7},
        {"symbol": "000008.SZ", "target_position": 0.8},
    ]

    out = gen._build_held_add_experiment_compare_preview(
        baseline_signals_list=baseline_signals,
        experiment_signals_list=experiment_signals,
    )

    assert [row["symbol"] for row in out] == [
        "000002.SZ",
        "000004.SZ",
        "000005.SZ",
        "000006.SZ",
        "000007.SZ",
    ]
    assert out[0] == {
        "symbol": "000002.SZ",
        "baseline_action": "buy",
        "experiment_action": "buy",
        "baseline_target_position": 0.0,
        "experiment_target_position": 0.25,
        "delta_target_position": 0.25,
    }
    assert out[1]["baseline_action"] == "hold"
    assert out[1]["experiment_action"] == "sell"
    assert out[2]["baseline_action"] == "hold"
    assert out[2]["experiment_action"] == "hold"
    assert len(out) == 5
    assert gen._build_held_add_experiment_compare_preview is held_helpers.build_held_add_experiment_compare_preview


def test_should_build_held_add_experiment_keeps_trigger_contract() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
        trading_plan_generation_service_held_action_helpers as held_helpers,
    )

    assert gen._should_build_held_add_experiment(
        trader_type_label="explorer",
        experiment_flags={},
        held_add_experiment_flag="explorer_held_add",
    ) is True
    assert gen._should_build_held_add_experiment(
        trader_type_label="stable",
        experiment_flags={"stable_held_add": True},
        held_add_experiment_flag="stable_held_add",
    ) is True
    assert gen._should_build_held_add_experiment(
        trader_type_label="stable",
        experiment_flags={"stable_held_add": False},
        held_add_experiment_flag="stable_held_add",
    ) is False
    assert gen._should_build_held_add_experiment(
        trader_type_label="",
        experiment_flags={"_held_add": True},
        held_add_experiment_flag="",
    ) is False
    assert gen._should_build_held_add_experiment is held_helpers.should_build_held_add_experiment


def test_resolve_held_add_experiment_context_uses_helper_and_preserves_trigger_contract() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
        trading_plan_generation_service_held_action_helpers as held_helpers,
    )

    assert gen._resolve_held_add_experiment_context is held_helpers.resolve_held_add_experiment_context

    explorer = gen._resolve_held_add_experiment_context(
        plan_inputs={},
        trader_type="explorer",
    )
    stable_enabled = gen._resolve_held_add_experiment_context(
        plan_inputs={
            "default": {
                "portfolio_context": {
                    "experiment_flags": {"stable_held_add": True, "other_flag": True},
                }
            }
        },
        trader_type="stable",
    )
    stable_disabled = gen._resolve_held_add_experiment_context(
        plan_inputs={"default": {"portfolio_context": {"experiment_flags": {"stable_held_add": False}}}},
        trader_type="stable",
    )
    default_context = gen._resolve_held_add_experiment_context(
        plan_inputs={"default": {"portfolio_context": {"experiment_flags": {"_held_add": True}}}},
        trader_type=None,
    )

    assert explorer == {
        "trader_type_label": "explorer",
        "experiment_flags": {},
        "held_add_experiment_flag": "explorer_held_add",
        "should_build": True,
    }
    assert stable_enabled == {
        "trader_type_label": "stable",
        "experiment_flags": {"stable_held_add": True, "other_flag": True},
        "held_add_experiment_flag": "stable_held_add",
        "should_build": True,
    }
    assert stable_disabled["should_build"] is False
    assert default_context == {
        "trader_type_label": "",
        "experiment_flags": {"_held_add": True},
        "held_add_experiment_flag": "",
        "should_build": False,
    }


def test_build_held_add_experiment_plan_inputs_sets_flag_without_mutating_source() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
        trading_plan_generation_service_held_action_helpers as held_helpers,
    )

    canonical_plan_inputs = {
        "default": {
            "portfolio_context": {
                "experiment_flags": {"old_flag": True},
                "cash": 1000,
            },
            "other": {"x": 1},
        },
        "stable": {"payload": True},
    }

    out = gen._build_held_add_experiment_plan_inputs(
        canonical_plan_inputs=canonical_plan_inputs,
        held_add_experiment_flag="explorer_held_add",
    )

    out_payload = _object_dict(out)
    default_inputs = _object_dict(out_payload["default"])
    default_portfolio_context = _object_dict(default_inputs["portfolio_context"])
    source_default_inputs = _object_dict(canonical_plan_inputs["default"])
    source_portfolio_context = _object_dict(source_default_inputs["portfolio_context"])
    assert default_portfolio_context["experiment_flags"] == {
        "old_flag": True,
        "explorer_held_add": True,
    }
    assert default_portfolio_context["cash"] == 1000
    assert default_inputs["other"] == {"x": 1}
    assert out_payload["stable"] == {"payload": True}
    assert source_portfolio_context["experiment_flags"] == {"old_flag": True}
    assert out is not canonical_plan_inputs
    source_default_reference = canonical_plan_inputs["default"]
    assert isinstance(source_default_reference, dict)
    assert default_inputs is not source_default_reference
    assert default_portfolio_context is not source_portfolio_context
    assert gen._build_held_add_experiment_plan_inputs is held_helpers.build_held_add_experiment_plan_inputs


def test_build_held_add_experiment_diagnostics_keeps_shell_contract() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
        trading_plan_generation_service_held_action_helpers as held_helpers,
    )

    out = gen._build_held_add_experiment_diagnostics(
        trader_type_label="explorer",
        exp_trader_diag={"status": "ready"},
        excluded_info={"excluded": ["000001.SZ"]},
        snapshot_universe_exclusions={"snapshot": True},
        canonical_path="runtime_data\\trading_plan_default.json",
    )

    out_payload = _object_dict(out)
    assert out_payload["data_manager"] == {"reason": "ok"}
    assert out_payload["trader"] == {"status": "ready"}
    assert out_payload["candidate_pool_exclusions"] == {"excluded": ["000001.SZ"]}
    assert out_payload["universe_exclusions"] == {"snapshot": True}
    assert out_payload["fail_fast"] is True
    assert out_payload["held_add_experiment"] == {
        "enabled": True,
        "scope": "explorer_minimal_held_add",
        "baseline_plan_path": "runtime_data/trading_plan_default.json",
        "purpose": "offline_eval_and_promotion_evidence_only",
        "production_execution_allowed": False,
    }
    assert gen._build_held_add_experiment_diagnostics is held_helpers.build_held_add_experiment_diagnostics


def test_attach_held_add_experiment_runtime_diagnostics_keeps_facts_only_fields() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
        trading_plan_generation_service_held_action_helpers as held_helpers,
    )

    diagnostics = {
        "held_add_experiment": {
            "enabled": True,
            "scope": "explorer_minimal_held_add",
        }
    }

    out = gen._attach_held_add_experiment_runtime_diagnostics(
        exp_plan_diagnostics=diagnostics,
        baseline_signals_list=[
            {"symbol": "000001.SZ", "target_position": 0.1, "seat_action_mode": "held_reduce"},
        ],
        experiment_signals_list=[
            {"symbol": "000001.SZ", "target_position": 0.25, "seat_action_mode": "active_buy"},
        ],
        exp_exec_diag={"status": "ready", "order_count": 1},
    )

    assert gen._attach_held_add_experiment_runtime_diagnostics is (
        held_helpers.attach_held_add_experiment_runtime_diagnostics
    )
    assert out is diagnostics
    assert out["held_add_experiment"]["target_position_compare_preview"] == [
        {
            "symbol": "000001.SZ",
            "baseline_action": "sell",
            "experiment_action": "buy",
            "baseline_target_position": 0.1,
            "experiment_target_position": 0.25,
            "delta_target_position": 0.15,
        }
    ]
    assert out["executable_orders"] == {"status": "ready", "order_count": 1}


def test_build_held_add_experiment_full_plan_keeps_shell_contract() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
        trading_plan_generation_service_held_action_helpers as held_helpers,
    )

    cfg = type(
        "Cfg",
        (),
        {
            "commission": 0.001,
            "slippage": 0.001,
            "cost_model_id": "test_cost",
        },
    )()
    validation_calls: list[dict[str, object]] = []

    def _fake_evidence(**kwargs: object) -> dict[str, object]:
        return {"status": "ok", "kwargs": dict(kwargs)}

    def _fake_trade_gate(**kwargs: object) -> dict[str, object]:
        return {"gate_version_id": "gate_v0", "kwargs": dict(kwargs)}

    def _fake_signals_summary(signals: object) -> dict[str, object]:
        return {"signal_count": len(signals) if isinstance(signals, dict) else 0}

    def _fake_plan_summary(plan: object) -> dict[str, object]:
        return {"status": plan.get("status") if isinstance(plan, dict) else None}

    def _fake_to_jsonable(value: object) -> object:
        return value

    def _fake_attach(payload: dict[str, object]) -> None:
        validation_calls.append(payload)

    exp_trading_plan = {"orders": [], "status": "success"}
    exp_signals = {"000001.SZ": {"target_position": 0.1}}
    exp_signals_list = [{"symbol": "000001.SZ", "target_position": 0.1}]
    exp_plan_diagnostics = {"held_add_experiment": {"enabled": True}}
    exp_plan_inputs = {"default": {"portfolio_context": {"experiment_flags": {"explorer_held_add": True}}}}
    governance = {"cap_factor": 0.8}

    out = gen._build_held_add_experiment_full_plan(
        as_of_date="2026-01-02",
        trader_type_label="explorer",
        cfg=cfg,
        generated_at="2026-01-02T00:00:00Z",
        market_env_metadata={"status": "ready"},
        stock_selection_metadata={"snapshot_path": "runtime_data/x.json"},
        rl_runtime_metadata={"status": "ready"},
        exp_trading_plan=exp_trading_plan,
        exp_signals=exp_signals,
        exp_signals_list=exp_signals_list,
        exp_plan_diagnostics=exp_plan_diagnostics,
        exp_plan_inputs=exp_plan_inputs,
        governance=governance,
        build_trader_evidence_snapshot=_fake_evidence,
        build_trade_gate_fact=_fake_trade_gate,
        build_signals_summary_func=_fake_signals_summary,
        build_plan_summary_func=_fake_plan_summary,
        to_jsonable_func=_fake_to_jsonable,
        attach_contract_validation_func=_fake_attach,
    )

    out_payload = _object_dict(out)
    plan_metadata = _object_dict(out_payload.get("plan_metadata"))
    trade_gate = _object_dict(out_payload.get("trade_gate"))
    trade_gate_kwargs = _object_dict(trade_gate.get("kwargs"))
    trader_evidence = _object_dict(out_payload.get("trader_evidence"))
    assert plan_metadata["as_of_date"] == "2026-01-02"
    assert plan_metadata["trader_type"] == "explorer"
    assert plan_metadata["plan_type"] == "held_add_experiment"
    assert plan_metadata["held_add_experiment"] is True
    assert "explorer_held_add_experiment_v1" in str(plan_metadata["generator_id"])
    assert out_payload["trading_plan"] == exp_trading_plan
    assert out_payload["signals"] == exp_signals_list
    assert out_payload["diagnostics"] == exp_plan_diagnostics
    assert out_payload["plan_inputs"] == exp_plan_inputs
    assert trade_gate["gate_version_id"] == "gate_v0"
    assert trade_gate_kwargs["selected_symbols"] == ["000001.SZ"]
    assert trader_evidence["status"] == "ok"
    assert validation_calls == [out]
    assert gen._build_held_add_experiment_full_plan is held_helpers.build_held_add_experiment_full_plan


def test_build_governed_full_plan_keeps_shell_contract() -> None:
    from zservices.trading import trading_plan_generation_shared as shared
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
    )

    cfg = type(
        "Cfg",
        (),
        {
            "commission": 0.001,
            "slippage": 0.001,
            "cost_model_id": "test_cost",
        },
    )()
    validation_calls: list[dict[str, object]] = []

    def _fake_evidence(**kwargs: object) -> dict[str, object]:
        return {"status": "ok", "kwargs": dict(kwargs)}

    def _fake_trade_gate(**kwargs: object) -> dict[str, object]:
        return {"gate_version_id": "gate_v0", "kwargs": dict(kwargs)}

    def _fake_signals_summary(signals: object) -> dict[str, object]:
        return {"signal_count": len(signals) if isinstance(signals, dict) else 0}

    def _fake_plan_summary(plan: object) -> dict[str, object]:
        return {"status": plan.get("status") if isinstance(plan, dict) else None}

    def _fake_to_jsonable(value: object) -> object:
        return value

    def _fake_attach(payload: dict[str, object]) -> None:
        validation_calls.append(payload)

    gov_plan = {"orders": [], "status": "success"}
    gov_signals = {"000001.SZ": {"target_position": 0.1}}
    gov_signals_list = [{"symbol": "000001.SZ", "target_position": 0.1}]
    gov_plan_diagnostics = {"status": "ready", "governed": True}
    governance = {"cap_factor": 0.8}
    plan_inputs = {"default": {"x": 1}}

    out = gen._build_governed_full_plan(
        as_of_date="2026-01-02",
        trader_type_label="default",
        gov_cfg=cfg,
        generated_at="2026-01-02T00:00:00Z",
        market_env_metadata={"status": "ready"},
        stock_selection_metadata={"snapshot_path": "runtime_data/x.json"},
        rl_runtime_metadata={"status": "ready"},
        gov_plan=gov_plan,
        gov_signals=gov_signals,
        gov_signals_list=gov_signals_list,
        gov_plan_diagnostics=gov_plan_diagnostics,
        plan_inputs_effective=plan_inputs,
        governance=governance,
        build_trader_evidence_snapshot=_fake_evidence,
        build_trade_gate_fact=_fake_trade_gate,
        build_signals_summary_func=_fake_signals_summary,
        build_plan_summary_func=_fake_plan_summary,
        to_jsonable_func=_fake_to_jsonable,
        attach_contract_validation_func=_fake_attach,
    )

    out_payload = _object_dict(out)
    plan_metadata = _object_dict(out_payload.get("plan_metadata"))
    trade_gate = _object_dict(out_payload.get("trade_gate"))
    trade_gate_kwargs = _object_dict(trade_gate.get("kwargs"))
    trader_evidence = _object_dict(out_payload.get("trader_evidence"))
    assert plan_metadata["as_of_date"] == "2026-01-02"
    assert plan_metadata["trader_type"] == "default"
    assert plan_metadata["plan_type"] == "governed"
    assert plan_metadata["governed"] is True
    assert "tp_v1_governed" in str(plan_metadata["generator_id"])
    assert out_payload["trading_plan"] == gov_plan
    assert out_payload["signals"] == gov_signals_list
    assert out_payload["diagnostics"] == gov_plan_diagnostics
    assert out_payload["governance"] == governance
    assert out_payload["plan_inputs"] == plan_inputs
    assert trade_gate["gate_version_id"] == "gate_v0"
    assert trade_gate_kwargs["selected_symbols"] == ["000001.SZ"]
    assert trader_evidence["status"] == "ok"
    assert validation_calls == [out]
    assert gen._build_governed_full_plan is shared.build_governed_full_plan


def test_write_official_plan_outputs_prefers_governed_for_final_paths(tmp_path: Path) -> None:
    from zservices.trading import trading_plan_generation_shared as shared
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
    )

    full_plan = {"plan_metadata": {"plan_type": "official"}, "trading_plan": {"status": "baseline"}}
    governed_plan = {"plan_metadata": {"plan_type": "governed"}, "trading_plan": {"status": "governed"}}
    canonical_path = tmp_path / "trading_plan_final.json"
    baseline_path = tmp_path / "trading_plan_formal_baseline.json"
    default_path = tmp_path / "trading_plan_default.json"

    gen._write_official_plan_outputs(
        full_plan=full_plan,
        canonical_path=canonical_path,
        formal_baseline_path=baseline_path,
        prefer_governed_output=True,
        governed_full_plan=governed_plan,
    )

    assert json.loads(baseline_path.read_text(encoding="utf-8")) == full_plan
    assert json.loads(canonical_path.read_text(encoding="utf-8")) == governed_plan
    assert not default_path.exists()
    assert gen._write_official_plan_outputs is shared.write_official_plan_outputs
    assert gen._write_plan_json is shared.write_plan_json


def test_write_official_plan_outputs_keeps_full_plan_when_governed_not_preferred(tmp_path: Path) -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
    )

    full_plan = {"plan_metadata": {"plan_type": "official"}, "trading_plan": {"status": "baseline"}}
    governed_plan = {"plan_metadata": {"plan_type": "governed"}, "trading_plan": {"status": "governed"}}
    canonical_path = tmp_path / "trading_plan_stable.json"

    gen._write_official_plan_outputs(
        full_plan=full_plan,
        canonical_path=canonical_path,
        formal_baseline_path=None,
        prefer_governed_output=False,
        governed_full_plan=governed_plan,
    )

    assert json.loads(canonical_path.read_text(encoding="utf-8")) == full_plan


def test_write_generated_plan_artifacts_preserves_write_targets(tmp_path: Path) -> None:
    from zservices.trading import trading_plan_generation_shared as shared
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
    )

    full_plan = {"plan_metadata": {"plan_type": "official"}, "trading_plan": {"status": "baseline"}}
    governed_plan = {"plan_metadata": {"plan_type": "governed"}, "trading_plan": {"status": "governed"}}
    experiment_plan = {
        "plan_metadata": {"plan_type": "held_add_experiment"},
        "trading_plan": {"status": "experiment"},
    }
    canonical_path = tmp_path / "trading_plan_final.json"
    baseline_path = tmp_path / "trading_plan_baseline.json"
    default_path = tmp_path / "trading_plan_default.json"
    governed_path = tmp_path / "trading_plan_governed_final.json"
    experiment_path = tmp_path / "trading_plan_held_add_experiment_explorer.json"

    gen._write_generated_plan_artifacts(
        full_plan=full_plan,
        canonical_path=canonical_path,
        formal_baseline_path=baseline_path,
        prefer_governed_output=True,
        governed_path=governed_path,
        governed_full_plan=governed_plan,
        held_add_experiment_path=experiment_path,
        held_add_experiment_full_plan=experiment_plan,
    )

    assert gen._write_generated_plan_artifacts is shared.write_generated_plan_artifacts
    assert json.loads(governed_path.read_text(encoding="utf-8")) == governed_plan
    assert json.loads(baseline_path.read_text(encoding="utf-8")) == full_plan
    assert json.loads(canonical_path.read_text(encoding="utf-8")) == governed_plan
    assert not default_path.exists()
    assert json.loads(experiment_path.read_text(encoding="utf-8")) == experiment_plan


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

    out = mod.load_market_env_plan_metadata(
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


def test_extract_cost_price_by_symbol_from_account_config_uses_shared_helper() -> None:
    from zservices.trading import trading_plan_generation_shared as shared
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
    )

    assert (
        gen._extract_cost_price_by_symbol_from_account_config
        is shared.extract_cost_price_by_symbol_from_account_config
    )
    assert gen._extract_cost_price_by_symbol_from_account_config(
        {
            "positions": {
                "000001.SZ": {"shares": 100, "cost_price": "12.3"},
                "000002.SZ": {"shares": 50, "cost_price": 0},
                "000003.SZ": {"shares": 20, "cost_price": -1},
                "000004.SZ": {"shares": 10, "cost_price": "bad"},
                "000005.SZ": {"shares": 1},
                "000006.SZ": 1.0,
                "": {"cost_price": 9.9},
            }
        }
    ) == {"000001.SZ": 12.3}
    assert gen._extract_cost_price_by_symbol_from_account_config({"positions": []}) == {}
    assert gen._extract_cost_price_by_symbol_from_account_config(None) == {}


def test_risk_trade_permissions_fills_defaults_from_status() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_effective_limits as mod,
    )

    out = mod.risk_trade_permissions({"status": "risk_blocked", "trade_permissions": {}})

    assert out["allow_new_buy"] is False
    assert out["allow_reduce_sell"] is True
    assert out["allow_hold"] is True
    assert out["permission_mode"] == "sell_only"


def test_generate_risk_permission_helpers_use_team_diagnostics_surface() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
        trading_plan_generation_service_team_diagnostics as diag,
    )

    assert gen._risk_trade_permissions is diag.risk_trade_permissions
    assert gen._risk_blocks_all_order_building is diag.risk_blocks_all_order_building


def test_risk_blocks_all_order_building_uses_permissions() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_effective_limits as mod,
    )

    assert mod.risk_blocks_all_order_building(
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
