"""
文件路径：tests/unit/zservices/test_trading_plan_generation_rl_serving_switch.py
文件名：test_trading_plan_generation_rl_serving_switch.py
文件职责：保护 trader RL 正式主链固定只认 incumbent，避免静默回退到规则主脑。
"""

from __future__ import annotations

import importlib
import json

import pandas as pd

RANKED_SYMBOLS_PROTECTED_SIGNAL_FIELDS = (
    "target_position",
    "action_hint",
    "signal_action",
    "seat_action_mode",
    "policy_entry_score",
    "signal_strength",
    "orders",
    "positions",
    "reward",
    "observation",
    "action_space",
    "training_label",
)


def _build_df() -> pd.DataFrame:
    idx = pd.date_range("2026-01-01", periods=90, freq="B")
    return pd.DataFrame(
        {
            "date": idx,
            "open": [10.0] * len(idx),
            "high": [10.0] * len(idx),
            "low": [10.0] * len(idx),
            "close": [10.0] * len(idx),
            "volume": [1_000_000] * len(idx),
        }
    )


def test_trader_rl_serving_formal_path_bypasses_legacy_rule_prediction(monkeypatch) -> None:
    import zservices.trading.trading_plan_generation_service as svc
    from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig
    rl_mod = importlib.import_module(
        "zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_trader_rl_serving"
    )
    snapshot_mod = importlib.import_module(
        "zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_trader_signals_snapshot"
    )

    df = _build_df()
    monkeypatch.setattr(svc, "_extract_candidate_symbols_from_stock_selection_snapshot", lambda *args, **kwargs: ["AAA.SZ"])
    monkeypatch.setattr(svc, "_extract_scores_from_stock_selection_snapshot", lambda *args, **kwargs: {"AAA.SZ": 0.9})
    monkeypatch.setattr(svc, "_select_eval_candidates", lambda symbols, *_args, **_kwargs: list(symbols))
    monkeypatch.setattr(svc, "_try_load_local_ohlcv", lambda **kwargs: df)
    monkeypatch.setattr(
        rl_mod,
        "try_build_trader_signals_from_rl_serving",
        lambda **kwargs: (
            {
                "AAA.SZ": {
                    "target_position": 0.05,
                    "confidence": 0.4,
                    "raw_strength": 0.2,
                    "signal_action": "buy",
                }
            },
            {"reason": "ok", "rl_serving_summary": {"status": "ready", "decision_source": "trader_rl_incumbent_serving"}},
        ),
    )

    cfg = TradingPlanGenerationConfig()
    signals, diag = snapshot_mod._build_trader_signals_from_stock_selection_snapshot(
        snapshot={},
        trader_type="trend",
        as_of_date="2026-04-03",
        cfg=cfg,
        data_manager=object(),
        history_cache={},
        plan_inputs={"default": {"portfolio_context": {}}},
        account_config=None,
    )

    assert list(signals.keys()) == ["AAA.SZ"]
    assert abs(float(signals["AAA.SZ"]["target_position"]) - 0.05) < 1e-9
    assert abs(float(signals["AAA.SZ"]["confidence"]) - 0.4) < 1e-9
    assert str(((diag.get("rl_serving_summary") or {}).get("status")) or "") == "ready"


def test_trader_rl_serving_incumbent_failure_blocks_rule_fallback(monkeypatch) -> None:
    import zservices.trading.trading_plan_generation_service as svc
    from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig
    rl_mod = importlib.import_module(
        "zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_trader_rl_serving"
    )
    snapshot_mod = importlib.import_module(
        "zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_trader_signals_snapshot"
    )

    df = _build_df()
    monkeypatch.setattr(svc, "_extract_candidate_symbols_from_stock_selection_snapshot", lambda *args, **kwargs: ["AAA.SZ"])
    monkeypatch.setattr(svc, "_extract_scores_from_stock_selection_snapshot", lambda *args, **kwargs: {"AAA.SZ": 0.9})
    monkeypatch.setattr(svc, "_select_eval_candidates", lambda symbols, *_args, **_kwargs: list(symbols))
    monkeypatch.setattr(svc, "_try_load_local_ohlcv", lambda **kwargs: df)
    monkeypatch.setattr(
        rl_mod,
        "try_build_trader_signals_from_rl_serving",
        lambda **kwargs: (
            {},
            {
                "reason": "rl_serving_error",
                "fallback_blocked": True,
                "decision_source": "rl_error",
                "error": "bundle_missing",
                "rl_serving_summary": {"status": "error", "error": "bundle_missing"},
                "learned_fields_summary": {
                    "hook_present": False,
                    "learning_fields_emitted_symbol_count": 0,
                    "local_intended_target_position_before_position_sizing_count": 0,
                    "local_urgency_before_rebalance_scheduler_count": 0,
                    "training_reference_count": 0,
                    "training_evidence_ready_count": 0,
                    "shadow_symbol_count": 0,
                },
            },
        ),
    )

    cfg = TradingPlanGenerationConfig()
    signals, diag = snapshot_mod._build_trader_signals_from_stock_selection_snapshot(
        snapshot={},
        trader_type="trend",
        as_of_date="2026-04-03",
        cfg=cfg,
        data_manager=object(),
        history_cache={},
        plan_inputs={"default": {"portfolio_context": {}}},
        account_config=None,
    )

    assert signals == {}
    assert diag["fallback_blocked"] is True
    assert str(diag["decision_source"]) == "rl_error"
    assert str(diag["error"]) == "bundle_missing"


def test_trader_rl_serving_success_surfaces_top_level_diagnostics(monkeypatch) -> None:
    rl_mod = importlib.import_module(
        "zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_trader_rl_serving"
    )

    monkeypatch.setattr(
        rl_mod,
        "predict_trader_rl_target_rows",
        lambda **kwargs: {
            "rows": [
                {
                    "symbol": "AAA.SZ",
                    "action_hint": "buy",
                    "target_position": 0.05,
                    "raw_strength": 0.3,
                    "confidence": 0.7,
                    "effective_selection_score": 0.8,
                    "selection_score_raw": 0.2,
                    "seat_action_mode": "active_buy",
                    "seat_state_applied": True,
                    "seat_budget_ok": True,
                    "approved_buying_power": 100000.0,
                    "deployable_cash": 80000.0,
                    "current_position": 0.0,
                    "delta_target_position": 0.05,
                    "sellable_shares": 0.0,
                    "locked_shares_today": 0.0,
                    "avg_cost": 0.0,
                    "has_position": False,
                    "local_urgency_before_rebalance_scheduler": 0.6,
                    "local_urgency_source": "rl_target_gap_v1",
                    "reasoning": "demo",
                    "training_run_id": "rl_demo_001",
                    "training_manifest_path": "runtime_data/training_runs/rl_demo_001/manifest.json",
                }
            ],
            "diagnostics": {
                "status": "ready",
                "decision_source": "trader_rl_incumbent_serving",
                "training_run_id": "rl_demo_001",
                "manifest_path": "runtime_data/training_runs/rl_demo_001/manifest.json",
                "rl_manifest_path": "runtime_data/training_runs/rl_demo_001/manifest.json",
                "artifact_id": "artifact-demo-001",
                "rl_artifact_id": "artifact-demo-001",
                "signature_summary": {
                    "observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts",
                },
                "rl_signature_summary": {
                    "observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts",
                },
            },
        },
    )

    class _Cfg:
        trader_rl_serving_registry_path = "runtime_data/trader_rl_incumbent_registry.json"
        max_orders_per_trader = 3

    signals, diag = rl_mod.build_trader_signals_from_rl_serving(
        trader_type="explorer",
        as_of_date="2026-04-03",
        cfg=_Cfg(),
        ranked_symbols=["AAA.SZ"],
        selection_scores_raw={"AAA.SZ": 0.2},
        effective_scores={"AAA.SZ": 0.8},
        symbol_to_df={"AAA.SZ": _build_df()},
        portfolio_context={"seat_state_snapshot": {"seats": {"explorer": {}}}},
        owned_symbol_positions={},
    )

    assert str(signals["AAA.SZ"].get("decision_source") or "") == "trader_rl_incumbent_serving"
    assert str(diag.get("decision_source") or "") == "trader_rl_incumbent_serving"
    assert str(diag.get("training_run_id") or "") == "rl_demo_001"
    assert str(diag.get("rl_manifest_path") or "") == "runtime_data/training_runs/rl_demo_001/manifest.json"
    assert str(diag.get("rl_artifact_id") or "") == "artifact-demo-001"
    assert str(((diag.get("rl_serving_summary") or {}).get("decision_source")) or "") == "trader_rl_incumbent_serving"


