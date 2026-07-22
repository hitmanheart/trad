"""
文件路径：tests/unit/tools/test_run_stock_selector_quality_repair.py
文件名：test_run_stock_selector_quality_repair.py
文件职责：验证选股修复编排入口会复用既有证据链，而不是另起第二套 selector 主链。
"""

from __future__ import annotations

import argparse
import ast
import importlib
import json
import os
from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path
from types import ModuleType
from typing import Any, Protocol, cast

from _pytest.monkeypatch import MonkeyPatch

from tests.unit.tools.stock_selector_quality_repair_test_helpers import (
    _build_positive_research_only_label_delta_plan,
    _build_priority_repair_scope_delta_plan,
    _paired_quality_record,
    _prepare_selector_repair_runtime,
    _priority_repair_matrix,
    _run_selector_repair,
    _successful_retrain_result,
    _write_json,
    _write_priority_rootcause,
    _write_priority_rootcause_rows,
    _write_quality_history,
)

JsonDict = dict[str, Any]


class _RepairToolModule(Protocol):
    DEFAULT_PAIRED_CONTROL_HISTORY_KEEP_RUNS: int
    SUPPORTED_ALIGNMENT_MODES: set[str]
    _selector_quality_repair_flow_helpers: ModuleType

    _paired_control_shared_dataset_cache_root: Callable[[], Path]
    _resolve_paths: Callable[[Path], dict[str, Path]]
    _build_experiment_accounting_domain_note: Callable[..., tuple[str, str]]
    _build_experiment_accounting_change_items: Callable[..., list[JsonDict]]
    _build_experiment_accounting: Callable[..., JsonDict]
    _build_feature_scope_hypothesis_by_trader: Callable[..., JsonDict]
    _build_shared_dataset_cache_dir_candidates: Callable[..., list[Path]]
    _safe_path_segment: Callable[[str], str]
    _split_csv: Callable[..., list[str]]
    _utc_now_iso: Callable[[], str]
    _safe_read_json: Callable[[Path], JsonDict | None]
    _safe_write_json: Callable[[Path, JsonDict], None]
    _prune_unreferenced_frozen_snapshots: Callable[..., object]
    _prune_shared_dataset_cache_dirs_for_runs: Callable[..., object]
    _prune_paired_control_history: Callable[..., object]
    _extract_paired_control_identity: Callable[..., tuple[str, str]]
    _collect_report_frozen_snapshot_paths: Callable[..., list[str]]
    _load_json_text_or_path: Callable[[str], JsonDict | None]
    _build_selector_repair_cli_kwargs: Callable[..., JsonDict]
    _build_parser: Callable[[], argparse.ArgumentParser]
    _resolve_latest_manifest_path: Callable[[Path], Path | None]
    _normalize_alignment_mode: Callable[[str | None], str]
    _apply_selector_quality_repair_request_context: Callable[..., JsonDict]
    _build_effective_paired_control_scope_spec: Callable[..., tuple[JsonDict, JsonDict]]
    _effective_scope_ids_by_trader: Callable[..., JsonDict]
    _build_priority_repair_summary_line: Callable[..., str]
    _resolve_priority_repair_recommendation_status: Callable[..., str]
    _build_priority_repair_recommendation_row: Callable[..., JsonDict]
    _priority_repair_delta_status: Callable[[float | None], str]
    _load_priority_repair_record_quality_payload: Callable[..., JsonDict]
    _build_priority_repair_review_context: Callable[..., JsonDict]
    _resolve_priority_repair_status_from_context: Callable[..., tuple[str, str, list[JsonDict]]]
    _build_priority_repair_followup_command_context: Callable[..., tuple[str, str, JsonDict, bool]]
    _resolve_priority_repair_recommendation_context: Callable[..., JsonDict]
    _build_priority_repair_recommendation_from_priority_row: Callable[..., tuple[JsonDict | None, str | None]]
    _build_priority_repair_plan: Callable[..., JsonDict]
    _build_priority_repair_label_context: Callable[..., JsonDict]
    _build_priority_repair_paired_delta_summary: Callable[..., JsonDict]
    _factor_matrix_record_has_factor_or_label_delta: Callable[..., bool]
    _resolve_factor_matrix_record_status: Callable[..., str]
    _extract_factor_matrix_paired_control_identity: Callable[..., tuple[str, str]]
    _build_factor_matrix_final_score_snapshot: Callable[..., JsonDict]
    _build_factor_matrix_experiment_record: Callable[..., JsonDict]
    _load_report_manifest_for_factor_matrix: Callable[..., tuple[JsonDict, str]]
    _extract_scope_details_by_trader: Callable[..., JsonDict]
    _extract_matrix_trader_final_score: Callable[..., JsonDict]
    _matrix_pair_record_map: Callable[..., dict[tuple[str, str], JsonDict]]
    _matrix_record_matches_current_production: Callable[..., bool]
    _matrix_review_record: Callable[..., JsonDict]
    _initialize_factor_matrix_header: Callable[..., None]
    _build_factor_matrix_update_result: Callable[..., JsonDict]
    _sync_factor_matrix_current_production_from_registry: Callable[..., None]
    _apply_factor_matrix_current_production: Callable[..., None]
    _apply_factor_matrix_current_production_when_adopted: Callable[..., None]
    _apply_factor_matrix_experiment_record: Callable[..., JsonDict]
    _refresh_factor_matrix_experiment_buckets: Callable[..., None]
    _collect_factor_matrix_update_context: Callable[..., JsonDict]
    _collect_factor_matrix_rebuild_history_rows: Callable[..., list[tuple[str, str, JsonDict]]]
    _build_factor_matrix_rebuild_no_history_result: Callable[..., JsonDict]
    _build_factor_matrix_rebuild_failed_result: Callable[..., JsonDict]
    _build_factor_matrix_rebuild_success_result: Callable[..., JsonDict]
    _update_stock_selector_factor_matrix: Callable[..., JsonDict]
    _rebuild_stock_selector_factor_matrix_from_history: Callable[..., JsonDict]
    _build_paired_control_baseline_guard: Callable[..., JsonDict]
    _build_paired_control_baseline_guard_failure_result: Callable[..., JsonDict]
    _run_selector_quality_repair_execution: Callable[..., tuple[JsonDict, JsonDict]]
    _run_selector_quality_repair_guarded_execution: Callable[..., tuple[JsonDict, JsonDict]]
    _run_selector_quality_repair_adopt_step: Callable[..., JsonDict]
    run_stock_selector_quality_repair: Callable[..., JsonDict]


def _repair_tool() -> _RepairToolModule:
    module = importlib.import_module("tools.run_stock_selector_quality_repair")
    return cast(_RepairToolModule, module)


def test_stock_selector_quality_repair_cli_top_level_functions_stay_allowlisted() -> None:
    path = Path("tools/run_stock_selector_quality_repair.py")
    tree = ast.parse(path.read_text(encoding="utf-8"))
    functions = [
        node.name
        for node in tree.body
        if isinstance(node, ast.FunctionDef)
    ]

    assert functions == [
        "_update_stock_selector_factor_matrix",
        "_rebuild_stock_selector_factor_matrix_from_history",
        "_run_selector_quality_repair_guarded_execution",
        "run_stock_selector_quality_repair",
        "main",
    ]


def test_stock_selector_quality_repair_parser_group_helpers_stay_internal() -> None:
    path = Path("tools/run_stock_selector_quality_repair.py")
    source = path.read_text(encoding="utf-8")

    assert "_add_selector_repair_core_cli_args" not in source
    assert "_add_selector_repair_retrain_experiment_cli_args" not in source
    assert "_add_selector_repair_feature_experiment_cli_args" not in source
    assert "_add_selector_repair_label_experiment_cli_args" not in source
    assert "_add_selector_repair_retrain_control_cli_args" not in source
    assert "_add_selector_repair_maintenance_cli_args" not in source


def test_run_stock_selector_quality_repair_builds_review_report(tmp_path: Path) -> None:
    from tools.run_stock_selector_quality_repair import run_stock_selector_quality_repair

    quality_payload = {
        "canonical_horizons_days": [5, 10, 20, 60],
        "by_trader": {
            "stable": {
                "rank_ic_by_horizon": {
                    "5d": {"sample_days": 12, "rank_ic_mean": -0.01, "ic_ir": -0.1},
                    "10d": {"sample_days": 12, "rank_ic_mean": -0.02, "ic_ir": -0.2},
                    "20d": {"sample_days": 12, "rank_ic_mean": -0.05, "ic_ir": -0.4},
                    "60d": {"sample_days": 12, "rank_ic_mean": -0.03, "ic_ir": -0.3},
                },
                "topk_quality_by_horizon": {
                    "5d": {"avg_return": -0.01, "avg_max_drawdown": 0.03, "worst_max_drawdown": 0.08},
                    "10d": {"avg_return": -0.015, "avg_max_drawdown": 0.04, "worst_max_drawdown": 0.09},
                    "20d": {"avg_return": -0.02, "avg_max_drawdown": 0.05, "worst_max_drawdown": 0.10},
                    "60d": {"avg_return": -0.03, "avg_max_drawdown": 0.06, "worst_max_drawdown": 0.12},
                },
                "decile_spread_by_horizon": {
                    "5d": {"spread": -0.01},
                    "10d": {"spread": -0.02},
                    "20d": {"spread": -0.03},
                    "60d": {"spread": -0.02},
                },
            },
            "trend": {
                "rank_ic_by_horizon": {
                    "5d": {"sample_days": 12, "rank_ic_mean": 0.02, "ic_ir": 0.1},
                    "10d": {"sample_days": 12, "rank_ic_mean": 0.03, "ic_ir": 0.15},
                    "20d": {"sample_days": 12, "rank_ic_mean": 0.04, "ic_ir": 0.2},
                    "60d": {"sample_days": 12, "rank_ic_mean": 0.03, "ic_ir": 0.12},
                },
                "topk_quality_by_horizon": {
                    "5d": {"avg_return": 0.01, "avg_max_drawdown": 0.02, "worst_max_drawdown": 0.04},
                    "10d": {"avg_return": 0.015, "avg_max_drawdown": 0.03, "worst_max_drawdown": 0.05},
                    "20d": {"avg_return": 0.02, "avg_max_drawdown": 0.04, "worst_max_drawdown": 0.06},
                    "60d": {"avg_return": 0.01, "avg_max_drawdown": 0.05, "worst_max_drawdown": 0.07},
                },
                "decile_spread_by_horizon": {
                    "5d": {"spread": 0.01},
                    "10d": {"spread": 0.02},
                    "20d": {"spread": 0.03},
                    "60d": {"spread": 0.02},
                },
            },
        },
    }
    runtime_dir, model_dir = _prepare_selector_repair_runtime(
        tmp_path,
        quality_payload=quality_payload,
        factor_governance_payload={
            "status": "ok",
            "group_rollups": [
                {
                    "group_name": "fundamental_snapshot",
                    "readonly_governance_code": "degrade_watch",
                    "avg_rank_ic_mean": -0.06,
                    "avg_ic_ir": -0.7,
                    "latest_as_of_date": "2026-04-13",
                    "detail_row_count": 3,
                }
            ],
        },
        promotion_gate={
            "status": "fail",
            "reason": "candidate_worse_than_equal_weight: horizons=[20, 60]",
        },
    )
    _write_priority_rootcause_rows(
        runtime_dir,
        [
            {
                "trader_type": "explorer",
                "priority_tier": "high",
                "blocking_horizons": ["20d", "60d"],
                "weighted_top10_avg_return": -0.06,
                "reason": "explorer 同时出现在 promotion tail",
            },
            {
                "trader_type": "opportunistic",
                "priority_tier": "high",
                "blocking_horizons": ["20d", "60d"],
                "weighted_top10_avg_return": -0.02,
                "reason": "opportunistic 同时出现在 promotion tail",
            },
            {
                "trader_type": "trend",
                "priority_tier": "high",
                "blocking_horizons": ["20d", "60d"],
                "weighted_top10_avg_return": 0.04,
                "reason": "trend 同时出现在 promotion tail",
            },
        ],
    )
    _write_json(
        runtime_dir / "stock_selector_factor_matrix.json",
        {
            "current_production": {
                "feature_scope_by_trader": {
                    "stable": "shared_scope_all_traders",
                    "trend": "trend_minus_legacy_noise_keep_core_v1",
                    "opportunistic": "shared_scope_all_traders",
                    "explorer": "shared_scope_all_traders",
                }
            },
            "pending_review_experiments": [
                {
                    "run_id": "selector_quality_repair__pending_explorer",
                    "feature_scope_experiment": "fscope_e",
                    "target_traders": ["explorer"],
                }
            ],
            "experiment_records": [
                {
                    "run_id": "selector_quality_repair__adopted_trend",
                    "feature_scope_experiment": "fscope_t",
                    "target_traders": ["trend"],
                }
            ],
        },
    )

    out = run_stock_selector_quality_repair(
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
    )

    assert out["status"] == "review_required"
    assert out["decision"]["manual_review_required"] is True
    assert out["weak_traders"][0]["trader_type"] == "stable"
    assert out["group_candidates"]["risk_groups"][0]["group_name"] == "fundamental_snapshot"
    assert out["acceptance_protocol"]["version"] == "selector_money_first_v2"
    assert out["acceptance_summary"]["status"] == "weighted_money_soft_penalty"
    assert "按 trader 风格加权的 5d/10d/20d/60d 真钱层" in out["acceptance_protocol"]["summary_line"]
    assert "轻微偏弱" in out["acceptance_summary"]["summary_line"]
    assert "profitability_gate 不再一票否决" in out["acceptance_protocol"]["priority_order"][2]["note"]
    assert out["acceptance_summary"]["factor_adoption_policy_layer"]["profitability_gate_policy"] == "global_health_hint_not_per_trader_hard_block"
    stable_row = next(item for item in out["acceptance_summary"]["weighted_money_layer"]["by_trader"] if item["trader_type"] == "stable")
    assert stable_row["window_weights"]["20d"] == 0.4
    assert stable_row["pool_health_layer"]["status"] == "soft_penalty"
    final_score_layer = out["acceptance_summary"]["final_score_layer"]
    assert final_score_layer["ranking"] == ["trend", "stable"]
    assert final_score_layer["best_trader"]["trader_type"] == "trend"
    assert final_score_layer["worst_trader"]["trader_type"] == "stable"
    priority_plan = out["priority_repair_plan"]
    assert priority_plan["status"] == "ready"
    rows_by_trader = {str(item["trader_type"]): item for item in priority_plan["recommendations"]}
    assert rows_by_trader["opportunistic"]["recommendation_status"] == "ready_to_run"
    assert rows_by_trader["opportunistic"]["feature_scope_experiment"] == "fscope_o"
    assert rows_by_trader["explorer"]["recommendation_status"] == "old_pending_evidence_insufficient"
    assert rows_by_trader["explorer"]["next_action"] == "mark_old_evidence_insufficient_do_not_rerun_same_scope_without_new_hypothesis"
    assert rows_by_trader["trend"]["recommendation_status"] == "already_active_in_production"
    assert "opportunistic" in priority_plan["focus_order"]
    assert out["inputs"]["paired_control_history_keep_runs"] == 6
    assert (runtime_dir / "stock_selector_quality_repair_last.json").exists()


