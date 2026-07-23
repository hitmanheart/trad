"""
文件路径：tests/unit/tools/test_run_stock_selector_quality_repair_report_tail_tests.py
文件名：test_run_stock_selector_quality_repair_report_tail_tests.py
文件职责：承接 stock selector quality repair 的 report / paired-control / retrain scope 尾部测试。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import cast

from tests.unit.tools.stock_selector_quality_repair_test_helpers import (
    _prepare_selector_repair_runtime,
    _run_paired_control_retrain_case,
    _successful_retrain_result,
    _write_json,
    _write_paired_control_baseline_record,
)
from tools.stock_selector_quality_repair_flow_helpers import _safe_path_segment

_TraderScopeMap = dict[str, dict[str, dict[str, object]]]


def test_run_stock_selector_quality_repair_report_uses_refresh_history_when_only_refresh_snapshot(tmp_path: Path, monkeypatch) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    runtime_dir, model_dir = _prepare_selector_repair_runtime(tmp_path)

    monkeypatch.setattr(
        repair_tool,
        "_refresh_training_manifest_snapshot",
        lambda **kwargs: {
            "success": True,
            "mode": "reuse_existing_training_snapshot",
            "stock_selection_quality_snapshot_path": "runtime_data/stock_selection_quality_history/refresh_demo.json",
            "stock_selection_quality_history_path": "runtime_data/stock_selection_quality_history/refresh_demo.json",
            "summary_by_trader": {},
            "training_group_candidates": [],
        },
    )

    out = repair_tool.run_stock_selector_quality_repair(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-04-13",
        trader_types=["stable", "trend"],
        refresh_training_manifest_snapshot=True,
        manifest_path=None,
        run_retrain=False,
        auto_adopt=False,
        env_tag="global",
        note="demo",
        write=False,
    )

    assert out["stock_selection_quality_snapshot_path"] == "runtime_data/stock_selection_quality_history/refresh_demo.json"
    assert out["stock_selection_quality_frozen_snapshot_path"] == "runtime_data/stock_selection_quality_history/refresh_demo.json"
    assert out["stock_selection_quality_history_path"] == "runtime_data/stock_selection_quality_history/refresh_demo.json"


def test_run_stock_selector_quality_repair_passes_retrain_scope(tmp_path: Path, monkeypatch) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    runtime_dir, model_dir = _prepare_selector_repair_runtime(tmp_path)
    _write_paired_control_baseline_record(runtime_dir, paired_control_run_id="pair_demo_001")

    captured: dict[str, object] = {}

    def _fake_retrain(**kwargs):  # noqa: ANN003
        captured.update(kwargs)
        return {
            **_successful_retrain_result(training_profile_id="profile_demo__fgx_stock_behavior_daily_frame"),
            "training_parameter_snapshot": {"excluded_feature_groups": ["stock_behavior_daily_frame"]},
            "label_distribution_by_trader": {"stable": {"train": {"p50": 0.01}}},
            "market_state_slice_diagnostics_by_trader": {
                "stable": {"val": {"20d": {"by_market_env_probability_top1": [{"slice_value": "trend_up"}]}}}
            },
        }

    monkeypatch.setattr(repair_tool, "_run_lgbm_retrain", _fake_retrain)

    out = repair_tool.run_stock_selector_quality_repair(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-04-13",
        trader_types=["stable"],
        refresh_training_manifest_snapshot=False,
        manifest_path=None,
        run_retrain=True,
        auto_adopt=False,
        env_tag="global",
        note="demo",
        write=False,
        retrain_exclude_feature_groups=["stock_behavior_daily_frame"],
        retrain_exclude_features=[],
        retrain_new_feature_coverage_gate_mode="repair_soft_drop",
        retrain_max_date_yyyymmdd="20260412",
    )

    assert captured["excluded_feature_groups"] == ["stock_behavior_daily_frame"]
    assert captured["new_feature_coverage_gate_mode"] == "repair_soft_drop"
    assert captured["max_date_yyyymmdd_override"] == "20260412"
    assert out["inputs"]["retrain_exclude_feature_groups"] == ["stock_behavior_daily_frame"]
    assert out["inputs"]["retrain_new_feature_coverage_gate_mode"] == "repair_soft_drop"
    assert out["inputs"]["retrain_max_date_yyyymmdd"] == "20260412"
    assert out["retrain_result"]["training_parameter_snapshot"]["excluded_feature_groups"] == ["stock_behavior_daily_frame"]
    assert out["retrain_result"]["stock_selection_quality_frozen_snapshot_path"].endswith("stock_selection_quality_history/demo.json")


def test_run_stock_selector_quality_repair_passes_per_trader_feature_scope_spec(tmp_path: Path, monkeypatch) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    runtime_dir, model_dir = _prepare_selector_repair_runtime(tmp_path)
    _write_paired_control_baseline_record(runtime_dir, paired_control_run_id="pair_demo_001")

    captured: dict[str, object] = {}

    def _fake_retrain(**kwargs):  # noqa: ANN003
        captured.update(kwargs)
        return {
            "success": True,
            "manifest_path": "runtime_data/stock_selection_lgbm_ranker/demo.json",
            "training_profile_id": "profile_demo__ptfs",
            "training_parameter_snapshot": {
                "feature_scope_by_trader": {
                    "stable": "stable_minus_crash_tail_v1",
                    "trend": "shared_scope_all_traders",
                }
            },
            "feature_scope_by_trader": {
                "stable": "stable_minus_crash_tail_v1",
                "trend": "shared_scope_all_traders",
            },
            "feature_scope_signature_by_trader": {
                "stable": "fx_crash_tail_ratio_20d",
                "trend": "shared_scope_all_traders",
            },
            "feature_scope_details_by_trader": {},
            "paired_control_run_id": "pair_demo_001",
            "paired_control_role": "stable_only_delta",
            "stock_selection_quality_snapshot_path": "runtime_data/stock_selection_quality_last.json",
            "stock_selection_quality_frozen_snapshot_path": "runtime_data/stock_selection_quality_history/demo.json",
            "stock_selection_quality_history_path": "runtime_data/stock_selection_quality_history/demo.json",
            "stock_selection_quality_summary_by_trader": {},
            "label_distribution_by_trader": {"stable": {"train": {"p50": 0.01}}},
            "market_state_slice_diagnostics_by_trader": {
                "stable": {"val": {"20d": {"by_market_env_probability_top1": [{"slice_value": "trend_up"}]}}}
            },
            "models": [],
        }

    monkeypatch.setattr(repair_tool, "_run_lgbm_retrain", _fake_retrain)
    scope_spec = {
        "by_trader": {
            "stable": {
                "scope_id": "stable_minus_crash_tail_v1",
                "excluded_features": ["crash_tail_ratio_20d"],
                "fit_reason": "stable 更怕尾部急跌，把 crash_tail 暴露先降下来更像稳健质量持有。",
                "expected_money_improvement": "优先看 stable 的 20d/60d top10 avg_return 与 mean_cand_minus_eq_ret 是否少亏或转正。",
                "risk_guardrail": "不要把 stable 带成过度保守，导致趋势段完全吃不到。",
            }
        },
        "scope_evidence_run_ids": ["selector_quality_repair_225238"],
        "scope_decision_note": "stable 先减 crash_tail 暴露，其余 trader 保持共享基线",
        "paired_control_run_id": "pair_demo_001",
        "paired_control_role": "stable_only_delta",
    }
    out = repair_tool.run_stock_selector_quality_repair(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-04-13",
        trader_types=["stable", "trend"],
        refresh_training_manifest_snapshot=False,
        manifest_path=None,
        run_retrain=True,
        auto_adopt=False,
        env_tag="global",
        note="demo",
        write=False,
        retrain_feature_scope_spec_by_trader=scope_spec,
    )

    assert captured["feature_scope_spec_by_trader"] == {
        "by_trader": {
            "stable": {
                "scope_id": "stable_minus_crash_tail_v1",
                "excluded_features": ["crash_tail_ratio_20d"],
                "fit_reason": "stable 更怕尾部急跌，把 crash_tail 暴露先降下来更像稳健质量持有。",
                "expected_money_improvement": "优先看 stable 的 20d/60d top10 avg_return 与 mean_cand_minus_eq_ret 是否少亏或转正。",
                "risk_guardrail": "不要把 stable 带成过度保守，导致趋势段完全吃不到。",
            },
            "trend": {
                "scope_id": "shared_scope_all_traders",
                "excluded_feature_groups": [],
                "excluded_features": [],
            },
        },
        "scope_evidence_run_ids": ["selector_quality_repair_225238"],
        "scope_decision_note": "stable 先减 crash_tail 暴露，其余 trader 保持共享基线",
        "paired_control_run_id": "pair_demo_001",
        "paired_control_role": "stable_only_delta",
    }
    assert ((out["inputs"].get("retrain_feature_scope_spec_by_trader") or {}).get("by_trader") or {}).get("stable", {}).get("scope_id") == "stable_minus_crash_tail_v1"
    assert ((out["inputs"].get("retrain_effective_feature_scope_spec_by_trader") or {}).get("by_trader") or {}).get("trend", {}).get("scope_id") == "shared_scope_all_traders"
    assert ((out["retrain_result"].get("feature_scope_by_trader") or {}).get("stable")) == "stable_minus_crash_tail_v1"
    assert str(out["retrain_result"].get("stock_selection_quality_frozen_snapshot_path") or "").endswith("stock_selection_quality_history/demo.json")
    assert out["retrain_result"]["paired_control_run_id"] == "pair_demo_001"
    assert out["retrain_result"]["paired_control_role"] == "stable_only_delta"
    assert out["paired_control_plan"]["target_trader"] == "stable"
    assert out["experiment_accounting"]["experiment_domain"] == "factor_domain"
    assert out["experiment_accounting"]["has_label_domain_delta"] is False
    assert out["experiment_accounting"]["has_factor_domain_delta"] is True
    assert out["experiment_accounting"]["feature_delta_summary"]["effective_scope_delta_traders"] == ["stable"]
    assert out["experiment_accounting"]["feature_scope_hypothesis_by_trader"]["stable"]["scope_id"] == "stable_minus_crash_tail_v1"
    assert "稳健质量持有" in out["experiment_accounting"]["feature_scope_hypothesis_by_trader"]["stable"]["fit_reason"]
    assert "20d/60d top10 avg_return" in out["experiment_accounting"]["feature_scope_hypothesis_by_trader"]["stable"]["expected_money_improvement"]
    assert "过度保守" in out["experiment_accounting"]["feature_scope_hypothesis_by_trader"]["stable"]["risk_guardrail"]


def test_run_stock_selector_quality_repair_merges_paired_control_metadata_without_manual_json(tmp_path: Path, monkeypatch) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    runtime_dir = tmp_path / "runtime_data"
    model_dir = tmp_path / "models"
    model_dir.mkdir(parents=True, exist_ok=True)
    _write_json(runtime_dir / "stock_selection_quality_last.json", {"by_trader": {}})
    _write_json(runtime_dir / "stock_selection_quality_weekly_rollup_last.json", {"status": "ok"})
    _write_json(runtime_dir / "stock_selection_factor_governance_last.json", {"status": "ok", "group_rollups": []})
    _write_json(runtime_dir / "promotion_evidence_last.json", {"profitability_gate": {"status": "pass", "reason": "ok"}})
    _write_paired_control_baseline_record(
        runtime_dir,
        paired_control_run_id="pair_demo_l1_001",
        trader_types=("stable", "trend", "opportunistic", "explorer"),
    )

    captured: dict[str, object] = {}

    def _fake_retrain(**kwargs):  # noqa: ANN003
        captured.update(kwargs)
        return _successful_retrain_result(
            training_profile_id="profile_demo__baseline_shared",
            paired_control_run_id="pair_20260414_demo",
            paired_control_role="baseline_shared",
        )

    monkeypatch.setattr(repair_tool, "_run_lgbm_retrain", _fake_retrain)

    out = repair_tool.run_stock_selector_quality_repair(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-04-13",
        trader_types=["stable", "trend"],
        refresh_training_manifest_snapshot=False,
        manifest_path=None,
        run_retrain=True,
        auto_adopt=False,
        env_tag="global",
        note="demo",
        write=False,
        retrain_feature_scope_spec_by_trader={"by_trader": {}},
        retrain_paired_control_run_id="pair_20260414_demo",
        retrain_paired_control_role="baseline_shared",
    )

    assert captured["feature_scope_spec_by_trader"] == {
        "by_trader": {
            "stable": {
                "scope_id": "shared_scope_all_traders",
                "excluded_feature_groups": [],
                "excluded_features": [],
            },
            "trend": {
                "scope_id": "shared_scope_all_traders",
                "excluded_feature_groups": [],
                "excluded_features": [],
            },
        },
        "paired_control_run_id": "pair_20260414_demo",
        "paired_control_role": "baseline_shared",
        "scope_evidence_run_ids": [],
        "scope_decision_note": "paired_control:baseline_shared; target=none; non_target_traders_forced_to_shared_scope_for_fair_compare",
    }
    assert out["inputs"]["retrain_paired_control_run_id"] == "pair_20260414_demo"
    assert out["inputs"]["retrain_paired_control_role"] == "baseline_shared"
    assert out["reference_classification"]["reference_kind"] == "paired_control_formal_reference"
    assert out["paired_control_plan"]["effective_scope_ids_by_trader"]["stable"] == "shared_scope_all_traders"


def test_run_stock_selector_quality_repair_reuses_training_snapshot_without_polluting_live_latest(tmp_path: Path) -> None:
    from tools.run_stock_selector_quality_repair import run_stock_selector_quality_repair

    live_latest = {
        "source": "candidate_history_live_scores",
        "by_trader": {
            "stable": {
                "rank_ic_by_horizon": {"20d": {"sample_days": 12, "rank_ic_mean": -0.05, "ic_ir": -0.4}},
                "topk_quality_by_horizon": {"20d": {"avg_return": -0.02}},
                "decile_spread_by_horizon": {"20d": {"spread": -0.03}},
            }
        },
    }
    runtime_dir, model_dir = _prepare_selector_repair_runtime(
        tmp_path,
        quality_payload=live_latest,
        promotion_gate={"status": "fail", "reason": "candidate_worse_than_equal_weight"},
    )

    manifest_path = runtime_dir / "stock_selection_lgbm_ranker" / "2026-04-03_lgbm_ranker_manifest__demo.json"
    _write_json(manifest_path, {"as_of_date": "2026-04-03"})
    training_snapshot = {
        "source": "training_manifest_full_features",
        "as_of_date": "2026-04-03",
        "metadata": {"source_manifest_name": manifest_path.name},
        "by_trader": {
            "stable": {
                "feature_group_ic_by_horizon": {
                    "10d": {
                        "stock_daily_state": {"rank_ic_mean": -0.12, "ic_ir": -1.2, "feature_count": 3},
                        "fina_indicator_pit_provider": {"rank_ic_mean": 0.08, "ic_ir": 0.7, "feature_count": 2},
                    }
                }
            }
        },
    }
    hist_path = runtime_dir / "stock_selection_quality_history" / "2026-04-03_stock_selection_quality__training_manifest__demo.json"
    _write_json(hist_path, training_snapshot)
    downgraded_snapshot = {
        "source": "training_manifest_full_features",
        "as_of_date": "2026-04-03",
        "metadata": {"source_manifest_name": manifest_path.name},
        "by_trader": {
            "stable": {
                "feature_group_ic_by_horizon": {
                    "10d": {
                        "ungrouped": {"rank_ic_mean": 0.2, "ic_ir": 2.0, "feature_count": 10},
                    }
                }
            }
        },
    }
    downgraded_path = runtime_dir / "stock_selection_quality_history" / "2026-04-03_stock_selection_quality__selector_quality_repair__demo.json"
    _write_json(downgraded_path, downgraded_snapshot)

    out = run_stock_selector_quality_repair(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-04-13",
        trader_types=["stable"],
        refresh_training_manifest_snapshot=False,
        manifest_path=None,
        run_retrain=False,
        auto_adopt=False,
        env_tag="global",
        note="demo",
        write=False,
    )

    assert out["refresh_training_manifest_snapshot_result"]["mode"] == "reuse_existing_training_snapshot"
    assert out["alignment_mode"] == "formal-current"
    assert out["request_source"] == "cli"
    assert out["inputs"]["alignment_mode"] == "formal-current"
    assert out["inputs"]["request_source"] == "cli"
    assert out["group_candidates"]["risk_groups"][0]["group_name"] == "stock_daily_state"
    assert out["decision"]["should_refresh_training_manifest_snapshot"] is False
    assert out["refresh_training_manifest_snapshot_result"]["stock_selection_quality_snapshot_path"].endswith(
        "2026-04-03_stock_selection_quality__training_manifest__demo.json"
    )
    latest_after = json.loads((runtime_dir / "stock_selection_quality_last.json").read_text(encoding="utf-8"))
    assert latest_after["source"] == "candidate_history_live_scores"


def test_run_stock_selector_quality_repair_forces_non_target_traders_back_to_shared_scope(tmp_path: Path, monkeypatch) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    runtime_dir, model_dir = _prepare_selector_repair_runtime(tmp_path)
    _write_paired_control_baseline_record(
        runtime_dir,
        paired_control_run_id="pair_demo_002",
    )

    captured: dict[str, object] = {}

    def _fake_retrain(**kwargs):  # noqa: ANN003
        captured.update(kwargs)
        return _successful_retrain_result(
            training_profile_id="profile_demo__paired_control",
            paired_control_run_id="pair_demo_002",
            paired_control_role="stable_only_delta",
        )

    monkeypatch.setattr(repair_tool, "_run_lgbm_retrain", _fake_retrain)

    out = repair_tool.run_stock_selector_quality_repair(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-04-13",
        trader_types=["stable", "trend", "opportunistic"],
        refresh_training_manifest_snapshot=False,
        manifest_path=None,
        run_retrain=True,
        auto_adopt=False,
        env_tag="global",
        note="demo",
        write=False,
        retrain_feature_scope_spec_by_trader={
            "by_trader": {
                "stable": {
                    "scope_id": "stable_minus_crash_tail_v1",
                    "excluded_features": ["crash_tail_ratio_20d"],
                },
                "trend": {
                    "scope_id": "trend_custom_should_be_ignored",
                    "excluded_features": ["trend_persistence_10d"],
                },
            },
        },
        retrain_paired_control_run_id="pair_demo_002",
        retrain_paired_control_role="stable_only_delta",
    )

    effective_scope = cast(_TraderScopeMap, captured["feature_scope_spec_by_trader"])
    assert effective_scope["by_trader"]["stable"]["scope_id"] == "stable_minus_crash_tail_v1"
    assert effective_scope["by_trader"]["trend"]["scope_id"] == "shared_scope_all_traders"
    assert effective_scope["by_trader"]["opportunistic"]["scope_id"] == "shared_scope_all_traders"
    assert out["paired_control_plan"]["ignored_override_traders"] == ["trend"]
    assert out["reference_classification"]["reference_kind"] == "paired_control_formal_reference"


def test_run_stock_selector_quality_repair_supports_label_only_delta_roles(tmp_path: Path, monkeypatch) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    out, captured = _run_paired_control_retrain_case(
        repair_tool,
        tmp_path,
        monkeypatch,
        paired_control_run_id="pair_demo_label_001",
        paired_control_role="explorer_label_only_delta",
        baseline_trader_types=("explorer",),
        training_profile_id="profile_demo__label_delta",
        label_spec_overrides_by_trader={
            "by_trader": {
                "explorer": {
                    "label_family": "industry_neutral_structural_repair_v1",
                    "industry_neutral_label": True,
                }
            }
        },
    )

    effective_scope = cast(_TraderScopeMap, captured["feature_scope_spec_by_trader"])
    assert effective_scope["by_trader"]["stable"]["scope_id"] == "stable_v11_1_structure_plus_market_heat_no_energy_v1"
    explorer_scope = effective_scope["by_trader"]["explorer"]
    assert explorer_scope["scope_id"] == "explorer_v11_1_structure_plus_energy_v1"
    assert explorer_scope["excluded_features"] == ["relative_strength_20d", "volume_ratio_10d"]
    assert out["paired_control_plan"]["target_trader"] == "explorer"
    assert out["paired_control_plan"]["ignored_override_traders"] == []
    assert out["reference_classification"]["reference_kind"] == "paired_control_formal_reference"


def test_run_stock_selector_quality_repair_supports_multi_target_label_only_delta_roles(tmp_path: Path, monkeypatch) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    out, captured = _run_paired_control_retrain_case(
        repair_tool,
        tmp_path,
        monkeypatch,
        paired_control_run_id="pair_demo_mix1_001",
        paired_control_role="stable_opportunistic_label_delta",
        baseline_trader_types=("stable", "opportunistic"),
        training_profile_id="profile_demo__multi_label_delta",
        label_spec_overrides_by_trader={
            "by_trader": {
                "stable": {
                    "label_family": "raw_return_v1",
                    "industry_neutral_label": False,
                },
                "opportunistic": {
                    "label_family": "asymmetric_offense_v2",
                    "industry_neutral_label": True,
                    "label_epsilon": 0.003,
                },
            }
        },
    )

    effective_scope = cast(_TraderScopeMap, captured["feature_scope_spec_by_trader"])
    assert effective_scope["by_trader"]["stable"]["scope_id"] == "stable_v11_1_structure_plus_market_heat_no_energy_v1"
    assert effective_scope["by_trader"]["opportunistic"]["scope_id"] == "opportunistic_v11_1_structure_plus_energy_v1"
    assert effective_scope["by_trader"]["trend"]["scope_id"] == "trend_v11_1_structure_plus_energy_v1"
    assert effective_scope["by_trader"]["opportunistic"]["excluded_features"] == [
        "relative_strength_20d",
        "volume_ratio_10d",
    ]
    assert out["paired_control_plan"]["target_trader"] == ""
    assert out["paired_control_plan"]["target_traders"] == ["stable", "opportunistic"]
    assert out["paired_control_plan"]["ignored_override_traders"] == []
    assert out["reference_classification"]["reference_kind"] == "paired_control_formal_reference"


def test_run_stock_selector_quality_repair_supports_opportunistic_only_factor_delta(tmp_path: Path, monkeypatch) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    out, captured = _run_paired_control_retrain_case(
        repair_tool,
        tmp_path,
        monkeypatch,
        paired_control_run_id="pair_demo_o_scope_001",
        paired_control_role="opportunistic_only_delta",
        baseline_trader_types=("opportunistic",),
        training_profile_id="profile_demo__opportunistic_scope",
        feature_scope_spec_by_trader={
            "by_trader": {
                "opportunistic": {
                    "scope_id": "opportunistic_minus_amplitude_v1",
                    "excluded_features": ["amplitude_mean_20d"],
                },
                "stable": {
                    "scope_id": "stable_should_be_ignored",
                    "excluded_features": ["crash_tail_ratio_20d"],
                },
            }
        },
    )

    effective_scope = cast(_TraderScopeMap, captured["feature_scope_spec_by_trader"])
    assert effective_scope["by_trader"]["opportunistic"]["scope_id"] == "opportunistic_minus_amplitude_v1"
    assert effective_scope["by_trader"]["stable"]["scope_id"] == "shared_scope_all_traders"
    assert effective_scope["by_trader"]["trend"]["scope_id"] == "shared_scope_all_traders"
    assert effective_scope["by_trader"]["explorer"]["scope_id"] == "shared_scope_all_traders"
    assert out["paired_control_plan"]["target_trader"] == "opportunistic"
    assert out["paired_control_plan"]["ignored_override_traders"] == ["stable"]
    assert out["reference_classification"]["reference_kind"] == "paired_control_formal_reference"


def test_run_stock_selector_quality_repair_supports_explorer_only_factor_delta(tmp_path: Path, monkeypatch) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    out, captured = _run_paired_control_retrain_case(
        repair_tool,
        tmp_path,
        monkeypatch,
        paired_control_run_id="pair_demo_e_scope_001",
        paired_control_role="explorer_only_delta",
        baseline_trader_types=("explorer",),
        training_profile_id="profile_demo__explorer_scope",
        feature_scope_spec_by_trader={
            "by_trader": {
                "explorer": {
                    "scope_id": "explorer_minus_amplitude_v1",
                    "excluded_features": ["amplitude_mean_20d"],
                },
                "trend": {
                    "scope_id": "trend_should_be_ignored",
                    "excluded_features": ["trend_persistence_10d"],
                },
            }
        },
    )

    effective_scope = cast(_TraderScopeMap, captured["feature_scope_spec_by_trader"])
    assert effective_scope["by_trader"]["explorer"]["scope_id"] == "explorer_minus_amplitude_v1"
    assert effective_scope["by_trader"]["stable"]["scope_id"] == "shared_scope_all_traders"
    assert effective_scope["by_trader"]["trend"]["scope_id"] == "shared_scope_all_traders"
    assert effective_scope["by_trader"]["opportunistic"]["scope_id"] == "shared_scope_all_traders"
    assert out["paired_control_plan"]["target_trader"] == "explorer"
    assert out["paired_control_plan"]["ignored_override_traders"] == ["trend"]
    assert out["reference_classification"]["reference_kind"] == "paired_control_formal_reference"


def test_run_stock_selector_quality_repair_prunes_old_paired_control_history(tmp_path: Path) -> None:
    import os

    import tools.run_stock_selector_quality_repair as repair_tool

    runtime_dir, model_dir = _prepare_selector_repair_runtime(tmp_path)

    history_dir = runtime_dir / "stock_selector_quality_repair_history"
    frozen_dir = runtime_dir / "stock_selection_quality_history"
    cache_root = tmp_path / "selector_quality_repair_cache_local"
    os.environ["STOCK_SELECTION_SHARED_DATASET_CACHE_ROOT"] = str(cache_root)
    history_dir.mkdir(parents=True, exist_ok=True)
    frozen_dir.mkdir(parents=True, exist_ok=True)
    base_ts = 1_700_000_000
    for idx in range(13):
        run_id = f"pair_demo_{idx:02d}"
        frozen_path = frozen_dir / f"{run_id}.json"
        _write_json(frozen_path, {"source": "training_manifest_full_features"})
        history_path = history_dir / f"2026-04-13__old_{idx:02d}.json"
        _write_json(
            history_path,
            {
                "inputs": {
                    "retrain_paired_control_run_id": run_id,
                    "retrain_paired_control_role": "baseline_shared",
                },
                "retrain_result": {
                    "paired_control_run_id": run_id,
                    "paired_control_role": "baseline_shared",
                    "stock_selection_quality_frozen_snapshot_path": frozen_path.as_posix(),
                },
            },
        )
        os.utime(history_path, (base_ts + idx, base_ts + idx))
        os.utime(frozen_path, (base_ts + idx, base_ts + idx))
        cache_dir = cache_root / _safe_path_segment(run_id)
        cache_dir.mkdir(parents=True, exist_ok=True)
        _write_json(cache_dir / "demo.json", {"run_id": run_id})

    out = repair_tool.run_stock_selector_quality_repair(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-04-13",
        trader_types=["stable", "trend"],
        refresh_training_manifest_snapshot=False,
        manifest_path=None,
        run_retrain=False,
        auto_adopt=False,
        env_tag="global",
        note="demo",
        write=True,
        retrain_paired_control_run_id="pair_demo_current",
        retrain_paired_control_role="baseline_shared",
        paired_control_history_keep_runs=12,
    )

    retention = out["paired_control_retention"]
    assert retention["enabled"] is True
    assert any(path.endswith("old_00.json") for path in retention["pruned_history_files"])
    assert not (history_dir / "2026-04-13__old_00.json").exists()
    assert not (frozen_dir / "pair_demo_00.json").exists()
    assert any(path.endswith(_safe_path_segment("pair_demo_00")) for path in retention["pruned_shared_dataset_cache_dirs"])
    assert not (cache_root / _safe_path_segment("pair_demo_00")).exists()
    assert len(retention["kept_paired_control_run_ids"]) == 12
