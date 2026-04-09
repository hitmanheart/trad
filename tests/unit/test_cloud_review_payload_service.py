"""
文件路径：tests/unit/test_cloud_review_payload_service.py
文件名：test_cloud_review_payload_service.py
文件职责：保护云端 AI 只读输入打包器的最小契约，避免后续重新拼第二套输入链。
"""

from __future__ import annotations

import json
from pathlib import Path

from zservices.preflight.cloud_review_payload_service import (
    describe_cloud_review_scene,
    generate_cloud_review_payload,
    get_cloud_review_scene_catalog,
    humanize_cloud_review_scene,
    resolve_cloud_review_producer_task_type,
)


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def test_generate_cloud_review_payload_reads_required_artifacts_and_writes_test_root(tmp_path: Path) -> None:
    input_root = tmp_path / "runtime_data"
    output_root = tmp_path / "runtime_data" / "test"
    prompt_path = tmp_path / "config" / "prompts" / "cloud_review_reasoning_v1.json"

    _write_json(
        input_root / "review" / "review_case_pack_last.json",
        {"case_meta": {"as_of_date": "2026-03-28", "source_lane": "real"}, "local_hypothesis_candidates": []},
    )
    _write_json(
        input_root / "review" / "review_memory_last.json",
        {
            "as_of_date": "2026-03-28",
            "active_experience_warnings": [{"code": "x"}],
            "pattern_memory": [
                {
                    "code": "x",
                    "first_hit_date": "2026-03-20",
                    "real_hit_count": 1,
                    "paper_hit_count": 1,
                    "research_hit_count": 0,
                    "evidence_strength": "real_supported",
                    "promotion_status": "promoted_warning",
                }
            ],
        },
    )
    _write_json(
        input_root / "review" / "strategy_quality_last.json",
        {"as_of_date": "2026-03-28", "top_issue_codes": [{"code": "y"}]},
    )
    _write_json(
        input_root / "stock_selection_quality_last.json",
        {
            "as_of_date": "2026-03-28",
            "source": "candidate_history_live_scores",
            "by_trader": {"stable": {"status": "ready"}},
        },
    )
    _write_json(
        input_root / "stock_selection_quality_weekly_rollup_last.json",
        {"as_of_date": "2026-03-28", "status": "ok"},
    )
    _write_json(
        input_root / "stock_selection_quality_regime_slice_last.json",
        {"as_of_date": "2026-03-28", "status": "ok"},
    )
    _write_json(
        input_root / "stock_selection_factor_governance_last.json",
        {"as_of_date": "2026-03-28", "status": "ok"},
    )
    _write_json(input_root / "trading_plan_brief_last.json", {"as_of_date": "2026-03-28", "status": "ok"})
    _write_json(
        input_root / "market_env_regime_similarity_last.json",
        {"as_of_date": "2026-03-28", "status": "ok"},
    )
    _write_json(
        prompt_path,
        {
            "schema_version": "cloud_review_prompt_v1",
            "name": "cloud_review_reasoning_v1",
            "system_prompt": "system",
            "user_prompt_template": "payload={payload_json}",
        },
    )

    payload = generate_cloud_review_payload(
        input_root=input_root,
        output_root=output_root,
        prompt_path=prompt_path,
        write=True,
    )

    assert payload["status"] == "ok"
    assert payload["read_only"] is True
    assert payload["as_of_date"] == "2026-03-28"
    assert payload["review_request"]["evidence_priority"] == ["real", "paper", "backfill", "replay"]
    assert payload["prompt_contract"]["name"] == "cloud_review_reasoning_v1"
    assert "payload=" in payload["prompt_bundle"]["user_prompt"]
    assert set(payload["artifacts"].keys()) == {
        "review_case_pack",
        "review_memory",
        "strategy_quality",
        "stock_selection_quality",
        "stock_selection_quality_weekly_rollup",
        "stock_selection_quality_regime_slice",
        "stock_selection_factor_governance",
        "trading_plan_brief",
        "market_env_regime_similarity",
    }
    assert payload["artifacts"]["stock_selection_quality"]["source"] == "candidate_history_live_scores"
    assert payload["artifacts"]["review_memory"]["pattern_memory"][0]["promotion_status"] == "promoted_warning"
    assert payload["artifacts"]["review_memory"]["pattern_memory"][0]["evidence_strength"] == "real_supported"
    assert (output_root / "review" / "cloud_review_payload_last.json").exists()
    assert not (tmp_path / "runtime_data" / "review" / "cloud_review_payload_last.json").exists()