def test_shared_dataset_cache_root_prefers_env_override(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    repair_tool = _repair_tool()
    from tools import stock_selector_quality_repair_flow_helpers as flow_helpers

    override_root = tmp_path / "selector_quality_cache_local"
    monkeypatch.setenv("STOCK_SELECTION_SHARED_DATASET_CACHE_ROOT", str(override_root))

    out = repair_tool._paired_control_shared_dataset_cache_root()

    assert repair_tool._paired_control_shared_dataset_cache_root is flow_helpers._paired_control_shared_dataset_cache_root
    assert out == override_root


def test_resolve_paths_uses_flow_helper_and_preserves_runtime_contract(tmp_path: Path) -> None:
    repair_tool = _repair_tool()
    from tools import stock_selector_quality_repair_flow_helpers as flow_helpers

    out = repair_tool._resolve_paths(tmp_path)

    assert repair_tool._resolve_paths is flow_helpers._resolve_paths
    assert out["quality"] == tmp_path / "stock_selection_quality_last.json"
    assert out["repair_last"] == tmp_path / "stock_selector_quality_repair_last.json"
    assert out["repair_history"] == tmp_path / "stock_selector_quality_repair_history"
    assert out["recent_success_index"] == tmp_path / "stock_selector_quality_repair_recent_success_last.json"
    assert out["factor_matrix"] == tmp_path / "stock_selector_factor_matrix.json"


def test_flow_helper_config_does_not_backfill_own_helpers() -> None:
    repair_tool = _repair_tool()
    from tools import stock_selector_quality_repair_flow_helpers as flow_helpers

    original_resolve_paths = flow_helpers._resolve_paths
    original_safe_read_json = flow_helpers._safe_read_json
    original_normalize_alignment_mode = flow_helpers._normalize_alignment_mode
    fake_main = type(
        "FakeMain",
        (),
        {
            "_resolve_paths": staticmethod(lambda runtime_dir: {"wrong": runtime_dir}),
            "_safe_read_json": staticmethod(lambda path: {"wrong": str(path)}),
            "_normalize_alignment_mode": staticmethod(lambda raw: "wrong"),
        },
    )()

    try:
        flow_helpers.configure_main_module(fake_main)

        assert flow_helpers._resolve_paths is original_resolve_paths
        assert flow_helpers._safe_read_json is original_safe_read_json
        assert flow_helpers._normalize_alignment_mode is original_normalize_alignment_mode
    finally:
        flow_helpers.configure_main_module(repair_tool)


def test_build_experiment_accounting_domain_note_uses_flow_helper() -> None:
    repair_tool = _repair_tool()
    from tools import stock_selector_quality_repair_flow_helpers as flow_helpers

    assert (
        repair_tool._build_experiment_accounting_domain_note
        is flow_helpers._build_experiment_accounting_domain_note
    )
    assert repair_tool._build_experiment_accounting_domain_note(
        has_label_domain_delta=False,
        has_factor_domain_delta=False,
        label_experiment_kind="",
    )[0] == "baseline_or_replay"
    assert repair_tool._build_experiment_accounting_domain_note(
        has_label_domain_delta=True,
        has_factor_domain_delta=False,
        label_experiment_kind="formal_label_domain",
    )[0] == "label_domain"
    assert "不得直接当正式 adopt" in repair_tool._build_experiment_accounting_domain_note(
        has_label_domain_delta=True,
        has_factor_domain_delta=False,
        label_experiment_kind="research_only_trader_label_domain",
    )[1]
    assert repair_tool._build_experiment_accounting_domain_note(
        has_label_domain_delta=False,
        has_factor_domain_delta=True,
        label_experiment_kind="",
    )[0] == "factor_domain"
    assert repair_tool._build_experiment_accounting_domain_note(
        has_label_domain_delta=True,
        has_factor_domain_delta=True,
        label_experiment_kind="formal_label_domain",
    )[0] == "mixed_domain"


def test_collect_scope_delta_traders_keeps_sorted_delta_contract() -> None:
    from tools import stock_selector_quality_repair_flow_helpers as flow_helpers

    assert flow_helpers._collect_scope_delta_traders(
        {
            "trend": {"scope_id": "shared_scope"},
            "stable": {"scope_id": "stable_scope", "fit_reason": "quality repair"},
            "explorer": {"scope_id": "explorer_scope", "risk_guardrail": "tail guard"},
            "ignored": "not-a-dict",
        }
    ) == ["explorer", "stable", "trend"]


def test_normalize_experiment_accounting_payloads_keep_report_inputs() -> None:
    from tools import stock_selector_quality_repair_flow_helpers as flow_helpers

    label_payload = flow_helpers._normalize_experiment_accounting_label_payload(
        {
            "experiment_code": " research_label_v1 ",
            "experiment_kind": " research_only_trader_label_domain ",
            "experiment_note": " label note ",
            "label_spec_overrides_by_trader": {"explorer": {"label_family": "money_tail"}},
            "sample_time_decay_half_life_days": "42",
        }
    )
    feature_set_payload = flow_helpers._normalize_experiment_accounting_feature_set_payload(
        {
            "experiment_code": " feature_set_exp_v1 ",
            "feature_set_version": " candidate_v1 ",
            "experiment_note": " feature note ",
        }
    )

    assert label_payload == {
        "experiment_code": "research_label_v1",
        "experiment_kind": "research_only_trader_label_domain",
        "experiment_note": "label note",
        "label_spec_overrides_by_trader": {"explorer": {"label_family": "money_tail"}},
        "sample_time_decay_half_life_days": "42",
    }
    assert feature_set_payload == {
        "experiment_code": "feature_set_exp_v1",
        "feature_set_version": "candidate_v1",
        "experiment_note": "feature note",
    }


def test_build_experiment_accounting_label_change_item_keeps_contract() -> None:
    from tools import stock_selector_quality_repair_flow_helpers as flow_helpers

    preset = flow_helpers._build_experiment_accounting_label_change_item(
        label_experiment_code="shared_label_v1",
        label_experiment_kind="shared_label_domain",
        label_note="shared label note",
        label_overrides={"trend": {}, "stable": {}},
        sample_half_life=None,
    )
    manual = flow_helpers._build_experiment_accounting_label_change_item(
        label_experiment_code="",
        label_experiment_kind="",
        label_note="",
        label_overrides={"opportunistic": {"industry_neutral_label": True}},
        sample_half_life=20,
    )
    unchanged = flow_helpers._build_experiment_accounting_label_change_item(
        label_experiment_code="",
        label_experiment_kind="",
        label_note="",
        label_overrides={},
        sample_half_life=None,
    )

    assert preset == {
        "change_kind": "shared_label_domain",
        "change_code": "shared_label_v1",
        "change_note": "shared label note",
        "changed_traders": ["stable", "trend"],
    }
    assert manual == {
        "change_kind": "manual_label_domain_adjustment",
        "change_code": "manual_label_domain_adjustment",
        "change_note": "手工覆盖 label_family / industry_neutral_label / sample_time_decay_half_life_days",
        "changed_traders": ["opportunistic"],
    }
    assert unchanged is None


def test_build_experiment_accounting_global_factor_change_item_keeps_contract() -> None:
    from tools import stock_selector_quality_repair_flow_helpers as flow_helpers

    out = flow_helpers._build_experiment_accounting_global_factor_change_item(
        feature_groups=["legacy_group"],
        feature_names=["factor_a"],
    )

    assert out == {
        "change_kind": "global_factor_adjustment",
        "change_code": "global_factor_adjustment",
        "change_note": "全局排除部分因子组或单因子",
        "excluded_feature_groups": ["legacy_group"],
        "excluded_features": ["factor_a"],
    }
    assert (
        flow_helpers._build_experiment_accounting_global_factor_change_item(
            feature_groups=[],
            feature_names=[],
        )
        is None
    )


def test_build_experiment_accounting_scope_change_item_keeps_contract() -> None:
    from tools import stock_selector_quality_repair_flow_helpers as flow_helpers

    out = flow_helpers._build_experiment_accounting_scope_change_item(
        effective_by_trader={
            "stable": {"scope_id": "stable_scope_v1"},
            "explorer": {"scope_id": "explorer_scope_v1"},
        },
        effective_scope_delta_traders=["stable", "explorer"],
    )

    assert out == {
        "change_kind": "per_trader_scope_adjustment",
        "change_code": "per_trader_scope_adjustment",
        "change_note": "按 trader 区分输入范围",
        "changed_traders": ["stable", "explorer"],
        "scope_ids_by_trader": {"stable": "stable_scope_v1", "explorer": "explorer_scope_v1"},
    }
    assert (
        flow_helpers._build_experiment_accounting_scope_change_item(
            effective_by_trader={},
            effective_scope_delta_traders=[],
        )
        is None
    )


def test_build_experiment_accounting_feature_scope_change_item_keeps_contract() -> None:
    from tools import stock_selector_quality_repair_flow_helpers as flow_helpers

    out = flow_helpers._build_experiment_accounting_feature_scope_change_item(
        feature_scope_experiment_code="scope_preset_v1",
        feature_scope_experiment_note="scope note",
    )

    assert out == {
        "change_kind": "feature_scope_experiment_preset",
        "change_code": "scope_preset_v1",
        "change_note": "scope note",
    }
    assert (
        flow_helpers._build_experiment_accounting_feature_scope_change_item(
            feature_scope_experiment_code="",
            feature_scope_experiment_note="",
        )
        is None
    )


def test_build_experiment_accounting_feature_set_change_item_keeps_contract() -> None:
    from tools import stock_selector_quality_repair_flow_helpers as flow_helpers

    preset = flow_helpers._build_experiment_accounting_feature_set_change_item(
        feature_set_experiment_code="feature_set_exp_v1",
        feature_set_version="feature_set_candidate_v2",
        feature_set_experiment_note="feature set note",
    )
    manual = flow_helpers._build_experiment_accounting_feature_set_change_item(
        feature_set_experiment_code="",
        feature_set_version="manual_feature_set_v1",
        feature_set_experiment_note="manual feature set",
    )

    assert preset == {
        "change_kind": "candidate_feature_set_experiment",
        "change_code": "feature_set_exp_v1",
        "feature_set_version": "feature_set_candidate_v2",
        "change_note": "feature set note",
    }
    assert manual == {
        "change_kind": "candidate_feature_set_experiment",
        "change_code": "manual_feature_set_version",
        "feature_set_version": "manual_feature_set_v1",
        "change_note": "manual feature set",
    }
    assert (
        flow_helpers._build_experiment_accounting_feature_set_change_item(
            feature_set_experiment_code="",
            feature_set_version="",
            feature_set_experiment_note="",
        )
        is None
    )


def test_build_experiment_accounting_change_items_uses_flow_helper_and_preserves_payload() -> None:
    repair_tool = _repair_tool()
    from tools import stock_selector_quality_repair_flow_helpers as flow_helpers

    assert (
        repair_tool._build_experiment_accounting_change_items
        is flow_helpers._build_experiment_accounting_change_items
    )

    out = repair_tool._build_experiment_accounting_change_items(
        label_experiment_code="shared_label_v1",
        label_experiment_kind="shared_label_domain",
        label_note="shared label note",
        label_overrides={"trend": {"label_family": "money"}, "stable": {"label_family": "quality"}},
        sample_half_life=None,
        feature_groups=["legacy_group"],
        feature_names=["factor_a"],
        effective_by_trader={
            "stable": {"scope_id": "stable_scope_v1"},
            "explorer": {"scope_id": "explorer_scope_v1"},
        },
        effective_scope_delta_traders=["stable", "explorer"],
        feature_scope_experiment_code="scope_preset_v1",
        feature_scope_experiment_note="scope note",
        feature_set_experiment_code="feature_set_exp_v1",
        feature_set_version="feature_set_candidate_v2",
        feature_set_experiment_note="feature set note",
    )

    assert out == [
        {
            "change_kind": "shared_label_domain",
            "change_code": "shared_label_v1",
            "change_note": "shared label note",
            "changed_traders": ["stable", "trend"],
        },
        {
            "change_kind": "global_factor_adjustment",
            "change_code": "global_factor_adjustment",
            "change_note": "全局排除部分因子组或单因子",
            "excluded_feature_groups": ["legacy_group"],
            "excluded_features": ["factor_a"],
        },
        {
            "change_kind": "per_trader_scope_adjustment",
            "change_code": "per_trader_scope_adjustment",
            "change_note": "按 trader 区分输入范围",
            "changed_traders": ["stable", "explorer"],
            "scope_ids_by_trader": {"stable": "stable_scope_v1", "explorer": "explorer_scope_v1"},
        },
        {
            "change_kind": "feature_scope_experiment_preset",
            "change_code": "scope_preset_v1",
            "change_note": "scope note",
        },
        {
            "change_kind": "candidate_feature_set_experiment",
            "change_code": "feature_set_exp_v1",
            "feature_set_version": "feature_set_candidate_v2",
            "change_note": "feature set note",
        },
    ]

    manual_out = repair_tool._build_experiment_accounting_change_items(
        label_experiment_code="",
        label_experiment_kind="",
        label_note="",
        label_overrides={"opportunistic": {"industry_neutral_label": True}},
        sample_half_life=20,
        feature_groups=[],
        feature_names=[],
        effective_by_trader={},
        effective_scope_delta_traders=[],
        feature_scope_experiment_code="",
        feature_scope_experiment_note="",
        feature_set_experiment_code="",
        feature_set_version="manual_feature_set_v1",
        feature_set_experiment_note="manual feature set",
    )

    assert manual_out == [
        {
            "change_kind": "manual_label_domain_adjustment",
            "change_code": "manual_label_domain_adjustment",
            "change_note": "手工覆盖 label_family / industry_neutral_label / sample_time_decay_half_life_days",
            "changed_traders": ["opportunistic"],
        },
        {
            "change_kind": "candidate_feature_set_experiment",
            "change_code": "manual_feature_set_version",
            "feature_set_version": "manual_feature_set_v1",
            "change_note": "manual feature set",
        },
    ]


def test_build_experiment_accounting_uses_flow_helper_and_preserves_payload() -> None:
    repair_tool = _repair_tool()
    from tools import stock_selector_quality_repair_flow_helpers as flow_helpers

    assert repair_tool._build_experiment_accounting is flow_helpers._build_experiment_accounting

    out = repair_tool._build_experiment_accounting(
        resolved_label_domain={
            "experiment_code": "research_label_v1",
            "experiment_kind": "research_only_trader_label_domain",
            "experiment_note": "research label note",
            "sample_time_decay_half_life_days": "42",
            "label_spec_overrides_by_trader": {"explorer": {"label_family": "money_tail"}},
        },
        resolved_feature_scope_experiment={
            "experiment_code": "scope_repair_v1",
            "experiment_note": "scope repair note",
        },
        resolved_feature_set_experiment={
            "experiment_code": "feature_set_exp_v1",
            "feature_set_version": "feature_set_candidate_v1",
            "experiment_note": "feature set note",
        },
        retrain_exclude_feature_groups=["legacy_noise"],
        retrain_exclude_features=["factor_x"],
        merged_feature_scope_spec={
            "by_trader": {
                "stable": {
                    "scope_id": "stable_raw_scope_v1",
                    "fit_reason": "稳健质量持有",
                    "expected_money_improvement": "20d/60d top10 avg_return",
                    "risk_guardrail": "避免过度保守",
                },
                "trend": {"scope_id": "shared_scope_all_traders"},
            }
        },
        effective_feature_scope_spec={
            "by_trader": {
                "stable": {"scope_id": "stable_effective_scope_v1"},
                "trend": {"scope_id": "shared_scope_all_traders"},
            }
        },
    )

    assert out["experiment_domain"] == "mixed_domain"
    assert out["has_label_domain_delta"] is True
    assert out["has_factor_domain_delta"] is True
    assert out["label_domain_experiment"] == "research_label_v1"
    assert out["label_domain_experiment_kind"] == "research_only_trader_label_domain"
    assert out["research_only_label_domain_experiment"] == "research_label_v1"
    assert out["evidence_strength"] == "research_only"
    assert out["feature_scope_experiment"] == "scope_repair_v1"
    assert out["feature_set_experiment"] == "feature_set_exp_v1"
    assert out["feature_set_version"] == "feature_set_candidate_v1"
    assert out["sample_time_decay_half_life_days"] == 42
    assert out["label_override_traders"] == ["explorer"]
    assert out["feature_delta_summary"] == {
        "excluded_feature_groups": ["legacy_noise"],
        "excluded_features": ["factor_x"],
        "raw_scope_delta_traders": ["stable"],
        "effective_scope_delta_traders": ["stable"],
    }
    assert out["feature_scope_hypothesis_by_trader"]["stable"] == {
        "scope_id": "stable_effective_scope_v1",
        "fit_reason": "稳健质量持有",
        "expected_money_improvement": "20d/60d top10 avg_return",
        "risk_guardrail": "避免过度保守",
    }
    assert [item["change_kind"] for item in out["change_items"]] == [
        "research_only_trader_label_domain",
        "global_factor_adjustment",
        "per_trader_scope_adjustment",
        "feature_scope_experiment_preset",
        "candidate_feature_set_experiment",
    ]
    assert out["change_items"][2]["scope_ids_by_trader"] == {"stable": "stable_effective_scope_v1"}


def test_selector_quality_repair_report_path_and_retrain_fields_keep_contract(tmp_path: Path) -> None:
    from tools import stock_selector_quality_repair_flow_helpers as flow_helpers

    path_fields = flow_helpers._build_selector_quality_repair_report_path_fields(
        runtime_dir=tmp_path / "runtime",
        model_dir=tmp_path / "models",
        as_of_date="2026-06-19",
        trader_types=["stable", "trend"],
        paths={
            "quality": tmp_path / "quality.json",
            "weekly_rollup": tmp_path / "weekly.json",
            "factor_governance": tmp_path / "factor.json",
            "promotion_evidence": tmp_path / "promotion.json",
        },
        manifest_path=tmp_path / "manifest.json",
    )
    retrain_fields = flow_helpers._build_selector_quality_repair_report_retrain_fields(
        retrain_exclude_feature_groups=["legacy_group"],
        retrain_exclude_features=["factor_a"],
        retrain_context_parts={
            "resolved_label_domain": {
                "experiment_code": "shared_label_v1",
                "experiment_kind": "shared_label_domain",
                "experiment_note": "label note",
                "allow_experimental_research_label_families": True,
                "sample_time_decay_half_life_days": "42",
                "label_spec_overrides_by_trader": {"stable": {"label_family": "money"}},
            },
            "resolved_feature_set_experiment": {
                "experiment_code": "feature_set_exp_v1",
                "feature_set_version": "feature_set_v2",
                "experiment_note": "feature set note",
            },
            "resolved_feature_scope_experiment": {
                "experiment_code": "scope_exp_v1",
                "experiment_note": "scope note",
            },
            "merged_feature_scope_spec": {"by_trader": {"stable": {"scope_id": "raw_scope"}}},
            "effective_feature_scope_spec": {"by_trader": {"stable": {"scope_id": "effective_scope"}}},
            "resolved_paired_control_role": "shared_domain_delta",
        },
        retrain_new_feature_coverage_gate_mode="repair_strict",
        retrain_max_date_yyyymmdd="20260619",
        paired_control_history_keep_runs=5,
        retrain_paired_control_run_id="paired_run_1",
    )

    assert path_fields["as_of_date"] == "2026-06-19"
    assert path_fields["trader_types"] == ["stable", "trend"]
    assert path_fields["quality_path"].endswith("quality.json")
    assert path_fields["manifest_path"].endswith("manifest.json")
    assert retrain_fields["retrain_exclude_feature_groups"] == ["legacy_group"]
    assert retrain_fields["retrain_exclude_features"] == ["factor_a"]
    assert retrain_fields["retrain_feature_scope_experiment"] == "scope_exp_v1"
    assert retrain_fields["retrain_feature_set_experiment"] == "feature_set_exp_v1"
    assert retrain_fields["retrain_feature_set_version"] == "feature_set_v2"
    assert retrain_fields["retrain_shared_label_domain_experiment"] == "shared_label_v1"
    assert retrain_fields["retrain_trader_label_domain_experiment"] == ""
    assert retrain_fields["retrain_allow_experimental_research_label_families"] is True
    assert retrain_fields["retrain_sample_time_decay_half_life_days"] == 42
    assert retrain_fields["retrain_paired_control_run_id"] == "paired_run_1"
    assert retrain_fields["retrain_paired_control_role"] == "shared_domain_delta"
    assert retrain_fields["retrain_new_feature_coverage_gate_mode"] == "repair_strict"
    assert retrain_fields["paired_control_history_keep_runs"] == 5


def test_selector_quality_repair_acceptance_evidence_paths_do_not_reuse_manifest_history(
    tmp_path: Path,
) -> None:
    from tools import stock_selector_quality_repair_flow_helpers as flow_helpers

    manifest_path = tmp_path / "manifest.json"
    _write_json(
        manifest_path,
        {
            "stock_selection_quality_snapshot_path": "manifest_snapshot.json",
            "stock_selection_quality_frozen_snapshot_path": "manifest_frozen.json",
            "stock_selection_quality_history_path": "manifest_history.json",
        },
    )
    refresh_result = {
        "stock_selection_quality_snapshot_path": "refresh_snapshot.json",
        "stock_selection_quality_history_path": "refresh_history.json",
    }
    retrain_result = {
        "stock_selection_quality_snapshot_path": "retrain_snapshot.json",
        "stock_selection_quality_history_path": "retrain_history.json",
    }

    facts_only = flow_helpers._resolve_selector_quality_repair_acceptance_evidence_paths(
        manifest_path=manifest_path,
        refresh_result=refresh_result,
        retrain_result={},
        run_retrain=False,
    )
    retrained = flow_helpers._resolve_selector_quality_repair_acceptance_evidence_paths(
        manifest_path=manifest_path,
        refresh_result=refresh_result,
        retrain_result=retrain_result,
        run_retrain=True,
    )
    no_manifest_history = flow_helpers._resolve_selector_quality_repair_acceptance_evidence_paths(
        manifest_path=None,
        refresh_result=refresh_result,
        retrain_result={},
        run_retrain=False,
    )

    assert facts_only == {
        "stock_selection_quality_snapshot_path": "refresh_snapshot.json",
        "stock_selection_quality_frozen_snapshot_path": "refresh_history.json",
        "stock_selection_quality_history_path": "refresh_history.json",
    }
    assert retrained == {
        "stock_selection_quality_snapshot_path": "retrain_snapshot.json",
        "stock_selection_quality_frozen_snapshot_path": "retrain_history.json",
        "stock_selection_quality_history_path": "retrain_history.json",
    }
    assert no_manifest_history == {
        "stock_selection_quality_snapshot_path": "refresh_snapshot.json",
        "stock_selection_quality_frozen_snapshot_path": "refresh_history.json",
        "stock_selection_quality_history_path": "refresh_history.json",
    }


def test_selector_quality_repair_report_core_and_delivery_fields_keep_contract(monkeypatch: MonkeyPatch) -> None:
    from tools import stock_selector_quality_repair_flow_helpers as flow_helpers

    monkeypatch.setattr(flow_helpers, "_utc_now_iso", lambda: "2026-06-20T03:14:00Z")
    decision_context = {
        "intervention_summary": {"status": "review_required"},
        "decision": {"status": "review_required"},
        "reference_classification": {"kind": "paired_control"},
        "experiment_accounting": {"experiment_domain": "mixed_domain"},
        "priority_repair_plan": {"status": "ready"},
        "paired_control_plan": {"role": "shared_domain_delta"},
    }
    adopt_section = {
        "adopt_readiness": {"status": "blocked"},
        "acceptance_summary": {"status": "watch"},
        "quality_evidence_paths": {
            "stock_selection_quality_snapshot_path": "snapshot.json",
            "stock_selection_quality_frozen_snapshot_path": "frozen.json",
            "stock_selection_quality_history_path": "history.json",
        },
    }

    core = flow_helpers._build_selector_quality_repair_report_core_fields(
        run_id="run_1",
        run_retrain=False,
        auto_adopt=False,
        report_inputs={"as_of_date": "2026-06-19"},
        decision_context=decision_context,
        adopt_section=adopt_section,
        profitability_gate={"status": "fail"},
        weekly_rollup_payload={"status": "ok"},
        factor_governance_payload={"status": "watch"},
    )
    delivery = flow_helpers._build_selector_quality_repair_report_delivery_fields(
        weak_traders=[{"trader_type": "stable"}],
        global_group_candidates={"g": []},
        training_group_candidates={"t": []},
        group_candidates={"c": []},
        decision_context=decision_context,
        refresh_result={"success": True},
        retrain_result=None,
        adopt_result=None,
    )

    assert core["run_id"] == "run_1"
    assert core["generated_at"] == "2026-06-20T03:14:00Z"
    assert core["facts_only"] is True
    assert core["status"] == "review_required"
    assert core["inputs"] == {"as_of_date": "2026-06-19"}
    assert core["decision"] == {"status": "review_required"}
    assert core["reference_classification"] == {"kind": "paired_control"}
    assert core["experiment_accounting"] == {"experiment_domain": "mixed_domain"}
    assert core["adopt_readiness"] == {"status": "blocked"}
    assert core["acceptance_summary"] == {"status": "watch"}
    assert core["stock_selection_quality_history_path"] == "history.json"
    assert core["weekly_rollup_status"] == "ok"
    assert core["factor_governance_status"] == "watch"
    assert delivery == {
        "weak_traders": [{"trader_type": "stable"}],
        "global_group_candidates": {"g": []},
        "training_group_candidates": {"t": []},
        "group_candidates": {"c": []},
        "intervention_summary": {"status": "review_required"},
        "refresh_training_manifest_snapshot_result": {"success": True},
        "retrain_result": None,
        "adopt_result": None,
    }


def test_build_feature_scope_hypothesis_uses_flow_helper_and_preserves_payload() -> None:
    repair_tool = _repair_tool()
    from tools import stock_selector_quality_repair_flow_helpers as flow_helpers

    out = repair_tool._build_feature_scope_hypothesis_by_trader(
        raw_by_trader={
            "stable": {
                "scope_id": "raw_scope",
                "fit_reason": "稳健质量持有",
                "expected_money_improvement": "20d/60d top10 avg_return",
                "risk_guardrail": "避免过度保守",
            },
            "trend": {"scope_id": "trend_raw"},
        },
        effective_by_trader={"stable": {"scope_id": "effective_scope"}},
        effective_scope_delta_traders=["stable", "trend"],
    )

    assert (
        repair_tool._build_feature_scope_hypothesis_by_trader
        is flow_helpers._build_feature_scope_hypothesis_by_trader
    )
    assert out["stable"] == {
        "scope_id": "effective_scope",
        "fit_reason": "稳健质量持有",
        "expected_money_improvement": "20d/60d top10 avg_return",
        "risk_guardrail": "避免过度保守",
    }
    assert out["trend"]["scope_id"] == "trend_raw"


def test_build_shared_dataset_cache_dir_candidates_skips_kept_run_ids(tmp_path: Path) -> None:
    repair_tool = _repair_tool()
    from tools import stock_selector_quality_repair_flow_helpers as flow_helpers

    assert repair_tool._safe_path_segment is flow_helpers._safe_path_segment
    assert (
        repair_tool._build_shared_dataset_cache_dir_candidates
        is flow_helpers._build_shared_dataset_cache_dir_candidates
    )

    cache_root = tmp_path / "shared_dataset_build_cache"
    out = repair_tool._build_shared_dataset_cache_dir_candidates(
        shared_dataset_cache_root=cache_root,
        pruned_run_ids=["pair_demo_00", "pair_demo_01", "pair_demo_00", ""],
        kept_run_id_set={"pair_demo_01"},
    )

    assert [item.as_posix() for item in out] == [
        (cache_root / repair_tool._safe_path_segment("pair_demo_00")).as_posix()
    ]


def test_prune_paired_control_history_uses_flow_helper_and_preserves_retention(
    tmp_path: Path,
    monkeypatch: MonkeyPatch,
) -> None:
    repair_tool = _repair_tool()
    from tools import stock_selector_quality_repair_flow_helpers as flow_helpers
    from tools.stock_selector_quality_repair_presets import PAIRED_CONTROL_BASELINE_ROLE

    runtime_dir = tmp_path / "runtime_data"
    history_dir = runtime_dir / "selector_quality_repair_history"
    snapshot_dir = runtime_dir / "stock_selection_quality_history"
    cache_root = tmp_path / "shared_dataset_cache"
    history_dir.mkdir(parents=True)
    snapshot_dir.mkdir(parents=True)
    cache_root.mkdir(parents=True)
    monkeypatch.setenv("STOCK_SELECTION_SHARED_DATASET_CACHE_ROOT", cache_root.as_posix())

    kept_snapshot = snapshot_dir / "kept.json"
    pruned_snapshot = snapshot_dir / "pruned.json"
    kept_snapshot.write_text("{}", encoding="utf-8")
    pruned_snapshot.write_text("{}", encoding="utf-8")

    kept_cache_dir = cache_root / repair_tool._safe_path_segment("pair_keep")
    pruned_cache_dir = cache_root / repair_tool._safe_path_segment("pair_prune")
    kept_cache_dir.mkdir()
    pruned_cache_dir.mkdir()

    kept_history = history_dir / "kept.json"
    pruned_history = history_dir / "pruned.json"
    _write_json(
        kept_history,
        {
            "inputs": {
                "retrain_paired_control_run_id": "pair_keep",
                "retrain_paired_control_role": PAIRED_CONTROL_BASELINE_ROLE,
            },
            "retrain_result": {
                "stock_selection_quality_frozen_snapshot_path": kept_snapshot.relative_to(tmp_path).as_posix(),
            },
        },
    )
    _write_json(
        pruned_history,
        {
            "inputs": {
                "retrain_paired_control_run_id": "pair_prune",
                "retrain_paired_control_role": PAIRED_CONTROL_BASELINE_ROLE,
            },
            "retrain_result": {
                "stock_selection_quality_frozen_snapshot_path": pruned_snapshot.relative_to(tmp_path).as_posix(),
            },
        },
    )
    os.utime(pruned_history, (1000, 1000))
    os.utime(kept_history, (2000, 2000))

    assert repair_tool._prune_unreferenced_frozen_snapshots is (
        flow_helpers._prune_unreferenced_frozen_snapshots
    )
    assert repair_tool._prune_shared_dataset_cache_dirs_for_runs is (
        flow_helpers._prune_shared_dataset_cache_dirs_for_runs
    )
    assert repair_tool._prune_paired_control_history is flow_helpers._prune_paired_control_history

    out = repair_tool._prune_paired_control_history(
        runtime_dir=runtime_dir,
        repair_history_dir=history_dir,
        current_report={},
        keep_run_count=1,
    )

    assert out["enabled"] is True
    assert out["kept_paired_control_run_ids"] == ["pair_keep"]
    assert out["pruned_history_files"] == [pruned_history.as_posix()]
    assert out["pruned_frozen_snapshot_paths"] == [pruned_snapshot.as_posix()]
    assert out["pruned_shared_dataset_cache_dirs"] == [pruned_cache_dir.as_posix()]
    assert kept_history.exists()
    assert kept_snapshot.exists()
    assert kept_cache_dir.exists()
    assert not pruned_history.exists()
    assert not pruned_snapshot.exists()
    assert not pruned_cache_dir.exists()


def test_split_csv_uses_flow_helper_and_preserves_cli_defaults() -> None:
    repair_tool = _repair_tool()
    from tools import stock_selector_quality_repair_flow_helpers as flow_helpers

    assert repair_tool._split_csv is flow_helpers._split_csv
    assert repair_tool._split_csv("") == ["stable", "trend", "opportunistic", "explorer"]
    assert repair_tool._split_csv(" Stable, TREND ,, explorer ") == ["stable", "trend", "explorer"]
    assert repair_tool._split_csv("", default=()) == []


def test_json_io_helpers_use_flow_helper_and_preserve_shell_semantics(tmp_path: Path) -> None:
    repair_tool = _repair_tool()
    from tools import stock_selector_quality_repair_flow_helpers as flow_helpers

    out_path = tmp_path / "nested" / "payload.json"

    assert repair_tool._utc_now_iso is flow_helpers._utc_now_iso
    assert repair_tool._safe_read_json is flow_helpers._safe_read_json
    assert repair_tool._safe_write_json is flow_helpers._safe_write_json
    assert repair_tool._safe_read_json(tmp_path / "missing.json") is None

    repair_tool._safe_write_json(out_path, {"ok": True})

    assert json.loads(out_path.read_text(encoding="utf-8")) == {"ok": True}
    assert repair_tool._safe_read_json(out_path) == {"ok": True}


def test_paired_control_report_extractors_use_flow_helper_and_preserve_payload() -> None:
    repair_tool = _repair_tool()
    from tools import stock_selector_quality_repair_flow_helpers as flow_helpers, stock_selector_quality_repair_paired_scope_helpers as scope_helpers

    report = {
        "inputs": {
            "retrain_paired_control_run_id": "pair_from_inputs",
            "retrain_paired_control_role": "baseline_from_inputs",
        },
        "refresh_training_manifest_snapshot_result": {
            "stock_selection_quality_history_path": "runtime_data/snapshots/refresh.json",
        },
        "retrain_result": {
            "paired_control_run_id": "pair_from_retrain",
            "paired_control_role": "candidate_from_retrain",
            "stock_selection_quality_frozen_snapshot_path": "runtime_data/snapshots/retrain.json",
            "stock_selection_quality_history_path": "runtime_data/snapshots/retrain.json",
        },
    }

    assert repair_tool._extract_paired_control_identity is flow_helpers._extract_paired_control_identity
    assert flow_helpers._extract_paired_control_identity is scope_helpers._extract_paired_control_identity
    assert (
        repair_tool._collect_report_frozen_snapshot_paths
        is flow_helpers._collect_report_frozen_snapshot_paths
    )
    assert (
        flow_helpers._collect_report_frozen_snapshot_paths
        is scope_helpers._collect_report_frozen_snapshot_paths
    )
    assert repair_tool._extract_paired_control_identity(report) == (
        "pair_from_retrain",
        "candidate_from_retrain",
    )
    assert repair_tool._extract_paired_control_identity({"inputs": report["inputs"]}) == (
        "pair_from_inputs",
        "baseline_from_inputs",
    )
    assert repair_tool._collect_report_frozen_snapshot_paths(report) == [
        "runtime_data/snapshots/refresh.json",
        "runtime_data/snapshots/retrain.json",
    ]
    assert repair_tool._collect_report_frozen_snapshot_paths(None) == []


def test_priority_repair_label_context_uses_priority_helper_and_preserves_status_mapping() -> None:
    repair_tool = _repair_tool()
    from tools import stock_selector_quality_repair_priority_plan_helpers as priority_helpers

    assert repair_tool._priority_repair_delta_status is priority_helpers._priority_repair_delta_status
    assert repair_tool._build_priority_repair_label_context is priority_helpers._build_priority_repair_label_context
    assert [repair_tool._priority_repair_delta_status(value) for value in (None, -0.1, 0.0, 0.1)] == [
        "missing",
        "negative",
        "flat",
        "positive",
    ]

    out = repair_tool._build_priority_repair_label_context(
        trader_type="opportunistic",
        current_label_versions={"opportunistic": "selector_opportunistic_style_horizon_weighting_v1__money_tail"},
    )

    assert out["priority_label_preset_code"] == "selector_opportunistic_style_horizon_weighting_v1"
    assert out["priority_label_family"] == "opportunistic_style_horizon_weighting_v1"
    assert out["active_label_match"] is True


def test_priority_repair_quality_payload_loader_uses_priority_helper_and_preserves_fallbacks(
    tmp_path: Path,
) -> None:
    repair_tool = _repair_tool()
    from tools import stock_selector_quality_repair_priority_plan_helpers as priority_helpers

    runtime_dir = tmp_path / "runtime_data"
    quality_path = runtime_dir / "stock_selection_quality_history" / "demo.json"
    quality_path.parent.mkdir(parents=True)
    _write_json(quality_path, {"by_trader": {"stable": {"weighted_top10_avg_return": 0.03}}})

    assert (
        repair_tool._load_priority_repair_record_quality_payload
        is priority_helpers._load_priority_repair_record_quality_payload
    )
    assert repair_tool._load_priority_repair_record_quality_payload(
        runtime_dir=runtime_dir,
        record={"stock_selection_quality_history_path": quality_path.relative_to(runtime_dir.parent).as_posix()},
    ) == {"by_trader": {"stable": {"weighted_top10_avg_return": 0.03}}}
    assert (
        repair_tool._load_priority_repair_record_quality_payload(
            runtime_dir=runtime_dir,
            record={"stock_selection_quality_history_path": "missing.json"},
        )
        == {}
    )
    assert repair_tool._load_priority_repair_record_quality_payload(runtime_dir=runtime_dir, record={}) == {}


def test_priority_repair_paired_delta_summary_uses_priority_helper_and_preserves_payload(
    tmp_path: Path,
) -> None:
    repair_tool = _repair_tool()
    from tools import stock_selector_quality_repair_priority_plan_helpers as priority_helpers

    runtime_dir = tmp_path / "runtime_data"
    baseline_path = _write_quality_history(
        runtime_dir,
        "baseline.json",
        trader_type="explorer",
        returns={"5d": 0.01, "10d": 0.01, "20d": 0.01, "60d": 0.01},
    )
    candidate_path = _write_quality_history(
        runtime_dir,
        "candidate.json",
        trader_type="explorer",
        returns={"5d": 0.02, "10d": 0.02, "20d": 0.02, "60d": 0.02},
    )
    baseline_record = _paired_quality_record(
        run_id="baseline_run",
        paired_control_run_id="pair_delta",
        paired_control_role="baseline_shared",
        quality_history_path=baseline_path,
        trader_type="explorer",
        weighted_total_score=0.10,
    )
    candidate_record = _paired_quality_record(
        run_id="candidate_run",
        paired_control_run_id="pair_delta",
        paired_control_role="explorer_only_delta",
        quality_history_path=candidate_path,
        trader_type="explorer",
        feature_scope_experiment="fscope_e",
        generated_at="2026-06-20T00:00:00+00:00",
        weighted_total_score=0.12,
        record_status="tested_success_pending_review",
        reference_kind="paired_control_candidate",
        can_support_formal_adopt=True,
    )

    assert (
        repair_tool._build_priority_repair_paired_delta_summary
        is priority_helpers._build_priority_repair_paired_delta_summary
    )
    out = repair_tool._build_priority_repair_paired_delta_summary(
        runtime_dir=runtime_dir,
        candidate_record=candidate_record,
        trader_type="explorer",
        experiment_rows=[baseline_record, candidate_record],
    )

    assert out["status"] == "positive"
    assert out["paired_control_run_id"] == "pair_delta"
    assert out["baseline_run_id"] == "baseline_run"
    assert out["candidate_run_id"] == "candidate_run"
    assert out["delta_weighted_top10_avg_return"] > 0.0
    assert out["delta_weighted_total_score"] > 0.0
    assert out["top10_delta_materiality"] == "material_positive"
    assert out["total_score_delta_materiality"] == "material_positive"
    assert out["candidate_can_support_formal_adopt"] is True
    assert out["candidate_feature_scope_experiment"] == "fscope_e"


def test_priority_repair_review_context_uses_priority_helper_and_preserves_readout(
    tmp_path: Path,
) -> None:
    repair_tool = _repair_tool()
    from tools import stock_selector_quality_repair_priority_plan_helpers as priority_helpers

    runtime_dir = tmp_path / "runtime_data"
    baseline_path = _write_quality_history(
        runtime_dir,
        "baseline_review.json",
        trader_type="explorer",
        returns={"5d": 0.01, "10d": 0.01, "20d": 0.01, "60d": 0.01},
    )
    candidate_path = _write_quality_history(
        runtime_dir,
        "candidate_review.json",
        trader_type="explorer",
        returns={"5d": 0.02, "10d": 0.02, "20d": 0.02, "60d": 0.02},
    )
    baseline_record = _paired_quality_record(
        run_id="baseline_review",
        paired_control_run_id="pair_review",
        paired_control_role="baseline_shared",
        quality_history_path=baseline_path,
        trader_type="explorer",
        weighted_total_score=0.10,
    )
    candidate_record = _paired_quality_record(
        run_id="candidate_review",
        paired_control_run_id="pair_review",
        paired_control_role="explorer_only_delta",
        quality_history_path=candidate_path,
        trader_type="explorer",
        feature_scope_experiment="fscope_e",
        generated_at="2026-06-20T00:00:00+00:00",
        weighted_total_score=0.12,
        record_status="tested_success_pending_review",
    )

    assert repair_tool._build_priority_repair_review_context is priority_helpers._build_priority_repair_review_context
    out = repair_tool._build_priority_repair_review_context(
        trader_type="explorer",
        preset_code="fscope_e",
        research_label_preset_code="",
        priority_label_preset_code="",
        pending_rows=[candidate_record],
        experiment_rows=[baseline_record, candidate_record],
        runtime_dir=runtime_dir,
    )

    assert out["matching_pending"] == [candidate_record]
    assert out["matching_history"] == [candidate_record]
    assert out["matching_review_records"] == [candidate_record]
    assert out["paired_delta_summaries"][0]["candidate_run_id"] == "candidate_review"
    assert out["latest_scope_summary"]["candidate_feature_scope_experiment"] == "fscope_e"
    assert out["review_state"]["positive_pending"][0]["candidate_run_id"] == "candidate_review"


def test_load_json_text_or_path_uses_flow_helper_and_preserves_cli_semantics(tmp_path: Path) -> None:
    repair_tool = _repair_tool()
    from tools import stock_selector_quality_repair_flow_helpers as flow_helpers

    json_path = tmp_path / "scope.json"
    json_path.write_text('{"stable": {"scope_id": "formal_current"}}', encoding="utf-8")

    assert repair_tool._load_json_text_or_path is flow_helpers._load_json_text_or_path
    assert repair_tool._load_json_text_or_path('{"trend": {"scope_id": "research"}}') == {
        "trend": {"scope_id": "research"}
    }
    assert repair_tool._load_json_text_or_path(json_path.as_posix()) == {
        "stable": {"scope_id": "formal_current"}
    }
    assert repair_tool._load_json_text_or_path("") is None
    assert repair_tool._load_json_text_or_path("[1, 2, 3]") is None
    assert repair_tool._load_json_text_or_path("{bad-json") is None


def test_build_selector_repair_cli_kwargs_uses_flow_helper_and_preserves_cli_mapping(
    tmp_path: Path,
) -> None:
    repair_tool = _repair_tool()
    from tools import stock_selector_quality_repair_flow_helpers as flow_helpers

    manifest_path = tmp_path / "manifest.json"
    scope_path = tmp_path / "scope.json"
    scope_path.write_text('{"stable": {"scope_id": "formal_current"}}', encoding="utf-8")
    args = argparse.Namespace(
        trader_types="stable, trend",
        refresh_training_manifest_snapshot=True,
        run_retrain=True,
        auto_adopt=False,
        env_tag="global",
        note="manual_review",
        history_only=True,
        retrain_exclude_feature_groups="technical,market",
        retrain_exclude_features="turnover_5d",
        retrain_feature_scope_by_trader_json=scope_path.as_posix(),
        retrain_feature_scope_experiment="scope_exp",
        retrain_feature_set_experiment="feature_set_exp",
        retrain_feature_set_version="feature_set_v1",
        retrain_label_spec_overrides_by_trader_json='{"trend": {"label": "x"}}',
        retrain_shared_label_domain_experiment="shared_label_exp",
        retrain_trader_label_domain_experiment="trader_label_exp",
        retrain_research_trader_label_domain_experiment="research_label_exp",
        retrain_sample_time_decay_half_life_days=45,
        retrain_paired_control_run_id="pair_1",
        retrain_paired_control_role="baseline_shared",
        retrain_new_feature_coverage_gate_mode="strict",
        retrain_max_date_yyyymmdd="20260619",
        paired_control_history_keep_runs=0,
        alignment_mode="formal-current",
        request_source="cli",
    )

    assert repair_tool._build_selector_repair_cli_kwargs is flow_helpers._build_selector_repair_cli_kwargs
    out = repair_tool._build_selector_repair_cli_kwargs(
        args=args,
        runtime_dir=tmp_path / "runtime_data",
        model_dir=tmp_path / "models",
        as_of_date="2026-06-20",
        manifest_path=manifest_path,
        default_paired_control_history_keep_runs=6,
    )

    assert out["runtime_dir"] == tmp_path / "runtime_data"
    assert out["model_dir"] == tmp_path / "models"
    assert out["as_of_date"] == "2026-06-20"
    assert out["trader_types"] == ["stable", "trend"]
    assert out["refresh_training_manifest_snapshot"] is True
    assert out["manifest_path"] == manifest_path
    assert out["run_retrain"] is True
    assert out["auto_adopt"] is False
    assert out["env_tag"] == "global"
    assert out["note"] == "manual_review"
    assert out["write"] is False
    assert out["retrain_exclude_feature_groups"] == ["technical", "market"]
    assert out["retrain_exclude_features"] == ["turnover_5d"]
    assert out["retrain_feature_scope_spec_by_trader"] == {"stable": {"scope_id": "formal_current"}}
    assert out["retrain_feature_scope_experiment"] == "scope_exp"
    assert out["retrain_feature_set_experiment"] == "feature_set_exp"
    assert out["retrain_feature_set_version"] == "feature_set_v1"
    assert out["retrain_label_spec_overrides_by_trader"] == {"trend": {"label": "x"}}
    assert out["retrain_sample_time_decay_half_life_days"] == 45
    assert out["retrain_paired_control_run_id"] == "pair_1"
    assert out["retrain_paired_control_role"] == "baseline_shared"
    assert out["retrain_new_feature_coverage_gate_mode"] == "strict"
    assert out["retrain_max_date_yyyymmdd"] == "20260619"
    assert out["paired_control_history_keep_runs"] == 6
    assert out["alignment_mode"] == "formal-current"
    assert out["request_source"] == "cli"


def test_build_parser_uses_flow_helper_and_preserves_core_cli_defaults() -> None:
    repair_tool = _repair_tool()
    from tools import stock_selector_quality_repair_flow_helpers as flow_helpers

    assert repair_tool._build_parser is flow_helpers._build_parser

    defaults = repair_tool._build_parser().parse_args([])
    assert defaults.trader_types == "stable,trend,opportunistic,explorer"
    assert defaults.alignment_mode == "formal-current"
    assert defaults.paired_control_history_keep_runs == repair_tool.DEFAULT_PAIRED_CONTROL_HISTORY_KEEP_RUNS
    assert defaults.history_only is False

    parsed = repair_tool._build_parser().parse_args(
        [
            "--trader-types",
            "stable,trend",
            "--alignment-mode",
            "research-compare",
            "--run-retrain",
            "--history-only",
            "--paired-control-history-keep-runs",
            "3",
        ]
    )
    assert parsed.trader_types == "stable,trend"
    assert parsed.alignment_mode == "research-compare"
    assert parsed.run_retrain is True
    assert parsed.history_only is True
    assert parsed.paired_control_history_keep_runs == 3


def test_resolve_latest_manifest_path_uses_flow_helper_and_prefers_newest_mtime(tmp_path: Path) -> None:
    repair_tool = _repair_tool()
    from tools import stock_selector_quality_repair_flow_helpers as flow_helpers

    manifest_dir = tmp_path / "stock_selection_lgbm_ranker"
    manifest_dir.mkdir()
    old_manifest = manifest_dir / "2026-01-01_lgbm_ranker_manifest__old.json"
    new_manifest = manifest_dir / "2026-01-02_lgbm_ranker_manifest__new.json"
    ignored = manifest_dir / "2026-01-03_other_manifest.json"
    old_manifest.write_text("{}", encoding="utf-8")
    new_manifest.write_text("{}", encoding="utf-8")
    ignored.write_text("{}", encoding="utf-8")
    os.utime(old_manifest, (1000, 1000))
    os.utime(new_manifest, (2000, 2000))
    os.utime(ignored, (3000, 3000))

    assert repair_tool._resolve_latest_manifest_path is flow_helpers._resolve_latest_manifest_path
    assert repair_tool._resolve_latest_manifest_path(tmp_path) == new_manifest
    assert repair_tool._resolve_latest_manifest_path(tmp_path / "missing") is None


def test_normalize_alignment_mode_uses_flow_helper_and_preserves_cli_fallbacks() -> None:
    repair_tool = _repair_tool()
    from tools import stock_selector_quality_repair_flow_helpers as flow_helpers

    assert repair_tool._normalize_alignment_mode is flow_helpers._normalize_alignment_mode
    assert repair_tool.SUPPORTED_ALIGNMENT_MODES is flow_helpers.SUPPORTED_ALIGNMENT_MODES
    assert repair_tool._normalize_alignment_mode(" Research-Compare ") == "research-compare"
    assert repair_tool._normalize_alignment_mode("historical-baseline") == "historical-baseline"
    assert repair_tool._normalize_alignment_mode("") == "formal-current"
    assert repair_tool._normalize_alignment_mode(None) == "formal-current"
    assert repair_tool._normalize_alignment_mode("unknown") == "formal-current"


def test_apply_selector_quality_repair_request_context_uses_flow_helper_and_preserves_payload() -> None:
    repair_tool = _repair_tool()
    from tools import stock_selector_quality_repair_flow_helpers as flow_helpers

    assert (
        repair_tool._apply_selector_quality_repair_request_context
        is flow_helpers._apply_selector_quality_repair_request_context
    )

    report = {"inputs": {"as_of_date": "2026-06-20"}}
    out = repair_tool._apply_selector_quality_repair_request_context(
        report=report,
        alignment_mode=" Research-Compare ",
        request_source=" api ",
    )

    assert out is report
    assert out["alignment_mode"] == "research-compare"
    assert out["request_source"] == "api"
    assert out["inputs"] == {
        "as_of_date": "2026-06-20",
        "alignment_mode": "research-compare",
        "request_source": "api",
    }
    assert repair_tool._apply_selector_quality_repair_request_context(
        report={},
        alignment_mode="unknown",
        request_source="",
    ) == {
        "alignment_mode": "formal-current",
        "request_source": "cli",
        "inputs": {"alignment_mode": "formal-current", "request_source": "cli"},
    }


def test_build_effective_paired_control_scope_spec_uses_flow_helper_and_preserves_payload() -> None:
    repair_tool = _repair_tool()
    from tools import stock_selector_quality_repair_flow_helpers as flow_helpers, stock_selector_quality_repair_paired_scope_helpers as scope_helpers

    assert (
        repair_tool._build_effective_paired_control_scope_spec
        is flow_helpers._build_effective_paired_control_scope_spec
    )
    assert flow_helpers._build_effective_paired_control_scope_spec is scope_helpers._build_effective_paired_control_scope_spec
    assert repair_tool._effective_scope_ids_by_trader is flow_helpers._effective_scope_ids_by_trader
    assert flow_helpers._effective_scope_ids_by_trader is scope_helpers._effective_scope_ids_by_trader

    effective_spec, audit = repair_tool._build_effective_paired_control_scope_spec(
        trader_types=["stable", "trend"],
        feature_scope_spec_by_trader={
            "by_trader": {
                "stable": {"scope_id": "stable_scope_should_be_ignored"},
                "trend": {
                    "scope_id": "trend_scope_candidate_v1",
                    "excluded_features": ["gap_up_freq_20d"],
                    "fit_reason": "trend-only feature delta",
                },
            },
            "scope_evidence_run_ids": ["pair_scope_001", "pair_scope_001", ""],
        },
        paired_control_run_id="pair_scope_001",
        paired_control_role="trend_only_delta",
    )

    assert effective_spec["paired_control_role"] == "trend_only_delta"
    assert effective_spec["scope_evidence_run_ids"] == ["pair_scope_001"]
    assert effective_spec["by_trader"]["trend"]["scope_id"] == "trend_scope_candidate_v1"
    assert effective_spec["by_trader"]["stable"]["scope_id"] == "shared_scope_all_traders"
    assert audit["enabled"] is True
    assert audit["target_traders"] == ["trend"]
    assert audit["ignored_override_traders"] == ["stable"]
    assert audit["effective_scope_ids_by_trader"] == {
        "stable": "shared_scope_all_traders",
        "trend": "trend_scope_candidate_v1",
    }
    assert "factor delta" in audit["warning"]


def test_priority_repair_plan_marks_negative_pending_scope_as_do_not_adopt(tmp_path: Path) -> None:
    repair_tool = _repair_tool()
    from tools import stock_selector_quality_repair_flow_helpers as flow_helpers, stock_selector_quality_repair_priority_plan_helpers as priority_helpers

    assert repair_tool._build_priority_repair_summary_line is flow_helpers._build_priority_repair_summary_line
    assert repair_tool._resolve_priority_repair_recommendation_status is (
        priority_helpers._resolve_priority_repair_recommendation_status
    )
    assert repair_tool._build_priority_repair_recommendation_row is (
        priority_helpers._build_priority_repair_recommendation_row
    )
    assert repair_tool._resolve_priority_repair_status_from_context is (
        priority_helpers._resolve_priority_repair_status_from_context
    )
    assert repair_tool._build_priority_repair_followup_command_context is (
        priority_helpers._build_priority_repair_followup_command_context
    )
    assert repair_tool._resolve_priority_repair_recommendation_context is (
        priority_helpers._resolve_priority_repair_recommendation_context
    )
    assert repair_tool._build_priority_repair_recommendation_from_priority_row is (
        priority_helpers._build_priority_repair_recommendation_from_priority_row
    )
    assert repair_tool._build_priority_repair_plan is priority_helpers._build_priority_repair_plan

    runtime_dir = tmp_path / "runtime_data"
    plan = _build_priority_repair_scope_delta_plan(
        repair_tool,
        runtime_dir=runtime_dir,
        trader_type="explorer",
        as_of_date="2026-04-21",
        rootcause_weighted_top10_avg_return=-0.06,
        rootcause_reason="explorer 拖累 tail",
        baseline_returns={"5d": 0.01, "10d": -0.01, "20d": -0.02, "60d": -0.03},
        candidate_returns={"5d": -0.01, "10d": -0.03, "20d": -0.04, "60d": -0.05},
        feature_scope_experiment="fscope_e",
        paired_control_run_id="pair_demo",
        paired_control_role="explorer_only_delta",
        candidate_run_id="candidate_run",
        baseline_run_id="baseline_run",
    )

    row = plan["recommendations"][0]
    assert row["trader_type"] == "explorer"
    assert row["recommendation_status"] == "pending_review_negative_do_not_adopt"
    assert row["next_action"] == "do_not_adopt_same_preset_review_alternative_label_hypothesis"
    assert row["suggested_command"] == ""
    assert row["alternative_label_domain_experiment"] == "selector_explorer_repair_horizon_confirmation_v1"
    assert row["alternative_label_paired_control_role"] == "explorer_label_only_delta"
    assert row["alternative_label_review_paired_control_run_id"]
    assert row["alternative_label_review_required_reason"] == (
        "negative_scope_result_requires_new_label_hypothesis_review"
    )
    assert "research_label_suggested_command" not in row
    assert row["paired_target_delta_summaries"][0]["delta_weighted_top10_avg_return"] < 0.0
    assert "旧方案为负需新设计=explorer" in plan["summary_line"]
    assert "标签新方案待复核=explorer" in plan["summary_line"]


def test_priority_repair_plan_current_label_pair_negative_overrides_stale_positive_history(tmp_path: Path) -> None:
    repair_tool = _repair_tool()
    runtime_dir = tmp_path / "runtime_data"
    rootcause_payload = _write_priority_rootcause(
        runtime_dir,
        trader_type="explorer",
        weighted_top10_avg_return=-0.06,
        reason="explorer 前排真钱层转弱",
    )
    baseline_path = _write_quality_history(
        runtime_dir,
        "baseline_explorer.json",
        trader_type="explorer",
        returns={"5d": 0.01, "10d": 0.03, "20d": 0.08, "60d": 0.14},
    )
    historical_candidate_path = _write_quality_history(
        runtime_dir,
        "historical_positive_explorer.json",
        trader_type="explorer",
        returns={"5d": 0.02, "10d": 0.05, "20d": 0.12, "60d": 0.20},
    )
    historical_candidate = _paired_quality_record(
        run_id="explorer_historical_positive",
        generated_at="2026-07-02T05:21:49+00:00",
        label_domain_experiment="selector_explorer_repair_horizon_confirmation_v1",
        paired_control_run_id="pair_historical",
        paired_control_role="explorer_label_only_delta",
        trader_type="explorer",
        quality_history_path=historical_candidate_path,
        weighted_total_score=0.04,
        record_status="tested_success_pending_review",
        reference_kind="paired_control_formal_reference",
        can_support_formal_adopt=True,
    )
    matrix = _priority_repair_matrix(
        trader_type="explorer",
        pending=[historical_candidate],
        records=[
            _paired_quality_record(
                run_id="explorer_historical_baseline",
                generated_at="2026-07-02T05:00:00+00:00",
                paired_control_run_id="pair_historical",
                paired_control_role="baseline_shared",
                trader_type="explorer",
                quality_history_path=baseline_path,
                weighted_total_score=0.02,
            ),
            historical_candidate,
        ],
    )

    plan = repair_tool._build_priority_repair_plan(
        runtime_dir=runtime_dir,
        as_of_date="2026-07-15",
        rootcause_payload=rootcause_payload,
        factor_matrix_payload=matrix,
        current_label_domain_experiment="selector_explorer_repair_horizon_confirmation_v1",
        current_adopt_readiness={
            "status": "observe_or_blocked_by_pair_delta",
            "target_traders": ["explorer"],
        },
    )

    row = plan["recommendations"][0]
    assert row["recommendation_status"] == "pending_review_negative_do_not_adopt"
    assert row["current_pair_adopt_readiness_status"] == "observe_or_blocked_by_pair_delta"
    assert row["next_action"] == "do_not_adopt_same_preset_review_alternative_label_hypothesis"


def test_priority_repair_plan_marks_old_explorer_scope_insufficient_and_observes_weak_label_evidence(tmp_path: Path) -> None:
    repair_tool = _repair_tool()
    runtime_dir = tmp_path / "runtime_data"
    rootcause_payload = _write_priority_rootcause(
        runtime_dir,
        trader_type="explorer",
        weighted_top10_avg_return=-0.06,
        reason="explorer 拖累 tail",
    )
    baseline_label_path = _write_quality_history(
        runtime_dir,
        "baseline_label.json",
        trader_type="explorer",
        returns={"5d": -0.060, "10d": -0.060, "20d": -0.060, "60d": -0.060},
    )
    candidate_label_path = _write_quality_history(
        runtime_dir,
        "candidate_label.json",
        trader_type="explorer",
        returns={"5d": -0.059, "10d": -0.059, "20d": -0.059, "60d": -0.059},
    )
    matrix = _priority_repair_matrix(
        trader_type="explorer",
        pending=[
            {
                "run_id": "old_fscope_e_without_delta",
                "feature_scope_experiment": "fscope_e",
                "paired_control_run_id": "pair_old_missing",
                "paired_control_role": "explorer_only_delta",
                "target_traders": ["explorer"],
            },
            _paired_quality_record(
                run_id="candidate_label_weak",
                label_domain_experiment="selector_explorer_repair_confirmation_v1",
                paired_control_run_id="pair_label_weak",
                paired_control_role="explorer_label_only_delta",
                trader_type="explorer",
                quality_history_path=candidate_label_path,
                weighted_total_score=-0.0169,
            ),
        ],
        records=[
            _paired_quality_record(
                run_id="baseline_label_weak",
                paired_control_run_id="pair_label_weak",
                paired_control_role="baseline_shared",
                quality_history_path=baseline_label_path,
                trader_type="explorer",
                weighted_total_score=-0.0165,
            ),
            _paired_quality_record(
                run_id="candidate_label_weak",
                label_domain_experiment="selector_explorer_repair_confirmation_v1",
                paired_control_run_id="pair_label_weak",
                paired_control_role="explorer_label_only_delta",
                trader_type="explorer",
                quality_history_path=candidate_label_path,
                weighted_total_score=-0.0169,
            ),
        ],
    )

    plan = repair_tool._build_priority_repair_plan(
        runtime_dir=runtime_dir,
        as_of_date="2026-04-23",
        rootcause_payload=rootcause_payload,
        factor_matrix_payload=matrix,
    )

    row = plan["recommendations"][0]
    assert row["recommendation_status"] == "old_pending_evidence_insufficient"
    assert row["next_action"] == "mark_old_evidence_insufficient_do_not_rerun_same_scope_without_new_hypothesis"
    assert row["old_scope_evidence_status"] == "old_pending_evidence_insufficient"
    assert "old_fscope_e_without_delta" in row["pending_review_run_ids"]
    assert row["paired_target_delta_summaries"][0]["status"] == "missing"
    assert row["paired_target_delta_summaries"][0]["paired_control_run_id"] == "pair_old_missing"
    assert "旧证据不足=explorer" in plan["summary_line"]


def test_priority_repair_plan_suggests_formal_label_for_negative_opportunistic_scope(tmp_path: Path) -> None:
    repair_tool = _repair_tool()
    runtime_dir = tmp_path / "runtime_data"
    plan = _build_priority_repair_scope_delta_plan(
        repair_tool,
        runtime_dir=runtime_dir,
        trader_type="opportunistic",
        as_of_date="2026-04-23",
        rootcause_weighted_top10_avg_return=-0.04,
        rootcause_reason="opportunistic 拖累真钱前排",
        baseline_returns={"5d": 0.03, "10d": 0.01, "20d": -0.02, "60d": -0.03},
        candidate_returns={"5d": 0.00, "10d": -0.02, "20d": -0.06, "60d": -0.08},
        feature_scope_experiment="fscope_o",
        paired_control_run_id="pair_demo_o",
        paired_control_role="opportunistic_only_delta",
        candidate_run_id="candidate_run_o",
        baseline_run_id="baseline_run_o",
    )

    row = plan["recommendations"][0]
    assert row["trader_type"] == "opportunistic"
    assert row["recommendation_status"] == "pending_review_negative_do_not_adopt"
    assert row["next_action"] == "do_not_adopt_same_preset_review_alternative_label_hypothesis"
    assert row["alternative_label_domain_experiment"] == "selector_opportunistic_style_horizon_weighting_v1"
    assert row["alternative_label_paired_control_role"] == "opportunistic_label_only_delta"
    assert row["alternative_label_review_paired_control_run_id"]
    assert "research_label_suggested_command" not in row
    assert "标签新方案待复核=opportunistic" in plan["summary_line"]


def test_priority_repair_plan_marks_latest_negative_stable_scope_as_do_not_adopt_without_rerun(tmp_path: Path) -> None:
    repair_tool = _repair_tool()
    runtime_dir = tmp_path / "runtime_data"
    rootcause_payload = _write_priority_rootcause(
        runtime_dir,
        trader_type="stable",
        weighted_top10_avg_return=-0.03,
        reason="stable 前排真钱层转负",
    )
    baseline_stable_path = _write_quality_history(
        runtime_dir,
        "baseline_stable.json",
        trader_type="stable",
        returns={"5d": 0.02, "10d": 0.03, "20d": 0.04, "60d": 0.05},
    )
    candidate_flat_path = _write_quality_history(
        runtime_dir,
        "candidate_flat_stable.json",
        trader_type="stable",
        returns={"5d": 0.02, "10d": 0.03, "20d": 0.04, "60d": 0.05},
    )
    candidate_negative_path = _write_quality_history(
        runtime_dir,
        "candidate_negative_stable.json",
        trader_type="stable",
        returns={"5d": -0.01, "10d": -0.02, "20d": -0.10, "60d": -0.14},
    )
    old_flat_record = _paired_quality_record(
        run_id="stable_old_flat",
        generated_at="2026-04-23T09:40:06+00:00",
        feature_scope_experiment="fscope_s",
        paired_control_run_id="pair_stable_old",
        paired_control_role="stable_only_delta",
        trader_type="stable",
        quality_history_path=candidate_flat_path,
        weighted_total_score=0.0075,
    )
    latest_negative_record = _paired_quality_record(
        run_id="stable_latest_negative",
        generated_at="2026-04-23T12:15:42+00:00",
        feature_scope_experiment="fscope_s",
        paired_control_run_id="pair_stable_latest",
        paired_control_role="stable_only_delta",
        trader_type="stable",
        quality_history_path=candidate_negative_path,
        weighted_total_score=-0.0296,
    )
    matrix = _priority_repair_matrix(
        trader_type="stable",
        pending=[old_flat_record, latest_negative_record],
        records=[
            _paired_quality_record(
                run_id="baseline_stable_old",
                generated_at="2026-04-23T08:50:41+00:00",
                paired_control_run_id="pair_stable_old",
                paired_control_role="baseline_shared",
                trader_type="stable",
                quality_history_path=baseline_stable_path,
                weighted_total_score=0.0075,
            ),
            old_flat_record,
            _paired_quality_record(
                run_id="baseline_stable_latest",
                generated_at="2026-04-23T12:00:00+00:00",
                paired_control_run_id="pair_stable_latest",
                paired_control_role="baseline_shared",
                trader_type="stable",
                quality_history_path=baseline_stable_path,
                weighted_total_score=0.0075,
            ),
            latest_negative_record,
        ],
    )

    plan = repair_tool._build_priority_repair_plan(
        runtime_dir=runtime_dir,
        as_of_date="2026-04-23",
        rootcause_payload=rootcause_payload,
        factor_matrix_payload=matrix,
    )

    row = plan["recommendations"][0]
    assert row["trader_type"] == "stable"
    assert row["recommendation_status"] == "pending_review_negative_do_not_adopt"
    assert row["next_action"] == "do_not_adopt_same_preset_design_new_hypothesis"
    assert row["alternative_label_domain_experiment"] == ""
    assert row["alternative_label_review_required_reason"] == ""
    assert row["paired_target_delta_summaries"][-1]["candidate_run_id"] == "stable_latest_negative"
    assert row["paired_target_delta_summaries"][-1]["top10_delta_materiality"] == "material_negative"
    assert "旧方案为负需新设计=stable" in plan["summary_line"]
    assert "标签新方案待复核=stable" not in plan["summary_line"]


def test_priority_repair_plan_marks_positive_research_only_result_as_production_candidate(tmp_path: Path) -> None:
    repair_tool = _repair_tool()
    runtime_dir = tmp_path / "runtime_data"
    plan = _build_positive_research_only_label_delta_plan(
        repair_tool,
        runtime_dir=runtime_dir,
        as_of_date="2026-04-23",
        trader_type="opportunistic",
        label_domain_experiment="selector_opportunistic_style_horizon_weighting_v1",
        paired_control_role="opportunistic_label_only_delta",
        paired_control_run_id="pair_demo_o_pos",
        rootcause_weighted_top10_avg_return=-0.0241,
        rootcause_reason="opportunistic 拖累真钱前排",
        baseline_returns={"5d": -0.0013, "10d": -0.0297, "20d": -0.0577, "60d": -0.0329},
        candidate_returns={"5d": 0.0098, "10d": 0.1013, "20d": 0.2094, "60d": 0.4293},
        baseline_weighted_total_score=-0.0074,
        baseline_weighted_top10_avg_return=-0.0241,
        candidate_weighted_total_score=0.0535,
        candidate_weighted_top10_avg_return=0.1027,
        baseline_run_id="baseline_run_o_pos",
        candidate_run_id="candidate_run_o_pos",
    )

    row = plan["recommendations"][0]
    assert row["recommendation_status"] == "positive_ready_for_production_candidate"
    assert row["next_action"] == "manual_adopt_positive_manifest_to_production"
    assert row["production_candidate_label_domain_experiment"] == "selector_opportunistic_style_horizon_weighting_v1"
    assert row["production_candidate_run_ids"] == ["candidate_run_o_pos"]
    assert "正向可进生产候选=opportunistic" in plan["summary_line"]


def test_factor_matrix_shell_helpers_use_flow_helper_and_preserve_payload() -> None:
    repair_tool = _repair_tool()
    from tools import stock_selector_quality_repair_flow_helpers as flow_helpers

    assert (
        repair_tool._factor_matrix_record_has_factor_or_label_delta
        is flow_helpers._factor_matrix_record_has_factor_or_label_delta
    )
    assert repair_tool._resolve_factor_matrix_record_status is flow_helpers._resolve_factor_matrix_record_status
    assert (
        repair_tool._extract_factor_matrix_paired_control_identity
        is flow_helpers._extract_factor_matrix_paired_control_identity
    )
    assert repair_tool._build_factor_matrix_final_score_snapshot is flow_helpers._build_factor_matrix_final_score_snapshot
    assert repair_tool._build_factor_matrix_experiment_record is flow_helpers._build_factor_matrix_experiment_record

    assert repair_tool._factor_matrix_record_has_factor_or_label_delta(
        experiment_accounting={"feature_scope_experiment": "fscope_t"},
        feature_delta_summary={},
    )
    assert repair_tool._factor_matrix_record_has_factor_or_label_delta(
        experiment_accounting={},
        feature_delta_summary={"excluded_features": ["legacy_noise"]},
    )
    assert not repair_tool._factor_matrix_record_has_factor_or_label_delta(
        experiment_accounting={},
        feature_delta_summary={},
    )
    assert repair_tool._resolve_factor_matrix_record_status(
        adopt_result={"success": True},
        retrain_result={"success": True},
        has_factor_or_label_delta=True,
        label_domain_experiment_kind="formal",
    ) == "adopted"
    assert repair_tool._resolve_factor_matrix_record_status(
        adopt_result={},
        retrain_result={"success": True},
        has_factor_or_label_delta=True,
        label_domain_experiment_kind="research_only_trader_label_domain",
    ) == "research_only_tested_pending_review"
    assert repair_tool._resolve_factor_matrix_record_status(
        adopt_result={},
        retrain_result={"success": True},
        has_factor_or_label_delta=True,
        label_domain_experiment_kind="formal",
    ) == "tested_success_pending_review"
    assert repair_tool._resolve_factor_matrix_record_status(
        adopt_result={},
        retrain_result={"success": True},
        has_factor_or_label_delta=False,
        label_domain_experiment_kind="formal",
    ) == "retrained_reference"
    assert repair_tool._resolve_factor_matrix_record_status(
        adopt_result={},
        retrain_result={"success": False},
        has_factor_or_label_delta=False,
        label_domain_experiment_kind="formal",
    ) == "training_failed"
    assert repair_tool._resolve_factor_matrix_record_status(
        adopt_result={},
        retrain_result={},
        has_factor_or_label_delta=False,
        label_domain_experiment_kind="formal",
    ) == "facts_only_reference"
    assert repair_tool._extract_factor_matrix_paired_control_identity(
        inputs={
            "retrain_paired_control_run_id": "pair_from_inputs",
            "retrain_paired_control_role": "baseline_shared",
        },
        retrain_result={
            "paired_control_run_id": "pair_from_retrain",
            "paired_control_role": "trend_only_delta",
        },
    ) == ("pair_from_retrain", "trend_only_delta")
    assert repair_tool._build_factor_matrix_final_score_snapshot(
        {
            "status": "ready",
            "overall_mean_score": 0.12,
            "ranking": ["trend"],
            "by_trader": [{"trader_type": "trend"}],
            "ignored": "not_in_snapshot",
        }
    ) == {
        "status": "ready",
        "overall_mean_score": 0.12,
        "ranking": ["trend"],
        "by_trader": [{"trader_type": "trend"}],
    }


def test_apply_factor_matrix_experiment_record_uses_flow_helper_and_preserves_payload() -> None:
    repair_tool = _repair_tool()
    from tools import stock_selector_quality_repair_flow_helpers as flow_helpers

    assert repair_tool._apply_factor_matrix_experiment_record is (
        flow_helpers._apply_factor_matrix_experiment_record
    )
    assert repair_tool._refresh_factor_matrix_experiment_buckets is (
        flow_helpers._refresh_factor_matrix_experiment_buckets
    )

    matrix: dict[str, Any] = {"experiment_records": []}
    record = repair_tool._apply_factor_matrix_experiment_record(
        matrix=matrix,
        report={
            "run_id": "selector_quality_repair__run_1",
            "generated_at": "2026-06-20T00:00:00+00:00",
            "inputs": {"as_of_date": "2026-06-20"},
            "experiment_accounting": {
                "experiment_domain": "baseline_or_replay",
                "feature_delta_summary": {
                    "effective_scope_delta_traders": [],
                    "excluded_features": [],
                    "excluded_feature_groups": [],
                },
            },
            "retrain_result": {
                "success": True,
                "manifest_path": "runtime_data/manifest.json",
                "paired_control_run_id": "pair_1",
                "paired_control_role": "baseline_shared",
                "training_profile_id": "profile_a",
            },
            "adopt_result": {"success": False},
            "acceptance_summary": {
                "status": "accepted",
                "final_score_layer": {
                    "status": "accepted",
                    "overall_mean_score": 0.12,
                    "ranking": ["stable"],
                    "by_trader": [{"trader_type": "stable", "weighted_total_score": 0.12}],
                },
            },
        },
        manifest_payload={},
        manifest_path="runtime_data/manifest.json",
    )

    assert record["run_id"] == "selector_quality_repair__run_1"
    assert record["record_status"] == "retrained_reference"
    assert record["paired_control_run_id"] == "pair_1"
    assert record["paired_control_role"] == "baseline_shared"
    assert matrix["experiment_records"] == [record]
    assert matrix["pending_review_experiments"] == []
    assert matrix["rejected_experiments"] == []


def test_factor_matrix_manifest_loader_uses_flow_helper_and_preserves_priority(tmp_path: Path) -> None:
    repair_tool = _repair_tool()
    from tools import stock_selector_quality_repair_flow_helpers as flow_helpers

    assert repair_tool._load_report_manifest_for_factor_matrix is flow_helpers._load_report_manifest_for_factor_matrix

    runtime_dir = tmp_path / "runtime_data"
    adopt_manifest = runtime_dir / "adopt.json"
    retrain_manifest = runtime_dir / "retrain.json"
    input_manifest = runtime_dir / "input.json"
    _write_json(adopt_manifest, {"source": "adopt"})
    _write_json(retrain_manifest, {"source": "retrain"})
    _write_json(input_manifest, {"source": "input"})

    payload, path = repair_tool._load_report_manifest_for_factor_matrix(
        runtime_dir=runtime_dir,
        report={
            "adopt_result": {"manifest_path": adopt_manifest.as_posix()},
            "retrain_result": {"manifest_path": retrain_manifest.as_posix()},
            "inputs": {"manifest_path": input_manifest.as_posix()},
        },
    )

    assert payload == {"source": "adopt"}
    assert path == adopt_manifest.as_posix()

    payload, path = repair_tool._load_report_manifest_for_factor_matrix(
        runtime_dir=runtime_dir,
        report={
            "adopt_result": {"manifest_path": "missing.json"},
            "retrain_result": {"manifest_path": retrain_manifest.as_posix()},
            "inputs": {"manifest_path": input_manifest.as_posix()},
        },
    )

    assert payload == {"source": "retrain"}
    assert path == retrain_manifest.as_posix()

    payload, path = repair_tool._load_report_manifest_for_factor_matrix(
        runtime_dir=runtime_dir,
        report={"inputs": {"manifest_path": input_manifest.as_posix()}},
    )

    assert payload == {"source": "input"}
    assert path == input_manifest.as_posix()
    assert repair_tool._load_report_manifest_for_factor_matrix(runtime_dir=runtime_dir, report={}) == ({}, "")


def test_factor_matrix_scope_details_uses_flow_helper_and_preserves_fallbacks() -> None:
    repair_tool = _repair_tool()
    from tools import stock_selector_quality_repair_flow_helpers as flow_helpers

    assert repair_tool._extract_scope_details_by_trader is flow_helpers._extract_scope_details_by_trader

    out = repair_tool._extract_scope_details_by_trader(
        manifest_payload={
            "feature_scope_by_trader": {"trend": "trend_scope_v1"},
            "feature_scope_signature_by_trader": {"trend": "trend_sig_v1"},
            "feature_scope_details_by_trader": {
                "trend": {
                    "scope_id": "trend_details_scope_v2",
                    "feature_scope_signature": "trend_details_sig_v2",
                    "resolved_excluded_feature_names": ["gap_up_freq_20d", ""],
                    "excluded_features": ["ignored_when_resolved_exists"],
                    "excluded_feature_groups": ["legacy_noise"],
                    "feature_cols": ["return_20d", "trend_persistence_10d"],
                }
            },
        },
        current_metadata={
            "feature_scope_by_trader": {"stable": "stable_current_scope"},
            "feature_scope_signature_by_trader": {"stable": "stable_current_sig"},
        },
    )

    assert out["trend"] == {
        "scope_id": "trend_details_scope_v2",
        "scope_type": "per_trader_scope",
        "feature_scope_signature": "trend_details_sig_v2",
        "excluded_features": ["gap_up_freq_20d"],
        "excluded_feature_groups": ["legacy_noise"],
        "feature_count": 2,
    }
    assert out["stable"]["scope_id"] == "stable_current_scope"
    assert out["stable"]["feature_scope_signature"] == "stable_current_sig"
    assert out["stable"]["scope_type"] == "per_trader_scope"
    assert out["opportunistic"]["scope_id"] == "shared_scope_all_traders"
    assert out["opportunistic"]["scope_type"] == "shared_scope"


def test_factor_matrix_review_read_helpers_use_flow_helper_and_preserve_payload() -> None:
    repair_tool = _repair_tool()
    from tools import stock_selector_quality_repair_flow_helpers as flow_helpers

    assert repair_tool._extract_matrix_trader_final_score is flow_helpers._extract_matrix_trader_final_score
    assert repair_tool._matrix_pair_record_map is flow_helpers._matrix_pair_record_map

    record = {
        "final_score_layer": {
            "by_trader": [
                {"trader_type": "stable", "weighted_top10_avg_return": 0.01},
                {"trader_type": "trend", "weighted_top10_avg_return": 0.02},
            ]
        }
    }

    assert repair_tool._extract_matrix_trader_final_score(record, "trend") == {
        "trader_type": "trend",
        "weighted_top10_avg_return": 0.02,
    }
    assert repair_tool._extract_matrix_trader_final_score(record, "explorer") == {}
    assert repair_tool._matrix_pair_record_map(
        [
            {"paired_control_run_id": "pair_1", "paired_control_role": "baseline_shared", "run_id": "base"},
            {"paired_control_run_id": "pair_1", "paired_control_role": "trend_only_delta", "run_id": "candidate"},
            {"paired_control_run_id": "", "paired_control_role": "ignored", "run_id": "missing_pair"},
            {"paired_control_run_id": "pair_2", "paired_control_role": "", "run_id": "missing_role"},
        ]
    ) == {
        ("pair_1", "baseline_shared"): {
            "paired_control_run_id": "pair_1",
            "paired_control_role": "baseline_shared",
            "run_id": "base",
        },
        ("pair_1", "trend_only_delta"): {
            "paired_control_run_id": "pair_1",
            "paired_control_role": "trend_only_delta",
            "run_id": "candidate",
        },
    }


def test_factor_matrix_review_status_helpers_use_flow_helper_and_preserve_payload() -> None:
    repair_tool = _repair_tool()
    from tools import stock_selector_quality_repair_flow_helpers as flow_helpers

    assert (
        repair_tool._matrix_record_matches_current_production
        is flow_helpers._matrix_record_matches_current_production
    )
    assert repair_tool._matrix_review_record is flow_helpers._matrix_review_record

    current_production = {
        "label_version_by_trader": {"stable": "prod_selector_stable_quality_v1"},
        "feature_scope_by_trader": {"trend": "trend_scope_v2"},
    }

    adopted = repair_tool._matrix_review_record(
        record={
            "target_traders": ["stable"],
            "label_domain_experiment": "selector_stable_quality_v1",
        },
        records_by_pair_role={},
        current_production=current_production,
    )
    assert adopted["record_status"] == "adopted_in_current_production"
    assert adopted["factor_matrix_review_status"] == "adopted_in_current_production"
    assert adopted["adoption_recommendation"] == "already_adopted_in_current_production"

    missing_pair = repair_tool._matrix_review_record(
        record={"target_traders": ["stable"]},
        records_by_pair_role={},
        current_production={},
    )
    assert missing_pair["record_status"] == "old_pending_evidence_insufficient"
    assert missing_pair["factor_matrix_review_status"] == "old_pending_evidence_insufficient"
    assert missing_pair["adoption_recommendation"] == "do_not_adopt_until_complete_pair_exists"

    baseline = {
        "run_id": "baseline_run",
        "paired_control_run_id": "pair_1",
        "paired_control_role": "baseline_shared",
        "final_score_layer": {
            "by_trader": [
                {
                    "trader_type": "stable",
                    "weighted_top10_avg_return": 0.005,
                    "weighted_total_score": 0.02,
                }
            ]
        },
    }
    records_by_pair_role = {("pair_1", "baseline_shared"): baseline}

    negative = repair_tool._matrix_review_record(
        record={
            "run_id": "candidate_negative",
            "target_traders": ["stable"],
            "paired_control_run_id": "pair_1",
            "paired_control_role": "stable_label_delta",
            "final_score_layer": {
                "by_trader": [
                    {
                        "trader_type": "stable",
                        "weighted_top10_avg_return": 0.001,
                        "weighted_total_score": 0.021,
                    }
                ]
            },
        },
        records_by_pair_role=records_by_pair_role,
        current_production={},
    )
    assert negative["baseline_run_id"] == "baseline_run"
    assert negative["top10_delta_materiality"] == "material_negative"
    assert negative["record_status"] == "tested_rejected_do_not_adopt"
    assert negative["factor_matrix_review_status"] == "do_not_adopt"
    assert negative["adoption_recommendation"] == "do_not_adopt"

    weak = repair_tool._matrix_review_record(
        record={
            "run_id": "candidate_weak",
            "target_traders": ["stable"],
            "paired_control_run_id": "pair_1",
            "paired_control_role": "stable_label_delta",
            "final_score_layer": {
                "by_trader": [
                    {
                        "trader_type": "stable",
                        "weighted_top10_avg_return": 0.006,
                        "weighted_total_score": 0.0205,
                    }
                ]
            },
        },
        records_by_pair_role=records_by_pair_role,
        current_production={},
    )
    assert weak["top10_delta_materiality"] == "noise_band"
    assert weak["record_status"] == "label_domain_evidence_weak_observe"
    assert weak["factor_matrix_review_status"] == "label_domain_evidence_weak_observe"
    assert weak["adoption_recommendation"] == "design_next_hypothesis_or_keep_observing"

    positive = repair_tool._matrix_review_record(
        record={
            "run_id": "candidate_positive",
            "target_traders": ["stable"],
            "paired_control_run_id": "pair_1",
            "paired_control_role": "stable_label_delta",
            "final_score_layer": {
                "by_trader": [
                    {
                        "trader_type": "stable",
                        "weighted_top10_avg_return": 0.01,
                        "weighted_total_score": 0.021,
                    }
                ]
            },
        },
        records_by_pair_role=records_by_pair_role,
        current_production={},
    )
    assert positive["top10_delta_materiality"] == "material_positive"
    assert positive["factor_matrix_review_status"] == "positive_pending_review"
    assert positive["adoption_recommendation"] == "manual_review_required_before_adopt"


def test_factor_matrix_header_and_result_helpers_use_flow_helper_and_preserve_payload(tmp_path: Path) -> None:
    repair_tool = _repair_tool()
    from tools import stock_selector_quality_repair_flow_helpers as flow_helpers

    assert repair_tool._initialize_factor_matrix_header is flow_helpers._initialize_factor_matrix_header
    assert repair_tool._build_factor_matrix_update_result is flow_helpers._build_factor_matrix_update_result

    matrix: JsonDict = {"negative_factors_by_trader": {"stable": ["old"]}}
    repair_tool._initialize_factor_matrix_header(matrix=matrix, generated_at="2026-06-20T00:00:00+00:00")

    assert matrix["schema_version"] == "stock_selector_factor_matrix_v1"
    assert matrix["updated_at"] == "2026-06-20T00:00:00+00:00"
    assert matrix["file_role"] == "independent_lgbm_factor_design_matrix"
    assert matrix["human_readable_contract"] == "docs/architecture/STOCK_SELECTOR_FACTOR_EXPERIMENT_LEDGER.md"
    assert matrix["negative_factors_by_trader"] == {"stable": ["old"]}
    assert matrix["rejected_experiments"] == []
    assert matrix["pending_review_experiments"] == []

    out = repair_tool._build_factor_matrix_update_result(
        matrix_path=tmp_path / "stock_selector_factor_matrix.json",
        matrix={
            "experiment_records": [{"run_id": "r1"}, {"run_id": "r2"}],
            "current_production": {"version_id": "selector_v2"},
        },
        record={"record_status": "tested_success_pending_review"},
    )

    assert out == {
        "schema_version": "stock_selector_factor_matrix_v1",
        "path": (tmp_path / "stock_selector_factor_matrix.json").as_posix(),
        "record_status": "tested_success_pending_review",
        "experiment_record_count": 2,
        "current_production_version_id": "selector_v2",
    }


def test_apply_factor_matrix_current_production_uses_flow_helper_and_preserves_payload() -> None:
    repair_tool = _repair_tool()
    from tools import stock_selector_quality_repair_flow_helpers as flow_helpers

    assert repair_tool._apply_factor_matrix_current_production is (
        flow_helpers._apply_factor_matrix_current_production
    )

    matrix: dict[str, Any] = {}
    repair_tool._apply_factor_matrix_current_production(
        matrix=matrix,
        adopt_result={"version_id_after": "selector_v2"},
        current={
            "version_id": "selector_v1",
            "updated_at": "2026-06-20T00:00:00+00:00",
        },
        current_metadata={
            "manifest_path": "runtime_data/manifest.json",
            "feature_scope_by_trader": {"stable": "shared_scope_v1", "trend": "trend_scope_v1"},
            "feature_scope_signature_by_trader": {"stable": "sig_s", "trend": "sig_t"},
            "label_version_by_trader": {"stable": "label_s"},
            "scope_evidence_run_ids": ["run_1"],
            "scope_decision_note": "approved",
        },
        manifest_path="fallback_manifest.json",
        scope_details_by_trader={
            "stable": {
                "scope_type": "shared_scope",
                "scope_id": "shared_scope_v1",
                "included_features": ["turnover"],
            },
            "trend": {
                "scope_type": "per_trader_scope",
                "scope_id": "trend_scope_v1",
                "excluded_features": ["gap_up_freq_20d"],
            },
        },
        generated_at="2026-06-20T01:00:00+00:00",
    )

    assert matrix["current_production"]["updated_at"] == "2026-06-20T00:00:00+00:00"
    assert matrix["current_production"]["version_id"] == "selector_v1"
    assert matrix["current_production"]["manifest_path"] == "runtime_data/manifest.json"
    assert matrix["current_production"]["feature_scope_by_trader"] == {
        "stable": "shared_scope_v1",
        "trend": "trend_scope_v1",
    }
    assert matrix["active_scopes_by_trader"]["stable"]["production_version_id"] == "selector_v1"
    assert matrix["active_scopes_by_trader"]["stable"]["manifest_path"] == "runtime_data/manifest.json"
    assert matrix["active_scopes_by_trader"]["trend"]["excluded_features"] == ["gap_up_freq_20d"]
    assert matrix["shared_scopes"] == [
        {
            "scope_id": "shared_scope_v1",
            "status": "active",
            "traders": ["stable"],
        }
    ]
    assert matrix["per_trader_scopes"]["trend"][0]["scope_id"] == "trend_scope_v1"
    assert matrix["per_trader_scopes"]["trend"][0]["status"] == "active"


def test_apply_factor_matrix_current_production_when_adopted_uses_flow_helper_and_preserves_payload() -> None:
    repair_tool = _repair_tool()
    from tools import stock_selector_quality_repair_flow_helpers as flow_helpers

    assert repair_tool._apply_factor_matrix_current_production_when_adopted is (
        flow_helpers._apply_factor_matrix_current_production_when_adopted
    )

    skipped_matrix: dict[str, Any] = {}
    repair_tool._apply_factor_matrix_current_production_when_adopted(
        matrix=skipped_matrix,
        context={
            "adopt_result": {"success": False},
            "current": {"version_id": "selector_skip"},
            "current_metadata": {},
            "manifest_path": "",
            "scope_details_by_trader": {},
            "generated_at": "2026-06-20T00:00:00+00:00",
        },
    )
    assert skipped_matrix == {}

    matrix: dict[str, Any] = {}
    repair_tool._apply_factor_matrix_current_production_when_adopted(
        matrix=matrix,
        context={
            "adopt_result": {"success": True, "version_id_after": "selector_v2"},
            "current": {"version_id": "selector_v1"},
            "current_metadata": {"feature_scope_by_trader": {"trend": "trend_scope_v1"}},
            "manifest_path": "runtime_data/manifest.json",
            "scope_details_by_trader": {
                "trend": {
                    "scope_type": "per_trader_scope",
                    "scope_id": "trend_scope_v1",
                }
            },
            "generated_at": "2026-06-20T00:00:00+00:00",
        },
    )

    assert matrix["current_production"]["version_id"] == "selector_v1"
    assert matrix["current_production"]["feature_scope_by_trader"] == {"trend": "trend_scope_v1"}
    assert matrix["active_scopes_by_trader"]["trend"]["scope_id"] == "trend_scope_v1"


def test_sync_factor_matrix_current_production_from_registry_uses_flow_helper_and_preserves_payload(
    tmp_path: Path,
) -> None:
    repair_tool = _repair_tool()
    from tools import stock_selector_quality_repair_flow_helpers as flow_helpers

    assert repair_tool._sync_factor_matrix_current_production_from_registry is (
        flow_helpers._sync_factor_matrix_current_production_from_registry
    )

    runtime_dir = tmp_path / "runtime_data"
    manifest_path = runtime_dir / "selector_manifest.json"
    _write_json(
        manifest_path,
        {
            "feature_scope_details_by_trader": {
                "trend": {
                    "scope_type": "per_trader_scope",
                    "scope_id": "trend_scope_v1",
                    "excluded_features": ["gap_up_freq_20d"],
                }
            }
        },
    )
    _write_json(
        runtime_dir / "stock_selector_registry__global.json",
        {
            "current": {
                "version_id": "selector_v3",
                "updated_at": "2026-06-20T00:00:00+00:00",
                "metadata": {
                    "manifest_path": manifest_path.as_posix(),
                    "feature_scope_by_trader": {"trend": "trend_scope_v1"},
                    "label_version_by_trader": {"trend": "label_v1"},
                    "scope_evidence_run_ids": ["run_a"],
                },
            }
        },
    )

    matrix: dict[str, Any] = {}
    repair_tool._sync_factor_matrix_current_production_from_registry(
        matrix=matrix,
        runtime_dir=runtime_dir,
        generated_at="2026-06-20T01:00:00+00:00",
    )

    assert matrix["current_production"]["version_id"] == "selector_v3"
    assert matrix["current_production"]["manifest_path"] == manifest_path.as_posix()
    assert matrix["current_production"]["feature_scope_by_trader"] == {"trend": "trend_scope_v1"}
    assert matrix["active_scopes_by_trader"]["trend"]["scope_id"] == "trend_scope_v1"
    assert matrix["active_scopes_by_trader"]["trend"]["excluded_features"] == ["gap_up_freq_20d"]
    assert matrix["per_trader_scopes"]["trend"][0]["production_version_id"] == "selector_v3"


def test_factor_matrix_update_context_uses_flow_helper_and_preserves_payload(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    repair_tool = _repair_tool()
    from tools import stock_selector_quality_repair_flow_helpers as flow_helpers

    assert repair_tool._collect_factor_matrix_update_context is flow_helpers._collect_factor_matrix_update_context
    monkeypatch.setattr(flow_helpers, "_utc_now_iso", lambda: "2026-06-20T00:00:00+00:00")

    runtime_dir = tmp_path / "runtime_data"
    matrix_path = runtime_dir / "stock_selector_factor_matrix.json"
    manifest_path = runtime_dir / "manifest.json"
    _write_json(matrix_path, {"experiment_records": [{"run_id": "old"}]})
    _write_json(
        manifest_path,
        {
            "feature_scope_details_by_trader": {
                "trend": {
                    "scope_id": "trend_scope_v1",
                    "feature_scope_signature": "trend_sig_v1",
                }
            }
        },
    )

    out = repair_tool._collect_factor_matrix_update_context(
        matrix_path=matrix_path,
        runtime_dir=runtime_dir,
        report={
            "adopt_result": {
                "success": True,
                "manifest_path": manifest_path.as_posix(),
                "current": {
                    "version_id": "selector_v2",
                    "metadata": {"feature_scope_by_trader": {"stable": "stable_scope_v1"}},
                },
            }
        },
    )

    assert out["matrix"] == {"experiment_records": [{"run_id": "old"}]}
    assert out["manifest_payload"]["feature_scope_details_by_trader"]["trend"]["scope_id"] == "trend_scope_v1"
    assert out["manifest_path"] == manifest_path.as_posix()
    assert out["adopt_result"]["success"] is True
    assert out["current"]["version_id"] == "selector_v2"
    assert out["current_metadata"] == {"feature_scope_by_trader": {"stable": "stable_scope_v1"}}
    assert out["scope_details_by_trader"]["trend"]["scope_id"] == "trend_scope_v1"
    assert out["scope_details_by_trader"]["stable"]["scope_id"] == "stable_scope_v1"
    assert out["generated_at"] == "2026-06-20T00:00:00+00:00"


def test_collect_factor_matrix_rebuild_history_rows_uses_flow_helper_and_filters_invalid(
    tmp_path: Path,
) -> None:
    repair_tool = _repair_tool()
    from tools import stock_selector_quality_repair_flow_helpers as flow_helpers

    assert repair_tool._collect_factor_matrix_rebuild_history_rows is (
        flow_helpers._collect_factor_matrix_rebuild_history_rows
    )

    history_dir = tmp_path / "stock_selector_quality_repair_history"
    _write_json(history_dir / "valid_b.json", {"run_id": "run_b", "generated_at": "2026-04-14"})
    _write_json(history_dir / "missing_run_id.json", {"generated_at": "2026-04-15"})
    _write_json(history_dir / "valid_a.json", {"run_id": "run_a"})
    (history_dir / "not_json.json").write_text("{bad json", encoding="utf-8")

    out = repair_tool._collect_factor_matrix_rebuild_history_rows(history_dir)

    assert out == [
        ("valid_a.json", (history_dir / "valid_a.json").as_posix(), {"run_id": "run_a"}),
        (
            "2026-04-14",
            (history_dir / "valid_b.json").as_posix(),
            {"run_id": "run_b", "generated_at": "2026-04-14"},
        ),
    ]


def test_factor_matrix_rebuild_result_helpers_use_flow_helper_and_preserve_payload(
    tmp_path: Path,
) -> None:
    repair_tool = _repair_tool()
    from tools import stock_selector_quality_repair_flow_helpers as flow_helpers

    assert repair_tool._build_factor_matrix_rebuild_no_history_result is (
        flow_helpers._build_factor_matrix_rebuild_no_history_result
    )
    assert repair_tool._build_factor_matrix_rebuild_failed_result is (
        flow_helpers._build_factor_matrix_rebuild_failed_result
    )
    assert repair_tool._build_factor_matrix_rebuild_success_result is (
        flow_helpers._build_factor_matrix_rebuild_success_result
    )

    matrix_path = tmp_path / "stock_selector_factor_matrix.json"
    history_rows = [
        ("2026-04-13", "runtime_data/history/a.json", {"run_id": "a"}),
        ("2026-04-14", "runtime_data/history/b.json", {"run_id": "b"}),
    ]

    assert repair_tool._build_factor_matrix_rebuild_no_history_result(matrix_path=matrix_path) == {
        "schema_version": "stock_selector_factor_matrix_v1",
        "path": matrix_path.as_posix(),
        "status": "no_history",
        "history_reports_scanned": 0,
        "experiment_record_count": 0,
    }
    assert repair_tool._build_factor_matrix_rebuild_failed_result(
        matrix_path=matrix_path,
        history_rows=history_rows,
    ) == {
        "schema_version": "stock_selector_factor_matrix_v1",
        "path": matrix_path.as_posix(),
        "status": "failed",
        "history_reports_scanned": 2,
        "experiment_record_count": 0,
        "error": "staging_matrix_missing_or_invalid",
    }

    success = repair_tool._build_factor_matrix_rebuild_success_result(
        matrix_path=matrix_path,
        history_rows=history_rows,
        staging_payload={
            "experiment_records": [{"run_id": "a"}, {"run_id": "b"}],
            "pending_review_experiments": [{"run_id": "b"}],
            "current_production": {"version_id": "selector_v2"},
        },
        update_result={"status": "updated"},
    )

    assert success == {
        "schema_version": "stock_selector_factor_matrix_v1",
        "path": matrix_path.as_posix(),
        "status": "rebuilt",
        "history_reports_scanned": 2,
        "experiment_record_count": 2,
        "pending_review_count": 1,
        "current_production_version_id": "selector_v2",
        "last_update_result": {"status": "updated"},
    }


def test_run_stock_selector_quality_repair_can_retrain_and_adopt(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    repair_tool = _repair_tool()
    runtime_dir, model_dir = _prepare_selector_repair_runtime(tmp_path)

    manifest_path = runtime_dir / "stock_selection_lgbm_ranker" / "2026-04-13_lgbm_ranker_manifest__demo.json"
    _write_json(manifest_path, {"as_of_date": "2026-04-13", "models": []})

    monkeypatch.setattr(
        repair_tool,
        "_run_lgbm_retrain",
        lambda **kwargs: _successful_retrain_result(manifest_path=str(manifest_path.as_posix())),
    )
    monkeypatch.setattr(
        repair_tool,
        "_adopt_manifest",
        lambda **kwargs: {"success": True, "manifest_path": str(manifest_path.as_posix()), "version_id_after": "selector_v2"},
    )

    out = _run_selector_repair(
        repair_tool,
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-04-13",
        trader_types=["stable", "trend"],
        run_retrain=True,
        auto_adopt=True,
    )

    assert out["status"] == "adopted"
    assert out["retrain_result"]["success"] is True
    assert out["adopt_result"]["version_id_after"] == "selector_v2"


def test_run_lgbm_retrain_normalizes_malformed_runtime_container_fields(monkeypatch: MonkeyPatch) -> None:
    from tools import stock_selector_quality_repair_flow_helpers as flow_helpers
    from zservices.training import lgbm_training_runtime

    captured: dict[str, object] = {}

    def _fake_train(**kwargs: object) -> dict[str, object]:
        captured.update(kwargs)
        return {
            "success": True,
            "feature_cols": "not-a-list",
            "training_parameter_snapshot": [],
            "feature_scope_by_trader": [],
            "feature_scope_signature_by_trader": [],
            "feature_scope_details_by_trader": [],
            "shared_dataset_build_reuse": [],
            "stock_behavior_preflight": [],
            "stock_selection_quality_summary_by_trader": [],
            "label_distribution_by_trader": [],
            "market_state_slice_diagnostics_by_trader": [],
            "models": {"not": "a-list"},
        }

    monkeypatch.setattr(lgbm_training_runtime, "_train_lgbm_ranker_models_from_ssot_daily_snapshots", _fake_train)
    monkeypatch.setattr(
        flow_helpers,
        "_resolve_research_lgbm_exact_split",
        lambda **_kwargs: {
            "exact_split_date_ranges": {
                "train": {"start": "2025-10-01", "end": "2026-03-31"},
                "val": {"start": "2026-04-01", "end": "2026-04-07"},
                "test": {"start": "2026-04-08", "end": "2026-04-14"},
            },
            "shared_dataset_source_start_yyyymmdd": "20251001",
            "label_lookahead_trading_days": 61,
        },
    )

    result = flow_helpers._run_lgbm_retrain(
        runtime_dir=Path("runtime_data"),
        model_dir=Path("models"),
        as_of_date="2026-04-13",
        trader_types=["stable"],
    )

    assert result["success"] is True
    assert result["feature_cols"] == []
    assert result["training_parameter_snapshot"] == {}
    assert result["feature_scope_by_trader"] == {}
    assert result["feature_scope_signature_by_trader"] == {}
    assert result["feature_scope_details_by_trader"] == {}
    assert result["shared_dataset_build_reuse"] == {}
    assert result["stock_behavior_preflight"] == {}
    assert result["stock_selection_quality_summary_by_trader"] == {}
    assert result["label_distribution_by_trader"] == {}
    assert result["market_state_slice_diagnostics_by_trader"] == {}
    assert result["models"] == []
    assert captured["exact_split_date_ranges"] == result["exact_split"]["exact_split_date_ranges"]
    assert captured["deployment_refit_all_mature_splits"] is False
    assert captured["shared_dataset_source_start_yyyymmdd"] == "20251001"
    assert captured["sample_time_decay_half_life_days"] == 42


def test_research_lgbm_exact_split_uses_same_mature_window_for_explorer_baseline_and_candidate(
    tmp_path: Path,
) -> None:
    from tools import stock_selector_quality_repair_flow_helpers as flow_helpers

    daily_dir = tmp_path / "daily"
    daily_dir.mkdir()
    start = date(2025, 9, 1)
    for offset in range(330):
        day = start + timedelta(days=offset)
        (daily_dir / f"{day:%Y%m%d}_stock_daily.csv").touch()

    baseline = flow_helpers._resolve_research_lgbm_exact_split(
        daily_dir=daily_dir,
        max_date_yyyymmdd="20260720",
        trader_types=["explorer"],
        label_spec_overrides_by_trader=None,
    )
    candidate = flow_helpers._resolve_research_lgbm_exact_split(
        daily_dir=daily_dir,
        max_date_yyyymmdd="20260720",
        trader_types=["explorer"],
        label_spec_overrides_by_trader={
            "explorer": {"label_family": "explorer_repair_short_confirmation_v1"}
        },
    )

    assert baseline["label_lookahead_trading_days"] == 61
    assert candidate["label_lookahead_trading_days"] == 61
    assert baseline["exact_split_date_ranges"] == candidate["exact_split_date_ranges"]
    assert baseline["shared_dataset_source_start_yyyymmdd"] == (
        baseline["exact_split_date_ranges"]["train"]["start"].replace("-", "")
    )


def test_run_stock_selector_quality_repair_updates_independent_factor_matrix(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    repair_tool = _repair_tool()
    runtime_dir, model_dir = _prepare_selector_repair_runtime(tmp_path)

    manifest_path = runtime_dir / "stock_selection_lgbm_ranker" / "2026-04-13_lgbm_ranker_manifest__demo_scope.json"
    manifest_payload = {
        "as_of_date": "2026-04-13",
        "job_id": "demo_scope",
        "training_profile_id": "profile_demo_scope",
        "feature_scope_by_trader": {
            "stable": "shared_scope_all_traders",
            "trend": "trend_minus_legacy_noise_keep_core_v1",
            "opportunistic": "shared_scope_all_traders",
            "explorer": "shared_scope_all_traders",
        },
        "feature_scope_signature_by_trader": {
            "stable": "shared_scope_all_traders",
            "trend": "gap_up_freq_20d_return_skew_20d",
            "opportunistic": "shared_scope_all_traders",
            "explorer": "shared_scope_all_traders",
        },
        "feature_scope_details_by_trader": {
            "trend": {
                "scope_id": "trend_minus_legacy_noise_keep_core_v1",
                "feature_scope_signature": "gap_up_freq_20d_return_skew_20d",
                "excluded_features": ["gap_up_freq_20d", "return_skew_20d"],
                "resolved_excluded_feature_names": ["gap_up_freq_20d", "return_skew_20d"],
                "feature_cols": ["return_20d", "trend_persistence_10d"],
            }
        },
        "scope_evidence_run_ids": ["pair_demo_scope_001"],
        "scope_decision_note": "trend 个性因子已验证改善",
        "models": [],
    }
    _write_json(manifest_path, manifest_payload)
    baseline_manifest_path = runtime_dir / "stock_selection_lgbm_ranker" / "2026-04-13_lgbm_ranker_manifest__baseline.json"
    baseline_quality_path = runtime_dir / "stock_selection_quality_history" / "demo_scope_baseline.json"
    _write_json(baseline_manifest_path, {"as_of_date": "2026-04-13", "models": []})
    _write_json(baseline_quality_path, {"by_trader": {"trend": {"topk_quality_by_horizon": {"20d": {"avg_return": 0.01}}}}})
    _write_json(
        runtime_dir / "stock_selector_factor_matrix.json",
        {
            "experiment_records": [
                {
                    "run_id": "baseline_ready",
                    "paired_control_run_id": "pair_demo_scope_001",
                    "paired_control_role": "baseline_shared",
                    "record_status": "retrained_reference",
                    "manifest_path": baseline_manifest_path.as_posix(),
                    "stock_selection_quality_history_path": baseline_quality_path.as_posix(),
                    "final_score_layer": {"ranking": ["trend"]},
                }
            ]
        },
    )

    monkeypatch.setattr(
        repair_tool,
        "_run_lgbm_retrain",
        lambda **kwargs: {
            "success": True,
            "manifest_path": str(manifest_path.as_posix()),
            "training_profile_id": "profile_demo_scope",
            "paired_control_run_id": "pair_demo_scope_001",
            "paired_control_role": "trend_only_delta",
            "stock_selection_quality_snapshot_path": "runtime_data/stock_selection_quality_last.json",
            "stock_selection_quality_frozen_snapshot_path": "runtime_data/stock_selection_quality_history/demo_scope.json",
            "stock_selection_quality_history_path": "runtime_data/stock_selection_quality_history/demo_scope.json",
            "stock_selection_quality_summary_by_trader": {},
            "models": [],
            "feature_scope_by_trader": manifest_payload["feature_scope_by_trader"],
        },
    )
    monkeypatch.setattr(
        repair_tool,
        "_adopt_manifest",
        lambda **kwargs: {
            "success": True,
            "manifest_path": str(manifest_path.as_posix()),
            "version_id_after": "selector_scope_v1",
            "current": {
                "version_id": "selector_scope_v1",
                "updated_at": "2026-04-16T22:00:00",
                "metadata": {
                    "manifest_path": str(manifest_path.as_posix()),
                    "feature_scope_by_trader": manifest_payload["feature_scope_by_trader"],
                    "feature_scope_signature_by_trader": manifest_payload["feature_scope_signature_by_trader"],
                    "scope_evidence_run_ids": manifest_payload["scope_evidence_run_ids"],
                    "scope_decision_note": manifest_payload["scope_decision_note"],
                    "note": "demo_adopt",
                },
            },
        },
    )

    out = _run_selector_repair(
        repair_tool,
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-04-13",
        run_retrain=True,
        auto_adopt=True,
        write=True,
        retrain_feature_scope_experiment="fscope_t",
        retrain_paired_control_run_id="pair_demo_scope_001",
    )

    matrix_path = runtime_dir / "stock_selector_factor_matrix.json"
    matrix = json.loads(matrix_path.read_text(encoding="utf-8"))
    assert matrix_path.exists()
    assert out["factor_matrix_path"] == matrix_path.as_posix()
    assert matrix["schema_version"] == "stock_selector_factor_matrix_v1"
    assert matrix["current_production"]["version_id"] == "selector_scope_v1"
    assert matrix["active_scopes_by_trader"]["trend"]["scope_id"] == "trend_minus_legacy_noise_keep_core_v1"
    assert matrix["active_scopes_by_trader"]["trend"]["excluded_features"] == ["gap_up_freq_20d", "return_skew_20d"]
    assert matrix["per_trader_scopes"]["trend"][0]["status"] == "active"
    assert matrix["experiment_records"][0]["record_status"] == "adopted"
    assert matrix["experiment_records"][0]["paired_control_run_id"] == "pair_demo_scope_001"
    assert "stock_selector_quality_repair_last.json" not in matrix["human_readable_contract"]


def test_rebuild_factor_matrix_from_history_returns_no_history_when_empty(tmp_path: Path) -> None:
    repair_tool = _repair_tool()
    runtime_dir = tmp_path / "runtime_data"
    history_dir = runtime_dir / "stock_selector_quality_repair_history"
    matrix_path = runtime_dir / "stock_selector_factor_matrix.json"

    out = repair_tool._rebuild_stock_selector_factor_matrix_from_history(
        matrix_path=matrix_path,
        runtime_dir=runtime_dir,
        repair_history_dir=history_dir,
    )

    assert out == {
        "schema_version": "stock_selector_factor_matrix_v1",
        "path": matrix_path.as_posix(),
        "status": "no_history",
        "history_reports_scanned": 0,
        "experiment_record_count": 0,
    }
    assert not matrix_path.exists()


def test_rebuild_factor_matrix_from_history_returns_failed_when_staging_missing(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    repair_tool = _repair_tool()
    runtime_dir = tmp_path / "runtime_data"
    history_dir = runtime_dir / "stock_selector_quality_repair_history"
    matrix_path = runtime_dir / "stock_selector_factor_matrix.json"
    _write_json(
        history_dir / "demo.json",
        {
            "run_id": "demo_failed_rebuild",
            "generated_at": "2026-04-13T00:00:00Z",
        },
    )

    monkeypatch.setattr(repair_tool, "_update_stock_selector_factor_matrix", lambda **_: {})

    out = repair_tool._rebuild_stock_selector_factor_matrix_from_history(
        matrix_path=matrix_path,
        runtime_dir=runtime_dir,
        repair_history_dir=history_dir,
    )

    assert out == {
        "schema_version": "stock_selector_factor_matrix_v1",
        "path": matrix_path.as_posix(),
        "status": "failed",
        "history_reports_scanned": 1,
        "experiment_record_count": 0,
        "error": "staging_matrix_missing_or_invalid",
    }
    assert not matrix_path.exists()


def test_rebuild_factor_matrix_from_history_records_pending_experiments(tmp_path: Path) -> None:
    repair_tool = _repair_tool()
    runtime_dir = tmp_path / "runtime_data"
    history_dir = runtime_dir / "stock_selector_quality_repair_history"
    manifest_path = runtime_dir / "stock_selection_lgbm_ranker" / "demo_pending_manifest.json"
    _write_json(
        manifest_path,
        {
            "training_profile_id": "profile_pending",
            "feature_scope_by_trader": {
                "stable": "shared_scope_all_traders",
                "trend": "shared_scope_all_traders",
                "opportunistic": "opportunistic_minus_amplitude_watch_v1",
                "explorer": "shared_scope_all_traders",
            },
            "feature_scope_signature_by_trader": {
                "stable": "shared_scope_all_traders",
                "trend": "shared_scope_all_traders",
                "opportunistic": "fx_amplitude_mean_20d",
                "explorer": "shared_scope_all_traders",
            },
            "feature_scope_details_by_trader": {
                "opportunistic": {
                    "scope_id": "opportunistic_minus_amplitude_watch_v1",
                    "feature_scope_signature": "fx_amplitude_mean_20d",
                    "excluded_features": ["amplitude_mean_20d"],
                    "resolved_excluded_feature_names": ["amplitude_mean_20d"],
                    "feature_cols": ["return_5d", "return_10d"],
                }
            },
        },
    )
    _write_json(
        history_dir / "2026-04-16__selector_quality_repair__baseline.json",
        {
            "run_id": "selector_quality_repair__baseline",
            "generated_at": "2026-04-16T09:00:00+00:00",
            "inputs": {"as_of_date": "2026-04-16"},
            "experiment_accounting": {
                "experiment_domain": "baseline_or_replay",
                "feature_delta_summary": {
                    "effective_scope_delta_traders": [],
                    "excluded_features": [],
                    "excluded_feature_groups": [],
                },
            },
            "retrain_result": {
                "success": True,
                "manifest_path": manifest_path.as_posix(),
                "training_profile_id": "profile_pending",
                "paired_control_run_id": "pair_pending",
                "paired_control_role": "baseline_shared",
            },
            "adopt_result": {"success": False},
        },
    )
    _write_json(
        history_dir / "2026-04-16__selector_quality_repair__pending.json",
        {
            "run_id": "selector_quality_repair__pending",
            "generated_at": "2026-04-16T10:00:00+00:00",
            "inputs": {"as_of_date": "2026-04-16"},
            "experiment_accounting": {
                "experiment_domain": "factor_domain",
                "feature_scope_experiment": "fscope_o",
                "feature_delta_summary": {
                    "effective_scope_delta_traders": ["opportunistic"],
                    "excluded_features": ["amplitude_mean_20d"],
                    "excluded_feature_groups": [],
                },
            },
            "retrain_result": {
                "success": True,
                "manifest_path": manifest_path.as_posix(),
                "training_profile_id": "profile_pending",
                "paired_control_run_id": "pair_pending",
                "paired_control_role": "opportunistic_only_delta",
            },
            "acceptance_summary": {
                "status": "weighted_money_soft_penalty",
                "final_score_layer": {
                    "status": "weighted_money_soft_penalty",
                    "by_trader": [
                        {
                            "trader_type": "opportunistic",
                            "weighted_total_score": -0.01,
                            "weighted_status": "negative",
                        }
                    ],
                },
            },
            "adopt_result": {"success": False},
        },
    )

    out = repair_tool._rebuild_stock_selector_factor_matrix_from_history(
        matrix_path=runtime_dir / "stock_selector_factor_matrix.json",
        runtime_dir=runtime_dir,
        repair_history_dir=history_dir,
    )

    matrix = json.loads((runtime_dir / "stock_selector_factor_matrix.json").read_text(encoding="utf-8"))
    assert out["status"] == "rebuilt"
    assert out["experiment_record_count"] == 2
    assert out["pending_review_count"] == 0
    assert {row["record_status"] for row in matrix["experiment_records"]} == {
        "retrained_reference",
        "tested_success_pending_review",
    }
    assert matrix["pending_review_experiments"] == []
    assert matrix["rejected_experiments"][0]["record_status"] == "old_pending_evidence_insufficient"
    assert matrix["rejected_experiments"][0]["paired_control_role"] == "opportunistic_only_delta"
    assert matrix["rejected_experiments"][0]["excluded_features"] == ["amplitude_mean_20d"]
    assert matrix["rejected_experiments"][0]["adoption_recommendation"] == (
        "do_not_adopt_until_complete_pair_exists"
    )

def test_factor_matrix_rebuild_splits_rejected_and_weak_observe_from_pending(tmp_path: Path) -> None:
    repair_tool = _repair_tool()
    runtime_dir = tmp_path / "runtime_data"
    history_dir = runtime_dir / "stock_selector_quality_repair_history"
    manifest_path = runtime_dir / "stock_selection_lgbm_ranker" / "demo_pending_manifest.json"
    _write_json(manifest_path, {"training_profile_id": "profile_pending"})

    def _report(
        *,
        name: str,
        generated_at: str,
        pair_id: str,
        role: str,
        trader: str,
        top10: float,
        total: float,
        label_domain_experiment: str = "",
    ) -> dict[str, Any]:
        return {
            "run_id": f"selector_quality_repair__{name}",
            "generated_at": generated_at,
            "inputs": {"as_of_date": "2026-04-23"},
            "experiment_accounting": {
                "experiment_domain": "label_domain" if label_domain_experiment else "baseline_or_replay",
                "label_domain_experiment": label_domain_experiment,
                "trader_label_domain_experiment": label_domain_experiment,
                "feature_delta_summary": {
                    "effective_scope_delta_traders": [],
                    "excluded_features": [],
                    "excluded_feature_groups": [],
                },
            },
            "paired_control_plan": {"target_traders": [trader] if role != "baseline_shared" else []},
            "retrain_result": {
                "success": True,
                "manifest_path": manifest_path.as_posix(),
                "training_profile_id": "profile_pending",
                "paired_control_run_id": pair_id,
                "paired_control_role": role,
                "stock_selection_quality_history_path": f"/app/runtime_data/{name}.json",
            },
            "acceptance_summary": {
                "status": "weighted_money_soft_penalty",
                "final_score_layer": {
                    "status": "weighted_money_soft_penalty",
                    "by_trader": [
                        {
                            "trader_type": trader,
                            "weighted_total_score": total,
                            "weighted_top10_avg_return": top10,
                        }
                    ],
                },
            },
            "adopt_result": {"success": False},
        }

    _write_json(
        history_dir / "2026-04-23__baseline_negative.json",
        _report(
            name="baseline_negative",
            generated_at="2026-04-23T00:00:00+00:00",
            pair_id="pair_negative",
            role="baseline_shared",
            trader="stable",
            top10=0.0405,
            total=0.0020,
        ),
    )
    _write_json(
        history_dir / "2026-04-23__candidate_negative.json",
        _report(
            name="candidate_negative",
            generated_at="2026-04-23T00:10:00+00:00",
            pair_id="pair_negative",
            role="stable_label_only_delta",
            trader="stable",
            top10=-0.0121,
            total=-0.0053,
            label_domain_experiment="selector_stable_high_certainty_trade_quality_v1",
        ),
    )
    _write_json(
        history_dir / "2026-04-23__baseline_weak.json",
        _report(
            name="baseline_weak",
            generated_at="2026-04-23T01:00:00+00:00",
            pair_id="pair_weak",
            role="baseline_shared",
            trader="explorer",
            top10=-0.0650,
            total=-0.0163,
        ),
    )
    _write_json(
        history_dir / "2026-04-23__candidate_weak.json",
        _report(
            name="candidate_weak",
            generated_at="2026-04-23T01:10:00+00:00",
            pair_id="pair_weak",
            role="explorer_label_only_delta",
            trader="explorer",
            top10=-0.0639,
            total=-0.0170,
            label_domain_experiment="selector_explorer_repair_confirmation_v1",
        ),
    )

    out = repair_tool._rebuild_stock_selector_factor_matrix_from_history(
        matrix_path=runtime_dir / "stock_selector_factor_matrix.json",
        runtime_dir=runtime_dir,
        repair_history_dir=history_dir,
    )

    matrix = json.loads((runtime_dir / "stock_selector_factor_matrix.json").read_text(encoding="utf-8"))
    rejected_statuses = {row["record_status"] for row in matrix["rejected_experiments"]}
    assert out["pending_review_count"] == 0
    assert matrix["pending_review_experiments"] == []
    assert "tested_rejected_do_not_adopt" in rejected_statuses
    assert "label_domain_evidence_weak_observe" in rejected_statuses
    assert {
        row["adoption_recommendation"]
        for row in matrix["rejected_experiments"]
    } == {"do_not_adopt", "design_next_hypothesis_or_keep_observing"}


def test_run_stock_selector_quality_repair_report_prefers_frozen_snapshot_path(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    repair_tool = _repair_tool()
    runtime_dir, model_dir = _prepare_selector_repair_runtime(tmp_path)

    monkeypatch.setattr(
        repair_tool,
        "_run_lgbm_retrain",
        lambda **kwargs: {
            "success": True,
            "manifest_path": "runtime_data/stock_selection_lgbm_ranker/demo.json",
            "training_profile_id": "profile_demo",
            "stock_selection_quality_snapshot_path": "runtime_data/stock_selection_quality_last.json",
            "stock_selection_quality_frozen_snapshot_path": "runtime_data/stock_selection_quality_history/demo_frozen.json",
            "stock_selection_quality_history_path": "runtime_data/stock_selection_quality_history/demo_history.json",
            "stock_selection_quality_summary_by_trader": {},
            "models": [],
        },
    )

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
    )

    assert out["stock_selection_quality_snapshot_path"] == "runtime_data/stock_selection_quality_last.json"
    assert out["stock_selection_quality_frozen_snapshot_path"] == "runtime_data/stock_selection_quality_history/demo_frozen.json"
    assert out["stock_selection_quality_history_path"] == "runtime_data/stock_selection_quality_history/demo_history.json"


def test_run_stock_selector_quality_repair_failed_retrain_does_not_fallback_to_old_quality(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    repair_tool = _repair_tool()
    runtime_dir = tmp_path / "runtime_data"
    model_dir = tmp_path / "models"
    model_dir.mkdir(parents=True, exist_ok=True)
    _write_json(
        runtime_dir / "stock_selection_quality_last.json",
        {
            "by_trader": {
                "stable": {
                    "topk_quality_by_horizon": {"20d": {"avg_return": 0.12}},
                    "rank_ic_by_horizon": {"20d": {"sample_days": 12, "rank_ic_mean": 0.1, "ic_ir": 0.2}},
                    "decile_spread_by_horizon": {"20d": {"spread": 0.1}},
                }
            }
        },
    )
    _write_json(runtime_dir / "stock_selection_quality_weekly_rollup_last.json", {"status": "ok"})
    _write_json(runtime_dir / "stock_selection_factor_governance_last.json", {"status": "ok", "group_rollups": []})
    _write_json(runtime_dir / "promotion_evidence_last.json", {"profitability_gate": {"status": "pass", "reason": "ok"}})

    monkeypatch.setattr(
        repair_tool,
        "_run_lgbm_retrain",
        lambda **kwargs: {
            "success": False,
            "error": "shared_dataset_build_incomplete",
            "manifest_path": "",
            "training_profile_id": "profile_demo",
            "stock_selection_quality_snapshot_path": "",
            "stock_selection_quality_frozen_snapshot_path": "",
            "stock_selection_quality_history_path": "",
            "stock_selection_quality_summary_by_trader": {},
            "models": [],
        },
    )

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
    )

    assert out["retrain_result"]["success"] is False
    assert out["acceptance_summary"]["status"] == "training_failed_no_fresh_quality"
    assert out["acceptance_summary"]["final_score_layer"]["ranking"] == []
    assert "shared_dataset_build_incomplete" in out["acceptance_summary"]["summary_line"]
    assert out["adopt_readiness"]["status"] == "blocked_artifact_incomplete"
    assert "当前不能 adopt" in out["adopt_readiness"]["headline"]


def test_run_stock_selector_quality_repair_blocks_candidate_when_baseline_incomplete(
    tmp_path: Path,
    monkeypatch: MonkeyPatch,
) -> None:
    repair_tool = _repair_tool()
    runtime_dir, model_dir = _prepare_selector_repair_runtime(tmp_path)
    _write_json(
        runtime_dir / "stock_selector_factor_matrix.json",
        {
            "experiment_records": [
                {
                    "run_id": "baseline_failed",
                    "paired_control_run_id": "pair_demo_incomplete",
                    "paired_control_role": "baseline_shared",
                    "record_status": "training_failed",
                    "manifest_path": "",
                    "stock_selection_quality_history_path": "",
                    "final_score_layer": {"ranking": []},
                }
            ]
        },
    )
    called = {"retrain": False}

    def _fake_retrain(**kwargs: object) -> JsonDict:
        called["retrain"] = True
        return _successful_retrain_result()

    monkeypatch.setattr(repair_tool, "_run_lgbm_retrain", _fake_retrain)

    out = _run_selector_repair(
        repair_tool,
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        run_retrain=True,
        retrain_trader_label_domain_experiment="selector_stable_return_first_compounding_v1",
        retrain_paired_control_run_id="pair_demo_incomplete",
    )

    assert called["retrain"] is False
    assert out["retrain_result"]["success"] is False
    assert out["retrain_result"]["error"] == "paired_control_baseline_guard_failed"
    assert out["retrain_result"]["paired_control_baseline_guard"]["blockers"] == [
        "baseline_training_failed",
        "baseline_manifest_missing",
        "baseline_quality_snapshot_missing",
        "baseline_final_score_missing",
    ]


def test_run_selector_quality_repair_guarded_execution_uses_flow_helper_hooks(
    tmp_path: Path,
    monkeypatch: MonkeyPatch,
) -> None:
    repair_tool = _repair_tool()
    captured: dict[str, Any] = {}

    def _fake_guarded_execution_with_hooks(**kwargs: object) -> tuple[JsonDict, JsonDict]:
        captured.update(kwargs)
        return {"success": True, "source": "retrain"}, {"success": True, "source": "adopt"}

    monkeypatch.setattr(
        repair_tool._selector_quality_repair_flow_helpers,
        "_run_selector_quality_repair_guarded_execution_with_hooks",
        _fake_guarded_execution_with_hooks,
    )

    retrain_result, adopt_result = repair_tool._run_selector_quality_repair_guarded_execution(
        runtime_dir=tmp_path / "runtime_data",
        model_dir=tmp_path / "models",
        manifest_path=None,
        as_of_date="2026-04-13",
        trader_types=["stable"],
        run_retrain=True,
        auto_adopt=True,
        env_tag="global",
        note="demo",
        retrain_exclude_feature_groups=["g1"],
        retrain_exclude_features=["f1"],
        retrain_new_feature_coverage_gate_mode="repair_soft_drop",
        retrain_max_date_yyyymmdd="20260413",
        retrain_context={"paired_control_plan": {"paired_control_run_id": "pair_demo"}},
        report_context={"factor_matrix_payload": {"schema_version": "demo"}},
    )

    assert retrain_result == {"success": True, "source": "retrain"}
    assert adopt_result == {"success": True, "source": "adopt"}
    assert captured["build_paired_control_baseline_guard_func"] is repair_tool._build_paired_control_baseline_guard
    assert captured["build_paired_control_baseline_guard_failure_result_func"] is (
        repair_tool._build_paired_control_baseline_guard_failure_result
    )
    assert captured["run_selector_quality_repair_execution_func"] is repair_tool._run_selector_quality_repair_execution
    assert captured["report_context"] == {"factor_matrix_payload": {"schema_version": "demo"}}


def test_run_stock_selector_quality_repair_uses_flow_helper_hook(
    tmp_path: Path,
    monkeypatch: MonkeyPatch,
) -> None:
    repair_tool = _repair_tool()
    captured: dict[str, Any] = {}

    def _fake_run_with_hooks(**kwargs: object) -> JsonDict:
        captured.update(kwargs)
        return {"status": "ok", "source": "flow_helper"}

    monkeypatch.setattr(
        repair_tool._selector_quality_repair_flow_helpers,
        "_run_stock_selector_quality_repair_with_hooks",
        _fake_run_with_hooks,
    )

    out = repair_tool.run_stock_selector_quality_repair(
        runtime_dir=tmp_path / "runtime_data",
        model_dir=tmp_path / "models",
        as_of_date="2026-04-13",
        trader_types=["stable"],
        refresh_training_manifest_snapshot=False,
        manifest_path=None,
        run_retrain=False,
        auto_adopt=False,
        env_tag="global",
        note="demo",
        write=False,
        retrain_exclude_feature_groups=["g1"],
        retrain_exclude_features=["f1"],
        retrain_feature_scope_spec_by_trader={"stable": {"include": ["a"]}},
        retrain_feature_scope_experiment="stable_plus",
        retrain_feature_set_experiment="demo_feature_set",
        retrain_feature_set_version="v1",
        retrain_label_spec_overrides_by_trader={"stable": {"label": "demo"}},
        retrain_shared_label_domain_experiment="shared_demo",
        retrain_trader_label_domain_experiment="trader_demo",
        retrain_research_trader_label_domain_experiment="research_demo",
        retrain_sample_time_decay_half_life_days=30,
        retrain_paired_control_run_id="pair_demo",
        retrain_paired_control_role="candidate",
        retrain_new_feature_coverage_gate_mode="repair_soft_drop",
        retrain_max_date_yyyymmdd="20260413",
        paired_control_history_keep_runs=3,
        alignment_mode="research-compare",
        request_source="unit-test",
    )

    assert out == {"status": "ok", "source": "flow_helper"}
    assert captured["runtime_dir"] == tmp_path / "runtime_data"
    assert captured["model_dir"] == tmp_path / "models"
    assert captured["trader_types"] == ["stable"]
    assert captured["retrain_feature_scope_spec_by_trader"] == {"stable": {"include": ["a"]}}
    assert captured["retrain_paired_control_run_id"] == "pair_demo"
    assert captured["paired_control_history_keep_runs"] == 3
    assert captured["alignment_mode"] == "research-compare"
    assert captured["request_source"] == "unit-test"
    assert captured["guarded_execution_func"] is repair_tool._run_selector_quality_repair_guarded_execution


def test_run_selector_quality_repair_adopt_step_passes_target_trader_types(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    repair_tool = _repair_tool()
    manifest_path = tmp_path / "manifest.json"
    _write_json(manifest_path, {"as_of_date": "2026-04-13", "models": []})
    captured: dict[str, Any] = {}

    def _fake_adopt(**kwargs: object) -> JsonDict:
        captured.update(kwargs)
        return {"success": True, "version_id_after": "selector_targeted"}

    monkeypatch.setattr(repair_tool, "_adopt_manifest", _fake_adopt)

    out = repair_tool._run_selector_quality_repair_adopt_step(
        manifest_path=manifest_path,
        retrain_result=None,
        auto_adopt=True,
        env_tag="global",
        note="demo",
        target_trader_types=["stable"],
    )

    assert out["version_id_after"] == "selector_targeted"
    assert captured["target_trader_types"] == ["stable"]


