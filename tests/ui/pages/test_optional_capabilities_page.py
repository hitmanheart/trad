"""
文件路径：tests/ui/pages/test_optional_capabilities_page.py
文件名：test_optional_capabilities_page.py
文件职责：验证外挂能力看板页面会展示 capability status、旧 HPO 退役状态、RL Optuna/LGBM Optuna/QuantStats 最近产物与 Pandera 告警摘要入口。
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch


def _mock_columns(count: int) -> list[MagicMock]:
    return [MagicMock() for _ in range(int(count))]


def test_optional_capabilities_page_renders_key_sections() -> None:
    from zui.pages.optional_capabilities_page import OptionalCapabilitiesPage

    view_model = {
        "generated_at_utc": "2026-06-03T01:10:00+00:00",
        "runtime_root": "/app/runtime_data",
        "capability_rows": [
            {
                "能力": "pandera_dataframe_validation",
                "状态": "available",
                "默认启用": "是",
                "当前生效": "是",
                "依赖已声明": "是",
                "依赖可用": "是",
                "新人提示": "先看 Pandera 告警",
            }
        ],
        "legacy_hpo": {
            "status": "retired_entrypoint",
            "guidance": "旧 HPO 已退役",
            "cli_entrypoint_exists": True,
            "retired_marker_detected": True,
            "hpo_config_declared": True,
            "still_referenced": ["app.py CLI 暴露仍在"],
            "retired_but_retained": ["旧入口已改成 fail-fast"],
            "retained_for_research_reuse": ["config/optuna_research_config.json 仅供 Optuna research 复用"],
            "physical_delete_keep_for_research_reuse": ["hpo_settings.direction 继续保留"],
            "physical_delete_keep_as_retired_compat_surface": ["旧 CLI 当前仍是兼容面"],
            "physical_delete_candidate_config_field_cleanup": ["param_space.env_config 可列为删除候选"],
            "physical_delete_candidate_cli_cleanup_after_confirmation": ["--generate-strategy 确认无人依赖后可删"],
        },
        "rl_optuna_batch_readiness": {
            "status": "not_ready",
            "path": "runtime_data/tmp/rl_optuna_batch_readiness.json",
            "generated_at_utc": "2026-06-03T01:08:00+00:00",
            "readiness_batch_source": "last_completed_batch",
            "headline": "RL Optuna 较重批次 readiness：not_ready｜batch=optuna_batch_rl_demo｜scheduler_iofast=busy",
            "latest_optuna_batch": {
                "batch_id": "optuna_batch_rl_demo",
            },
            "last_completed_optuna_batch": {
                "batch_id": "optuna_batch_rl_demo_completed",
                "status": "completed",
            },
            "batch_used_for_readiness": {
                "batch_id": "optuna_batch_rl_demo_completed",
                "status": "completed",
            },
            "scheduler_iofast_scan": {
                "status": "busy",
                "conflicting_processes": ["python -m tools.run_fair25d_local_intent_shadow_attribution"],
            },
            "blockers": [
                "scheduler_iofast_busy_with_conflicting_tasks",
                "rl_optuna_alignment_not_ready:stable:status=registry_signature_mismatch:mismatch_keys=feature_set_id,observation_feature_count",
            ],
            "warnings": [],
        },
        "optuna_batch_latest": {
            "status": "completed",
            "batch_id": "optuna_batch_rl_demo",
            "trace_id": "trace_latest_demo",
            "request_fingerprint": "fingerprint_latest_demo",
            "trader_types": ["stable", "trend"],
            "completed_trader_count": 2,
            "failed_trader_count": 0,
            "headline": "最近一次 RL Optuna 批量研究：optuna_batch_rl_demo",
            "summary_path": "runtime_data/experiments/optuna_batch/optuna_batch_rl_demo/summary.json",
            "manifest_path": "runtime_data/experiments/optuna_batch/optuna_batch_rl_demo/manifest.json",
            "trader_runs": [
                {
                    "trader_type": "stable",
                    "returncode": 0,
                    "best_value": 0.11,
                    "holding_alignment_status": "aligned",
                    "best_trial_selection_reason": "secondary_acceptance_preferred",
                }
            ],
            "diagnostics": {
                "objective_mode": "formal_delta_anchor_v1",
                "secondary_acceptance_mode": "holding_drawdown_guard_v1",
                "schedule_mode": "smoke",
                "n_trials_requested": 3,
                "eval_episodes": 2,
                "stage1_timesteps": 32,
                "stage2_timesteps": 16,
                "requested_max_parallel_traders": 2,
                "effective_max_parallel_traders": 2,
                "registry_aligned_trader_count": 1,
                "aligned_best_trial_count": 1,
                "quality_gate_passed_count": 1,
                "failed_traders": [],
                "incumbent_alignment_rows": [
                    {
                        "trader_type": "stable",
                        "status": "aligned_to_registry",
                        "incumbent_candidate_source": "registry",
                        "mismatch_keys": [],
                    },
                    {
                        "trader_type": "trend",
                        "status": "registry_signature_mismatch",
                        "incumbent_candidate_source": "registry_signature_mismatch_fallback_best_eligible",
                        "mismatch_keys": ["feature_set_id"],
                    },
                ],
            },
        },
        "optuna_batch_last_completed": {
            "status": "completed",
            "batch_id": "optuna_batch_rl_demo_completed",
            "trace_id": "trace_completed_demo",
            "request_fingerprint": "fingerprint_completed_demo",
            "summary_path": "runtime_data/experiments/optuna_batch/optuna_batch_rl_demo_completed/summary.json",
        },
        "optuna_latest": {
            "status": "completed",
            "completed_trial_count": 2,
            "failed_trial_count": 0,
            "best_value": 1.23,
            "headline": "最近一次 Optuna 研究：optuna_stable_demo",
            "study_id": "optuna_stable_demo",
            "trader_type": "stable",
            "param_section": "ppo_train_config",
            "best_params": {"learning_rate": 0.0003},
            "summary_path": "runtime_data/research/optuna/s_demo_stable/summary.json",
            "manifest_path": "runtime_data/research/optuna/s_demo_stable/manifest.json",
            "trials_path": "runtime_data/research/optuna/s_demo_stable/trials.json",
            "diagnostics": {
                "objective_mode": "formal_delta_anchor_v1",
                "secondary_acceptance_mode": "holding_drawdown_guard_v1",
                "study_tag": "rl_band",
                "write_last_pointer": True,
                "schedule_mode": "smoke",
                "window_days": 80,
                "stage1_timesteps": 8,
                "stage2_timesteps": 4,
                "eval_episodes": 1,
                "symbol_count": 2,
                "objective_source": "manifest.metrics.compare.promotion_decision.challenger_compare_summary.rolling_20d_profitability_after_fee_p50",
                "training_mode": "smoke_precheck",
                "quality_gate_passed": False,
                "evidence_gate_passed": True,
                "secondary_acceptance_status": "aligned",
                "secondary_acceptance_accepted": True,
                "best_trial_selection_reason": "secondary_acceptance_preferred",
                "holding_alignment_status": "aligned",
                "holding_alignment_band": "band_20d",
                "holding_alignment_p50": 20.0,
                "holding_alignment_mean": 20.5,
                "incumbent_alignment": {
                    "status": "registry_signature_mismatch",
                    "incumbent_candidate_source": "registry_signature_mismatch_fallback_best_eligible",
                    "mismatch_keys": ["feature_set_id", "observation_feature_count"],
                    "training_action_space_family": "continuous_target_position",
                    "registry_action_space_family": "continuous_target_position",
                    "training_feature_set_id": "fs_v2",
                    "registry_feature_set_id": "fs_v1",
                },
                "caught_error": "",
            },
        },
        "optuna_lgbm_latest": {
            "status": "completed",
            "completed_trial_count": 2,
            "failed_trial_count": 0,
            "best_value": 0.66,
            "headline": "最近一次 LGBM Optuna 研究：optuna_lgbm_stable_demo",
            "study_id": "optuna_lgbm_stable_demo",
            "trader_types": ["stable"],
            "as_of_date": "2026-06-03",
            "param_section": "ranker_train_config",
            "best_params": {"learning_rate": 0.03, "num_leaves": 31},
            "summary_path": "runtime_data/experiments/optuna_lgbm/optuna_lgbm_stable_demo/summary.json",
            "manifest_path": "runtime_data/experiments/optuna_lgbm/optuna_lgbm_stable_demo/manifest.json",
            "trials_path": "runtime_data/experiments/optuna_lgbm/optuna_lgbm_stable_demo/trials.json",
            "diagnostics": {
                "objective_mode": "val_ndcg10_primary_v1",
                "secondary_acceptance_mode": "bend_proxy_v1",
                "study_tag": "lgbm_band",
                "write_last_pointer": True,
                "smoke_profile": "readonly_minimal",
                "window_signature": "7/2/1",
                "train_group_count": 6,
                "val_group_count": 13,
                "test_group_count": 0,
                "dataset_split_train": 6,
                "dataset_split_val": 13,
                "dataset_split_test": 0,
                "dropped_group_purged": 28,
                "dropped_group_too_small": 43,
                "objective_source": "models[].ranking_metrics.val_ndcg@10_mean",
                "secondary_acceptance_status": "primary_anchor_positive",
                "secondary_acceptance_primary_mean": 0.031,
                "secondary_acceptance_support_positive_count": 2,
                "secondary_acceptance_support_available_count": 2,
                "caught_error": "",
                "best_trial_manifest_path": "runtime_data/experiments/optuna_lgbm/optuna_lgbm_stable_demo/trial_runtime/trial_000/runtime_data/stock_selection_lgbm_ranker/manifest.json",
            },
        },
        "quantstats_latest": {
            "status": "completed",
            "returns_source": "raw.daily_returns",
            "returns_count": 3,
            "section": "candidate",
            "headline": "最近一次 QuantStats 报告：quantstats_demo",
            "report_id": "quantstats_demo",
            "source_report_path": "runtime_data/trading_plan_offline_eval_last.json",
            "html_path": "reports/research/quantstats/quantstats_demo/tear_sheet.html",
            "summary_path": "runtime_data/experiments/quantstats/quantstats_demo/summary.json",
            "manifest_path": "runtime_data/experiments/quantstats/quantstats_demo/manifest.json",
        },
        "pandera_alert_summary": {
            "status": "ok",
            "entry_count": 2,
            "invalid_json_lines": 0,
            "latest_created_at_utc": "2026-06-03T01:12:00+00:00",
            "path": "runtime_data/tmp/pandera_readonly_alerts.jsonl",
            "recent_entries": [
                {
                    "created_at_utc": "2026-06-03T01:12:00+00:00",
                    "source": "demo.source",
                    "data_type": "stock_ohlcv",
                    "issue_count": 1,
                    "first_issue_message": "Pandera schema 校验失败：close",
                }
            ],
        },
    }

    with (
        patch("zui.pages.optional_capabilities_page.build_optional_capabilities_view_model", return_value=view_model),
        patch("zui.pages.optional_capabilities_page.st") as mock_st,
    ):
        mock_st.columns.side_effect = _mock_columns
        page = OptionalCapabilitiesPage()
        page.render_content()

    markdown_calls = [str(call.args[0]) for call in mock_st.markdown.call_args_list if call.args]
    write_calls = [str(call.args[0]) for call in mock_st.write.call_args_list if call.args]
    metric_labels = [str(call.args[0]) for call in mock_st.metric.call_args_list if call.args]
    info_calls = [str(call.args[0]) for call in mock_st.info.call_args_list if call.args]

    assert any("外挂能力的当前状态与最近产物" in text for text in info_calls)
    assert any("当前能力状态" in text for text in markdown_calls)
    assert any("旧 HPO 退役状态" in text for text in markdown_calls)
    assert any("RL Optuna 较重批次 Readiness" in text for text in markdown_calls)
    caption_calls = [str(call.args[0]) for call in mock_st.caption.call_args_list if call.args]
    assert any("不等于 RL 训练入口失效" in text for text in caption_calls)
    assert any("最近一次 RL Optuna 批量研究" in text for text in markdown_calls)
    assert any("最近一次 Optuna 研究" in text for text in markdown_calls)
    assert any("最近一次 LGBM Optuna 研究" in text for text in markdown_calls)
    assert any("最近一次 QuantStats 报告" in text for text in markdown_calls)
    assert any("Pandera 告警摘要" in text for text in markdown_calls)
    assert any("状态" == text for text in metric_labels)
    assert any("最近一次 Optuna 研究：optuna_stable_demo" in text for text in write_calls)
    assert any("最近一次 LGBM Optuna 研究：optuna_lgbm_stable_demo" in text for text in write_calls)
    assert any("固定诊断口径" in text for text in write_calls)
    assert any("7/2/1" in text for text in write_calls)
    assert any("冒烟预检" in text for text in write_calls)
    assert any("正式相对冠军 20 日费后收益差锚点 v1" in text for text in write_calls)
    assert any("持仓天数带宽 + 回撤护栏 v1" in text for text in write_calls)
    assert any("收益弯折代理校验 v1" in text for text in write_calls)
    assert any("最近成功完成 batch（last_completed）" in text for text in write_calls)
    assert any("fingerprint_completed_demo" in text for text in write_calls)
    assert any("导出与 challenger 默认应优先 last_completed" in text for text in write_calls)
    assert any("已对齐" in text for text in write_calls)
    assert any("签名不兼容" in text for text in write_calls)
    assert any("feature_set_id" in text for text in write_calls)
    assert any("scheduler_iofast_busy_with_conflicting_tasks" in text for text in write_calls)
    assert any("readiness 取样来源" in text for text in write_calls)
    assert any("last_completed_batch" in text for text in write_calls)
    assert any("本次 readiness 实际使用 batch" in text for text in write_calls)
    assert any("run_fair25d_local_intent_shadow_attribution" in text for text in write_calls)
    assert any("reports/research/quantstats/quantstats_demo/tear_sheet.html" in text for text in write_calls)
    assert any("旧入口已改成 fail-fast" in text for text in write_calls)
    assert any("param_space.env_config 可列为删除候选" in text for text in write_calls)