def test_generate_cloud_review_payload_fail_closed_on_missing_required_inputs(tmp_path: Path) -> None:
    input_root = tmp_path / "runtime_data"
    output_root = tmp_path / "runtime_data" / "test"
    prompt_path = tmp_path / "config" / "prompts" / "cloud_review_reasoning_v1.json"
    _write_json(
        input_root / "review" / "review_case_pack_last.json",
        {"case_meta": {"as_of_date": "2026-03-28", "source_lane": "real"}},
    )
    _write_json(
        prompt_path,
        {
            "schema_version": "cloud_review_prompt_v1",
            "name": "cloud_review_reasoning_v1",
            "system_prompt": "system",
            "user_prompt_template": "payload={payload_json}",
        },
    )

    payload = generate_cloud_review_payload(
        input_root=input_root,
        output_root=output_root,
        prompt_path=prompt_path,
        write=True,
    )

    assert payload["status"] == "missing_required_inputs"
    assert payload["missing_required_inputs"] == ["review_memory", "strategy_quality"]
    assert (output_root / "review" / "cloud_review_payload_last.json").exists()


def test_generate_cloud_review_payload_supports_training_post_eval_scene(tmp_path: Path) -> None:
    input_root = tmp_path / "runtime_data"
    output_root = tmp_path / "runtime_data" / "test"
    prompt_path = tmp_path / "config" / "prompts" / "cloud_review_reasoning_v1.json"

    _write_json(
        input_root / "review" / "review_case_pack_last.json",
        {"case_meta": {"as_of_date": "2026-03-28", "source_lane": "real", "case_id": "case-training"}},
    )
    _write_json(input_root / "review" / "review_memory_last.json", {"as_of_date": "2026-03-28"})
    _write_json(input_root / "review" / "strategy_quality_last.json", {"as_of_date": "2026-03-28"})
    _write_json(
        input_root / "tmp" / "rl_high_budget_training_last.json",
        {
            "status": "ok",
            "tool": "run_rl_training",
            "started_at_utc": "2026-03-27T01:00:00+00:00",
            "finished_at_utc": "2026-03-28T02:00:00+00:00",
            "trader_types": ["stable", "trend"],
        },
    )
    (input_root / "training_history.json").write_text(
        json.dumps(
            [
                {
                    "trainer": "trader_rl_runtime",
                    "trader_type": "stable",
                    "timestamp": "2026-03-28T02:00:00+00:00",
                    "status": "ok",
                    "run_id": "run-stable",
                    "manifest_path": "runtime_data/models/rl/stable/manifest.json",
                    "metadata": {
                        "design_version": "d1",
                        "reward_mode": "log_return_net_fee",
                        "observation_schema_version": "d1_observation_v5",
                    },
                }
            ],
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    _write_json(
        input_root / "stock_selection_quality_last.json",
        {
            "as_of_date": "2026-03-28",
            "source": "training_manifest_full_features",
            "feature_group_ic": [{"group_name": "stock_daily_state", "ic_mean": 0.03}],
        },
    )
    _write_json(
        input_root / "stock_selection_quality_weekly_rollup_last.json",
        {"as_of_date": "2026-03-28", "status": "ok"},
    )
    _write_json(
        input_root / "stock_selection_quality_regime_slice_last.json",
        {"as_of_date": "2026-03-28", "status": "ok"},
    )
    _write_json(
        input_root / "trading_plan_offline_eval_last.json",
        {
            "generated_at": "2026-03-28T03:00:00+00:00",
            "window_end": "2026-03-28",
            "summary": "training_post_eval offline summary",
            "results": {
                "stable__60": {
                    "trader_type": "stable",
                    "horizon": 60,
                    "window_start": "2026-01-01",
                    "window_end": "2026-03-28",
                    "plan_coverage_ratio": 0.92,
                    "candidate": {
                        "metrics": {
                            "success": True,
                            "total_return": 0.11,
                            "sharpe_ratio": 1.2,
                            "max_drawdown": -0.08,
                            "win_rate": 0.58,
                            "profit_factor": 1.4,
                            "trade_count": 9,
                        }
                    },
                    "candidate_governed": {"metrics": {"success": False, "reason": "governed_missing"}},
                    "baselines": {
                        "equal_weight": {
                            "metrics": {
                                "success": True,
                                "total_return": 0.05,
                                "sharpe_ratio": 0.7,
                                "max_drawdown": -0.10,
                                "win_rate": 0.52,
                                "profit_factor": 1.1,
                                "trade_count": 9,
                            }
                        }
                    },
                }
            },
        },
    )
    _write_json(
        input_root / "promotion_evidence_last.json",
        {
            "generated_at": "2026-03-28T03:05:00+00:00",
            "summary": {"traders_total": 4, "traders_with_governed": 1, "avg_gov_minus_cand_ret": 0.01},
            "recommendation": {
                "status": "pending_review",
                "decision": "continue_observe",
                "reason": "needs_more_real_windows",
                "blockers": ["real_windows_not_enough"],
            },
            "profitability_gate": {"status": "pass", "reason": "candidate_beats_equal_weight"},
            "execution_sanity": {
                "status": "warn",
                "summary": {
                    "orders_total": 10,
                    "orders_rejected": 1,
                    "cash_constrained_partial_fill": 0,
                    "top_rejection_reason_categories": [{"key": "cash", "count": 1}],
                },
            },
            "rows": [
                {
                    "trader_type": "stable",
                    "horizon_used": 60,
                    "cand_ret": 0.11,
                    "eq_ret": 0.05,
                    "cand_minus_eq_ret": 0.06,
                    "reason": "candidate_beats_equal_weight",
                }
            ],
        },
    )
    _write_json(
        prompt_path,
        {
            "schema_version": "cloud_review_prompt_v1",
            "name": "cloud_review_reasoning_v1",
            "system_prompt": "system",
            "user_prompt_template": "payload={payload_json}",
        },
    )

    payload = generate_cloud_review_payload(
        input_root=input_root,
        output_root=output_root,
        prompt_path=prompt_path,
        review_scene="training_post_eval",
        producer_task_type="rl_high_budget_training",
        write=True,
    )

    assert payload["status"] == "ok"
    assert payload["review_scene"] == "training_post_eval"
    assert payload["evidence_level"] == "offline_eval"
    assert payload["window_type"] == "post_training_eval"
    assert payload["window_start"] == "2026-03-27T01:00:00+00:00"
    assert payload["window_end"] == "2026-03-28T02:00:00+00:00"
    assert payload["producer_task_type"] == "rl_high_budget_training"
    assert payload["scene_context"]["training_status"] == "ok"
    assert payload["artifacts"]["stock_selection_quality"]["source"] == "training_manifest_full_features"
    assert payload["scene_artifacts"]["rl_high_budget_training_last"]["tool"] == "run_rl_training"
    assert payload["model_context"]["latest_training_by_trader"][0]["trader_type"] == "stable"
    assert payload["scene_input_sources"]["training_history"].endswith("runtime_data/training_history.json")
    assert payload["formal_input_sources"]["trading_plan_offline_eval"].endswith("runtime_data/trading_plan_offline_eval_last.json")
    assert payload["formal_input_sources"]["promotion_evidence"].endswith("runtime_data/promotion_evidence_last.json")
    assert payload["formal_evidence_summary"]["offline_eval"]["by_trader"]["stable"]["candidate"]["total_return"] == 0.11
    assert payload["formal_evidence_summary"]["promotion_evidence"]["recommendation"]["decision"] == "continue_observe"
    assert "formal_evidence_summary" in payload["prompt_bundle"]["user_prompt"]
    assert "scene_specific_checks" in payload["prompt_bundle"]["user_prompt"]


def test_generate_cloud_review_payload_supports_paper_trading_window_scene(tmp_path: Path) -> None:
    input_root = tmp_path / "runtime_data"
    output_root = tmp_path / "runtime_data" / "test"
    prompt_path = tmp_path / "config" / "prompts" / "cloud_review_reasoning_v1.json"

    _write_json(
        input_root / "review" / "review_case_pack_last.json",
        {"case_meta": {"as_of_date": "2026-03-28", "source_lane": "paper", "case_id": "case-paper"}},
    )
    _write_json(input_root / "review" / "review_memory_last.json", {"as_of_date": "2026-03-28"})
    _write_json(input_root / "review" / "strategy_quality_last.json", {"as_of_date": "2026-03-28"})
    _write_json(
        input_root / "paper_trading_last.json",
        {
            "status": "ok",
            "window_start": "2026-03-01",
            "window_end": "2026-03-28",
        },
    )
    _write_json(
        input_root / "paper_active" / "paper_auto_evolution_last.json",
        {"status": "ok"},
    )
    _write_json(
        prompt_path,
        {
            "schema_version": "cloud_review_prompt_v1",
            "name": "cloud_review_reasoning_v1",
            "system_prompt": "system",
            "user_prompt_template": "payload={payload_json}",
        },
    )

    payload = generate_cloud_review_payload(
        input_root=input_root,
        output_root=output_root,
        prompt_path=prompt_path,
        producer_task_type="paper_trading_window",
        write=True,
    )

    assert payload["status"] == "ok"
    assert payload["review_scene"] == "paper_trading_window"
    assert payload["evidence_level"] == "paper"
    assert payload["window_type"] == "rolling_window"
    assert payload["window_start"] == "2026-03-01"
    assert payload["window_end"] == "2026-03-28"
    assert payload["scene_context"]["paper_status"] == "ok"
    assert payload["scene_context"]["paper_auto_evolution_status"] == "ok"
    assert payload["scene_artifacts"]["paper_trading_last"]["status"] == "ok"


def test_cloud_review_scene_catalog_helpers_are_human_readable() -> None:
    catalog = get_cloud_review_scene_catalog()
    by_scene = {str(item.get("scene") or ""): item for item in catalog}

    assert len(catalog) == 5
    assert humanize_cloud_review_scene("training_post_eval") == "训练后复盘"
    assert "RL 训练" in describe_cloud_review_scene("training_post_eval")
    assert resolve_cloud_review_producer_task_type("governance_case") == "review_case_pack"
    assert resolve_cloud_review_producer_task_type("paper_trading_window") == "paper_trading_window"
    assert str((by_scene.get("training_post_eval") or {}).get("trigger_mode") or "") == "auto_and_manual"
    assert str((by_scene.get("paper_trading_window") or {}).get("trigger_mode") or "") == "auto_and_manual"