def test_rl_serving_runtime_reuses_unchanged_serving_bundle(tmp_path, monkeypatch) -> None:
    runtime = importlib.import_module("zservices.training.rl_serving_runtime")
    from share.contracts.model_version_contracts import RL_OBSERVATION_SCHEMA_VERSION_FORMAL

    registry_path = tmp_path / "trader_rl_incumbent_registry.json"
    manifest_path = tmp_path / "training_runs" / "run_001" / "manifest.json"
    manifest_path.parent.mkdir(parents=True)
    artifact_id = "artifact-demo-cache"
    signature = {
        "observation_schema_version": str(RL_OBSERVATION_SCHEMA_VERSION_FORMAL),
        "feature_set_id": "demo_feature_set",
        "env_family": "seat_portfolio_v1",
        "action_space_family": "continuous_target_position",
        "seat_symbol_count": 1,
    }
    manifest_path.write_text(
        json.dumps(
            {
                "metadata": {
                    "model_compatibility_signature": signature,
                    "env_family": "seat_portfolio_v1",
                    "action_space_family": "continuous_target_position",
                    "seat_symbol_count": 1,
                    "window_size": 5,
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    registry_path.write_text(
        json.dumps(
            {
                "incumbents": {
                    "explorer": {
                        "manifest_path": str(manifest_path.as_posix()),
                        "artifact_id": artifact_id,
                        "signature": signature,
                    }
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    model_path = tmp_path / "models" / f"{artifact_id}.zip"
    model_path.parent.mkdir()
    model_path.write_text("fake model marker\n", encoding="utf-8")

    class _FakeModel:
        def predict(self, _obs, deterministic=True):  # noqa: ANN001
            return [1.0], None

    class _FakePersistence:
        def __init__(self) -> None:
            self.load_count = 0

        def _get_model_path(self, model_id):  # noqa: ANN001
            return tmp_path / "models" / f"{model_id}.zip"

        def load_model(self, model_id):  # noqa: ANN001
            self.load_count += 1
            return _FakeModel()

    fake_persistence = _FakePersistence()
    monkeypatch.setattr(runtime.ModelPersistenceFactory, "get_filesystem_persistence", lambda: fake_persistence)
    monkeypatch.setattr(
        runtime,
        "build_live_seat_runtime_state",
        lambda **_kwargs: {
            "status": "ready",
            "active_symbols": ["AAA.SZ"],
            "position_rows": {},
            "approved_buying_power": 100000.0,
            "deployable_cash": 100000.0,
            "total_capital_estimate": 100000.0,
            "balance_cash": 100000.0,
            "projection": {},
        },
    )
    monkeypatch.setattr(
        runtime,
        "_predict_live_target_position_ratios",
        lambda **_kwargs: {
            "slot_rows": [
                {
                    "symbol": "AAA.SZ",
                    "slot_index": 0,
                    "target_position": 0.05,
                    "target_position_ratio_raw": 0.5,
                    "runtime_max_position_size": 0.1,
                }
            ],
            "observation_feature_count": 3,
        },
    )
    runtime._SERVING_BUNDLE_CACHE.clear()  # noqa: SLF001

    kwargs = {
        "trader_type": "explorer",
        "as_of_date": "2026-04-03",
        "ranked_symbols": ["AAA.SZ"],
        "effective_scores": {"AAA.SZ": 0.8},
        "selection_scores_raw": {},
        "symbol_to_df": {"AAA.SZ": _build_df()},
        "portfolio_context": {"seat_state_snapshot": {"seats": {"explorer": {}}}},
        "owned_symbol_positions": {},
        "registry_path": registry_path,
    }
    first = runtime.predict_trader_rl_target_rows(**kwargs)
    second = runtime.predict_trader_rl_target_rows(**kwargs)

    assert fake_persistence.load_count == 1
    assert first["diagnostics"]["serving_bundle_cache_hit"] is False
    assert second["diagnostics"]["serving_bundle_cache_hit"] is True


def test_trader_rl_serving_drops_selection_scores_raw_before_runtime_but_preserves_signal_field(monkeypatch) -> None:
    rl_mod = importlib.import_module(
        "zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_trader_rl_serving"
    )

    captured: dict[str, object] = {}

    def _capture_predict(**kwargs):
        captured["selection_scores_raw"] = dict(kwargs.get("selection_scores_raw") or {})
        return {
            "status": "ready",
            "rows": [
                {
                    "symbol": "AAA.SZ",
                    "action_hint": "buy",
                    "target_position": 0.05,
                    "raw_strength": 0.3,
                    "confidence": 0.7,
                    "effective_selection_score": 0.8,
                    "selection_score_raw": 0.0,
                    "seat_action_mode": "active_buy",
                    "seat_state_applied": True,
                    "seat_budget_ok": True,
                    "approved_buying_power": 100000.0,
                    "deployable_cash": 80000.0,
                    "current_position": 0.0,
                    "delta_target_position": 0.05,
                    "sellable_shares": 0.0,
                    "locked_shares_today": 0.0,
                    "avg_cost": 0.0,
                    "has_position": False,
                    "local_urgency_before_rebalance_scheduler": 0.6,
                    "local_urgency_source": "rl_target_gap_v1",
                    "reasoning": "demo",
                }
            ],
            "diagnostics": {
                "status": "ready",
                "decision_source": "trader_rl_incumbent_serving",
            },
        }

    monkeypatch.setattr(rl_mod, "predict_trader_rl_target_rows", _capture_predict)

    class _Cfg:
        trader_rl_serving_registry_path = "runtime_data/trader_rl_incumbent_registry.json"
        max_orders_per_trader = 3

    signals, diag = rl_mod.build_trader_signals_from_rl_serving(
        trader_type="explorer",
        as_of_date="2026-04-03",
        cfg=_Cfg(),
        ranked_symbols=["AAA.SZ"],
        selection_scores_raw={"AAA.SZ": 0.2},
        effective_scores={"AAA.SZ": 0.8},
        symbol_to_df={"AAA.SZ": _build_df()},
        portfolio_context={"seat_state_snapshot": {"seats": {"explorer": {}}}},
        owned_symbol_positions={},
    )

    assert captured["selection_scores_raw"] == {}
    assert float(signals["AAA.SZ"]["selection_score_raw"]) == 0.2
    summary = diag.get("rl_serving_summary") if isinstance(diag.get("rl_serving_summary"), dict) else {}
    assert summary["zero_behavior_cleaned_input_fields"] == ["selection_scores_raw"]
    assert summary["selection_scores_raw_runtime_input_symbol_count"] == 0
    assert summary["selection_scores_raw_output_preserved_symbol_count"] == 1


def test_trader_rl_serving_responsibility_handoff_io_contract(monkeypatch) -> None:
    rl_mod = importlib.import_module(
        "zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_trader_rl_serving"
    )

    captured: dict[str, object] = {}

    def _capture_predict(**kwargs):
        captured["ranked_symbols"] = list(kwargs.get("ranked_symbols") or [])
        captured["effective_scores"] = dict(kwargs.get("effective_scores") or {})
        captured["selection_scores_raw"] = dict(kwargs.get("selection_scores_raw") or {})
        captured["portfolio_context"] = dict(kwargs.get("portfolio_context") or {})
        return {
            "status": "ready",
            "rows": [
                {
                    "symbol": "AAA.SZ",
                    "action_hint": "buy",
                    "target_position": 0.05,
                    "target_position_ratio_raw": 0.5,
                    "raw_strength": 0.3,
                    "confidence": 0.7,
                    "effective_selection_score": 0.8,
                    "selection_score_raw": 0.0,
                    "seat_action_mode": "active_buy",
                    "seat_state_applied": True,
                    "seat_budget_ok": True,
                    "approved_buying_power": 100000.0,
                    "deployable_cash": 80000.0,
                    "current_position": 0.0,
                    "delta_target_position": 0.05,
                    "sellable_shares": 0.0,
                    "locked_shares_today": 0.0,
                    "avg_cost": 0.0,
                    "has_position": False,
                    "local_urgency_before_rebalance_scheduler": 0.6,
                    "local_urgency_source": "rl_target_gap_v1",
                    "reasoning": "demo",
                    "policy_entry_score": 0.99,
                    "final_target_position": 0.12,
                    "desired_delta_position": 0.07,
                    "scheduled_target_today": 0.03,
                    "orders": [{"symbol": "AAA.SZ", "action": "buy"}],
                    "positions": {"AAA.SZ": {"shares": 100.0}},
                }
            ],
            "diagnostics": {
                "status": "ready",
                "decision_source": "trader_rl_incumbent_serving",
            },
        }

    monkeypatch.setattr(rl_mod, "predict_trader_rl_target_rows", _capture_predict)

    class _Cfg:
        trader_rl_serving_registry_path = "runtime_data/trader_rl_incumbent_registry.json"
        max_orders_per_trader = 3

    signals, diag = rl_mod.build_trader_signals_from_rl_serving(
        trader_type="explorer",
        as_of_date="2026-04-03",
        cfg=_Cfg(),
        ranked_symbols=["AAA.SZ", "BBB.SZ"],
        selection_scores_raw={"AAA.SZ": 0.2, "BBB.SZ": 0.1},
        effective_scores={"AAA.SZ": 0.8, "BBB.SZ": 0.4},
        symbol_to_df={"AAA.SZ": _build_df(), "BBB.SZ": _build_df()},
        portfolio_context={
            "seat_state_snapshot": {"seats": {"explorer": {"deployable_cash": 1.0}}},
            "team_gate": {"market_env_bias": {"mode": "apply"}},
            "promotion_evidence": {"decision": "hold"},
            "capital_scale_hint": 0.25,
            "execution_gate": {"status": "blocked"},
            "policy_entry_score": 0.99,
            "final_target_position": 0.12,
            "desired_delta_position": 0.07,
            "scheduled_target_today": 0.03,
            "orders": [{"symbol": "AAA.SZ", "action": "buy"}],
            "positions": {"AAA.SZ": {"shares": 100.0}},
        },
        owned_symbol_positions={},
    )

    assert captured["ranked_symbols"] == ["AAA.SZ", "BBB.SZ"]
    assert captured["effective_scores"] == {"AAA.SZ": 0.8, "BBB.SZ": 0.4}
    assert captured["selection_scores_raw"] == {}
    safe_ctx = captured["portfolio_context"]
    assert isinstance(safe_ctx, dict)
    assert set(safe_ctx.keys()) == {"seat_state_snapshot"}

    signal = signals["AAA.SZ"]
    assert float(signal["target_position"]) == 0.05
    assert signal["target_position_semantic"] == "stable_signal_field_from_rl_intent_pre_position_sizing"
    assert signal["target_position_role"] == "compat_signal_field_pre_sizing_not_final_capital_decision"
    assert signal["target_position_action_hint_delete_or_stop_allowed"] is False
    assert signal["target_position_action_hint_stop_condition"] == (
        "module_specific_order_position_behavior_contract_then_update_all_formal_consumers_same_change"
    )
    assert abs(float(signal["local_intended_target_position_before_position_sizing"]) - 0.17) < 1e-9
    assert "trader_intended_target_position" not in signal
    assert str(signal["local_intended_target_position_source"]) == "learning_intent_independent_producer_shadow_v1"
    assert signal["local_intended_target_position_semantic"] == "rl_local_intent_candidate_before_downstream_sizing"
    assert signal["local_intended_target_position_role"] == "local_intent_for_position_sizing_rebalance_scheduler_h3"
    assert abs(float(signal["local_urgency_before_rebalance_scheduler"]) - 0.63) < 1e-9
    assert "urgency" not in signal
    assert str(signal["local_urgency_source"]) == "learning_intent_independent_producer_shadow_v1"
    assert str(signal["local_action_intent_source"]) == "learning_intent_independent_producer_shadow_v1"
    assert "legacy_learning_intent_fields_source" not in signal
    assert signal["rl_learning_intent_delete_or_stop_allowed"] is True
    assert signal["rl_learning_intent_stop_condition"] == (
        "runtime_outputs_migrated_to_local_learning_intent_fields"
    )
    candidate_sample = signal["learning_intent_successor_candidate_readonly_sample"]
    assert candidate_sample["status"] == "local_learning_intent_sample_readout"
    assert candidate_sample["contract_id"] == "rebalance_scheduler_intent_adapter_candidate_v1"
    assert candidate_sample["release_allowed_now"] is True
    assert candidate_sample["candidate_sample_complete"] is True
    assert candidate_sample["candidate_outputs"]["local_intended_target_position_before_position_sizing"] == 0.05
    assert candidate_sample["candidate_outputs"]["local_urgency_before_rebalance_scheduler"] == 0.6
    assert candidate_sample["candidate_outputs"]["local_action_intent_before_h3_team_gate_orders"] == "buy"
    assert "policy_entry_score" in candidate_sample["forbidden_sources_not_used"]
    assert "orders" in candidate_sample["protected_fields_unchanged"]
    independent_sample = signal["learning_intent_independent_producer_shadow_sample"]
    assert independent_sample["status"] == "independent_producer_shadow_sample_not_released"
    assert independent_sample["contract_id"] == "learning_intent_independent_producer_shadow_v1"
    assert independent_sample["release_allowed_now"] is False
    assert independent_sample["used_for_behavior"] is False
    assert independent_sample["candidate_sample_complete"] is True
    assert abs(
        independent_sample["candidate_outputs"]["local_intended_target_position_before_position_sizing"] - 0.17
    ) < 1e-9
    assert abs(independent_sample["candidate_outputs"]["local_urgency_before_rebalance_scheduler"] - 0.63) < 1e-9
    assert independent_sample["candidate_outputs"]["local_action_intent_before_h3_team_gate_orders"] == "increase"
    assert independent_sample["trader_style_profile_applied"] is True
    assert independent_sample["trader_style_profile_effective_scope"] == "urgency_shadow_only"
    assert independent_sample["trader_style_target_profile_retired"] is True
    assert independent_sample["trader_style_target_profile_applied"] is False
    assert independent_sample["trader_style_urgency_profile_applied"] is True
    assert independent_sample["trader_style_profile"]["trader_type"] == "explorer"
    assert independent_sample["trader_style_profile_source"] == "owner_trader"
    assert "trader_intended_target_position" not in independent_sample["allowed_sources_used"]
    assert independent_sample["forbidden_sources_used"] == []
    assert str(signal["signal_action"]) == "buy"
    assert float(signal["delta_target_position"]) == 0.05
    assert float(signal["selection_score_raw"]) == 0.2
    assert float(signal["effective_selection_score"]) == 0.8
    assert abs(float(signal["policy_entry_score"]) - 0.71) < 1e-9
    assert float(signal["policy_entry_score"]) != 0.99
    assert str(signal["policy_entry_score_source"]) == "trader_rl_serving_composite_v1"
    assert "final_target_position" not in signal
    assert "desired_delta_position" not in signal
    assert "scheduled_target_today" not in signal
    assert "orders" not in signal
    assert "positions" not in signal
    assert "candidate_effective_scores" not in signal
    assert "rl_rank_based_effective_scores_preview" not in signal

    summary = diag.get("rl_serving_summary") if isinstance(diag.get("rl_serving_summary"), dict) else {}
    assert summary["zero_behavior_cleaned_input_fields"] == ["selection_scores_raw"]


def test_trader_rl_serving_keeps_independent_learning_intent_source_labels_when_shadow_sample_incomplete(
    monkeypatch,
) -> None:
    rl_mod = importlib.import_module(
        "zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_trader_rl_serving"
    )
    rs_mod = importlib.import_module(
        "zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_rebalance_scheduler"
    )

    monkeypatch.setattr(
        rl_mod,
        "predict_trader_rl_target_rows",
        lambda **kwargs: {
            "status": "ready",
            "rows": [
                {
                    "symbol": "AAA.SZ",
                    "action_hint": "buy",
                    "target_position": 0.05,
                    "raw_strength": 0.3,
                    "confidence": 0.7,
                    "effective_selection_score": 0.8,
                    "selection_score_raw": 0.2,
                    "seat_action_mode": "active_buy",
                    "seat_state_applied": True,
                    "seat_budget_ok": True,
                    "approved_buying_power": 100000.0,
                    "deployable_cash": 80000.0,
                    "current_position": 0.0,
                    "delta_target_position": 0.05,
                    "sellable_shares": 0.0,
                    "locked_shares_today": 0.0,
                    "avg_cost": 0.0,
                    "has_position": False,
                    "local_urgency_before_rebalance_scheduler": 0.6,
                    "local_urgency_source": "rl_target_gap_v1",
                    "reasoning": "demo",
                    "training_run_id": "rl_demo_001",
                    "training_manifest_path": "runtime_data/training_runs/rl_demo_001/manifest.json",
                }
            ],
            "diagnostics": {
                "status": "ready",
                "decision_source": "trader_rl_incumbent_serving",
            },
        },
    )
    monkeypatch.setattr(
        rs_mod,
        "build_learning_intent_independent_producer_shadow_sample",
        lambda **kwargs: {
            "status": "independent_producer_shadow_sample_not_released",
            "contract_id": "learning_intent_independent_producer_shadow_v1",
            "candidate_sample_complete": False,
            "release_allowed_now": False,
            "used_for_behavior": False,
            "candidate_outputs": {
                "local_intended_target_position_before_position_sizing": None,
                "local_urgency_before_rebalance_scheduler": None,
                "local_action_intent_before_h3_team_gate_orders": None,
            },
            "missing_candidate_output_fields": [
                "local_intended_target_position_before_position_sizing",
                "local_urgency_before_rebalance_scheduler",
                "local_action_intent_before_h3_team_gate_orders",
            ],
        },
    )

    class _Cfg:
        trader_rl_serving_registry_path = "runtime_data/trader_rl_incumbent_registry.json"
        max_orders_per_trader = 3

    signals, _diag = rl_mod.build_trader_signals_from_rl_serving(
        trader_type="explorer",
        as_of_date="2026-04-03",
        cfg=_Cfg(),
        ranked_symbols=["AAA.SZ"],
        selection_scores_raw={"AAA.SZ": 0.2},
        effective_scores={"AAA.SZ": 0.8},
        symbol_to_df={"AAA.SZ": _build_df()},
        portfolio_context={"seat_state_snapshot": {"seats": {"explorer": {}}}},
        owned_symbol_positions={},
    )

    signal = signals["AAA.SZ"]
    assert abs(float(signal["local_intended_target_position_before_position_sizing"]) - 0.05) < 1e-9
    assert abs(float(signal["local_urgency_before_rebalance_scheduler"]) - 0.6) < 1e-9
    assert str(signal["local_intended_target_position_source"]) == "learning_intent_independent_producer_shadow_v1"
    assert str(signal["local_urgency_source"]) == "learning_intent_independent_producer_shadow_v1"
    assert str(signal["local_action_intent_source"]) == "learning_intent_independent_producer_shadow_v1"
    assert str(signal["learning_intent_behavior_source"]) == "learning_intent_independent_producer_shadow_v1"
    assert (
        signal["learning_intent_independent_producer_shadow_sample"]["candidate_sample_complete"] is False
    )
def test_trader_rl_serving_strips_terminal_fields_before_runtime_call(monkeypatch) -> None:
    rl_mod = importlib.import_module(
        "zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_trader_rl_serving"
    )

    captured: dict[str, object] = {}

    def _capture_predict(**kwargs):
        captured["portfolio_context"] = kwargs.get("portfolio_context")
        return {
            "status": "ready",
            "rows": [],
            "diagnostics": {
                "status": "ready",
                "decision_source": "trader_rl_incumbent_serving",
            },
        }

    monkeypatch.setattr(rl_mod, "predict_trader_rl_target_rows", _capture_predict)

    class _Cfg:
        trader_rl_serving_registry_path = "runtime_data/trader_rl_incumbent_registry.json"
        max_orders_per_trader = 3

    signals, diag = rl_mod.build_trader_signals_from_rl_serving(
        trader_type="explorer",
        as_of_date="2026-04-03",
        cfg=_Cfg(),
        ranked_symbols=["AAA.SZ"],
        selection_scores_raw={"AAA.SZ": 0.2},
        effective_scores={"AAA.SZ": 0.8},
        symbol_to_df={"AAA.SZ": _build_df()},
        portfolio_context={
            "seat_state_snapshot": {"seats": {"explorer": {"deployable_cash": 1.0}}},
            "team_gate": {"market_env_bias": {"mode": "apply"}},
            "promotion_evidence": {"decision": "hold"},
            "capital_scale_hint": 0.25,
        },
        owned_symbol_positions={},
    )

    assert signals == {}
    assert str(diag.get("reason") or "") == "rl_serving_no_actionable_signals"
    safe_ctx = captured.get("portfolio_context")
    assert isinstance(safe_ctx, dict)
    assert set(safe_ctx.keys()) == {"seat_state_snapshot"}
    assert "team_gate" not in safe_ctx
    assert "promotion_evidence" not in safe_ctx
    assert "capital_scale_hint" not in safe_ctx


def test_trader_rl_serving_surfaces_portfolio_context_guard_summary(monkeypatch) -> None:
    rl_mod = importlib.import_module(
        "zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_trader_rl_serving"
    )

    monkeypatch.setattr(
        rl_mod,
        "predict_trader_rl_target_rows",
        lambda **kwargs: {
            "status": "ready",
            "rows": [],
            "diagnostics": {
                "status": "ready",
                "decision_source": "trader_rl_incumbent_serving",
                "portfolio_context_guard": {
                    "status": "ready",
                    "policy": "seat_state_snapshot_only_v1",
                    "input_keys": ["seat_state_snapshot", "team_gate"],
                    "kept_keys": ["seat_state_snapshot"],
                    "dropped_keys": ["team_gate"],
                    "dropped_terminal_like_keys": ["team_gate"],
                },
            },
        },
    )

    class _Cfg:
        trader_rl_serving_registry_path = "runtime_data/trader_rl_incumbent_registry.json"
        max_orders_per_trader = 3

    _signals, diag = rl_mod.build_trader_signals_from_rl_serving(
        trader_type="explorer",
        as_of_date="2026-04-03",
        cfg=_Cfg(),
        ranked_symbols=["AAA.SZ"],
        selection_scores_raw={"AAA.SZ": 0.2},
        effective_scores={"AAA.SZ": 0.8},
        symbol_to_df={"AAA.SZ": _build_df()},
        portfolio_context={"seat_state_snapshot": {"seats": {"explorer": {}}}},
        owned_symbol_positions={},
    )

    summary = ((diag.get("rl_serving_summary") or {}).get("portfolio_context_guard") or {})
    assert str(summary.get("policy") or "") == "seat_state_snapshot_only_v1"
    assert summary.get("kept_keys") == ["seat_state_snapshot"]


def test_trader_rl_serving_can_attach_selection_scores_raw_step_c_shadow_summary(monkeypatch) -> None:
    rl_mod = importlib.import_module(
        "zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_trader_rl_serving"
    )

    monkeypatch.setattr(
        rl_mod,
        "predict_trader_rl_target_rows",
        lambda **kwargs: {
            "status": "ready",
            "rows": [
                {
                    "symbol": "AAA.SZ",
                    "action_hint": "buy",
                    "target_position": 0.05,
                    "raw_strength": 0.3,
                    "confidence": 0.7,
                    "effective_selection_score": 0.8,
                    "selection_score_raw": 0.2,
                    "seat_action_mode": "active_buy",
                    "seat_state_applied": True,
                    "seat_budget_ok": True,
                    "approved_buying_power": 100000.0,
                    "deployable_cash": 80000.0,
                    "current_position": 0.0,
                    "delta_target_position": 0.05,
                    "sellable_shares": 0.0,
                    "locked_shares_today": 0.0,
                    "avg_cost": 0.0,
                    "has_position": False,
                    "local_urgency_before_rebalance_scheduler": 0.6,
                    "local_urgency_source": "rl_target_gap_v1",
                    "reasoning": "demo",
                    "training_run_id": "rl_demo_001",
                    "training_manifest_path": "runtime_data/training_runs/rl_demo_001/manifest.json",
                }
            ],
            "diagnostics": {
                "status": "ready",
                "decision_source": "trader_rl_incumbent_serving",
                "training_run_id": "rl_demo_001",
                "manifest_path": "runtime_data/training_runs/rl_demo_001/manifest.json",
                "rl_manifest_path": "runtime_data/training_runs/rl_demo_001/manifest.json",
                "artifact_id": "artifact-demo-001",
                "rl_artifact_id": "artifact-demo-001",
                "signature_summary": {},
                "rl_signature_summary": {},
            },
        },
    )
    monkeypatch.setattr(
        rl_mod,
        "build_selection_scores_raw_shadow_summary",
        lambda **kwargs: {
            "status": "ready",
            "field_under_test": "selection_scores_raw",
            "local_shadow_passed": True,
        },
    )

    class _Cfg:
        trader_rl_serving_registry_path = "runtime_data/trader_rl_incumbent_registry.json"
        max_orders_per_trader = 3
        rl_serving_readonly_candidate_shadow_field = "selection_scores_raw"

    _signals, diag = rl_mod.build_trader_signals_from_rl_serving(
        trader_type="explorer",
        as_of_date="2026-04-03",
        cfg=_Cfg(),
        ranked_symbols=["AAA.SZ"],
        selection_scores_raw={"AAA.SZ": 0.2},
        effective_scores={"AAA.SZ": 0.8},
        symbol_to_df={"AAA.SZ": _build_df() },
        portfolio_context={"seat_state_snapshot": {"seats": {"explorer": {}}}},
        owned_symbol_positions={},
    )

    top_level = diag.get("rl_step_c_shadow_summary") if isinstance(diag.get("rl_step_c_shadow_summary"), dict) else {}
    nested = ((diag.get("rl_serving_summary") or {}).get("step_c_shadow_summary")) if isinstance((diag.get("rl_serving_summary") or {}).get("step_c_shadow_summary"), dict) else {}
    assert str(top_level.get("field_under_test") or "") == "selection_scores_raw"
    assert top_level.get("local_shadow_passed") is True
    assert str(nested.get("field_under_test") or "") == "selection_scores_raw"


def test_trader_rl_serving_can_attach_effective_scores_step_c_shadow_summary(monkeypatch) -> None:
    rl_mod = importlib.import_module(
        "zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_trader_rl_serving"
    )

    monkeypatch.setattr(
        rl_mod,
        "predict_trader_rl_target_rows",
        lambda **kwargs: {
            "status": "ready",
            "rows": [
                {
                    "symbol": "AAA.SZ",
                    "action_hint": "buy",
                    "target_position": 0.05,
                    "raw_strength": 0.3,
                    "confidence": 0.7,
                    "effective_selection_score": 0.8,
                    "selection_score_raw": 0.2,
                    "seat_action_mode": "active_buy",
                    "seat_state_applied": True,
                    "seat_budget_ok": True,
                    "approved_buying_power": 100000.0,
                    "deployable_cash": 80000.0,
                    "current_position": 0.0,
                    "delta_target_position": 0.05,
                    "sellable_shares": 0.0,
                    "locked_shares_today": 0.0,
                    "avg_cost": 0.0,
                    "has_position": False,
                    "local_urgency_before_rebalance_scheduler": 0.6,
                    "local_urgency_source": "rl_target_gap_v1",
                    "reasoning": "demo",
                    "training_run_id": "rl_demo_001",
                    "training_manifest_path": "runtime_data/training_runs/rl_demo_001/manifest.json",
                }
            ],
            "diagnostics": {
                "status": "ready",
                "decision_source": "trader_rl_incumbent_serving",
                "training_run_id": "rl_demo_001",
                "manifest_path": "runtime_data/training_runs/rl_demo_001/manifest.json",
                "rl_manifest_path": "runtime_data/training_runs/rl_demo_001/manifest.json",
                "artifact_id": "artifact-demo-001",
                "rl_artifact_id": "artifact-demo-001",
                "signature_summary": {},
                "rl_signature_summary": {},
            },
        },
    )
    monkeypatch.setattr(
        rl_mod,
        "build_effective_scores_shadow_summary",
        lambda **kwargs: {
            "status": "ready",
            "field_under_test": "effective_scores",
            "local_shadow_passed": True,
            "difference_symbol_count": 1,
            "allowed_difference_symbol_count": 1,
            "unexpected_difference_symbol_count": 0,
        },
    )

    class _Cfg:
        trader_rl_serving_registry_path = "runtime_data/trader_rl_incumbent_registry.json"
        max_orders_per_trader = 3
        rl_serving_readonly_candidate_shadow_field = "effective_scores"

    _signals, diag = rl_mod.build_trader_signals_from_rl_serving(
        trader_type="explorer",
        as_of_date="2026-04-03",
        cfg=_Cfg(),
        ranked_symbols=["AAA.SZ"],
        selection_scores_raw={"AAA.SZ": 0.2},
        effective_scores={"AAA.SZ": 0.8},
        symbol_to_df={"AAA.SZ": _build_df()},
        portfolio_context={"seat_state_snapshot": {"seats": {"explorer": {}}}},
        owned_symbol_positions={},
    )

    top_level = diag.get("rl_step_c_shadow_summary") if isinstance(diag.get("rl_step_c_shadow_summary"), dict) else {}
    nested = ((diag.get("rl_serving_summary") or {}).get("step_c_shadow_summary")) if isinstance((diag.get("rl_serving_summary") or {}).get("step_c_shadow_summary"), dict) else {}
    assert str(top_level.get("field_under_test") or "") == "effective_scores"
    assert top_level.get("local_shadow_passed") is True
    assert int(top_level.get("allowed_difference_symbol_count") or 0) == 1
    assert str(nested.get("field_under_test") or "") == "effective_scores"


def test_trader_rl_serving_can_attach_rank_based_effective_scores_shadow_summary(monkeypatch) -> None:
    rl_mod = importlib.import_module(
        "zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_trader_rl_serving"
    )

    monkeypatch.setattr(
        rl_mod,
        "predict_trader_rl_target_rows",
        lambda **kwargs: {
            "status": "ready",
            "rows": [
                {
                    "symbol": "AAA.SZ",
                    "action_hint": "buy",
                    "target_position": 0.05,
                    "raw_strength": 0.3,
                    "confidence": 0.7,
                    "effective_selection_score": 0.8,
                    "selection_score_raw": 0.2,
                    "seat_action_mode": "active_buy",
                    "seat_state_applied": True,
                    "seat_budget_ok": True,
                    "approved_buying_power": 100000.0,
                    "deployable_cash": 80000.0,
                    "current_position": 0.0,
                    "delta_target_position": 0.05,
                    "sellable_shares": 0.0,
                    "locked_shares_today": 0.0,
                    "avg_cost": 0.0,
                    "has_position": False,
                    "local_urgency_before_rebalance_scheduler": 0.6,
                    "local_urgency_source": "rl_target_gap_v1",
                    "reasoning": "demo",
                    "training_run_id": "rl_demo_001",
                    "training_manifest_path": "runtime_data/training_runs/rl_demo_001/manifest.json",
                }
            ],
            "diagnostics": {
                "status": "ready",
                "decision_source": "trader_rl_incumbent_serving",
                "training_run_id": "rl_demo_001",
                "manifest_path": "runtime_data/training_runs/rl_demo_001/manifest.json",
                "rl_manifest_path": "runtime_data/training_runs/rl_demo_001/manifest.json",
                "artifact_id": "artifact-demo-001",
                "rl_artifact_id": "artifact-demo-001",
                "signature_summary": {},
                "rl_signature_summary": {},
            },
        },
    )
    monkeypatch.setattr(
        rl_mod,
        "build_effective_scores_rank_based_shadow_summary",
        lambda **kwargs: {
            "status": "ready",
            "field_under_test": "effective_scores",
            "local_shadow_passed": True,
            "effective_scores_replacement_policy": "rank_based_effective_score_v1",
            "shadow_effective_scores_source": "rank_based_effective_score_v1",
        },
    )

    class _Cfg:
        trader_rl_serving_registry_path = "runtime_data/trader_rl_incumbent_registry.json"
        max_orders_per_trader = 3
        rl_serving_readonly_candidate_shadow_field = "effective_scores_rank_based"

    _signals, diag = rl_mod.build_trader_signals_from_rl_serving(
        trader_type="explorer",
        as_of_date="2026-04-03",
        cfg=_Cfg(),
        ranked_symbols=["AAA.SZ"],
        selection_scores_raw={"AAA.SZ": 0.2},
        effective_scores={"AAA.SZ": 0.8},
        symbol_to_df={"AAA.SZ": _build_df()},
        portfolio_context={"seat_state_snapshot": {"seats": {"explorer": {}}}},
        owned_symbol_positions={},
    )

    top_level = diag.get("rl_step_c_shadow_summary") if isinstance(diag.get("rl_step_c_shadow_summary"), dict) else {}
    nested = ((diag.get("rl_serving_summary") or {}).get("step_c_shadow_summary")) if isinstance((diag.get("rl_serving_summary") or {}).get("step_c_shadow_summary"), dict) else {}
    assert str(top_level.get("field_under_test") or "") == "effective_scores"
    assert str(top_level.get("effective_scores_replacement_policy") or "") == "rank_based_effective_score_v1"
    assert str(nested.get("shadow_effective_scores_source") or "") == "rank_based_effective_score_v1"


def test_rank_based_effective_scores_formal_wiring_updates_only_allowed_strength_fields(monkeypatch) -> None:
    rl_mod = importlib.import_module(
        "zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_trader_rl_serving"
    )
    captured: dict[str, object] = {}

    def _predict(**kwargs):
        formal_effective_scores = dict(kwargs.get("effective_scores") or {})
        captured["formal_effective_scores"] = dict(formal_effective_scores)
        return {
            "status": "ready",
            "rows": [
                {
                    "symbol": "AAA.SZ",
                    "action_hint": "buy",
                    "target_position": 0.05,
                    "raw_strength": float(formal_effective_scores.get("AAA.SZ", 0.0)),
                    "confidence": 0.7,
                    "effective_selection_score": float(formal_effective_scores.get("AAA.SZ", 0.0)),
                    "selection_score_raw": 0.2,
                    "seat_action_mode": "active_buy",
                    "seat_state_applied": True,
                    "seat_budget_ok": True,
                    "approved_buying_power": 100000.0,
                    "deployable_cash": 80000.0,
                    "current_position": 0.0,
                    "delta_target_position": 0.05,
                    "sellable_shares": 0.0,
                    "locked_shares_today": 0.0,
                    "avg_cost": 0.0,
                    "has_position": False,
                    "local_urgency_before_rebalance_scheduler": 0.6,
                    "local_urgency_source": "rl_target_gap_v1",
                    "reasoning": "demo",
                    "training_run_id": "rl_demo_001",
                    "training_manifest_path": "runtime_data/training_runs/rl_demo_001/manifest.json",
                }
            ],
            "diagnostics": {
                "status": "ready",
                "decision_source": "trader_rl_incumbent_serving",
                "training_run_id": "rl_demo_001",
                "manifest_path": "runtime_data/training_runs/rl_demo_001/manifest.json",
                "rl_manifest_path": "runtime_data/training_runs/rl_demo_001/manifest.json",
                "artifact_id": "artifact-demo-001",
                "rl_artifact_id": "artifact-demo-001",
                "signature_summary": {},
                "rl_signature_summary": {},
            },
        }

    def _shadow_summary(**kwargs):
        captured["shadow_builder_effective_scores"] = dict(kwargs.get("effective_scores") or {})
        captured["shadow_builder_baseline"] = dict(kwargs.get("baseline_result") or {})
        return {
            "status": "ready",
            "field_under_test": "effective_scores",
            "local_shadow_passed": True,
            "effective_scores_replacement_policy": "rank_based_effective_score_v1",
            "shadow_effective_scores_source": "rank_based_effective_score_v1",
        }

    monkeypatch.setattr(rl_mod, "predict_trader_rl_target_rows", _predict)
    monkeypatch.setattr(rl_mod, "build_effective_scores_rank_based_shadow_summary", _shadow_summary)

    class _Cfg:
        trader_rl_serving_registry_path = "runtime_data/trader_rl_incumbent_registry.json"
        max_orders_per_trader = 3
        rl_serving_readonly_candidate_shadow_field = "effective_scores_rank_based"

    signals, diag = rl_mod.build_trader_signals_from_rl_serving(
        trader_type="explorer",
        as_of_date="2026-04-03",
        cfg=_Cfg(),
        ranked_symbols=["AAA.SZ", "BBB.SZ"],
        selection_scores_raw={"AAA.SZ": 0.2, "BBB.SZ": 0.9},
        effective_scores={"AAA.SZ": 0.2, "BBB.SZ": 0.9},
        symbol_to_df={"AAA.SZ": _build_df(), "BBB.SZ": _build_df()},
        portfolio_context={"seat_state_snapshot": {"seats": {"explorer": {}}}},
        owned_symbol_positions={},
    )

    assert captured["formal_effective_scores"] == {"AAA.SZ": 0.2, "BBB.SZ": 0.9}
    assert captured["shadow_builder_effective_scores"] == {"AAA.SZ": 0.2, "BBB.SZ": 0.9}
    baseline_rows = list(dict(captured["shadow_builder_baseline"]).get("rows") or [])
    assert float(baseline_rows[0]["effective_selection_score"]) == 0.2
    assert float(signals["AAA.SZ"]["effective_selection_score"]) == 1.0
    assert float(signals["AAA.SZ"]["raw_strength"]) == 1.0
    assert float(signals["AAA.SZ"]["confidence"]) == 1.0
    assert float(signals["AAA.SZ"]["team_behavior_confidence"]) == 0.7
    assert float(signals["AAA.SZ"]["team_behavior_strength"]) == 0.2
    assert signals["AAA.SZ"]["effective_selection_score_source"] == "rank_based_effective_score_v1"
    assert signals["AAA.SZ"]["effective_scores_strength_consumer_source"] == (
        "effective_scores_rank_based_strength_fields_only"
    )
    assert signals["AAA.SZ"]["effective_scores_strength_consumer_status"] == (
        "rank_based_strength_fields_applied"
    )
    assert signals["AAA.SZ"]["strength_explanation_owner"] == (
        "effective_scores_rank_based_strength_supplier"
    )
    assert signals["AAA.SZ"]["strength_explanation_owner_status"] == (
        "replacement_strength_supplier_fields_retained"
    )
    assert signals["AAA.SZ"]["strength_explanation_source"] == "rank_based_effective_score_v1"
    assert "rl_step_c_shadow_summary" in diag
    preview_payload = (
        diag.get("rl_rank_based_effective_scores_preview")
        if isinstance(diag.get("rl_rank_based_effective_scores_preview"), dict)
        else {}
    )
    nested_preview_payload = (
        (diag.get("rl_serving_summary") or {}).get("effective_scores_rank_based_candidate_preview")
        if isinstance((diag.get("rl_serving_summary") or {}).get("effective_scores_rank_based_candidate_preview"), dict)
        else {}
    )
    assert preview_payload["status"] == "applied_rank_based_effective_scores_formal_wiring"
    assert preview_payload["formal_apply_allowed"] is True
    assert preview_payload["formal_behavior_apply"] == "applied_allowed_strength_fields_only"
    assert preview_payload["adapter_required_for_serving"] is False
    assert preview_payload["legacy_adapter_payload_retired_from_serving_path"] is True
    assert preview_payload["candidate_effective_scores"] == {"AAA.SZ": 1.0, "BBB.SZ": 0.5}
    assert nested_preview_payload["candidate_effective_scores"] == {"AAA.SZ": 1.0, "BBB.SZ": 0.5}
    assert preview_payload["formal_wiring_apply_result"]["applied_fields"] == [
        "confidence",
        "raw_strength",
        "effective_selection_score",
    ]
    assert preview_payload["formal_wiring_apply_result"]["behavior_backing_fields"] == [
        "team_behavior_confidence",
        "team_behavior_strength",
    ]
    assert preview_payload["formal_wiring_apply_result"]["consumer_read_fields"] == [
        "effective_scores_strength_consumer_source",
        "effective_scores_strength_consumer_status",
    ]
    assert preview_payload["formal_wiring_apply_result"]["owner_read_fields"] == [
        "strength_explanation_owner",
        "strength_explanation_owner_status",
        "strength_explanation_source",
    ]
    assert preview_payload["formal_wiring_apply_result"]["consumer_migration_scope"] == (
        "strength_explanation_fields_only"
    )
    assert preview_payload["formal_wiring_apply_result"]["field_owner_migration"] == (
        "confidence_raw_strength_effective_selection_score_replacement_strength_supplier_fields_retained"
    )
    pollution_check = (
        diag.get("candidate_payload_signal_pollution_check")
        if isinstance(diag.get("candidate_payload_signal_pollution_check"), dict)
        else {}
    )
    nested_pollution_check = (
        (diag.get("rl_serving_summary") or {}).get("candidate_payload_signal_pollution_check")
        if isinstance((diag.get("rl_serving_summary") or {}).get("candidate_payload_signal_pollution_check"), dict)
        else {}
    )
    assert pollution_check["status"] == "pass"
    assert pollution_check["diagnostics_only"] is True
    assert pollution_check["polluted_symbols"] == []
    assert nested_pollution_check["status"] == "pass"
    assert preview_payload["signal_pollution_check"]["status"] == "pass"
    assert "candidate_effective_scores" not in signals["AAA.SZ"]
    assert "rl_candidate_adapter_payload" not in signals["AAA.SZ"]
    assert "rl_rank_based_effective_scores_preview" not in signals["AAA.SZ"]
    formal_wiring = diag["effective_scores_rank_based_formal_wiring"]
    assert formal_wiring["status"] == "applied_formal_wiring"
    assert "policy_entry_score" in formal_wiring["kept_unchanged"]
    assert "team_behavior_confidence" in formal_wiring["behavior_backing_fields"]
    assert "team_behavior_strength" in formal_wiring["behavior_backing_fields"]
    shared_contract = diag["rl_serving_summary"]["target_position_action_hint_shared_signal_contract"]
    assert shared_contract["status"] == "shared_signal_contract_not_rl_only_output"
    assert shared_contract["target_position_role"] == "compat_signal_field_pre_sizing_not_final_capital_decision"
    assert shared_contract["action_hint_runtime_role"] == (
        "runtime_row_hint_for_signal_action_mapping_not_final_order_decision"
    )
    assert shared_contract["signal_action_role"] == "stable_signal_action_mapped_from_runtime_action_hint"
    assert shared_contract["delete_or_stop_allowed_now"] is False
    assert shared_contract["stop_condition"] == (
        "module_specific_order_position_behavior_contract_then_update_all_formal_consumers_same_change"
    )
    assert shared_contract["delete_or_rename_allowed_now"] is False
    successor_readonly_trace = diag["rl_serving_summary"]["learning_intent_successor_candidate_readonly_trace"]
    assert successor_readonly_trace["status"] == (
        "legacy_adapter_readonly_candidate_behavior_superseded_by_independent_producer"
    )
    assert successor_readonly_trace["superseded_by"] == "learning_intent_independent_producer_shadow_v1"
    shadow_trace = diag["rl_serving_summary"]["learning_intent_independent_producer_shadow_trace"]
    assert shadow_trace["status"] == "independent_producer_shadow_released_governed_behavior_source"
    assert shadow_trace["contract_id"] == "learning_intent_independent_producer_shadow_v1"
    assert float(signals["AAA.SZ"]["target_position"]) == 0.05
    assert signals["AAA.SZ"]["target_position_semantic"] == "stable_signal_field_from_rl_intent_pre_position_sizing"
    assert signals["AAA.SZ"]["target_position_role"] == "compat_signal_field_pre_sizing_not_final_capital_decision"
    assert signals["AAA.SZ"]["target_position_action_hint_delete_or_stop_allowed"] is False
    assert signals["AAA.SZ"]["target_position_action_hint_stop_condition"] == (
        "module_specific_order_position_behavior_contract_then_update_all_formal_consumers_same_change"
    )
    assert signals["AAA.SZ"]["local_intended_target_position_semantic"] == "rl_local_intent_candidate_before_downstream_sizing"
    assert signals["AAA.SZ"]["local_intended_target_position_role"] == "local_intent_for_position_sizing_rebalance_scheduler_h3"
    assert "legacy_learning_intent_fields_source" not in signals["AAA.SZ"]
    assert signals["AAA.SZ"]["rl_learning_intent_delete_or_stop_allowed"] is True
    assert signals["AAA.SZ"]["rl_learning_intent_stop_condition"] == (
        "runtime_outputs_migrated_to_local_learning_intent_fields"
    )
    assert float(signals["AAA.SZ"]["policy_entry_score"]) != float(signals["AAA.SZ"]["confidence"])
    assert float(signals["AAA.SZ"]["signal_strength"]) == 0.2
    assert signals["AAA.SZ"]["signal_action"] == "buy"
    assert signals["AAA.SZ"]["seat_action_mode"] == "active_buy"


def test_rank_based_effective_scores_shadow_uses_existing_shadow_config_without_formal_switch() -> None:
    from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig

    cfg = TradingPlanGenerationConfig()
    attrs = set(vars(cfg).keys())
    forbidden_attrs = {
        "enable_effective_scores_rank_based_formal",
        "use_rank_based_effective_scores",
        "formal_effective_scores_source",
        "effective_scores_source",
    }

    assert not (attrs & forbidden_attrs)
    assert cfg.rl_serving_readonly_candidate_shadow_field == "off"
    assert hasattr(cfg, "rl_serving_readonly_candidate_shadow_field")
    assert cfg.h3_formal_apply_mode == "off"


def test_trader_rl_serving_can_attach_ranked_symbols_step_c_shadow_summary(monkeypatch) -> None:
    rl_mod = importlib.import_module(
        "zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_trader_rl_serving"
    )

    captured: dict[str, object] = {}

    def _predict(**kwargs):
        captured["formal_ranked_symbols"] = list(kwargs.get("ranked_symbols") or [])
        return {
            "status": "ready",
            "rows": [
                {
                    "symbol": "AAA.SZ",
                    "action_hint": "buy",
                    "target_position": 0.05,
                    "raw_strength": 0.3,
                    "confidence": 0.7,
                    "effective_selection_score": 0.8,
                    "selection_score_raw": 0.2,
                    "seat_action_mode": "active_buy",
                    "seat_state_applied": True,
                    "seat_budget_ok": True,
                    "approved_buying_power": 100000.0,
                    "deployable_cash": 80000.0,
                    "current_position": 0.0,
                    "delta_target_position": 0.05,
                    "sellable_shares": 0.0,
                    "locked_shares_today": 0.0,
                    "avg_cost": 0.0,
                    "has_position": False,
                    "local_urgency_before_rebalance_scheduler": 0.6,
                    "local_urgency_source": "rl_target_gap_v1",
                    "reasoning": "demo",
                    "training_run_id": "rl_demo_001",
                    "training_manifest_path": "runtime_data/training_runs/rl_demo_001/manifest.json",
                }
            ],
            "diagnostics": {
                "status": "ready",
                "decision_source": "trader_rl_incumbent_serving",
                "training_run_id": "rl_demo_001",
                "manifest_path": "runtime_data/training_runs/rl_demo_001/manifest.json",
                "rl_manifest_path": "runtime_data/training_runs/rl_demo_001/manifest.json",
                "artifact_id": "artifact-demo-001",
                "rl_artifact_id": "artifact-demo-001",
                "signature_summary": {},
                "rl_signature_summary": {},
            },
        }

    def _shadow_summary(**kwargs):
        captured["shadow_builder_ranked_symbols"] = list(kwargs.get("ranked_symbols") or [])
        captured["shadow_builder_baseline"] = dict(kwargs.get("baseline_result") or {})
        return {
            "status": "ready",
            "field_under_test": "ranked_symbols",
            "local_shadow_passed": True,
            "shadow_ranked_symbols_source": "effective_scores_then_selection_scores_raw_then_symbol",
        }

    monkeypatch.setattr(rl_mod, "predict_trader_rl_target_rows", _predict)
    monkeypatch.setattr(rl_mod, "build_ranked_symbols_shadow_summary", _shadow_summary)

    class _Cfg:
        trader_rl_serving_registry_path = "runtime_data/trader_rl_incumbent_registry.json"
        max_orders_per_trader = 3
        rl_serving_readonly_candidate_shadow_field = "ranked_symbols"

    _signals, diag = rl_mod.build_trader_signals_from_rl_serving(
        trader_type="explorer",
        as_of_date="2026-04-03",
        cfg=_Cfg(),
        ranked_symbols=["ZZZ.SZ", "AAA.SZ"],
        selection_scores_raw={"AAA.SZ": 0.2, "ZZZ.SZ": 0.1},
        effective_scores={"AAA.SZ": 0.8, "ZZZ.SZ": 0.3},
        symbol_to_df={"AAA.SZ": _build_df(), "ZZZ.SZ": _build_df()},
        portfolio_context={"seat_state_snapshot": {"seats": {"explorer": {}}}},
        owned_symbol_positions={},
    )

    assert captured["formal_ranked_symbols"] == ["AAA.SZ", "ZZZ.SZ"]
    assert captured["shadow_builder_ranked_symbols"] == ["ZZZ.SZ", "AAA.SZ"]
    baseline_rows = list(dict(captured["shadow_builder_baseline"]).get("rows") or [])
    assert [str(row.get("symbol") or "") for row in baseline_rows] == ["AAA.SZ"]
    top_level = diag.get("rl_step_c_shadow_summary") if isinstance(diag.get("rl_step_c_shadow_summary"), dict) else {}
    nested = ((diag.get("rl_serving_summary") or {}).get("step_c_shadow_summary")) if isinstance((diag.get("rl_serving_summary") or {}).get("step_c_shadow_summary"), dict) else {}
    assert str(top_level.get("field_under_test") or "") == "ranked_symbols"
    assert top_level.get("local_shadow_passed") is True
    assert str(top_level.get("shadow_ranked_symbols_source") or "") == "effective_scores_then_selection_scores_raw_then_symbol"
    assert str(nested.get("field_under_test") or "") == "ranked_symbols"
    rl_summary = diag.get("rl_serving_summary") if isinstance(diag.get("rl_serving_summary"), dict) else {}
    assert rl_summary["ranked_symbols_candidate_order_owner"] == "deterministic_candidate_order_successor"
    assert rl_summary["ranked_symbols_candidate_order_owner_status"] == (
        "formal_owner_handoff_applied_zero_behavior_guarded"
    )
    assert rl_summary["ranked_symbols_formal_owner_handoff_applied"] is True
    assert rl_summary["ranked_symbols_successor_order_source"] == (
        "effective_scores_then_selection_scores_raw_then_symbol"
    )
    assert rl_summary["ranked_symbols_original_runtime_input_symbol_count"] == 2
    assert rl_summary["ranked_symbols_runtime_input_symbol_count"] == 2
    ranked_contract = rl_summary["ranked_symbols_runtime_input_contract"]
    assert ranked_contract["status"] == "shared_contract_keep_for_candidate_order_context"
    assert ranked_contract["runtime_input_symbol_count"] == 2
    assert ranked_contract["original_input_symbol_count"] == 2
    assert ranked_contract["responsibility_owner_for_candidate_order"] == (
        "deterministic_candidate_order_successor"
    )
    assert ranked_contract["responsibility_owner_status"] == (
        "formal_owner_handoff_applied_zero_behavior_guarded"
    )
    assert ranked_contract["runtime_input_role"] == "candidate_order_context_and_trace_not_deletable_field"
    assert ranked_contract["delete_or_stop_allowed_now"] is False
    assert ranked_contract["formal_behavior_change_allowed"] is False
    assert ranked_contract["must_not_read_as"] == "field_can_be_deleted_or_blank"


def test_ranked_symbols_owner_handoff_fixture_diff_keeps_protected_signal_fields(monkeypatch) -> None:
    rl_mod = importlib.import_module(
        "zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_trader_rl_serving"
    )

    captured_ranked_orders: list[list[str]] = []

    def _predict(**kwargs):
        captured_ranked_orders.append(list(kwargs.get("ranked_symbols") or []))
        return {
            "status": "ready",
            "rows": [
                {
                    "symbol": "AAA.SZ",
                    "action_hint": "buy",
                    "target_position": 0.05,
                    "raw_strength": 0.3,
                    "confidence": 0.7,
                    "effective_selection_score": 0.8,
                    "selection_score_raw": 0.2,
                    "seat_action_mode": "active_buy",
                    "seat_state_applied": True,
                    "seat_budget_ok": True,
                    "approved_buying_power": 100000.0,
                    "deployable_cash": 80000.0,
                    "current_position": 0.0,
                    "delta_target_position": 0.05,
                    "sellable_shares": 0.0,
                    "locked_shares_today": 0.0,
                    "avg_cost": 0.0,
                    "has_position": False,
                    "local_urgency_before_rebalance_scheduler": 0.6,
                    "local_urgency_source": "rl_target_gap_v1",
                    "reasoning": "demo",
                    "training_run_id": "rl_demo_001",
                    "training_manifest_path": "runtime_data/training_runs/rl_demo_001/manifest.json",
                }
            ],
            "diagnostics": {
                "status": "ready",
                "decision_source": "trader_rl_incumbent_serving",
                "training_run_id": "rl_demo_001",
                "manifest_path": "runtime_data/training_runs/rl_demo_001/manifest.json",
                "rl_manifest_path": "runtime_data/training_runs/rl_demo_001/manifest.json",
                "artifact_id": "artifact-demo-001",
                "rl_artifact_id": "artifact-demo-001",
                "signature_summary": {},
                "rl_signature_summary": {},
            },
        }

    def _shadow_summary(**_kwargs):
        return {
            "status": "ready",
            "field_under_test": "ranked_symbols",
            "local_shadow_passed": True,
            "shadow_ranked_symbols_source": "effective_scores_then_selection_scores_raw_then_symbol",
        }

    monkeypatch.setattr(rl_mod, "predict_trader_rl_target_rows", _predict)
    monkeypatch.setattr(rl_mod, "build_ranked_symbols_shadow_summary", _shadow_summary)

    class _CfgOff:
        trader_rl_serving_registry_path = "runtime_data/trader_rl_incumbent_registry.json"
        max_orders_per_trader = 3
        rl_serving_readonly_candidate_shadow_field = "off"

    class _CfgRanked:
        trader_rl_serving_registry_path = "runtime_data/trader_rl_incumbent_registry.json"
        max_orders_per_trader = 3
        rl_serving_readonly_candidate_shadow_field = "ranked_symbols"

    common_kwargs = {
        "trader_type": "explorer",
        "as_of_date": "2026-04-03",
        "ranked_symbols": ["ZZZ.SZ", "AAA.SZ"],
        "selection_scores_raw": {"AAA.SZ": 0.2, "ZZZ.SZ": 0.1},
        "effective_scores": {"AAA.SZ": 0.8, "ZZZ.SZ": 0.3},
        "symbol_to_df": {"AAA.SZ": _build_df(), "ZZZ.SZ": _build_df()},
        "portfolio_context": {"seat_state_snapshot": {"seats": {"explorer": {}}}},
        "owned_symbol_positions": {},
    }
    baseline_signals, baseline_diag = rl_mod.build_trader_signals_from_rl_serving(
        cfg=_CfgOff(),
        **common_kwargs,
    )
    candidate_signals, candidate_diag = rl_mod.build_trader_signals_from_rl_serving(
        cfg=_CfgRanked(),
        **common_kwargs,
    )

    assert captured_ranked_orders[0] == ["ZZZ.SZ", "AAA.SZ"]
    assert captured_ranked_orders[1] == ["AAA.SZ", "ZZZ.SZ"]
    for field in RANKED_SYMBOLS_PROTECTED_SIGNAL_FIELDS:
        assert candidate_signals["AAA.SZ"].get(field) == baseline_signals["AAA.SZ"].get(field)
    baseline_summary = baseline_diag["rl_serving_summary"]
    candidate_summary = candidate_diag["rl_serving_summary"]
    assert baseline_summary["ranked_symbols_formal_owner_handoff_applied"] is False
    assert candidate_summary["ranked_symbols_formal_owner_handoff_applied"] is True
    assert candidate_summary["ranked_symbols_candidate_order_owner"] == (
        "deterministic_candidate_order_successor"
    )
    assert candidate_summary["ranked_symbols_original_runtime_input_symbol_count"] == 2


def test_generate_trading_plan_explicit_default_target_uses_team_semantics(tmp_path, monkeypatch) -> None:
    import zservices.trading.trading_plan_generation_service as svc

    monkeypatch.chdir(tmp_path)
    snapshot_path = tmp_path / "snapshot.json"
    snapshot_path.write_text(
        json.dumps(
            {
                "candidate_generation_version_id": "cg_demo_v1",
                "stock_selection_by_trader": {
                    "stable": {"selected_symbols": ["AAA.SZ"], "scores": [0.9]},
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    class _FakeCoordinator:
        def __init__(self, cfg):
            self.cfg = cfg

        def build_team_signals(self, *args, **kwargs):
            return {}, {"reason": "team_demo_no_signals", "per_trader": {"stable": {"reason": "ok"}}}

    monkeypatch.setattr(svc, "TeamDecisionCoordinator", _FakeCoordinator)
    monkeypatch.setattr(
        svc,
        "_build_trader_signals_from_stock_selection_snapshot",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("显式 default 目标不应走 per-trader RL serving")
        ),
    )

    out_dir = tmp_path / "plans"
    out_dir.mkdir(parents=True, exist_ok=True)
    cfg = svc.TradingPlanGenerationConfig(
        enable_offline_eval_weights=False,
        enable_local_market_data_preflight=False,
    )

    svc.generate_trading_plan_for_date(
        as_of_date="2026-04-03",
        trader_types=["default"],
        account_config=None,
        output_dir=str(out_dir),
        plan_inputs={
            "default": {
                "candidate_pool": {
                    "stock_selection_snapshot_paths": {"runtime_latest": str(snapshot_path)}
                }
            }
        },
        config=cfg,
        prefer_governed_output=False,
    )

    payload = json.loads((out_dir / "trading_plan_default.json").read_text(encoding="utf-8"))
    assert payload["trading_plan"]["status"] == "no_signals"
    assert "team_demo_no_signals" in str(payload["trading_plan"]["reason"])
    assert "missing_incumbent:default" not in json.dumps(payload, ensure_ascii=False)
