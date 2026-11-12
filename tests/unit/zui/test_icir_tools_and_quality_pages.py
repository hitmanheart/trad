"""
文件路径：tests/unit/zui/test_icir_tools_and_quality_pages.py
文件名：test_icir_tools_and_quality_pages.py
文件职责：
- 验证工具总览与 ICIR 页面使用的只读数据服务；
- 验证页面工厂已注册新页面入口。
"""

from collections.abc import Mapping
from pathlib import Path
from typing import TypeGuard

import pytest

import zui.services.system_tools_data_service as data_service
from share.utils.structure_intent_runtime_resolver import FULLSCOPE_RELATIVE_PATH
from tests.fixtures.common import write_json_test_file
from zservices.preflight.structure_intent_phase1a_probe_service import OUT_MANIFEST_LAST
from zui.page_factory import PageFactory
from zui.pages.profit_path_diagnostics_page import (
    _SEAT_ROWS_COLUMN_LABELS,
    _SOURCE_LABELS as PROFIT_PATH_SOURCE_LABELS,
)


def _is_json_dict(value: object) -> TypeGuard[dict[str, object]]:
    return isinstance(value, dict) and all(isinstance(key, str) for key in value)


def _json_object(parent: Mapping[str, object], key: str) -> dict[str, object]:
    value = parent[key]
    assert _is_json_dict(value)
    return value


def _is_json_rows(value: object) -> TypeGuard[list[dict[str, object]]]:
    return isinstance(value, list) and all(_is_json_dict(row) for row in value)


def _json_rows(parent: Mapping[str, object], key: str) -> list[dict[str, object]]:
    value = parent[key]
    assert _is_json_rows(value)
    return value


def _json_string_list(parent: Mapping[str, object], key: str) -> list[str]:
    value = parent[key]
    assert isinstance(value, list) and all(isinstance(item, str) for item in value)
    return value


def test_get_tools_readme_snapshot_reads_registered_markdown(tmp_path, monkeypatch) -> None:
    tools_path = tmp_path / "tools" / "readme-tools.md"
    tools_path.parent.mkdir(parents=True, exist_ok=True)
    tools_path.write_text("# 工具目录\n\n- demo\n", encoding="utf-8")
    monkeypatch.setattr(data_service, "_resolve_project_file", lambda _path: tools_path)

    out = data_service.get_tools_readme_snapshot()

    assert out["status"] == "ready"
    assert "demo" in out["content"]
    assert out["path"].endswith("readme-tools.md")


