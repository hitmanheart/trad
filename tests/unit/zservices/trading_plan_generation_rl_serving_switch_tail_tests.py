"""
文件路径：tests/unit/zservices/trading_plan_generation_rl_serving_switch_tail_tests.py
文件名：trading_plan_generation_rl_serving_switch_tail_tests.py
文件职责：承接 trading_plan_generation_rl_serving_switch 的 Step C shadow、ranked_symbols owner handoff 与显式 default 尾部场景测试，降低主测试文件长度。
"""

from __future__ import annotations

import importlib
import json
from pathlib import Path
from typing import Any

import pytest

from tests.unit.zservices.trading_plan_generation_rl_serving_switch_test_helpers import (
    RANKED_SYMBOLS_PROTECTED_SIGNAL_FIELDS,
    build_df,
)
from zservices.trading.trading_plan_generation_shared import resolve_current_formal_team_plan_path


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
    assert not any(attr.startswith("h3_formal_") for attr in attrs)


def test_trader_rl_serving_can_attach_ranked_symbols_step_c_shadow_summary(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rl_mod = importlib.import_module(
        "zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_trader_rl_serving"
    )

    captured: dict[str, object] = {}

    def _predict(**kwargs: Any) -> dict[str, Any]:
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

    def _shadow_summary(**kwargs: Any) -> dict[str, Any]:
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
        symbol_to_df={"AAA.SZ": build_df(), "ZZZ.SZ": build_df()},
        portfolio_context={"seat_state_snapshot": {"seats": {"explorer": {}}}},
        owned_symbol_positions={},
    )

    assert captured["formal_ranked_symbols"] == ["AAA.SZ", "ZZZ.SZ"]
    assert captured["shadow_builder_ranked_symbols"] == ["ZZZ.SZ", "AAA.SZ"]
    baseline_obj = captured.get("shadow_builder_baseline")
    baseline_payload = baseline_obj if isinstance(baseline_obj, dict) else {}
    baseline_rows = list(baseline_payload.get("rows") or [])
    assert [str(row.get("symbol") or "") for row in baseline_rows] == ["AAA.SZ"]
    top_level = diag.get("rl_step_c_shadow_summary") if isinstance(diag.get("rl_step_c_shadow_summary"), dict) else {}
    rl_summary_obj = diag.get("rl_serving_summary")
    rl_summary_for_nested = rl_summary_obj if isinstance(rl_summary_obj, dict) else {}
    nested_obj = rl_summary_for_nested.get("step_c_shadow_summary")
    nested = nested_obj if isinstance(nested_obj, dict) else {}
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


def test_ranked_symbols_owner_handoff_fixture_diff_keeps_protected_signal_fields(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rl_mod = importlib.import_module(
        "zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_trader_rl_serving"
    )

    captured_ranked_orders: list[list[str]] = []

    def _predict(**kwargs: Any) -> dict[str, Any]:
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

    def _shadow_summary(**_kwargs: Any) -> dict[str, Any]:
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
        "symbol_to_df": {"AAA.SZ": build_df(), "ZZZ.SZ": build_df()},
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


def test_generate_trading_plan_explicit_default_target_uses_team_semantics(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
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
        def __init__(self, cfg: object) -> None:
            self.cfg = cfg

        def build_team_signals(self, *args: Any, **kwargs: Any) -> tuple[dict[str, Any], dict[str, Any]]:
            return {}, {"reason": "team_demo_no_signals", "per_trader": {"stable": {"reason": "ok"}}}

    monkeypatch.setattr(svc, "TeamDecisionCoordinator", _FakeCoordinator)
    monkeypatch.setattr(
        svc,
        "build_trader_signals_from_stock_selection_snapshot",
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

    plan_path = resolve_current_formal_team_plan_path(out_dir)
    assert plan_path is not None
    assert plan_path.name == "trading_plan_final.json"
    payload = json.loads(plan_path.read_text(encoding="utf-8"))
    assert payload["trading_plan"]["status"] == "no_signals"
    assert "team_demo_no_signals" in str(payload["trading_plan"]["reason"])
    assert "missing_incumbent:default" not in json.dumps(payload, ensure_ascii=False)
