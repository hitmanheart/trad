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


def test_build_executable_orders_diagnostic_keeps_summary_contract() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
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


def test_build_executable_orders_diagnostic_falls_back_on_bad_exec_diag() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
    )

    out = gen._build_executable_orders_diagnostic(
        exec_diag=object(),
        build_executable_orders_summary=lambda payload: {"unused": payload},
    )

    assert out == {"status": "skipped", "reason": "exec_diag_error"}


def test_attach_held_action_summary_diagnostics_mutates_dict_only() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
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


def test_attach_seat_ownership_summary_diagnostic_keeps_existing_summary() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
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


def test_build_official_full_plan_keeps_shell_contract() -> None:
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

    assert out["plan_metadata"]["as_of_date"] == "2026-01-02"
    assert out["plan_metadata"]["trader_type"] == "default"
    assert out["plan_metadata"]["plan_type"] == "official"
    assert out["trading_plan"] == {"orders": [], "status": "no_signals"}
    assert out["signals"] == [{"symbol": "000001.SZ", "target_position": 0.1}]
    assert out["trade_gate"] == {"gate_version_id": "gate_v0"}
    assert out["diagnostics"] == {"status": "ready"}
    assert out["plan_inputs"] == {"default": {"x": 1}}
    assert out["trader_evidence"]["status"] == "ok"
    assert validation_calls == [out]


def test_build_held_add_experiment_compare_preview_keeps_order_and_limit() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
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


def test_should_build_held_add_experiment_keeps_trigger_contract() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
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


def test_build_held_add_experiment_plan_inputs_sets_flag_without_mutating_source() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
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

    assert out["default"]["portfolio_context"]["experiment_flags"] == {
        "old_flag": True,
        "explorer_held_add": True,
    }
    assert out["default"]["portfolio_context"]["cash"] == 1000
    assert out["default"]["other"] == {"x": 1}
    assert out["stable"] == {"payload": True}
    assert canonical_plan_inputs["default"]["portfolio_context"]["experiment_flags"] == {"old_flag": True}
    assert out is not canonical_plan_inputs
    assert out["default"] is not canonical_plan_inputs["default"]
    assert out["default"]["portfolio_context"] is not canonical_plan_inputs["default"]["portfolio_context"]


def test_build_held_add_experiment_diagnostics_keeps_shell_contract() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
    )

    out = gen._build_held_add_experiment_diagnostics(
        trader_type_label="explorer",
        exp_trader_diag={"status": "ready"},
        excluded_info={"excluded": ["000001.SZ"]},
        snapshot_universe_exclusions={"snapshot": True},
        canonical_path="runtime_data\\trading_plan_default.json",
    )

    assert out["data_manager"] == {"reason": "ok"}
    assert out["trader"] == {"status": "ready"}
    assert out["candidate_pool_exclusions"] == {"excluded": ["000001.SZ"]}
    assert out["universe_exclusions"] == {"snapshot": True}
    assert out["fail_fast"] is True
    assert out["held_add_experiment"] == {
        "enabled": True,
        "scope": "explorer_minimal_held_add",
        "baseline_plan_path": "runtime_data/trading_plan_default.json",
        "purpose": "offline_eval_and_promotion_evidence_only",
        "production_execution_allowed": False,
    }


def test_build_held_add_experiment_full_plan_keeps_shell_contract() -> None:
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

    assert out["plan_metadata"]["as_of_date"] == "2026-01-02"
    assert out["plan_metadata"]["trader_type"] == "explorer"
    assert out["plan_metadata"]["plan_type"] == "held_add_experiment"
    assert out["plan_metadata"]["held_add_experiment"] is True
    assert "explorer_held_add_experiment_v1" in out["plan_metadata"]["generator_id"]
    assert out["trading_plan"] == exp_trading_plan
    assert out["signals"] == exp_signals_list
    assert out["diagnostics"] == exp_plan_diagnostics
    assert out["plan_inputs"] == exp_plan_inputs
    assert out["trade_gate"]["gate_version_id"] == "gate_v0"
    assert out["trade_gate"]["kwargs"]["selected_symbols"] == ["000001.SZ"]
    assert out["trader_evidence"]["status"] == "ok"
    assert validation_calls == [out]


def test_build_governed_full_plan_keeps_shell_contract() -> None:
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

    assert out["plan_metadata"]["as_of_date"] == "2026-01-02"
    assert out["plan_metadata"]["trader_type"] == "default"
    assert out["plan_metadata"]["plan_type"] == "governed"
    assert out["plan_metadata"]["governed"] is True
    assert "tp_v1_governed" in out["plan_metadata"]["generator_id"]
    assert out["trading_plan"] == gov_plan
    assert out["signals"] == gov_signals_list
    assert out["diagnostics"] == gov_plan_diagnostics
    assert out["governance"] == governance
    assert out["plan_inputs"] == plan_inputs
    assert out["trade_gate"]["gate_version_id"] == "gate_v0"
    assert out["trade_gate"]["kwargs"]["selected_symbols"] == ["000001.SZ"]
    assert out["trader_evidence"]["status"] == "ok"
    assert validation_calls == [out]


def test_write_official_plan_outputs_prefers_governed_for_final_paths(tmp_path: Path) -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
    )

    full_plan = {"plan_metadata": {"plan_type": "official"}, "trading_plan": {"status": "baseline"}}
    governed_plan = {"plan_metadata": {"plan_type": "governed"}, "trading_plan": {"status": "governed"}}
    canonical_path = tmp_path / "trading_plan_default.json"
    baseline_path = tmp_path / "trading_plan_formal_baseline.json"
    default_path = tmp_path / "trading_plan_formal_default.json"

    gen._write_official_plan_outputs(
        full_plan=full_plan,
        canonical_path=canonical_path,
        formal_baseline_path=baseline_path,
        formal_default_entry_path=default_path,
        prefer_governed_output=True,
        governed_full_plan=governed_plan,
    )

    assert json.loads(baseline_path.read_text(encoding="utf-8")) == full_plan
    assert json.loads(canonical_path.read_text(encoding="utf-8")) == governed_plan
    assert json.loads(default_path.read_text(encoding="utf-8")) == governed_plan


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
        formal_default_entry_path=None,
        prefer_governed_output=False,
        governed_full_plan=governed_plan,
    )

    assert json.loads(canonical_path.read_text(encoding="utf-8")) == full_plan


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