def test_get_tools_readme_snapshot_keeps_fair25d_attribution_entry_visible(tmp_path, monkeypatch) -> None:
    tools_path = tmp_path / "tools" / "readme-tools.md"
    tools_path.parent.mkdir(parents=True, exist_ok=True)
    tools_path.write_text(
        "\n".join(
            [
                "# 工具目录",
                "",
                "  - `tools/run_fair25d_local_intent_shadow_attribution.py`",
                "    - 用途：fair25d 本地学习意图影子归因",
                "    - 推荐容器：`app`",
                "  - `tools/run_rl_training_from_schedule.py`",
                "    - 用途：正式训练入口",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(data_service, "_resolve_project_file", lambda _path: tools_path)

    out = data_service.get_tools_readme_snapshot()

    assert "run_fair25d_local_intent_shadow_attribution.py" in out["content"]
    assert "fair25d 本地学习意图影子归因" in out["content"]
    assert "run_rl_training_from_schedule.py" in out["content"]


def test_profit_path_seat_rows_column_labels_are_unique() -> None:
    labels = list(_SEAT_ROWS_COLUMN_LABELS.values())

    assert len(labels) == len(set(labels))


def test_build_stock_selection_quality_view_model_reads_snapshot(tmp_path, monkeypatch) -> None:
    snapshot_path = tmp_path / "runtime_data" / "stock_selection_quality_last.json"
    weekly_rollup_path = tmp_path / "runtime_data" / "stock_selection_quality_weekly_rollup_last.json"
    regime_slice_path = tmp_path / "runtime_data" / "stock_selection_quality_regime_slice_last.json"
    structure_intent_path = tmp_path / "runtime_data" / FULLSCOPE_RELATIVE_PATH
    factor_governance_path = tmp_path / "runtime_data" / "stock_selection_factor_governance_last.json"
    selector_quality_repair_path = tmp_path / "runtime_data" / "stock_selector_quality_repair_last.json"
    write_json_test_file(
        snapshot_path,
        {
            "as_of_date": "2026-04-05",
            "window_start": "2026-03-28",
            "window_end": "2026-04-04",
            "feature_set_version": "stock_selection_features_v5",
            "label_family_version": "label_v7",
            "training_profile_id": "profile_demo",
            "source": "stock_selection_history_live_scores",
            "execution_mode": "live_selector_history_topk_posterior",
            "canonical_horizons_days": [5, 10, 20, 60],
            "by_trader": {
                "stable": {
                    "candidate_pool_stats": {
                        "avg_candidate_count": 10.0,
                        "min_candidate_count": 10,
                        "max_candidate_count": 10,
                        "coverage_days": 2,
                    },
                    "rank_ic_by_horizon": {
                        "5d": {
                            "rank_ic_mean": 0.31,
                            "ic_ir": 2.2,
                            "positive_rate": 1.0,
                            "coverage": 1.0,
                            "sample_days": 2,
                        }
                    },
                    "decile_spread_by_horizon": {"5d": {"spread": 0.07}},
                    "topk_quality_by_horizon": {"5d": {"avg_return": 0.03, "q10_return": 0.01, "max_loss": -0.02}},
                    "feature_group_ic_by_horizon": {
                        "5d": {
                            "stock_daily_state": {
                                "feature_count": 2,
                                "rank_ic_mean": 0.2,
                                "ic_ir": 1.1,
                                "positive_rate": 1.0,
                            }
                        }
                    },
                    "ic_decay_summary": "5d=0.31 | decay=mixed",
                }
            },
            "metadata": {"quality_window_splits": ["val"]},
        },
    )
    write_json_test_file(
        weekly_rollup_path,
        {
            "status": "ok",
            "summary": {
                "included_snapshot_count": 3,
                "lane_snapshot_counts": {"real_weekly": 2, "replay_weekly": 1},
            },
            "weekly_rows": [
                {
                    "lane_label": "真实周度",
                    "week_key": "2026-W14",
                    "trader_type": "stable",
                    "horizon": "5d",
                    "rank_ic_mean": 0.28,
                }
            ],
            "window_summaries": [
                {
                    "lane_label": "真实周度",
                    "trader_type": "stable",
                    "horizon": "5d",
                    "weeks_requested": 4,
                    "avg_rank_ic_mean": 0.29,
                }
            ],
        },
    )
    write_json_test_file(
        regime_slice_path,
        {
            "status": "ok",
            "summary": {
                "included_snapshot_count": 2,
                "deduped_snapshot_count": 2,
                "slice_row_count": 1,
            },
            "kind_summaries": [
                {
                    "slice_kind_label": "市场环境",
                    "slice_value_count": 1,
                    "row_count": 1,
                    "avg_rank_ic_mean": 0.3,
                    "avg_ic_ir": 2.1,
                }
            ],
            "slice_rows": [
                {
                    "slice_kind_label": "市场环境",
                    "slice_value": "trend_up",
                    "trader_type": "stable",
                    "horizon": "5d",
                    "rank_ic_mean": 0.3,
                }
            ],
        },
    )
    write_json_test_file(
        structure_intent_path,
        {
            "status": "ready",
            "mode": "phase1b_scores",
            "research_only": True,
            "formal_use_allowed": False,
            "coverage_ratio": 0.75,
            "quality_status": "degraded",
            "missing_required_features": ["stock_behavior_missing_for_trade_date"],
            "producer_task_type": "structure_intent_report_refresh",
            "producer_trace_id": "trace-icir-1",
            "artifacts": {
                "report_last": (Path("runtime_data") / FULLSCOPE_RELATIVE_PATH).as_posix(),
                "manifest_last": OUT_MANIFEST_LAST.as_posix(),
            },
            "results": {
                "window_count_requested": 8,
                "window_count_ready": 6,
                "score_acceptance_read": {
                    "status": "passed",
                    "phase1c_allowed": True,
                    "score_rows": {
                        "pullback_quality": {
                            "high_bucket_sample_count": 22,
                            "very_low_bucket_sample_count": 18,
                            "mean_return_spread_5d_pct": 3.2,
                            "path_stat_confidence": 0.88,
                            "path_stat_confidence_bucket": "high",
                        },
                        "startup_strength": {
                            "high_bucket_sample_count": 20,
                            "very_low_bucket_sample_count": 16,
                            "mean_return_spread_5d_pct": 2.1,
                            "path_stat_confidence": 0.62,
                            "path_stat_confidence_bucket": "medium",
                        },
                        "distribution_risk_score": {
                            "high_bucket_sample_count": 19,
                            "very_low_bucket_sample_count": 21,
                            "mean_return_spread_5d_pct": -2.4,
                            "path_stat_confidence": 0.73,
                            "path_stat_confidence_bucket": "medium",
                        },
                        "breakdown_risk_score": {
                            "high_bucket_sample_count": 17,
                            "very_low_bucket_sample_count": 20,
                            "mean_return_spread_5d_pct": -1.8,
                            "path_stat_confidence": 0.31,
                            "path_stat_confidence_bucket": "low",
                        },
                    },
                },
            },
        },
    )
    write_json_test_file(
        factor_governance_path,
        {
            "status": "ok",
            "summary": {
                "feature_group_snapshot_count": 1,
                "group_rollup_count": 1,
                "claim_boundary": "只读",
            },
            "current_market_context": {
                "market_environment": "legacy_bull",
                "market_trend_direction": "legacy_up",
                "market_risk_level": "legacy_low",
                "probability_top1": "trend_up",
                "probability_top1_probability": 0.42,
                "probability_top2_margin": 0.08,
                "probability_market_top2_margin_scope": "legacy_cross_axis_five_label_compatibility",
                "probability_direction_top1": "trend_up",
                "probability_direction_top2_margin": 0.31,
                "probability_volatility_top1": "low_volatility",
                "probability_volatility_top2_margin": 0.44,
                "probability_combined_state": "trend_up+low_volatility",
                "probability_entropy": 1.31,
            },
            "group_rollups": [
                {
                    "group_name": "stock_daily_state",
                    "readonly_governance_code": "keep_observe",
                    "avg_rank_ic_mean": 0.04,
                    "avg_ic_ir": 0.8,
                    "latest_as_of_date": "2026-04-05",
                }
            ],
            "detail_rows": [
                {
                    "group_name": "stock_daily_state",
                    "trader_type": "stable",
                    "horizon": "5d",
                    "readonly_governance_code": "keep_observe",
                }
            ],
        },
    )
    write_json_test_file(
        selector_quality_repair_path,
        {
                "status": "review_required",
                "inputs": {
                    "paired_control_history_keep_runs": 6,
                    "retrain_effective_feature_scope_spec_by_trader": {
                        "scope_decision_note": "只改 stable，其余 trader 保持 shared baseline。",
                    }
                },
                "reference_classification": {
                    "reference_kind": "paired_control_formal_reference",
                },
                "paired_control_plan": {
                    "enabled": True,
                    "paired_control_role": "stable_only_delta",
                    "paired_control_run_id": "pair_demo_scope_001",
                    "target_trader": "stable",
                    "target_traders": [],
                },
                "acceptance_protocol": {
                    "version": "selector_money_first_v2",
                    "summary_line": "先看按 trader 风格加权的 5d/10d/20d/60d 真钱层，再看前排整体宽口径，再看整体股票池三档状态，回撤低权重，最后才看排序解释。",
                },
                "acceptance_summary": {
                    "status": "weighted_money_soft_penalty",
                    "summary_line": "整体股票池轻微偏弱，当前只允许继续观察，不直接 adopt。",
                    "weighted_money_layer": {
                        "by_trader": [
                            {
                                "trader_type": "stable",
                                "weighted_money_layer": {
                                    "weighted_top10_avg_return": 0.021,
                                    "status": "improving_or_flat",
                                },
                                "breadth_layer": {"status": "positive_or_flat"},
                                "pool_health_layer": {"status": "soft_penalty"},
                                "weighted_total_score": 0.013,
                            }
                        ]
                    },
                },
                "retrain_result": {
                    "training_parameter_snapshot": {
                        "scope_evidence_run_ids": ["scope_run_001"],
                    },
                    "feature_scope_by_trader": {
                        "stable": "stable_scope_v2",
                        "trend": "shared_scope_all_traders",
                    },
                    "feature_scope_details_by_trader": {
                        "stable": {
                            "excluded_feature_groups": ["stock_behavior_daily_frame"],
                            "excluded_features": ["crash_tail_ratio_20d"],
                            "fit_reason": "减少尾部噪声暴露",
                            "expected_money_improvement": "稳定型少踩大回撤票",
                            "risk_guardrail": "不能明显伤害 trend",
                        },
                        "trend": {
                            "excluded_feature_groups": [],
                            "excluded_features": [],
                        },
                    },
                },
                "intervention_summary": {
                    "severity": "warning",
                    "title": "当前建议人工介入修 selector。",
                    "summary": "stable 最近排序和 TopK 收益同时偏弱。",
                    "reasons": ["fundamental_snapshot 被标成拖后腿候选。"],
                    "next_actions": ["先看弱组，再决定是否重训 selector。"],
                },
                "paired_control_retention": {
                    "keep_run_count": 6,
                    "kept_paired_control_run_ids": ["pair_demo_scope_001"],
                    "pruned_shared_dataset_cache_dirs": [],
                },
        },
    )
    cache_root = tmp_path / "runtime_data" / "tmp" / "selector_quality_repair" / "shared_dataset_build_cache"
    cache_dir = cache_root / "pair_demo__12345678"
    cache_dir.mkdir(parents=True, exist_ok=True)
    (cache_dir / "demo.bin").write_bytes(b"a" * 2048)
    monkeypatch.setattr(
        data_service,
        "_resolve_project_file",
        lambda _path: selector_quality_repair_path
        if "stock_selector_quality_repair" in str(_path)
        else structure_intent_path
        if FULLSCOPE_RELATIVE_PATH.as_posix() in str(_path).replace("\\", "/")
        else factor_governance_path
        if "factor_governance" in str(_path)
        else regime_slice_path
        if "regime_slice" in str(_path)
        else weekly_rollup_path
        if "weekly_rollup" in str(_path)
        else snapshot_path,
    )

    out = data_service.build_stock_selection_quality_view_model()

    assert out["status"] == "ready"
    assert out["feature_set_lifecycle"] == "history_only"
    assert out["feature_set_history_only"] is True
    assert out["canonical_horizons"] == ["5d", "10d", "20d", "60d"]
    assert out["available_horizons"] == ["5d"]
    assert out["missing_horizons"] == ["10d", "20d", "60d"]
    source_human_summary = _json_object(out, "source_human_summary")
    assert source_human_summary["source_label"] == "正式 selector TopK 历史"
    horizon_hint = source_human_summary["horizon_hint"]
    assert isinstance(horizon_hint, str)
    assert "sample_days 不够" in horizon_hint
    assert _json_rows(out, "traders")[0]["trader_type"] == "stable"
    assert _json_rows(out, "horizons")[0]["rank_ic_mean"] == 0.31
    assert _json_rows(out, "feature_groups")[0]["group_name"] == "stock_daily_state"
    assert out["weekly_rollup_status"] == "ok"
    assert _json_rows(out, "weekly_rollup_windows")[0]["weeks_requested"] == 4
    assert _json_rows(out, "weekly_rollup_rows")[0]["lane_label"] == "真实周度"
    assert out["regime_slice_status"] == "ok"
    assert _json_rows(out, "regime_slice_kinds")[0]["slice_kind_label"] == "市场环境"
    assert _json_rows(out, "regime_slice_rows")[0]["slice_value"] == "trend_up"
    structure_intent_summary = _json_object(out, "structure_intent_summary")
    assert structure_intent_summary["status"] == "ready"
    assert structure_intent_summary["mode"] == "phase1b_scores"
    assert structure_intent_summary["phase1c_allowed"] is True
    assert structure_intent_summary["window_count_requested"] == 8
    assert structure_intent_summary["coverage_ratio"] == 0.75
    assert structure_intent_summary["quality_status"] == "degraded"
    assert structure_intent_summary["missing_required_features"] == ["stock_behavior_missing_for_trade_date"]
    score_rows = _json_object(structure_intent_summary, "score_rows")
    pullback_quality = _json_object(score_rows, "pullback_quality")
    assert pullback_quality["high_bucket_sample_count"] == 22
    assert _json_object(score_rows, "distribution_risk_score")["mean_return_spread_5d_pct"] == -2.4
    assert pullback_quality["path_stat_confidence"] == 0.88
    assert _json_object(score_rows, "breakdown_risk_score")["path_stat_confidence_bucket"] == "low"
    assert out["factor_governance_status"] == "ok"
    assert _json_rows(out, "factor_governance_groups")[0]["group_name"] == "stock_daily_state"
    assert _json_rows(out, "factor_governance_details")[0]["readonly_governance_code"] == "keep_observe"
    factor_governance_human_summary = _json_object(out, "factor_governance_human_summary")
    headline = factor_governance_human_summary["headline"]
    assert isinstance(headline, str)
    assert "继续研究谁" in headline
    assert "stock_daily_state" in _json_string_list(factor_governance_human_summary, "quick_takeaways")[0]
    market_context_summary = factor_governance_human_summary["market_context_summary"]
    assert isinstance(market_context_summary, str)
    assert "方向轴" in market_context_summary
    assert "兼容Top1" in market_context_summary
    assert "legacy_cross_axis_five_label_compatibility" in market_context_summary
    assert "旧 market_environment / trend / risk 只作历史兼容" in market_context_summary
    assert "legacy_bull" not in market_context_summary
    assert out["selector_quality_repair_status"] == "review_required"
    assert _json_object(out, "selector_acceptance_protocol")["version"] == "selector_money_first_v2"
    assert _json_object(out, "selector_acceptance_summary")["status"] == "weighted_money_soft_penalty"
    assert _json_rows(out, "selector_acceptance_rows")[0]["trader_type"] == "stable"
    selector_scope_summary = _json_object(out, "selector_scope_summary")
    assert selector_scope_summary["reference_kind"] == "paired_control_formal_reference"
    assert selector_scope_summary["paired_control_role"] == "stable_only_delta"
    assert _json_rows(out, "selector_scope_rows")[0]["trader_type"] == "stable"
    assert _json_rows(out, "selector_scope_rows")[0]["scope_id"] == "stable_scope_v2"
    selector_cache_summary = _json_object(out, "selector_cache_summary")
    assert selector_cache_summary["keep_run_count"] == 6
    assert selector_cache_summary["cache_dir_count"] == 1
    intervention_summary = _json_object(out, "intervention_summary")
    assert intervention_summary["severity"] == "warning"
    intervention_title = intervention_summary["title"]
    assert isinstance(intervention_title, str)
    assert "人工介入修 selector" in intervention_title


def test_factor_governance_hides_missing_market_context_without_affecting_groups() -> None:
    payload: dict[str, object] = {
        "status": "ok",
        "summary": {"group_rollup_count": 1},
        "current_market_context": {
            "probability_market_top1": "",
            "probability_market_top1_probability": 0.0,
            "probability_market_top2_margin": 0.0,
        },
        "group_rollups": [
            {
                "group_name": "stock_daily_state",
                "readonly_governance_code": "keep_observe",
                "avg_rank_ic_mean": 0.04,
                "avg_ic_ir": 0.8,
                "latest_as_of_date": "2026-04-05",
            }
        ],
    }

    out = data_service._build_factor_governance_human_summary(payload)

    assert out["market_context_summary"] == ""
    market_context_hidden_reason = out["market_context_hidden_reason"]
    assert isinstance(market_context_hidden_reason, str)
    assert "低置信" in market_context_hidden_reason
    assert _json_rows(out, "keep_observe_groups")[0]["group_name"] == "stock_daily_state"
    assert not any("市场上下文" in item for item in _json_string_list(out, "quick_takeaways"))


def test_build_production_aligned_replay_view_model_reads_runtime_and_history(tmp_path, monkeypatch) -> None:
    runtime_path = tmp_path / "runtime_data" / "production_aligned_replay_runtime.json"
    last_path = tmp_path / "runtime_data" / "production_aligned_replay_last.json"
    history_dir = tmp_path / "runtime_data" / "production_aligned_replay_history"
    lock_path = tmp_path / "runtime_data" / "locks" / "production_aligned_replay.lock"
    snapshot_root = tmp_path / "runtime_data" / "stock_selection_history"
    plan_root = tmp_path / "reports" / "trader_plans"
    runtime_path.parent.mkdir(parents=True, exist_ok=True)
    history_dir.mkdir(parents=True, exist_ok=True)
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    snapshot_root.mkdir(parents=True, exist_ok=True)
    (snapshot_root / "2026-04-01_stock_selection_by_trader.json").write_text("{}", encoding="utf-8")
    (snapshot_root / "2026-04-03_stock_selection_by_trader.json").write_text("{}", encoding="utf-8")
    (plan_root / "2026-04-02").mkdir(parents=True, exist_ok=True)
    (plan_root / "2026-04-03").mkdir(parents=True, exist_ok=True)
    write_json_test_file(
        runtime_path,
        {"status": "ok", "phase": "finished", "progress": {"completed_windows": 1}},
    )
    write_json_test_file(
        last_path,
        {
            "status": "ok",
            "duration_seconds": 12.3,
            "request": {
                "start_date": "2026-04-02",
                "end_date": "2026-04-03",
                "replay_mode": "rebuild_all_with_current_incumbents",
                "window_sampling": "latest_only",
            },
            "results": {"offline_eval_replay": {"resume_hits": 1}},
            "artifacts": {"history": "runtime_data/production_aligned_replay_history/demo.json"},
        },
    )
    write_json_test_file(
        history_dir / "demo.json",
        {
            "generated_at": "2026-04-07T10:00:00+00:00",
            "status": "ok",
            "request": {
                "start_date": "2026-04-02",
                "end_date": "2026-04-03",
                "replay_mode": "rebuild_all_with_current_incumbents",
                "window_sampling": "latest_only",
            },
            "results": {"effective_plan_root": "runtime_data/production_aligned_replay_generated_plans/demo"},
        },
    )

    def _resolve(relative_path: str):
        mapping = {
            "runtime_data/production_aligned_replay_runtime.json": runtime_path,
            "runtime_data/production_aligned_replay_last.json": last_path,
            "runtime_data/production_aligned_replay_history": history_dir,
            "runtime_data/locks/production_aligned_replay.lock": lock_path,
            "runtime_data/stock_selection_history": snapshot_root,
            "reports/trader_plans": plan_root,
        }
        return mapping[str(relative_path)]

    monkeypatch.setattr(data_service, "_resolve_project_file", _resolve)

    out = data_service.build_production_aligned_replay_view_model()

    assert out["status"] == "idle"
    assert out["runtime_is_active"] is False
    assert _json_object(out, "runtime") == {}
    assert out["default_start_date"] == "2026-04-01"
    assert out["default_end_date"] == "2026-04-03"
    assert _json_rows(out, "history_rows")[0]["replay_mode"] == "rebuild_all_with_current_incumbents"
    assert _json_object(out, "last")["duration_seconds"] == 12.3

    write_json_test_file(runtime_path, {"status": "running", "phase": "replay"})
    lock_path.write_text("active", encoding="utf-8")
    active = data_service.build_production_aligned_replay_view_model()
    assert active["status"] == "running"
    assert active["runtime_is_active"] is True
    assert _json_object(active, "runtime")["status"] == "running"


def test_extract_snapshot_history_bounds_skips_invalid_snapshot_dates(tmp_path) -> None:
    snapshot_root = tmp_path / "runtime_data" / "stock_selection_history"
    snapshot_root.mkdir(parents=True, exist_ok=True)
    (snapshot_root / "bad_stock_selection_by_trader.json").write_text("{}", encoding="utf-8")
    (snapshot_root / "2026-04-03_stock_selection_by_trader.json").write_text("{}", encoding="utf-8")
    (snapshot_root / "2026-04-01_stock_selection_by_trader.json").write_text("{}", encoding="utf-8")

    out = data_service._extract_snapshot_history_bounds(snapshot_root)

    assert out == {
        "status": "ready",
        "first_date": "2026-04-01",
        "last_date": "2026-04-03",
        "count": 2,
    }


def test_extract_plan_root_bounds_skips_invalid_plan_dirs(tmp_path) -> None:
    plan_root = tmp_path / "reports" / "trader_plans"
    (plan_root / "notes").mkdir(parents=True, exist_ok=True)
    (plan_root / "2026-04-03").mkdir(parents=True, exist_ok=True)
    (plan_root / "2026-04-02").mkdir(parents=True, exist_ok=True)
    (plan_root / "demo.txt").write_text("ignored", encoding="utf-8")

    out = data_service._extract_plan_root_bounds(plan_root)

    assert out == {
        "status": "ready",
        "first_date": "2026-04-02",
        "last_date": "2026-04-03",
        "count": 2,
    }


def test_build_production_aligned_replay_report_detail_reads_window_rows_and_sample_plan(tmp_path) -> None:
    history_path = tmp_path / "runtime_data" / "production_aligned_replay_history" / "demo.json"
    plan_path = tmp_path / "runtime_data" / "production_aligned_replay_generated_plans" / "demo_fp" / "2026-04-03" / "trading_plan_default.json"
    stable_plan_path = tmp_path / "runtime_data" / "production_aligned_replay_generated_plans" / "demo_fp" / "2026-04-03" / "trading_plan_stable.json"
    offline_eval_history_path = tmp_path / "runtime_data" / "trading_plan_offline_eval_history" / "2026-04-03_demo.json"
    history_path.parent.mkdir(parents=True, exist_ok=True)
    plan_path.parent.mkdir(parents=True, exist_ok=True)
    stable_plan_path.parent.mkdir(parents=True, exist_ok=True)
    offline_eval_history_path.parent.mkdir(parents=True, exist_ok=True)

    write_json_test_file(
        plan_path,
        {
            "trading_plan": {"orders": [], "status": "ok"},
            "signals": [
                {
                    "symbol": "AAA.SZ",
                    "owner_trader": "stable",
                    "seat_id": "stable",
                    "target_position": 0.10,
                    "local_intended_target_position_before_position_sizing": 0.12,
                    "current_position": 0.02,
                    "delta_target_position": 0.10,
                    "local_urgency_before_rebalance_scheduler": 0.88,
                    "local_urgency_source": "learning_intent_successor_v1",
                    "learning_intent_behavior_source": "learning_intent_successor_v1",
                    "seat_budget_ok": True,
                    "seat_action_mode": "active_buy",
                    "decision_source": "trader_rl_incumbent_serving",
                    "rl_artifact_id": "artifact-stable-001",
                    "rl_manifest_path": "runtime_data/training_runs/rl_stable_001/manifest.json",
                    "policy_entry_score_source": "trader_rl_serving_composite_v1",
                    "rl_signature_summary": {"feature_set_id": "d1_feature_v9"},
                }
            ],
            "diagnostics": {"position_sizing": {"mode_effective": "kelly_cap_only"}},
        },
    )
    write_json_test_file(
        history_path,
        {
            "generated_at": "2026-04-07T10:00:00+00:00",
            "status": "ok",
            "summary": "demo summary",
            "request": {
                "start_date": "2026-04-02",
                "end_date": "2026-04-03",
                "replay_mode": "rebuild_all_with_current_incumbents",
                "window_sampling": "latest_only",
            },
            "results": {
                "effective_plan_root": str(
                    (tmp_path / "runtime_data" / "production_aligned_replay_generated_plans" / "demo_fp").as_posix()
                ),
                "selected_window_ends": ["2026-04-03"],
                "offline_eval_replay": {
                    "items": [
                        {
                            "window_end": "2026-04-03",
                            "status": "ok",
                            "summary": "window ok",
                            "artifacts": {
                                "history": str(offline_eval_history_path.as_posix()),
                            },
                            "resumed": False,
                        }
                    ]
                },
            },
        },
    )
    write_json_test_file(
        offline_eval_history_path,
        {
            "inputs": {"artifact_identity": "formal_official_historical"},
            "results": {
                "default__20": {
                    "trader_type": "default",
                    "horizon": 20,
                    "window_start": "2026-03-10",
                    "window_end": "2026-04-03",
                    "candidate": {
                        "raw": {"start_date": "2026-03-10", "end_date": "2026-04-03", "daily_returns": [0.01, -0.005, 0.02]},
                        "metrics": {"success": True, "total_return": 0.0249, "max_drawdown": -0.03, "trade_count": 5},
                        "execution_diagnostics": {"cash_utilization": {"avg_invested_ratio": 0.64}},
                    },
                },
                "stable__20": {
                    "trader_type": "stable",
                    "horizon": 20,
                    "window_start": "2026-03-10",
                    "window_end": "2026-04-03",
                    "candidate": {
                        "raw": {"start_date": "2026-03-10", "end_date": "2026-04-03", "daily_returns": [0.02, 0.0, 0.01]},
                        "metrics": {"success": True, "total_return": 0.0302, "max_drawdown": -0.02, "trade_count": 4},
                        "execution_diagnostics": {"cash_utilization": {"avg_invested_ratio": 0.52}},
                    },
                },
            }
        },
    )

    out = data_service.build_production_aligned_replay_report_detail(str(history_path.as_posix()))
    write_json_test_file(
        stable_plan_path,
        {
            "trading_plan": {"orders": [], "status": "ok"},
            "signals": [
                {
                    "symbol": "BBB.SZ",
                    "owner_trader": "stable",
                    "seat_id": "stable",
                    "target_position": 0.08,
                    "local_intended_target_position_before_position_sizing": 0.09,
                    "current_position": 0.01,
                    "delta_target_position": 0.08,
                    "local_urgency_before_rebalance_scheduler": 0.81,
                    "local_urgency_source": "learning_intent_successor_v1",
                    "learning_intent_behavior_source": "learning_intent_successor_v1",
                    "seat_budget_ok": True,
                    "seat_action_mode": "active_buy",
                    "decision_source": "trader_rl_incumbent_serving",
                    "rl_artifact_id": "artifact-stable-002",
                    "rl_manifest_path": "runtime_data/training_runs/rl_stable_002/manifest.json",
                    "policy_entry_score_source": "trader_rl_serving_composite_v1",
                    "rl_signature_summary": {"feature_set_id": "d1_feature_v9"},
                }
            ],
            "diagnostics": {"position_sizing": {"mode_effective": "kelly_cap_only"}},
        },
    )
    stable_out = data_service.build_production_aligned_replay_report_detail(
        str(history_path.as_posix()),
        sample_trader_type="stable",
    )

    assert out["status"] == "ready"
    assert out["offline_eval_artifact_status"] == "ok"
    assert out["summary"] == "demo summary"
    assert out["sample_window_end"] == "2026-04-03"
    assert out["sample_plan_status"] == "ready"
    assert _json_rows(out, "window_rows")[0]["window_end"] == "2026-04-03"
    assert _json_rows(out, "window_rows")[0]["summary"] == "window ok"
    assert _json_rows(_json_object(out, "sample_plan"), "signals")[0]["symbol"] == "AAA.SZ"
    assert out["compare_horizon_days"] == 20
    compare_rows = _json_rows(out, "compare_rows")
    assert compare_rows[0]["角色"] == "团队融合(default)"
    assert compare_rows[0]["近20交易日最终收益（含成本）"] == "2.49%"
    assert compare_rows[0]["平均仓位"] == "64.00%"
    assert compare_rows[0]["学习意图仓位"] == "12.00%"
    assert compare_rows[0]["意图来源"] == "候选学习意图v1（仅隔离对照）"
    assert compare_rows[1]["角色"] == "稳健席位(stable)"
    assert compare_rows[1]["近20交易日最终收益（含成本）"] == "3.02%"
    assert compare_rows[1]["平均仓位"] == "52.00%"
    curve_rows = _json_rows(out, "curve_rows")
    assert any(row["role"] == "团队融合(default)" for row in curve_rows)
    assert any(row["role"] == "稳健席位(stable)" for row in curve_rows)
    assert stable_out["sample_trader_type"] == "stable"
    assert stable_out["sample_plan_status"] == "ready"
    assert _json_rows(_json_object(stable_out, "sample_plan"), "signals")[0]["symbol"] == "BBB.SZ"
    stable_sample_plan_path = stable_out["sample_plan_path"]
    assert isinstance(stable_sample_plan_path, str)
    assert stable_sample_plan_path.endswith("trading_plan_stable.json")


@pytest.mark.parametrize("case", ["snapshot_only", "missing_history", "missing_identity", "invalid_identity"])
def test_replay_history_detail_does_not_display_unverified_scorecard(tmp_path, case: str) -> None:
    scorecard_path = tmp_path / "scorecard.json"
    scorecard: dict[str, object] = {
        "inputs": {"artifact_identity": "formal_official_historical"},
        "results": {
            "default__20": {
                "candidate": {"metrics": {"total_return": 0.1, "success": True}},
            },
        },
    }
    if case == "missing_identity":
        scorecard.pop("inputs")
    elif case == "invalid_identity":
        scorecard["inputs"] = {"artifact_identity": "not_a_known_identity"}
    write_json_test_file(scorecard_path, scorecard)
    artifacts = {"history": scorecard_path.as_posix()}
    if case == "snapshot_only":
        artifacts = {"research_snapshot": scorecard_path.as_posix()}
    elif case == "missing_history":
        artifacts = {
            "history": (tmp_path / "missing.json").as_posix(),
            "research_snapshot": scorecard_path.as_posix(),
        }
    report_path = tmp_path / "replay.json"
    write_json_test_file(
        report_path,
        {
            "status": "ok",
            "results": {
                "selected_window_ends": ["2026-04-03"],
                "offline_eval_replay": {
                    "items": [{"window_end": "2026-04-03", "artifacts": artifacts}],
                },
            },
        },
    )

    result = data_service.build_production_aligned_replay_report_detail(report_path.as_posix())

    assert result["status"] == "ready"
    assert result["offline_eval_artifact_status"] == "unavailable"
    assert result["offline_eval_artifact_reason"] == "offline_eval_artifact_for_view_missing"
    assert result["compare_rows"] == []
    assert result["curve_rows"] == []
    assert result["compare_available_role_count"] == 0


def test_page_factory_registers_tools_catalog_icir_and_production_replay_pages() -> None:
    factory = PageFactory()
    pages = factory.get_available_pages()

    assert "tools_catalog" in pages
    assert "stock_selection_quality" in pages
    assert "production_replay" in pages


def test_build_profit_path_diagnostics_view_model_reads_snapshot(tmp_path, monkeypatch) -> None:
    latest_path = tmp_path / "runtime_data" / "profit_path_diagnostics_last.json"
    scene_dir = tmp_path / "runtime_data" / "profit_path_diagnostics_scene_last"
    scene_path = scene_dir / "official_offline_eval_latest.json"
    history_dir = tmp_path / "runtime_data" / "profit_path_diagnostics_history"
    history_dir.mkdir(parents=True, exist_ok=True)
    write_json_test_file(
        scene_path,
        {
            "status": "ok",
            "generated_at": "2026-04-09T10:00:00+00:00",
            "scene_type": "official_offline_eval_latest",
            "window_end": "2026-04-08",
            "summary": {"headline": "team 近窗收益=0.0200"},
            "results": {
                "team_value_add": {"status": "ready", "role_rows": [{"role": "default"}]},
                "trader_style_authenticity": {"rows": [{"trader_type": "stable"}]},
                "buy_path_dilution": {"rows": [{"symbol": "000001.SZ"}]},
                "seat_capacity_pressure": {"rows": [{"trader_type": "stable"}]},
                "behavior_quality_watch": {"recommendation_reason": "profitability_gate_failed"},
            },
            "diagnostics": {"missing_inputs": []},
        },
    )
    write_json_test_file(latest_path, {})
    write_json_test_file(
        history_dir / "2026-04-08_profit_path_diagnostics__official_offline_eval_latest.json",
        {
            "generated_at": "2026-04-09T10:00:00+00:00",
            "scene_type": "official_offline_eval_latest",
            "window_end": "2026-04-08",
            "status": "ok",
            "summary": {"headline": "team 近窗收益=0.0200"},
        },
    )

    monkeypatch.setattr(
        data_service,
        "_resolve_project_file",
        lambda _path: (
            history_dir
            if "profit_path_diagnostics_history" in str(_path)
            else scene_path
            if "profit_path_diagnostics_scene_last/official_offline_eval_latest.json" in str(_path)
            else latest_path
        ),
    )

    out = data_service.build_profit_path_diagnostics_view_model(scene_type="official_offline_eval_latest")

    assert out["status"] == "ok"
    assert _json_rows(_json_object(out, "team_value_add"), "role_rows")[0]["role"] == "default"
    assert _json_rows(_json_object(out, "trader_style_authenticity"), "rows")[0]["trader_type"] == "stable"
    assert _json_rows(out, "history_rows")[0]["scene_type"] == "official_offline_eval_latest"


def test_page_factory_registers_profit_path_diagnostics_page() -> None:
    factory = PageFactory()
    pages = factory.get_available_pages()

    assert "profit_path_diagnostics" in pages
    assert pages["profit_path_diagnostics"]["title"] == "赚钱诊断"


def test_profit_path_diagnostics_page_uses_light_formal_source_labels() -> None:
    assert PROFIT_PATH_SOURCE_LABELS["learning_intent_successor_v1"] == "候选学习意图v1（仅隔离对照）"
    assert PROFIT_PATH_SOURCE_LABELS["learning_intent_successor_candidate_outputs"] == "候选学习意图输出（只读）"
    assert (
        PROFIT_PATH_SOURCE_LABELS["learning_intent_independent_producer_shadow_v1"]
        == "独立学习意图影子源v1（当前正式读口）"
    )
